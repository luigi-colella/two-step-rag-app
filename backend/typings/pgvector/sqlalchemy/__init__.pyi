# Type stubs for pgvector's SQLAlchemy column type. langchain-postgres requires pgvector below
# 0.4, whose releases ship no type information.

from typing import Any

from sqlalchemy.types import UserDefinedType

class VECTOR(UserDefinedType[Any]):
    cache_ok: bool
    dim: int | None
    def __init__(self, dim: int | None = None) -> None: ...

Vector = VECTOR
