"""Bidirectional Google Sheets sync for the CRM's four-tab schema."""
import http.client
import json
import re
import secrets
import ssl
import threading
import time
from datetime import date, datetime
from pathlib import Path

from google.oauth2.service_account import Credentials
from googleapiclient.discovery import build
from sqlalchemy.orm import Session

from . import models
from .config import settings
from .security import hash_password

SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]
TABS = ["Properties", "Agents", "Bookings", "Tasks"]

DEFAULT_HEADERS = {
    "Properties": [
        "property_id", "property_name", "property_type", "owner_name", "owner_email",
        "owner_phone", "state", "region", "city", "locality", "address", "area_sqft",
        "bhk", "bedrooms", "bathrooms", "max_guests", "amenities", "nightly_rate",
        "commission_percentage", "assigned_agent_id", "property_status",
    ],
    "Agents": [
        "agent_id", "agent_name", "email", "phone", "role", "state", "region", "city",
        "reporting_manager_id", "assigned_property_count", "employment_status",
    ],
    "Bookings": [
        "booking_id", "property_id", "guest_name", "guest_email", "guest_phone",
        "check_in_date", "check_out_date", "guest_count", "booking_status",
        "booking_source", "room_revenue", "addon_charges", "discount_amount",
        "tax_amount", "total_amount", "commission_amount", "owner_payout",
        "payment_status", "booking_date",
    ],
    "Tasks": [
        "task_id", "task_title", "task_type", "property_id", "assigned_agent_id",
        "priority", "task_status", "due_date", "completed_date", "description", "notes",
    ],
}

_lock = threading.Lock()
_cached_creds = None
_cached_creds_key = None
_cached_sheet_gids: dict[str, int] = {}


def is_configured() -> bool:
    return bool(settings.google_service_account_json.strip() and settings.google_sheet_id.strip())


def _credentials():
    global _cached_creds, _cached_creds_key
    raw = settings.google_service_account_json.strip()
    if not raw:
        raise RuntimeError("GOOGLE_SERVICE_ACCOUNT_JSON is not configured")
    with _lock:
        if _cached_creds is not None and _cached_creds_key == raw:
            return _cached_creds
        p = Path(raw)
        if not p.is_file() and not p.is_absolute():
            backend_rel = Path(__file__).resolve().parent.parent / raw
            if backend_rel.is_file():
                p = backend_rel
        if p.is_file():
            info = json.loads(p.read_text(encoding="utf-8"))
        else:
            try:
                info = json.loads(raw)
            except json.JSONDecodeError as exc:
                raise RuntimeError("GOOGLE_SERVICE_ACCOUNT_JSON must be JSON content or a path to a JSON file") from exc
        _cached_creds = Credentials.from_service_account_info(info, scopes=SCOPES)
        _cached_creds_key = raw
        return _cached_creds


def _service():
    # Build a fresh httplib2 transport per call to avoid stale keep-alive sockets (WinError 10054) and thread-safety issues.
    return build("sheets", "v4", credentials=_credentials(), cache_discovery=False).spreadsheets()


def _with_sheet_retry(fn, retries: int = 2):
    last_exc = None
    for attempt in range(retries + 1):
        try:
            return fn(_service())
        except (OSError, ssl.SSLError, http.client.HTTPException, TimeoutError) as exc:
            last_exc = exc
            if attempt < retries:
                time.sleep(0.25 * (attempt + 1))
                continue
            raise
    raise last_exc


def _sheet_id() -> str:
    if not settings.google_sheet_id:
        raise RuntimeError("GOOGLE_SHEET_ID is not configured")
    return settings.google_sheet_id.strip()


def _parse_values(values: list):
    if not values:
        return [], []
    headers = [str(x).strip() for x in values[0]]
    rows = []
    for idx, row in enumerate(values[1:], start=2):
        if any(str(v).strip() for v in row):
            padded = row + [""] * max(0, len(headers) - len(row))
            rows.append((idx, dict(zip(headers, padded))))
    return headers, rows


