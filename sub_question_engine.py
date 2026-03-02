"""
Sub-Question Decomposition Module: Breaks complex multi-part questions into separate queries.
Uses SubQuestionQueryEngine for systematic information retrieval and synthesis.
"""

import os
import logging
from typing import Optional, List, Dict, Any
from dataclasses import dataclass
from dotenv import load_dotenv

from llama_index.core.query_engine import SubQuestionQueryEngine
from llama_index.core.tools import QueryEngineTool, ToolMetadata
from llama_index.core import VectorStoreIndex, Settings

load_dotenv()

logger = logging.getLogger(__name__)


@dataclass
class SubQuestion:
    """Represents a decomposed sub-question."""
    question: str
    tool_name: str
    answer: Optional[str] = None
    confidence_score: float = 0.0
    source_tool: str = None


@dataclass
class DecompositionResult:
    """Result of question decomposition and answering."""
    original_query: str
    sub_questions: List[SubQuestion]
    synthesized_answer: str
    decomposition_successful: bool
    num_sub_questions: int
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return {
            "original_query": self.original_query,
            "sub_questions": [
                {
                    "question": sq.question,
                    "tool_name": sq.tool_name,
                    "answer": sq.answer,
                    "confidence_score": sq.confidence_score,
                    "source_tool": sq.source_tool,
                }
                for sq in self.sub_questions
            ],
            "synthesized_answer": self.synthesized_answer,
            "decomposition_successful": self.decomposition_successful,
            "num_sub_questions": self.num_sub_questions,
        }


class SubQuestionDecomposer:
    """Decomposes complex queries into sub-questions for better retrieval."""
    
    def __init__(
        self,
        query_engine_tools: List[QueryEngineTool],
        use_async: bool = False,
    ):
        """
        Initialize SubQuestionDecomposer.
        
        Args:
            query_engine_tools: List of QueryEngineTool for different data sources
            use_async: Enable async decomposition
        """
        self.query_engine_tools = query_engine_tools
        self.use_async = use_async
        self._sub_question_engine: Optional[SubQuestionQueryEngine] = None
        
        logger.info(f"✓ SubQuestionDecomposer initialized with {len(query_engine_tools)} tools")
    
    def _initialize_engine(self) -> SubQuestionQueryEngine:
        """Initialize SubQuestionQueryEngine."""
        if self._sub_question_engine is None:
            try:
                llm = Settings.llm
                if llm is None:
                    raise ValueError("Settings.llm not configured. Call setup_llama_index_globals() first.")
                
                self._sub_question_engine = SubQuestionQueryEngine.from_query_engine_tools(
                    query_engine_tools=self.query_engine_tools,
                    llm=llm,
                    verbose=True,
                )
                logger.info(f"✓ SubQuestionQueryEngine initialized")
            except Exception as e:
                logger.error(f"✗ Failed to initialize SubQuestionQueryEngine: {e}")
                raise
        return self._sub_question_engine
    
    def decompose_query(self, query: str) -> DecompositionResult:
        """
        Decompose complex query into sub-questions and get answers.
        
        Args:
            query: Original query
            
        Returns:
            DecompositionResult with sub-questions and answers
        """
        try:
            engine = self._initialize_engine()
            logger.info(f"🔍 Decomposing query: {query}")
            
            # Run decomposition and answering
            response = engine.query(query)
            
            # Extract sub-questions from agent's reasoning
            sub_questions = self._extract_sub_questions(response)
            
            result = DecompositionResult(
                original_query=query,
                sub_questions=sub_questions,
                synthesized_answer=str(response),
                decomposition_successful=True,
                num_sub_questions=len(sub_questions),
            )
            
            logger.info(
                f"✓ Query decomposed into {len(sub_questions)} sub-questions"
            )
            return result
        
        except Exception as e:
            logger.error(f"✗ Query decomposition failed: {e}")
            return DecompositionResult(
                original_query=query,
                sub_questions=[],
                synthesized_answer=None,
                decomposition_successful=False,
                num_sub_questions=0,
            )
    
    async def decompose_query_async(self, query: str) -> DecompositionResult:
        """
        Asynchronously decompose query into sub-questions.
        
        Args:
            query: Original query
            
        Returns:
            DecompositionResult with sub-questions and answers
        """
        try:
            engine = self._initialize_engine()
            logger.info(f"🔍 Decomposing query (async): {query}")
            
            # Run async decomposition
            response = await engine.aquery(query)
            
            # Extract sub-questions
            sub_questions = self._extract_sub_questions(response)
            
            result = DecompositionResult(
                original_query=query,
                sub_questions=sub_questions,
                synthesized_answer=str(response),
                decomposition_successful=True,
                num_sub_questions=len(sub_questions),
            )
            
            logger.info(
                f"✓ Query decomposed (async) into {len(sub_questions)} sub-questions"
            )
            return result
        
        except Exception as e:
            logger.error(f"✗ Async query decomposition failed: {e}")
            return DecompositionResult(
                original_query=query,
                sub_questions=[],
                synthesized_answer=None,
                decomposition_successful=False,
                num_sub_questions=0,
            )
    
    @staticmethod
    def _extract_sub_questions(response: Any) -> List[SubQuestion]:
        """
        Extract sub-questions from engine response.
        
        Args:
            response: SubQuestionQueryEngine response
            
        Returns:
            List of extracted SubQuestion objects
        """
        sub_questions = []
        
        # Try to extract from response metadata
        if hasattr(response, "metadata"):
            if isinstance(response.metadata, dict):
                if "sub_questions" in response.metadata:
                    sq_data = response.metadata["sub_questions"]
                    if isinstance(sq_data, list):
                        for sq in sq_data:
                            if isinstance(sq, dict):
                                sub_questions.append(
                                    SubQuestion(
                                        question=sq.get("question", ""),
                                        tool_name=sq.get("tool_name", ""),
                                        answer=sq.get("answer"),
                                        confidence_score=sq.get("confidence_score", 0.0),
                                        source_tool=sq.get("source_tool"),
                                    )
                                )
        
        return sub_questions


