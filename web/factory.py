from fastapi import FastAPI

from config import Seed, Settings
from embeddings import create_embedder
from pipeline.factory import conference_talks
from sources import create_source
from store import create_store
from web.analysis import Analysis
from web.app import create_app


def create_web_app(settings: Settings, seed: Seed) -> FastAPI:
    embedder = create_embedder(settings)
    store = create_store(settings, embedder.model_name)
    analysis = Analysis(create_source(settings), store, settings.state_path, conference_talks(settings), settings.journals_since)
    return create_app(embedder, store, seed.field.name, settings.state_path, analysis)