def _read_with_headers(api, tab: str):
    result = api.values().get(spreadsheetId=_sheet_id(), range=f"'{tab}'!A:AZ").execute()
    return _parse_values(result.get("values", []))


def _batch_read_tabs(api, tabs: list[str]) -> dict[str, tuple[list[str], list]]:
    result = api.values().batchGet(
        spreadsheetId=_sheet_id(),
        ranges=[f"'{t}'!A:AZ" for t in tabs],
    ).execute()
    out = {}
    for tab, vr in zip(tabs, result.get("valueRanges", [])):
        out[tab] = _parse_values(vr.get("values", []))
    return out


def _read(api, tab: str):
    _, rows = _read_with_headers(api, tab)
    return [r for _, r in rows]


def _s(v) -> str:
    return "" if v is None else str(v).strip()


def _phone_from_sheet(v) -> str:
    s = _s(v)
    if not s or s.startswith("#"):
        return ""
    if s.startswith("'"):
        s = s[1:].strip()
    if s.startswith("="):
        # Recover if a previous USER_ENTERED write turned +91... into =91...
        recovered = "+" + s[1:].strip()
        if any(ch.isdigit() for ch in recovered):
            return recovered
        return ""
    return s


def _phone_to_sheet(v) -> str:
    s = _s(v)
    return s if s else ""


def _num(v, default=0.0) -> float:
    try:
        return float(str(v).replace(",", "").strip()) if _s(v) else float(default)
    except (TypeError, ValueError):
        return float(default)


def _int(v, default=0) -> int:
    try:
        return int(float(str(v).replace(",", "").strip())) if _s(v) else int(default)
    except (TypeError, ValueError):
        return int(default)


def _date(v):
    s = _s(v)
    if not s:
        return None
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%d/%m/%Y", "%d-%m-%Y", "%m/%d/%Y"):
        try:
            return datetime.strptime(s[:10], fmt).date()
        except ValueError:
            continue
    try:
        return date.fromisoformat(s[:10])
    except ValueError:
        return None


def next_external_id(db: Session, cls, prefix: str, width: int = 4) -> str:
    """Generate the next sequential external ID matching the sheet's prefix format."""
    existing = db.query(cls.external_id).filter(cls.external_id.isnot(None)).all()
    max_num = 0
    pattern = re.compile(rf"^{re.escape(prefix)}(\d+)$")
    for (val,) in existing:
        m = pattern.match(str(val).strip())
        if m:
            max_num = max(max_num, int(m.group(1)))
    max_row = db.query(cls.id).order_by(cls.id.desc()).first()
    candidate = max(max_num + 1, (max_row[0] + 1) if max_row else 1)
    used = {str(val).strip() for (val,) in existing}
    while f"{prefix}{candidate:0{width}d}" in used:
        candidate += 1
    return f"{prefix}{candidate:0{width}d}"


