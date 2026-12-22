from pathlib import Path
import fitz

def extract_pdf_pages(pdf_bytes: bytes) -> list[tuple[int, str]]:
    """Return (1-based page number, text) for each PDF page."""
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        return [(i + 1, page.get_text("text").strip()) for i, page in enumerate(doc)]
    finally:
        doc.close()

def pdf_to_txt(pdf_bytes: bytes) -> str:
    pages = extract_pdf_pages(pdf_bytes)
    return "\n\n".join(f"===== PÁGINA {n} =====\n{text}" for n, text in pages)

def pdf_to_md(pdf_bytes: bytes) -> str:
    pages = extract_pdf_pages(pdf_bytes)
    return "\n\n".join(f"## Página {n}\n\n{text}" for n, text in pages)
