from collections.abc import AsyncIterator

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_session
from app.services.runpod import RunPodClient
from app.services.storage import S3Storage
from app.services.workflows import WorkflowRegistry


async def db_session() -> AsyncIterator[AsyncSession]:
    async for session in get_session():
        yield session


def get_storage(request: Request) -> S3Storage:
    return request.app.state.storage  # type: ignore[no-any-return]


def get_workflows(request: Request) -> WorkflowRegistry:
    return request.app.state.workflows  # type: ignore[no-any-return]


def get_runpod(request: Request) -> RunPodClient:
    return request.app.state.runpod  # type: ignore[no-any-return]
