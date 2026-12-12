"""Pages of a list operation. Iterating a page walks every item of every following page."""

from typing import Any, AsyncIterator, Awaitable, Callable, Dict, Generic, Iterator, List, Optional, TypeVar

from pydantic import Field, PrivateAttr
from typing_extensions import Self

from ._errors import ClickAmbassadorError
from ._models import Model

T = TypeVar("T")


class PageInfo(Model):
    """The ``pagination`` object. The API has three shapes; the fields a list does not use are ``None``.

    ``limit``/``offset``/``total``, ``limit``/``offset``/``has_more``, or ``page``/``page_size``/``has_more``.
    """

    limit: Optional[int] = None
    offset: Optional[int] = None
    total: Optional[int] = None
    has_more: Optional[bool] = Field(default=None, alias="hasMore")
    page: Optional[int] = None
    page_size: Optional[int] = Field(default=None, alias="pageSize")


class _BasePage(Model, Generic[T]):
    data: List[T]
    pagination: PageInfo

    _fetch: Any = PrivateAttr(default=None)
    _query: Dict[str, Any] = PrivateAttr(default_factory=dict)
    _page_param: Optional[str] = PrivateAttr(default=None)

    def _bind(self, fetch: Callable[[Dict[str, Any]], Any], query: Dict[str, Any], page_param: Optional[str]) -> None:
        self._fetch, self._query, self._page_param = fetch, query, page_param

    def has_next_page(self) -> bool:
        if not self.data:
            return False
        p = self.pagination
        if p.has_more is not None:
            return p.has_more
        if p.total is not None and p.offset is not None:
            return p.offset + len(self.data) < p.total
        # No total and no hasMore (disputes.list): a full page may have a successor.
        return bool(p.limit) and len(self.data) >= (p.limit or 0)

    def _next_query(self) -> Dict[str, Any]:
        if not self.has_next_page() or self._fetch is None:
            raise ClickAmbassadorError("There is no next page")
        p = self.pagination
        if self._page_param:
            current = p.page or self._query.get(self._page_param)
            if not current:
                current = p.offset // p.limit + 1 if p.limit and p.offset is not None else 1
            return {**self._query, self._page_param: int(current) + 1}
        offset = p.offset if p.offset is not None else int(self._query.get("offset") or 0)
        return {**self._query, "offset": offset + len(self.data)}


class SyncPage(_BasePage[T]):
    """One page. ``for item in page`` yields this page's items and then fetches the following pages."""

    def next_page(self) -> Self:
        fetch: Callable[[Dict[str, Any]], Self] = self._fetch
        return fetch(self._next_query())

    def iter_pages(self) -> Iterator[Self]:
        page = self
        while True:
            yield page
            if not page.has_next_page():
                return
            page = page.next_page()

    def __iter__(self) -> Iterator[T]:  # type: ignore[override]
        for page in self.iter_pages():
            yield from page.data


class AsyncPage(_BasePage[T]):
    """One page. ``async for item in page`` yields this page's items and then fetches the following pages."""

    async def next_page(self) -> Self:
        fetch: Callable[[Dict[str, Any]], Awaitable[Self]] = self._fetch
        return await fetch(self._next_query())

    async def iter_pages(self) -> AsyncIterator[Self]:
        page = self
        while True:
            yield page
            if not page.has_next_page():
                return
            page = await page.next_page()

    async def __aiter__(self) -> AsyncIterator[T]:
        async for page in self.iter_pages():
            for item in page.data:
                yield item
