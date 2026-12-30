import os
from pathlib import Path

from pydantic import BaseModel, ValidationError

from pipeline.errors import PipelineError


class EntityState(BaseModel):
    name: str
    paper_ids: list[str] = []
    kind: str = ""  # for venues: "journal", "repository", ... ("" when not known yet)


class FrontierEntry(BaseModel):
    """An accepted paper whose references have not been followed yet."""

    depth: int  # steps from a root paper (a paper of a conference talk or a new issue has depth 0)
    references: list[str]


class Selectivity(BaseModel):
    """How many candidates one source brought and what happened to them, summed over all runs."""

    fetched: int = 0  # candidates returned by the source
    known: int = 0  # already in the database
    no_abstract: int = 0  # skipped, no abstract
    judged: int = 0  # sent to the LLM because the score was in the grey zone
    accepted: int = 0
    rejected: int = 0

    @property
    def new(self) -> int:
        """Candidates that were not in the database yet: the ones the source really brought."""
        return self.fetched - self.known

    @property
    def rate(self) -> float:
        """Selectivity: share of the new candidates that entered the database."""
        return self.accepted / self.new if self.new else 0.0


class State(BaseModel):
    """What the pipeline must remember between runs. Relations between entities are NOT stored in the
    vector store; this only tracks which accepted papers an author/journal appeared in, to decide
    when to create their profile and whom to crawl next."""

    first_run: str | None = None  # journals are followed from this day on, unless JOURNALS_SINCE says otherwise
    authors: dict[str, EntityState] = {}
    journals: dict[str, EntityState] = {}
    frontier: dict[str, FrontierEntry] = {}  # paper item id -> references still to follow
    selectivity: dict[str, Selectivity] = {}  # source of candidates (talk, reference, ...) -> counts
    journal_checked: dict[str, str] = {}  # journal id -> date up to which its new issues were taken
    talk_papers: dict[str, str] = {}  # conference talk -> its paper in the database; the other talks are looked up again


def load_state(path: Path) -> State:
    if not path.exists():
        return State()
    try:
        return State.model_validate_json(path.read_text(encoding="utf-8"))
    except (ValidationError, OSError) as exc:
        raise PipelineError(f"State file {path} is unreadable. Fix or delete it (a delete means re-fetching).") from exc


def save_state(path: Path, state: State) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(state.model_dump_json(indent=1), encoding="utf-8")
    os.replace(tmp, path)
