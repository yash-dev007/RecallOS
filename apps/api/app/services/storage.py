"""Neon Object Storage (S3-compatible, path-style) helpers.

Browser uploads go straight to storage via presigned URLs so large PDFs never
pass through the hosting function's request-body limit (4.5 MB on Vercel).
The API only mints URLs and downloads objects server-side for processing.
"""

from __future__ import annotations

import hashlib
import hmac
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import quote, urlparse

import httpx

from app.core.config import Settings, get_settings


class StorageNotConfigured(RuntimeError):
    pass


class StorageTooLarge(RuntimeError):
    pass


class StorageObjectMissing(RuntimeError):
    pass


def enabled(settings: Settings | None = None) -> bool:
    s = settings or get_settings()
    return bool(s.aws_access_key_id and s.aws_secret_access_key and s.aws_endpoint_url_s3)


def _now() -> datetime:
    return datetime.now(UTC)


def _signing_key(secret: str, date_stamp: str, region: str) -> bytes:
    def sign(key: bytes, msg: str) -> bytes:
        return hmac.new(key, msg.encode(), hashlib.sha256).digest()

    k_date = sign(("AWS4" + secret).encode(), date_stamp)
    k_region = sign(k_date, region)
    k_service = sign(k_region, "s3")
    return sign(k_service, "aws4_request")


def _canonical_uri(bucket: str, key: str) -> str:
    return "/" + "/".join([quote(bucket, safe="")] + [quote(p, safe="") for p in key.split("/")])


def presigned_url(
    method: str, key: str, expires: int = 3600, settings: Settings | None = None
) -> str:
    """Query-presigned URL for a browser PUT/GET directly against storage."""
    s = settings or get_settings()
    if not enabled(s):
        raise StorageNotConfigured("Object storage is not configured")
    endpoint = urlparse(s.aws_endpoint_url_s3)
    host = endpoint.netloc
    now = _now()
    date_stamp = now.strftime("%Y%m%d")
    amz_date = now.strftime("%Y%m%dT%H%M%SZ")
    scope = f"{date_stamp}/{s.aws_region}/s3/aws4_request"
    query_params = {
        "X-Amz-Algorithm": "AWS4-HMAC-SHA256",
        "X-Amz-Credential": f"{s.aws_access_key_id}/{scope}",
        "X-Amz-Date": amz_date,
        "X-Amz-Expires": str(expires),
        "X-Amz-SignedHeaders": "host",
    }
    canonical_qs = "&".join(f"{k}={quote(v, safe='')}" for k, v in sorted(query_params.items()))
    canonical_request = "\n".join(
        [
            method.upper(),
            _canonical_uri(s.storage_bucket, key),
            canonical_qs,
            f"host:{host}\n",
            "host",
            "UNSIGNED-PAYLOAD",
        ]
    )
    string_to_sign = "\n".join(
        [
            "AWS4-HMAC-SHA256",
            amz_date,
            scope,
            hashlib.sha256(canonical_request.encode()).hexdigest(),
        ]
    )
    signature = hmac.new(
        _signing_key(s.aws_secret_access_key, date_stamp, s.aws_region),
        string_to_sign.encode(),
        hashlib.sha256,
    ).hexdigest()
    obj_path = "/".join(
        [quote(s.storage_bucket, safe="")] + [quote(p, safe="") for p in key.split("/")]
    )
    return f"{s.aws_endpoint_url_s3}/{obj_path}?{canonical_qs}&X-Amz-Signature={signature}"


def parse_s3_uri(storage_path: str) -> tuple[str, str] | None:
    if not storage_path.startswith("s3://"):
        return None
    rest = storage_path[5:]
    bucket, _, key = rest.partition("/")
    if not bucket or not key:
        return None
    return bucket, key


def s3_uri(bucket: str, key: str) -> str:
    return f"s3://{bucket}/{key}"


def download(key: str, dest: Path, max_bytes: int) -> tuple[int, str]:
    """Stream an object to dest; return (size, sha256 hex). Enforces max_bytes."""
    s = get_settings()
    url = presigned_url("GET", key, settings=s)
    digest = hashlib.sha256()
    size = 0
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        with httpx.stream("GET", url, timeout=300.0) as resp:
            if resp.status_code == 404:
                raise StorageObjectMissing(key)
            resp.raise_for_status()
            with open(dest, "wb") as fh:
                for chunk in resp.iter_bytes(1024 * 1024):
                    size += len(chunk)
                    if size > max_bytes:
                        raise StorageTooLarge(key)
                    digest.update(chunk)
                    fh.write(chunk)
    except (httpx.HTTPError, StorageTooLarge, StorageObjectMissing):
        dest.unlink(missing_ok=True)
        raise
    return size, digest.hexdigest()


def delete(key: str, settings: Settings | None = None) -> None:
    """Best-effort signed DELETE; failures are ignored by callers."""
    s = settings or get_settings()
    if not enabled(s):
        return
    endpoint = urlparse(s.aws_endpoint_url_s3)
    host = endpoint.netloc
    now = _now()
    date_stamp = now.strftime("%Y%m%d")
    amz_date = now.strftime("%Y%m%dT%H%M%SZ")
    scope = f"{date_stamp}/{s.aws_region}/s3/aws4_request"
    payload_hash = hashlib.sha256(b"").hexdigest()
    canonical_request = "\n".join(
        [
            "DELETE",
            _canonical_uri(s.storage_bucket, key),
            "",
            f"host:{host}\nx-amz-content-sha256:{payload_hash}\nx-amz-date:{amz_date}\n",
            "host;x-amz-content-sha256;x-amz-date",
            payload_hash,
        ]
    )
    string_to_sign = "\n".join(
        [
            "AWS4-HMAC-SHA256",
            amz_date,
            scope,
            hashlib.sha256(canonical_request.encode()).hexdigest(),
        ]
    )
    signature = hmac.new(
        _signing_key(s.aws_secret_access_key, date_stamp, s.aws_region),
        string_to_sign.encode(),
        hashlib.sha256,
    ).hexdigest()
    authorization = (
        f"AWS4-HMAC-SHA256 Credential={s.aws_access_key_id}/{scope}, "
        f"SignedHeaders=host;x-amz-content-sha256;x-amz-date, Signature={signature}"
    )
    obj_path = "/".join(
        [quote(s.storage_bucket, safe="")] + [quote(p, safe="") for p in key.split("/")]
    )
    try:
        httpx.request(
            "DELETE",
            f"{s.aws_endpoint_url_s3}/{obj_path}",
            headers={
                "Authorization": authorization,
                "x-amz-content-sha256": payload_hash,
                "x-amz-date": amz_date,
            },
            timeout=30.0,
        )
    except httpx.HTTPError:
        pass
