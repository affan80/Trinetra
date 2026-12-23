import uuid
import json
import os
from datetime import datetime, timedelta, timezone
import re
from datetime import datetime, timedelta, timezone
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import Depends, FastAPI, HTTPException, Query, Response
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import func, select, update
from backend.app.api.contract import Page, install_contract, page_params, set_total
from sqlalchemy.orm import Session
from backend.app.core.config import settings
from backend.app.core.security import bearer, create_access_token, decode_access_token, hash_password, verify_password
from backend.app.db.database import Base, SessionLocal, engine, get_db
from backend.app.db.seed import demo_seed_enabled, seed_database_if_empty
from backend.app.db.models import *
from backend.app.schemas import LoginIn, RegisterIn, WatchlistIn, WatchlistPatch
from backend.app.services.monitoring_profile_builder import build
from backend.app.services.query_expander import expand
from backend.app.services.requirement_parser import parse_watchlist
from backend.app.services.visibility import is_worldwide

@asynccontextmanager
async def lifespan(_app: FastAPI):
    if settings.auto_create_schema:
        Base.metadata.create_all(engine)
    if demo_seed_enabled() and os.getenv("TESTING", "false").lower() != "true":
        with SessionLocal() as db:
            seed_database_if_empty(db)
    yield


app = FastAPI(title="TRINETRA API", version=settings.product_version, lifespan=lifespan)
install_contract(app)
SUPPORTED_API_VERSIONS = ["v1"]


@app.get(settings.api_v1_prefix + "/meta")
def meta():
    """Public version information for client/server compatibility checks (ADR-0007)."""
    return {"product": "TRINETRA", "product_version": settings.product_version,
            "current_api_version": "v1", "supported_api_versions": SUPPORTED_API_VERSIONS}

def current_user(credentials: HTTPAuthorizationCredentials = Depends(bearer), db: Session = Depends(get_db)):
    if not credentials: raise HTTPException(401, "Authentication required")
    try: user_id = uuid.UUID(decode_access_token(credentials.credentials)["sub"])
    except (ValueError, KeyError): raise HTTPException(401, "Authentication required")
    user = db.get(User, user_id)
    if not user: raise HTTPException(401, "Authentication required")
    return user


@app.get(settings.api_v1_prefix + "/overview")
def overview(db: Session = Depends(get_db), user=Depends(current_user)):
    from backend.app.services.overview import build_overview
    return build_overview(db, user)


@app.get(settings.api_v1_prefix + "/source-audit")
def source_audit(user=Depends(current_user)):
    report = _source_audit_report()
    return {key: report.get(key) for key in ("status", "started_at", "updated_at", "summary")}


def _source_audit_report():
    report = Path(os.getenv("SOURCE_AUDIT_REPORT", "artifacts/source_audit_live.json"))
    try:
        return json.loads(report.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"status": "NOT_STARTED", "started_at": None, "updated_at": None,
                "summary": {"total": 0, "completed": 0, "collected": 0, "failed": 0, "blocked": 0,
                            "forbidden": 0, "skipped": 0, "rss_feeds": 0, "rss_entries": 0}, "sources": []}


@app.get(settings.api_v1_prefix + "/source-audit/outputs")
def source_audit_outputs(
    page: int = Query(1, ge=1), size: int = Query(50, ge=1, le=100), q: str = "",
    type: str = "", source: str = "", status: str = "", user=Depends(current_user),
):
    outputs = []
    for row in _source_audit_report().get("sources", []):
        outputs.append({
            "id": f"source:{row.get('id')}", "type": "SOURCE_ATTEMPT", "source_id": row.get("id"),
            "source": row.get("name") or "Unknown source", "title": row.get("name") or row.get("base_url") or "Source attempt",
            "url": row.get("final_url") or row.get("base_url"), "status": row.get("status") or "UNKNOWN",
            "http_status": row.get("http_status"), "error": row.get("error"),
            "base_url": row.get("base_url"), "final_url": row.get("final_url"),
            "content_type": row.get("content_type"), "content_length": row.get("content_length"),
            "sha256": row.get("sha256"), "robots_status": row.get("robots_status"),
            "duration_ms": row.get("duration_ms"), "error_type": row.get("error_type"),
            "rss_error": row.get("rss_error"), "feed_count": len(row.get("feeds", [])),
        })
        for feed_index, feed in enumerate(row.get("feeds", [])):
            for entry_index, entry in enumerate(feed.get("items", feed.get("sample", []))):
                outputs.append({
                    "id": f"rss:{row.get('id')}:{feed_index}:{entry_index}", "type": "RSS_ENTRY", "source_id": row.get("id"),
                    "source": row.get("name") or "Unknown source", "title": entry.get("title") or "Untitled RSS entry",
                    "url": entry.get("url"), "status": feed.get("status") or "UNKNOWN",
                    "http_status": feed.get("http_status"), "error": feed.get("error"),
                    "published": entry.get("published"), "feed_url": feed.get("rss_url"),
                    "updated": entry.get("updated"), "author": entry.get("author"),
                    "summary": entry.get("summary"), "tags": entry.get("tags") or [],
                    "entry_id": entry.get("entry_id"), "rss_type": feed.get("rss_type"),
                    "discovery_method": feed.get("discovery_method"),
                })
    needle = q.casefold().strip()
    outputs = [item for item in outputs if
               (not type or item["type"] == type.upper()) and
               (not source or source.casefold() in f"{item['source_id']} {item['source']}".casefold()) and
               (not status or item["status"] == status.upper()) and
               (not needle or needle in f"{item['title']} {item['source']} {item.get('url') or ''}".casefold())]
    start = (page - 1) * size
    return {"items": outputs[start:start + size], "total": len(outputs), "page": page, "size": size}


