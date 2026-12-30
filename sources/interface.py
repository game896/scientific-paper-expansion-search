from typing import Literal, Protocol

from sources.models import Paper


class Source(Protocol):
    """Where papers come from. Implementations raise SourceError, never provider exceptions."""

    def works_by_people(self, names: list[str], topic: str, limit: int = 50) -> list[Paper]:
        """Works with at least one of these people among the authors, closest to the topic first."""
        ...

    def works_in_journal(self, journal_id: str, since: str, limit: int = 50, until: str | None = None) -> list[Paper]:
        """Works published in this journal from `since` on (up to `until`, when given): its new issues,
        oldest first."""
        ...

    def count_works(self, kind: Literal["journal", "author"], id: str, since: str, until: str, with_abstract: bool = False) -> int:
        """How many works a journal or an author published between two days; nothing is downloaded."""
        ...

    def journal_kind(self, journal_id: str) -> str:
        """The kind of a venue ("journal", "repository", ...), for venues seen before it was recorded."""
        ...

    def works_by_ids(self, ids: list[str]) -> list[Paper]:
        """The works with these ids (for example the references of a paper); unknown ids are skipped."""
        ...
