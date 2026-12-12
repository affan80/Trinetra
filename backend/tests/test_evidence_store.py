"""Object store contract (issue #45): content-addressed, never overwrites, verified after every write."""
import hashlib
from io import BytesIO

import pytest
from minio.error import S3Error

from backend.app.services.object_store import EvidenceIntegrityError, ObjectStore

DATA = b"original evidence bytes"
SHA = hashlib.sha256(DATA).hexdigest()


class FakeMinio:
    """The MinIO client calls ObjectStore uses, backed by a dict. `corrupt_reads` returns altered bytes."""

    def __init__(self, corrupt_reads=False):
        self.objects = {}
        self.buckets = set()
        self.puts = 0
        self.corrupt_reads = corrupt_reads

    def bucket_exists(self, bucket):
        return bucket in self.buckets

    def make_bucket(self, bucket):
        self.buckets.add(bucket)

    def put_object(self, bucket, key, stream, length, content_type=None):
        self.puts += 1
        self.objects[(bucket, key)] = stream.read(length)

    def _missing(self, bucket, key):
        return S3Error(None, "NoSuchKey", "missing", key, "req", "host", bucket, key)

    def stat_object(self, bucket, key):
        if (bucket, key) not in self.objects:
            raise self._missing(bucket, key)
        return object()

    def get_object(self, bucket, key):
        if (bucket, key) not in self.objects:
            raise self._missing(bucket, key)
        data = self.objects[(bucket, key)]
        return _Response(data + b"!" if self.corrupt_reads else data)


class _Response(BytesIO):
    def release_conn(self):
        pass


# --- local volume ------------------------------------------------------------------------------

def test_put_then_get_returns_identical_bytes(tmp_path):
    store = ObjectStore(str(tmp_path))
    uri = store.put(DATA)
    assert uri == f"file://{tmp_path / SHA[:2] / SHA}"
    assert store.get(uri) == DATA
    assert store.verify(uri, SHA) == "ok"


def test_put_rejects_a_caller_digest_that_does_not_match_the_bytes(tmp_path):
    with pytest.raises(EvidenceIntegrityError):
        ObjectStore(str(tmp_path)).put(DATA, "0" * 64)


def test_same_bytes_are_stored_once_and_never_rewritten(tmp_path):
    store = ObjectStore(str(tmp_path))
    first = store.put(DATA)
    path = tmp_path / SHA[:2] / SHA
    mtime = path.stat().st_mtime_ns
    assert store.put(DATA) == first
    assert path.stat().st_mtime_ns == mtime
    assert sorted(p.name for p in tmp_path.rglob("*") if p.is_file()) == [SHA]


def test_put_refuses_to_reuse_a_corrupted_existing_object(tmp_path):
    store = ObjectStore(str(tmp_path))
    uri = store.put(DATA)
    (tmp_path / SHA[:2] / SHA).write_bytes(b"tampered")
    with pytest.raises(EvidenceIntegrityError):
        store.put(DATA)
    assert store.verify(uri, SHA) == "mismatch"


def test_verify_reports_missing_objects(tmp_path):
    store = ObjectStore(str(tmp_path))
    uri = store.put(DATA)
    (tmp_path / SHA[:2] / SHA).unlink()
    assert store.verify(uri, SHA) == "missing"


def test_get_refuses_paths_outside_the_store(tmp_path):
    store = ObjectStore(str(tmp_path / "store"))
    outside = tmp_path / "secret.txt"
    outside.write_bytes(b"secret")
    for uri in (f"file://{outside}", f"file://{tmp_path / 'store' / '..' / 'secret.txt'}", "http://example.org/x"):
        with pytest.raises(EvidenceIntegrityError):
            store.get(uri)


# --- S3 / MinIO --------------------------------------------------------------------------------

def test_s3_put_is_verified_and_not_rewritten():
    client = FakeMinio()
    store = ObjectStore(client=client, bucket="raw-evidence")
    uri = store.put(DATA)
    assert uri == f"s3://raw-evidence/raw/{SHA[:2]}/{SHA}"
    assert store.put(DATA) == uri
    assert client.puts == 1
    assert store.get(uri) == DATA
    assert store.verify(uri, SHA) == "ok"


def test_s3_read_after_write_mismatch_is_an_error():
    store = ObjectStore(client=FakeMinio(corrupt_reads=True), bucket="raw-evidence")
    with pytest.raises(EvidenceIntegrityError):
        store.put(DATA)


def test_s3_verify_reports_missing_objects():
    store = ObjectStore(client=FakeMinio(), bucket="raw-evidence")
    assert store.verify(f"s3://raw-evidence/raw/{SHA[:2]}/{SHA}", SHA) == "missing"
