import logging
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates

from embeddings import Embedder, EmbeddingError
from pipeline.errors import PipelineError
from pipeline.state import State, load_state
from sources import SourceError
from store import EntityType, Hit, StoreError, VectorStore
from web.analysis import Analysis
from web.authormap import AuthorMap, PaperMap
from web.names import normalize_name

log = logging.getLogger(__name__)

TEMPLATES = Path(__file__).parent / "templates"
TYPES: list[tuple[EntityType, str]] = [
    ("paper", "Papers"),
    ("author", "Authors"),
    ("journal", "Journals"),
    ("concept", "Concepts"),
]
RESULTS_PER_TYPE = 10
NEARBY_PER_TYPE = 10
MAX_QUERY_LENGTH = 300
MAX_NAME_MATCHES = 50


def _author_href(author_id: str) -> str:
    return f"/author/{author_id}"


def _paper_href(paper_id: str) -> str:
    return f"https://openalex.org/{paper_id.removeprefix('paper:')}"


def _card(rank: int, hit: Hit) -> dict:
    meta = hit.metadata
    details = [str(meta[k]) for k in ("year", "journal", "authors") if meta.get(k)]
    if meta.get("papers"):
        details.append(f"{meta['papers']} papers in the database")
    href = None
    if hit.type == "author":
        href = _author_href(hit.id.removeprefix("author:"))
    elif hit.type == "paper":
        href = _paper_href(hit.id)
    return {
        "rank": rank,
        "title": str(meta.get("title") or meta.get("name") or hit.id),
        "details": " · ".join(details),
        "score": hit.score,
        "href": href,
        "papers": int(meta.get("papers") or 0),
    }


def _merge_author_cards(cards: list[dict], limit: int, exclude_name: str | None = None) -> list[dict]:
    """Show authors whose names are equal after normalization ("Savić", "Savic") as one result.

    Cards come best first, so the first card of a name keeps its score, title and link; papers are summed.
    The database itself is not changed.
    """
    merged: dict[str, dict] = {}
    for card in cards:
        key = normalize_name(card["title"])
        if key == exclude_name:
            continue
        if key in merged:
            merged[key]["papers"] += card["papers"]
            merged[key]["merged"] += 1
        else:
            merged[key] = {**card, "merged": 1}
    result = list(merged.values())[:limit]
    for rank, card in enumerate(result, start=1):
        card["rank"] = rank
        card["details"] = f"{card['papers']} papers in the database" if card["papers"] else ""
        if card["merged"] > 1:
            card["details"] += f" · {card['merged']} records with the same name"
    return result


