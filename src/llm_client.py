"""
llm_client.py — Unified LLM wrapper for Anthropic, OpenAI, and Gemini.
"""

from __future__ import annotations
import time
from dataclasses import dataclass
from src.logger import get_logger

logger = get_logger("llm")

_DEFAULT_MAX_TOKENS = 4096
_RETRY_ATTEMPTS     = 3
_RATE_LIMIT_WAIT    = 30  # Wait time after rate limit


@dataclass
class TokenUsage:
    """Standardized token usage tracking across all providers."""
    input_tokens: int = 0
    output_tokens: int = 0
    
    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens
    
    def __str__(self) -> str:
        return f"in={self.input_tokens}, out={self.output_tokens}, total={self.total_tokens}"


class RateLimitError(Exception):
    """Raised when LLM provider rate limits are exceeded."""
    pass


class LLMClient:
    def __init__(self, provider: str, api_key: str, model: str):
        self.provider = provider.lower().strip()
        self.api_key  = api_key
        self.model    = model
        self._client  = None
        self._init_client()
        self._rate_limited = False
        self._rate_limit_reset_time = 0
        self._last_token_usage = TokenUsage()

    # ── Init ──────────────────────────────────────────────────────────

    def _init_client(self):
        if self.provider == "anthropic":
            import anthropic
            self._client = anthropic.Anthropic(api_key=self.api_key)
        elif self.provider == "openai":
            import openai
            self._client = openai.OpenAI(api_key=self.api_key)
        elif self.provider == "gemini":
            import google.generativeai as genai
            genai.configure(api_key=self.api_key)
            self._client = genai.GenerativeModel(self.model)
        else:
            raise ValueError(f"Unknown LLM provider: {self.provider}")
        logger.info("✅  LLM provider: %s | model: %s", self.provider, self.model)

    # ── Public interface ──────────────────────────────────────────────

    def complete(
        self,
        prompt: str,
        system: str = "",
        max_tokens: int = _DEFAULT_MAX_TOKENS,
        temperature: float = 0.3,
    ) -> tuple[str, TokenUsage]:
        """Send a prompt and return (text response, token usage)."""
        # Check if we're rate limited
        if self._rate_limited and time.time() < self._rate_limit_reset_time:
            wait_time = int(self._rate_limit_reset_time - time.time())
            logger.warning("Rate limited on %s — skipping request (wait %ds)", self.provider, wait_time)
            return "[RATE LIMITED] API quota exceeded. Skipping this request.", TokenUsage()
        
        for attempt in range(1, _RETRY_ATTEMPTS + 1):
            try:
                result, usage = self._dispatch(prompt, system, max_tokens, temperature)
                self._last_token_usage = usage
                self._rate_limited = False  # Reset rate limit flag on success
                return result, usage
            except RateLimitError as exc:
                self._rate_limited = True
                self._rate_limit_reset_time = time.time() + _RATE_LIMIT_WAIT
                logger.error("Rate limit exceeded on %s — marking provider as limited", self.provider)
                return "[RATE LIMITED] API quota exceeded. Skipping this request.", TokenUsage()
            except Exception as exc:
                if attempt == _RETRY_ATTEMPTS:
                    logger.error("LLM call failed after %s attempts: %s", _RETRY_ATTEMPTS, exc)
                    return f"[LLM ERROR] {exc}", TokenUsage()
                wait = 2 ** attempt
                logger.warning("LLM error (%s) — retry %s/%s in %ss", exc, attempt, _RETRY_ATTEMPTS, wait)
                time.sleep(wait)
        return "[LLM ERROR] All retries exhausted.", TokenUsage()

    def get_last_token_usage(self) -> TokenUsage:
        """Get token usage from the last successful call."""
        return self._last_token_usage

    # ── Dispatch ──────────────────────────────────────────────────────

    def _dispatch(self, prompt: str, system: str, max_tokens: int, temperature: float) -> tuple[str, TokenUsage]:
        if self.provider == "anthropic":
            return self._call_anthropic(prompt, system, max_tokens, temperature)
        elif self.provider == "openai":
            return self._call_openai(prompt, system, max_tokens, temperature)
        elif self.provider == "gemini":
            return self._call_gemini(prompt, system, max_tokens, temperature)
        raise ValueError(f"Unknown provider: {self.provider}")

    # ── Anthropic ─────────────────────────────────────────────────────

    def _call_anthropic(self, prompt: str, system: str, max_tokens: int, temperature: float) -> tuple[str, TokenUsage]:
        kwargs: dict = {
            "model":      self.model,
            "max_tokens": max_tokens,
            "messages":   [{"role": "user", "content": prompt}],
        }
        if system:
            kwargs["system"] = system
        resp = self._client.messages.create(**kwargs)
        usage = TokenUsage(
            input_tokens=resp.usage.input_tokens,
            output_tokens=resp.usage.output_tokens
        )
        return resp.content[0].text.strip(), usage

    # ── OpenAI ────────────────────────────────────────────────────────

    def _call_openai(self, prompt: str, system: str, max_tokens: int, temperature: float) -> tuple[str, TokenUsage]:
        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})
        resp = self._client.chat.completions.create(
            model=self.model,
            messages=messages,
            max_tokens=max_tokens,
            temperature=temperature,
        )
        usage = TokenUsage(
            input_tokens=resp.usage.prompt_tokens,
            output_tokens=resp.usage.completion_tokens
        )
        return resp.choices[0].message.content.strip(), usage

    # ── Gemini ────────────────────────────────────────────────────────

    def _call_gemini(self, prompt: str, system: str, max_tokens: int, temperature: float) -> tuple[str, TokenUsage]:
        import google.generativeai as genai
        from google.api_core import exceptions as api_exceptions
        
        full_prompt = f"{system}\n\n{prompt}" if system else prompt
        try:
            resp = self._client.generate_content(
                full_prompt,
                generation_config=genai.GenerationConfig(
                    max_output_tokens=max_tokens,
                    temperature=temperature,
                ),
            )
            # Extract token usage from Gemini response
            usage_metadata = resp.usage_metadata if hasattr(resp, 'usage_metadata') else None
            usage = TokenUsage()
            if usage_metadata:
                usage.input_tokens = getattr(usage_metadata, 'prompt_token_count', 0)
                usage.output_tokens = getattr(usage_metadata, 'candidates_token_count', 0)
            return resp.text.strip(), usage
        except (api_exceptions.ResourceExhausted, api_exceptions.TooManyRequests) as exc:
            # Gemini API rate limit hit
            logger.error("Gemini rate limit error: %s", exc)
            raise RateLimitError(f"Gemini quota exceeded: {exc}") from exc
        except Exception as exc:
            # Re-raise other exceptions
            if "429" in str(exc) or "quota" in str(exc).lower():
                raise RateLimitError(f"Gemini rate limited: {exc}") from exc
            raise
