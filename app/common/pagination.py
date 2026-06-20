from fastapi import Query
from pydantic import BaseModel
from typing import Generic, TypeVar

T = TypeVar("T")


class PaginationParams:
    def __init__(
        self,
        page: int = Query(default=1, ge=1),
        limit: int = Query(default=20, ge=1, le=200),
    ):
        self.page = page
        self.limit = limit
        self.offset = (page - 1) * limit


class PagedResponse(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int
    limit: int
    pages: int

    @classmethod
    def create(cls, items: list, total: int, params: PaginationParams):
        pages = (total + params.limit - 1) // params.limit
        return cls(items=items, total=total, page=params.page, limit=params.limit, pages=pages)