def import_from_sheet(db: Session):
    """Pull all 4 tabs in one batchGet call and reconcile adds, edits, and deletions in memory."""
    tab_data = _with_sheet_retry(lambda api: _batch_read_tabs(api, TABS))
    counts = {t: 0 for t in TABS}
    deleted = {t: 0 for t in TABS}

    # Preload existing entities to eliminate N+1 SQL queries during sync
    users_all = db.query(models.User).all()
    users_by_ext = {u.external_id: u for u in users_all if u.external_id}
    users_by_email = {u.email.lower(): u for u in users_all if u.email}

    # 1. Agents
    agent_headers, agent_rows_raw = tab_data.get("Agents", ([], []))
    seen_agents = set()
    for _, r in agent_rows_raw:
        ext, email = _s(r.get("agent_id")), _s(r.get("email")).lower()
        if not ext or not email:
            continue
        seen_agents.add(ext)
        obj = users_by_ext.get(ext) or users_by_email.get(email)
        active = _s(r.get("employment_status")).lower() not in {"inactive", "terminated"}
        if not obj:
            raw_role = _s(r.get("role")).lower()
            role = "regional_manager" if "regional" in raw_role else "agent"
            obj = models.User(
                name=_s(r.get("agent_name")) or email,
                email=email,
                phone=_phone_from_sheet(r.get("phone")) or None,
                password_hash=hash_password(secrets.token_urlsafe(32)),
                role=role,
                region=_s(r.get("region")) or None,
                active=active,
                external_id=ext,
            )
            db.add(obj)
            users_by_ext[ext] = obj
            users_by_email[email] = obj
        else:
            obj.name = _s(r.get("agent_name")) or obj.name
            obj.phone = _phone_from_sheet(r.get("phone")) or obj.phone
            obj.region = _s(r.get("region")) or obj.region
            obj.active = active
            obj.external_id = ext
            users_by_ext[ext] = obj
        counts["Agents"] += 1
    db.flush()
    agent_map = {ext: u.id for ext, u in users_by_ext.items() if u.id}

    # Preload Owners & Properties
    owners_all = db.query(models.Owner).all()
    owners_by_email = {o.email.lower(): o for o in owners_all if o.email}
    owners_by_name_phone = {(o.name, o.phone or ""): o for o in owners_all}
    owners_by_name = {o.name: o for o in owners_all}

    props_all = db.query(models.Property).all()
    props_by_ext = {p.external_id: p for p in props_all if p.external_id}

    # 2. Properties
    prop_headers, prop_rows_raw = tab_data.get("Properties", ([], []))
    seen_props = set()
    new_owners_added = False
    for _, r in prop_rows_raw:
        ext = _s(r.get("property_id"))
        if not ext:
            continue
        seen_props.add(ext)
        o_name = _s(r.get("owner_name")) or "Unknown owner"
        o_email = _s(r.get("owner_email")).lower()
        o_phone = _phone_from_sheet(r.get("owner_phone"))
        o_city = _s(r.get("city"))

        owner = owners_by_email.get(o_email) if o_email else None
        if not owner:
            owner = owners_by_name_phone.get((o_name, o_phone)) or (owners_by_name.get(o_name) if not o_phone else None)
        if not owner:
            owner = models.Owner(name=o_name, email=o_email or None, phone=o_phone or None, city=o_city or None)
            db.add(owner)
            db.flush()
            new_owners_added = True
            if o_email:
                owners_by_email[o_email] = owner
            owners_by_name_phone[(o_name, o_phone)] = owner
            owners_by_name[o_name] = owner
        else:
            owner.name = o_name or owner.name
            owner.email = o_email or owner.email
            owner.phone = o_phone or owner.phone
            owner.city = o_city or owner.city

        p = props_by_ext.get(ext)
        vals = dict(
            name=_s(r.get("property_name")) or ext,
            property_type=_s(r.get("property_type")) or "Other",
            state=_s(r.get("state")),
            region=_s(r.get("region")),
            city=_s(r.get("city")),
            address=_s(r.get("address")) or None,
            area_sqft=_int(r.get("area_sqft")) or None,
            bedrooms=_int(r.get("bedrooms"), _int(r.get("bhk"), 1)),
            bathrooms=_int(r.get("bathrooms"), 1),
            max_guests=_int(r.get("max_guests"), 2),
            amenities=_s(r.get("amenities")) or None,
            nightly_rate=_num(r.get("nightly_rate")),
            owner_id=owner.id,
            agent_id=agent_map.get(_s(r.get("assigned_agent_id"))),
            active=_s(r.get("property_status")).lower() not in {"inactive", "under maintenance"},
            external_id=ext,
        )
        if p:
            for k, v in vals.items():
                setattr(p, k, v)
        else:
            p = models.Property(**vals)
            db.add(p)
            props_by_ext[ext] = p
        counts["Properties"] += 1
    db.flush()

    # Preload Guests & Bookings
    guests_all = db.query(models.Guest).all()
    guests_by_email = {g.email.lower(): g for g in guests_all if g.email}
    guests_by_name_phone = {(g.name, g.phone or ""): g for g in guests_all}
    guests_by_name = {g.name: g for g in guests_all}

    bookings_all = db.query(models.Booking).all()
    bookings_by_ext = {b.external_id: b for b in bookings_all if b.external_id}
    bookings_by_ref = {b.reference: b for b in bookings_all if b.reference}

    # 3. Bookings
    booking_headers, booking_rows_raw = tab_data.get("Bookings", ([], []))
    seen_bookings = set()
    for _, r in booking_rows_raw:
        ext, pext = _s(r.get("booking_id")), _s(r.get("property_id"))
        if not ext or not pext:
            continue
        seen_bookings.add(ext)
        p = props_by_ext.get(pext)
        if not p:
            continue
        check_in = _date(r.get("check_in_date"))
        check_out = _date(r.get("check_out_date"))
        if not check_in or not check_out:
            continue

        g_name = _s(r.get("guest_name")) or "Guest"
        g_email = _s(r.get("guest_email")).lower()
        g_phone = _phone_from_sheet(r.get("guest_phone"))
        guest = guests_by_email.get(g_email) if g_email else None
        if not guest:
            guest = guests_by_name_phone.get((g_name, g_phone)) or (guests_by_name.get(g_name) if not g_phone else None)
        if not guest:
            guest = models.Guest(name=g_name, email=g_email or None, phone=g_phone or None)
            db.add(guest)
            db.flush()
            if g_email:
                guests_by_email[g_email] = guest
            guests_by_name_phone[(g_name, g_phone)] = guest
            guests_by_name[g_name] = guest
        else:
            guest.name = g_name or guest.name
            guest.email = g_email or guest.email
            guest.phone = g_phone or guest.phone

        b = bookings_by_ext.get(ext) or bookings_by_ref.get(ext)
        room_rev = _num(r.get("room_revenue"))
        addons = _num(r.get("addon_charges"))
        comm_pct = (
            round((_num(r.get("commission_amount")) / max(room_rev + addons, 1.0)) * 100, 2)
            if _s(r.get("commission_amount"))
            else _num(r.get("commission_percentage"), 20)
        )
        vals = dict(
            reference=ext,
            property_id=p.id,
            guest_id=guest.id,
            check_in=check_in,
            check_out=check_out,
            guests=_int(r.get("guest_count"), 1),
            room_revenue=room_rev,
            addons=addons,
            commission_pct=comm_pct,
            status=_s(r.get("booking_status")).lower() or "confirmed",
            external_id=ext,
        )
        if b:
            for k, v in vals.items():
                setattr(b, k, v)
        else:
            b = models.Booking(**vals)
            db.add(b)
            bookings_by_ext[ext] = b
        counts["Bookings"] += 1
    db.flush()

    # 4. Tasks
    tasks_all = db.query(models.Task).all()
    tasks_by_ext = {t.external_id: t for t in tasks_all if t.external_id}
    task_headers, task_rows_raw = tab_data.get("Tasks", ([], []))
    seen_tasks = set()
    for _, r in task_rows_raw:
        ext = _s(r.get("task_id"))
        if not ext:
            continue
        seen_tasks.add(ext)
        p = props_by_ext.get(_s(r.get("property_id")))
        t = tasks_by_ext.get(ext)
        notes = _s(r.get("notes"))
        desc = _s(r.get("description"))
        combined_notes = notes if not desc or desc in notes else f"{desc} {notes}".strip()
        vals = dict(
            title=_s(r.get("task_title")) or ext,
            category=_s(r.get("task_type")) or "follow-up",
            status=_s(r.get("task_status")).lower() or "open",
            priority=_s(r.get("priority")).lower() or "medium",
            property_id=p.id if p else None,
            assigned_to=agent_map.get(_s(r.get("assigned_agent_id"))),
            due_date=_date(r.get("due_date")),
            notes=combined_notes or None,
            external_id=ext,
        )
        if t:
            for k, v in vals.items():
                setattr(t, k, v)
        else:
            t = models.Task(**vals)
            db.add(t)
            tasks_by_ext[ext] = t
        counts["Tasks"] += 1
    db.flush()

    # 5. Reconcile deletions (for sheet-linked records removed from tabs that had headers)
    if task_headers:
        for t in tasks_all:
            if t.external_id and t.external_id not in seen_tasks:
                db.delete(t)
                deleted["Tasks"] += 1

    if booking_headers:
        for b in bookings_all:
            if b.external_id and b.external_id not in seen_bookings:
                db.delete(b)
                deleted["Bookings"] += 1
    db.flush()

    if prop_headers:
        removed_prop_ids = {p.id for p in props_all if p.external_id and p.external_id not in seen_props}
        if removed_prop_ids:
            for dep_b in db.query(models.Booking).filter(models.Booking.property_id.in_(removed_prop_ids)).all():
                db.delete(dep_b)
                deleted["Bookings"] += 1
            for dep_t in db.query(models.Task).filter(models.Task.property_id.in_(removed_prop_ids)).all():
                dep_t.property_id = None
            for p in props_all:
                if p.id in removed_prop_ids:
                    db.delete(p)
                    deleted["Properties"] += 1
    db.flush()

    if agent_headers:
        removed_user_ids = {
            u.id for u in users_all if u.external_id and u.role != "admin" and u.external_id not in seen_agents
        }
        if removed_user_ids:
            for p in db.query(models.Property).filter(models.Property.agent_id.in_(removed_user_ids)).all():
                p.agent_id = None
            for t in db.query(models.Task).filter(models.Task.assigned_to.in_(removed_user_ids)).all():
                t.assigned_to = None
            for u in users_all:
                if u.id in removed_user_ids:
                    db.delete(u)
                    deleted["Agents"] += 1

    db.commit()
    return {**counts, "deleted": deleted}


