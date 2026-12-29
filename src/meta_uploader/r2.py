"""Cloudflare R2 (S3-compatible) SigV4 signer, client, and media staging."""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import hmac
import mimetypes
from pathlib import Path
from typing import Optional
from urllib.parse import quote, urlsplit

import httpx

from .models import DEFAULT_QUEUE_KEY, R2Config, SocialQueue, SocialQueueItem


def _hmac_sha256(key: bytes, message: str) -> bytes:
    return hmac.new(key, message.encode("utf-8"), hashlib.sha256).digest()


def sign_s3_request(
    *,
    method: str,
    url: str,
    access_key_id: str,
    secret_access_key: str,
    region: str = "auto",
    service: str = "s3",
    payload: bytes = b"",
    content_type: Optional[str] = None,
    now_utc: Optional[datetime] = None,
) -> dict[str, str]:
    """Compute AWS SigV4 authorization headers for Cloudflare R2 / S3."""
    ts = (now_utc or datetime.now(timezone.utc)).astimezone(timezone.utc)
    amz_date = ts.strftime("%Y%m%dT%H%M%SZ")
    date_stamp = ts.strftime("%Y%m%d")
    payload_hash = hashlib.sha256(payload).hexdigest()

    parts = urlsplit(url)
    host = parts.netloc
    canonical_uri = quote(parts.path or "/", safe="/-_.~")
    canonical_querystring = parts.query

    # Lowercased header names in sorted order are required by AWS SigV4.
    headers_to_sign: dict[str, str] = {
        "host": host,
        "x-amz-content-sha256": payload_hash,
        "x-amz-date": amz_date,
    }
    if content_type:
        headers_to_sign["content-type"] = content_type

    sorted_keys = sorted(headers_to_sign)
    canonical_headers = "".join(f"{k}:{headers_to_sign[k]}\n" for k in sorted_keys)
    signed_headers = ";".join(sorted_keys)

    canonical_request = "\n".join(
        [
            method.upper(),
            canonical_uri,
            canonical_querystring,
            canonical_headers,
            signed_headers,
            payload_hash,
        ]
    )
    credential_scope = f"{date_stamp}/{region}/{service}/aws4_request"
    string_to_sign = "\n".join(
        [
            "AWS4-HMAC-SHA256",
            amz_date,
            credential_scope,
            hashlib.sha256(canonical_request.encode("utf-8")).hexdigest(),
        ]
    )

    # Derive the date/region/service-scoped signing key per AWS SigV4 spec.
    k_date = _hmac_sha256(f"AWS4{secret_access_key}".encode("utf-8"), date_stamp)
    k_region = _hmac_sha256(k_date, region)
    k_service = _hmac_sha256(k_region, service)
    k_signing = _hmac_sha256(k_service, "aws4_request")
    signature = hmac.new(
        k_signing, string_to_sign.encode("utf-8"), hashlib.sha256
    ).hexdigest()

    auth_header = (
        f"AWS4-HMAC-SHA256 Credential={access_key_id}/{credential_scope}, "
        f"SignedHeaders={signed_headers}, Signature={signature}"
    )
    out = {
        "Authorization": auth_header,
        "x-amz-content-sha256": payload_hash,
        "x-amz-date": amz_date,
    }
    if content_type:
        out["Content-Type"] = content_type
    return out


class R2Client:
    """Minimal S3-compatible client for Cloudflare R2 using pure stdlib + httpx."""

    def __init__(self, config: R2Config, client: Optional[httpx.Client] = None) -> None:
        self.config = config
        self._client = client or httpx.Client(timeout=120.0)

    def put_bytes(self, key: str, data: bytes, content_type: str) -> str:
        url = self.config.object_url(key)
        headers = sign_s3_request(
            method="PUT",
            url=url,
            access_key_id=self.config.access_key_id,
            secret_access_key=self.config.secret_access_key,
            region=self.config.region,
            payload=data,
            content_type=content_type,
        )
        resp = self._client.put(url, content=data, headers=headers)
        resp.raise_for_status()
        return self.config.public_url(key)

    def put_file(self, key: str, path: Path) -> str:
        guessed, _ = mimetypes.guess_type(str(path))
        content_type = guessed or "application/octet-stream"
        return self.put_bytes(key, path.read_bytes(), content_type)

    def get_bytes(self, key: str) -> Optional[bytes]:
        url = self.config.object_url(key)
        headers = sign_s3_request(
            method="GET",
            url=url,
            access_key_id=self.config.access_key_id,
            secret_access_key=self.config.secret_access_key,
            region=self.config.region,
        )
        resp = self._client.get(url, headers=headers)
        if resp.status_code == 404:
            return None
        resp.raise_for_status()
        return resp.content

    def delete_object(self, key: str) -> None:
        url = self.config.object_url(key)
        headers = sign_s3_request(
            method="DELETE",
            url=url,
            access_key_id=self.config.access_key_id,
            secret_access_key=self.config.secret_access_key,
            region=self.config.region,
        )
        resp = self._client.delete(url, headers=headers)
        # Treat 404 as success so queue cleanup stays idempotent across retries.
        if resp.status_code not in (200, 204, 404):
            resp.raise_for_status()

    def load_queue(self, key: str = DEFAULT_QUEUE_KEY) -> SocialQueue:
        raw = self.get_bytes(key)
        if raw is None:
            return SocialQueue(updated_at_utc=datetime.now(timezone.utc).isoformat())
        return SocialQueue.model_validate_json(raw.decode("utf-8"))

    def save_queue(self, queue: SocialQueue, key: str = DEFAULT_QUEUE_KEY) -> str:
        queue.updated_at_utc = datetime.now(timezone.utc).isoformat()
        payload = queue.model_dump_json(indent=2).encode("utf-8")
        return self.put_bytes(key, payload, "application/json")


def stage_ig_media_to_r2(r2: R2Client, item: SocialQueueItem) -> SocialQueueItem:
    """Upload all local media files for ``item`` to R2 and attach URLs/keys."""
    r2_keys: list[str] = []
    public_urls: list[str] = []
    for path_str in item.local_paths:
        path = Path(path_str)
        key = f"social/{item.run_date.isoformat()}/{item.item_id}/{path.name}"
        public_urls.append(r2.put_file(key, path))
        r2_keys.append(key)
    item.r2_keys = r2_keys
    item.public_urls = public_urls
    item.ig_status = "queued"
    return item
