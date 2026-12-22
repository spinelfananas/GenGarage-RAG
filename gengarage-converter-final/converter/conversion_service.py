from pathlib import Path
from .docx_converter import docx_to_pdf
from .markdown_converter import pdf_bytes_to_txt, pdf_bytes_to_md

SUPPORTED_INPUTS = {".pdf", ".docx"}

def output_names_for(filename: str) -> tuple[str, str]:
    ext = Path(filename).suffix.lower()
    stem = Path(filename).stem
    if ext == ".pdf":
        origin = "pdf"
    elif ext == ".docx":
        origin = "docx"
    else:
        raise ValueError(f"Formato no soportado: {ext}")
    return f"{stem}__{origin}.txt", f"{stem}__{origin}.md"

def convert_document(filename: str, content: bytes) -> dict[str, bytes]:
    """
    Returns generated files as {filename: bytes}.
    DOCX is first rendered to PDF; TXT and MD are extracted from that PDF,
    ensuring both outputs use the same page boundaries.
    """
    ext = Path(filename).suffix.lower()
    if ext == ".pdf":
        pdf_bytes = content
    elif ext == ".docx":
        pdf_bytes = docx_to_pdf(content)
    else:
        raise ValueError(f"Formato no soportado: {ext}")

    txt = pdf_bytes_to_txt(pdf_bytes)
    md = pdf_bytes_to_md(pdf_bytes)
    txt_name, md_name = output_names_for(filename)
    return {
        txt_name: txt.encode("utf-8"),
        md_name: md.encode("utf-8"),
    }

def should_process(filename: str) -> bool:
    ext = Path(filename).suffix.lower()
    # Prevent recursion: generated TXT/MD are never trigger inputs.
    return ext in SUPPORTED_INPUTS and not Path(filename).stem.endswith(("__pdf", "__docx"))