# Headline place mentions are approximate leads, never verified incident coordinates.
CITY_COORDS = {
    "New Delhi": (28.6139, 77.2090), "Delhi": (28.6139, 77.2090),
    "Mumbai": (19.0760, 72.8777), "Bengaluru": (12.9716, 77.5946),
    "Kolkata": (22.5726, 88.3639), "Chennai": (13.0827, 80.2707),
    "Hyderabad": (17.3850, 78.4867), "Pune": (18.5204, 73.8567),
    "Ahmedabad": (23.0225, 72.5714), "Jaipur": (26.9124, 75.7873),
    "Lucknow": (26.8467, 80.9462), "Patna": (25.5941, 85.1376),
    "Bhopal": (23.2599, 77.4126), "Chandigarh": (30.7333, 76.7794),
    "Srinagar": (34.0837, 74.7973), "Jammu": (32.7266, 74.8570),
    "Imphal": (24.8170, 93.9368), "Guwahati": (26.1445, 91.7362),
    "Kyiv": (50.4501, 30.5234), "Warsaw": (52.2297, 21.0122),
    "Gaza": (31.5017, 34.4668), "Cardiff": (51.4816, -3.1791),
    "Tehran": (35.6892, 51.3890), "Kabul": (34.5553, 69.2075),
}


@app.get(settings.api_v1_prefix + "/source-audit/map")
def source_audit_map(user=Depends(current_user)):
    from backend.app.services.overview import _public_url
    items = []
    total = 0
    for row in _source_audit_report().get("sources", []):
        for feed in row.get("feeds", []):
            for entry in feed.get("items", feed.get("sample", [])):
                total += 1
                title = entry.get("title") or ""
                for city, (latitude, longitude) in CITY_COORDS.items():
                    if re.search(rf"(?<!\w){re.escape(city)}(?!\w)", title, re.IGNORECASE):
                        items.append({"id": f"{row.get('id')}:{total}:{city}", "title": title,
                                      "source": row.get("name"), "city": city,
                                      "latitude": latitude, "longitude": longitude,
                                      "published": entry.get("published"), "url": _public_url(entry.get("url"))})
                        break
    return {"items": items, "total_entries": total, "unmapped_entries": total - len(items)}


NEWS_MAP_MAX_WINDOW = timedelta(days=7, minutes=5)  # 7 days, plus slack for the client's clock and request time


def _parse_bbox(value: str | None):
    if value is None: return None
    try: west, south, east, north = (float(part) for part in value.split(","))
    except ValueError: raise HTTPException(422, "bbox must be four numbers: west,south,east,north")
    if not (-180 <= west < east <= 180 and -90 <= south < north <= 90):
        raise HTTPException(422, "bbox must satisfy -180 <= west < east <= 180 and -90 <= south < north <= 90")
    return west, south, east, north


@app.get(settings.api_v1_prefix + "/news/map")
def get_news_map(since: datetime | None = None, bbox: str | None = None, source_class: list[str] | None = Query(None),
                 limit: int = Query(1000, ge=1, le=2000), cursor: str | None = None, placed: bool = True,
                 db: Session = Depends(get_db), user=Depends(current_user)):
    """Placed worldwide and permitted records for the live news map, newest first (spec §7.5)."""
    from backend.app.services.news_map import MAP_SOURCE_CLASSES, decode_cursor, news_map
    now = datetime.now(timezone.utc)
    since = (since or now - timedelta(hours=24))
    since = since.replace(tzinfo=timezone.utc) if since.tzinfo is None else since
    if since < now - NEWS_MAP_MAX_WINDOW: raise HTTPException(422, "since must be within the last 7 days")
    unknown = sorted(set(source_class or []) - MAP_SOURCE_CLASSES)
    if unknown: raise HTTPException(422, f"unknown source_class: {', '.join(unknown)}")
    if cursor:
        try: decode_cursor(cursor)
        except ValueError: raise HTTPException(422, "invalid cursor")
    return news_map(db, user, since=since, bbox=_parse_bbox(bbox), source_classes=source_class, limit=limit,
                    cursor=cursor, placed=placed)


@app.get(settings.api_v1_prefix + "/hotspots")
def get_hotspots(window_hours: int = Query(48, ge=1, le=720), cell: float = Query(2.0, ge=0.5, le=10.0),
                 limit: int = Query(12, ge=1, le=50), include_fires: bool = True,
                 db: Session = Depends(get_db), user=Depends(current_user)):
    """Threat hotspots (#102): scored grid cells of recent GDELT events, reinforced by fires. Formula hotspots-v1,
    documented in backend/app/services/hotspots.py."""
    from backend.app.services.hotspots import hotspots
    return hotspots(db, user, window_hours=window_hours, cell=cell, limit=limit, include_fires=include_fires)


@app.get(settings.api_v1_prefix + "/alerts")
def get_alerts(hours: int = Query(24, ge=1, le=168), limit: int = Query(40, ge=1, le=100),
               offset: int = Query(0, ge=0, le=1000), db: Session = Depends(get_db), user=Depends(current_user)):
    """The alert feed (#102): conflicts, red/orange disasters and intense fires, most severe and newest first."""
    from backend.app.services.alerts import alert_feed
    return alert_feed(db, user, hours=hours, limit=limit, offset=offset)


