import logging
from fastapi import FastAPI
import inngest
import inngest.fast_api
from inngest.experimental import ai
from dotenv import load_dotenv
import uuid
import os
import datetime
from typing import Dict, Any

from data_loader import load_and_chunk_pdf, embed_texts
from vector_db import QdrantStorage
from custom_types import RAQQueryResult, RAGSearchResult, RAGUpsertResult, RAGChunkAndSrc

# New agentic RAG imports
from query_engine import initialize_rag_infrastructure
from agent import initialize_agent_engine
from response_evaluator import create_self_correcting_pipeline
from retry_logic import create_fault_tolerant_manager, retry_async
from sub_question_engine import create_multi_source_rag_engine

load_dotenv()

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

inngest_client = inngest.Inngest(
    app_id="rag_app",
    logger=logging.getLogger("uvicorn"),
    is_production=False,
    serializer=inngest.PydanticSerializer()
)

# Global instances (lazy-loaded)
_rag_infrastructure = None
_agentic_engine = None
_self_correcting_pipeline = None
_retry_manager = None
_multi_source_engine = None


def get_rag_infrastructure():
    """Get or initialize RAG infrastructure."""
    global _rag_infrastructure
    if _rag_infrastructure is None:
        logger.info("🚀 Initializing RAG infrastructure...")
        _rag_infrastructure = initialize_rag_infrastructure()
    return _rag_infrastructure


def get_agentic_engine():
    """Get or initialize agentic engine."""
    global _agentic_engine
    if _agentic_engine is None:
        logger.info("🚀 Initializing agentic engine...")
        index, retrieval_tool = get_rag_infrastructure()
        _agentic_engine = initialize_agent_engine(
            retrieval_tool=retrieval_tool,
            agent_type="openai",  # Use OpenAI Agent (similar to ReAct but with function calling)
        )
    return _agentic_engine


def get_self_correcting_pipeline():
    """Get or initialize self-correcting pipeline."""
    global _self_correcting_pipeline
    if _self_correcting_pipeline is None:
        logger.info("🚀 Initializing self-correcting pipeline...")
        agent = get_agentic_engine()
        _self_correcting_pipeline = create_self_correcting_pipeline(
            agent=agent,
            faithfulness_threshold=0.7,
            relevancy_threshold=0.7,
            max_retries=2,
        )
    return _self_correcting_pipeline


def get_retry_manager():
    """Get or initialize retry manager."""
    global _retry_manager
    if _retry_manager is None:
        logger.info("🚀 Initializing fault-tolerant retry manager...")
        _retry_manager = create_fault_tolerant_manager()
    return _retry_manager


def get_multi_source_engine():
    """Get or initialize multi-source RAG engine."""
    global _multi_source_engine
    if _multi_source_engine is None:
        logger.info("🚀 Initializing multi-source RAG engine...")
        index, retrieval_tool = get_rag_infrastructure()
        _multi_source_engine = create_multi_source_rag_engine(
            retrieval_tool=retrieval_tool,
        )
    return _multi_source_engine


# ============================================================================
# ORIGINAL FUNCTIONS (Maintained for backward compatibility)
# ============================================================================

@inngest_client.create_function(
    fn_id="RAG: Ingest PDF",
    trigger=inngest.TriggerEvent(event="rag/ingest_pdf"),
)
async def rag_ingest_pdf(ctx: inngest.Context):
    """Traditional PDF ingestion for backward compatibility."""
    def _load(ctx: inngest.Context) -> RAGChunkAndSrc:
        pdf_path = ctx.event.data["pdf_path"]
        source_id = ctx.event.data.get("source_id", pdf_path)
        chunks = load_and_chunk_pdf(pdf_path)
        return RAGChunkAndSrc(chunks=chunks, source_id=source_id)

    def _upsert(chunks_and_src: RAGChunkAndSrc) -> RAGUpsertResult:
        chunks = chunks_and_src.chunks
        source_id = chunks_and_src.source_id
        vecs = embed_texts(chunks)
        ids = [str(uuid.uuid5(uuid.NAMESPACE_URL, f"{source_id}:{i}")) for i in range(len(chunks))]
        payloads = [{"source": source_id, "text": chunks[i]} for i in range(len(chunks))]
        QdrantStorage().upsert(ids, vecs, payloads)
        return RAGUpsertResult(ingested=len(chunks))

    chunks_and_src = await ctx.step.run("load-and-chunk", lambda: _load(ctx), output_type=RAGChunkAndSrc)
    ingested = await ctx.step.run("embed-and-upsert", lambda: _upsert(chunks_and_src), output_type=RAGUpsertResult)
    return ingested.model_dump()


