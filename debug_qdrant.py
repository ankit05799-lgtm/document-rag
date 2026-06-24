"""Debug: Check what's actually in Qdrant and test search."""
from qdrant_client import QdrantClient
from app.config import get_settings
from app.processing.embedders import Embedder

settings = get_settings()
client = QdrantClient(url=settings.QDRANT_URL)

# 1. Check collection info
print("=== Qdrant Collection Info ===")
try:
    info = client.get_collection(settings.QDRANT_COLLECTION_NAME)
    print(f"Collection: {settings.QDRANT_COLLECTION_NAME}")
    print(f"Points count: {info.points_count}")
    print(f"Vectors count: {info.vectors_count}")
except Exception as e:
    print(f"Error getting collection: {e}")

# 2. Scroll all points to see what's stored
print("\n=== All Points in Qdrant ===")
try:
    points, _ = client.scroll(
        collection_name=settings.QDRANT_COLLECTION_NAME,
        limit=50,
        with_payload=True,
        with_vectors=False,
    )
    print(f"Total points found: {len(points)}")
    for p in points:
        doc_id = p.payload.get("document_id", "?")
        filename = p.payload.get("filename", "?")
        chunk_idx = p.payload.get("chunk_index", "?")
        content_preview = p.payload.get("content", "")[:80]
        print(f"  Point {p.id} | doc={doc_id} | file={filename} | chunk={chunk_idx} | {content_preview}...")
except Exception as e:
    print(f"Error scrolling: {e}")

# 3. Try a search
print("\n=== Test Search ===")
try:
    query_embedding = Embedder.embed_query("what is in the document")
    results = client.query_points(
        collection_name=settings.QDRANT_COLLECTION_NAME,
        query=query_embedding,
        limit=5,
        with_payload=True,
        with_vectors=False,
    ).points
    print(f"Search results: {len(results)}")
    for r in results:
        print(f"  Score={r.score:.4f} | file={r.payload.get('filename','?')} | {r.payload.get('content','')[:80]}...")
except Exception as e:
    print(f"Search error: {e}")