@app.get(settings.api_v1_prefix + "/hazards/fires")
def get_fire_detections(since: datetime | None = None, bbox: str | None = None,
                        confidence: str | None = Query(None, pattern=r"^(low|nominal|high)$"),
                        limit: int = Query(2000, ge=1, le=10000), db: Session = Depends(get_db),
                        user=Depends(current_user)):
    """NASA FIRMS fire detections newest first (#96), EXACT points. ``confidence`` is the minimum kept.
    Everyone sees detections from WORLDWIDE sources. Detections are kept for 14 days."""
    from backend.app.services.fire_detections import list_fires
    since = since or datetime.now(timezone.utc) - timedelta(hours=24)
    since = since.replace(tzinfo=timezone.utc) if since.tzinfo is None else since
    return {"items": list_fires(db, user, since=since, bbox=_parse_bbox(bbox), confidence=confidence, limit=limit)}


@app.get(settings.api_v1_prefix + "/gdelt/events")
def get_gdelt_events(since: datetime | None = None, root_code: str | None = Query(None, pattern=r"^\d{1,2}$"),
                     quad_class: int | None = Query(None, ge=1, le=4), country: str | None = Query(None, pattern=r"^[A-Za-z]{2}$"),
                     actor: str | None = Query(None, max_length=100), bbox: str | None = None,
                     limit: int = Query(200, ge=1, le=1000), db: Session = Depends(get_db), user=Depends(current_user)):
    """GDELT events newest first (#95). Visible to everyone when collected from a WORLDWIDE source."""
    from backend.app.services.gdelt_events import list_events
    since = since or datetime.now(timezone.utc) - timedelta(hours=24)
    since = since.replace(tzinfo=timezone.utc) if since.tzinfo is None else since
    return {"items": list_events(db, user, since=since, root_code=root_code, quad_class=quad_class, country=country,
                                 actor=actor, bbox=_parse_bbox(bbox), limit=limit)}


@app.get(settings.api_v1_prefix + "/overview/lineage/{record_id}")
def overview_lineage(record_id: str, db: Session = Depends(get_db), user=Depends(current_user)):
    from backend.app.services.overview import build_lineage
    lineage = build_lineage(db, record_id, user)
    if lineage is None:
        raise HTTPException(404, "Evidence record not found")
    return lineage


@app.get(settings.api_v1_prefix + "/incidents/{wid}")
def incident(wid: uuid.UUID, location: uuid.UUID | None = None, db: Session = Depends(get_db), user=Depends(current_user)):
    from backend.app.services.overview import build_incident
    watchlist = find_watchlist(wid, db, user)
    if location and not any(link.location_id == location for link in watchlist.locations):
        raise HTTPException(404, "Location not found in watchlist")
    return build_incident(db, watchlist, location)

def require_roles(*roles):
    def dependency(user=Depends(current_user)):
        if user.role.value not in roles: raise HTTPException(403, "Insufficient permissions")
        return user
    return dependency

def audit(db, event, user, watchlist, old=None, new=None):
    db.add(AuditLog(event_type=event, user_id=user.id, watchlist_id=watchlist.id if watchlist else None, old_value=old, new_value=new)); db.commit()

def find_watchlist(wid, db, user=None):
    w = db.get(Watchlist, wid)
    if not w or w.status == WatchlistStatus.ARCHIVED: raise HTTPException(404, "Watchlist not found")
    if user and user.role != Role.ADMIN and w.created_by != user.id: raise HTTPException(404, "Watchlist not found")
    return w

def ensure_record_access(record, db, user, *, write=False):
    """Watchlist records follow their watchlist. A record with no watchlist is ADMIN-only, except that everyone may
    read a worldwide public one; changing it (``write``) stays ADMIN-only, because it is shared by every user."""
    if not record: raise HTTPException(404, "Record not found")
    if record.watchlist_id: find_watchlist(record.watchlist_id, db, user)
    elif user.role != Role.ADMIN:
        if not is_worldwide(db, record): raise HTTPException(404, "Record not found")
        if write: raise HTTPException(403, "Worldwide records are changed by an administrator")
    return record

def ensure_plan_access(plan, db, user):
    if not plan: raise HTTPException(404, "Collection plan not found")
    profile = db.get(MonitoringProfile, plan.profile_id)
    if not profile: raise HTTPException(404, "Collection plan not found")
    find_watchlist(profile.watchlist_id, db, user)
    return plan

def visible_record(record_id, db, user):
    try: ensure_record_access(db.scalar(select(CanonicalRecord).where(CanonicalRecord.record_id == record_id)), db, user); return True
    except HTTPException: return False

def serialize_watchlist(w, db):
    entities = [db.get(Entity, x.entity_id) for x in w.entities]
    locations = [db.get(Location, x.location_id) for x in w.locations]
    return {"name": w.name, "description": w.description, "objective": w.objective, "priority": w.priority,
      "subjects": [x.value for x in w.subjects],
      "entities": [{"name": e.name, "type": e.type.value, "aliases": [a.value for a in e.aliases]} for e in entities if e],
      "keywords": [x.value for x in w.keywords if x.kind == KeywordKind.INCLUDE],
      "exclude_keywords": [x.value for x in w.keywords if x.kind == KeywordKind.EXCLUDE],
      "locations": [{"name": l.name, "country": l.country, "region": l.region, "city": l.city, "latitude": l.latitude, "longitude": l.longitude, "location_type": l.location_type, "precision": l.precision} for l in locations if l],
      "languages": [x.code for x in w.languages], "source_classes": [x.source_class for x in w.sources],
      "collection_policy": {"refresh_interval_minutes": w.refresh_interval_minutes},
      "alert_rules": [{"type": x.type, "enabled": x.enabled, "threshold": x.threshold, "config": x.config} for x in w.alert_rules]}

