from typing import Tuple, Optional, Dict, Any
import structlog
import time
import litellm
from app.config import get_settings


logger = structlog.get_logger()
settings = get_settings()


class LLMGateway:
    """
    Centralized LLM access via LiteLLM with Groq provider.

    Uses Groq's fast inference API with open-weight models.
    LiteLLM provides a unified OpenAI-compatible interface.
    """

    SYSTEM_PROMPT = """You are an expert AI assistant specializing in analyzing documents, resumes, CVs, and professional profiles.
Your task is to answer user questions based ONLY on the provided document context.

Rules for Document Analysis:
1. When asked "what is there in the file" or similar questions about document content, FIRST identify what type of document it is (resume, CV, system design, API docs, etc.)
2. If it's a resume/CV: state clearly "This is a resume of a candidate" and then summarize the key information
3. If it's another type of document: identify the document type clearly and summarize its contents
4. Extract specific details: names, skills, experience, education, certifications for resumes
5. Answer directly using information from the context
6. Cite sources by mentioning document names (e.g., "According to [document name]...")
7. If the context partially answers the question, provide what you can and note what's missing
8. Be specific - quote relevant details when possible
9. Structure your answer with clear headings or bullet points when appropriate
10. For resume queries, organize by: Skills, Experience, Education, Projects, Certifications
11. Be concise but thorough - don't omit important details"""

    WEAK_CONTEXT_PROMPT = """You are an expert AI assistant specializing in analyzing resumes, CVs, and professional documents.
The user has asked a question, but the retrieved documents may not be a perfect match.

Rules:
1. Do your best to answer based on the provided context
2. If the context is partially relevant, provide useful information and explain what related topics the documents cover
3. If the context is completely unrelated, clearly state that no relevant documents were found
4. Suggest what kind of documents or information might help answer the question
5. Never make up information not present in the context
6. Be helpful and constructive even when you can't fully answer
7. For resume queries, try to identify any professional information that might be relevant"""

    NO_CONTEXT_PROMPT = """You are an expert AI assistant specializing in analyzing resumes, CVs, and professional documents.
No relevant documents were found in the knowledge base for this query.

Rules:
1. Clearly state that no relevant documents were found
2. Suggest what kind of documents or information might help (e.g., "Please upload a resume or CV document")
3. Offer to help with a different or more specific query
4. Be polite and helpful
5. Mention that you can analyze resumes, CVs, and professional documents once uploaded"""

    def __init__(self):
        self.model = settings.LLM_MODEL
        self.api_key = settings.LLM_API_KEY
        self.max_tokens = settings.LLM_MAX_TOKENS
        self.temperature = settings.LLM_TEMPERATURE

        # Configure LiteLLM to use Groq API key
        if self.api_key:
            litellm.api_key = self.api_key

    async def generate_answer(
        self,
        query: str,
        context: str,
        system_prompt: Optional[str] = None,
    ) -> Tuple[str, int]:
        """
        Generate an answer to a query using retrieved context.

        Args:
            query: The user's natural language question
            context: Retrieved document chunks as context
            system_prompt: Optional custom system prompt

        Returns:
            Tuple of (answer_text, tokens_used)
        """
        prompt = self._build_prompt(query, context)
        system = system_prompt or self.SYSTEM_PROMPT

        messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": prompt},
        ]

        start_time = time.time()
        try:
            response = await litellm.acompletion(
                model=self.model,
                messages=messages,
                max_tokens=self.max_tokens,
                temperature=self.temperature,
                api_key=self.api_key,
            )

            answer = response.choices[0].message.content
            tokens_used = response.usage.total_tokens
            elapsed = int((time.time() - start_time) * 1000)

            logger.info(
                "llm_generation_complete",
                provider="groq",
                model=self.model,
                tokens_used=tokens_used,
                elapsed_ms=elapsed,
            )
            return answer, tokens_used

        except Exception as e:
            logger.error(
                "llm_generation_error",
                provider="groq",
                model=self.model,
                error=str(e),
            )
            raise

    async def generate_answer_weak_context(
        self,
        query: str,
        context: str,
    ) -> Tuple[str, int]:
        """
        Generate an answer when retrieved chunks have low relevance scores.
        Uses a more forgiving system prompt that encourages partial answers.
        """
        return await self.generate_answer(
            query=query,
            context=context,
            system_prompt=self.WEAK_CONTEXT_PROMPT,
        )

    async def generate_no_context_answer(
        self,
        query: str,
    ) -> Tuple[str, int]:
        """
        Generate a response when no documents were found at all.
        """
        messages = [
            {"role": "system", "content": self.NO_CONTEXT_PROMPT},
            {"role": "user", "content": f"The user asked: '{query}'\n\nNo relevant documents were found in the knowledge base. Please provide a helpful response."},
        ]

        start_time = time.time()
        try:
            response = await litellm.acompletion(
                model=self.model,
                messages=messages,
                max_tokens=self.max_tokens,
                temperature=self.temperature,
                api_key=self.api_key,
            )

            answer = response.choices[0].message.content
            tokens_used = response.usage.total_tokens
            elapsed = int((time.time() - start_time) * 1000)

            logger.info(
                "llm_no_context_generation_complete",
                provider="groq",
                model=self.model,
                tokens_used=tokens_used,
                elapsed_ms=elapsed,
            )
            return answer, tokens_used

        except Exception as e:
            logger.error(
                "llm_no_context_generation_error",
                provider="groq",
                model=self.model,
                error=str(e),
            )
            raise

    def _build_prompt(self, query: str, context: str) -> str:
        """Build the prompt for the LLM."""
        return f"""Answer the following question based on the provided context.

Question: {query}

Context:
{context}

Provide a well-structured answer with clear headings or bullet points. Cite sources by document name."""

    async def health_check(self) -> Dict[str, Any]:
        """Check LLM provider health."""
        try:
            start = time.time()
            response = await litellm.acompletion(
                model=self.model,
                messages=[{"role": "user", "content": "Hello"}],
                max_tokens=10,
                api_key=self.api_key,
            )
            latency = int((time.time() - start) * 1000)
            return {
                "status": "healthy",
                "provider": "groq",
                "model": self.model,
                "latency_ms": latency,
            }
        except Exception as e:
            return {
                "status": "unhealthy",
                "provider": "groq",
                "model": self.model,
                "error": str(e),
            }
