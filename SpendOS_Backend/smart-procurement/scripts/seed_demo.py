"""
Create or refresh the public demo account, with one sample analysis.

    python -m scripts.seed_demo

Does nothing unless DEMO_EMAIL and DEMO_PASSWORD are both set. Safe to run on
every start.
"""

import asyncio

from sqlalchemy import func, select

from app.auth import get_password_hash, verify_password
from app.config import get_settings
from app.database import async_session_factory, engine
from app.demo_data import SAMPLE_SESSION, SAMPLE_VENDORS
from app.models.procurement import ProcurementSession, VendorResult
from app.models.user import User


async def seed_demo() -> None:
    settings = get_settings()
    if not settings.demo_email or not settings.demo_password:
        print("No demo account configured.")
        return

    async with async_session_factory() as db:
        user = await db.scalar(select(User).where(User.email == settings.demo_email))
        if user is None:
            user = User(
                email=settings.demo_email,
                full_name="Demo User",
                hashed_password=get_password_hash(settings.demo_password),
            )
            db.add(user)
            await db.flush()
        elif not verify_password(settings.demo_password, user.hashed_password):
            user.hashed_password = get_password_hash(settings.demo_password)

        samples = await db.scalar(
            select(func.count(ProcurementSession.id)).where(
                ProcurementSession.user_id == user.id,
                ProcurementSession.product_name == SAMPLE_SESSION["product_name"],
            )
        )
        if not samples:
            session = ProcurementSession(user_id=user.id, status="completed", **SAMPLE_SESSION)
            session.vendor_results = [VendorResult(**v) for v in SAMPLE_VENDORS]
            db.add(session)
        await db.commit()
    print("Demo account ready.")


async def main() -> None:
    try:
        await seed_demo()
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
