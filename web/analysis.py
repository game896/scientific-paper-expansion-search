"""Numbers for the Analysis page: how much was started from, fetched and accepted, and what share of everything
the journals and authors published in the period is in the database.

The totals are only counted in OpenAlex; none of those works is downloaded and authors are not a way to grow.
"""

import json
import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

from conference import Talk
from pipeline.state import load_state
from pipeline.talks import person_key
from sources import Source
from store import VectorStore

log = logging.getLogger(__name__)

MIN_AUTHOR_PAPERS = 2  # authors with fewer papers are listed only when they gave one of the matched talks
MIN_JOURNAL_PAPERS = 3
PARALLEL_REQUESTS = 4


class Analysis:
    """Counted again only after a collection run (or on a new day); otherwise read from a file next to the state."""

    def __init__(self, source: Source, store: VectorStore, state_path: Path, talks: list[Talk], since: date | None) -> None:
        self._source = source
        self._store = store
        self._state_path = state_path
        self._talks = talks
        self._since = since
        self._path = state_path.parent / "analysis.json"
        self._lock = threading.Lock()

    def data(self) -> dict | None:
        """The numbers, or None while nothing has been collected. Raises SourceError and StoreError."""
        with self._lock:
            if not self._state_path.exists():
                return None
            key = f"{self._state_path.stat().st_mtime} {date.today()} {self._since}"
            try:
                saved = json.loads(self._path.read_text(encoding="utf-8"))
                if saved["key"] == key:
                    return saved
            except (OSError, ValueError, KeyError):
                pass
            result = {"key": key, **self._compute()}
            self._path.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
            return result

    def _compute(self) -> dict:
        state = load_state(self._state_path)
        today = date.today().isoformat()
        since = self._since.isoformat() if self._since else state.first_run or today
        papers = {p.id: p.metadata for p in self._store.list_items("paper")}

        def in_database(paper_ids: list[str], until: str = today) -> int:
            return sum(since <= str(papers[p].get("published", "")) <= until for p in set(paper_ids) if p in papers)

        journals = []
        for journal_id, entity in state.journals.items():
            if entity.kind != "journal" or len(entity.paper_ids) < MIN_JOURNAL_PAPERS:
                continue
            # a journal is read gradually, so its share is measured on the part read so far
            until = state.journal_checked.get(journal_id)
            journals.append({"id": journal_id, "name": entity.name, "all": len(set(entity.paper_ids)), "until": until,
                             "accepted": in_database(entity.paper_ids, until or today)})

        talk_people = {person_key(p.name) for t in self._talks if t.id in state.talk_papers for p in t.authors}
        talk_papers = set(state.talk_papers.values())
        authors = []
        for author_id, entity in state.authors.items():
            gave_talk = bool(talk_papers & set(entity.paper_ids)) and person_key(entity.name) in talk_people
            if len(entity.paper_ids) >= MIN_AUTHOR_PAPERS or gave_talk:
                authors.append({"id": author_id, "name": entity.name, "all": len(set(entity.paper_ids)), "talk": gave_talk,
                                "accepted": in_database(entity.paper_ids)})

        def count_journal(row: dict) -> None:
            row["published"] = self._source.count_works("journal", row["id"], since, today)
            if row["until"]:
                row["read"] = self._source.count_works("journal", row["id"], since, row["until"])
                row["with_abstract"] = self._source.count_works("journal", row["id"], since, row["until"], with_abstract=True)

        def count_author(row: dict) -> None:
            row["published"] = self._source.count_works("author", row["id"], since, today)

        with ThreadPoolExecutor(PARALLEL_REQUESTS) as pool:
            list(pool.map(count_journal, journals))
            list(pool.map(count_author, authors))

        return {
            "since": since,
            "counted_on": today,
            "talks": len(self._talks),
            "talks_found": len(state.talk_papers),
            "papers": len(papers),
            "sources": {name: {**s.model_dump(), "new": s.new, "rate": s.rate} for name, s in state.selectivity.items()},
            "timeline": sorted([str(m["published"])[:7], str(m.get("source", ""))] for m in papers.values() if m.get("published")),
            "journals": sorted(journals, key=lambda j: (j["until"] is None, -j["accepted"], -j["all"])),
            "authors": sorted(authors, key=lambda a: (-a["accepted"], -a["all"], a["name"])),
        }
