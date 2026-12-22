#
# Autor: Carlos Galán
# Fecha: 25/11/26
#


import json
import csv
import sys
import time
from pathlib import Path

import tiktoken

# Localizar la raíz del proyecto
PROJECT_ROOT = Path(__file__).resolve().parent.parent

# Permitir importar los módulos de app
sys.path.insert(0, str(PROJECT_ROOT))

from app.azure_openai_client import (
    ask_model_with_pdf,
    ask_model_with_context
)

from app.azure_search_client import search_hybrid


# Rutas
EVALUATION_DIR = Path(__file__).resolve().parent
DATASET_PATH = EVALUATION_DIR / "golden_dataset.json"
DOCUMENTS_DIR = EVALUATION_DIR / "documents"
RESULTS_DIR = EVALUATION_DIR / "results"

RESULTS_DIR.mkdir(parents=True, exist_ok=True)


def estimate_embedding_tokens(text):
    """
    Estima los tokens de texto que necesita
    el embedding text-embedding-3-small.
    No representa consumo facturado exacto.
    """

    encoding = tiktoken.get_encoding("cl100k_base")
    return len(encoding.encode(text))


def load_dataset():
    with open(DATASET_PATH, "r", encoding="utf-8") as file:
        return json.load(file)


def evaluate_question(item):

    question_id = item["id"]
    question = item["question"]
    expected_answer = item["expected_answer"]
    source_document = item["source_document"]
    source_format = item.get("source_format", "pdf")

    pdf_path = DOCUMENTS_DIR / source_document

    if not pdf_path.is_file():
        raise FileNotFoundError(
            f"No se encuentra el PDF: {pdf_path}"
        )

    print(f"\nEvaluando pregunta {question_id}: {question}")

    # -----------------------------------------
    # EXPERIMENTO A: GPT DIRECTO
    # -----------------------------------------

    print("Ejecutando GPT directo...")

    with open(pdf_path, "rb") as pdf_file:
        pdf_bytes = pdf_file.read()

    direct_start = time.perf_counter()

    direct_result = ask_model_with_pdf(
        pdf_bytes=pdf_bytes,
        filename=source_document,
        question=question,
        return_usage=True
    )

    direct_time = time.perf_counter() - direct_start

    # -----------------------------------------
    # EXPERIMENTO B: GPT + RAG
    # -----------------------------------------

    print("Ejecutando búsqueda híbrida...")

    search_start = time.perf_counter()

    documents = search_hybrid(
        question=question,
        top=5,
        source_format=source_format,
    )

    search_time = time.perf_counter() - search_start

    print("Generando respuesta RAG...")

    rag_start = time.perf_counter()

    rag_result = ask_model_with_context(
        question=question,
        documents=documents,
        return_usage=True
    )

    generation_time = time.perf_counter() - rag_start

    rag_total_time = search_time + generation_time

    # -----------------------------------------
    # REGISTRAR RESULTADOS
    # -----------------------------------------

    embedding_tokens_estimated = estimate_embedding_tokens(
        question
    )

    result = {
        "id": question_id,
        "question": question,
        "expected_answer": expected_answer,
        "source_document": source_document,
        "source_format": source_format,

        "direct_answer": direct_result["answer"],
        "direct_input_tokens": direct_result["usage"]["input_tokens"],
        "direct_output_tokens": direct_result["usage"]["output_tokens"],
        "direct_total_tokens": direct_result["usage"]["total_tokens"],
        "direct_time_seconds": round(direct_time, 3),

        "rag_answer": rag_result["answer"],
        "rag_input_tokens": rag_result["usage"]["input_tokens"],
        "rag_output_tokens": rag_result["usage"]["output_tokens"],
        "rag_total_tokens": rag_result["usage"]["total_tokens"],
        "rag_search_time_seconds": round(search_time, 3),
        "rag_generation_time_seconds": round(generation_time, 3),
        "rag_total_time_seconds": round(rag_total_time, 3),

        "embedding_query_tokens_estimated": embedding_tokens_estimated,

        "retrieved_sources": json.dumps(
            [
                {
                    "title": doc.get("title"),
                    "parent_id": doc.get("parent_id"),
                    "chunk_id": doc.get("chunk_id"),
                    "source_format": doc.get("source_format"),
                    "source_document": doc.get("source_document"),
                    "sourcefile": doc.get("sourcefile"),
                    "score": doc.get("score")
                }
                for doc in documents
            ],
            ensure_ascii=False
        )
    }

    print(f"Pregunta {question_id} completada.")

    return result


def main():

    dataset = load_dataset()

    print("=" * 55)
    print("GENGARAGE - EVALUACIÓN COMPARATIVA")
    print("=" * 55)

    print(f"Preguntas encontradas: {len(dataset)}")

    results = []

    for item in dataset:

        try:
            result = evaluate_question(item)
            results.append(result)

        except Exception as error:
            print(
                f"Error en pregunta {item.get('id')}: "
                f"{type(error).__name__}: {error}"
            )

    # Exportar resultados
    if results:

        output_path = RESULTS_DIR / "evaluation_results.csv"

        with open(
            output_path,
            "w",
            newline="",
            encoding="utf-8-sig"
        ) as csv_file:

            writer = csv.DictWriter(
                csv_file,
                fieldnames=results[0].keys()
            )

            writer.writeheader()
            writer.writerows(results)

        print("\n" + "=" * 55)
        print("EVALUACIÓN FINALIZADA")
        print("=" * 55)

        print(f"Preguntas completadas: {len(results)}/{len(dataset)}")
        print(f"Resultados guardados en: {output_path}")

    else:
        print("No se han podido completar preguntas.")


if __name__ == "__main__":
    main()