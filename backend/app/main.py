from datetime import date, datetime, timezone
from collections import defaultdict
from typing import Optional

from fastapi import Body, Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import func, inspect, or_, text
from sqlalchemy.orm import Session, joinedload

from . import google_sheets, models, schemas
from .config import settings
from .db import Base, SessionLocal, engine, get_db
from .security import create_token, current_user, hash_password, require_roles, verify_password

Base.metadata.create_all(bind=engine)


def ensure_schema_columns():
    """Lightweight additive migration for existing local SQLite MVP databases."""
    additions = [
        ("users", "external_id", "VARCHAR(100)"),
        ("users", "phone", "VARCHAR(40)"),
        ("owners", "external_id", "VARCHAR(100)"),
        ("properties", "external_id", "VARCHAR(100)"),
        ("guests", "external_id", "VARCHAR(100)"),
        ("bookings", "external_id", "VARCHAR(100)"),
        ("tasks", "external_id", "VARCHAR(100)"),
    ]
    with engine.begin() as conn:
        insp = inspect(engine)
        col_cache = {}
        for table, column, col_type in additions:
            if table not in col_cache:
                col_cache[table] = {c["name"] for c in insp.get_columns(table)}
            if column not in col_cache[table]:
                conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {col_type}"))


ensure_schema_columns()

app = FastAPI(title="CRM API", version="1.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:5174",
        "http://127.0.0.1:5174",
        "https://central-account-management-crm-1.onrender.com",
    ],
    allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _ensure_bootstrap_user(db: Session, email: str, password: str, name: str, role: str, region: Optional[str] = None):
    email_clean = (email or "").strip().lower()
    if not email_clean or not password:
        return
    u = db.query(models.User).filter(func.lower(models.User.email) == email_clean).first()
    if not u:
        if role == "admin" and db.query(models.User).filter_by(role="admin").first():
            return
        db.add(
            models.User(
                name=name,
                email=email_clean,
                password_hash=hash_password(password),
                role=role,
                region=region,
                active=True,
            )
        )
    else:
        u.role = role
        if region is not None:
            u.region = region
        u.active = True
        if not verify_password(password, u.password_hash):
            u.password_hash = hash_password(password)


def seed_bootstrap_users():
    db = SessionLocal()
    try:
        _ensure_bootstrap_user(
            db,
            settings.bootstrap_admin_email,
            settings.bootstrap_admin_password,
            "CRM Administrator",
            "admin",
            None,
        )
        _ensure_bootstrap_user(
            db,
            settings.bootstrap_manager_email,
            settings.bootstrap_manager_password,
            "Regional Manager",
            "regional_manager",
            settings.bootstrap_manager_region or "West",
        )
        _ensure_bootstrap_user(
            db,
            settings.bootstrap_agent_email,
            settings.bootstrap_agent_password,
            "CRM Agent",
            "agent",
            settings.bootstrap_agent_region or "West",
        )
        db.commit()
    finally:
        db.close()


seed_bootstrap_users()


def scoped_properties(db: Session, user: models.User):
    return db.query(models.Property)


def scoped_tasks(db: Session, user: models.User):
    return db.query(models.Task)


def scoped_guests(db: Session, user: models.User, prop_ids: Optional[list[int]] = None):
    return db.query(models.Guest).order_by(models.Guest.id.desc()).limit(500).all()


def _serialize_user(u: models.User, prop_counts: Optional[dict[int, int]] = None) -> dict:
    return {
        "id": u.id,
        "external_id": u.external_id,
        "name": u.name,
        "email": u.email,
        "phone": u.phone,
        "role": u.role,
        "region": u.region,
        "active": u.active,
        "assigned_properties_count": (prop_counts or {}).get(u.id, 0),
    }


def _run_sheet_sync(fn, *args, **kwargs) -> tuple[bool, Optional[str]]:
    if not google_sheets.is_configured():
        return False, None
    try:
        fn(*args, **kwargs)
        return True, None
    except Exception as exc:
        return False, str(exc)


def _serialize_property(p: models.Property) -> dict:
    return {
        "id": p.id,
        "external_id": p.external_id,
        "name": p.name,
        "type": p.property_type,
        "property_type": p.property_type,
        "state": p.state,
        "region": p.region,
        "city": p.city,
        "address": p.address,
        "area_sqft": p.area_sqft,
        "bedrooms": p.bedrooms,
        "bathrooms": p.bathrooms,
        "max_guests": p.max_guests,
        "amenities": p.amenities,
        "nightly_rate": p.nightly_rate,
        "owner_id": p.owner_id,
        "owner": p.owner.name if p.owner else None,
        "owner_email": p.owner.email if p.owner else None,
        "owner_phone": p.owner.phone if p.owner else None,
        "agent_id": p.agent_id,
        "agent": p.agent.name if p.agent else None,
        "active": p.active,
    }


def _serialize_booking(b: models.Booking) -> dict:
    gross = b.room_revenue + b.addons
    return {
        "id": b.id,
        "external_id": b.external_id,
        "reference": b.reference,
        "property_id": b.property_id,
        "property": b.property.name if b.property else None,
        "guest_id": b.guest_id,
        "guest": b.guest.name if b.guest else None,
        "check_in": str(b.check_in),
        "check_out": str(b.check_out),
        "guests": b.guests,
        "room_revenue": b.room_revenue,
        "addons": b.addons,
        "commission_pct": b.commission_pct,
        "owner_payout": round(gross * (1 - b.commission_pct / 100), 2),
        "status": b.status,
    }


