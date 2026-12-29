import pytest

from app.agents.vendor_discovery import _dict_to_vendor_data


@pytest.mark.parametrize(
    "answer, expected",
    [(2, None), (1.5, None), (0, None), (None, None), ("n/a", None), (2500000, 2500000.0)],
)
def test_implausible_revenue_is_treated_as_unknown(answer, expected):
    vendor = _dict_to_vendor_data({"name": "Acme", "annual_revenue_usd": answer}, 0)
    assert vendor.annual_revenue_usd == expected
