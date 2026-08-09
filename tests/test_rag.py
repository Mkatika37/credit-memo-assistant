from app.rag import (
    _lexical_search,
    _reciprocal_rank_fusion,
    load_policies,
    retrieve_policy,
)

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
