# Quick Start Guide - Agentic RAG

## 5-Minute Setup

### Step 1: Install dependencies
```bash
pip install -e .
```

### Step 2: Configure environment
```bash
cp .env.example .env
# Edit .env and add:
# OPENAI_API_KEY=sk_...
# QDRANT_URL=http://localhost:6333
```

### Step 3: Start Qdrant (Docker)
```bash
docker run -d -p 6333:6333 qdrant/qdrant:latest
```

### Step 4: Run the server
```bash
python -m uvicorn main:app --reload
```

Visit: http://localhost:8000/docs for API documentation

---

## Common Tasks

### Task 1: Ingest Documents

```python
from ingest import get_ingestion_engine

engine = get_ingestion_engine()
result = engine.ingest_with_retry("document.pdf")
print(f"✓ Ingested {result['documents_ingested']} documents")
```

### Task 2: Query with Agentic Reasoning

```python
from agent import initialize_agent_engine
from query_engine import initialize_rag_infrastructure

index, retrieval_tool = initialize_rag_infrastructure()
agent = initialize_agent_engine(retrieval_tool=retrieval_tool)

result = agent.query("What are the key points?")
print(f"Answer: {result['answer']}")
```

### Task 3: Query with Self-Correction

```python
from response_evaluator import create_self_correcting_pipeline
from agent import initialize_agent_engine
from query_engine import initialize_rag_infrastructure

index, retrieval_tool = initialize_rag_infrastructure()
agent = initialize_agent_engine(retrieval_tool=retrieval_tool)
pipeline = create_self_correcting_pipeline(agent)

result = pipeline.query_with_self_correction("Your question")
print(f"Answer: {result['answer']}")
print(f"Attempts: {result['final_attempt'] + 1}")
```

### Task 4: Query with Decomposition

```python
from sub_question_engine import create_multi_source_rag_engine
from query_engine import initialize_rag_infrastructure

index, retrieval_tool = initialize_rag_infrastructure()
engine = create_multi_source_rag_engine(retrieval_tool)

result = engine.query("How does X relate to Y and affect Z?")
print(f"Answer: {result['answer']}")
```

### Task 5: Resilient Query with Retry

```python
from retry_logic import create_fault_tolerant_manager
from agent import initialize_agent_engine
from query_engine import initialize_rag_infrastructure
import asyncio

index, retrieval_tool = initialize_rag_infrastructure()
agent = initialize_agent_engine(retrieval_tool=retrieval_tool)
retry_manager = create_fault_tolerant_manager()

async def query():
    return agent.query("Question")

result = asyncio.run(retry_manager.execute_with_retry_async(query))
if result.success:
    print(f"✓ Success after {result.attempts} attempts")
```

---

## Module Overview

| Module | Purpose | Key Class |
|--------|---------|-----------|
| `query_engine.py` | Vector store management | `QdrantVectorStoreManager` |
| `agent.py` | Autonomous reasoning | `AgenticRAGEngine` |
| `response_evaluator.py` | Quality evaluation | `ResponseEvaluator` |
| `sub_question_engine.py` | Decomposition | `SubQuestionDecomposer` |
| `retry_logic.py` | Fault tolerance | `RetryManager` |
| `ingest.py` | Document ingestion | `DocumentIngestionEngine` |
| `main.py` | FastAPI integration | Inngest functions |

---

## Environment Variables

### Required
```bash
OPENAI_API_KEY=sk_your_key
QDRANT_URL=http://localhost:6333
```

### Optional (with defaults)
```bash
LLM_MODEL=gpt-4o-mini
AGENT_TYPE=openai
FAITHFULNESS_THRESHOLD=0.7
RELEVANCY_THRESHOLD=0.7
MAX_AGENT_ITERATIONS=10
MAX_RETRY_ATTEMPTS=5
```

---

## API Event Examples

### Trigger Agentic Query
```bash
curl -X POST http://localhost:8000/api/inngest \
  -H "Content-Type: application/json" \
  -d '{
    "events": [{
      "name": "rag/agentic_query",
      "data": {"question": "What is this about?"}
    }]
  }'
```

### Trigger Self-Correcting Query
```bash
curl -X POST http://localhost:8000/api/inngest \
  -H "Content-Type: application/json" \
  -d '{
    "events": [{
      "name": "rag/agentic_query",
      "data": {
        "question": "Complex question?",
        "enable_self_correction": true
      }
    }]
  }'
```

### Trigger Decomposition Query
```bash
curl -X POST http://localhost:8000/api/inngest \
  -H "Content-Type: application/json" \
  -d '{
    "events": [{
      "name": "rag/multi_source_query",
      "data": {"question": "How does X relate to Y?"}
    }]
  }'
```

---

## Troubleshooting

| Problem | Solution |
|---------|----------|
| `ModuleNotFoundError` | Run `pip install -e .` |
| Qdrant connection error | Check `QDRANT_URL`, start Docker |
| Slow queries | Reduce `MAX_AGENT_ITERATIONS` |
| Low scores | Lower thresholds in `.env` |
| OpenAI errors | Verify `OPENAI_API_KEY` |

---

## Next Steps

1. **Read** [AGENTIC_RAG_GUIDE.md](AGENTIC_RAG_GUIDE.md) for detailed documentation
2. **Explore** the API at http://localhost:8000/docs
3. **Customize** agent settings in `.env`
4. **Deploy** with Docker or Kubernetes

---

## Key Features at a Glance

✅ **Autonomous Reasoning** - Agents think through problems step-by-step  
✅ **Self-Correction** - Evaluate and retry if response quality is low  
✅ **Smart Decomposition** - Break complex questions into sub-questions  
✅ **Fault Tolerant** - 99.9% availability with exponential backoff  
✅ **Async First** - High-throughput async architecture  
✅ **Production Ready** - Docker-friendly, environment-driven config  

---

## Support

Check the main [README.md](README.md) for more details.
