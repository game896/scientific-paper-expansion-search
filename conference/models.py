from pydantic import BaseModel


class Person(BaseModel):
    name: str  # "First Last"
    affiliation: str = ""


class Talk(BaseModel):
    """One contribution to the conference: what the starting point of the collection is built from."""

    id: str
    title: str
    abstract: str
    authors: list[Person]
    keywords: list[str] = []
    url: str = ""
