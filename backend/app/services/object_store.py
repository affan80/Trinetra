"""Content-addressed evidence object store (issue #45).

Contract:
- Objects are addressed by the SHA-256 of their bytes (``raw/<sha[:2]>/<sha>``), so the same bytes are stored once
  and an object is never rewritten with different content.
- Every ``put`` is verified: the bytes are read back and re-hashed before the URI is returned.
- An existing object whose bytes no longer match its address is never silently reused: ``put`` raises.
- ``verify`` reports ``ok``, ``mismatch`` or ``missing`` for integrity checks (``scripts/verify_evidence.py``).

Backends: a local volume (default, ``RAW_OBJECT_ROOT``) or an S3-compatible endpoint (``MINIO_ENDPOINT``).
"""
import os
import tempfile
from io import BytesIO
from pathlib import Path
from urllib.parse import urlsplit

from backend.app.security.http_client import sha256


class EvidenceIntegrityError(Exception):
    """Stored bytes do not match their SHA-256, or a URI does not belong to this store."""


class ObjectStore:
    def __init__(self, root: str | None = None, *, client=None, bucket: str | None = None):
        self.root = Path(root or os.getenv("RAW_OBJECT_ROOT", "/tmp/trinetra-raw-evidence")).resolve()
        self.bucket = bucket or os.getenv("MINIO_BUCKET_RAW", "raw-evidence")
        self.client = client
        endpoint = None if (root or client) else os.getenv("MINIO_ENDPOINT")
        if endpoint:
            from minio import Minio
            self.client = Minio(
                endpoint,
                access_key=os.getenv("MINIO_ACCESS_KEY", "trinetra"),
                secret_key=os.getenv("MINIO_SECRET_KEY", "change-me"),
                secure=os.getenv("MINIO_SECURE", "false").lower() == "true",
            )

    @staticmethod
    def key_for(sha: str) -> str:
        return f"raw/{sha[:2]}/{sha}"

    def put(self, data: bytes, sha: str | None = None) -> str:
        actual = sha256(data)
        if sha is not None and sha != actual:
            raise EvidenceIntegrityError(f"caller digest {sha} does not match the bytes ({actual})")
        uri = self._put_s3(data, actual) if self.client else self._put_local(data, actual)
        if self.verify(uri, actual) != "ok":
            raise EvidenceIntegrityError(f"read-after-write check failed for {uri}")
        return uri

    def get(self, uri: str) -> bytes:
        parts = urlsplit(uri)
        if parts.scheme == "file" and not self.client:
            path = Path(parts.path).resolve()
            if path.parent.parent != self.root or path.parent.name != path.name[:2]:
                raise EvidenceIntegrityError(f"{uri} is not an object in this store")
            return path.read_bytes()
        if parts.scheme == "s3" and self.client and parts.netloc == self.bucket:
            response = self.client.get_object(self.bucket, parts.path.lstrip("/"))
            try:
                return response.read()
            finally:
                response.close()
                response.release_conn()
        raise EvidenceIntegrityError(f"{uri} does not belong to this object store")

    def verify(self, uri: str, expected_sha: str) -> str:
        try:
            data = self.get(uri)
        except FileNotFoundError:
            return "missing"
        except EvidenceIntegrityError:
            raise
        except Exception as error:  # S3 NoSuchKey and similar
            if getattr(error, "code", None) in {"NoSuchKey", "NoSuchBucket"}:
                return "missing"
            raise
        return "ok" if sha256(data) == expected_sha else "mismatch"

    def _put_local(self, data: bytes, sha: str) -> str:
        path = self.root / sha[:2] / sha
        uri = f"file://{path}"
        if path.exists():
            if self.verify(uri, sha) != "ok":
                raise EvidenceIntegrityError(f"existing object {uri} is corrupted; refusing to reuse it")
            return uri
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as pending:
            try:
                pending.write(data)
                pending.flush()
                os.fsync(pending.fileno())
                os.replace(pending.name, path)
            finally:
                if os.path.exists(pending.name):
                    os.unlink(pending.name)
        return uri

    def _put_s3(self, data: bytes, sha: str) -> str:
        key = self.key_for(sha)
        uri = f"s3://{self.bucket}/{key}"
        if not self.client.bucket_exists(self.bucket):
            self.client.make_bucket(self.bucket)
        if self.verify(uri, sha) == "missing":
            self.client.put_object(self.bucket, key, BytesIO(data), len(data), content_type="application/octet-stream")
        return uri
