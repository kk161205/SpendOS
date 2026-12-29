"""Keep vendor details and scoring weights with saved analyses

Revision ID: a1b7c9d2e4f8
Revises: f0a2d3b4c5e6
Create Date: 2026-12-29 15:20:00.000000

"""
import json
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a1b7c9d2e4f8'
down_revision: Union[str, Sequence[str], None] = 'f0a2d3b4c5e6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

DETAIL_FIELDS = (
    "country",
    "website",
    "base_price_usd",
    "reliability_reasoning",
    "risk_breakdown",
    "reliability_breakdown",
    "cost_breakdown",
)


def upgrade() -> None:
    """Add the columns, then fill them for past analyses from their task results."""
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if 'details' not in [c['name'] for c in inspector.get_columns('vendor_results')]:
        op.add_column('vendor_results', sa.Column('details', sa.JSON(), nullable=True))
    if 'scoring_weights' not in [c['name'] for c in inspector.get_columns('procurement_sessions')]:
        op.add_column('procurement_sessions', sa.Column('scoring_weights', sa.JSON(), nullable=True))

    tasks = bind.execute(sa.text(
        "SELECT result FROM procurement_tasks WHERE status = 'completed' AND result IS NOT NULL"
    )).scalars().all()
    for result in tasks:
        if isinstance(result, str):
            result = json.loads(result)
        session_id = isinstance(result, dict) and result.get("session_id")
        if not session_id:
            continue
        bind.execute(
            sa.text(
                "UPDATE procurement_sessions SET scoring_weights = CAST(:weights AS JSON) "
                "WHERE id = :session_id AND scoring_weights IS NULL"
            ),
            {"weights": json.dumps(result.get("scoring_weights_used")), "session_id": session_id},
        )
        for vendor in result.get("ranked_vendors") or []:
            bind.execute(
                sa.text(
                    "UPDATE vendor_results SET details = CAST(:details AS JSON) "
                    "WHERE session_id = :session_id AND vendor_id = :vendor_id AND details IS NULL"
                ),
                {
                    "details": json.dumps({field: vendor.get(field) for field in DETAIL_FIELDS}),
                    "session_id": session_id,
                    "vendor_id": vendor.get("vendor_id"),
                },
            )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('procurement_sessions', 'scoring_weights')
    op.drop_column('vendor_results', 'details')
