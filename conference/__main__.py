"""Manual check: download (or read the saved) conference talks and print a summary.

Run: python -m conference           (python -m conference --refresh reads the site again)
"""

import sys

from conference import ConferenceError, load_talks
from config import SettingsError, load_settings


def main() -> int:
    try:
        settings = load_settings(require_gemini_key=False)
        talks = load_talks(settings.conference_export_url, settings.conference_path, refresh="--refresh" in sys.argv)
    except (SettingsError, ConferenceError) as exc:
        print(exc)
        return 1
    authors = {a.name for t in talks for a in t.authors}
    lengths = sorted(len(t.abstract) for t in talks)
    print(f"{len(talks)} talks, {len(authors)} different authors, saved in {settings.conference_path}")
    print(f"abstract length: shortest {lengths[0]}, median {lengths[len(lengths) // 2]}, longest {lengths[-1]} characters")
    print(f"talks without an abstract: {sum(1 for t in talks if not t.abstract)}")
    for talk in talks[:3]:
        names = ", ".join(a.name for a in talk.authors)
        print(f"\n- {talk.title}\n  {names}\n  {talk.abstract[:200]}...")
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