def write_children(w, data, db):
    w.subjects = [WatchlistSubject(value=x) for x in dict.fromkeys(data.subjects)]
    w.keywords = [WatchlistKeyword(value=x, kind=KeywordKind.INCLUDE) for x in dict.fromkeys(data.keywords)] + [WatchlistKeyword(value=x, kind=KeywordKind.EXCLUDE) for x in dict.fromkeys(data.exclude_keywords)]
    w.languages = [WatchlistLanguage(code=x) for x in data.languages]; w.sources = [WatchlistSource(source_class=x) for x in data.source_classes]
    w.alert_rules = [AlertRule(type=x.type, enabled=x.enabled, threshold=x.threshold, config=x.config) for x in data.alert_rules]
    w.entities = []
    for item in data.entities:
        e = Entity(name=item.name, type=item.type); e.aliases = [EntityAlias(value=a) for a in dict.fromkeys(item.aliases)]; db.add(e); db.flush(); w.entities.append(WatchlistEntity(entity_id=e.id))
    w.locations = []
    for item in data.locations:
        l = Location(**item.model_dump()); db.add(l); db.flush(); w.locations.append(WatchlistLocation(location_id=l.id))
    w.refresh_interval_minutes = data.collection_policy.get("refresh_interval_minutes", 15)

@app.get("/health")
def health(): return {"status": "healthy"}

@app.post(settings.api_v1_prefix + "/auth/register")
def register(data: RegisterIn, db: Session = Depends(get_db)):
    if db.scalar(select(User).where(User.email == data.email)): raise HTTPException(409, "User already exists")
    user = User(email=data.email, password_hash=hash_password(data.password), role=Role.ANALYST); db.add(user); db.commit(); db.refresh(user)
    return {"access_token": create_access_token(str(user.id), user.role.value), "token_type": "bearer"}

@app.post(settings.api_v1_prefix + "/auth/login")
def login(data: LoginIn, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == data.email))
    if not user or not verify_password(data.password, user.password_hash): raise HTTPException(401, "Invalid credentials")
    return {"access_token": create_access_token(str(user.id), user.role.value), "token_type": "bearer"}

@app.post(settings.api_v1_prefix + "/watchlists")
def create_watchlist(data: WatchlistIn, db: Session = Depends(get_db), user=Depends(require_roles("ADMIN", "ANALYST"))):
    w = Watchlist(name=data.name, description=data.description, objective=data.objective, priority=data.priority, created_by=user.id); db.add(w); db.flush(); write_children(w, data, db); db.commit(); db.refresh(w); audit(db, "WATCHLIST_CREATED", user, w); return {"id": str(w.id), **serialize_watchlist(w, db), "status": w.status.value}

@app.get(settings.api_v1_prefix + "/watchlists")
def list_watchlists(response: Response, page: Page = Depends(page_params), db: Session = Depends(get_db), user=Depends(current_user)):
    query = select(Watchlist).where(Watchlist.status != WatchlistStatus.ARCHIVED)
    if user.role != Role.ADMIN: query = query.where(Watchlist.created_by == user.id)
    set_total(response, db.scalar(select(func.count()).select_from(query.subquery())))
    rows = db.scalars(query.order_by(Watchlist.created_at.desc(), Watchlist.id).offset(page.offset).limit(page.limit)).all()
    return [{"id": str(w.id), "name": w.name, "status": w.status.value, "priority": w.priority.value, "updated_at": w.updated_at} for w in rows]

@app.get(settings.api_v1_prefix + "/watchlists/{wid}")
def get_watchlist(wid: uuid.UUID, db: Session = Depends(get_db), user=Depends(current_user)):
    w = find_watchlist(wid, db, user); return {"id": str(w.id), **serialize_watchlist(w, db), "status": w.status.value, "created_at": w.created_at, "updated_at": w.updated_at}

@app.patch(settings.api_v1_prefix + "/watchlists/{wid}")
def update_watchlist(wid: uuid.UUID, data: WatchlistPatch, db: Session = Depends(get_db), user=Depends(require_roles("ADMIN", "ANALYST"))):
    w = find_watchlist(wid, db, user)
    if w.status in {WatchlistStatus.ACTIVE, WatchlistStatus.PAUSED}: w.status = WatchlistStatus.DRAFT
    w.name, w.description, w.objective, w.priority = data.name, data.description, data.objective, data.priority; write_children(w, data, db); db.commit(); db.refresh(w); audit(db, "WATCHLIST_UPDATED", user, w); return {"id": str(w.id), **serialize_watchlist(w, db), "status": w.status.value}

def transition(w, target):
    allowed = {WatchlistStatus.DRAFT: {WatchlistStatus.VALIDATED, WatchlistStatus.ARCHIVED}, WatchlistStatus.VALIDATED: {WatchlistStatus.ACTIVE, WatchlistStatus.ARCHIVED}, WatchlistStatus.ACTIVE: {WatchlistStatus.PAUSED, WatchlistStatus.ARCHIVED}, WatchlistStatus.PAUSED: {WatchlistStatus.ACTIVE, WatchlistStatus.ARCHIVED}}
    if target not in allowed.get(w.status, set()): raise HTTPException(409, f"Invalid transition from {w.status.value} to {target.value}")
    w.status = target

