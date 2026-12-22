import shutil
import unittest
from pathlib import Path
from unittest.mock import patch

from converter.conversion_service import convert_document

BASE = Path(__file__).resolve().parents[1]
SAMPLES = BASE / "test_documents"
OUTPUT = BASE / "test-output"


class ConversionTests(unittest.TestCase):
    def test_pdf_generates_txt_and_markdown(self):
        samples = sorted(SAMPLES.glob("*.pdf"))
        if not samples:
            self.skipTest("No hay PDF de prueba.")

        source = samples[0]
        outputs = convert_document(source.name, source.read_bytes())

        self.assertEqual(
            set(outputs),
            {f"{source.stem}__pdf.txt", f"{source.stem}__pdf.md"},
        )
        self.assertTrue(all(outputs.values()))

    def test_docx_conversion_pipeline_generates_txt_and_markdown(self):
        samples = sorted(SAMPLES.glob("*.docx"))
        if not samples:
            self.skipTest("No hay DOCX de prueba.")

        source = samples[0]
        with (
            patch("converter.conversion_service.docx_to_pdf", return_value=b"pdf bytes") as convert,
            patch("converter.conversion_service.pdf_bytes_to_txt", return_value="plain text"),
            patch("converter.conversion_service.pdf_bytes_to_md", return_value="# markdown"),
        ):
            outputs = convert_document(source.name, source.read_bytes())

        convert.assert_called_once_with(source.read_bytes())
        self.assertEqual(
            set(outputs),
            {f"{source.stem}__docx.txt", f"{source.stem}__docx.md"},
        )
        self.assertEqual(outputs[f"{source.stem}__docx.txt"], b"plain text")
        self.assertEqual(outputs[f"{source.stem}__docx.md"], b"# markdown")

    @unittest.skipUnless(
        shutil.which("soffice") or shutil.which("libreoffice"),
        "LibreOffice no está disponible en PATH.",
    )
    def test_docx_conversion_with_libreoffice(self):
        samples = sorted(SAMPLES.glob("*.docx"))
        if not samples:
            self.skipTest("No hay DOCX de prueba.")

        source = samples[0]
        outputs = convert_document(source.name, source.read_bytes())

        self.assertEqual(
            set(outputs),
            {f"{source.stem}__docx.txt", f"{source.stem}__docx.md"},
        )
        self.assertTrue(all(outputs.values()))


def main():
    files = list(SAMPLES.glob("*.pdf")) + list(SAMPLES.glob("*.docx"))
    if not files:
        raise SystemExit("Añade al menos un PDF o DOCX a test_documents/.")
    OUTPUT.mkdir(parents=True, exist_ok=True)
    for path in files:
        outputs = convert_document(path.name, path.read_bytes())
        for name, data in outputs.items():
            assert data, f"Salida vacía: {name}"
            text = data.decode("utf-8")
            assert "PÁGINA" in text.upper() or "PAGINA" in text.upper(), name
            output_path = OUTPUT / name
            output_path.write_bytes(data)
            print(f"OK: {path.name} -> {output_path} ({len(data)} bytes)")
if __name__ == "__main__":
    main()
