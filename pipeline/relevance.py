from typing import Literal

from embeddings.vectors import normalize

Decision = Literal["accept", "reject", "ask"]

TOP_K = 3  # a paper is compared with the conference abstracts closest to it


class RelevanceFilter:
    """Judges a candidate by its closeness to the reference texts: the conference abstracts.

    The score is the mean similarity to the TOP_K closest abstracts, so a paper only has to fit one of
    the field's topics well, not an average of all of them. At or above `accept_at` it is accepted, below
    `reject_below` it is rejected, and in between the caller must ask the LLM.
    """

    def __init__(self, reference_vectors: list[list[float]], accept_at: float, reject_below: float) -> None:
        self._references = [normalize(v) for v in reference_vectors]
        self.accept_at = accept_at
        self.reject_below = reject_below

    def score(self, vector: list[float]) -> float:
        v = normalize(vector)
        similarities = sorted((sum(a * b for a, b in zip(v, r)) for r in self._references), reverse=True)
        closest = similarities[:TOP_K]
        return sum(closest) / len(closest)

    def decide(self, score: float) -> Decision:
        if score >= self.accept_at:
            return "accept"
        return "reject" if score < self.reject_below else "ask"
