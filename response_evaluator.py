"""
Response Evaluator Module: Implements faithfulness and relevancy evaluation for self-correction.
If scores fall below thresholds, the agent automatically refines its query and retries.
"""

import os
import logging
from typing import Optional, Dict, Any, List
from dataclasses import dataclass
from dotenv import load_dotenv

from llama_index.core.evaluation import FaithfulnessEvaluator, RelevancyEvaluator
from llama_index.core.evaluation.retriever import RetrieverEvaluator
from llama_index.llms.openai import OpenAI

load_dotenv()

logger = logging.getLogger(__name__)


@dataclass
class EvaluationResult:
    """Result of response evaluation."""
    response: str
    faithfulness_score: float
    relevancy_score: float
    is_passing: bool
    retry_suggested: bool
    refined_query: Optional[str] = None
    evaluation_metadata: Dict[str, Any] = None
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return {
            "response": self.response,
            "faithfulness_score": self.faithfulness_score,
            "relevancy_score": self.relevancy_score,
            "is_passing": self.is_passing,
            "retry_suggested": self.retry_suggested,
            "refined_query": self.refined_query,
            "evaluation_metadata": self.evaluation_metadata or {},
        }


class ResponseEvaluator:
    """Evaluates response quality and suggests self-correction strategies."""
    
    def __init__(
        self,
        faithfulness_threshold: float = 0.7,
        relevancy_threshold: float = 0.7,
        llm_model: str = "gpt-4o-mini",
        openai_api_key: str = None,
    ):
        """
        Initialize ResponseEvaluator.
        
        Args:
            faithfulness_threshold: Score threshold for faithfulness (0-1)
            relevancy_threshold: Score threshold for relevancy (0-1)
            llm_model: OpenAI LLM model for evaluation
            openai_api_key: OpenAI API key (env: OPENAI_API_KEY)
        """
        self.faithfulness_threshold = faithfulness_threshold
        self.relevancy_threshold = relevancy_threshold
        self.llm_model = llm_model
        self.openai_api_key = openai_api_key or os.getenv("OPENAI_API_KEY")
        
        if not self.openai_api_key:
            raise ValueError("OPENAI_API_KEY not found in environment")
        
        self._llm: Optional[OpenAI] = None
        self._faithfulness_evaluator: Optional[FaithfulnessEvaluator] = None
        self._relevancy_evaluator: Optional[RelevancyEvaluator] = None
        
        logger.info(f"✓ ResponseEvaluator initialized")
    
    def _initialize_llm(self) -> OpenAI:
        """Initialize LLM for evaluation."""
        if self._llm is None:
            self._llm = OpenAI(
                model=self.llm_model,
                api_key=self.openai_api_key,
                temperature=0.0,  # Deterministic for evaluation
            )
        return self._llm
    
    def _initialize_faithfulness_evaluator(self) -> FaithfulnessEvaluator:
        """Initialize faithfulness evaluator."""
        if self._faithfulness_evaluator is None:
            llm = self._initialize_llm()
            self._faithfulness_evaluator = FaithfulnessEvaluator(llm=llm)
        return self._faithfulness_evaluator
    
    def _initialize_relevancy_evaluator(self) -> RelevancyEvaluator:
        """Initialize relevancy evaluator."""
        if self._relevancy_evaluator is None:
            llm = self._initialize_llm()
            self._relevancy_evaluator = RelevancyEvaluator(llm=llm)
        return self._relevancy_evaluator
    
    def evaluate_response(
        self,
        query: str,
        response: str,
        retrieved_contexts: List[str] = None,
    ) -> EvaluationResult:
        """
        Evaluate response quality using faithfulness and relevancy metrics.
        
        Args:
            query: Original query
            response: Generated response
            retrieved_contexts: Context documents used for generation
            
        Returns:
            EvaluationResult with scores and self-correction recommendations
        """
        try:
            faithfulness_score = 0.0
            relevancy_score = 0.0
            
            # Evaluate faithfulness (is the response grounded in the context?)
            if retrieved_contexts:
                try:
                    faithfulness_eval = self._initialize_faithfulness_evaluator()
                    # Convert contexts to string format for evaluation
                    contexts_str = "\n\n".join(retrieved_contexts)
                    
                    faithful_result = faithfulness_eval.evaluate(
                        response=response,
                        contexts=[contexts_str]
                    )
                    faithfulness_score = float(faithful_result.score or 0.5)
                    logger.info(f"📊 Faithfulness score: {faithfulness_score:.2f}")
                except Exception as e:
                    logger.warning(f"⚠ Faithfulness evaluation failed: {e}")
                    faithfulness_score = 0.5
            
            # Evaluate relevancy (does the response address the query?)
            try:
                relevancy_eval = self._initialize_relevancy_evaluator()
                relevant_result = relevancy_eval.evaluate(
                    query=query,
                    response=response
                )
                relevancy_score = float(relevant_result.score or 0.5)
                logger.info(f"📊 Relevancy score: {relevancy_score:.2f}")
            except Exception as e:
                logger.warning(f"⚠ Relevancy evaluation failed: {e}")
                relevancy_score = 0.5
            
            # Determine if response passes quality threshold
            is_passing = (
                faithfulness_score >= self.faithfulness_threshold and
                relevancy_score >= self.relevancy_threshold
            )
            
            # Suggest retry with refined query if failing
            retry_suggested = not is_passing
            refined_query = None
            
            if retry_suggested:
                refined_query = self._generate_refined_query(
                    original_query=query,
                    response=response,
                    faithfulness_score=faithfulness_score,
                    relevancy_score=relevancy_score,
                )
                logger.info(f"🔄 Suggesting refined query: {refined_query}")
            
            result = EvaluationResult(
                response=response,
                faithfulness_score=faithfulness_score,
                relevancy_score=relevancy_score,
                is_passing=is_passing,
                retry_suggested=retry_suggested,
                refined_query=refined_query,
                evaluation_metadata={
                    "query": query,
                    "faithfulness_threshold": self.faithfulness_threshold,
                    "relevancy_threshold": self.relevancy_threshold,
                }
            )
            
            return result
        
        except Exception as e:
            logger.error(f"✗ Evaluation failed: {e}")
            # Return passing by default on error (fail-open)
            return EvaluationResult(
                response=response,
                faithfulness_score=0.5,
                relevancy_score=0.5,
                is_passing=True,
                retry_suggested=False,
                evaluation_metadata={"error": str(e)}
            )
    
    def _generate_refined_query(
        self,
        original_query: str,
        response: str,
        faithfulness_score: float,
        relevancy_score: float,
    ) -> str:
        """
        Generate a refined query based on evaluation scores.
        
        Args:
            original_query: Original user query
            response: Generated response
            faithfulness_score: Faithfulness score
            relevancy_score: Relevancy score
            
        Returns:
            Refined query for retry
        """
        issues = []
        if faithfulness_score < self.faithfulness_threshold:
            issues.append("not grounded in source documents")
        if relevancy_score < self.relevancy_threshold:
            issues.append("doesn't fully address the question")
        
        issues_str = " and ".join(issues) if issues else "low quality"
        
        # Generate refined query prompt
        refined_query = (
            f"The previous answer was {issues_str}. "
            f"Original question: {original_query}. "
            f"Please search for more specific or detailed information."
        )
        
        return refined_query


