"""
Groq LLM client wrapper.
Provides a thin abstraction over langchain-groq with retry handling.
"""

import logging
import re
from langchain_groq import ChatGroq
from langchain_core.messages import HumanMessage, SystemMessage
from tenacity import (
    retry,
    stop_after_attempt,
    wait_exponential,
    retry_if_exception,
    before_sleep_log,
)
from app.config import get_settings
from app.exceptions import AIBusyError
from app.llm.rate_limiter import ModelRateLimiter

logger = logging.getLogger(__name__)
settings = get_settings()


MAX_RETRY_WAIT_SECONDS = 60


def retry_hint_seconds(exception) -> float | None:
    """Read Groq's "Please try again in 1m5.2s" hint, in seconds."""
    match = re.search(r"try again in (?:(\d+)h)?(?:(\d+)m(?!s))?(?:([\d.]+)(ms|s))?", str(exception))
    if not match or not any(match.groups()):
        return None
    hours, minutes, amount, unit = match.groups()
    seconds = float(amount or 0) / (1000 if unit == "ms" else 1)
    return int(hours or 0) * 3600 + int(minutes or 0) * 60 + seconds


def is_rate_limit(exception) -> bool:
    text = str(exception).lower()
    return "429" in text or "rate limit" in text


def is_transient_error(exception) -> bool:
    """Retry rate limits and server errors, unless the wait would be long (a daily limit)."""
    hint = retry_hint_seconds(exception)
    if hint is not None and hint > MAX_RETRY_WAIT_SECONDS:
        return False
    text = str(exception).lower()
    return is_rate_limit(exception) or any(
        sign in text for sign in ["500", "502", "503", "504", "server error", "timeout", "timed out"]
    )


def wait_retry_after_or_exponential():
    """Wait as long as Groq asks, or back off exponentially."""
    exp_wait = wait_exponential(multiplier=1, min=2, max=10)

    def _wait(retry_state):
        hint = retry_hint_seconds(retry_state.outcome.exception())
        return hint + 0.5 if hint is not None else exp_wait(retry_state=retry_state)
    return _wait


_limiters: dict[str, ModelRateLimiter] = {}


def get_limiter(model_name: str) -> ModelRateLimiter:
    """The limiter shared by every call to this model."""
    if model_name not in _limiters:
        _limiters[model_name] = ModelRateLimiter(
            settings.llm_requests_per_minute, settings.llm_tokens_per_minute
        )
    return _limiters[model_name]


import threading

_llm_cache = {}
_llm_cache_lock = threading.Lock()

def _reasoning_options(model_name: str) -> dict:
    """Keep reasoning short and out of the answer: it counts against max_tokens."""
    if model_name.startswith("openai/gpt-oss"):
        return {"reasoning_effort": "low", "include_reasoning": False}
    if model_name.startswith("qwen/"):
        return {"reasoning_effort": "none"}
    return {}


def get_groq_llm(model_name: str, temperature: float = 0.1, max_tokens: int | None = None) -> ChatGroq:
    """
    Instantiate or retrieve a cached ChatGroq LLM for the given model and temperature.
    Uses a thread-safe dictionary to avoid reinitialization overhead on every call.
    """
    max_tokens = max_tokens or settings.llm_max_tokens
    cache_key = (model_name, temperature, max_tokens)
    
    with _llm_cache_lock:
        if cache_key not in _llm_cache:
            _llm_cache[cache_key] = ChatGroq(
                model=model_name,
                temperature=temperature,
                max_tokens=max_tokens,
                max_retries=0,  # retries are handled below, through the limiter
                model_kwargs=_reasoning_options(model_name),
                groq_api_key=settings.groq_api_key,
            )
        return _llm_cache[cache_key]


@retry(
    stop=stop_after_attempt(5),
    wait=wait_retry_after_or_exponential(),
    retry=retry_if_exception(is_transient_error),
    before_sleep=before_sleep_log(logger, logging.WARNING),
    reraise=True,
)
async def _call_groq(model_name: str, messages: list, temperature: float, max_tokens: int) -> str:
    llm = get_groq_llm(model_name, temperature, max_tokens)
    # About 4 characters to a token, plus the most that the answer may use
    estimate = sum(len(m.content) for m in messages) // 4 + max_tokens
    async with get_limiter(model_name).slot(estimate) as record:
        try:
            response = await llm.ainvoke(messages)
        except Exception:
            record[1] = 0  # a refused call spends a request, but no tokens
            raise
        if response.usage_metadata:
            record[1] = response.usage_metadata["total_tokens"]
    return response.content


async def invoke_llm(
    model_name: str,
    system_prompt: str,
    user_prompt: str,
    temperature: float = 0.1,
    max_tokens: int | None = None,
) -> str:
    """
    Invoke a Groq LLM and return its text answer, paced and retried.

    Raises:
        AIBusyError: If Groq keeps refusing the call because of a rate limit.
    """
    messages = [
        SystemMessage(content=system_prompt),
        HumanMessage(content=user_prompt),
    ]
    try:
        return await _call_groq(model_name, messages, temperature, max_tokens or settings.llm_max_tokens)
    except Exception as e:
        if is_rate_limit(e):
            logger.error(f"[groq] Giving up on {model_name}: {e}")
            raise AIBusyError() from e
        raise
