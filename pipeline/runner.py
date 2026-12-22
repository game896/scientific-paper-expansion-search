import hashlib
import json
import logging
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

from conference import Talk
from config import Seed, Settings
from embeddings import Embedder
from enrich import Enricher
from llm import LLMError
from pipeline.legacy import SeedAuthorGrowth
from pipeline.relevance import RelevanceFilter
from pipeline.report import RunReport
from pipeline.state import EntityState, FrontierEntry, Selectivity, State, load_state, save_state
from sources import Paper, Source, SourceError
from store import Item, VectorStore

log = logging.getLogger(__name__)

TALK_SEARCH_LIMIT = 1  # the one work closest to a talk's title (often the talk's own paper or a close one)
MAX_DEPTH = 2  # references are followed at most this many steps from a root
REFERENCES_PER_PAPER = 50  # referenced works taken from one paper
JOURNAL_MIN_PAPERS = 3  # accepted papers a journal needs before its new issues are followed
JOURNALS_PER_RUN = 10
JOURNAL_WORKS_PER_RUN = 50  # newest works taken from one journal in one run
JOURNAL_FIRST_LOOKBACK_DAYS = 365  # how far back the first look at a journal goes
START_PAPERS = 100  # trial: papers taken from the start journal's start year
MIN_AUTHOR_PAPERS = 2  # authors seen less often get no profile (seed authors always do)
MIN_JOURNAL_PAPERS = 3
PROGRESS_EVERY = 25


def paper_item_id(paper: Paper) -> str:
    return f"paper:{paper.source_id}"


def _today() -> str:
    return date.today().isoformat()


def _paper_text(paper: Paper) -> str:
    return f"{paper.title}\n\n{paper.abstract}" if paper.abstract else paper.title


@dataclass
class _Run:
    state: State
    report: RunReport
    relevance: RelevanceFilter
    budget: int
    since: str | None
    today: date = field(default_factory=date.today)  # a past date in the trial
    seed_author_ids: set[str] = field(default_factory=set)
    seen: set[str] = field(default_factory=set)


