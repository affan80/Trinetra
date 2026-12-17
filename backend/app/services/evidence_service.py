"""Evidence contract (issue #45): preserve originals, record provenance, derive artefacts, report lineage.

See docs/architecture/evidence/README.md.
"""
import logging
import uuid

from sqlalchemy import select

from backend.app.db.models import CollectionProvenance, DerivedArtefact, MonitoringProfile, RawObject
from backend.app.security.http_client import sha256

logger = logging.getLogger(__name__)


def preserve(db, job, source, result, *, object_store, collector_version="layer3-v0.1", adapter_type: str = "RSS"):
    """Store fetched bytes as a raw object with provenance. ``adapter_type`` names the adapter that fetched them
    (RSS, HACKERNEWS, LEMMY, ...). A worldwide job has no profile, so its evidence belongs to no watchlist."""
    value = result if isinstance(result, dict) else result.__dict__
    digest = sha256(value["body"])
    uri = object_store.put(value["body"], digest)
    profile = db.get(MonitoringProfile, job.profile_id) if job.profile_id is not None else None

    evidence = RawObject(
        evidence_id="EV-" + uuid.uuid4().hex[:12].upper(),
        job_id=job.id,
        source_id=source.id,
        watchlist_id=profile.watchlist_id if profile else None,
        profile_version=profile.version if profile else None,
        source_url=value["requested_url"],
        final_url=value["final_url"],
        adapter_type=adapter_type,
        object_uri=uri,
        sha256=digest,
        content_type=value["content_type"],
        content_length=len(value["body"]),
        http_status=value["status_code"],
        etag=value["headers"].get("etag"),
        last_modified=value["headers"].get("last-modified"),
        collector_version=collector_version,
    )
    db.add(evidence)
    db.flush()

    provenance = CollectionProvenance(
        raw_object_id=evidence.id,
        job_id=job.id,
        source_id=source.id,
        collector_id="trinetra-layer3",
        collector_version=collector_version,
        adapter_type=adapter_type,
        requested_url=value["requested_url"],
        final_url=value["final_url"],
        redirect_chain=value["redirect_chain"],
        http_headers_sanitized=value["headers"],
        collection_method=adapter_type.lower(),
        checkpoint_before=value["checkpoint_before"],
        checkpoint_after=value["checkpoint_after"],
    )
    db.add(provenance)
    db.commit()
    return {
        "evidence_id": evidence.evidence_id,
        "raw_object_uri": uri,
        "sha256": digest,
        "provenance_id": str(provenance.id),
        "checkpoint_before": value["checkpoint_before"],
        "checkpoint_after": value["checkpoint_after"],
    }


def provenance_for(db, raw_object):
    """Every provenance record for the same bytes, across all sources that returned them (oldest first)."""
    return list(db.scalars(
        select(CollectionProvenance)
        .join(RawObject, CollectionProvenance.raw_object_id == RawObject.id)
        .where(RawObject.sha256 == raw_object.sha256)
        .order_by(CollectionProvenance.observed_at, CollectionProvenance.id)
    ))


def derive(db, original, data: bytes, *, kind, processor, processor_version, content_type, object_store,
           parent=None, parameters=None):
    """Store a derivative of ``original`` as a separate object and link it. The original is never modified."""
    if parent is not None and parent.raw_object_id != original.id:
        raise ValueError("parent artefact belongs to a different original")
    digest = sha256(data)
    artefact = DerivedArtefact(
        artefact_id="DA-" + uuid.uuid4().hex[:12].upper(),
        raw_object_id=original.id,
        parent_artefact_id=parent.id if parent is not None else None,
        kind=kind,
        processor=processor,
        processor_version=processor_version,
        parameters=parameters or {},
        object_uri=object_store.put(data, digest),
        sha256=digest,
        content_type=content_type,
        content_length=len(data),
    )
    db.add(artefact)
    db.commit()
    return artefact


def evidence_lineage(db, raw_object, can_see=lambda other: True):
    """Original evidence, the provenance of every visible collection of the same bytes, and its derivatives.

    ``can_see(other_raw_object)`` filters provenance from other collections, so lineage never reveals sources or
    watchlists the caller is not authorised to see.
    """
    provenance = []
    for row in provenance_for(db, raw_object):
        other = raw_object if row.raw_object_id == raw_object.id else db.get(RawObject, row.raw_object_id)
        if other is raw_object or can_see(other):
            provenance.append({
                "evidence_id": other.evidence_id, "source_id": str(row.source_id),
                "requested_url": row.requested_url, "final_url": row.final_url, "redirect_chain": row.redirect_chain,
                "observed_at": row.observed_at, "collector_id": row.collector_id,
                "collector_version": row.collector_version, "collection_method": row.collection_method,
            })
    derivatives = list(db.scalars(
        select(DerivedArtefact).where(DerivedArtefact.raw_object_id == raw_object.id)
        .order_by(DerivedArtefact.created_at, DerivedArtefact.id)
    ))
    ids = {d.id: d.artefact_id for d in derivatives}
    return {
        "evidence": {
            "evidence_id": raw_object.evidence_id, "sha256": raw_object.sha256,
            "content_type": raw_object.content_type, "content_length": raw_object.content_length,
            "source_id": str(raw_object.source_id), "retrieved_at": raw_object.retrieved_at,
            "collector_version": raw_object.collector_version, "malware_status": raw_object.malware_status,
        },
        "provenance": provenance,
        "derivatives": [{
            "artefact_id": d.artefact_id, "kind": d.kind, "parent_artefact_id": ids.get(d.parent_artefact_id),
            "processor": d.processor, "processor_version": d.processor_version, "parameters": d.parameters,
            "sha256": d.sha256, "content_type": d.content_type, "content_length": d.content_length,
            "created_at": d.created_at,
        } for d in derivatives],
    }


def integrity_status(object_store, uri, expected_sha):
    """``ok``, ``mismatch``, ``missing``, or ``unreadable`` (a URI this store cannot read, such as another backend)."""
    try:
        return object_store.verify(uri, expected_sha)
    except Exception:  # wrong backend, permissions, I/O or S3 errors: report, never abort a verification run
        logger.warning("evidence object unreadable: %s", uri, exc_info=True)
        return "unreadable"


def verify_all(db, object_store):
    """Re-hash every original and derived object against its recorded SHA-256 (read-only)."""
    report = {"checked": 0, "ok": 0, "mismatch": [], "missing": [], "unreadable": []}
    rows = [(r.evidence_id, r.object_uri, r.sha256) for r in db.scalars(select(RawObject).order_by(RawObject.created_at))]
    rows += [(d.artefact_id, d.object_uri, d.sha256)
             for d in db.scalars(select(DerivedArtefact).order_by(DerivedArtefact.created_at))]
    for identifier, uri, digest in rows:
        status = integrity_status(object_store, uri, digest)
        report["checked"] += 1
        if status == "ok":
            report["ok"] += 1
        else:
            report[status].append(identifier)
    return report
