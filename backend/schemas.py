from pydantic import BaseModel, ConfigDict, EmailStr, Field


class RegisterIn(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    email: EmailStr
    password: str = Field(min_length=8, max_length=72)


class StaffCreateIn(RegisterIn):
    role: str = Field(pattern="^(officer|admin)$")
    department_id: int | None = None


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    email: str   # plain text on output: the seeded admin uses a .local address that EmailStr rejects
    role: str
    department_id: int | None = None


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


# ---------------- Complaints ----------------
from datetime import datetime  # noqa: E402


class FactorOut(BaseModel):
    factor_name: str
    value: float          # 0..1 (how strongly this factor applies)
    weight: float         # importance of the factor
    contribution: float   # points added to the 0..100 score


class HistoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    old_status: str | None = None
    new_status: str
    note: str | None = None
    changed_by: int | None = None
    timestamp: datetime


class MediaOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    file_url: str
    type: str


class ComplaintOut(BaseModel):
    id: int
    user_id: int
    title: str
    description: str
    category: str | None = None
    lat: float | None = None
    lng: float | None = None
    address: str | None = None
    status: str
    priority_score: float
    support_count: int
    department_id: int | None = None
    department_name: str | None = None
    duplicate_of: int | None = None
    created_at: datetime


class AIOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    kind: str
    label: str
    confidence: float
    source: str


class ComplaintDetail(ComplaintOut):
    ai: list[AIOut] = []
    eta: dict | None = None
    factors: list[FactorOut] = []
    history: list[HistoryOut] = []
    media: list[MediaOut] = []


class ComplaintCreated(ComplaintDetail):
    duplicate_detected: bool = False
    duplicate_similarity: float | None = None
    message: str = ""


# ---------------- Officer workflow ----------------
from typing import Literal  # noqa: E402


class StatusUpdateIn(BaseModel):
    status: str
    note: str | None = None


class VerifyIn(BaseModel):
    result: Literal["approved", "rejected"]
    remarks: str | None = None
