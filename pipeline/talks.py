"""Finding the published paper behind a conference talk.

A title alone often leads to somebody else's paper on a similar subject, so a candidate only counts when at
least one of the talk's authors also wrote it. The authors confirm the paper; they are not a way to grow.
"""

import re
import unicodedata

from conference import Talk
from sources import Paper

# Similarity between the talk's abstract and the paper. Measured on all 48 talks: papers that really come from the
# talk score 0.93 or more, while below 0.92 it is mostly older work of the same people on another question.
TALK_MATCH_MIN = 0.92


def person_key(name: str) -> tuple[str, str] | None:
    """First initial and last word of a name, without diacritics: "Goran Savić" and "G. Savic" are the same."""
    plain = "".join(ch for ch in unicodedata.normalize("NFKD", name) if not unicodedata.combining(ch))
    words = re.findall(r"\w+", plain.lower())
    return (words[0][0], words[-1]) if words else None


def confirmed_by(talk: Talk, paper: Paper) -> list[str]:
    """The authors of the talk who are also authors of the paper."""
    writers = {person_key(a.name) for a in paper.authors} - {None}
    return [p.name for p in talk.authors if person_key(p.name) in writers]


def _words(text: str) -> set[str]:
    return set(re.findall(r"[^\W\d_]{4,}", text.lower()))


def shortlist(talk: Talk, papers: list[Paper], size: int) -> list[Paper]:
    """The confirmed papers that share the most words with the talk; only these are worth embedding."""
    talk_words = _words(f"{talk.title} {talk.abstract}")

    def shared(paper: Paper) -> float:
        words = _words(f"{paper.title} {paper.abstract}")
        return len(talk_words & words) / (len(words) ** 0.5 + 1)

    usable = [p for p in papers if p.abstract.strip() and confirmed_by(talk, p)]
    return sorted(usable, key=shared, reverse=True)[:size]