def _property_row_dict(p: models.Property) -> dict:
    o = p.owner
    a = p.agent
    return {
        "property_id": p.external_id or f"PR{p.id:04d}",
        "property_name": p.name,
        "property_type": p.property_type,
        "owner_name": o.name if o else "",
        "owner_email": o.email or "" if o else "",
        "owner_phone": _phone_to_sheet(o.phone) if o else "",
        "state": p.state,
        "region": p.region,
        "city": p.city,
        "address": p.address or "",
        "area_sqft": p.area_sqft if p.area_sqft is not None else "",
        "bhk": f"{p.bedrooms}BHK",
        "bedrooms": p.bedrooms,
        "bathrooms": p.bathrooms,
        "max_guests": p.max_guests,
        "amenities": p.amenities or "",
        "nightly_rate": p.nightly_rate,
        "assigned_agent_id": (a.external_id or a.email) if a else "",
        "property_status": "Active" if p.active else "Inactive",
    }


def _booking_row_dict(b: models.Booking) -> dict:
    p = b.property
    g = b.guest
    gross = b.room_revenue + b.addons
    commission = gross * b.commission_pct / 100
    return {
        "booking_id": b.external_id or b.reference,
        "property_id": (p.external_id or f"PR{p.id:04d}") if p else "",
        "guest_name": g.name if g else "",
        "guest_email": g.email or "" if g else "",
        "guest_phone": _phone_to_sheet(g.phone) if g else "",
        "check_in_date": b.check_in.isoformat(),
        "check_out_date": b.check_out.isoformat(),
        "guest_count": b.guests,
        "booking_status": b.status.capitalize() if b.status else "Confirmed",
        "room_revenue": b.room_revenue,
        "addon_charges": b.addons,
        "total_amount": round(gross, 2),
        "commission_amount": round(commission, 2),
        "owner_payout": round(gross - commission, 2),
    }


