import zlib

from sources.models import AuthorRef, JournalRef, Paper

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

    def works_by_ids(self, ids: list[str]) -> list[Paper]:
        return [_paper(100 + i, f"Fake referenced paper {paper_id}") for i, paper_id in enumerate(ids)]

    def works_by_people(self, names: list[str], topic: str, limit: int = 50) -> list[Paper]:
        # one work by the first person on exactly this topic, and one by somebody else
        n = 200 + zlib.crc32(topic.encode()) % 100000
        own = _paper(n, topic).model_copy(update={"abstract": topic, "authors": [AuthorRef(source_id=f"A{n}", name=names[0])]})
        return [_paper(n + 1, topic), own][:limit] if names else []

    def works_in_journal(self, journal_id: str, since: str, limit: int = 50, until: str | None = None) -> list[Paper]:
        # a few papers per period, dated inside it, all in volume 1 issue = the period's year
        base = zlib.crc32(f"{journal_id}{since}".encode()) % 100000
        day = until or since
        return [_paper(1000 + base + n, f"Fake paper {n} in {journal_id}, {since} to {day}").model_copy(
                    update={"published": day, "volume": "1", "issue": day[:4]}) for n in range(min(limit, 3))]

    def count_works(self, kind: str, id: str, since: str, until: str, with_abstract: bool = False) -> int:
        return 8 if with_abstract else 10

    def journal_kind(self, journal_id: str) -> str:
        return "journal"
