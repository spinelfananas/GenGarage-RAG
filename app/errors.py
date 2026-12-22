import os
import re


_SECRET_ENVIRONMENT_KEYS = (
    "AZURE_OPENAI_API_KEY",
    "AZURE_SEARCH_API_KEY",
    "SOURCE_STORAGE_CONNECTION_STRING",
)


def safe_exception_message(error: Exception) -> str:
    message = str(error)
    for key in _SECRET_ENVIRONMENT_KEYS:
        secret = os.getenv(key)
        if secret:
            message = message.replace(secret, "[REDACTED]")
    message = re.sub(
        r"(?i)(api[-_ ]?key|authorization)\s*[:=]\s*[^\s,;]+",
        r"\1=[REDACTED]",
        message,
    )
    message = re.sub(
        r"(?i)(AccountKey=)[^;]+",
        r"\1[REDACTED]",
        message,
    )
    return f"{type(error).__name__}: {message[:500]}"
