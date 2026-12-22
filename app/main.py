#
import logging
import time
from pathlib import Path
from typing import Literal, TypeVar

from azure.core.exceptions import ResourceExistsError, ResourceNotFoundError
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, ValidationError, field_validator

from app.azure_openai_client import (
    NO_DOCUMENTAL_ANSWER,
    ask_model_with_context,
    ask_model_with_pdf,
)
from app.azure_search_client import SUPPORTED_SOURCE_FORMATS, search_hybrid
from app.blob_storage import (
    MAX_DOCUMENT_SIZE,
    delete_source_document,
    list_source_documents,
    upload_source_document,
)
from app.errors import safe_exception_message
from app.rag_service import (
    estimate_text_tokens,
    run_rag_query,
    select_cited_documents,
)

STATIC_DIR = Path(__file__).resolve().parent / "static"

app = FastAPI(
    title="GenGarage RAG API",
    description="Backend del POC de consulta documental GenGarage",
    version="1.0.0"
)

logger = logging.getLogger(__name__)


class AskRagRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str

    @field_validator("question")
    @classmethod
    def question_must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("question no puede estar vacía.")
        return value


class DeleteDocumentRequest(BaseModel):
    name: str
    confirmed: bool = False

    @field_validator("name")
    @classmethod
    def name_must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Indica el nombre del documento.")
        return value


class ExperimentalAskRagRequest(AskRagRequest):
    source_document: str | None = None
    scenario: Literal["original", "txt", "md"] | None = None
    source_format: Literal["pdf", "doc", "docx", "txt", "md"] | None = None

    @field_validator("source_document")
    @classmethod
    def normalize_source_document(cls, value: str | None) -> str | None:
        return value.strip() if value is not None else None


_ASK_RAG_OPENAPI = {
    "requestBody": {
        "required": True,
        "content": {
            "application/json": {
                "schema": AskRagRequest.model_json_schema(),
            },
        },
    },
}


@app.get("/")
def home():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/documents", tags=["Documents"])
def get_documents():
    try:
        documents = list_source_documents()
        return {"documents": documents, "count": len(documents)}
    except Exception as error:
        logger.error(
            "No se pudo listar el almacenamiento Blob (%s).",
            safe_exception_message(error),
        )
        raise HTTPException(
            status_code=502,
            detail="No se pudo cargar el listado de documentos del Blob Storage.",
        ) from error


@app.post("/api/documents", tags=["Documents"], status_code=201)
async def upload_document(file: UploadFile = File(...)):
    if not file.filename:
        raise HTTPException(status_code=400, detail="Selecciona un documento.")

    data = await file.read(MAX_DOCUMENT_SIZE + 1)
    try:
        document = upload_source_document(file.filename, data)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    except ResourceExistsError as error:
        raise HTTPException(
            status_code=409,
            detail="Ya existe un documento con ese nombre en Blob Storage.",
        ) from error
    except Exception as error:
        logger.error(
            "No se pudo cargar el documento en Blob Storage (%s).",
            safe_exception_message(error),
        )
        raise HTTPException(
            status_code=502,
            detail="No se pudo cargar el documento en Blob Storage.",
        ) from error
    finally:
        await file.close()

    return {
        "document": document,
        "message": (
            "Documento guardado. La indexación depende del disparador "
            "configurado en Azure."
        ),
    }


@app.delete("/api/documents", tags=["Documents"])
def delete_document(payload: DeleteDocumentRequest):
    if not payload.confirmed:
        raise HTTPException(
            status_code=400,
            detail="Confirma explícitamente la eliminación del documento.",
        )
    try:
        document = delete_source_document(payload.name)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    except ResourceNotFoundError as error:
        raise HTTPException(
            status_code=404,
            detail="El documento ya no existe en Blob Storage.",
        ) from error
    except Exception as error:
        logger.error(
            "No se pudo eliminar el documento de Blob Storage (%s).",
            safe_exception_message(error),
        )
        raise HTTPException(
            status_code=502,
            detail="No se pudo eliminar el documento de Blob Storage.",
        ) from error

    return {
        "document": document,
        "message": (
            "Original eliminado de Blob Storage. Los fragmentos ya indexados "
            "en Azure AI Search pueden requerir limpieza independiente."
        ),
    }


@app.get("/health")
def health():
    return {
        "status": "healthy",
        "message": "GenGarage RAG API está operativa"
    }


