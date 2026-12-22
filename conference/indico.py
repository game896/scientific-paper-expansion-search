"""Talks of a conference published on Indico, read from its JSON export.

The export is saved to a file once, so later runs do not depend on the conference site.
"""

import html
import json
import logging
import re
from pathlib import Path

import httpx

from conference.models import Person, Talk

log = logging.getLogger(__name__)

USER_AGENT = "empg-collector/0.1 (research prototype)"


class ConferenceError(Exception):
    """The conference talks could not be read. The message is safe to show."""


def _plain(text: str | None) -> str:
    """Indico descriptions may contain HTML; keep only the text."""
    text = re.sub(r"<[^>]+>", " ", text or "")
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def _name(full_name: str) -> str:
    """Indico writes "Last, First"; the rest of the program uses "First Last"."""
    last, _, first = full_name.partition(",")
    return f"{first.strip()} {last.strip()}".strip() if first else full_name.strip()


def _talk(raw: dict) -> Talk:
    people = (raw.get("primaryauthors") or []) + (raw.get("coauthors") or []) + (raw.get("speakers") or [])
    authors: dict[str, Person] = {}
    for person in people:
        name = _name(person.get("fullName") or "")
        if name and name not in authors:
            authors[name] = Person(name=name, affiliation=(person.get("affiliation") or "").strip())
    return Talk(
        id=str(raw.get("db_id") or raw.get("id")),
        title=_plain(raw.get("title")),
        abstract=_plain(raw.get("description")),
        authors=list(authors.values()),
        keywords=[k for k in raw.get("keywords") or [] if k],
        url=raw.get("url") or "",
    )


def fetch_talks(export_url: str) -> list[Talk]:
    try:
        response = httpx.get(export_url, timeout=60.0, follow_redirects=True, headers={"User-Agent": USER_AGENT})
        response.raise_for_status()
        events = response.json().get("results") or []
    except (httpx.HTTPError, ValueError) as exc:
        log.warning("Reading the conference export failed: %s", exc)
        raise ConferenceError("The conference site could not be read. See the log for details.") from exc
    talks = [_talk(raw) for event in events for raw in event.get("contributions") or []]
    return [t for t in talks if t.title]


def load_talks(export_url: str, cache_path: Path, refresh: bool = False) -> list[Talk]:
    """Talks from the saved file; the conference site is read only the first time (or when refresh is asked)."""
    if cache_path.exists() and not refresh:
        return [Talk.model_validate(t) for t in json.loads(cache_path.read_text(encoding="utf-8"))]
    talks = fetch_talks(export_url)
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(json.dumps([t.model_dump() for t in talks], ensure_ascii=False, indent=1), encoding="utf-8")
    return talks
