from app.rag import retrieve_policy, load_policies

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