def _task_row_dict(db: Session, t: models.Task) -> dict:
    p = db.get(models.Property, t.property_id) if t.property_id else None
    u = db.get(models.User, t.assigned_to) if t.assigned_to else None
    return {
        "task_id": t.external_id or f"TS{t.id:04d}",
        "task_title": t.title,
        "task_type": t.category,
        "property_id": (p.external_id or f"PR{p.id:04d}") if p else "",
        "assigned_agent_id": (u.external_id or u.email) if u else "",
        "priority": t.priority.capitalize() if t.priority else "Medium",
        "task_status": t.status.title() if t.status else "Open",
        "due_date": t.due_date.isoformat() if t.due_date else "",
        "notes": t.notes or "",
    }


def _agent_row_dict(db: Session, u: models.User) -> dict:
    prop_count = db.query(models.Property).filter(models.Property.agent_id == u.id).count()
    return {
        "agent_id": u.external_id or f"AG{u.id:03d}",
        "agent_name": u.name,
        "email": u.email,
        "phone": _phone_to_sheet(u.phone),
        "role": "Regional Manager" if u.role == "regional_manager" else "Agent",
        "region": u.region or "",
        "assigned_property_count": prop_count,
        "employment_status": "Active" if u.active else "Inactive",
    }


def _get_tab_gid(api, tab: str):
    if tab in _cached_sheet_gids:
        return _cached_sheet_gids[tab]
    meta = api.get(spreadsheetId=_sheet_id(), fields="sheets.properties(sheetId,title)").execute()
    for s in meta.get("sheets", []):
        props = s.get("properties", {})
        if props.get("title") and props.get("sheetId") is not None:
            _cached_sheet_gids[props["title"]] = props["sheetId"]
    return _cached_sheet_gids.get(tab)


