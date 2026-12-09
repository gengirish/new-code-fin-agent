"""Cloudflare R2 / S3-compatible object storage wrapper."""

from __future__ import annotations

import logging
import tempfile
from functools import lru_cache
from pathlib import Path
from typing import Any

from quorum.config import Settings, get_settings

logger = logging.getLogger(__name__)

DISCLAIMER_WATERMARK = "Not investment advice"


class StorageClient:
    """Upload artifacts to R2/S3; graceful stub when credentials are unset."""

    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()
        self._client: Any = None

    @property
    def is_configured(self) -> bool:
        s = self._settings
        return bool(
            s.r2_bucket and s.r2_access_key_id and s.r2_secret_access_key and s.r2_endpoint_url
        )

    def _get_client(self):
        if not self.is_configured:
            return None
        if self._client is None:
            import boto3

            self._client = boto3.client(
                "s3",
                endpoint_url=self._settings.r2_endpoint_url,
                aws_access_key_id=self._settings.r2_access_key_id,
                aws_secret_access_key=self._settings.r2_secret_access_key,
                region_name="auto",
            )
        return self._client

    async def upload(
        self,
        key: str,
        body: bytes,
        *,
        content_type: str = "application/octet-stream",
    ) -> str:
        """Upload bytes and return the storage URL (s3:// or stub://)."""
        if not self.is_configured:
            stub_url = f"stub://{self._settings.r2_bucket or 'local'}/{key}"
            logger.info("storage stub upload key=%s bytes=%d", key, len(body))
            # Keep the bytes so a worker process can read them back (dev/test only;
            # production validation requires real R2 credentials).
            path = self._stub_path(key)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(body)
            return stub_url

        client = self._get_client()
        assert client is not None
        bucket = self._settings.r2_bucket
        client.put_object(
            Bucket=bucket,
            Key=key,
            Body=body,
            ContentType=content_type,
        )
        return f"s3://{bucket}/{key}"

    def _stub_path(self, key: str) -> Path:
        root = Path(self._settings.storage_stub_dir or Path(tempfile.gettempdir()) / "quorum-stub")
        path = (root / key).resolve()
        if root.resolve() not in path.parents:
            msg = f"invalid storage key: {key}"
            raise ValueError(msg)
        return path

    async def download(self, key: str) -> bytes:
        """Fetch an object's bytes (stub mode reads the dev copy written by ``upload``)."""
        if not self.is_configured:
            return self._stub_path(key).read_bytes()
        client = self._get_client()
        assert client is not None
        obj = client.get_object(Bucket=self._settings.r2_bucket, Key=key)
        return obj["Body"].read()

    async def delete(self, key: str) -> None:
        if not self.is_configured:
            self._stub_path(key).unlink(missing_ok=True)
            return
        client = self._get_client()
        assert client is not None
        client.delete_object(Bucket=self._settings.r2_bucket, Key=key)

    def signed_url(self, key: str, *, expires_in: int = 3600) -> str:
        """Return a presigned GET URL, or stub URL when storage is not configured."""
        if not self.is_configured:
            return f"stub://{self._settings.r2_bucket or 'local'}/{key}?expires={expires_in}"

        client = self._get_client()
        assert client is not None
        return client.generate_presigned_url(
            "get_object",
            Params={"Bucket": self._settings.r2_bucket, "Key": key},
            ExpiresIn=expires_in,
        )

    @staticmethod
    def key_from_storage_url(storage_url: str) -> str | None:
        for prefix in ("s3://", "stub://"):
            if storage_url.startswith(prefix):
                without_scheme = storage_url.removeprefix(prefix).split("?", 1)[0]
                parts = without_scheme.split("/", 1)
                if len(parts) == 2:
                    return parts[1]
        return None


@lru_cache
def get_storage_client() -> StorageClient:
    return StorageClient()
