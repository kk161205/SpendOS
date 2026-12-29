"""A saved analysis must reopen with everything the first view showed."""

import uuid
from unittest.mock import AsyncMock, patch

import pytest

from app.config import get_settings
from app.graph.state import ProcurementWorkflowState, ScoredVendor, UserRequirements, VendorData
from app.main import app
from app.worker import run_procurement_task

WEIGHTS = {"cost_weight": 0.5, "reliability_weight": 0.3, "risk_weight": 0.2}


@pytest.mark.asyncio(scope="session")
async def test_history_keeps_vendor_details(authenticated_client):
    pool = AsyncMock()
    app.state.arq_pool = pool
    body = {"product_name": uuid.uuid4().hex, "product_category": "Safety", "quantity": 1, "budget_usd": 10,
            "payment_terms": "Net 30", "delivery_deadline_days": 5, "shipping_destination": "Pune",
            "scoring_weights": WEIGHTS}
    with patch.object(get_settings(), "daily_analysis_limit", 1000):
        assert (await authenticated_client.post("/api/procurement/analyze", json=body)).status_code == 200
    job = pool.enqueue_job.call_args.kwargs

    vendor = VendorData(vendor_id="v1", name="Acme", category="Safety", country="India",
                        website="https://acme.example", base_price_usd=4.5)
    state = ProcurementWorkflowState(user_requirements=UserRequirements(**{
        k: v for k, v in body.items() if k != "scoring_weights"}))
    state.ranked_vendors = [ScoredVendor(vendor_data=vendor, rank=1, risk_reasoning="Low risk.",
                                         reliability_reasoning="On time.",
                                         reliability_breakdown={"delivery_performance_score": 90})]
    state.ai_explanation = "Acme wins."
    with patch("app.worker.run_procurement_workflow", AsyncMock(return_value=state)):
        await run_procurement_task({"redis": AsyncMock()}, task_id=job["task_id"],
                                   payload=job["payload"], user_id=job["user_id"])

    items = (await authenticated_client.get("/api/procurement/history")).json()["items"]
    results = next(i for i in items if i["product_name"] == body["product_name"])["results"]
    assert results["scoring_weights_used"] == WEIGHTS
    saved = results["ranked_vendors"][0]
    assert saved["country"] == "India"
    assert saved["website"] == "https://acme.example"
    assert saved["risk_reasoning"] == "Low risk."
    assert saved["reliability_reasoning"] == "On time."
    assert saved["reliability_breakdown"] == {"delivery_performance_score": 90}