def _serialize_task(db: Session, t: models.Task) -> dict:
    prop = db.get(models.Property, t.property_id) if t.property_id else None
    assignee = db.get(models.User, t.assigned_to) if t.assigned_to else None
    return {
        "id": t.id,
        "external_id": t.external_id,
        "title": t.title,
        "category": t.category,
        "status": t.status,
        "priority": t.priority,
        "property_id": t.property_id,
        "property": prop.name if prop else None,
        "assigned_to": t.assigned_to,
        "assignee": assignee.name if assignee else None,
        "due_date": str(t.due_date) if t.due_date else None,
        "notes": t.notes,
    }


@app.get("/api/health")
def health():
    return {"status": "ok", "app": "CRM"}


@app.post("/api/auth/login")
def login(form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    user = db.query(models.User).filter(func.lower(models.User.email) == form.username.lower()).first()
    if not user or not verify_password(form.password, user.password_hash):
        raise HTTPException(401, "Incorrect email or password")
    if not user.active:
        raise HTTPException(403, "User account is inactive")
    return {
        "access_token": create_token(user),
        "token_type": "bearer",
        "user": {"id": user.id, "name": user.name, "email": user.email, "role": user.role, "region": user.region},
    }


@app.get("/api/auth/me")
def me(user=Depends(current_user)):
    return {
        "id": user.id,
        "name": user.name,
        "email": user.email,
        "role": user.role,
        "region": user.region,
        "google_sheets_configured": google_sheets.is_configured(),
        "openai_configured": bool(settings.openai_api_key),
        "openai_model": settings.openai_model,
    }


@app.get("/api/dashboard")
def dashboard(db: Session = Depends(get_db), user=Depends(current_user)):
    pq = scoped_properties(db, user)
    props = pq.all()
    property_ids = [p.id for p in props]
    bq = (
        db.query(models.Booking).filter(models.Booking.property_id.in_(property_ids))
        if property_ids
        else db.query(models.Booking).filter(False)
    )
    bookings = bq.filter(models.Booking.status != "cancelled").all()
    revenue = sum(b.room_revenue + b.addons for b in bookings)
    owner_payout = sum((b.room_revenue + b.addons) * (1 - b.commission_pct / 100) for b in bookings)
    open_tasks = scoped_tasks(db, user).filter(func.lower(models.Task.status) == "open").count()
    return {
        "properties": len(props),
        "bookings": len(bookings),
        "gross_revenue": round(revenue, 2),
        "owner_payout": round(owner_payout, 2),
        "open_tasks": open_tasks,
        "google_sheets_configured": google_sheets.is_configured(),
    }


@app.get("/api/bootstrap")
def bootstrap(db: Session = Depends(get_db), user=Depends(current_user)):
    """Load initial workspace state in a single eager-loaded request."""
    props = (
        scoped_properties(db, user)
        .options(joinedload(models.Property.owner), joinedload(models.Property.agent))
        .order_by(models.Property.id.desc())
        .all()
    )
    prop_ids = [p.id for p in props]

    bookings = (
        db.query(models.Booking)
        .options(joinedload(models.Booking.property), joinedload(models.Booking.guest))
        .filter(models.Booking.property_id.in_(prop_ids))
        .order_by(models.Booking.check_in.desc())
        .all()
        if prop_ids
        else []
    )
    non_cancelled = [b for b in bookings if (b.status or "").lower() != "cancelled"]
    revenue = sum(b.room_revenue + b.addons for b in non_cancelled)
    owner_payout = sum((b.room_revenue + b.addons) * (1 - b.commission_pct / 100) for b in non_cancelled)

    tasks = scoped_tasks(db, user).order_by(models.Task.id.desc()).all()
    open_tasks = sum(1 for t in tasks if (t.status or "").lower() == "open")

    prop_name_map = {p.id: p.name for p in props}
    missing_prop_ids = {t.property_id for t in tasks if t.property_id and t.property_id not in prop_name_map}
    if missing_prop_ids:
        for p in db.query(models.Property.id, models.Property.name).filter(models.Property.id.in_(missing_prop_ids)).all():
            prop_name_map[p.id] = p.name

    user_rows = db.query(models.User).all()
    user_name_map = {u.id: u.name for u in user_rows}

    owners_rows = db.query(models.Owner).order_by(models.Owner.id.desc()).all()
    owner_prop_counts = defaultdict(int)
    for (oid,) in db.query(models.Property.owner_id).all():
        owner_prop_counts[oid] += 1

    guests_rows = scoped_guests(db, user, prop_ids)

    user_prop_counts = defaultdict(int)
    for (aid,) in db.query(models.Property.agent_id).filter(models.Property.agent_id.isnot(None)).all():
        user_prop_counts[aid] += 1

    users_payload = []
    if user.role == "admin":
        users_payload = [_serialize_user(u, user_prop_counts) for u in user_rows]
    elif user.role == "regional_manager":
        users_payload = [
            _serialize_user(u, user_prop_counts)
            for u in user_rows
            if u.role == "agent" and u.region == user.region
        ]

    return {
        "user": me(user),
        "dashboard": {
            "properties": len(props),
            "bookings": len(non_cancelled),
            "gross_revenue": round(revenue, 2),
            "owner_payout": round(owner_payout, 2),
            "open_tasks": open_tasks,
            "google_sheets_configured": google_sheets.is_configured(),
        },
        "properties": [_serialize_property(p) for p in props],
        "owners": [
            {
                "id": o.id,
                "external_id": o.external_id,
                "name": o.name,
                "email": o.email,
                "phone": o.phone,
                "city": o.city,
                "payout_terms": o.payout_terms,
                "properties_count": owner_prop_counts[o.id],
            }
            for o in owners_rows
        ],
        "guests": [
            {"id": g.id, "external_id": g.external_id, "name": g.name, "email": g.email, "phone": g.phone}
            for g in guests_rows
        ],
        "bookings": [_serialize_booking(b) for b in bookings],
        "tasks": [
            {
                "id": t.id,
                "external_id": t.external_id,
                "title": t.title,
                "category": t.category,
                "status": t.status,
                "priority": t.priority,
                "property_id": t.property_id,
                "property": prop_name_map.get(t.property_id) if t.property_id else None,
                "assigned_to": t.assigned_to,
                "assignee": user_name_map.get(t.assigned_to) if t.assigned_to else None,
                "due_date": str(t.due_date) if t.due_date else None,
                "notes": t.notes,
            }
            for t in tasks
        ],
        "users": users_payload,
    }


@app.post("/api/refresh")
def refresh_from_sheet(db: Session = Depends(get_db), user=Depends(require_roles("admin", "regional_manager"))):
    """Pull latest adds, updates, and deletions from Google Sheets into the CRM DB."""
    if not google_sheets.is_configured():
        return {
            "synced": False,
            "message": "Google Sheets not configured; reloaded local database.",
            "bootstrap": bootstrap(db, user),
        }
    try:
        counts = google_sheets.import_from_sheet(db)
        return {
            "synced": True,
            "counts": counts,
            "message": "Synced latest changes from Google Sheets.",
            "bootstrap": bootstrap(db, user),
        }
    except Exception as exc:
        db.rollback()
        raise HTTPException(502, f"Google Sheets refresh failed: {str(exc)}")


# -------------------- PROPERTIES --------------------

@app.get("/api/properties")
def list_properties(db: Session = Depends(get_db), user=Depends(current_user)):
    rows = (
        scoped_properties(db, user)
        .options(joinedload(models.Property.owner), joinedload(models.Property.agent))
        .order_by(models.Property.id.desc())
        .all()
    )
    return [_serialize_property(p) for p in rows]


def _resolve_owner_id(db: Session, data: schemas.PropertyIn) -> int:
    if data.owner_name:
        name_clean = data.owner_name.strip()
        q = db.query(models.Owner).filter(func.lower(models.Owner.name) == name_clean.lower())
        owner = None
        if data.owner_email:
            owner = q.filter(func.lower(models.Owner.email) == data.owner_email.lower()).first()
        if not owner and data.owner_phone:
            owner = q.filter(models.Owner.phone == data.owner_phone.strip()).first()
        if not owner:
            owner = q.first()
        if not owner:
            owner = models.Owner(
                name=name_clean,
                email=str(data.owner_email) if data.owner_email else None,
                phone=data.owner_phone.strip() if data.owner_phone else None,
                city=data.city,
            )
            db.add(owner)
            db.flush()
        else:
            if data.owner_email:
                owner.email = str(data.owner_email)
            if data.owner_phone:
                owner.phone = data.owner_phone.strip()
        return owner.id
    if data.owner_id is not None:
        if not db.get(models.Owner, data.owner_id):
            raise HTTPException(404, "Owner not found")
        return data.owner_id
    raise HTTPException(400, "Owner name or owner_id is required")


@app.post("/api/properties")
def add_property(
    data: schemas.PropertyIn,
    db: Session = Depends(get_db),
    user=Depends(require_roles("admin")),
):
    if data.agent_id is not None and not db.get(models.User, data.agent_id):
        raise HTTPException(404, "Agent not found")
    owner_id = _resolve_owner_id(db, data)
    payload = data.model_dump(exclude={"owner_name", "owner_email", "owner_phone", "owner_id"})
    ext_id = google_sheets.next_external_id(db, models.Property, "PR", width=4)
    p = models.Property(**payload, owner_id=owner_id, external_id=ext_id)
    db.add(p)
    db.commit()
    db.refresh(p)
    synced, sync_err = _run_sheet_sync(google_sheets.sync_property_to_sheet, db, p)
    return {**_serialize_property(p), "sheet_synced": synced, "sheet_error": sync_err}


@app.put("/api/properties/{prop_id}")
def update_property(
    prop_id: int,
    data: schemas.PropertyIn,
    db: Session = Depends(get_db),
    user=Depends(require_roles("admin")),
):
    p = db.get(models.Property, prop_id)
    if not p:
        raise HTTPException(404, "Property not found")
    if data.agent_id is not None and not db.get(models.User, data.agent_id):
        raise HTTPException(404, "Agent not found")
    owner_id = _resolve_owner_id(db, data)
    payload = data.model_dump(exclude={"owner_name", "owner_email", "owner_phone", "owner_id"})
    for k, v in payload.items():
        setattr(p, k, v)
    p.owner_id = owner_id
    if not p.external_id:
        p.external_id = google_sheets.next_external_id(db, models.Property, "PR", width=4)
    db.commit()
    db.refresh(p)
    synced, sync_err = _run_sheet_sync(google_sheets.sync_property_to_sheet, db, p)
    return {**_serialize_property(p), "sheet_synced": synced, "sheet_error": sync_err}


@app.patch("/api/properties/{prop_id}/agent")
def assign_property_agent(
    prop_id: int,
    data: schemas.PropertyAgentAssignIn,
    db: Session = Depends(get_db),
    user=Depends(require_roles("admin", "regional_manager")),
):
    """Allow Admin or Regional Manager (for regional properties) to change only the assigned agent."""
    p = db.get(models.Property, prop_id)
    if not p:
        raise HTTPException(404, "Property not found")
    if user.role == "regional_manager" and user.region and p.region != user.region:
        raise HTTPException(403, "Regional manager can only change agent for properties in their region")
    if data.agent_id is not None:
        agent = db.get(models.User, data.agent_id)
        if not agent or agent.role == "admin":
            raise HTTPException(404, "Agent not found")
        if user.role == "regional_manager" and (agent.role != "agent" or agent.region != user.region):
            raise HTTPException(403, "Regional manager can only assign agents in their region")
    p.agent_id = data.agent_id
    if not p.external_id:
        p.external_id = google_sheets.next_external_id(db, models.Property, "PR", width=4)
    db.commit()
    db.refresh(p)
    synced, sync_err = _run_sheet_sync(google_sheets.sync_property_to_sheet, db, p)
    return {**_serialize_property(p), "sheet_synced": synced, "sheet_error": sync_err}


@app.delete("/api/properties/{prop_id}")
def delete_property(
    prop_id: int,
    db: Session = Depends(get_db),
    user=Depends(require_roles("admin")),
):
    p = db.get(models.Property, prop_id)
    if not p:
        raise HTTPException(404, "Property not found")
    prop_ext = p.external_id or f"PR{p.id:04d}"
    dep_bookings = db.query(models.Booking).filter(models.Booking.property_id == p.id).all()
    deleted_booking_ids = [b.external_id or b.reference for b in dep_bookings]
    for b in dep_bookings:
        db.delete(b)
    dep_tasks = db.query(models.Task).filter(models.Task.property_id == p.id).all()
    for t in dep_tasks:
        t.property_id = None
    db.delete(p)
    db.commit()
    synced, sync_err = _run_sheet_sync(
        google_sheets.delete_property_from_sheet,
        prop_ext,
        deleted_booking_ids=deleted_booking_ids,
        updated_tasks=dep_tasks,
        db=db,
    )
    return {"deleted": True, "id": prop_id, "sheet_synced": synced, "sheet_error": sync_err}


# -------------------- OWNERS --------------------

@app.get("/api/owners")
def list_owners(db: Session = Depends(get_db), user=Depends(current_user)):
    rows = db.query(models.Owner).order_by(models.Owner.id.desc()).all()
    counts = defaultdict(int)
    for p in db.query(models.Property).all():
        counts[p.owner_id] += 1
    return [
        {
            "id": o.id,
            "external_id": o.external_id,
            "name": o.name,
            "email": o.email,
            "phone": o.phone,
            "city": o.city,
            "payout_terms": o.payout_terms,
            "properties_count": counts[o.id],
        }
        for o in rows
    ]


@app.post("/api/owners")
def add_owner(
    data: schemas.OwnerIn,
    db: Session = Depends(get_db),
    user=Depends(require_roles("admin")),
):
    o = models.Owner(**data.model_dump())
    db.add(o)
    db.commit()
    db.refresh(o)
    return {"id": o.id, "name": o.name, "email": o.email, "phone": o.phone, "city": o.city, "sheet_synced": True}


@app.put("/api/owners/{owner_id}")
def update_owner(
    owner_id: int,
    data: schemas.OwnerIn,
    db: Session = Depends(get_db),
    user=Depends(require_roles("admin")),
):
    o = db.get(models.Owner, owner_id)
    if not o:
        raise HTTPException(404, "Owner not found")
    for k, v in data.model_dump().items():
        setattr(o, k, v)
    db.commit()
    db.refresh(o)
    synced, sync_err = _run_sheet_sync(google_sheets.sync_owner_properties_to_sheet, db, o)
    return {"id": o.id, "name": o.name, "sheet_synced": synced, "sheet_error": sync_err}


@app.delete("/api/owners/{owner_id}")
def delete_owner(
    owner_id: int,
    db: Session = Depends(get_db),
    user=Depends(require_roles("admin")),
):
    o = db.get(models.Owner, owner_id)
    if not o:
        raise HTTPException(404, "Owner not found")
    if db.query(models.Property).filter(models.Property.owner_id == owner_id).first():
        raise HTTPException(409, "Cannot delete owner with active properties; reassign or delete properties first.")
    db.delete(o)
    db.commit()
    return {"deleted": True, "id": owner_id}


# -------------------- GUESTS --------------------

@app.get("/api/guests")
def list_guests(db: Session = Depends(get_db), user=Depends(current_user)):
    return [
        {"id": g.id, "external_id": g.external_id, "name": g.name, "email": g.email, "phone": g.phone}
        for g in scoped_guests(db, user)
    ]


@app.post("/api/guests")
def add_guest(data: schemas.GuestIn, db: Session = Depends(get_db), user=Depends(require_roles("admin"))):
    g = models.Guest(**data.model_dump())
    db.add(g)
    db.commit()
    db.refresh(g)
    return {"id": g.id, "name": g.name, "email": g.email, "phone": g.phone}


@app.put("/api/guests/{guest_id}")
def update_guest(
    guest_id: int,
    data: schemas.GuestIn,
    db: Session = Depends(get_db),
    user=Depends(require_roles("admin")),
):
    g = db.get(models.Guest, guest_id)
    if not g:
        raise HTTPException(404, "Guest not found")
    for k, v in data.model_dump().items():
        setattr(g, k, v)
    db.commit()
    db.refresh(g)
    synced, sync_err = _run_sheet_sync(google_sheets.sync_guest_bookings_to_sheet, db, g)
    return {"id": g.id, "name": g.name, "sheet_synced": synced, "sheet_error": sync_err}


@app.delete("/api/guests/{guest_id}")
def delete_guest(guest_id: int, db: Session = Depends(get_db), user=Depends(require_roles("admin"))):
    g = db.get(models.Guest, guest_id)
    if not g:
        raise HTTPException(404, "Guest not found")
    if db.query(models.Booking).filter(models.Booking.guest_id == guest_id).first():
        raise HTTPException(409, "Cannot delete guest with existing bookings; delete bookings first.")
    db.delete(g)
    db.commit()
    return {"deleted": True, "id": guest_id}


# -------------------- BOOKINGS --------------------

@app.get("/api/bookings")
def list_bookings(db: Session = Depends(get_db), user=Depends(current_user)):
    ids = [p.id for p in scoped_properties(db, user).all()]
    rows = (
        db.query(models.Booking)
        .options(joinedload(models.Booking.property), joinedload(models.Booking.guest))
        .filter(models.Booking.property_id.in_(ids))
        .order_by(models.Booking.check_in.desc())
        .all()
        if ids
        else []
    )
    return [_serialize_booking(b) for b in rows]


def _validate_booking(db: Session, user: models.User, data: schemas.BookingIn, exclude_id: Optional[int] = None):
    p = scoped_properties(db, user).filter(models.Property.id == data.property_id).first()
    if not p:
        raise HTTPException(404, "Property not found or not assigned to you")
    if data.check_out <= data.check_in:
        raise HTTPException(400, "Check-out must be after check-in")
    if data.guests > p.max_guests:
        raise HTTPException(400, f"Guest count ({data.guests}) exceeds property capacity ({p.max_guests})")
    if data.status.lower() != "cancelled":
        q = db.query(models.Booking).filter(
            models.Booking.property_id == p.id,
            models.Booking.status != "cancelled",
            models.Booking.check_in < data.check_out,
            models.Booking.check_out > data.check_in,
        )
        if exclude_id is not None:
            q = q.filter(models.Booking.id != exclude_id)
        if q.first():
            raise HTTPException(409, "Property already has a booking in these dates")
    if not db.get(models.Guest, data.guest_id):
        raise HTTPException(404, "Guest not found")


@app.post("/api/bookings")
def add_booking(data: schemas.BookingIn, db: Session = Depends(get_db), user=Depends(require_roles("admin"))):
    _validate_booking(db, user, data)
    ref = data.reference or google_sheets.next_external_id(db, models.Booking, "BK", width=5)
    if db.query(models.Booking).filter(models.Booking.reference == ref).first():
        raise HTTPException(409, "Booking reference already exists")
    payload = data.model_dump()
    payload["reference"] = ref
    payload["status"] = payload["status"].lower()
    b = models.Booking(**payload, external_id=ref)
    db.add(b)
    db.commit()
    db.refresh(b)
    synced, sync_err = _run_sheet_sync(google_sheets.sync_booking_to_sheet, db, b)
    return {**_serialize_booking(b), "sheet_synced": synced, "sheet_error": sync_err}


@app.put("/api/bookings/{booking_id}")
def update_booking(
    booking_id: int,
    data: schemas.BookingIn,
    db: Session = Depends(get_db),
    user=Depends(require_roles("admin")),
):
    b = db.get(models.Booking, booking_id)
    if not b:
        raise HTTPException(404, "Booking not found")
    _validate_booking(db, user, data, exclude_id=booking_id)
    payload = data.model_dump()
    payload["reference"] = payload.get("reference") or b.reference
    payload["status"] = payload["status"].lower()
    if payload["reference"] != b.reference:
        dup = db.query(models.Booking).filter(models.Booking.reference == payload["reference"], models.Booking.id != booking_id).first()
        if dup:
            raise HTTPException(409, "Booking reference already exists")
    for k, v in payload.items():
        setattr(b, k, v)
    if not b.external_id:
        b.external_id = b.reference
    db.commit()
    db.refresh(b)
    synced, sync_err = _run_sheet_sync(google_sheets.sync_booking_to_sheet, db, b)
    return {**_serialize_booking(b), "sheet_synced": synced, "sheet_error": sync_err}


@app.delete("/api/bookings/{booking_id}")
def delete_booking(booking_id: int, db: Session = Depends(get_db), user=Depends(require_roles("admin"))):
    b = db.get(models.Booking, booking_id)
    if not b:
        raise HTTPException(404, "Booking not found")
    ext = b.external_id or b.reference
    db.delete(b)
    db.commit()
    synced, sync_err = _run_sheet_sync(google_sheets.delete_booking_from_sheet, ext)
    return {"deleted": True, "id": booking_id, "sheet_synced": synced, "sheet_error": sync_err}


# -------------------- TASKS --------------------

@app.get("/api/tasks")
def list_tasks(db: Session = Depends(get_db), user=Depends(current_user)):
    rows = scoped_tasks(db, user).order_by(models.Task.id.desc()).all()
    prop_ids = {t.property_id for t in rows if t.property_id}
    user_ids = {t.assigned_to for t in rows if t.assigned_to}
    prop_map = (
        {p.id: p.name for p in db.query(models.Property.id, models.Property.name).filter(models.Property.id.in_(prop_ids)).all()}
        if prop_ids
        else {}
    )
    user_map = (
        {u.id: u.name for u in db.query(models.User.id, models.User.name).filter(models.User.id.in_(user_ids)).all()}
        if user_ids
        else {}
    )
    return [
        {
            "id": t.id,
            "external_id": t.external_id,
            "title": t.title,
            "category": t.category,
            "status": t.status,
            "priority": t.priority,
            "property_id": t.property_id,
            "property": prop_map.get(t.property_id) if t.property_id else None,
            "assigned_to": t.assigned_to,
            "assignee": user_map.get(t.assigned_to) if t.assigned_to else None,
            "due_date": str(t.due_date) if t.due_date else None,
            "notes": t.notes,
        }
        for t in rows
    ]


@app.post("/api/tasks")
def add_task(data: schemas.TaskIn, db: Session = Depends(get_db), user=Depends(require_roles("admin"))):
    if data.property_id is not None and not db.get(models.Property, data.property_id):
        raise HTTPException(404, "Property not found")
    ext_id = google_sheets.next_external_id(db, models.Task, "TS", width=4)
    payload = data.model_dump()
    payload["status"] = payload["status"].lower()
    payload["priority"] = payload["priority"].lower()
    t = models.Task(**payload, external_id=ext_id)
    db.add(t)
    db.commit()
    db.refresh(t)
    synced, sync_err = _run_sheet_sync(google_sheets.sync_task_to_sheet, db, t)
    return {**_serialize_task(db, t), "sheet_synced": synced, "sheet_error": sync_err}


@app.put("/api/tasks/{task_id}")
def update_task(
    task_id: int,
    data: schemas.TaskIn,
    db: Session = Depends(get_db),
    user=Depends(require_roles("admin")),
):
    t = db.get(models.Task, task_id)
    if not t:
        raise HTTPException(404, "Task not found")
    if data.property_id is not None and not db.get(models.Property, data.property_id):
        raise HTTPException(404, "Property not found")
    payload = data.model_dump()
    payload["status"] = payload["status"].lower()
    payload["priority"] = payload["priority"].lower()
    for k, v in payload.items():
        setattr(t, k, v)
    if not t.external_id:
        t.external_id = google_sheets.next_external_id(db, models.Task, "TS", width=4)
    db.commit()
    db.refresh(t)
    synced, sync_err = _run_sheet_sync(google_sheets.sync_task_to_sheet, db, t)
    return {**_serialize_task(db, t), "sheet_synced": synced, "sheet_error": sync_err}


@app.delete("/api/tasks/{task_id}")
def delete_task(task_id: int, db: Session = Depends(get_db), user=Depends(require_roles("admin"))):
    t = db.get(models.Task, task_id)
    if not t:
        raise HTTPException(404, "Task not found")
    ext = t.external_id or f"TS{t.id:04d}"
    db.delete(t)
    db.commit()
    synced, sync_err = _run_sheet_sync(google_sheets.delete_task_from_sheet, ext)
    return {"deleted": True, "id": task_id, "sheet_synced": synced, "sheet_error": sync_err}


# -------------------- USERS & AGENTS --------------------

@app.get("/api/users")
def list_users(db: Session = Depends(get_db), user=Depends(require_roles("admin", "regional_manager"))):
    q = db.query(models.User)
    if user.role == "regional_manager":
        q = q.filter(models.User.region == user.region, models.User.role == "agent")
    prop_counts = defaultdict(int)
    for (aid,) in db.query(models.Property.agent_id).filter(models.Property.agent_id.isnot(None)).all():
        prop_counts[aid] += 1
    return [_serialize_user(u, prop_counts) for u in q.order_by(models.User.id.desc()).all()]


@app.post("/api/users")
def create_user(
    data: schemas.UserCreateIn,
    db: Session = Depends(get_db),
    user=Depends(require_roles("admin", "regional_manager")),
):
    if data.role not in ("admin", "regional_manager", "agent"):
        raise HTTPException(400, "Invalid role")
    if user.role == "regional_manager":
        if data.role != "agent":
            raise HTTPException(403, "Regional manager can only manage agent accounts")
        if data.region and data.region != user.region:
            raise HTTPException(403, "Cannot create agent outside your region")
        target_region = user.region
    else:
        target_region = data.region

    email = str(data.email).strip().lower()
    if db.query(models.User).filter(func.lower(models.User.email) == email).first():
        raise HTTPException(409, "Email already exists")

    ext_id = google_sheets.next_external_id(db, models.User, "AG", width=3) if data.role != "admin" else None
    u = models.User(
        name=data.name.strip(),
        email=email,
        phone=data.phone,
        password_hash=hash_password(data.password),
        role=data.role,
        region=target_region,
        active=data.active,
        external_id=ext_id,
    )
    db.add(u)
    db.commit()
    db.refresh(u)
    synced, sync_err = (
        _run_sheet_sync(google_sheets.sync_agent_to_sheet, db, u)
        if u.role != "admin"
        else (False, None)
    )
    return {**_serialize_user(u), "sheet_synced": synced, "sheet_error": sync_err}


@app.put("/api/users/{user_id}")
def update_user(
    user_id: int,
    data: schemas.UserUpdateIn,
    db: Session = Depends(get_db),
    user=Depends(require_roles("admin", "regional_manager")),
):
    u = db.get(models.User, user_id)
    if not u:
        raise HTTPException(404, "User not found")
    if data.role not in ("admin", "regional_manager", "agent"):
        raise HTTPException(400, "Invalid role")
    if user.role == "regional_manager":
        if u.role != "agent" or u.region != user.region:
            raise HTTPException(403, "Regional manager can only edit agents in their region")
        if data.role != "agent":
            raise HTTPException(403, "Regional manager cannot change agent role")
        if data.region and data.region != user.region:
            raise HTTPException(403, "Regional manager cannot move agent to another region")
        target_region = user.region
    else:
        target_region = data.region

    email = str(data.email).strip().lower()
    dup = db.query(models.User).filter(func.lower(models.User.email) == email, models.User.id != user_id).first()
    if dup:
        raise HTTPException(409, "Email already exists")

    u.name = data.name.strip()
    u.email = email
    u.phone = data.phone
    u.role = data.role
    u.region = target_region
    u.active = data.active
    if data.password:
        u.password_hash = hash_password(data.password)
    if u.role != "admin" and not u.external_id:
        u.external_id = google_sheets.next_external_id(db, models.User, "AG", width=3)

    db.commit()
    db.refresh(u)
    synced, sync_err = (
        _run_sheet_sync(google_sheets.sync_agent_to_sheet, db, u)
        if u.role != "admin"
        else (False, None)
    )
    prop_count = db.query(models.Property).filter(models.Property.agent_id == u.id).count()
    return {**_serialize_user(u, {u.id: prop_count}), "sheet_synced": synced, "sheet_error": sync_err}


@app.delete("/api/users/{user_id}")
def delete_user(
    user_id: int,
    db: Session = Depends(get_db),
    user=Depends(require_roles("admin", "regional_manager")),
):
    if user_id == user.id:
        raise HTTPException(400, "Cannot delete your own active account")
    u = db.get(models.User, user_id)
    if not u:
        raise HTTPException(404, "User not found")
    if user.role == "regional_manager" and (u.role != "agent" or u.region != user.region):
        raise HTTPException(403, "Regional manager can only delete agents in their region")

    ext_id = u.external_id or (f"AG{u.id:03d}" if u.role != "admin" else "")
    updated_props = db.query(models.Property).filter(models.Property.agent_id == u.id).all()
    for p in updated_props:
        p.agent_id = None
    updated_tasks = db.query(models.Task).filter(models.Task.assigned_to == u.id).all()
    for t in updated_tasks:
        t.assigned_to = None
    db.delete(u)
    db.commit()
    synced, sync_err = (
        _run_sheet_sync(
            google_sheets.delete_agent_from_sheet,
            ext_id,
            updated_props=updated_props,
            updated_tasks=updated_tasks,
            db=db,
        )
        if ext_id
        else (False, None)
    )
    return {"deleted": True, "id": user_id, "sheet_synced": synced, "sheet_error": sync_err}


# -------------------- AI REPORT GENERATION --------------------

def _build_ai_metrics(db: Session, user: models.User) -> dict:
    props = scoped_properties(db, user).all()
    prop_ids = [p.id for p in props]
    prop_by_id = {p.id: p for p in props}

    by_region = defaultdict(lambda: {"properties": 0, "revenue": 0.0, "bookings": 0})
    by_type = defaultdict(int)
    active_props = 0
    for p in props:
        if p.active:
            active_props += 1
        by_region[p.region or "Unassigned"]["properties"] += 1
        by_type[p.property_type or "Other"] += 1

    bookings = (
        db.query(models.Booking).filter(models.Booking.property_id.in_(prop_ids)).all()
        if prop_ids
        else []
    )
    booking_status_counts = defaultdict(int)
    prop_revenue = defaultdict(float)
    gross_revenue = 0.0
    room_revenue = 0.0
    addons_revenue = 0.0
    commission_total = 0.0
    owner_payout_total = 0.0
    active_booking_count = 0

    for b in bookings:
        st = (b.status or "unknown").lower()
        booking_status_counts[st] += 1
        if st == "cancelled":
            continue
        active_booking_count += 1
        gross = b.room_revenue + b.addons
        comm = gross * (b.commission_pct / 100.0)
        payout = gross - comm
        gross_revenue += gross
        room_revenue += b.room_revenue
        addons_revenue += b.addons
        commission_total += comm
        owner_payout_total += payout
        prop_revenue[b.property_id] += gross
        prop = prop_by_id.get(b.property_id)
        if prop:
            reg = prop.region or "Unassigned"
            by_region[reg]["revenue"] = round(by_region[reg]["revenue"] + gross, 2)
            by_region[reg]["bookings"] += 1

    top_properties = sorted(
        [
            {
                "name": prop_by_id[pid].name,
                "city": prop_by_id[pid].city,
                "region": prop_by_id[pid].region,
                "revenue": round(rev, 2),
            }
            for pid, rev in prop_revenue.items()
            if pid in prop_by_id
        ],
        key=lambda x: x["revenue"],
        reverse=True,
    )[:5]

    tasks = scoped_tasks(db, user).all()
    task_status = defaultdict(int)
    task_priority = defaultdict(int)
    overdue_open = 0
    today = date.today()
    for t in tasks:
        st = (t.status or "open").lower()
        pr = (t.priority or "medium").lower()
        task_status[st] += 1
        task_priority[pr] += 1
        if st != "completed" and t.due_date and t.due_date < today:
            overdue_open += 1

    return {
        "scope": {"role": user.role, "region": user.region or "All India"},
        "portfolio": {
            "total_properties": len(props),
            "active_properties": active_props,
            "inactive_properties": len(props) - active_props,
            "avg_nightly_rate": round(sum(p.nightly_rate for p in props) / max(len(props), 1), 2),
            "by_type": dict(by_type),
        },
        "bookings": {
            "total_records": len(bookings),
            "non_cancelled_bookings": active_booking_count,
            "status_breakdown": dict(booking_status_counts),
            "gross_revenue_inr": round(gross_revenue, 2),
            "room_revenue_inr": round(room_revenue, 2),
            "addons_revenue_inr": round(addons_revenue, 2),
            "commission_earned_inr": round(commission_total, 2),
            "owner_payout_inr": round(owner_payout_total, 2),
            "avg_booking_value_inr": round(gross_revenue / max(active_booking_count, 1), 2),
            "top_properties": top_properties,
        },
        "regional_breakdown": dict(by_region),
        "tasks": {
            "total_tasks": len(tasks),
            "status_breakdown": dict(task_status),
            "priority_breakdown": dict(task_priority),
            "overdue_open_tasks": overdue_open,
        },
    }


def _openai_client():
    from openai import OpenAI

    base_url = settings.openai_base_url.strip()
    if not base_url and settings.openai_api_key.startswith("gsk_"):
        base_url = "https://api.groq.com/openai/v1"
    kwargs = {"api_key": settings.openai_api_key}
    if base_url:
        kwargs["base_url"] = base_url
    return OpenAI(**kwargs)


@app.post("/api/ai/summary")
def ai_summary(
    req: Optional[schemas.AIReportRequest] = Body(default=None),
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    if not settings.openai_api_key:
        raise HTTPException(503, "Set OPENAI_API_KEY in backend environment to enable AI insights")

    report_type = (req.report_type if req else "executive") or "executive"
    focus = req.focus.strip() if (req and req.focus) else ""
    metrics = _build_ai_metrics(db, user)

    report_prompts = {
        "executive": "Produce a concise, structured Executive CRM Report covering Portfolio Health, Revenue & Payouts, Operational Tasks, and 3-5 prioritized action items.",
        "revenue": "Produce a Financial & Revenue Report analyzing gross revenue, room vs add-on mix, commission yield, owner payouts, top properties, and revenue optimization ideas.",
        "operations": "Produce an Operations & Task Management Report highlighting task completion rates, priority bottlenecks, overdue items, inactive properties, and operational recommendations.",
        "regional": "Produce a Regional Performance Report comparing regions on property density, booking volume, revenue contribution, and growth opportunities.",
    }
    instruction = report_prompts.get(report_type, report_prompts["executive"])
    if focus:
        instruction += f" User's specific focus/request: {focus}"

    client = _openai_client()
    try:
        result = client.chat.completions.create(
            model=settings.openai_model,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are an expert hospitality & property CRM operations analyst. "
                        "Write clear Markdown reports using INR (₹) for currency figures based strictly on the provided metrics. "
                        "Do not invent numbers or missing facts."
                    ),
                },
                {"role": "user", "content": f"Task: {instruction}\n\nAggregated CRM Metrics:\n{metrics}"},
            ],
            temperature=0.2,
            max_tokens=2000,
        )
    except Exception as exc:
        raise HTTPException(502, f"AI report generation failed: {str(exc)}")

    content = (result.choices[0].message.content or "").strip()
    if not content:
        raise HTTPException(502, "AI model returned an empty report. Please retry.")

    return {
        "summary": content,
        "model": settings.openai_model,
        "report_type": report_type,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "metrics": metrics,
    }