def _upsert_sheet_row(api, tab: str, id_col: str, row_id: str, updates: dict):
    spreadsheet_id = _sheet_id()
    headers, rows = _read_with_headers(api, tab)
    if not headers:
        headers = DEFAULT_HEADERS[tab]
        api.values().update(
            spreadsheetId=spreadsheet_id,
            range=f"'{tab}'!A1",
            valueInputOption="RAW",
            body={"values": [headers]},
        ).execute()

    target_row_num = None
    existing_dict = {}
    for row_num, r in rows:
        if _s(r.get(id_col)) == _s(row_id):
            target_row_num = row_num
            existing_dict = r
            break

    merged = {**existing_dict, **updates}
    ordered = [merged.get(h, "") for h in headers]

    if target_row_num is not None:
        api.values().update(
            spreadsheetId=spreadsheet_id,
            range=f"'{tab}'!A{target_row_num}",
            valueInputOption="RAW",
            body={"values": [ordered]},
        ).execute()
    else:
        api.values().append(
            spreadsheetId=spreadsheet_id,
            range=f"'{tab}'!A1",
            valueInputOption="RAW",
            insertDataOption="INSERT_ROWS",
            body={"values": [ordered]},
        ).execute()


def _delete_sheet_rows(api, tab: str, id_col: str, row_ids: list[str]) -> int:
    targets = {_s(x) for x in row_ids if _s(x)}
    if not targets:
        return 0
    spreadsheet_id = _sheet_id()
    sheet_gid = _get_tab_gid(api, tab)
    if sheet_gid is None:
        return 0

    # Read only column A (ID column) for fast row matching when ID is in column A, else fallback
    res = api.values().get(spreadsheetId=spreadsheet_id, range=f"'{tab}'!A:A").execute()
    col_vals = res.get("values", [])
    if col_vals and _s(col_vals[0][0] if col_vals[0] else "") == id_col:
        zero_indices = sorted(
            [idx for idx, row in enumerate(col_vals[1:], start=1) if row and _s(row[0]) in targets],
            reverse=True,
        )
    else:
        _, rows = _read_with_headers(api, tab)
        zero_indices = sorted(
            [row_num - 1 for row_num, r in rows if _s(r.get(id_col)) in targets],
            reverse=True,
        )
    if not zero_indices:
        return 0

    requests = [
        {
            "deleteDimension": {
                "range": {
                    "sheetId": sheet_gid,
                    "dimension": "ROWS",
                    "startIndex": idx,
                    "endIndex": idx + 1,
                }
            }
        }
        for idx in zero_indices
    ]
    api.batchUpdate(spreadsheetId=spreadsheet_id, body={"requests": requests}).execute()
    return len(zero_indices)