@app.post("/ask-direct", tags=["Experimental"])
async def ask_direct(
    question: str = Form(...),
    file: UploadFile = File(...)
):
    # Comprobar que el archivo es PDF
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(
            status_code=400,
            detail="El archivo debe ser un PDF."
        )

    # Leer el documento
    pdf_bytes = await file.read()

    # Comprobar que no está vacío
    if not pdf_bytes:
        raise HTTPException(
            status_code=400,
            detail="El PDF está vacío."
        )

    # Límite de 50 MB
    if len(pdf_bytes) > 50 * 1024 * 1024:
        raise HTTPException(
            status_code=413,
            detail="El PDF supera el límite de 50 MB."
        )

    # Comprobar la cabecera del PDF
    if not pdf_bytes.startswith(b"%PDF-"):
        raise HTTPException(
            status_code=400,
            detail="El archivo no parece ser un PDF válido."
        )

    try:
        answer = ask_model_with_pdf(
            pdf_bytes=pdf_bytes,
            filename=file.filename,
            question=question
        )

        return {
            "mode": "direct",
            "rag_used": False,
            "filename": file.filename,
            "question": question,
            "answer": answer
        }

    except Exception as error:
        logger.error("Consulta directa fallida (%s).", type(error).__name__)
        raise HTTPException(
            status_code=502,
            detail="Error al consultar Azure OpenAI. Revisa la configuración y los logs del servidor."
        )

RequestModel = TypeVar("RequestModel", bound=BaseModel)


async def _parse_ask_rag_request(
    request: Request,
    model: type[RequestModel] = AskRagRequest,
) -> RequestModel:
    try:
        if "application/json" in request.headers.get("content-type", "").lower():
            payload = await request.json()
        else:
            payload = dict(await request.form())
        return model.model_validate(payload)
    except (ValidationError, ValueError) as error:
        raise HTTPException(
            status_code=422,
            detail="Petición inválida. Indica una question no vacía.",
        ) from error


@app.post("/experimental/ask-rag", tags=["Experimental"])
async def ask_rag_experimental(request: Request):
    payload = await _parse_ask_rag_request(request, ExperimentalAskRagRequest)
    has_document = bool(payload.source_document and payload.source_document.strip())
    if has_document != bool(payload.scenario):
        raise HTTPException(
            status_code=422,
            detail="source_document y scenario deben proporcionarse juntos.",
        )

    if has_document:
        try:
            assert payload.source_document is not None
            assert payload.scenario is not None
            result = run_rag_query(
                question=payload.question,
                source_document=payload.source_document,
                scenario=payload.scenario,
            )
            if result["status"] == "NO_RESULTS":
                result["answer"] = NO_DOCUMENTAL_ANSWER
            if result["status"] == "NOT_AVAILABLE":
                result["answer"] = (
                    "El documento o representación solicitados no están disponibles."
                )
            return {
                **result,
                "scenario_used": result["scenario"],
                "real_format_used": result["source_format"],
                "retrieved_chunks": result["chunks"],
                "prompt_tokens": result["input_tokens"],
                "completion_tokens": result["output_tokens"],
                "rag_used": True,
            }
        except Exception as error:
            logger.error("Consulta RAG fallida: %s", safe_exception_message(error))
            raise HTTPException(
                status_code=502,
                detail="Error durante la consulta RAG. Revisa la configuración y los logs.",
            ) from error

    source_format = payload.source_format or "pdf"
    if source_format not in SUPPORTED_SOURCE_FORMATS:
        raise HTTPException(
            status_code=422,
            detail="source_format no está soportado.",
        )

    total_started = time.perf_counter()
    try:
        search_started = time.perf_counter()
        documents = search_hybrid(
            question=payload.question,
            top=5,
            source_format=source_format,
        )
        search_time = time.perf_counter() - search_started

        if not documents:
            return {
                "question": payload.question,
                "answer": NO_DOCUMENTAL_ANSWER,
                "rag_used": True,
                "scenario": "legacy",
                "scenario_used": "legacy",
                "source_format": source_format,
                "real_format_used": source_format,
                "sources": [],
                "references": [],
                "retrieved_chunks": [],
                "chunk_count": 0,
                "input_tokens": None,
                "output_tokens": None,
                "prompt_tokens": None,
                "completion_tokens": None,
                "total_tokens": None,
                "query_embedding_tokens_estimated": estimate_text_tokens(
                    payload.question
                ),
                "query_embedding_tokens_actual": None,
                "context_characters": 0,
                "search_time_seconds": search_time,
                "generation_time_seconds": 0.0,
                "total_time_seconds": time.perf_counter() - total_started,
            }

        generation_started = time.perf_counter()
        generated = ask_model_with_context(
            question=payload.question,
            documents=documents,
            return_usage=True,
        )
        generation_time = time.perf_counter() - generation_started

        cited_documents = select_cited_documents(documents, generated["answer"])
        references = [
            {
                "title": document.get("title"),
                "parent_id": document.get("parent_id"),
                "chunk_id": document.get("chunk_id"),
                "source_format": document.get("source_format"),
                "source_document": document.get("source_document"),
                "sourcefile": document.get("sourcefile"),
                "page_number": document.get("page_number"),
                "score": document.get("score"),
            }
            for document in cited_documents
        ]

        return {
            "question": payload.question,
            "answer": generated["answer"],
            "rag_used": True,
            "scenario": "legacy",
            "scenario_used": "legacy",
            "source_format": source_format,
            "real_format_used": source_format,
            "sources": references,
            "references": references,
            "retrieved_chunks": documents,
            "chunk_count": len(documents),
            "input_tokens": generated["usage"]["input_tokens"],
            "output_tokens": generated["usage"]["output_tokens"],
            "prompt_tokens": generated["usage"]["input_tokens"],
            "completion_tokens": generated["usage"]["output_tokens"],
            "total_tokens": generated["usage"]["total_tokens"],
            "query_embedding_tokens_estimated": estimate_text_tokens(
                payload.question
            ),
            "query_embedding_tokens_actual": None,
            "context_characters": generated["context_characters"],
            "search_time_seconds": search_time,
            "generation_time_seconds": generation_time,
            "total_time_seconds": time.perf_counter() - total_started,
        }
    except Exception as error:
        logger.error("Consulta RAG fallida: %s", safe_exception_message(error))
        raise HTTPException(
            status_code=502,
            detail="Error durante la consulta RAG. Revisa la configuración y los logs.",
        ) from error


