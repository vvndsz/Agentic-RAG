"""
Agent Module: Implements ReActAgent and OpenAIAgent for autonomous reasoning and multi-step problem solving.
Provides "thinking" capability before generating answers.
"""

import os
import logging
from typing import Optional, List, Any, Dict
from dotenv import load_dotenv

from llama_index.core.agent import ReActAgent, OpenAIAgent
from llama_index.core.tools import QueryEngineTool, Tool, FunctionTool
from llama_index.llms.openai import OpenAI
from llama_index.core import Settings

load_dotenv()

logger = logging.getLogger(__name__)


class AgenticRAGEngine:
    """Manages autonomous RAG agent with reasoning loops."""
    
    def __init__(
        self,
        tools: List[QueryEngineTool],
        agent_type: str = "react",
        llm_model: str = "gpt-4o-mini",
        openai_api_key: str = None,
        max_iterations: int = 10,
        enable_verbose_logging: bool = True,
    ):
        """
        Initialize AgenticRAGEngine.
        
        Args:
            tools: List of tools (QueryEngineTool) for agent to use
            agent_type: "react" for ReActAgent or "openai" for OpenAIAgent
            llm_model: OpenAI LLM model name
            openai_api_key: OpenAI API key (env: OPENAI_API_KEY)
            max_iterations: Maximum reasoning loop iterations
            enable_verbose_logging: Enable verbose agent logging
        """
        self.tools = tools
        self.agent_type = agent_type.lower()
        self.llm_model = llm_model
        self.openai_api_key = openai_api_key or os.getenv("OPENAI_API_KEY")
        self.max_iterations = max_iterations
        self.enable_verbose_logging = enable_verbose_logging
        
        if not self.openai_api_key:
            raise ValueError("OPENAI_API_KEY not found in environment")
        
        self._agent: Optional[ReActAgent | OpenAIAgent] = None
        self._llm: Optional[OpenAI] = None
        
        logger.info(f"✓ AgenticRAGEngine initialized with agent_type={agent_type}")
    
    def _initialize_llm(self) -> OpenAI:
        """Initialize LLM instance."""
        if self._llm is None:
            self._llm = OpenAI(
                model=self.llm_model,
                api_key=self.openai_api_key,
                temperature=0.2,
            )
            logger.info(f"✓ LLM initialized: {self.llm_model}")
        return self._llm
    
    def _initialize_react_agent(self) -> ReActAgent:
        """Initialize ReActAgent for reasoning with external tools."""
        try:
            llm = self._initialize_llm()
            agent = ReActAgent.from_tools(
                tools=self.tools,
                llm=llm,
                verbose=self.enable_verbose_logging,
                max_iterations=self.max_iterations,
            )
            logger.info(f"✓ ReActAgent initialized with {len(self.tools)} tools")
            return agent
        except Exception as e:
            logger.error(f"✗ Failed to initialize ReActAgent: {e}")
            raise
    
    def _initialize_openai_agent(self) -> OpenAIAgent:
        """Initialize OpenAIAgent using function calling."""
        try:
            llm = self._initialize_llm()
            agent = OpenAIAgent.from_tools(
                tools=self.tools,
                llm=llm,
                verbose=self.enable_verbose_logging,
                max_iterations=self.max_iterations,
            )
            logger.info(f"✓ OpenAIAgent initialized with {len(self.tools)} tools")
            return agent
        except Exception as e:
            logger.error(f"✗ Failed to initialize OpenAIAgent: {e}")
            raise
    
    def initialize_agent(self) -> ReActAgent | OpenAIAgent:
        """Initialize agent based on configured type."""
        if self._agent is None:
            if self.agent_type == "react":
                self._agent = self._initialize_react_agent()
            elif self.agent_type == "openai":
                self._agent = self._initialize_openai_agent()
            else:
                raise ValueError(f"Unknown agent_type: {self.agent_type}")
        return self._agent
    
    def get_agent(self) -> ReActAgent | OpenAIAgent:
        """Get initialized agent."""
        return self.initialize_agent()
    
    async def query_async(self, question: str) -> Dict[str, Any]:
        """
        Query agent asynchronously with reasoning.
        
        Args:
            question: User question
            
        Returns:
            Dictionary with answer, agent_chain_of_thought, tool_calls
        """
        agent = self.get_agent()
        
        try:
            logger.info(f"🤔 Agent reasoning for: {question}")
            
            # Agent reasons through the problem with ReAct/Function Calling
            response = await agent.aquery(question)
            
            # Extract response metadata
            result = {
                "answer": str(response),
                "agent_chain_of_thought": self._extract_chain_of_thought(response),
                "tool_calls": self._extract_tool_calls(response),
                "success": True,
            }
            
            logger.info(f"✓ Agent reasoning complete")
            return result
        except Exception as e:
            logger.error(f"✗ Agent query failed: {e}")
            return {
                "answer": None,
                "agent_chain_of_thought": [],
                "tool_calls": [],
                "success": False,
                "error": str(e),
            }
    
    def query(self, question: str) -> Dict[str, Any]:
        """
        Query agent synchronously with reasoning.
        
        Args:
            question: User question
            
        Returns:
            Dictionary with answer and metadata
        """
        agent = self.get_agent()
        
        try:
            logger.info(f"🤔 Agent reasoning for: {question}")
            
            # Agent reasons through the problem
            response = agent.query(question)
            
            result = {
                "answer": str(response),
                "agent_chain_of_thought": self._extract_chain_of_thought(response),
                "tool_calls": self._extract_tool_calls(response),
                "success": True,
            }
            
            logger.info(f"✓ Agent reasoning complete")
            return result
        except Exception as e:
            logger.error(f"✗ Agent query failed: {e}")
            return {
                "answer": None,
                "agent_chain_of_thought": [],
                "tool_calls": [],
                "success": False,
                "error": str(e),
            }
    
    @staticmethod
    def _extract_chain_of_thought(response: Any) -> List[str]:
        """Extract reasoning steps from agent response."""
        cot = []
        # Try to extract from response metadata if available
        if hasattr(response, "metadata"):
            if isinstance(response.metadata, dict):
                if "chain_of_thought" in response.metadata:
                    cot = response.metadata["chain_of_thought"]
        return cot
    
    @staticmethod
    def _extract_tool_calls(response: Any) -> List[Dict[str, Any]]:
        """Extract tool calls from agent response."""
        calls = []
        # Try to extract from response metadata if available
        if hasattr(response, "metadata"):
            if isinstance(response.metadata, dict):
                if "tool_calls" in response.metadata:
                    calls = response.metadata["tool_calls"]
        return calls


