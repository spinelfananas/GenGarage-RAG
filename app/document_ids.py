from urllib.parse import unquote_to_bytes


def encode_source_document(value: str) -> str:
    encoded_value = "".join(
        character
        if ord(character) < 128 and character != "%"
        else "".join(f"%{byte:02X}" for byte in character.encode("utf-8"))
        for character in value
    )
    if encoded_value == value and not value.startswith("utf8:"):
        return value
    return f"utf8:{encoded_value}"


def decode_source_document(value: str) -> str:
    if not value.startswith("utf8:"):
        return value
    return unquote_to_bytes(value[5:]).decode("utf-8")