@app.post("/ask-rag", openapi_extra=_ASK_RAG_OPENAPI)
async def ask_rag(request: Request):
    payload = await _parse_ask_rag_request(request)
    total_started = time.perf_counter()
    search_started = time.perf_counter()
    try:
        documents = search_hybrid(
            question=payload.question,
            top=5,
            originals_only=True,
        )
        search_time = time.perf_counter() - search_started

        if not documents:
            return {
                "question": payload.question,
                "answer": NO_DOCUMENTAL_ANSWER,
                "rag_used": True,
                "sources": [],
                "references": [],
                "retrieved_chunks": [],
                "chunk_count": 0,
                "input_tokens": None,
                "output_tokens": None,
                "total_tokens": None,
                "query_embedding_tokens_estimated": estimate_text_tokens(
                    payload.question
                ),
                "query_embedding_tokens_actual": None,
                "context_characters": 0,
                "search_time_seconds": search_time,
                "generation_time_seconds": 0.0,
                "total_time_seconds": time.perf_counter() - total_started,
            }

        generation_started = time.perf_counter()
        generated = ask_model_with_context(
            question=payload.question,
            documents=documents,
            return_usage=True,
        )
        generation_time = time.perf_counter() - generation_started

        cited_documents = select_cited_documents(documents, generated["answer"])
        references = [
            {
                "title": document.get("title"),
                "sourcefile": document.get("sourcefile") or document.get("title"),
                "parent_id": document.get("parent_id"),
                "chunk_id": document.get("chunk_id"),
                "source_format": document.get("source_format"),
                "source_document": document.get("source_document"),
                "page_number": document.get("page_number"),
                "score": document.get("score"),
            }
            for document in cited_documents
        ]
        usage = generated["usage"]
        return {
            "question": payload.question,
            "answer": generated["answer"],
            "rag_used": True,
            "sources": references,
            "references": references,
            "retrieved_chunks": documents,
            "chunk_count": len(documents),
            "input_tokens": usage["input_tokens"],
            "output_tokens": usage["output_tokens"],
            "total_tokens": usage["total_tokens"],
            "query_embedding_tokens_estimated": estimate_text_tokens(
                payload.question
            ),
            "query_embedding_tokens_actual": None,
            "context_characters": generated["context_characters"],
            "search_time_seconds": search_time,
            "generation_time_seconds": generation_time,
            "total_time_seconds": time.perf_counter() - total_started,
        }
    except Exception as error:
        logger.error("Consulta RAG fallida: %s", safe_exception_message(error))
        raise HTTPException(
            status_code=502,
            detail="Error durante la consulta RAG. Revisa la configuración y los logs.",
        ) from error