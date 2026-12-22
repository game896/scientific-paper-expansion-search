from pydantic import BaseModel


class AuthorRef(BaseModel):
    source_id: str
    name: str


class JournalRef(BaseModel):
    """Where a paper was published. Not always a journal: kind is "journal", "repository" (e.g. a preprint
    server), "conference", "book series" and so on, as OpenAlex reports it."""

    source_id: str
    name: str
    kind: str = ""


class Paper(BaseModel):
    source_id: str
    title: str
    abstract: str = ""
    year: int | None = None
    doi: str | None = None
    authors: list[AuthorRef] = []
    journal: JournalRef | None = None
    topics: list[str] = []
    references: list[str] = []  # ids of the works this paper cites
    published: str = ""  # publication date, YYYY-MM-DD
    volume: str = ""
    issue: str = ""


class AuthorMatch(BaseModel):
    """An author found by name, with enough detail for a person to check the match."""

    source_id: str
    name: str
    works_count: int = 0
    institution: str = ""
