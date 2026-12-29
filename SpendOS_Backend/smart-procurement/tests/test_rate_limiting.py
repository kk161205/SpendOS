"""AI calls are paced per model, so bursts never reach Groq."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from app.agents import vendor_discovery
from app.exceptions import AIBusyError, VendorDiscoveryError
from app.graph.state import ProcurementWorkflowState, UserRequirements
from app.llm import groq_client
from app.llm.rate_limiter import ModelRateLimiter
from app.worker import WorkerSettings


class FakeTime:
    def __init__(self):
        self.now = 1000.0

    def clock(self):
        return self.now

    async def sleep(self, seconds):
        self.now += seconds


async def burst(limiter, fake, count, estimate, actual):
    """Start all calls at once, as a parallel node would. Returns their send times."""
    sent, running, peak = [], 0, 0

    async def call():
        nonlocal running, peak
        async with limiter.slot(estimate) as record:
            running += 1
            peak = max(peak, running)
            sent.append((fake.now, actual))
            await asyncio.sleep(0)
            fake.now += 1
            record[1] = actual
            running -= 1

    await asyncio.gather(*(call() for _ in range(count)))
    return sent, peak


def worst_window(sent):
    windows = [[t for at, t in sent if start <= at < start + 60] for start, _ in sent]
    return max(len(w) for w in windows), max(sum(w) for w in windows)


@pytest.mark.asyncio
async def test_burst_stays_within_requests_per_minute():
    fake = FakeTime()
    sent, peak = await burst(ModelRateLimiter(9, 10**9, fake.clock, fake.sleep), fake, 40, 1, 1)
    assert len(sent) == 40 and peak == 1
    assert worst_window(sent)[0] <= 9


@pytest.mark.asyncio
async def test_burst_stays_within_tokens_per_minute():
    fake = FakeTime()
    sent, _ = await burst(ModelRateLimiter(100, 7500, fake.clock, fake.sleep), fake, 20, 2000, 1200)
    assert worst_window(sent)[1] <= 7500


@pytest.mark.asyncio
async def test_oversized_call_is_sent_alone():
    fake = FakeTime()
    sent, _ = await burst(ModelRateLimiter(9, 1000, fake.clock, fake.sleep), fake, 2, 5000, 5000)
    assert sent[1][0] - sent[0][0] >= 60


def test_only_one_analysis_runs_at_a_time():
    assert WorkerSettings.max_jobs == 1


@pytest.mark.parametrize("text,seconds", [
    ("Please try again in 5.2s.", 5.2),
    ("Please try again in 340ms.", 0.34),
    ("Please try again in 1m5.5s.", 65.5),
    ("Please try again in 2h3m0s.", 7380),
    ("model not found", None),
])
def test_retry_hint(text, seconds):
    assert groq_client.retry_hint_seconds(Exception(text)) == seconds


def fake_llm(*effects):
    return SimpleNamespace(ainvoke=AsyncMock(side_effect=effects))


@pytest.mark.asyncio
async def test_short_rate_limit_is_retried():
    answer = SimpleNamespace(content="ok", usage_metadata={"total_tokens": 10})
    llm = fake_llm(Exception("Error code: 429 try again in 10ms."), answer)
    with patch.object(groq_client, "get_groq_llm", return_value=llm):
        assert await groq_client.invoke_llm("test-short", "s", "u") == "ok"


@pytest.mark.asyncio
async def test_daily_limit_fails_at_once_with_a_clear_message():
    llm = fake_llm(Exception("Error code: 429 tokens per day. Please try again in 14m2s."))
    with patch.object(groq_client, "get_groq_llm", return_value=llm):
        with pytest.raises(AIBusyError, match="busy or out of free quota"):
            await groq_client.invoke_llm("test-daily", "s", "u")
    assert llm.ainvoke.call_count == 1


@pytest.mark.asyncio
async def test_busy_ai_is_not_reported_as_no_vendors():
    state = ProcurementWorkflowState(user_requirements=UserRequirements(
        product_name="Gloves", product_category="Safety", quantity=1, budget_usd=10,
        payment_terms="Net 30", delivery_deadline_days=5, shipping_destination="Pune"))
    with patch.object(vendor_discovery, "_search_vendors_online", AsyncMock(return_value=[{"title": "x"}])), \
            patch.object(vendor_discovery, "invoke_llm", AsyncMock(side_effect=AIBusyError())) as llm:
        with pytest.raises(VendorDiscoveryError, match="^The AI service is busy"):
            await vendor_discovery.vendor_discovery_node(state)
    assert llm.call_count == 1