def sync_property_to_sheet(db: Session, prop: models.Property):
    if not is_configured():
        return False
    row_dict = _property_row_dict(prop)
    row_id = prop.external_id or f"PR{prop.id:04d}"
    _with_sheet_retry(lambda api: _upsert_sheet_row(api, "Properties", "property_id", row_id, row_dict))
    return True


def delete_property_from_sheet(
    prop_external_id: str,
    deleted_booking_ids: list[str] | None = None,
    updated_tasks: list[models.Task] | None = None,
    db: Session | None = None,
):
    if not is_configured():
        return False
    task_updates = [
        (t.external_id or f"TS{t.id:04d}", _task_row_dict(db, t))
        for t in (updated_tasks or [])
    ] if db is not None else []

    def _op(api):
        if deleted_booking_ids:
            _delete_sheet_rows(api, "Bookings", "booking_id", deleted_booking_ids)
        for tid, tdict in task_updates:
            _upsert_sheet_row(api, "Tasks", "task_id", tid, tdict)
        if prop_external_id:
            _delete_sheet_rows(api, "Properties", "property_id", [prop_external_id])

    _with_sheet_retry(_op)
    return True


def sync_booking_to_sheet(db: Session, booking: models.Booking):
    if not is_configured():
        return False
    row_dict = _booking_row_dict(booking)
    row_id = booking.external_id or booking.reference
    _with_sheet_retry(lambda api: _upsert_sheet_row(api, "Bookings", "booking_id", row_id, row_dict))
    return True


def delete_booking_from_sheet(booking_external_id: str):
    if not is_configured() or not booking_external_id:
        return False
    _with_sheet_retry(lambda api: _delete_sheet_rows(api, "Bookings", "booking_id", [booking_external_id]))
    return True


def sync_task_to_sheet(db: Session, task: models.Task):
    if not is_configured():
        return False
    row_dict = _task_row_dict(db, task)
    row_id = task.external_id or f"TS{task.id:04d}"
    _with_sheet_retry(lambda api: _upsert_sheet_row(api, "Tasks", "task_id", row_id, row_dict))
    return True


def delete_task_from_sheet(task_external_id: str):
    if not is_configured() or not task_external_id:
        return False
    _with_sheet_retry(lambda api: _delete_sheet_rows(api, "Tasks", "task_id", [task_external_id]))
    return True


def sync_owner_properties_to_sheet(db: Session, owner: models.Owner):
    if not is_configured():
        return False
    props = db.query(models.Property).filter(models.Property.owner_id == owner.id).all()
    if not props:
        return True
    rows = [(p.external_id or f"PR{p.id:04d}", _property_row_dict(p)) for p in props]

    def _op(api):
        for rid, rdict in rows:
            _upsert_sheet_row(api, "Properties", "property_id", rid, rdict)

    _with_sheet_retry(_op)
    return True


def sync_guest_bookings_to_sheet(db: Session, guest: models.Guest):
    if not is_configured():
        return False
    bookings = db.query(models.Booking).filter(models.Booking.guest_id == guest.id).all()
    if not bookings:
        return True
    rows = [(b.external_id or b.reference, _booking_row_dict(b)) for b in bookings]

    def _op(api):
        for rid, rdict in rows:
            _upsert_sheet_row(api, "Bookings", "booking_id", rid, rdict)

    _with_sheet_retry(_op)
    return True


def sync_agent_to_sheet(db: Session, u: models.User):
    if not is_configured() or u.role == "admin":
        return False
    row_dict = _agent_row_dict(db, u)
    row_id = u.external_id or f"AG{u.id:03d}"
    _with_sheet_retry(lambda api: _upsert_sheet_row(api, "Agents", "agent_id", row_id, row_dict))
    return True


