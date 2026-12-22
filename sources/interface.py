from typing import Protocol

from sources.models import AuthorMatch, Paper


class Source(Protocol):
    """Where papers come from. Implementations raise SourceError, never provider exceptions."""

    def find_paper_by_title(self, title: str) -> Paper | None: ...

    def find_author(self, name: str, affiliation: str = "") -> AuthorMatch | None:
        """The best profile for a name; an affiliation, when known, helps pick between people with the same name."""
        ...

    def works_by_author(self, author_id: str, since: str | None = None, limit: int = 50) -> list[Paper]: ...

    def search_works(self, query: str, since: str | None = None, limit: int = 50) -> list[Paper]: ...

    def works_in_journal(self, journal_id: str, since: str, limit: int = 50, until: str | None = None) -> list[Paper]:
        """Works published in this journal from `since` on (up to `until`, when given), newest first: its new issues."""
        ...

    def journal_kind(self, journal_id: str) -> str:
        """The kind of a venue ("journal", "repository", ...), for venues seen before it was recorded."""
        ...

    def works_by_ids(self, ids: list[str]) -> list[Paper]:
        """The works with these ids (for example the references of a paper); unknown ids are skipped."""
        ...
