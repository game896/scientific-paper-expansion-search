import logging
import re
import time
import unicodedata

import httpx

from sources.errors import SourceError
from sources.models import AuthorRef, JournalRef, Paper

log = logging.getLogger(__name__)

BASE_URL = "https://api.openalex.org"
MAX_PAGE_SIZE = 200
RETRIES = 3
WORK_FIELDS = "id,doi,title,publication_year,publication_date,biblio,abstract_inverted_index,authorships,primary_location,topics,referenced_works"
IDS_PER_REQUEST = 50  # works fetched by id in one request
COMMON_TOPIC_WORDS = {"and", "are", "based", "between", "can", "does", "for", "from", "how", "into", "its", "model", "models",
                      "not", "over", "that", "the", "their", "these", "this", "under", "using", "via", "what", "when", "with"}


def _short_id(url: str | None) -> str:
    """OpenAlex ids come as full URLs; keep only the last part (e.g. W123)."""
    return (url or "").rsplit("/", 1)[-1]


def _abstract(inverted: dict[str, list[int]] | None) -> str:
    if not inverted:
        return ""
    positions = {pos: word for word, places in inverted.items() for pos in places}
    return " ".join(positions[i] for i in sorted(positions))


def _paper(raw: dict) -> Paper | None:
    title = raw.get("title")
    if not title:
        return None
    authors = [
        AuthorRef(source_id=_short_id(a["author"].get("id")), name=a["author"].get("display_name") or "")
        for a in raw.get("authorships") or []
        if a.get("author") and a["author"].get("id")
    ]
    venue = ((raw.get("primary_location") or {}).get("source")) or {}
    journal = (
        JournalRef(source_id=_short_id(venue["id"]), name=venue.get("display_name") or "", kind=venue.get("type") or "")
        if venue.get("id")
        else None
    )
    doi = raw.get("doi")
    biblio = raw.get("biblio") or {}
    return Paper(
        source_id=_short_id(raw.get("id")),
        title=title,
        abstract=_abstract(raw.get("abstract_inverted_index")),
        year=raw.get("publication_year"),
        doi=doi.removeprefix("https://doi.org/") if doi else None,
        authors=authors,
        journal=journal,
        topics=[t["display_name"] for t in raw.get("topics") or [] if t.get("display_name")],
        references=[_short_id(r) for r in raw.get("referenced_works") or []],
        published=raw.get("publication_date") or "",
        volume=str(biblio.get("volume") or ""),
        issue=str(biblio.get("issue") or ""),
    )


class OpenAlexSource:
    def __init__(self, email: str = "", api_key: str = "", client: httpx.Client | None = None) -> None:
        self._email = email
        self._api_key = api_key.strip()
        self._client = client or httpx.Client(base_url=BASE_URL, timeout=30.0)

    def _get(self, path: str, params: dict) -> dict:
        if self._email:
            params = {**params, "mailto": self._email}
        if self._api_key:
            params = {**params, "api_key": self._api_key}
        for attempt in range(1, RETRIES + 1):
            try:
                response = self._client.get(path, params=params)
                if response.status_code == 429 or response.status_code >= 500:
                    raise httpx.HTTPStatusError("retryable", request=response.request, response=response)
                response.raise_for_status()
                return response.json()
            except (httpx.TransportError, httpx.HTTPStatusError) as exc:
                # never log the exception text itself: it can contain the request URL, and with it the API key
                reason = f"HTTP {exc.response.status_code}" if isinstance(exc, httpx.HTTPStatusError) else type(exc).__name__
                log.warning("OpenAlex %s failed (attempt %d/%d): %s", path, attempt, RETRIES, reason)
                retryable = isinstance(exc, httpx.TransportError) or exc.response.status_code in (429, 500, 502, 503, 504)
                if not retryable or attempt == RETRIES:
                    raise SourceError("OpenAlex request failed. See the log for details.") from exc
                time.sleep(2**attempt)
        raise SourceError("OpenAlex request failed.")

    def _works(self, filters: str, search: str | None, since: str | None, limit: int, sort: str | None = None,
               until: str | None = None) -> list[Paper]:
        dates = [f"from_publication_date:{since}"] * bool(since) + [f"to_publication_date:{until}"] * bool(until)
        filters = ",".join([filters] * bool(filters) + dates)
        params: dict = {"per-page": min(limit, MAX_PAGE_SIZE), "select": WORK_FIELDS}
        if filters:
            params["filter"] = filters
        if search:
            params["search"] = search
        if sort:
            params["sort"] = sort
        data = self._get("/works", params)
        papers = [p for p in (_paper(raw) for raw in data.get("results", [])) if p]
        return papers[:limit]

    def works_by_people(self, names: list[str], topic: str, limit: int = 50) -> list[Paper]:
        # names go into the filter in quotes, so characters with a meaning there must not come through
        people = [re.sub(r'[|,:!"]', " ", name).strip() for name in names]
        plain = "".join(ch for ch in unicodedata.normalize("NFKD", topic) if not unicodedata.combining(ch)).lower()
        words = sorted(set(re.findall(r"[a-z]{3,}", plain)) - COMMON_TOPIC_WORDS)
        if not any(people) or not words:
            return []
        filters = "raw_author_name.search:" + "|".join(f'"{p}"' for p in people if p)
        return self._works(filters, search=" OR ".join(words), since=None, limit=limit)

    def works_in_journal(self, journal_id: str, since: str, limit: int = 50, until: str | None = None) -> list[Paper]:
        return self._works(f"primary_location.source.id:{journal_id}", search=None, since=since, limit=limit,
                           sort="publication_date:asc", until=until)

    def count_works(self, kind: str, id: str, since: str, until: str, with_abstract: bool = False) -> int:
        field = {"journal": "primary_location.source.id", "author": "author.id"}[kind]
        filters = f"{field}:{id},from_publication_date:{since},to_publication_date:{until}"
        if with_abstract:
            filters += ",has_abstract:true"
        return self._get("/works", {"filter": filters, "per-page": 1, "select": "id"})["meta"]["count"]

    def journal_kind(self, journal_id: str) -> str:
        return self._get(f"/sources/{journal_id}", {}).get("type") or ""

    def works_by_ids(self, ids: list[str]) -> list[Paper]:
        papers: list[Paper] = []
        for start in range(0, len(ids), IDS_PER_REQUEST):
            batch = ids[start:start + IDS_PER_REQUEST]
            papers += self._works("openalex_id:" + "|".join(batch), search=None, since=None, limit=len(batch))
        return papers