def delete_agent_from_sheet(
    agent_external_id: str,
    updated_props: list[models.Property] | None = None,
    updated_tasks: list[models.Task] | None = None,
    db: Session | None = None,
):
    if not is_configured():
        return False
    prop_updates = [(p.external_id or f"PR{p.id:04d}", _property_row_dict(p)) for p in (updated_props or [])]
    task_updates = [
        (t.external_id or f"TS{t.id:04d}", _task_row_dict(db, t))
        for t in (updated_tasks or [])
    ] if db is not None else []

    def _op(api):
        for pid, pdict in prop_updates:
            _upsert_sheet_row(api, "Properties", "property_id", pid, pdict)
        for tid, tdict in task_updates:
            _upsert_sheet_row(api, "Tasks", "task_id", tid, tdict)
        if agent_external_id:
            _delete_sheet_rows(api, "Agents", "agent_id", [agent_external_id])

    _with_sheet_retry(_op)
    return True


def export_to_sheet(db: Session):
    """Export all CRM records to Google Sheets while preserving extra sheet-only columns."""
    spreadsheet_id = _sheet_id()

    tab_data = _with_sheet_retry(lambda api: _batch_read_tabs(api, TABS))
    existing_by_tab = {}
    id_cols = {"Properties": "property_id", "Agents": "agent_id", "Bookings": "booking_id", "Tasks": "task_id"}
    headers_by_tab = {}
    for tab in TABS:
        hdrs, rows = tab_data.get(tab, ([], []))
        headers_by_tab[tab] = hdrs or DEFAULT_HEADERS[tab]
        existing_by_tab[tab] = {_s(r.get(id_cols[tab])): r for _, r in rows if _s(r.get(id_cols[tab]))}

    datasets = {tab: [] for tab in TABS}

    for p in db.query(models.Property).all():
        row_id = p.external_id or f"PR{p.id:04d}"
        merged = {**existing_by_tab["Properties"].get(row_id, {}), **_property_row_dict(p)}
        datasets["Properties"].append([merged.get(h, "") for h in headers_by_tab["Properties"]])

    prop_counts = {}
    for (aid,) in db.query(models.Property.agent_id).filter(models.Property.agent_id.isnot(None)).all():
        prop_counts[aid] = prop_counts.get(aid, 0) + 1

    for u in db.query(models.User).all():
        if u.role == "admin":
            continue
        row_id = u.external_id or f"AG{u.id:03d}"
        updates = {
            "agent_id": row_id,
            "agent_name": u.name,
            "email": u.email,
            "phone": _phone_to_sheet(u.phone),
            "role": u.role.replace("_", " ").title() if u.role == "regional_manager" else existing_by_tab["Agents"].get(row_id, {}).get("role", "Agent"),
            "region": u.region or "",
            "assigned_property_count": prop_counts.get(u.id, 0),
            "employment_status": "Active" if u.active else "Inactive",
        }
        merged = {**existing_by_tab["Agents"].get(row_id, {}), **updates}
        datasets["Agents"].append([merged.get(h, "") for h in headers_by_tab["Agents"]])

    for b in db.query(models.Booking).all():
        row_id = b.external_id or b.reference
        merged = {**existing_by_tab["Bookings"].get(row_id, {}), **_booking_row_dict(b)}
        datasets["Bookings"].append([merged.get(h, "") for h in headers_by_tab["Bookings"]])

    for t in db.query(models.Task).all():
        row_id = t.external_id or f"TS{t.id:04d}"
        merged = {**existing_by_tab["Tasks"].get(row_id, {}), **_task_row_dict(db, t)}
        datasets["Tasks"].append([merged.get(h, "") for h in headers_by_tab["Tasks"]])

    body = [
        {"range": f"'{tab}'!A1", "values": [headers_by_tab[tab]] + datasets[tab]}
        for tab in TABS
    ]
    def _write_all(api):
        api.values().batchClear(spreadsheetId=spreadsheet_id, body={"ranges": [f"'{t}'!A:AZ" for t in TABS]}).execute()
        api.values().batchUpdate(spreadsheetId=spreadsheet_id, body={"valueInputOption": "RAW", "data": body}).execute()

    _with_sheet_retry(_write_all)
    return {t: len(datasets[t]) for t in TABS}
