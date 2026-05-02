import os

os.environ.setdefault("API_KEY", "test-key")
os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://app:app@localhost:5432/images")
os.environ.setdefault("S3_ACCESS_KEY_ID", "x")
os.environ.setdefault("S3_SECRET_ACCESS_KEY", "x")
os.environ.setdefault("S3_BUCKET", "images")
os.environ.setdefault("WEBHOOK_SECRET", "wh")

import pytest
from fastapi import Depends, FastAPI
from httpx import ASGITransport, AsyncClient

from app.core.auth import require_api_key


@pytest.fixture
def app() -> FastAPI:
    a = FastAPI()

    @a.get("/protected", dependencies=[Depends(require_api_key)])
    async def _protected() -> dict[str, bool]:
        return {"ok": True}

    return a


@pytest.fixture
async def client(app: FastAPI):  # type: ignore[no-untyped-def]
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


async def test_missing_header_is_401(client: AsyncClient) -> None:
    r = await client.get("/protected")
    assert r.status_code == 401


async def test_wrong_token_is_403(client: AsyncClient) -> None:
    r = await client.get("/protected", headers={"Authorization": "Bearer wrong"})
    assert r.status_code == 403


async def test_correct_token_is_200(client: AsyncClient) -> None:
    r = await client.get("/protected", headers={"Authorization": "Bearer test-key"})
    assert r.status_code == 200
