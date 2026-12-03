"""Paged lists: every list endpoint takes the same query parameters and returns the same shape.

    ?page=1&page_size=25&q=<search>&sort=<column>&dir=asc|desc   (plus the list's own filters)
    -> {"items": [...], "total": 123, "page": 1, "page_size": 25}

    Paging = Depends(paging)        the parameters, for an endpoint
    Page[ItemOut]                   the response model
    page_query(db, query, p, ...)   page an SQL query: sort by a whitelisted column, count, slice
    page_list(items, p, ...)        page a list built in Python (e.g. what each person may see)

Search and filters are the endpoint's job (they differ per list); sorting is by a whitelisted
column, ties broken by a stable key, so pages never overlap. A page past the end is just empty.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Annotated, Any, Generic, Literal, TypeVar

from fastapi import Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import ColumnElement, Select, func, or_, select
from sqlalchemy.orm import Session

from app.core.errors import InvalidRequest

T = TypeVar("T")
PAGE_SIZES = (10, 25, 50, 100)


@dataclass(frozen=True)
class PageParams:
    page: int
    page_size: int
    q: str
    sort: str | None
    dir: Literal["asc", "desc"] | None

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.page_size

    @property
    def search(self) -> str:
        """The search text, lower-cased and trimmed ("" for none)."""
        return self.q.strip().lower()

    def like(self) -> str:
        """For SQL: a case-insensitive LIKE pattern for the search (escape \\ % _ are taken literally)."""
        s = self.search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        return f"%{s}%"


def paging(
    page: Annotated[int, Query(ge=1, description="1-based")] = 1,
    page_size: Annotated[int, Query(description=f"One of {PAGE_SIZES}")] = 25,
    q: Annotated[str, Query(max_length=200, description="Search text")] = "",
    sort: Annotated[str | None, Query(max_length=40, description="A column this list sorts by")] = None,
    dir: Annotated[Literal["asc", "desc"] | None, Query(description="Default: the column's natural order")] = None,
) -> PageParams:
    if page_size not in PAGE_SIZES:
        raise InvalidRequest(f"page_size is one of {', '.join(map(str, PAGE_SIZES))}.")
    return PageParams(page, page_size, q, sort, dir)


Paging = Annotated[PageParams, Depends(paging)]


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int = Field(description="Rows matching the search and filters, across all pages")
    page: int
    page_size: int


@dataclass(frozen=True)
class Col:
    """A sortable column: the SQL expression (page_query) or value function (page_list), and
    whether it starts largest/newest first."""

    key: Any
    desc: bool = False


def _choose(p: PageParams, columns: dict[str, Col], default: str) -> tuple[Col, bool]:
    name = p.sort or default
    col = columns.get(name)
    if col is None:
        raise InvalidRequest(f"sort is one of {', '.join(columns)}.")
    descending = (p.dir == "desc") if p.dir else col.desc
    return col, descending


def page_query(db: Session, query: Select, p: PageParams, columns: dict[str, Col], default: str,
               tiebreak: Any) -> tuple[list[Any], int]:
    """One page of an SQL query (rows as the query returns them) and the total count."""
    total = db.scalar(select(func.count()).select_from(query.order_by(None).subquery())) or 0
    col, descending = _choose(p, columns, default)
    order = col.key.desc() if descending else col.key.asc()
    blanks_last = col.key.is_(None).asc()  # blanks last, either direction
    rows = db.execute(query.order_by(blanks_last, order, tiebreak).offset(p.offset).limit(p.page_size)).all()
    return [r[0] if len(r) == 1 else r for r in rows], total


def _value_key(value: Any) -> tuple:
    if value is None or value == "":
        return (1, "")  # blanks last
    if isinstance(value, bool | int | float):
        return (0, value)
    return (0, str(value).casefold())


def page_list(items: Sequence[T], p: PageParams, columns: dict[str, Col], default: str,
              match: Callable[[T, str], bool] | None = None) -> tuple[list[T], int]:
    """One page of a list built in Python: searched with `match(item, search)`, sorted by a column."""
    s = p.search
    rows = [i for i in items if match(i, s)] if s and match else list(items)
    col, descending = _choose(p, columns, default)
    read: Callable[[T], Any] = col.key
    present = [i for i in rows if read(i) not in (None, "")]
    blank = [i for i in rows if read(i) in (None, "")]
    present.sort(key=lambda i: _value_key(read(i)), reverse=descending)
    ordered = present + blank
    return ordered[p.offset:p.offset + p.page_size], len(ordered)


def search_any(p: PageParams, *columns: Any) -> ColumnElement[bool]:
    """For SQL: any of the columns contains the search text (case-insensitive)."""
    return or_(*[func.lower(c).like(p.like(), escape="\\") for c in columns])


def page_of(items: list[Any], total: int, p: PageParams) -> dict[str, Any]:
    """The response body: Page[...]'s fields."""
    return {"items": items, "total": total, "page": p.page, "page_size": p.page_size}


def contains(search: str, *values: Any) -> bool:
    """For page_list's `match`: does any value contain the (lower-cased) search text?"""
    return any(search in str(v).lower() for v in values if v is not None)
