import logging

from conference import ConferenceError, Talk, load_talks
from config import Seed, Settings
from embeddings import create_embedder
from enrich import Enricher
from llm import create_llm
from pipeline.runner import Pipeline
from sources import create_source
from store import create_store

log = logging.getLogger(__name__)


def conference_talks(settings: Settings) -> list[Talk]:
    try:
        return load_talks(settings.conference_export_url, settings.conference_path)
    except ConferenceError as exc:
        log.warning("Conference talks unavailable, falling back to seed.yaml: %s", exc)
        return []


def reference_texts(talks: list[Talk], seed: Seed) -> list[str]:
    """What belongs to the field: the abstracts of the conference talks, or the seed description without them."""
    return [f"{t.title}\n\n{t.abstract}" for t in talks if t.abstract] or [seed.field.description]


def create_pipeline(settings: Settings, seed: Seed) -> Pipeline:
    embedder = create_embedder(settings)
    talks = conference_talks(settings)
    return Pipeline(
        settings=settings,
        seed=seed,
        source=create_source(settings),
        embedder=embedder,
        store=create_store(settings, embedder.model_name),
        enricher=Enricher(create_llm(settings), seed.field.name, seed.field.description),
        state_path=settings.state_path,
        reference_texts=reference_texts(talks, seed),
        talks=talks,
    )
