from pathlib import Path

import yaml
from pydantic import BaseModel, ValidationError


class SeedError(Exception):
    """Raised with a readable message when seed.yaml is missing or invalid."""


class FieldInfo(BaseModel):
    name: str
    description: str


class Seed(BaseModel):
    """The field the collection is about; used in the questions to Gemini and as the title of the site."""

    field: FieldInfo


def load_seed(path: Path) -> Seed:
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise SeedError(f"Seed file not found: {path}") from exc
    except yaml.YAMLError as exc:
        raise SeedError(f"Seed file {path} is not valid YAML: {exc}") from exc
    try:
        return Seed.model_validate(raw)
    except ValidationError as exc:
        lines = [f"- {'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors()]
        raise SeedError(f"Invalid seed file {path}:\n" + "\n".join(lines)) from exc
