"""Recall of the reference sources over the golden policy questions.

    python -m eval.check_retrieval

Uses the real embedding model and the configured Qdrant (in-process when
QDRANT_URL is empty). No LLM calls. Exits 1 when recall drops below the bar.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from app.rag.retrieve import retrieve

GOLDEN = Path(__file__).resolve().parent / "golden" / "consultant_rag.jsonl"
TOP_K = 8  # what the Consultant asks for
MIN_RECALL = 0.9


def main() -> int:
    lines = GOLDEN.read_text(encoding="utf-8-sig").splitlines()
    cases = [json.loads(line) for line in lines if line.strip()]
    recalls = []
    for case in cases:
        wanted = set(case.get("reference_source_ids") or [])
        if not wanted:
            continue
        found = {i for chunk in retrieve(case["question"], top_k=TOP_K) for i in chunk["source_ids"]}
        recalls.append(len(wanted & found) / len(wanted))
        if wanted - found:
            print(f"{case['id']}: missing {', '.join(sorted(wanted - found))}")
    recall = sum(recalls) / len(recalls)
    print(f"Source recall@{TOP_K}: {recall:.3f} over {len(recalls)} questions")
    return 0 if recall >= MIN_RECALL else 1


if __name__ == "__main__":
    sys.exit(main())
