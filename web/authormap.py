import logging
import threading
import warnings
from pathlib import Path

import numpy as np

from pipeline.errors import PipelineError
from pipeline.state import State, load_state
from store import Item, VectorStore
from web.names import normalize_name

log = logging.getLogger(__name__)

MIN_POINTS = 4
LINKS_PER_POINT = 3  # each point is linked to its closest points by meaning
NEIGHBORS = 15
LABELLED_AUTHORS = 10  # names written next to the largest points


class _Map:
    """Points placed by the meaning of their vectors (UMAP) and linked to their closest points.
    Recomputed only when the data changes. Subclasses say which records become points and what their
    `value` is (the number the slider on the map filters by)."""

    kind = ""

    def __init__(self, store: VectorStore, state_path: Path) -> None:
        self._store = store
        self._state_path = state_path
        self._cache: tuple[tuple, dict] | None = None
        self._lock = threading.Lock()

    def data(self) -> dict | None:
        """{"nodes": [...], "links": [...]}, or None while there are too few points."""
        with self._lock:
            items = self._store.list_items(self.kind)
            state_mtime = self._state_path.stat().st_mtime if self._state_path.exists() else 0
            key = (len(items), state_mtime)
            if self._cache and self._cache[0] == key:
                return self._cache[1]
            nodes, vectors = self._nodes(items, self._read_state())
            if len(nodes) < MIN_POINTS:
                return None
            matrix = np.array(vectors, dtype=float)
            matrix /= np.linalg.norm(matrix, axis=1, keepdims=True)
            for node, (x, y) in zip(nodes, _layout(matrix)):
                node["x"], node["y"] = float(x), float(y)
            self._label(nodes)
            result = {"nodes": nodes, "links": _links(matrix)}
            self._cache = (key, result)
            return result

    def _read_state(self) -> State:
        try:
            return load_state(self._state_path)
        except PipelineError as exc:
            log.warning("State is unreadable: %s", exc)
            return State()

    def _nodes(self, items: list[Item], state: State) -> tuple[list[dict], list[list[float]]]:
        raise NotImplementedError

    def _label(self, nodes: list[dict]) -> None:
        """Write names next to some points; none by default."""


class AuthorMap(_Map):
    """Authors, sized by the number of their papers in the database (the slider's value)."""

    kind = "author"

    def _nodes(self, items: list[Item], state: State) -> tuple[list[dict], list[list[float]]]:
        """One point per normalized name ("Savić" and "Savic" are one author), sized by all their papers."""
        papers_by_name: dict[str, set[str]] = {}
        for entity in state.authors.values():
            papers_by_name.setdefault(normalize_name(entity.name), set()).update(entity.paper_ids)
        best: dict[str, Item] = {}
        for item in items:
            key = normalize_name(str(item.metadata.get("name", item.id)))
            if key not in best or int(item.metadata.get("papers") or 0) > int(best[key].metadata.get("papers") or 0):
                best[key] = item
        nodes, vectors = [], []
        for key, item in best.items():
            papers = len(papers_by_name.get(key, ())) or int(item.metadata.get("papers") or 0)
            author_id = item.id.removeprefix("author:")
            nodes.append({"name": str(item.metadata.get("name", author_id)), "value": papers,
                          "href": f"/author/{author_id}", "label": ""})
            vectors.append(item.vector)
        return nodes, vectors

    def _label(self, nodes: list[dict]) -> None:
        for node in sorted(nodes, key=lambda n: -n["value"])[:LABELLED_AUTHORS]:
            node["label"] = node["name"]


class PaperMap(_Map):
    """Papers, with their relevance score (the slider's value); a click opens the paper on OpenAlex."""

    kind = "paper"

    def _nodes(self, items: list[Item], state: State) -> tuple[list[dict], list[list[float]]]:
        nodes, vectors = [], []
        for item in items:
            meta = item.metadata
            year = f" ({meta['year']})" if meta.get("year") else ""
            nodes.append({"name": f"{meta.get('title', item.id)}{year}", "value": float(meta.get("relevance") or 0),
                          "href": f"https://openalex.org/{item.id.removeprefix('paper:')}", "label": ""})
            vectors.append(item.vector)
        return nodes, vectors


def _layout(matrix: np.ndarray) -> np.ndarray:
    import umap  # loads numba, which takes a few seconds

    # a fixed seed keeps the map the same between visits; UMAP warns that it then runs on one core
    warnings.filterwarnings("ignore", message="n_jobs value 1 overridden")
    n = len(matrix)
    reducer = umap.UMAP(n_components=2, n_neighbors=min(NEIGHBORS, n - 1), metric="cosine",
                        random_state=42, init="random" if n <= NEIGHBORS else "spectral")
    return reducer.fit_transform(matrix)


def _links(matrix: np.ndarray) -> list[list]:
    similarity = matrix @ matrix.T
    np.fill_diagonal(similarity, -1.0)
    links = {}
    for i in range(len(matrix)):
        for j in np.argsort(-similarity[i])[:LINKS_PER_POINT]:
            a, b = sorted((i, int(j)))
            links[(a, b)] = float(similarity[a, b])
    return [[a, b, round(s, 3)] for (a, b), s in links.items()]
