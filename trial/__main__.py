"""Run the trial: python -m trial   (or proba.bat). Resumes where it stopped: finished steps are skipped."""

import json
import logging
import os
import sys
from datetime import date, timedelta

from trial import LOG_NAME, START_JOURNAL_ID, START_JOURNAL_NAME, START_YEAR, TRIAL_DIR

STEP_LIMIT = 300  # new papers at most in one step (half a year)
LATEST_LOOKBACK_DAYS = 400  # how far back to look for the journal's latest issue

log = logging.getLogger("trial")


def step_dates(today: date) -> list[date]:
    """End of the start year, then every half year (30 June, 31 December), and today last."""
    dates, year = [date(START_YEAR, 12, 31)], START_YEAR + 1
    while True:
        for d in (date(year, 6, 30), date(year, 12, 31)):
            if d >= today:
                return dates + [today]
            dates.append(d)
        year += 1


def use_trial_database() -> None:
    """Point the settings at the trial's own folder and start mode, before they are loaded."""
    os.environ.update({
        "CHROMA_PATH": str(TRIAL_DIR / "chroma"),
        "STATE_PATH": str(TRIAL_DIR / "state.json"),
        "SEED_SOURCE": "journal",
        "START_JOURNAL_ID": START_JOURNAL_ID,
        "START_YEAR": str(START_YEAR),
    })


def load_log(path) -> dict:
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {"journal": {"id": START_JOURNAL_ID, "name": START_JOURNAL_NAME}, "start_year": START_YEAR, "steps": []}


def save_log(path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


def database_view(store) -> tuple[int, str]:
    """How many papers the trial database holds, and the newest publication date among them."""
    papers = store.list_items("paper")
    return len(papers), max((str(p.metadata.get("published", "")) for p in papers), default="")


def followed_journals(state_path) -> list[dict]:
    state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else {}
    journals = state.get("journals", {})
    return [{"id": j, "name": journals.get(j, {}).get("name", j), "checked_to": d}
            for j, d in state.get("journal_checked", {}).items()]


def latest_issue(source, store, steps: list[dict], today: date) -> dict:
    """The start journal's latest issue (or volume, when it has no issues) and, for each of its papers,
    whether it reached the database and if not, why."""
    since = (today - timedelta(days=LATEST_LOOKBACK_DAYS)).isoformat()
    newest = [p for p in source.works_in_journal(START_JOURNAL_ID, since, 200, today.isoformat()) if p.volume]
    if not newest:
        return {"label": "", "papers": []}
    volume, issue = newest[0].volume, newest[0].issue
    label = f"vol. {volume}, issue {issue}" if issue else f"vol. {volume}"
    rejected = {title: (score, s["date"]) for s in steps for title, score in s["rejected"]}
    accepted_in = {title: s["date"] for s in steps for title, _ in s["accepted"]}
    rows = []
    for p in (p for p in newest if p.volume == volume and p.issue == issue):
        item = store.get(f"paper:{p.source_id}")
        if item is not None:
            row = {"status": "in the database", "score": item.metadata.get("relevance"), "step": accepted_in.get(p.title, "")}
        elif not p.abstract.strip():
            row = {"status": "no abstract in OpenAlex", "score": None, "step": ""}
        elif p.title in rejected:
            score, step = rejected[p.title]
            row = {"status": "rejected: not close enough to the conference", "score": score, "step": step}
        else:
            row = {"status": "not reached", "score": None, "step": ""}
        rows.append({"title": p.title, "published": p.published, "href": f"https://openalex.org/{p.source_id}", **row})
    return {"label": label, "papers": rows}


def main() -> int:
    use_trial_database()
    from config import load_seed, load_settings
    from pipeline import create_pipeline
    from sources import create_source
    from store import create_store
    from embeddings import create_embedder

    settings = load_settings()
    logging.basicConfig(level=settings.log_level, format="%(asctime)s %(levelname)s %(name)s: %(message)s", datefmt="%H:%M:%S")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    pipeline = create_pipeline(settings, load_seed(settings.seed_path))
    store = create_store(settings, create_embedder(settings).model_name)
    log_path = settings.state_path.parent / LOG_NAME
    data = load_log(log_path)
    done = {s["date"] for s in data["steps"]}
    today = date.today()

    for step in step_dates(today):
        if step.isoformat() in done:
            continue
        log.info("=== Step up to %s ===", step)
        report = pipeline.run(limit=STEP_LIMIT, today=step)
        total, newest = database_view(store)
        data["steps"].append({
            "date": step.isoformat(),
            "sources": {k: v.model_dump() for k, v in report.by_source.items()},
            "accepted": [[t, round(s, 4)] for t, s in report.accepted_scores],
            "rejected": [[t, round(s, 4)] for t, s in report.rejected_scores],
            "source_errors": report.source_errors,
            "followed": followed_journals(settings.state_path),
            "papers_total": total,
            "newest_published": newest,
        })
        save_log(log_path, data)
        print(f"{step}: {len(report.accepted_scores)} accepted, {total} papers in the trial database, newest from {newest or '-'}")

    data["latest_issue"] = latest_issue(create_source(settings), store, data["steps"], today)
    data["finished"] = today.isoformat()
    save_log(log_path, data)
    reached = sum(r["status"] == "in the database" for r in data["latest_issue"]["papers"])
    print(f"Latest issue ({data['latest_issue']['label']}): {reached} of {len(data['latest_issue']['papers'])} papers in the database")
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