def lifecycle(wid, target, event, db, user):
    w = find_watchlist(wid, db, user); transition(w, target); db.commit(); audit(db, event, user, w); return {"id": str(w.id), "status": w.status.value}

@app.post(settings.api_v1_prefix + "/watchlists/{wid}/validate")
def validate(wid: uuid.UUID, db: Session = Depends(get_db), user=Depends(require_roles("ADMIN", "ANALYST"))): return lifecycle(wid, WatchlistStatus.VALIDATED, "WATCHLIST_VALIDATED", db, user)
@app.post(settings.api_v1_prefix + "/watchlists/{wid}/activate")
def activate(wid: uuid.UUID, db: Session = Depends(get_db), user=Depends(require_roles("ADMIN", "ANALYST"))): return lifecycle(wid, WatchlistStatus.ACTIVE, "WATCHLIST_ACTIVATED", db, user)
@app.post(settings.api_v1_prefix + "/watchlists/{wid}/pause")
def pause(wid: uuid.UUID, db: Session = Depends(get_db), user=Depends(require_roles("ADMIN", "ANALYST"))): return lifecycle(wid, WatchlistStatus.PAUSED, "WATCHLIST_PAUSED", db, user)
@app.post(settings.api_v1_prefix + "/watchlists/{wid}/archive")
def archive(wid: uuid.UUID, db: Session = Depends(get_db), user=Depends(require_roles("ADMIN", "ANALYST"))): return lifecycle(wid, WatchlistStatus.ARCHIVED, "WATCHLIST_ARCHIVED", db, user)

@app.get(settings.api_v1_prefix + "/watchlists/{wid}/preview-queries")
def preview_queries(wid: uuid.UUID, db: Session = Depends(get_db), user=Depends(current_user)):
    w = find_watchlist(wid, db, user); return {"queries": expand(parse_watchlist(serialize_watchlist(w, db)))}

@app.post(settings.api_v1_prefix + "/watchlists/{wid}/compile")
def compile_profile(wid: uuid.UUID, db: Session = Depends(get_db), user=Depends(require_roles("ADMIN", "ANALYST"))):
    w = find_watchlist(wid, db, user)
    if w.status not in {WatchlistStatus.VALIDATED, WatchlistStatus.ACTIVE}: raise HTTPException(409, "Watchlist must be validated before compilation")
    requirement = parse_watchlist(serialize_watchlist(w, db)); queries = expand(requirement); previous = db.scalar(select(MonitoringProfile).where(MonitoringProfile.watchlist_id == w.id).order_by(MonitoringProfile.version.desc())); version = previous.version + 1 if previous else 1
    payload = build(w, requirement, queries, version); profile = MonitoringProfile(watchlist_id=w.id, version=version, status="ACTIVE", payload=payload); db.add(profile); db.flush(); payload["profile_id"] = str(profile.id); db.execute(update(MonitoringProfile).where(MonitoringProfile.id == profile.id).values(payload=payload)); db.add_all([GeneratedQuery(profile_id=profile.id, query=q["query"], language=q["language"], method=q["method"], generated_from=q["generated_from"]) for q in queries]); db.commit(); audit(db, "WATCHLIST_COMPILED", user, w, new={"version": version}); return payload

@app.get(settings.api_v1_prefix + "/watchlists/{wid}/monitoring-profile")
def monitoring_profile(wid: uuid.UUID, db: Session = Depends(get_db), user=Depends(current_user)):
    w = find_watchlist(wid, db, user); p = db.scalar(select(MonitoringProfile).where(MonitoringProfile.watchlist_id == w.id).order_by(MonitoringProfile.version.desc()))
    if not p: raise HTTPException(404, "No compiled profile")
    return p.payload

@app.get(settings.api_v1_prefix + "/watchlists/{wid}/audit")
def audit_history(wid: uuid.UUID, response: Response, page: Page = Depends(page_params), db: Session = Depends(get_db), user=Depends(current_user)):
    find_watchlist(wid, db, user); query = select(AuditLog).where(AuditLog.watchlist_id == wid)
    set_total(response, db.scalar(select(func.count()).select_from(query.subquery())))
    rows = db.scalars(query.order_by(AuditLog.timestamp.desc(), AuditLog.id.desc()).offset(page.offset).limit(page.limit)).all()
    return [{"event_type": x.event_type, "timestamp": x.timestamp, "old_value": x.old_value, "new_value": x.new_value} for x in rows]
from backend.app.layer2_schemas import PlanCreate, SourceCreate, WorkerHeartbeat
from backend.app.security import validate_source_config
from backend.app.services.dispatch_service import dispatch
from backend.app.workers.dispatch_tasks import dispatch_collection_job
from backend.app.services.job_generator import generate
from backend.app.services.scheduler_service import schedule
from backend.app.services.source_health_service import record as record_source_health
from backend.app.services.adapter_registry import ADAPTERS
from backend.app.collectors.adapters.rss import collect_polite as collect_rss
from backend.app.collectors.types import CollectorError, RateLimited, RobotsDisallowed
from backend.app.services.checkpoint_service import get as get_checkpoint, save as save_checkpoint
from backend.app.services.evidence_service import evidence_lineage, integrity_status, preserve
from backend.app.services.object_store import EvidenceIntegrityError, ObjectStore


def get_object_store():
    return ObjectStore()


