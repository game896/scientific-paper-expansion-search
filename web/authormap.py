import logging
import threading
import warnings
from pathlib import Path

import numpy as np

from pipeline.errors import PipelineError
from pipeline.state import State, load_state
from store import VectorStore
from web.names import normalize_name

log = logging.getLogger(__name__)

MIN_AUTHORS = 4
LINKS_PER_AUTHOR = 3  # each author is linked to its closest authors by meaning
NEIGHBORS = 15
LABELLED_AUTHORS = 10  # names written next to the largest points


class AuthorMap:
    """Authors placed by the meaning of their descriptions (UMAP), linked to their closest authors,
    with point size from the number of their papers in the database. Recomputed only when the data changes."""

    def __init__(self, store: VectorStore, state_path: Path) -> None:
        self._store = store
        self._state_path = state_path
        self._cache: tuple[tuple, dict] | None = None
        self._lock = threading.Lock()

    def data(self) -> dict | None:
        """{"nodes": [...], "links": [...]}, or None while there are too few authors with a description."""
        with self._lock:
            items = self._store.list_items("author")
            state_mtime = self._state_path.stat().st_mtime if self._state_path.exists() else 0
            key = (len(items), state_mtime)
            if self._cache and self._cache[0] == key:
                return self._cache[1]
            nodes, vectors = self._nodes(items, self._read_state())
            if len(nodes) < MIN_AUTHORS:
                return None
            matrix = np.array(vectors, dtype=float)
            matrix /= np.linalg.norm(matrix, axis=1, keepdims=True)
            coords = self._layout(matrix)
            for node, (x, y) in zip(nodes, coords):
                node["x"], node["y"] = float(x), float(y)
            for node in sorted(nodes, key=lambda n: -n["papers"])[:LABELLED_AUTHORS]:
                node["label"] = node["name"]
            result = {"nodes": nodes, "links": self._links(matrix)}
            self._cache = (key, result)
            return result

    def _read_state(self) -> State:
        try:
            return load_state(self._state_path)
        except PipelineError as exc:
            log.warning("State is unreadable: %s", exc)
            return State()

    @staticmethod
    def _nodes(items, state: State) -> tuple[list[dict], list[list[float]]]:
        """One point per normalized name ("Savić" and "Savic" are one author), sized by all their papers."""
        papers_by_name: dict[str, set[str]] = {}
        for entity in state.authors.values():
            papers_by_name.setdefault(normalize_name(entity.name), set()).update(entity.paper_ids)
        best: dict[str, object] = {}
        for item in items:
            key = normalize_name(str(item.metadata.get("name", item.id)))
            if key not in best or int(item.metadata.get("papers") or 0) > int(best[key].metadata.get("papers") or 0):
                best[key] = item
        nodes, vectors = [], []
        for key, item in best.items():
            papers = len(papers_by_name.get(key, ())) or int(item.metadata.get("papers") or 0)
            author_id = item.id.removeprefix("author:")
            nodes.append({"name": str(item.metadata.get("name", author_id)), "papers": papers,
                          "href": f"/author/{author_id}", "label": ""})
            vectors.append(item.vector)
        return nodes, vectors

    @staticmethod
    def _layout(matrix: np.ndarray) -> np.ndarray:
        import umap  # loads numba, which takes a few seconds

        # a fixed seed keeps the map the same between visits; UMAP warns that it then runs on one core
        warnings.filterwarnings("ignore", message="n_jobs value 1 overridden")
        n = len(matrix)
        reducer = umap.UMAP(n_components=2, n_neighbors=min(NEIGHBORS, n - 1), metric="cosine",
                            random_state=42, init="random" if n <= NEIGHBORS else "spectral")
        return reducer.fit_transform(matrix)

    @staticmethod
    def _links(matrix: np.ndarray) -> list[list]:
        similarity = matrix @ matrix.T
        np.fill_diagonal(similarity, -1.0)
        links = {}
        for i in range(len(matrix)):
            for j in np.argsort(-similarity[i])[:LINKS_PER_AUTHOR]:
                a, b = sorted((i, int(j)))
                links[(a, b)] = float(similarity[a, b])
        return [[a, b, round(s, 3)] for (a, b), s in links.items()]
