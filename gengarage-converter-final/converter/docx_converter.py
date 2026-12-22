from pathlib import Path
import subprocess
import tempfile
import shutil

class DocxConversionError(RuntimeError):
    pass

def docx_to_pdf(docx_bytes: bytes) -> bytes:
    """
    Convert DOCX to PDF using LibreOffice headless.
    LibreOffice must be installed and `soffice` available on PATH.
    This is suitable for local testing; a standard Flex Consumption
    Python deployment does not include LibreOffice automatically.
    """
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        raise DocxConversionError(
            "No se encuentra LibreOffice (soffice). Instálalo y añádelo al PATH "
            "para convertir DOCX a PDF."
        )
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        source = tmp_path / "input.docx"
        source.write_bytes(docx_bytes)
        out_dir = tmp_path / "out"
        out_dir.mkdir()
        result = subprocess.run(
            [soffice, "--headless", "--convert-to", "pdf", "--outdir", str(out_dir), str(source)],
            capture_output=True, text=True, timeout=120
        )
        pdf_path = out_dir / "input.pdf"
        if result.returncode != 0 or not pdf_path.exists():
            raise DocxConversionError(
                f"Falló la conversión DOCX→PDF. stdout={result.stdout}; stderr={result.stderr}"
            )
        return pdf_path.read_bytes()
