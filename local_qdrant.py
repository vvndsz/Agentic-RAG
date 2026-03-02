"""Local Qdrant Manager - Runs Qdrant without Docker"""

from qdrant_client import QdrantClient
from qdrant_client.models import Distance, VectorParams
import os
from dotenv import load_dotenv

load_dotenv()


class LocalQdrantManager:
    """Manages local Qdrant instance without Docker"""
    
    def __init__(self):
        self.qdrant_path = os.getenv("QDRANT_PATH", "./qdrant_storage")
        self.client = QdrantClient(path=self.qdrant_path)
        print(f"✅ Connected to local Qdrant at: {self.qdrant_path}")
    
    def create_collection(self, collection_name, vector_size=1536):
        """Create a collection for embeddings"""
        try:
            self.client.create_collection(
                collection_name=collection_name,
                vectors_config=VectorParams(size=vector_size, distance=Distance.COSINE),
            )
            print(f"✅ Collection '{collection_name}' created")
        except Exception as e:
            print(f"⚠️ Collection '{collection_name}' already exists or error: {e}")
    
    def get_client(self):
        """Return the Qdrant client"""
        return self.client
    
    def health_check(self):
        """Verify connection"""
        try:
            collections = self.client.get_collections()
            print(f"✅ Health check passed. Collections: {len(collections.collections)}")
            return True
        except Exception as e:
            print(f"❌ Health check failed: {e}")
            return False


# Example usage
if __name__ == "__main__":
    manager = LocalQdrantManager()
    manager.create_collection("documents")
    manager.health_check()