# -------------------- INTEGRATIONS --------------------

@app.get("/api/integrations/status")
def integration_status(user=Depends(require_roles("admin"))):
    return {
        "google_sheets_configured": google_sheets.is_configured(),
        "google_sheet_id_configured": bool(settings.google_sheet_id),
        "google_credentials_configured": bool(settings.google_service_account_json),
        "openai_configured": bool(settings.openai_api_key),
        "openai_model": settings.openai_model,
    }


@app.post("/api/integrations/google/test")
def google_sheets_test(user=Depends(require_roles("admin"))):
    try:
        api = google_sheets._service()
        meta = api.get(spreadsheetId=google_sheets._sheet_id(), fields="properties.title,sheets.properties.title").execute()
        return {
            "connected": True,
            "spreadsheet_title": meta.get("properties", {}).get("title"),
            "tabs": [x.get("properties", {}).get("title") for x in meta.get("sheets", [])],
        }
    except Exception as exc:
        raise HTTPException(400, f"Google Sheets connection failed: {str(exc)}")


@app.post("/api/integrations/google/sync")
def google_sheets_sync(payload: dict, db: Session = Depends(get_db), user=Depends(require_roles("admin"))):
    direction = payload.get("direction", "import")
    try:
        if direction == "import":
            return {
                "direction": direction,
                "counts": google_sheets.import_from_sheet(db),
                "message": "Google Sheets data imported into CRM",
            }
        if direction == "export":
            return {
                "direction": direction,
                "counts": google_sheets.export_to_sheet(db),
                "message": "CRM data exported to Google Sheets",
            }
        raise HTTPException(400, "direction must be 'import' or 'export'")
    except HTTPException:
        raise
    except Exception as exc:
        db.rollback()
        raise HTTPException(400, f"Google Sheets sync failed: {str(exc)}")
