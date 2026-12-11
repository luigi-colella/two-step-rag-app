"""The embedding model (ADR-0006).

Every environment uses the same model and dimensions: vectors from another model or size are
not comparable, and the `chunks.embedding` column stores exactly `EMBEDDING_DIMENSIONS`.
"""

from langchain_google_genai import GoogleGenerativeAIEmbeddings
from pydantic import SecretStr

from base_langchain_rag.db.models import EMBEDDING_DIMENSIONS

EMBEDDING_MODEL = "gemini-embedding-001"


def gemini_embeddings(api_key: SecretStr) -> GoogleGenerativeAIEmbeddings:
    """Gemini embeddings of `EMBEDDING_DIMENSIONS` dimensions, through the Gemini API."""
    return GoogleGenerativeAIEmbeddings(
        model=EMBEDDING_MODEL,
        api_key=api_key,
        output_dimensionality=EMBEDDING_DIMENSIONS,
        vertexai=False,
    )
