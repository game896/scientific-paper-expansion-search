from fastapi import FastAPI

from config import Seed, Settings
from embeddings import create_embedder
from store import create_store
from web.app import create_app


def create_web_app(settings: Settings, seed: Seed) -> FastAPI:
    embedder = create_embedder(settings)
    return create_app(embedder, create_store(settings, embedder.model_name), seed.field.name, settings.state_path)
