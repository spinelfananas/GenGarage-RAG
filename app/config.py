from pathlib import Path

from dotenv import load_dotenv


APP_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = APP_DIR.parent


def load_project_environment() -> None:
    load_dotenv(APP_DIR / ".env")
    load_dotenv(
        PROJECT_ROOT / "gengarage-converter-final" / ".env",
        override=False,
    )
