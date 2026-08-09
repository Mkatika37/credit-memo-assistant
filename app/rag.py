import hashlib
import logging
import os
import re
from typing import Any, Dict, List, Tuple

import chromadb
from chromadb.utils import embedding_functions
from rank_bm25 import BM25Okapi

logger = logging.getLogger("credit_memo.rag")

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


def _content_hash(text: str) -> str:
    """SHA-256 of a chunk's exact content -- see load_policies() and retrieve_policy()."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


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


def load_policies() -> Dict[str, List[str]]:
    """
    (Re)load every policy document into both retrieval paths: the ChromaDB
    collection (semantic) and the BM25 index (lexical).

    Phase 14 Part 7 (chunk hashing): each chunk's SHA-256 content hash is
    stored alongside it in ChromaDB as metadata, co-located with the
    embedding it describes so the two can never drift apart (if the
    ChromaDB data is ever wiped, the hash goes with it, correctly forcing a
    full re-embed next time). Before re-embedding, the previously-stored
    hash for each chunk (if any) is compared against its current content --
    unchanged chunks are skipped entirely (idempotent ingestion: no
    embedding-model inference for content that hasn't changed), while new
    or changed chunks are re-embedded and their stored hash updated (change
    detection). The BM25 index is always fully rebuilt regardless, since
    its term statistics depend on the whole corpus, not any single chunk,
    and rebuilding it costs nothing (no neural inference involved).

    Returns {'reembedded': [chunk ids...], 'unchanged': [chunk ids...]} so
    callers (and tests) can observe idempotent ingestion directly.
    """
    global _POLICY_DOCS, _BM25_IDS, _bm25_index
    _POLICY_DOCS = _read_policy_documents()

    reembedded: List[str] = []
    unchanged: List[str] = []

    if _POLICY_DOCS:
        chunk_ids = list(_POLICY_DOCS.keys())
        current_hashes = {cid: _content_hash(_POLICY_DOCS[cid]) for cid in chunk_ids}

        existing = collection.get(ids=chunk_ids, include=["metadatas"])
        stored_hashes = {
            cid: (meta or {}).get("content_hash")
            for cid, meta in zip(existing["ids"], existing["metadatas"])
        }

        to_embed_ids: List[str] = []
        to_embed_docs: List[str] = []
        to_embed_meta: List[Dict[str, Any]] = []
        for cid in chunk_ids:
            if stored_hashes.get(cid) == current_hashes[cid]:
                unchanged.append(cid)
                continue
            reembedded.append(cid)
            to_embed_ids.append(cid)
            to_embed_docs.append(_POLICY_DOCS[cid])
            to_embed_meta.append({"content_hash": current_hashes[cid]})

        if to_embed_ids:
            collection.upsert(documents=to_embed_docs, ids=to_embed_ids, metadatas=to_embed_meta)
            logger.info("policy chunks re-embedded (new or changed content): %s", to_embed_ids)

    _BM25_IDS = list(_POLICY_DOCS.keys())
    _bm25_index = BM25Okapi([_tokenize(_POLICY_DOCS[pid]) for pid in _BM25_IDS]) if _BM25_IDS else None

    return {"reembedded": reembedded, "unchanged": unchanged}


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
    Rank Fusion. Returns [{'id', 'text', 'score', 'chunk_hash'}, ...], best
    first -- 'score' is the fused RRF score (higher = better) rather than
    ChromaDB's raw distance, and 'chunk_hash' (Phase 14 Part 7) is the
    SHA-256 of the exact chunk text returned, letting a caller record
    provenance: which specific version of a policy chunk grounded a given
    memo (see app/nodes.py::retrieve_policy_node's policy_provenance).
    Nothing downstream reads 'score's scale, only 'id'/'text'/'chunk_hash'.
    """
    candidates = max(k, FUSION_CANDIDATES)
    semantic_ids = _semantic_search(query, candidates)
    lexical_ids = _lexical_search(query, candidates)
    fused = _reciprocal_rank_fusion([semantic_ids, lexical_ids])[:k]

    out = []
    for doc_id, score in fused:
        text = _POLICY_DOCS.get(doc_id, "")
        out.append({
            "id": doc_id,
            "text": text,
            "score": round(score, 6),
            "chunk_hash": _content_hash(text),
        })
    return out
