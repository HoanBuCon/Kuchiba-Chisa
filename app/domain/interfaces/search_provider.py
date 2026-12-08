from typing import Protocol

from pydantic import BaseModel


class SearchResult(BaseModel):
    snippets: list[str]
    urls: list[str]
    provider: str

class ISearchProvider(Protocol):
    """
    Interface for a web search strategy.
    """
    @property
    def name(self) -> str:
        """Name of the search provider."""
        ...

    async def search(self, query: str, domains: tuple[str, ...] = ()) -> SearchResult | None:
        """
        Executes a web search for the given query, restricted to `domains` when given.
        Returns a SearchResult if successful and snippets were found, None otherwise.
        """
        ...
