from .pdf_converter import pdf_to_txt, pdf_to_md

def pdf_bytes_to_txt(pdf_bytes: bytes) -> str:
    return pdf_to_txt(pdf_bytes)

def pdf_bytes_to_md(pdf_bytes: bytes) -> str:
    return pdf_to_md(pdf_bytes)
