"""Settings and quota behaviour needed for the hosted version."""

import uuid
from unittest.mock import AsyncMock, patch

import pytest

from app.agents.explanation import _generate_explanation
from app.config import Settings, get_settings
from app.graph.state import ProcurementWorkflowState, ScoredVendor, UserRequirements, VendorData
from app.llm.groq_client import get_groq_llm
from app.main import app
from app.worker import WorkerSettings

RETIRED_MODELS = {
    "llama-3.3-70b-versatile",
    "llama-3.1-8b-instant",
    "qwen/qwen3-32b",
    "meta-llama/llama-4-scout-17b-16e-instruct",
}


def make_settings(**kwargs) -> Settings:
    base = dict(secret_key="s", groq_api_key="g", serp_api_key="s",
                database_url="postgresql+asyncpg://u:p@h/db", redis_url="redis://h:6379")
    return Settings(_env_file=None, **{**base, **kwargs})


def test_neon_url_works_as_pasted():
    s = make_settings(database_url="postgresql://u:p%40x@ep-1.neon.tech/db?sslmode=require&channel_binding=require")
    assert s.database_url == "postgresql+asyncpg://u:p%40x@ep-1.neon.tech/db"


def test_redis_db_overrides_url():
    assert make_settings().redis_dsn == "redis://h:6379"
    assert make_settings(redis_url="redis://h:6379/0", redis_db=5).redis_dsn == "redis://h:6379/5"


def test_no_retired_models():
    s = make_settings()
    used = {getattr(s, f) for f in Settings.model_fields if f.startswith("llm_") and isinstance(getattr(s, f), str)}
    assert used and not used & RETIRED_MODELS


def test_reasoning_is_kept_out_of_answers():
    assert get_groq_llm("openai/gpt-oss-20b").model_kwargs == {
        "reasoning_effort": "low", "include_reasoning": False}
    assert get_groq_llm("qwen/qwen3.8-27b").model_kwargs == {"reasoning_effort": "none"}


@pytest.mark.asyncio(scope="session")
async def test_explanation_keeps_text_around_brackets():
    vendor = VendorData(vendor_id="1", name="Acme", category="x")
    state = ProcurementWorkflowState(
        user_requirements=UserRequirements(
            product_name="Gloves", product_category="Safety", quantity=1, budget_usd=10,
            payment_terms="Net 30", delivery_deadline_days=5, shipping_destination="Pune"),
        ranked_vendors=[ScoredVendor(vendor_data=vendor, rank=1)],
    )
    text = "Acme wins [see scores] on reliability."
    with patch("app.agents.explanation.invoke_llm", AsyncMock(return_value=text)):
        assert await _generate_explanation(state) == text


@pytest.mark.asyncio(scope="session")
async def test_daily_limit_and_prefixed_queue(authenticated_client):
    pool = AsyncMock()
    app.state.arq_pool = pool
    body = {"product_category": "Safety", "quantity": 1, "budget_usd": 10, "payment_terms": "Net 30",
            "delivery_deadline_days": 5, "shipping_destination": "Pune"}
    with patch.object(get_settings(), "daily_analysis_limit", 1000):
        r = await authenticated_client.post("/api/procurement/analyze", json={**body, "product_name": uuid.uuid4().hex})
        assert r.status_code == 200
        assert pool.enqueue_job.call_args.kwargs["_queue_name"] == WorkerSettings.queue_name == "spendos:queue"
    with patch.object(get_settings(), "daily_analysis_limit", 1):
        r = await authenticated_client.post("/api/procurement/analyze", json={**body, "product_name": uuid.uuid4().hex})
        assert r.status_code == 429
        assert pool.enqueue_job.call_count == 1
