"""
Repository layer — all database access goes through here.
"""
from typing import List, Optional
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from src.models.application import Application, Document
from src.models.audit import AuditLog
from src.models.decision import Decision
from src.models.review import Review, ReviewStatus


def _str(id) -> str:
    return str(id) if id else id


class ApplicationRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def create(self, application: Application) -> Application:
        self.session.add(application)
        await self.session.flush()
        await self.session.refresh(application)
        return application

    async def get_by_id(self, application_id) -> Optional[Application]:
        result = await self.session.execute(
            select(Application)
            .options(
                selectinload(Application.documents),
                selectinload(Application.decision),
                selectinload(Application.reviews),
            )
            .where(Application.id == _str(application_id))
        )
        return result.scalar_one_or_none()

    async def get_by_reference(self, reference: str) -> Optional[Application]:
        result = await self.session.execute(
            select(Application).where(Application.reference == reference)
        )
        return result.scalar_one_or_none()

    async def list_all(self, limit: int = 100, offset: int = 0) -> List[Application]:
        result = await self.session.execute(
            select(Application)
            .options(selectinload(Application.decision))
            .order_by(Application.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        return list(result.scalars().all())

    async def update(self, application: Application) -> Application:
        await self.session.flush()
        await self.session.refresh(application)
        return application


class DocumentRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def create(self, document: Document) -> Document:
        self.session.add(document)
        await self.session.flush()
        await self.session.refresh(document)
        return document

    async def get_by_application(self, application_id) -> List[Document]:
        result = await self.session.execute(
            select(Document).where(Document.application_id == _str(application_id))
        )
        return list(result.scalars().all())


class DecisionRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def create(self, decision: Decision) -> Decision:
        self.session.add(decision)
        await self.session.flush()
        await self.session.refresh(decision)
        return decision

    async def get_by_application(self, application_id) -> Optional[Decision]:
        result = await self.session.execute(
            select(Decision).where(Decision.application_id == _str(application_id))
        )
        return result.scalar_one_or_none()

    async def update(self, decision: Decision) -> Decision:
        await self.session.flush()
        await self.session.refresh(decision)
        return decision


class ReviewRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def create(self, review: Review) -> Review:
        self.session.add(review)
        await self.session.flush()
        await self.session.refresh(review)
        return review

    async def get_pending(self) -> List[Review]:
        result = await self.session.execute(
            select(Review)
            .options(selectinload(Review.application))
            .where(Review.status == ReviewStatus.PENDING)
            .order_by(Review.created_at.asc())
        )
        return list(result.scalars().all())

    async def get_by_application(self, application_id) -> List[Review]:
        result = await self.session.execute(
            select(Review).where(Review.application_id == _str(application_id))
        )
        return list(result.scalars().all())

    async def update(self, review: Review) -> Review:
        await self.session.flush()
        await self.session.refresh(review)
        return review


class AuditRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def create(self, log: AuditLog) -> AuditLog:
        self.session.add(log)
        await self.session.flush()
        return log

    async def get_by_application(self, application_id) -> List[AuditLog]:
        result = await self.session.execute(
            select(AuditLog)
            .where(AuditLog.application_id == _str(application_id))
            .order_by(AuditLog.created_at.asc())
        )
        return list(result.scalars().all())
