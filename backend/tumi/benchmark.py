"""Word error rate, computed from reference and recognised transcripts.

    python -m tumi.benchmark results.csv

The CSV has columns: language, speaker_group, reference, hypothesis.
"""

from __future__ import annotations

import csv
import re
import sys
from collections import defaultdict
from dataclasses import dataclass

_WORD = re.compile(r"[\w'’]+", re.UNICODE)


def words(text: str) -> list[str]:
    return [w.lower().replace("’", "'") for w in _WORD.findall(text)]


def edit_distance(ref: list[str], hyp: list[str]) -> int:
    prev = list(range(len(hyp) + 1))
    for i, r in enumerate(ref, 1):
        cur = [i] + [0] * len(hyp)
        for j, h in enumerate(hyp, 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (r != h))
        prev = cur
    return prev[-1]


def wer(reference: str, hypothesis: str) -> float:
    ref = words(reference)
    if not ref:
        return 0.0 if not words(hypothesis) else 1.0
    return edit_distance(ref, words(hypothesis)) / len(ref)


@dataclass
class GroupResult:
    language: str
    speaker_group: str
    wer: float
    utterances: int
    reference_words: int


def aggregate(rows: list[dict[str, str]]) -> list[GroupResult]:
    """Corpus WER per (language, speaker group): total edits / total reference words."""
    edits: dict[tuple[str, str], int] = defaultdict(int)
    ref_words: dict[tuple[str, str], int] = defaultdict(int)
    counts: dict[tuple[str, str], int] = defaultdict(int)
    for row in rows:
        key = (row["language"].strip(), (row.get("speaker_group") or "all").strip() or "all")
        ref, hyp = words(row["reference"]), words(row["hypothesis"])
        edits[key] += edit_distance(ref, hyp)
        ref_words[key] += len(ref)
        counts[key] += 1
    return [
        GroupResult(lang, group, (edits[(lang, group)] / ref_words[(lang, group)]) if ref_words[(lang, group)] else 0.0,
                    counts[(lang, group)], ref_words[(lang, group)])
        for (lang, group) in sorted(counts)
    ]


def main() -> None:  # pragma: no cover - CLI
    with open(sys.argv[1], newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    for r in aggregate(rows):
        print(f"{r.language:5} {r.speaker_group:20} WER {r.wer:6.1%}  ({r.utterances} utterances)")


if __name__ == "__main__":  # pragma: no cover
    main()
