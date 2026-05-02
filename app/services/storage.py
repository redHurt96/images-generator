from __future__ import annotations

from typing import Any
from urllib.parse import urlparse

import aioboto3
import boto3
from botocore.client import Config

from app.core.config import Settings
from app.core.errors import StorageError


class S3Storage:
    def __init__(self, settings: Settings):
        self._settings = settings
        self._session = aioboto3.Session()
        presign_endpoint = settings.s3_public_endpoint_url or settings.s3_endpoint_url
        self._presign_client = boto3.client(
            "s3",
            endpoint_url=presign_endpoint,
            region_name=settings.s3_region,
            aws_access_key_id=settings.s3_access_key_id,
            aws_secret_access_key=settings.s3_secret_access_key,
            config=Config(
                signature_version="s3v4",
                s3={"addressing_style": "path" if settings.s3_force_path_style else "auto"},
            ),
        )

    @property
    def bucket(self) -> str:
        return self._settings.s3_bucket

    @property
    def settings(self) -> Settings:
        return self._settings

    def _client_kwargs(self) -> dict[str, Any]:
        return {
            "endpoint_url": self._settings.s3_endpoint_url,
            "region_name": self._settings.s3_region,
            "aws_access_key_id": self._settings.s3_access_key_id,
            "aws_secret_access_key": self._settings.s3_secret_access_key,
            "config": Config(
                signature_version="s3v4",
                s3={"addressing_style": "path" if self._settings.s3_force_path_style else "auto"},
            ),
        }

    async def head_bucket(self) -> None:
        async with self._session.client("s3", **self._client_kwargs()) as client:
            try:
                await client.head_bucket(Bucket=self.bucket)
            except Exception as exc:  # noqa: BLE001
                raise StorageError(f"head_bucket failed: {exc}") from exc

    async def put_bytes(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> None:
        async with self._session.client("s3", **self._client_kwargs()) as client:
            try:
                await client.put_object(Bucket=self.bucket, Key=key, Body=data, ContentType=content_type)
            except Exception as exc:  # noqa: BLE001
                raise StorageError(f"put_object failed for {key}: {exc}") from exc

    def presign_get(self, key: str, ttl: int | None = None) -> str:
        expires = ttl if ttl is not None else self._settings.s3_signed_url_ttl_seconds
        return self._presign_client.generate_presigned_url(
            "get_object",
            Params={"Bucket": self.bucket, "Key": key},
            ExpiresIn=expires,
        )

    def parse_key_from_url(self, url: str) -> str | None:
        """Extract S3 object key from a URL produced by either AWS or MinIO.

        Path-style: http://host/bucket/key/with/slashes
        Virtual-hosted: http://bucket.host/key/with/slashes
        """
        parsed = urlparse(url)
        if not parsed.path:
            return None
        path = parsed.path.lstrip("/")
        if not path:
            return None

        bucket = self.bucket
        # path-style: leading segment is the bucket name
        if path == bucket:
            return None
        if path.startswith(f"{bucket}/"):
            return path[len(bucket) + 1 :]

        # virtual-hosted: bucket appears in host
        if parsed.hostname and parsed.hostname.split(".")[0] == bucket:
            return path

        return path or None
