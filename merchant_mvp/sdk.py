"""Read-only evidence for one pinned SDK version. Tags are never quoted as source."""
import json
from functools import lru_cache
from pathlib import Path

from .retrieval import Chunk, Retrieval, terms

VERSION = "0.4.0"


class SDKSearch:
    def __init__(self, rows):
        self.keywords = {r["id"]: set(terms(r["tags"])) for r in rows}

    def rank(self, question, tenant, version, limit):
        if (tenant, version) != ("demo", VERSION):
            return []
        query = set(terms(question))
        scores = []
        for uid, words in self.keywords.items():
            matched = {t for t in query & words if len(t) > 1}
            if matched:
                scores.append((sum(len(t) for t in matched), uid))
        return [uid for _, uid in sorted(scores, key=lambda x: (-x[0], x[1]))[:limit]]


@lru_cache(maxsize=1)
def sdk_retriever():
    rows = json.loads(Path("data/sdk_0.4.0.json").read_text())
    docs = [Chunk(r["id"], "demo", r["version"], r["source"], r["text"]) for r in rows]
    if len({d.id for d in docs}) != len(docs) or any(d.version != VERSION for d in docs):
        raise ValueError("invalid_sdk_manifest")
    return Retrieval(docs, SDKSearch(rows))
