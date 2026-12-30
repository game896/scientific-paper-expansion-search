from conference import Talk, load_talks
from config import Seed, Settings
from embeddings import create_embedder
from enrich import Enricher
from llm import create_llm
from pipeline.runner import Pipeline
from sources import create_source
from store import create_store


def conference_talks(settings: Settings) -> list[Talk]:
    """The conference everything starts from; raises ConferenceError when it cannot be read."""
    return load_talks(settings.conference_export_url, settings.conference_path)


def reference_texts(talks: list[Talk]) -> list[str]:
    """What belongs to the field: the abstracts of the conference talks."""
    return [f"{t.title}\n\n{t.abstract}" for t in talks if t.abstract]


def create_pipeline(settings: Settings, seed: Seed) -> Pipeline:
    embedder = create_embedder(settings)
    talks = conference_talks(settings)
    return Pipeline(
        settings=settings,
        source=create_source(settings),
        embedder=embedder,
        store=create_store(settings, embedder.model_name),
        enricher=Enricher(create_llm(settings), seed.field.name, seed.field.description),
        state_path=settings.state_path,
        reference_texts=reference_texts(talks),
        talks=talks,
    )