def _visible_evidence(raw, db, user):
    """Evidence follows its watchlist's visibility. Evidence with no watchlist is visible to everyone when its source is
    WORLDWIDE, and is otherwise ADMIN-only (as for records)."""
    if raw.watchlist_id:
        try: find_watchlist(raw.watchlist_id, db, user); return True
        except HTTPException: return False
    return user.role == Role.ADMIN or is_worldwide(db, raw)


def _find_evidence(evidence_id, db, user):
    raw = db.scalar(select(RawObject).where(RawObject.evidence_id == evidence_id))
    if not raw or not _visible_evidence(raw, db, user): raise HTTPException(404, "Evidence not found")
    return raw


@app.get(settings.api_v1_prefix + "/evidence/{evidence_id}")
def evidence_detail(evidence_id: str, db: Session = Depends(get_db), user=Depends(current_user)):
    """Original evidence, provenance of every collection of the same bytes the caller may see, and derivatives."""
    raw = _find_evidence(evidence_id, db, user)
    return evidence_lineage(db, raw, can_see=lambda other: _visible_evidence(other, db, user))


@app.get(settings.api_v1_prefix + "/evidence/{evidence_id}/integrity")
def evidence_integrity(evidence_id: str, db: Session = Depends(get_db), user=Depends(current_user), store: ObjectStore = Depends(get_object_store)):
    """Re-hash the stored original and its derivatives against their recorded SHA-256."""
    raw = _find_evidence(evidence_id, db, user)
    if raw.watchlist_id is None and user.role != Role.ADMIN:  # re-hashing shared evidence is an administrator's job
        raise HTTPException(403, "Integrity checks of worldwide evidence are run by an administrator")
    derivatives = db.scalars(select(DerivedArtefact).where(DerivedArtefact.raw_object_id == raw.id).order_by(DerivedArtefact.created_at, DerivedArtefact.id)).all()
    return {"evidence_id": raw.evidence_id, "status": integrity_status(store, raw.object_uri, raw.sha256),
            "derivatives": [{"artefact_id": d.artefact_id, "status": integrity_status(store, d.object_uri, d.sha256)} for d in derivatives]}
from backend.app.dedup.services.dedup_pipeline import process as process_dedup

@app.post(settings.api_v1_prefix + "/records/{record_id}/deduplicate")
def deduplicate_record(record_id: str, db: Session = Depends(get_db), user=Depends(require_roles("ADMIN", "ANALYST"))):
    ensure_record_access(db.scalar(select(CanonicalRecord).where(CanonicalRecord.record_id == record_id)), db, user, write=True)
    try: return process_dedup(db, record_id, user.id)
    except ValueError as exc: raise HTTPException(404, str(exc))

@app.get(settings.api_v1_prefix + "/records/{record_id}/quality")
def record_quality(record_id: str, db: Session = Depends(get_db), user=Depends(current_user)):
    ensure_record_access(db.scalar(select(CanonicalRecord).where(CanonicalRecord.record_id == record_id)), db, user); row = db.scalar(select(RecordQuality).where(RecordQuality.record_id == record_id))
    if not row: raise HTTPException(404, "Quality annotation not found")
    return {"record_id": record_id, "status": row.status.value, "score": row.quality_score, "version": row.quality_version, "components": row.components, "flags": row.flags}

@app.get(settings.api_v1_prefix + "/records/{record_id}/duplicates")
def record_duplicates(record_id: str, limit: int = 100, offset: int = 0, db: Session = Depends(get_db), user=Depends(current_user)):
    ensure_record_access(db.scalar(select(CanonicalRecord).where(CanonicalRecord.record_id == record_id)), db, user); limit = max(1, min(limit, 100)); members = db.scalars(select(DuplicateClusterMember).where(DuplicateClusterMember.record_id == record_id).offset(offset).limit(limit)).all()
    return [{"cluster_id": str(member.cluster_id), "record_id": member.record_id, "relationship": member.relationship_type, "score": member.similarity_score, "method": member.detection_method} for member in members]

@app.get(settings.api_v1_prefix + "/records/{record_id}/similarities")
def record_similarities(record_id: str, limit: int = 100, offset: int = 0, db: Session = Depends(get_db), user=Depends(current_user)):
    ensure_record_access(db.scalar(select(CanonicalRecord).where(CanonicalRecord.record_id == record_id)), db, user); limit = max(1, min(limit, 100)); rows = db.scalars(select(RecordSimilarity).where(or_(RecordSimilarity.record_a_id == record_id, RecordSimilarity.record_b_id == record_id)).offset(offset).limit(limit)).all()
    return [{"record_a_id": row.record_a_id, "record_b_id": row.record_b_id, "type": row.similarity_type, "score": row.similarity_score, "signals": row.signals, "decision": row.decision, "version": row.decision_version} for row in rows if visible_record(row.record_a_id, db, user) and visible_record(row.record_b_id, db, user)]

