"""Local RAG Chatbot - No Docker, No Inngest required"""

from pathlib import Path
import streamlit as st
from dotenv import load_dotenv
import os
from llama_index.core import SimpleDirectoryReader, VectorStoreIndex, StorageContext
from llama_index.vector_stores.qdrant import QdrantVectorStore
from llama_index.llms.openai import OpenAI
from llama_index.core import Settings
from local_qdrant import LocalQdrantManager

load_dotenv()

st.set_page_config(page_title="Local RAG Chatbot", page_icon="🤖", layout="wide")

# Configure LLM
Settings.llm = OpenAI(
    model="gpt-3.5-turbo",
    api_key=os.getenv("OPENAI_API_KEY")
)


@st.cache_resource
def get_qdrant_manager():
    """Get or create Qdrant connection"""
    return LocalQdrantManager()


@st.cache_resource
def get_query_engine():
    """Initialize query engine with documents"""
    qdrant_manager = get_qdrant_manager()
    
    # Load vector store
    vector_store = QdrantVectorStore(
        client=qdrant_manager.get_client(),
        collection_name="documents"
    )
    
    storage_context = StorageContext.from_defaults(vector_store=vector_store)
    index = VectorStoreIndex.from_vector_store(vector_store, storage_context=storage_context)
    
    return index.as_query_engine()


def save_uploaded_file(file) -> Path:
    """Save uploaded file to documents folder"""
    docs_dir = Path("documents")
    docs_dir.mkdir(parents=True, exist_ok=True)
    file_path = docs_dir / file.name
    file_bytes = file.getbuffer()
    file_path.write_bytes(file_bytes)
    return file_path


def ingest_document(file_path: Path):
    """Ingest single document into vector store"""
    try:
        qdrant_manager = get_qdrant_manager()
        qdrant_manager.create_collection("documents")
        
        # Load the document
        documents = SimpleDirectoryReader(input_files=[str(file_path)]).load_data()
        
        if not documents:
            st.error(f"❌ Could not load document: {file_path.name}")
            return False
        
        # Create vector store and ingest
        vector_store = QdrantVectorStore(
            client=qdrant_manager.get_client(),
            collection_name="documents"
        )
        
        storage_context = StorageContext.from_defaults(vector_store=vector_store)
        index = VectorStoreIndex.from_documents(
            documents,
            storage_context=storage_context
        )
        
        st.success(f"✅ Ingested {file_path.name} ({len(documents)} document chunks)")
        return True
    except Exception as e:
        st.error(f"❌ Error ingesting document: {e}")
        return False


# ============================================================================
# SIDEBAR - Document Management
# ============================================================================

with st.sidebar:
    st.title("📚 Document Management")
    
    # Upload section
    st.subheader("Upload Documents")
    uploaded_files = st.file_uploader(
        "Choose PDF or TXT files",
        type=["pdf", "txt", "md"],
        accept_multiple_files=True
    )
    
    if uploaded_files:
        if st.button("📤 Upload and Ingest", use_container_width=True):
            progress_bar = st.progress(0)
            for i, uploaded_file in enumerate(uploaded_files):
                with st.spinner(f"Processing {uploaded_file.name}..."):
                    file_path = save_uploaded_file(uploaded_file)
                    success = ingest_document(file_path)
                    progress = (i + 1) / len(uploaded_files)
                    progress_bar.progress(progress)
            st.balloons()
    
    st.divider()
    
    # Connection status
    st.subheader("Status")
    try:
        qdrant_manager = get_qdrant_manager()
        if qdrant_manager.health_check():
            st.info("✅ Connected to Qdrant")
    except Exception as e:
        st.error(f"❌ Qdrant Error: {e}")


# ============================================================================
# MAIN - Query Interface
# ============================================================================

st.title("🤖 Local RAG Chatbot")
st.markdown("Ask questions about your uploaded documents")

# Initialize chat history
if "messages" not in st.session_state:
    st.session_state.messages = []

# Display chat history
for message in st.session_state.messages:
    with st.chat_message(message["role"]):
        st.markdown(message["content"])

# Chat input
if prompt := st.chat_input("Ask a question about your documents..."):
    # Add user message to history
    st.session_state.messages.append({"role": "user", "content": prompt})
    
    with st.chat_message("user"):
        st.markdown(prompt)
    
    # Generate response
    with st.chat_message("assistant"):
        try:
            with st.spinner("🤔 Thinking..."):
                query_engine = get_query_engine()
                response = query_engine.query(prompt)
                answer = str(response)
            
            st.markdown(answer)
            st.session_state.messages.append({"role": "assistant", "content": answer})
        except Exception as e:
            error_msg = f"❌ Error: {str(e)}"
            st.error(error_msg)
            st.session_state.messages.append({"role": "assistant", "content": error_msg})


# ============================================================================
# Footer
# ============================================================================

st.divider()
st.caption("💡 Local RAG - No Docker required. Documents are stored in ./documents and indexed in ./qdrant_storage")
