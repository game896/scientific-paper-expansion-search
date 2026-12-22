import zlib

from sources.models import AuthorMatch, AuthorRef, JournalRef, Paper

_AUTHOR = AuthorRef(source_id="A1", name="Fake Author")
_JOURNAL = JournalRef(source_id="S1", name="Journal of Fake Psychology", kind="journal")


def _paper(n: int, title: str) -> Paper:
    return Paper(
        source_id=f"W{n}",
        title=title,
        abstract=f"Abstract of '{title}'. A formal model of decision making and response time.",
        year=2000 + n,
        doi=f"10.0000/fake.{n}",
        authors=[_AUTHOR],
        journal=_JOURNAL,
        topics=["Decision making", "Response time"],
        references=[f"W{n}0{i}" for i in range(1, 3)],
    )


class FakeSource:
    """Canned data so the pipeline can run without network access."""

    def find_paper_by_title(self, title: str) -> Paper | None:
        return _paper(1, title)

    def find_author(self, name: str, affiliation: str = "") -> AuthorMatch | None:
        return AuthorMatch(source_id="A1", name=name, works_count=10, institution="Fake University")

    def works_by_author(self, author_id: str, since: str | None = None, limit: int = 50) -> list[Paper]:
        return [_paper(n, f"Fake paper {n} by {author_id}") for n in range(2, min(limit, 4) + 2)]

    def search_works(self, query: str, since: str | None = None, limit: int = 50) -> list[Paper]:
        return [_paper(n, f"Fake paper {n} about {query}") for n in range(5, min(limit, 3) + 5)]

    def works_by_ids(self, ids: list[str]) -> list[Paper]:
        return [_paper(100 + i, f"Fake referenced paper {paper_id}") for i, paper_id in enumerate(ids)]

    def works_in_journal(self, journal_id: str, since: str, limit: int = 50, until: str | None = None) -> list[Paper]:
        # a few papers per period, dated inside it, all in volume 1 issue = the period's year
        base = zlib.crc32(f"{journal_id}{since}".encode()) % 100000
        day = until or since
        return [_paper(1000 + base + n, f"Fake paper {n} in {journal_id}, {since} to {day}").model_copy(
                    update={"published": day, "volume": "1", "issue": day[:4]}) for n in range(min(limit, 3))]

    def journal_kind(self, journal_id: str) -> str:
        return "journal"
