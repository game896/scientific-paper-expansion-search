import logging
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from embeddings import Embedder, EmbeddingError
from store import EntityType, Hit, StoreError, VectorStore

log = logging.getLogger(__name__)

TEMPLATES = Path(__file__).parent / "templates"
TYPES: list[tuple[EntityType, str]] = [
    ("paper", "Papers"),
    ("author", "Authors"),
    ("journal", "Journals"),
    ("concept", "Concepts"),
]
RESULTS_PER_TYPE = 10
MAX_QUERY_LENGTH = 300
SNIPPET_LENGTH = 260


def _card(rank: int, hit: Hit) -> dict:
    meta = hit.metadata
    title = str(meta.get("title") or meta.get("name") or hit.id)
    details = [str(meta[k]) for k in ("year", "journal", "authors") if meta.get(k)]
    if meta.get("papers"):
        details.append(f"{meta['papers']} papers in the database")
    # a paper's text starts with its title; show only the abstract part
    snippet = hit.text.split("\n\n", 1)[1] if hit.type == "paper" and "\n\n" in hit.text else ("" if hit.type == "paper" else hit.text)
    if len(snippet) > SNIPPET_LENGTH:
        snippet = snippet[:SNIPPET_LENGTH].rstrip() + "..."
    return {"rank": rank, "title": title, "details": " · ".join(details), "snippet": snippet, "score": hit.score}


def create_app(embedder: Embedder, store: VectorStore, field_name: str) -> FastAPI:
    app = FastAPI(title=field_name, docs_url=None, redoc_url=None, openapi_url=None)
    templates = Jinja2Templates(directory=TEMPLATES)

    def page(request: Request, name: str, **context) -> HTMLResponse:
        counts = {label: store.count(kind) for kind, label in TYPES}
        return templates.TemplateResponse(request, name, {"field": field_name, "counts": counts, **context})

    @app.get("/", response_class=HTMLResponse)
    def home(request: Request) -> HTMLResponse:
        return page(request, "search.html", q="", groups=None, error=None)

    @app.get("/search", response_class=HTMLResponse)
    def search(request: Request, q: str = "") -> HTMLResponse:
        q = q.strip()[:MAX_QUERY_LENGTH]
        groups, error = None, None
        if q:
            try:
                vector = embedder.embed_query(q)
                groups = [
                    {
                        "label": label,
                        "cards": [_card(i, h) for i, h in enumerate(store.search(vector, RESULTS_PER_TYPE, kind), start=1)],
                    }
                    for kind, label in TYPES
                ]
            except (EmbeddingError, StoreError) as exc:
                log.warning("Search failed: %s", exc)
                error = "Search is temporarily unavailable. Please try again in a minute."
        return page(request, "search.html", q=q, groups=groups, error=error)

    return app
