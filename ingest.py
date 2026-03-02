import os
from pathlib import Path
from dotenv import load_dotenv
from llama_index.core import SimpleDirectoryReader, VectorStoreIndex, StorageContext
from llama_index.vector_stores.qdrant import QdrantVectorStore
from llama_index.llms.openai import OpenAI
from llama_index.core import Settings
from local_qdrant import LocalQdrantManager

load_dotenv()

# Configure LLM
Settings.llm = OpenAI(
    model="gpt-3.5-turbo",
    api_key=os.getenv("OPENAI_API_KEY")
)

def ingest_documents(documents_path="./documents"):
    """Ingest documents into local Qdrant"""
    
    # Initialize local Qdrant
    qdrant_manager = LocalQdrantManager()
    qdrant_manager.create_collection("documents")
    
    # Load documents
    if not os.path.exists(documents_path):
        os.makedirs(documents_path)
        print(f"⚠️ Created {documents_path} folder - add PDF/TXT files here")
        return
    
    print(f"📂 Loading documents from {documents_path}...")
    documents = SimpleDirectoryReader(documents_path).load_data()
    
    if not documents:
        print("❌ No documents found. Add PDF/TXT files to ./documents folder")
        return
    
    print(f"✅ Loaded {len(documents)} documents")
    
    # Create vector store
    vector_store = QdrantVectorStore(
        client=qdrant_manager.get_client(),
        collection_name="documents"
    )
    
    storage_context = StorageContext.from_defaults(vector_store=vector_store)
    
    # Create index (this embeds and stores documents)
    print("🔄 Embedding documents...")
    index = VectorStoreIndex.from_documents(
        documents,
        storage_context=storage_context
    )
    
    print("✅ Documents ingested successfully!")
    print(f"📊 Total documents in vector store: {len(documents)}")

if __name__ == "__main__":
    ingest_documents()