class SelfCorrectingRAGPipeline:
    """RAG pipeline with automatic self-correction via evaluation."""
    
    def __init__(
        self,
        agent,  # AgenticRAGEngine
        response_evaluator: ResponseEvaluator,
        max_retries: int = 2,
    ):
        """
        Initialize self-correcting pipeline.
        
        Args:
            agent: AgenticRAGEngine instance
            response_evaluator: ResponseEvaluator instance
            max_retries: Maximum retry attempts for low-quality responses
        """
        self.agent = agent
        self.response_evaluator = response_evaluator
        self.max_retries = max_retries
        
        logger.info(f"✓ Self-correcting pipeline initialized (max_retries={max_retries})")
    
    def query_with_self_correction(
        self,
        question: str,
        retrieved_contexts: List[str] = None,
    ) -> Dict[str, Any]:
        """
        Query agent with automatic self-correction.
        
        Args:
            question: User question
            retrieved_contexts: Optional context for evaluation
            
        Returns:
            Dictionary with final answer, evaluation results, and retry info
        """
        attempt = 0
        current_query = question
        all_evaluations = []
        
        while attempt <= self.max_retries:
            logger.info(f"🔄 Query attempt {attempt + 1}/{self.max_retries + 1}")
            
            # Get agent response
            agent_response = self.agent.query(current_query)
            
            if not agent_response["success"]:
                logger.error(f"✗ Agent query failed: {agent_response.get('error')}")
                return {
                    "answer": None,
                    "evaluations": all_evaluations,
                    "final_attempt": attempt,
                    "success": False,
                    "error": agent_response.get("error"),
                }
            
            answer = agent_response["answer"]
            
            # Evaluate response quality
            eval_result = self.response_evaluator.evaluate_response(
                query=current_query,
                response=answer,
                retrieved_contexts=retrieved_contexts,
            )
            all_evaluations.append(eval_result)
            
            logger.info(
                f"📊 Evaluation: Faithfulness={eval_result.faithfulness_score:.2f}, "
                f"Relevancy={eval_result.relevancy_score:.2f}, "
                f"Passing={eval_result.is_passing}"
            )
            
            # Check if response passes quality threshold
            if eval_result.is_passing or attempt >= self.max_retries:
                logger.info(f"✓ Final answer accepted (attempt {attempt + 1})")
                return {
                    "answer": answer,
                    "evaluations": [e.to_dict() for e in all_evaluations],
                    "final_attempt": attempt,
                    "success": True,
                    "required_retries": attempt,
                    "agent_chain_of_thought": agent_response.get("agent_chain_of_thought"),
                }
            
            # Prepare for retry with refined query
            if eval_result.refined_query:
                current_query = eval_result.refined_query
                logger.info(f"🔄 Retrying with refined query: {current_query}")
            
            attempt += 1
        
        # Fallback (should not reach here with current logic)
        return {
            "answer": all_evaluations[-1].response if all_evaluations else None,
            "evaluations": [e.to_dict() for e in all_evaluations],
            "final_attempt": attempt - 1,
            "success": len(all_evaluations) > 0,
            "required_retries": attempt - 1,
        }


def create_self_correcting_pipeline(
    agent,
    faithfulness_threshold: float = 0.7,
    relevancy_threshold: float = 0.7,
    max_retries: int = 2,
) -> SelfCorrectingRAGPipeline:
    """
    Create self-correcting RAG pipeline.
    
    Args:
        agent: AgenticRAGEngine instance
        faithfulness_threshold: Score threshold
        relevancy_threshold: Score threshold  
        max_retries: Max retry attempts
        
    Returns:
        Configured SelfCorrectingRAGPipeline
    """
    evaluator = ResponseEvaluator(
        faithfulness_threshold=faithfulness_threshold,
        relevancy_threshold=relevancy_threshold,
    )
    
    pipeline = SelfCorrectingRAGPipeline(
        agent=agent,
        response_evaluator=evaluator,
        max_retries=max_retries,
    )
    
    logger.info("✓ Self-correcting RAG pipeline created")
    return pipeline