def create_app(embedder: Embedder, store: VectorStore, field_name: str, state_path: Path, analysis: Analysis) -> FastAPI:
    app = FastAPI(title=field_name, docs_url=None, redoc_url=None, openapi_url=None)
    templates = Jinja2Templates(directory=TEMPLATES)

    def page(request: Request, template: str, status_code: int = 200, **context) -> HTMLResponse:
        counts = {label: store.count(kind) for kind, label in TYPES}
        context = {"field": field_name, "counts": counts, "q": "", "name": "", **context}
        return templates.TemplateResponse(request, template, context, status_code=status_code)

    def read_state() -> State:
        """The collection bookkeeping: which accepted papers each author appeared in (exact, not by similarity)."""
        try:
            return load_state(state_path)
        except PipelineError as exc:
            log.warning("State is unreadable: %s", exc)
            return State()

    @app.get("/", response_class=HTMLResponse)
    def home(request: Request) -> HTMLResponse:
        return page(request, "search.html", groups=None, error=None)

    @app.get("/analysis", response_class=HTMLResponse)
    def analysis_page(request: Request) -> HTMLResponse:
        return page(request, "analysis.html")

    @app.get("/analysis/data")
    def analysis_data() -> JSONResponse:
        """Started from, fetched, accepted, and the share of each journal's and author's works in the database."""
        try:
            data = analysis.data()
        except (SourceError, StoreError, PipelineError) as exc:
            log.warning("Analysis failed: %s", exc)
            return JSONResponse({"message": "The numbers are temporarily unavailable. Please try again in a minute."}, status_code=503)
        return JSONResponse(data or {"message": "Nothing has been collected yet (run.bat)."})

    @app.get("/search", response_class=HTMLResponse)
    def search(request: Request, q: str = "") -> HTMLResponse:
        q = q.strip()[:MAX_QUERY_LENGTH]
        groups, error = None, None
        if q:
            try:
                vector = embedder.embed_query(q)
                groups = []
                for kind, label in TYPES:
                    if kind == "author":
                        # ask for more, since merging equal names can shrink the list
                        hits = store.search(vector, RESULTS_PER_TYPE * 2, kind)
                        cards = _merge_author_cards([_card(i, h) for i, h in enumerate(hits, start=1)], RESULTS_PER_TYPE)
                    else:
                        hits = store.search(vector, RESULTS_PER_TYPE, kind)
                        cards = [_card(i, h) for i, h in enumerate(hits, start=1)]
                    groups.append({"label": label, "cards": cards})
            except (EmbeddingError, StoreError) as exc:
                log.warning("Search failed: %s", exc)
                error = "Search is temporarily unavailable. Please try again in a minute."
        return page(request, "search.html", q=q, groups=groups, error=error)

    def name_groups(state: State) -> dict[str, list[str]]:
        """Author ids grouped by normalized name; records with the same name are shown as one author."""
        groups: dict[str, list[str]] = {}
        for author_id, entity in state.authors.items():
            groups.setdefault(normalize_name(entity.name), []).append(author_id)
        return groups

    @app.get("/authors", response_class=HTMLResponse)
    def authors_by_name(request: Request, name: str = "") -> HTMLResponse:
        """Exact search by name: every author seen in an accepted paper, matched on the normalized name."""
        name = name.strip()[:MAX_QUERY_LENGTH]
        matches = []
        if name:
            wanted = normalize_name(name)
            state = read_state()
            for key, ids in name_groups(state).items():
                if wanted not in key:
                    continue
                entities = sorted((state.authors[i] for i in ids), key=lambda e: -len(e.paper_ids))
                main_id = max(ids, key=lambda i: len(state.authors[i].paper_ids))
                papers = {p for e in entities for p in e.paper_ids}
                matches.append({"name": entities[0].name, "papers": len(papers), "records": len(ids),
                                "href": _author_href(main_id)})
            matches.sort(key=lambda m: (-m["papers"], m["name"]))
        return page(request, "authors.html", name=name, matches=matches[:MAX_NAME_MATCHES], total=len(matches))

    @app.get("/author/{author_id}", response_class=HTMLResponse)
    def author(request: Request, author_id: str) -> HTMLResponse:
        state = read_state()
        entity = state.authors.get(author_id)
        # every record whose name normalizes to the same form belongs to this page
        same_name = name_groups(state).get(normalize_name(entity.name), [author_id]) if entity else [author_id]
        same_name = [author_id] + [i for i in same_name if i != author_id]
        try:
            record = next((r for r in (store.get(f"author:{i}") for i in same_name) if r is not None), None)
            if entity is None and record is None:
                return page(request, "search.html", 404, groups=None, error="This author is not in the database.")
            paper_ids = list(dict.fromkeys(p for i in same_name for p in state.authors[i].paper_ids)) if entity else []
            papers = []
            for paper_id in paper_ids:
                item = store.get(paper_id)
                if item is not None:
                    papers.append({"title": item.metadata.get("title", paper_id), "year": item.metadata.get("year"),
                                   "journal": item.metadata.get("journal"), "href": _paper_href(paper_id)})
            papers.sort(key=lambda p: -(p["year"] or 0))
            display_name = entity.name if entity else str(record.metadata.get("name", author_id))
            nearby_authors, nearby_papers = [], []
            if record is not None:
                hits = store.search(record.vector, NEARBY_PER_TYPE * 2, "author")
                cards = [_card(i, h) for i, h in enumerate(hits, start=1)]
                nearby_authors = _merge_author_cards(cards, NEARBY_PER_TYPE, exclude_name=normalize_name(display_name))
                nearby_papers = [_card(i, h) for i, h in enumerate(store.search(record.vector, NEARBY_PER_TYPE, "paper"), start=1)]
        except StoreError as exc:
            log.warning("Author page failed: %s", exc)
            return page(request, "search.html", 503, groups=None, error="The database is temporarily unavailable.")
        return page(
            request,
            "author.html",
            author_name=display_name,
            records=len(same_name) if entity else 1,
            profile=record.text if record else None,
            papers=papers,
            nearby_authors=nearby_authors,
            nearby_papers=nearby_papers,
        )

    maps = {"authors": AuthorMap(store, state_path), "papers": PaperMap(store, state_path)}

    @app.get("/map", response_class=HTMLResponse)
    def map_page(request: Request) -> HTMLResponse:
        return page(request, "map.html")

    @app.get("/map/data")
    def map_data(kind: str = "authors") -> JSONResponse:
        chosen = maps.get(kind)
        if chosen is None:
            return JSONResponse({"nodes": None, "message": "Unknown map."}, status_code=404)
        try:
            data = chosen.data()
        except StoreError as exc:
            log.warning("Map of %s failed: %s", kind, exc)
            return JSONResponse({"nodes": None, "message": "The database is temporarily unavailable."}, status_code=503)
        if data is None:
            return JSONResponse({"nodes": None, "message": f"Not enough {kind} in the database yet."})
        return JSONResponse(data)

    return app