class Pipeline:
    def __init__(
        self,
        settings: Settings,
        seed: Seed,
        source: Source,
        embedder: Embedder,
        store: VectorStore,
        enricher: Enricher,
        state_path: Path,
        reference_texts: list[str],
        talks: list[Talk],
    ) -> None:
        self._settings = settings
        self._seed = seed
        self._source = source
        self._embedder = embedder
        self._store = store
        self._enricher = enricher
        self._state_path = state_path
        self._reference_texts = reference_texts  # what "belongs to the field" is measured against
        self._talks = talks  # the conference the collection starts from

    def run(self, limit: int | None = None, today: date | None = None) -> RunReport:
        """One collection run. `today` replaces the real date, so the trial can replay past years."""
        threshold = self._settings.relevance_threshold
        floor = self._settings.relevance_floor
        reference_vectors = self._reference_vectors()
        room = self._settings.max_papers - self._store.count("paper")
        state = load_state(self._state_path)
        ctx = _Run(
            state=state,
            report=RunReport(threshold=threshold, floor=floor),
            relevance=RelevanceFilter(reference_vectors, threshold, floor),
            budget=max(0, min(room, limit) if limit else room),
            since=state.last_run,
            today=today or date.today(),
        )
        try:
            if self._settings.seed_source == "journal":  # the trial: one journal's year, then new issues only
                self._collect_start_journal(ctx)
                self._follow_journals(ctx)
            elif self._starts_from_conference():
                self._collect_conference(ctx)
                self._follow_journals(ctx)
                self._expand_references(ctx)
            else:
                old_way = SeedAuthorGrowth(self._source, self._seed, self._ingest, self._guarded)
                old_way.collect(ctx)
                old_way.expand(ctx)
            self._build_entities(ctx)
        finally:
            if ctx.budget > 0:  # only a complete run may move the "since" date forward
                state.last_run = ctx.today.isoformat()
            save_state(self._state_path, state)
        ctx.report.budget_exhausted = ctx.budget <= 0
        return ctx.report

    def _reference_vectors(self) -> list[list[float]]:
        """Vectors of the conference abstracts, embedded once and kept in a file next to the state:
        the abstracts do not change, and embedding them again in every run used up the daily Gemini quota."""
        path = self._state_path.parent / "reference_vectors.json"
        key = hashlib.sha256("\n\n".join([self._embedder.model_name, *self._reference_texts]).encode()).hexdigest()
        try:
            cached = json.loads(path.read_text(encoding="utf-8"))
            if cached.get("key") == key:
                return cached["vectors"]
        except (OSError, ValueError):
            pass
        vectors = self._embedder.embed_documents(self._reference_texts)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"key": key, "vectors": vectors}), encoding="utf-8")
        return vectors

    # ---- collecting candidates -------------------------------------------------

    def _starts_from_conference(self) -> bool:
        return self._settings.seed_source == "conference" and bool(self._talks)

    def _collect_conference(self, ctx: _Run) -> None:
        """Roots: for each conference talk, the published work closest to its title (talks have no references).

        Each talk is searched once. Searching it again in later runs only brings newer papers with a similar
        title, not the talk's own work; what is new comes through the journals instead.
        """
        for talk in self._talks:
            if ctx.budget <= 0:
                return
            if talk.id in ctx.state.talks_searched:
                continue
            papers = self._guarded(ctx, lambda: self._source.search_works(talk.title, None, TALK_SEARCH_LIMIT))
            if papers is None:
                continue  # source error: try this talk again next run
            if papers:
                self._ingest(ctx, papers, depth=0, source="talk")
            if ctx.budget > 0:  # its candidate was fully handled
                ctx.state.talks_searched.append(talk.id)

    def _collect_start_journal(self, ctx: _Run) -> None:
        """Trial start: the papers the start journal published in the start year (once). From then on the
        journal is followed like any other, from the end of that year."""
        journal_id, year = self._settings.start_journal_id, self._settings.start_year
        if not journal_id or journal_id in ctx.state.journal_checked:
            return
        papers = self._guarded(ctx, lambda: self._source.works_in_journal(journal_id, f"{year}-01-01", START_PAPERS, f"{year}-12-31"))
        if papers is None:
            return
        log.info("Start: %d papers of %s from %d", len(papers), journal_id, year)
        self._ingest(ctx, papers, source="start")
        if ctx.budget > 0:
            ctx.state.journal_checked[journal_id] = f"{year}-12-31"

    def _follow_journals(self, ctx: _Run) -> None:
        """Growth forward in time: the new issues of the journals the field is published in.

        References only lead to older work; this is what brings in what appears after the conference.
        The works a journal published since its last check become new roots (depth 0), so their own
        references are followed too, and each of them passes the same relevance check.
        """
        for journal_id in self._journals_to_follow(ctx):
            if ctx.budget <= 0:
                return
            first_look = (ctx.today - timedelta(days=JOURNAL_FIRST_LOOKBACK_DAYS)).isoformat()
            since = ctx.state.journal_checked.get(journal_id, first_look)
            if since >= ctx.today.isoformat():
                continue
            papers = self._guarded(ctx, lambda: self._source.works_in_journal(
                journal_id, since, JOURNAL_WORKS_PER_RUN, ctx.today.isoformat()))
            if papers is None:
                continue
            name = ctx.state.journals[journal_id].name if journal_id in ctx.state.journals else journal_id
            log.info("New issues of %s, %s to %s: %d candidates", name, since, ctx.today, len(papers))
            self._ingest(ctx, papers, depth=0, source="journal")
            if ctx.budget > 0:  # all of them were looked at; otherwise the next run starts again from the same date
                ctx.state.journal_checked[journal_id] = ctx.today.isoformat()

    def _journals_to_follow(self, ctx: _Run) -> list[str]:
        """Venues that are real journals (not preprint servers or repositories), with at least JOURNAL_MIN_PAPERS
        accepted papers whose mean relevance is at least halfway between the two thresholds. Largest first."""
        min_mean = (ctx.relevance.reject_below + ctx.relevance.accept_at) / 2
        start = self._settings.start_journal_id if self._settings.seed_source == "journal" else ""
        chosen = [start] if start in ctx.state.journal_checked else []
        for journal_id, entity in sorted(ctx.state.journals.items(), key=lambda j: -len(j[1].paper_ids)):
            if journal_id == start or len(entity.paper_ids) < JOURNAL_MIN_PAPERS:
                continue
            if not entity.kind:  # recorded before the kind was kept
                kind = self._guarded(ctx, lambda: self._source.journal_kind(journal_id))
                if kind is None:
                    continue
                entity.kind = kind
            if entity.kind != "journal":
                continue
            items = [self._store.get(p) for p in entity.paper_ids]
            scores = [float(i.metadata.get("relevance", 0)) for i in items if i is not None]
            if scores and sum(scores) / len(scores) >= min_mean:
                chosen.append(journal_id)
            if len(chosen) == JOURNALS_PER_RUN:
                break
        return chosen

    def _expand_references(self, ctx: _Run) -> None:
        """The autonomous growth: follow the references of accepted papers, nearest to the roots first.

        Only backwards (what a paper cites), at most MAX_DEPTH steps from a root, and every referenced
        work passes the same relevance check before it enters.
        """
        frontier = ctx.state.frontier
        while frontier and ctx.budget > 0:
            paper_id = min(frontier, key=lambda p: frontier[p].depth)
            entry = frontier.pop(paper_id)
            wanted = [r for r in entry.references if f"paper:{r}" not in ctx.seen][:REFERENCES_PER_PAPER]
            known = self._store.existing_ids([f"paper:{r}" for r in wanted])
            wanted = [r for r in wanted if f"paper:{r}" not in known]
            if not wanted:
                continue
            papers = self._guarded(ctx, lambda: self._source.works_by_ids(wanted))
            if papers is None:
                frontier[paper_id] = entry  # try this paper again next run
                return
            log.info("References of %s (depth %d): %d candidates", paper_id, entry.depth, len(papers))
            self._ingest(ctx, papers, depth=entry.depth + 1, source="reference")

    def _guarded(self, ctx: _Run, call):
        try:
            return call()
        except SourceError as exc:
            log.warning("Source error, skipping: %s", exc)
            ctx.report.source_errors += 1
            return None

    # ---- filter and store ---------------------------------------------------------

    def _count(self, ctx: _Run, source: str, field: str, n: int = 1) -> None:
        """Selectivity bookkeeping: for this run (report) and summed over all runs (state)."""
        for counts in (ctx.report.by_source, ctx.state.selectivity):
            entry = counts.setdefault(source, Selectivity())
            setattr(entry, field, getattr(entry, field) + n)

    def _ingest(self, ctx: _Run, papers: list[Paper], exempt: bool = False, depth: int | None = None,
                source: str = "seed") -> None:
        """Filter and store candidates. `depth` (steps from a conference root) is given when growing by references;
        `source` says where the candidates came from, for the selectivity counts."""
        report = ctx.report
        unique = [p for p in papers if paper_item_id(p) not in ctx.seen]
        ctx.seen.update(paper_item_id(p) for p in unique)
        report.fetched += len(unique)
        self._count(ctx, source, "fetched", len(unique))
        known = self._store.existing_ids([paper_item_id(p) for p in unique])
        fresh = [p for p in unique if paper_item_id(p) not in known]
        report.duplicates += len(unique) - len(fresh)
        self._count(ctx, source, "known", len(unique) - len(fresh))
        if not exempt:
            # entry condition: a paper must have an abstract, so it can be judged and searched by its content
            with_abstract = [p for p in fresh if p.abstract.strip()]
            report.no_abstract += len(fresh) - len(with_abstract)
            self._count(ctx, source, "no_abstract", len(fresh) - len(with_abstract))
            fresh = with_abstract
        if not fresh:
            return
        vectors = self._embedder.embed_documents([_paper_text(p) for p in fresh])
        for paper, vector in zip(fresh, vectors):
            if ctx.budget <= 0:
                return
            score = ctx.relevance.score(vector)
            decision = "accept" if exempt else ctx.relevance.decide(score)
            if decision == "ask":
                try:
                    decision = "accept" if self._enricher.is_relevant(paper) else "reject"
                except LLMError as exc:
                    log.warning("No relevance verdict for '%s' (will retry next run): %s", paper.title[:60], exc)
                    report.enrich_failures += 1
                    continue
                report.llm_judged += 1
                self._count(ctx, source, "judged")
            if decision == "reject":
                report.rejected_scores.append((paper.title, score))
                self._count(ctx, source, "rejected")
                continue
            try:
                concepts = self._enricher.concepts_for(paper)
            except LLMError as exc:
                log.warning("Skipping '%s' (will retry next run): %s", paper.title[:60], exc)
                report.enrich_failures += 1
                continue
            self._store_paper(ctx, paper, vector, score, exempt, concepts)
            if depth is not None and depth < MAX_DEPTH and paper.references:
                ctx.state.frontier[paper_item_id(paper)] = FrontierEntry(depth=depth, references=paper.references)
            report.accepted += 1
            self._count(ctx, source, "accepted")
            report.seed_accepted += int(exempt)
            report.accepted_scores.append((paper.title, score))
            ctx.budget -= 1
            if report.accepted % PROGRESS_EVERY == 0:
                log.info("Accepted %d papers so far", report.accepted)

    def _store_paper(self, ctx: _Run, paper: Paper, vector: list[float], score: float, seed: bool, concepts) -> None:
        pid = paper_item_id(paper)
        new_concepts = []
        known = self._store.existing_ids([c.id for c in concepts])
        for concept in concepts:
            if concept.id not in known:
                new_concepts.append(concept)
                known.add(concept.id)
        items = [
            Item(id=pid, type="paper", text=_paper_text(paper), vector=vector, metadata=_paper_metadata(paper, score, seed, concepts))
        ]
        if new_concepts:
            concept_vectors = self._embedder.embed_documents([c.text for c in new_concepts])
            items += [
                Item(id=c.id, type="concept", text=c.text, vector=v, metadata={"name": c.name, "first_seen": _today()})
                for c, v in zip(new_concepts, concept_vectors)
            ]
        self._store.upsert(items)
        ctx.report.concepts_added += len(new_concepts)
        for ref in paper.authors:
            ctx.state.authors.setdefault(ref.source_id, EntityState(name=ref.name)).paper_ids.append(pid)
        if paper.journal:
            venue = ctx.state.journals.setdefault(paper.journal.source_id, EntityState(name=paper.journal.name))
            venue.paper_ids.append(pid)
            venue.kind = venue.kind or paper.journal.kind

    # ---- authors and journals -----------------------------------------------------

    def _build_entities(self, ctx: _Run) -> None:
        state = ctx.state
        authors = {
            a: e for a, e in state.authors.items() if len(e.paper_ids) >= MIN_AUTHOR_PAPERS or a in ctx.seed_author_ids
        }
        journals = {j: e for j, e in state.journals.items() if len(e.paper_ids) >= MIN_JOURNAL_PAPERS}
        ctx.report.authors_added = self._add_profiles(authors, "author", self._enricher.author_profile, ctx)
        ctx.report.journals_added = self._add_profiles(journals, "journal", self._enricher.journal_profile, ctx)

    def _add_profiles(self, entities: dict[str, EntityState], kind, make_profile, ctx: _Run) -> int:
        ids = {f"{kind}:{key}": key for key in entities}
        known = self._store.existing_ids(list(ids))
        added = 0
        for item_id, key in ids.items():
            if item_id in known:
                continue
            entity = entities[key]
            papers = self._stored_papers(entity.paper_ids)
            if not papers:
                continue
            try:
                profile = make_profile(entity.name, papers)
            except LLMError as exc:
                log.warning("No profile for %s '%s' this run: %s", kind, entity.name, exc)
                ctx.report.enrich_failures += 1
                continue
            vector = self._embedder.embed_documents([profile])[0]
            self._store.upsert(
                [
                    Item(
                        id=item_id,
                        type=kind,
                        text=profile,
                        vector=vector,
                        metadata={"name": entity.name, "papers": len(entity.paper_ids), "first_seen": _today()},
                    )
                ]
            )
            added += 1
        return added

    def _stored_papers(self, paper_ids: list[str]) -> list[Paper]:
        papers = []
        for pid in paper_ids:
            item = self._store.get(pid)
            if item is None:
                continue
            title = str(item.metadata.get("title", ""))
            abstract = item.text.split("\n\n", 1)[1] if "\n\n" in item.text else ""
            year = item.metadata.get("year")
            papers.append(Paper(source_id=pid.removeprefix("paper:"), title=title, abstract=abstract, year=int(year) if year else None))
        return papers


def _paper_metadata(paper: Paper, score: float, seed: bool, concepts) -> dict:
    meta: dict = {
        "title": paper.title,
        "relevance": round(score, 4),
        "seed": seed,
        "has_abstract": bool(paper.abstract),
        "first_seen": _today(),
        "authors": "; ".join(a.name for a in paper.authors),
        "concepts": "; ".join(c.name for c in concepts),
    }
    if paper.year:
        meta["year"] = paper.year
    if paper.doi:
        meta["doi"] = paper.doi
    if paper.journal:
        meta["journal"] = paper.journal.name
    if paper.published:
        meta["published"] = paper.published
    return meta
