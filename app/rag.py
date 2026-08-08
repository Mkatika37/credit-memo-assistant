import os
import chromadb
from chromadb.utils import embedding_functions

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

def load_policies():
    """Load all policy txt files into the ChromaDB collection."""
    if not os.path.exists(POLICIES_DIR):
        return
        
    ids = []
    documents = []
    
    for filename in os.listdir(POLICIES_DIR):
        if filename.endswith(".txt"):
            policy_id = filename.replace(".txt", "")
            filepath = os.path.join(POLICIES_DIR, filename)
            with open(filepath, 'r', encoding='utf-8') as f:
                text = f.read()
                
            ids.append(policy_id)
            documents.append(text)
            
    if ids:
        collection.upsert(
            documents=documents,
            ids=ids
        )

# Initialize policies on load
load_policies()

def retrieve_policy(query: str, k: int = 2) -> list[dict]:
    """
    Retrieve top k policies for a given query.
    Returns a list of dicts: [{'id': ..., 'text': ..., 'score': ...}]
    """
    results = collection.query(
        query_texts=[query],
        n_results=k
    )
    
    out = []
    if results['ids'] and len(results['ids']) > 0:
        for i in range(len(results['ids'][0])):
            out.append({
                'id': results['ids'][0][i],
                'text': results['documents'][0][i],
                'score': results['distances'][0][i]
            })
    return out
