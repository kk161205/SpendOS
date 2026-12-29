"""Sample analysis shown in the demo account. The vendors are invented."""

SAMPLE_SESSION = {
    "product_name": "[Sample] Industrial safety gloves",
    "category": "Safety equipment",
    "budget": 6000.0,
    "shipping_destination": "Pune, India",
    "vendor_region_preference": "Asia",
    "payment_terms": "Net 30",
    "incoterms": "CIF",
    "delivery_deadline_days": 30,
    "ai_explanation": (
        "This is a sample analysis with invented vendors, so you can look around "
        "without starting a new one.\n\n"
        "**Example Gloves Co** ranks first. It has the strongest reliability score of the three "
        "and the lowest risk, and its price fits the budget.\n\n"
        "**Sample Safety Works** is the cheapest, but its payment terms ask for an advance "
        "and its delivery record is weaker. It is a reasonable backup if cost matters most.\n\n"
        "**Demo Protective Supply** is dependable but the most expensive, which lowers its "
        "overall score with these weights."
    ),
}

# final_score = 0.35 * cost + 0.40 * reliability - 0.25 * risk (the default weights)
SAMPLE_VENDORS = [
    {"vendor_name": "Example Gloves Co", "cost_score": 70.0, "reliability_score": 88.0,
     "risk_score": 18.0, "final_score": 55.2, "rank": 1,
     "explanation": "Long trading history, and terms that match the request."},
    {"vendor_name": "Sample Safety Works", "cost_score": 100.0, "reliability_score": 61.0,
     "risk_score": 42.0, "final_score": 48.9, "rank": 2,
     "explanation": "Lowest price, but asks for a 50% advance and has a mixed delivery record."},
    {"vendor_name": "Demo Protective Supply", "cost_score": 0.0, "reliability_score": 84.0,
     "risk_score": 22.0, "final_score": 28.1, "rank": 3,
     "explanation": "Dependable and certified, at the highest price of the three."},
]
