import re
import unicodedata


def normalize_name(name: str) -> str:
    """A comparable form of a name: no diacritics, lower case, one kind of hyphen, single spaces.

    "Savić" and "Savic" become the same, and so do "Eric‐Jan" (U+2010) and "Eric-Jan".
    Only used for comparing and displaying; the database keeps names as they came.
    """
    decomposed = unicodedata.normalize("NFKD", name)
    text = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    text = "".join("-" if unicodedata.category(ch) == "Pd" else ch for ch in text)
    text = text.replace("đ", "dj").replace("Đ", "Dj")  # đ has no decomposition
    return re.sub(r"\s+", " ", text).strip().lower()