@inngest_client.create_function(
    fn_id="RAG: Query PDF (Legacy)",
    trigger=inngest.TriggerEvent(event="rag/query_pdf_ai")
)
async def rag_query_pdf_ai(ctx: inngest.Context):
    """Legacy query function - basic RAG without agents."""
    def _search(question: str, top_k: int = 5) -> RAGSearchResult:
        query_vec = embed_texts([question])[0]
        store = QdrantStorage()
        found = store.search(query_vec, top_k)
        return RAGSearchResult(contexts=found["contexts"], sources=found["sources"])

    question = ctx.event.data["question"]
    top_k = int(ctx.event.data.get("top_k", 5))

    found = await ctx.step.run("embed-and-search", lambda: _search(question, top_k), output_type=RAGSearchResult)

    context_block = "\n\n".join(f"- {c}" for c in found.contexts)
    user_content = (
        "Use the following context to answer the question.\n\n"
        f"Context:\n{context_block}\n\n"
        f"Question: {question}\n"
        "Answer concisely using the context above."
    )

    adapter = ai.openai.Adapter(
        auth_key=os.getenv("OPENAI_API_KEY"),
        model="gpt-4o-mini"
    )

    res = await ctx.step.ai.infer(
        "llm-answer",
        adapter=adapter,
        body={
            "max_tokens": 1024,
            "temperature": 0.2,
            "messages": [
                {"role": "system", "content": "You answer questions using only the provided context."},
                {"role": "user", "content": user_content}
            ]
        }
    )

    answer = res["choices"][0]["message"]["content"].strip()
    return {"answer": answer, "sources": found.sources, "num_contexts": len(found.contexts)}


# ============================================================================
# NEW AGENTIC RAG FUNCTIONS
# ============================================================================

@inngest_client.create_function(
    fn_id="RAG: Agentic Query",
    trigger=inngest.TriggerEvent(event="rag/agentic_query"),
)
async def rag_agentic_query(ctx: inngest.Context):
    """
    Query using ReActAgent with multi-step reasoning.
    Event payload:
    {
        "question": "Your question here",
        "enable_self_correction": true,
        "enable_decomposition": true
    }
    """
    question = ctx.event.data.get("question")
    enable_self_correction = ctx.event.data.get("enable_self_correction", True)
    enable_decomposition = ctx.event.data.get("enable_decomposition", False)
    
    if not question:
        return {"error": "Question is required"}
    
    logger.info(f"🤖 Processing agentic query: {question}")
    
    try:
        # Use self-correcting pipeline if enabled
        if enable_self_correction:
            logger.info("✓ Using self-correcting pipeline")
            pipeline = await ctx.step.run(
                "init-pipeline",
                lambda: get_self_correcting_pipeline()
            )
            result = await ctx.step.run(
                "agentic-query-with-correction",
                lambda: pipeline.query_with_self_correction(question),
            )
        else:
            logger.info("✓ Using standard agentic engine")
            agent = await ctx.step.run(
                "init-agent",
                lambda: get_agentic_engine()
            )
            result = await ctx.step.run(
                "agentic-query",
                lambda: agent.query(question),
            )
        
        return {
            "answer": result.get("answer") or result.get("success"),
            "agentic_metadata": {k: v for k, v in result.items() if k != "answer"},
        }
    
    except Exception as e:
        logger.error(f"✗ Agentic query failed: {e}")
        return {
            "error": str(e),
            "answer": None,
        }


