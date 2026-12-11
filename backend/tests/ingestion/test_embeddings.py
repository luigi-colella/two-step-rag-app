"""Every environment embeds with the same model and dimensions (ADR-0006)."""

from pydantic import SecretStr

from base_langchain_rag.db.models import EMBEDDING_DIMENSIONS
from base_langchain_rag.ingestion.embeddings import gemini_embeddings


def test_chunks_are_embedded_by_gemini_embedding_001_in_768_dimensions() -> None:
    embeddings = gemini_embeddings(SecretStr("test-key"))

    assert embeddings.model == "gemini-embedding-001"
    assert embeddings.output_dimensionality == EMBEDDING_DIMENSIONS == 768
    assert embeddings.google_api_key == SecretStr("test-key")