class MultiSourceRAGEngine:
    """RAG engine supporting multiple data sources with sub-question decomposition."""
    
    def __init__(
        self,
        retrieval_tools: Dict[str, QueryEngineTool],
        enable_decomposition: bool = True,
        use_async: bool = False,
    ):
        """
        Initialize MultiSourceRAGEngine.
        
        Args:
            retrieval_tools: Dict of tool_name -> QueryEngineTool
            enable_decomposition: Enable automatic query decomposition
            use_async: Enable async operations
        """
        self.retrieval_tools = retrieval_tools
        self.enable_decomposition = enable_decomposition
        self.use_async = use_async
        
        self._decomposer: Optional[SubQuestionDecomposer] = None
        
        if enable_decomposition:
            tools_list = list(retrieval_tools.values())
            self._decomposer = SubQuestionDecomposer(
                query_engine_tools=tools_list,
                use_async=use_async,
            )
        
        logger.info(
            f"✓ MultiSourceRAGEngine initialized with {len(retrieval_tools)} sources"
        )
    
    def query(self, question: str) -> Dict[str, Any]:
        """
        Query with optional decomposition.
        
        Args:
            question: User question
            
        Returns:
            Dictionary with answer and decomposition info
        """
        if not self.enable_decomposition or self._decomposer is None:
            raise ValueError("Decomposition is disabled or not initialized")
        
        try:
            result = self._decomposer.decompose_query(question)
            return {
                "answer": result.synthesized_answer,
                "decomposition": result.to_dict(),
                "success": result.decomposition_successful,
            }
        except Exception as e:
            logger.error(f"✗ Query failed: {e}")
            return {
                "answer": None,
                "decomposition": None,
                "success": False,
                "error": str(e),
            }
    
    async def query_async(self, question: str) -> Dict[str, Any]:
        """
        Asynchronously query with decomposition.
        
        Args:
            question: User question
            
        Returns:
            Dictionary with answer and decomposition info
        """
        if not self.enable_decomposition or self._decomposer is None:
            raise ValueError("Decomposition is disabled or not initialized")
        
        try:
            result = await self._decomposer.decompose_query_async(question)
            return {
                "answer": result.synthesized_answer,
                "decomposition": result.to_dict(),
                "success": result.decomposition_successful,
            }
        except Exception as e:
            logger.error(f"✗ Async query failed: {e}")
            return {
                "answer": None,
                "decomposition": None,
                "success": False,
                "error": str(e),
            }


def create_multi_source_rag_engine(
    retrieval_tool: QueryEngineTool,
    additional_tools: List[QueryEngineTool] = None,
) -> MultiSourceRAGEngine:
    """
    Create multi-source RAG engine with decomposition.
    
    Args:
        retrieval_tool: Primary retrieval tool
        additional_tools: Optional secondary tools for different data sources
        
    Returns:
        Configured MultiSourceRAGEngine
    """
    tools_dict = {"primary": retrieval_tool}
    
    if additional_tools:
        for i, tool in enumerate(additional_tools):
            tools_dict[f"secondary_{i}"] = tool
    
    engine = MultiSourceRAGEngine(
        retrieval_tools=tools_dict,
        enable_decomposition=True,
    )
    
    logger.info(f"✓ Multi-source RAG engine created with {len(tools_dict)} tools")
    return engine