def create_agent_with_tools(
    retrieval_tool: QueryEngineTool,
    custom_tools: List[Tool] = None,
    agent_type: str = "openai",
    max_iterations: int = 10,
) -> AgenticRAGEngine:
    """
    Create agentic RAG engine with tools.
    
    Args:
        retrieval_tool: QueryEngineTool for document retrieval
        custom_tools: Optional additional tools for agent
        agent_type: "react" or "openai"
        max_iterations: Max reasoning iterations
        
    Returns:
        Configured AgenticRAGEngine
    """
    tools = [retrieval_tool]
    if custom_tools:
        tools.extend(custom_tools)
    
    engine = AgenticRAGEngine(
        tools=tools,
        agent_type=agent_type,
        max_iterations=max_iterations,
        enable_verbose_logging=True,
    )
    
    logger.info(f"✓ Agentic RAG engine created with {len(tools)} tools")
    return engine


# Singleton for agent management
_agent_engine: Optional[AgenticRAGEngine] = None


def get_agent_engine() -> AgenticRAGEngine:
    """Get or create singleton AgenticRAGEngine."""
    global _agent_engine
    if _agent_engine is None:
        raise RuntimeError("Agent engine not initialized. Call initialize_agent_engine() first.")
    return _agent_engine


def initialize_agent_engine(
    retrieval_tool: QueryEngineTool,
    custom_tools: List[Tool] = None,
    agent_type: str = "openai",
) -> AgenticRAGEngine:
    """
    Initialize singleton agent engine.
    
    Args:
        retrieval_tool: QueryEngineTool for retrieval
        custom_tools: Optional additional tools
        agent_type: "react" or "openai"
        
    Returns:
        Initialized AgenticRAGEngine
    """
    global _agent_engine
    _agent_engine = create_agent_with_tools(
        retrieval_tool=retrieval_tool,
        custom_tools=custom_tools,
        agent_type=agent_type,
    )
    return _agent_engine
