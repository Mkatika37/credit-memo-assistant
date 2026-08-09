import os
import re
from typing import Dict, List, Tuple

import chromadb
from chromadb.utils import embedding_functions
from rank_bm25 import BM25Okapi

# Use a persistent ChromaDB in data/chromadb
DB_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "chromadb")
POLICIES_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "policies")

chroma_client = chromadb.PersistentClient(path=DB_DIR)

# Using sentence-transformers embedding function (all-MiniLM-L6-v2)
sentence_transformer_ef = embedding_functions.SentenceTransformerEmbeddingFunction(model_name="all-MiniLM-L6-v2")

collection = chroma_client.get_or_create_collection(
    name="lending_policies",
    embedding_function=sentence_transformer_ef
)

_TOKEN_RE = re.compile(r"[a-z0-9]+")


def _tokenize(text: str) -> List[str]:
    return _TOKEN_RE.findall(text.lower())


def _read_policy_documents() -> Dict[str, str]:
    """
    {policy_id: full text} for every LEND-XXX.txt in data/policies/ -- the
    single source of truth both retrieval paths below index, so the
    semantic (ChromaDB) and lexical (BM25) corpora can never drift out of
    sync with each other.
    """
    docs: Dict[str, str] = {}
    if not os.path.exists(POLICIES_DIR):
        return docs
    for filename in sorted(os.listdir(POLICIES_DIR)):
        if filename.endswith(".txt"):
            policy_id = filename.replace(".txt", "")
            with open(os.path.join(POLICIES_DIR, filename), "r", encoding="utf-8") as f:
                docs[policy_id] = f.read()
    return docs


_POLICY_DOCS: Dict[str, str] = {}
_BM25_IDS: List[str] = []
_bm25_index = None


def load_policies() -> None:
    """
    (Re)load every policy document into both retrieval paths: the ChromaDB
    collection (semantic) and the BM25 index (lexical). Called once at
    import time below, and safe to call again (e.g. after editing
    data/policies/) -- both indexes are fully rebuilt from disk each time.
    """
    global _POLICY_DOCS, _BM25_IDS, _bm25_index
    _POLICY_DOCS = _read_policy_documents()

    if _POLICY_DOCS:
        collection.upsert(documents=list(_POLICY_DOCS.values()), ids=list(_POLICY_DOCS.keys()))

    _BM25_IDS = list(_POLICY_DOCS.keys())
    _bm25_index = BM25Okapi([_tokenize(_POLICY_DOCS[pid]) for pid in _BM25_IDS]) if _BM25_IDS else None


# Initialize policies on load
load_policies()


def _semantic_search(query: str, k: int) -> List[str]:
    """Ranked policy IDs from ChromaDB's dense/embedding search, best first."""
    if not _BM25_IDS:
        return []
    results = collection.query(query_texts=[query], n_results=min(k, len(_BM25_IDS)))
    if not results["ids"] or not results["ids"][0]:
        return []
    return results["ids"][0]


def _lexical_search(query: str, k: int) -> List[str]:
    """
    Ranked policy IDs from BM25 keyword search, best first. Financial
    policy queries are often keyword-exact ("debt-to-income", "PMI") where
    dense embeddings alone can under-retrieve; this catches those directly
    via literal term overlap. A zero BM25 score means no term overlap at
    all, so those are dropped rather than padded in as arbitrary noise.
    """
    if _bm25_index is None or not _BM25_IDS:
        return []
    scores = _bm25_index.get_scores(_tokenize(query))
    ranked = sorted(zip(_BM25_IDS, scores), key=lambda pair: pair[1], reverse=True)
    return [doc_id for doc_id, score in ranked[:k] if score > 0]


def _reciprocal_rank_fusion(ranked_lists: List[List[str]], k: int = 60) -> List[Tuple[str, float]]:
    """
    Merges multiple ranked ID lists into one fused ranking via Reciprocal
    Rank Fusion: score(id) = sum(1 / (k + rank + 1)) across every list it
    appears in (rank is 0-indexed). This works purely off RANK, not raw
    score, so it needs no normalization between BM25's unbounded scores and
    ChromaDB's distance metric -- the two are never compared directly, only
    their orderings are. Returns (id, fused_score) pairs, best first.
    """
    scores: Dict[str, float] = {}
    for ranked in ranked_lists:
        for rank, doc_id in enumerate(ranked):
            scores[doc_id] = scores.get(doc_id, 0.0) + 1.0 / (k + rank + 1)
    return sorted(scores.items(), key=lambda pair: pair[1], reverse=True)


# Retrieve a few more candidates per method than the caller asked for, so
# fusion has more than one item per list to actually merge/rerank.
FUSION_CANDIDATES = 4


def retrieve_policy(query: str, k: int = 2) -> list[dict]:
    """
    Hybrid retrieval (Phase 14 Part 6): combines ChromaDB semantic search
    with BM25 lexical search over the same corpus, merged via Reciprocal
    Rank Fusion. Interface unchanged from the semantic-only version:
    returns [{'id': ..., 'text': ..., 'score': ...}, ...], best first --
    'score' is now the fused RRF score (higher = better) rather than
    ChromaDB's raw distance, but nothing downstream reads its scale, only
    'id' and 'text' (app/nodes.py::retrieve_policy_node).
    """
    candidates = max(k, FUSION_CANDIDATES)
    semantic_ids = _semantic_search(query, candidates)
    lexical_ids = _lexical_search(query, candidates)
    fused = _reciprocal_rank_fusion([semantic_ids, lexical_ids])[:k]

    return [
        {"id": doc_id, "text": _POLICY_DOCS.get(doc_id, ""), "score": round(score, 6)}
        for doc_id, score in fused
    ]