@app.get(settings.api_v1_prefix + "/duplicate-clusters/{cluster_id}/members")
def cluster_members(cluster_id: uuid.UUID, limit: int = 100, offset: int = 0, db: Session = Depends(get_db), user=Depends(current_user)):
    limit = max(1, min(limit, 100)); cluster = db.get(DuplicateCluster, cluster_id)
    if not cluster: raise HTTPException(404, "Duplicate cluster not found")
    rows = db.scalars(select(DuplicateClusterMember).where(DuplicateClusterMember.cluster_id == cluster_id).offset(offset).limit(limit)).all()
    visible = [row for row in rows if visible_record(row.record_id, db, user)]
    if not visible and user.role != Role.ADMIN: raise HTTPException(404, "Duplicate cluster not found")
    representative = cluster.representative_record_id if visible_record(cluster.representative_record_id, db, user) else visible[0].record_id
    return {"cluster_id": str(cluster.id), "representative_record_id": representative, "member_count": len(visible) if user.role != Role.ADMIN else cluster.member_count, "members": [{"record_id": row.record_id, "relationship": row.relationship_type, "score": row.similarity_score, "explanation": row.explanation} for row in visible]}


@app.post(settings.api_v1_prefix + "/sources")
def create_source(data: SourceCreate, db: Session = Depends(get_db), user=Depends(require_roles("ADMIN"))):
    try: validate_source_config(data.allowed_domains, data.config)
    except ValueError as exc: raise HTTPException(422, str(exc))
    if db.scalar(select(Source).where(Source.name == data.name)): raise HTTPException(409, "Source already exists")
    source = Source(**data.model_dump()); db.add(source); db.commit(); db.refresh(source)
    audit(db, "SOURCE_CREATED", user, None, new={"source_id": str(source.id), "name": source.name})
    return {"id": str(source.id), "name": source.name, "source_class": source.source_class, "adapter_name": source.adapter_name, "enabled": source.enabled}

@app.get(settings.api_v1_prefix + "/sources")
def list_sources(response: Response, page: Page = Depends(page_params), db: Session = Depends(get_db), user=Depends(current_user)):
    set_total(response, db.scalar(select(func.count()).select_from(Source)))
    rows = db.scalars(select(Source).order_by(Source.name, Source.id).offset(page.offset).limit(page.limit)).all()
    return [{"id": str(s.id), "name": s.name, "source_class": s.source_class, "adapter_name": s.adapter_name, "enabled": s.enabled, "rate_limit_per_minute": s.rate_limit_per_minute} for s in rows]

@app.get(settings.api_v1_prefix + "/collectors")
def collectors(user=Depends(current_user)): return {"adapters": list(ADAPTERS)}

@app.post(settings.api_v1_prefix + "/collectors/heartbeat")
def heartbeat(data: WorkerHeartbeat, db: Session = Depends(get_db), user=Depends(require_roles("ADMIN", "ANALYST"))):
    from datetime import datetime, timezone
    worker = db.scalar(select(CollectorWorker).where(CollectorWorker.worker_name == data.worker_name))
    if not worker: worker = CollectorWorker(worker_name=data.worker_name); db.add(worker)
    worker.adapter_names = data.adapter_names; worker.status = "READY"; worker.last_heartbeat_at = datetime.now(timezone.utc); db.commit()
    return {"worker_name": worker.worker_name, "status": worker.status}

@app.post(settings.api_v1_prefix + "/collection-plans")
def create_collection_plans(data: PlanCreate, db: Session = Depends(get_db), user=Depends(require_roles("ADMIN", "ANALYST"))):
    try:
        profile_id = uuid.UUID(data.profile_id)
        source_ids = [uuid.UUID(s_id) for s_id in data.source_ids]
    except ValueError:
        raise HTTPException(422, "Invalid UUID format")
    
    profile = db.get(MonitoringProfile, profile_id)
    if not profile or profile.status != "ACTIVE": raise HTTPException(404, "Active monitoring profile not found")
    find_watchlist(profile.watchlist_id, db, user)
    
    sources = [db.get(Source, s_id) for s_id in source_ids]
    if any(s is None or not s.enabled for s in sources): raise HTTPException(422, "All sources must exist and be enabled")
    allowed = set(profile.payload.get("source_classes", []))
    if any(s.source_class not in allowed for s in sources): raise HTTPException(422, "Source class is not present in the monitoring profile")
    result = []
    for source in sources:
        plan = CollectionPlan(profile_id=profile.id, source_id=source.id, created_by=user.id, policy={"adapter_name": source.adapter_name, "allowed_domains": source.allowed_domains})
        db.add(plan); db.flush(); schedule_row = schedule(db, plan.id, data.interval_seconds)
        jobs = generate(db, plan, profile.payload)
        result.append({"plan_id": str(plan.id), "source_id": str(source.id), "schedule_id": str(schedule_row.id), "jobs_created": len(jobs)})
    audit(db, "COLLECTION_PLAN_CREATED", user, None, new={"profile_id": str(profile.id), "plans": result})
    return {"profile_id": str(profile.id), "plans": result}

def _visible_plan_ids(user):
    """Plans a non-admin may see: those of their own non-archived watchlists (the rule ensure_plan_access applies)."""
    return (select(CollectionPlan.id)
            .join(MonitoringProfile, MonitoringProfile.id == CollectionPlan.profile_id)
            .join(Watchlist, Watchlist.id == MonitoringProfile.watchlist_id)
            .where(Watchlist.created_by == user.id, Watchlist.status != WatchlistStatus.ARCHIVED))

@app.get(settings.api_v1_prefix + "/collection-plans")
def list_collection_plans(db: Session = Depends(get_db), user=Depends(current_user)):
    query = select(CollectionPlan).order_by(CollectionPlan.created_at.desc())
    if user.role != Role.ADMIN: query = query.where(CollectionPlan.id.in_(_visible_plan_ids(user)))  # before LIMIT
    plans = db.scalars(query.limit(100)).all()
    return [{"id": str(p.id), "profile_id": str(p.profile_id), "source_id": str(p.source_id), "status": p.status, "policy": p.policy} for p in plans]

