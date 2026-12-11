"""Write the api's OpenAPI document: `python -m base_langchain_rag.api.openapi PATH`.

The frontend's API client is generated from this document (ADR-0022). The app is built with
placeholder settings and fake models, so writing the document needs no service, credential or
network access.
"""

import json
import sys
from pathlib import Path
from typing import Any

from langchain_core.embeddings import DeterministicFakeEmbedding
from langchain_core.language_models import GenericFakeChatModel
from pydantic import SecretStr

from base_langchain_rag.api.app import create_app
from base_langchain_rag.settings import ApiSettings

_PLACEHOLDER = SecretStr("unused")


def openapi_document() -> dict[str, Any]:
    """Return the OpenAPI document of the api's routes."""
    settings = ApiSettings(
        postgres_password=_PLACEHOLDER,
        rabbitmq_password=_PLACEHOLDER,
        google_api_key=_PLACEHOLDER,
    )
    app = create_app(
        settings,
        chat_model=GenericFakeChatModel(messages=iter(())),
        embeddings=DeterministicFakeEmbedding(size=1),
    )
    return app.openapi()


def write_openapi_document(path: Path) -> None:
    """Write the document as indented JSON with a final newline, the same on every platform."""
    text = json.dumps(openapi_document(), indent=2, ensure_ascii=False) + "\n"
    path.write_text(text, encoding="utf-8", newline="\n")


def main(arguments: list[str]) -> None:
    """Write the document to the path given as the only argument."""
    if len(arguments) != 1:
        sys.exit("usage: python -m base_langchain_rag.api.openapi PATH")
    write_openapi_document(Path(arguments[0]))


if __name__ == "__main__":
    main(sys.argv[1:])
