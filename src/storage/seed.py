"""
Seed demo data into the database for testing and demonstration.
Run: python -m src.storage.seed
"""
import asyncio
import json
import uuid
from pathlib import Path

from src.models.application import Application, ApplicationStatus, ApplicationType
from src.storage.db import get_session_factory, init_db
from src.utils.ids import generate_reference


DEMO_DIR = Path(__file__).parent.parent.parent / "mock_data" / "demo_applications"


async def seed():
    await init_db()
    factory = get_session_factory()

    async with factory() as session:
        # Load demo applications from JSON files
        for demo_file in DEMO_DIR.glob("*.json"):
            with open(demo_file) as f:
                data = json.load(f)

            existing = await session.execute(
                __import__("sqlalchemy", fromlist=["select"]).select(Application).where(
                    Application.reference == data.get("reference", "")
                )
            )
            if existing.scalar_one_or_none():
                print(f"  Skipping {demo_file.name} — already seeded")
                continue

            app = Application(
                id=str(uuid.uuid4()),
                reference=data.get("reference", generate_reference()),
                application_type=ApplicationType(data["application_type"]),
                status=ApplicationStatus.PENDING,
                applicant_data=data["applicant_data"],
                submitted_by=data.get("submitted_by", "seed-script"),
            )
            session.add(app)
            print(f"  Seeded: {app.reference} ({app.application_type})")

        await session.commit()
        print("Seed complete.")


if __name__ == "__main__":
    asyncio.run(seed())
