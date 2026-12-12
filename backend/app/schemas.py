from datetime import date
from typing import Optional
from pydantic import BaseModel, EmailStr, Field, field_validator


def _empty_to_none(v):
    if isinstance(v, str) and not v.strip():
        return None
    return v


class LoginIn(BaseModel):
    username: EmailStr
    password: str


class OwnerIn(BaseModel):
    name: str
    email: Optional[EmailStr] = None
    phone: Optional[str] = None
    city: Optional[str] = None
    payout_terms: Optional[str] = None

    @field_validator("email", "phone", "city", "payout_terms", mode="before")
    @classmethod
    def clean_empty(cls, v):
        return _empty_to_none(v)


class PropertyIn(BaseModel):
    name: str
    property_type: str
    state: str
    region: str
    city: str
    address: Optional[str] = None
    area_sqft: Optional[int] = None
    bedrooms: int = 1
    bathrooms: int = 1
    max_guests: int = 2
    amenities: Optional[str] = None
    nightly_rate: float = 0
    owner_id: Optional[int] = None
    owner_name: Optional[str] = None
    owner_email: Optional[EmailStr] = None
    owner_phone: Optional[str] = None
    agent_id: Optional[int] = None
    active: bool = True

    @field_validator("address", "amenities", "owner_name", "owner_email", "owner_phone", mode="before")
    @classmethod
    def clean_empty(cls, v):
        return _empty_to_none(v)


class PropertyAgentAssignIn(BaseModel):
    agent_id: Optional[int] = None


class GuestIn(BaseModel):
    name: str
    email: Optional[EmailStr] = None
    phone: Optional[str] = None

    @field_validator("email", "phone", mode="before")
    @classmethod
    def clean_empty(cls, v):
        return _empty_to_none(v)


class BookingIn(BaseModel):
    reference: Optional[str] = None
    property_id: int
    guest_id: int
    check_in: date
    check_out: date
    guests: int = 1
    room_revenue: float = 0
    addons: float = 0
    commission_pct: float = Field(default=20, ge=0, le=100)
    status: str = "confirmed"

    @field_validator("reference", mode="before")
    @classmethod
    def clean_empty(cls, v):
        return _empty_to_none(v)


class TaskIn(BaseModel):
    title: str
    category: str = "follow-up"
    status: str = "open"
    priority: str = "medium"
    property_id: Optional[int] = None
    assigned_to: Optional[int] = None
    due_date: Optional[date] = None
    notes: Optional[str] = None

    @field_validator("due_date", "notes", mode="before")
    @classmethod
    def clean_empty(cls, v):
        return _empty_to_none(v)


class AIReportRequest(BaseModel):
    report_type: str = "executive"
    focus: Optional[str] = None


class UserCreateIn(BaseModel):
    name: str
    email: EmailStr
    phone: Optional[str] = None
    password: str = Field(min_length=6)
    role: str = "agent"
    region: Optional[str] = None
    active: bool = True

    @field_validator("phone", "region", mode="before")
    @classmethod
    def clean_empty(cls, v):
        return _empty_to_none(v)


class UserUpdateIn(BaseModel):
    name: str
    email: EmailStr
    phone: Optional[str] = None
    password: Optional[str] = None
    role: str = "agent"
    region: Optional[str] = None
    active: bool = True

    @field_validator("phone", "password", "region", mode="before")
    @classmethod
    def clean_empty(cls, v):
        return _empty_to_none(v)