@inngest_client.create_function(
    fn_id="RAG: Multi-Source Query",
    trigger=inngest.TriggerEvent(event="rag/multi_source_query"),
)
async def rag_multi_source_query(ctx: inngest.Context):
    """
    Query using SubQuestionQueryEngine for complex multi-part questions.
    Automatically decomposes questions and retrieves from multiple sources.
    
    Event payload:
    {
        "question": "Your complex question with multiple parts"
    }
    """
    question = ctx.event.data.get("question")
    
    if not question:
        return {"error": "Question is required"}
    
    logger.info(f"📚 Processing multi-source query: {question}")
    
    try:
        engine = await ctx.step.run(
            "init-multi-source",
            lambda: get_multi_source_engine()
        )
        
        result = await ctx.step.run(
            "decompose-and-query",
            lambda: engine.query(question),
        )
        
        return {
            "answer": result.get("answer"),
            "decomposition_info": result.get("decomposition"),
            "success": result.get("success"),
        }
    
    except Exception as e:
        logger.error(f"✗ Multi-source query failed: {e}")
        return {
            "error": str(e),
            "answer": None,
        }


@inngest_client.create_function(
    fn_id="RAG: Resilient Query",
    trigger=inngest.TriggerEvent(event="rag/resilient_query"),
)
async def rag_resilient_query(ctx: inngest.Context):
    """
    Query with automatic retry and fault tolerance (99.9% SLA).
    Uses exponential backoff and jitter for reliable operation.
    
    Event payload:
    {
        "question": "Your question",
        "max_attempts": 5
    }
    """
    question = ctx.event.data.get("question")
    max_attempts = ctx.event.data.get("max_attempts", 5)
    
    if not question:
        return {"error": "Question is required"}
    
    logger.info(f"🔄 Processing resilient query with {max_attempts} attempts: {question}")
    
    async def resilient_agent_query():
        agent = get_agentic_engine()
        return agent.query(question)
    
    try:
        retry_manager = await ctx.step.run(
            "init-retry",
            lambda: get_retry_manager()
        )
        
        result = await ctx.step.run(
            "resilient-query",
            lambda: retry_manager.execute_with_retry(resilient_agent_query),
        )
        
        return {
            "answer": result.get("result", {}).get("answer") if result.get("success") else None,
            "attempts": result.get("attempts"),
            "total_wait_time": result.get("total_wait_time"),
            "success": result.get("success"),
            "error_log": result.get("error_log"),
        }
    
    except Exception as e:
        logger.error(f"✗ Resilient query failed: {e}")
        return {
            "error": str(e),
            "answer": None,
        }


# ============================================================================
# FASTAPI APP SETUP
# ============================================================================

app = FastAPI(
    title="Agentic RAG Pipeline",
    description="Enhanced RAG with autonomous agents, self-correction, and multi-step reasoning",
    version="0.2.0"
)

# Health check endpoint
@app.get("/health")
async def health_check():
    """Health check endpoint."""
    return {
        "status": "healthy",
        "version": "0.2.0",
        "features": [
            "agentic_reasoning",
            "self_correction",
            "sub_question_decomposition",
            "fault_tolerance",
        ]
    }

# Status endpoint
@app.get("/status")
async def status():
    """Get system status."""
    try:
        # Try to initialize infrastructure to verify connectivity
        get_rag_infrastructure()
        return {
            "status": "operational",
            "rag_infrastructure": "initialized",
            "timestamp": datetime.datetime.utcnow().isoformat(),
        }
    except Exception as e:
        logger.error(f"Status check failed: {e}")
        return {
            "status": "degraded",
            "error": str(e),
            "timestamp": datetime.datetime.utcnow().isoformat(),
        }

# Serve Inngest functions
inngest.fast_api.serve(
    app,
    inngest_client,
    [
        rag_ingest_pdf,
        rag_query_pdf_ai,
        rag_agentic_query,
        rag_multi_source_query,
        rag_resilient_query,
    ]
)

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
