import os

from app.rag import (
    POLICIES_DIR,
    _content_hash,
    _lexical_search,
    _reciprocal_rank_fusion,
    load_policies,
    retrieve_policy,
)

ALL_POLICY_IDS = {"LEND-001", "LEND-002", "LEND-003", "LEND-004", "LEND-005", "LEND-006", "LEND-007"}

def test_rag_retrieval():
    # Ensure policies are loaded
    load_policies()

    # Semantic search query, not exact keyword match
    results = retrieve_policy("maximum debt to income", k=2)
    assert len(results) > 0

    # Assert top hit is LEND-002
    top_hit_id = results[0]['id']
    assert top_hit_id == "LEND-002"

    # Check that required fields are present
    assert 'text' in results[0]
    assert 'score' in results[0]

    # Test another semantic query
    results2 = retrieve_policy("human underwriter required for extreme LTV", k=2)
    assert results2[0]['id'] == "LEND-001" or results2[0]['id'] == "LEND-004"


# --------------------------------------------------------------------------- #
# Phase 14 Part 6 -- hybrid retrieval (BM25 lexical + ChromaDB semantic)
# --------------------------------------------------------------------------- #

def test_lexical_search_finds_exact_keyword():
    # "PMI" is a bare acronym that only appears, verbatim, in LEND-001
    # ("...requires private mortgage insurance (PMI)..."). This is exactly
    # the class of keyword-exact query PHASE14_HARDENING.md calls out --
    # isolates the BM25 path directly (not the fused result) to prove the
    # lexical mechanism itself is what's finding it.
    load_policies()
    results = _lexical_search("PMI", k=2)
    assert results, "BM25 lexical search returned nothing for an exact keyword match"
    assert results[0] == "LEND-001"


def test_hybrid_retrieval_finds_exact_keyword_end_to_end():
    # Same query through the full public interface (semantic + lexical,
    # fused) -- the keyword-exact case must still surface the right policy
    # even when both retrieval paths run together.
    load_policies()
    results = retrieve_policy("PMI", k=2)
    assert results[0]['id'] == "LEND-001"


def test_reciprocal_rank_fusion_merges_rankings():
    # Pure unit test of the fusion math, no I/O: an item ranked well by
    # BOTH lists should outrank one that only appears in a single list,
    # even if that single appearance is rank 0 -- proving fusion actually
    # combines evidence rather than just taking one list's top hit.
    semantic = ["A", "B", "C"]
    lexical = ["B", "A", "D"]
    fused = _reciprocal_rank_fusion([semantic, lexical])
    fused_ids = [doc_id for doc_id, _ in fused]

    assert fused_ids[0] in ("A", "B")  # the two items both lists agree matter
    assert set(fused_ids) == {"A", "B", "C", "D"}
    # C and D each appear in only one list -- both should still be present,
    # ranked below the items both retrieval methods agreed on.
    assert fused_ids.index("A") < fused_ids.index("C")
    assert fused_ids.index("B") < fused_ids.index("D")


# --------------------------------------------------------------------------- #
# Phase 14 Part 7 -- chunk hashing (idempotent ingestion, change detection,
# provenance)
# --------------------------------------------------------------------------- #

def test_reingesting_unchanged_content_does_not_reembed():
    # Establish a known, fully-ingested state first (idempotent regardless
    # of whatever ran before this test), then confirm a second call with
    # nothing changed on disk re-embeds nothing at all -- the core
    # guarantee PHASE14_HARDENING.md Part 7 asks for.
    load_policies()
    result = load_policies()
    assert result["reembedded"] == []
    assert set(result["unchanged"]) == ALL_POLICY_IDS


def test_changed_content_is_detected_and_reembedded():
    # The other half of the same mechanism: a real content change on disk
    # must be detected and re-embed that one chunk only -- everything else
    # stays untouched. Modifies a real policy file temporarily; restores it
    # in `finally` regardless of outcome.
    path = os.path.join(POLICIES_DIR, "LEND-001.txt")
    with open(path, "r", encoding="utf-8") as f:
        original = f.read()

    try:
        load_policies()  # clean, fully-ingested baseline

        with open(path, "w", encoding="utf-8") as f:
            f.write(original + "\nTEST-ONLY appended line to force a content change.\n")

        result = load_policies()
        assert result["reembedded"] == ["LEND-001"]
        assert "LEND-001" not in result["unchanged"]
        assert "LEND-002" in result["unchanged"]  # untouched chunks stay untouched
    finally:
        with open(path, "w", encoding="utf-8") as f:
            f.write(original)
        restore_result = load_policies()
        # Restoring the original content is itself a change relative to
        # what's currently stored (the modified version) -- re-embeds once
        # more here, then settles back to a clean, stable, unchanged state.
        assert restore_result["reembedded"] == ["LEND-001"]
        assert load_policies()["reembedded"] == []


def test_retrieve_policy_includes_chunk_hash_for_provenance():
    # app/nodes.py::retrieve_policy_node uses this to record which exact
    # chunk version grounded a memo (audit['policy_provenance']).
    load_policies()
    results = retrieve_policy("PMI", k=1)
    assert results[0]["id"] == "LEND-001"
    assert results[0]["chunk_hash"] == _content_hash(results[0]["text"])
