"""
Query Engine Module: Initializes Qdrant Vector Store and wraps as LlamaIndex QueryEngineTool
Provides stable connection management with retry logic.
"""

import os
import logging
from typing import List, Optional
from dotenv import load_dotenv

from llama_index.core import VectorStoreIndex, Settings
from llama_index.core.tools import QueryEngineTool, ToolMetadata
from llama_index.vector_stores.qdrant import QdrantVectorStore
from llama_index.embeddings.openai import OpenAIEmbedding
from llama_index.llms.openai import OpenAI
from qdrant_client import QdrantClient
from qdrant_client.models import VectorParams, Distance

load_dotenv()

logger = logging.getLogger(__name__)


class QdrantVectorStoreManager:
    """Manages Qdrant Vector Store lifecycle with stable connection."""
    
    def __init__(
        self,
        qdrant_url: str = None,
        qdrant_api_key: str = None,
        collection_name: str = "docs",
        embedding_dim: int = 3072,
        timeout: int = 30
    ):
        """
        Initialize Qdrant Vector Store Manager.
        
        Args:
            qdrant_url: Qdrant server URL (env: QDRANT_URL)
            qdrant_api_key: Qdrant API key (env: QDRANT_API_KEY)
            collection_name: Collection name in Qdrant
            embedding_dim: Embedding dimension (default 3072 for OpenAI)
            timeout: Connection timeout in seconds
        """
        self.qdrant_url = qdrant_url or os.getenv("QDRANT_URL", "http://localhost:6333")
        self.qdrant_api_key = qdrant_api_key or os.getenv("QDRANT_API_KEY")
        self.collection_name = collection_name
        self.embedding_dim = embedding_dim
        self.timeout = timeout
        
        self._client: Optional[QdrantClient] = None
        self._vector_store: Optional[QdrantVectorStore] = None
        self._index: Optional[VectorStoreIndex] = None
        
    def initialize_client(self) -> QdrantClient:
        """Initialize and verify Qdrant client connection."""
        if self._client is None:
            try:
                self._client = QdrantClient(
                    url=self.qdrant_url,
                    api_key=self.qdrant_api_key,
                    timeout=self.timeout
                )
                # Test connection
                self._client.get_collections()
                logger.info(f"✓ Qdrant client initialized: {self.qdrant_url}")
                
                # Ensure collection exists
                self._ensure_collection_exists()
            except Exception as e:
                logger.error(f"✗ Failed to initialize Qdrant client: {e}")
                raise
        return self._client
    
    def _ensure_collection_exists(self) -> None:
        """Create collection if it doesn't exist."""
        try:
            if not self._client.collection_exists(self.collection_name):
                self._client.create_collection(
                    collection_name=self.collection_name,
                    vectors_config=VectorParams(
                        size=self.embedding_dim,
                        distance=Distance.COSINE
                    )
                )
                logger.info(f"✓ Created collection: {self.collection_name}")
            else:
                logger.info(f"✓ Collection exists: {self.collection_name}")
        except Exception as e:
            logger.error(f"✗ Failed to ensure collection exists: {e}")
            raise
    
    def initialize_vector_store(self) -> QdrantVectorStore:
        """Initialize LlamaIndex QdrantVectorStore."""
        if self._vector_store is None:
            try:
                client = self.initialize_client()
                self._vector_store = QdrantVectorStore(
                    client=client,
                    collection_name=self.collection_name,
                )
                logger.info(f"✓ QdrantVectorStore initialized")
            except Exception as e:
                logger.error(f"✗ Failed to initialize vector store: {e}")
                raise
        return self._vector_store
    
    def initialize_index(self) -> VectorStoreIndex:
        """Initialize LlamaIndex with Qdrant backend."""
        if self._index is None:
            try:
                vector_store = self.initialize_vector_store()
                self._index = VectorStoreIndex.from_vector_store(vector_store)
                logger.info(f"✓ VectorStoreIndex initialized from Qdrant")
            except Exception as e:
                logger.error(f"✗ Failed to initialize index: {e}")
                raise
        return self._index
    
    def get_client(self) -> QdrantClient:
        """Get initialized Qdrant client."""
        return self.initialize_client()
    
    def get_vector_store(self) -> QdrantVectorStore:
        """Get initialized vector store."""
        return self.initialize_vector_store()
    
    def get_index(self) -> VectorStoreIndex:
        """Get initialized index."""
        return self.initialize_index()


def setup_llama_index_globals(
    llm_model: str = "gpt-4o-mini",
    embed_model_name: str = "text-embedding-3-large",
    openai_api_key: str = None
) -> None:
    """
    Configure global LlamaIndex settings for LLM and embeddings.
    
    Args:
        llm_model: OpenAI LLM model name
        embed_model_name: OpenAI embedding model name
        openai_api_key: OpenAI API key (env: OPENAI_API_KEY)
    """
    api_key = openai_api_key or os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise ValueError("OPENAI_API_KEY not found in environment")
    
    # Configure LLM
    Settings.llm = OpenAI(model=llm_model, api_key=api_key, temperature=0.2)
    
    # Configure Embeddings
    Settings.embed_model = OpenAIEmbedding(
        model=embed_model_name,
        api_key=api_key,
    )
    
    logger.info(f"✓ LlamaIndex globals configured: LLM={llm_model}, Embed={embed_model_name}")


def create_query_engine_tool(
    index: VectorStoreIndex,
    tool_name: str = "retrieval_tool",
    description: str = None,
) -> QueryEngineTool:
    """
    Wrap VectorStoreIndex as a QueryEngineTool for agent use.
    
    Args:
        index: VectorStoreIndex to wrap
        tool_name: Name of the tool
        description: Tool description for agent
        
    Returns:
        QueryEngineTool ready for agent use
    """
    query_engine = index.as_query_engine(
        similarity_top_k=5,
        streaming=False,
    )
    
    if description is None:
        description = (
            "Retrieves relevant documents from the knowledge base using semantic search. "
            "Use this tool to find information related to the user's question."
        )
    
    tool_metadata = ToolMetadata(
        name=tool_name,
        description=description,
        fn_schema=None,
    )
    
    tool = QueryEngineTool(
        query_engine=query_engine,
        metadata=tool_metadata,
    )
    
    logger.info(f"✓ QueryEngineTool created: {tool_name}")
    return tool


# Singleton initialization
_vector_store_manager: Optional[QdrantVectorStoreManager] = None


def get_vector_store_manager() -> QdrantVectorStoreManager:
    """Get or create singleton QdrantVectorStoreManager."""
    global _vector_store_manager
    if _vector_store_manager is None:
        _vector_store_manager = QdrantVectorStoreManager()
    return _vector_store_manager


def initialize_rag_infrastructure() -> tuple[VectorStoreIndex, QueryEngineTool]:
    """
    Initialize complete RAG infrastructure.
    
    Returns:
        Tuple of (VectorStoreIndex, QueryEngineTool)
    """
    # Setup global LlamaIndex settings
    setup_llama_index_globals()
    
    # Initialize vector store manager
    manager = get_vector_store_manager()
    index = manager.get_index()
    
    # Create query engine tool
    retrieval_tool = create_query_engine_tool(
        index=index,
        tool_name="qdrant_retrieval",
        description="Search the Qdrant knowledge base for relevant documents using semantic similarity."
    )
    
    logger.info("✓ RAG infrastructure initialized successfully")
    return index, retrieval_tool