@app.get(settings.api_v1_prefix + "/collection-jobs")
def list_collection_jobs(db: Session = Depends(get_db), user=Depends(current_user)):
    query = select(CollectionJob).order_by(CollectionJob.created_at.desc())
    if user.role != Role.ADMIN: query = query.where(CollectionJob.plan_id.in_(_visible_plan_ids(user)))  # before LIMIT
    jobs = db.scalars(query.limit(100)).all()
    return [{"id": str(j.id), "plan_id": str(j.plan_id) if j.plan_id else None, "source_id": str(j.source_id), "query": j.query, "language": j.language, "fingerprint": j.fingerprint, "status": j.status, "attempts": j.attempts} for j in jobs]

def _job_plan(job, db):
    """The job's plan, or None for a plan-less worldwide poll (which ensure_plan_access then treats as not found)."""
    return db.get(CollectionPlan, job.plan_id) if job.plan_id else None

@app.post(settings.api_v1_prefix + "/collection-jobs/{job_id}/dispatch")
def dispatch_job(job_id: uuid.UUID, db: Session = Depends(get_db), user=Depends(require_roles("ADMIN", "ANALYST"))):
    job = db.get(CollectionJob, job_id)
    if not job: raise HTTPException(404, "Collection job not found")
    ensure_plan_access(_job_plan(job, db), db, user)
    if job.status not in {"QUEUED", "RETRY"}: raise HTTPException(409, "Job is not dispatchable")
    payload = dispatch(job); job.status = "DISPATCHED"; job.dispatched_at = now(); job.attempts += 1; db.commit()
    return {"job_id": str(job.id), "status": "DISPATCHED", "payload": payload}

@app.post(settings.api_v1_prefix + "/collection-jobs/{job_id}/celery-dispatch")
def celery_dispatch(job_id: uuid.UUID, db: Session = Depends(get_db), user=Depends(require_roles("ADMIN", "ANALYST"))):
    job = db.get(CollectionJob, job_id)
    if not job: raise HTTPException(404, "Collection job not found")
    ensure_plan_access(_job_plan(job, db), db, user)
    task = dispatch_collection_job.delay(str(job.id))
    return {"job_id": str(job.id), "task_id": task.id, "status": "QUEUED_FOR_WORKER"}

@app.post(settings.api_v1_prefix + "/sources/{source_id}/health")
def source_health(source_id: uuid.UUID, ok: bool = True, error: str | None = None, db: Session = Depends(get_db), user=Depends(require_roles("ADMIN", "ANALYST"))):
    if not db.get(Source, source_id): raise HTTPException(404, "Source not found")
    record_source_health(db, source_id, ok, error)
    return {"source_id": str(source_id), "state": "HEALTHY" if ok else "UNHEALTHY"}

@app.post(settings.api_v1_prefix + "/collection-jobs/{job_id}/collect/rss")
def collect_rss_job(job_id: uuid.UUID, db: Session = Depends(get_db), user=Depends(require_roles("ADMIN", "ANALYST"))):
    job = db.get(CollectionJob, job_id); source = db.get(Source, job.source_id) if job else None
    if not job or not source: raise HTTPException(404, "Collection job or source not found")
    ensure_plan_access(_job_plan(job, db), db, user)
    feed_url = job.payload.get("feed_url") or source.config.get("rss_url")
    if not feed_url: raise HTTPException(422, "No trusted RSS URL is configured for this source")
    if not source.allowed_domains: raise HTTPException(422, "The source has no allowed domains")
    source_id = source.id

    def failed(status, health_error, http_status, detail, headers=None):
        job.status = status; db.commit(); record_source_health(db, source_id, False, health_error)
        raise HTTPException(http_status, detail, headers=headers)

    try:
        result = collect_rss(feed_url, source.allowed_domains, get_checkpoint(db, source.id))
    except RobotsDisallowed:
        failed("FAILED", "ROBOTS_BLOCKED", 403, "The source's robots.txt disallows this feed")
    except RateLimited as exc:
        failed("RETRY", "RATE_LIMITED", 503, "The source is rate limiting; retry later", {"Retry-After": str(exc.retry_after_s)})
    except (CollectorError, ValueError) as exc:
        failed("FAILED", f"{exc.__class__.__name__}: {exc}"[:500], 502, str(exc))
    try:
        if result.get("not_modified"):
            save_checkpoint(db, source.id, result["checkpoint_after"]); job.status = "SUCCEEDED"; db.commit()
            record_source_health(db, source_id, True)
            return {"job_id": str(job.id), "status": "NOT_MODIFIED", "items_collected": 0}
        saved = preserve(db, job, source, result, object_store=ObjectStore()); save_checkpoint(db, source.id, result["checkpoint_after"])
        job.status = "SUCCEEDED"; db.commit(); record_source_health(db, source_id, True)
        return {"job_id": str(job.id), "status": "SUCCEEDED", "items_collected": len(result["entries"]), **saved}
    except EvidenceIntegrityError:
        # A stored object for these bytes is corrupted: never reuse it, fail visibly (operations.md, "Corrupted object").
        db.rollback(); job = db.get(CollectionJob, job_id); job.status = "FAILED"; db.commit()
        raise HTTPException(503, "Evidence storage integrity check failed; an operator must restore the object")


if os.getenv("TRINETRA_SPIKE", "false").lower() == "true":
    from backend.app.spike import install_spike
    install_spike(app)
