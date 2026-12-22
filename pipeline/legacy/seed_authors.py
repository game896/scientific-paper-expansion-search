"""The first way of growing the field, kept for comparison (SEED_SOURCE=yaml).

Start: the papers, authors and keywords in seed.yaml.
Growth: an author who appears in several accepted papers becomes a source of new papers.
The current way (conference talks, then references) lives in pipeline/runner.py.
"""

import logging
from collections.abc import Callable

from config import Seed
from sources import Paper, Source

log = logging.getLogger(__name__)

AUTHOR_WORKS_LIMIT = 50
KEYWORD_LIMIT = 50
EXPANSION_MIN_PAPERS = 3  # an author with this many accepted papers becomes a crawl target
EXPANSION_AUTHORS_PER_RUN = 20


class SeedAuthorGrowth:
    """Uses the pipeline's own filtering (`ingest`) and error handling (`guarded`), so only the
    choice of candidates differs from the current way."""

    def __init__(self, source: Source, seed: Seed, ingest: Callable, guarded: Callable) -> None:
        self._source = source
        self._seed = seed
        self._ingest = ingest
        self._guarded = guarded

    def collect(self, ctx) -> None:
        for seed_paper in self._seed.papers:
            if ctx.budget <= 0:
                return
            paper = self._guarded(ctx, lambda: self._source.find_paper_by_title(seed_paper.title))
            if paper:
                self._ingest(ctx, [paper], exempt=True)
        for author in self._seed.authors:
            if ctx.budget <= 0:
                return
            author_id = author.openalex_id
            if author_id is None:
                match = self._guarded(ctx, lambda: self._source.find_author(author.name))
                author_id = match.source_id if match else None
            if author_id is None:
                log.warning("Seed author %s was not found", author.name)
                continue
            ctx.seed_author_ids.add(author_id)
            self._fetch_author(ctx, author_id)
        for keyword in self._seed.keywords:
            if ctx.budget <= 0:
                return
            papers: list[Paper] | None = self._guarded(ctx, lambda: self._source.search_works(keyword, ctx.since, KEYWORD_LIMIT))
            if papers:
                log.info("Keyword '%s': %d candidates", keyword, len(papers))
                self._ingest(ctx, papers)

    def expand(self, ctx) -> None:
        """Crawl authors who showed up in several accepted papers."""
        fetched = set(ctx.state.fetched_authors)
        targets = sorted(
            (a for a, e in ctx.state.authors.items() if len(e.paper_ids) >= EXPANSION_MIN_PAPERS and a not in fetched),
            key=lambda a: -len(ctx.state.authors[a].paper_ids),
        )[:EXPANSION_AUTHORS_PER_RUN]
        for author_id in targets:
            if ctx.budget <= 0:
                return
            log.info("Expanding to author %s (%s)", ctx.state.authors[author_id].name, author_id)
            self._fetch_author(ctx, author_id)

    def _fetch_author(self, ctx, author_id: str) -> None:
        papers = self._guarded(ctx, lambda: self._source.works_by_author(author_id, ctx.since, AUTHOR_WORKS_LIMIT))
        if papers is None:
            return
        log.info("Author %s: %d candidates", author_id, len(papers))
        self._ingest(ctx, papers)
        if author_id not in ctx.state.fetched_authors:
            ctx.state.fetched_authors.append(author_id)
