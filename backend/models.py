from datetime import datetime

from sqlalchemy import Column, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import relationship

from .database import Base

# ---- Constants (use these everywhere instead of raw strings) ----
ROLE_CITIZEN, ROLE_OFFICER, ROLE_ADMIN = "citizen", "officer", "admin"

STATUS_SUBMITTED = "submitted"
STATUS_ASSIGNED = "assigned"
STATUS_IN_PROGRESS = "in_progress"
STATUS_RESOLVED = "resolved"      # evidence uploaded, awaiting verification
STATUS_VERIFIED = "verified"
STATUS_CLOSED = "closed"
STATUS_REOPENED = "reopened"


class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), nullable=False)
    email = Column(String(255), unique=True, index=True, nullable=False)
    password_hash = Column(String(255), nullable=False)
    role = Column(String(20), default=ROLE_CITIZEN, nullable=False)
    department_id = Column(Integer, ForeignKey("departments.id"), nullable=True)  # for officers
    created_at = Column(DateTime, default=datetime.utcnow)


class Department(Base):
    __tablename__ = "departments"
    id = Column(Integer, primary_key=True)
    name = Column(String(100), unique=True, nullable=False)


class Complaint(Base):
    __tablename__ = "complaints"
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    title = Column(String(200), nullable=False)
    description = Column(Text, nullable=False)
    category = Column(String(50))
    lat = Column(Float)
    lng = Column(Float)
    address = Column(String(300))
    status = Column(String(20), default=STATUS_SUBMITTED, index=True)
    priority_score = Column(Float, default=0.0)
    support_count = Column(Integer, default=1)           # upvotes + linked duplicates
    department_id = Column(Integer, ForeignKey("departments.id"), nullable=True)
    duplicate_of = Column(Integer, ForeignKey("complaints.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    media = relationship("ComplaintMedia", back_populates="complaint")
    factors = relationship("PriorityFactor", back_populates="complaint")
    history = relationship("StatusHistory", back_populates="complaint")


class ComplaintMedia(Base):
    __tablename__ = "complaint_media"
    id = Column(Integer, primary_key=True)
    complaint_id = Column(Integer, ForeignKey("complaints.id"), nullable=False)
    file_url = Column(String(500), nullable=False)
    type = Column(String(30), default="initial")  # initial | resolution_evidence
    uploaded_by = Column(Integer, ForeignKey("users.id"))
    created_at = Column(DateTime, default=datetime.utcnow)
    complaint = relationship("Complaint", back_populates="media")


class PriorityFactor(Base):
    """One row per reason behind the priority score -> transparent prioritisation."""
    __tablename__ = "priority_factors"
    id = Column(Integer, primary_key=True)
    complaint_id = Column(Integer, ForeignKey("complaints.id"), nullable=False)
    factor_name = Column(String(100), nullable=False)
    value = Column(Float, nullable=False)
    weight = Column(Float, nullable=False)
    complaint = relationship("Complaint", back_populates="factors")


class StatusHistory(Base):
    __tablename__ = "status_history"
    id = Column(Integer, primary_key=True)
    complaint_id = Column(Integer, ForeignKey("complaints.id"), nullable=False)
    old_status = Column(String(20))
    new_status = Column(String(20), nullable=False)
    changed_by = Column(Integer, ForeignKey("users.id"))
    note = Column(Text)
    timestamp = Column(DateTime, default=datetime.utcnow)
    complaint = relationship("Complaint", back_populates="history")


class Verification(Base):
    __tablename__ = "verifications"
    id = Column(Integer, primary_key=True)
    complaint_id = Column(Integer, ForeignKey("complaints.id"), nullable=False)
    verified_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    result = Column(String(20), nullable=False)  # approved | rejected
    remarks = Column(Text)
    created_at = Column(DateTime, default=datetime.utcnow)


class Upvote(Base):
    """One row per (user, complaint) so nobody can upvote twice."""
    __tablename__ = "upvotes"
    __table_args__ = (UniqueConstraint("complaint_id", "user_id", name="uq_upvote_user_complaint"),)
    id = Column(Integer, primary_key=True)
    complaint_id = Column(Integer, ForeignKey("complaints.id"), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)


class AIInsight(Base):
    """What an AI/rule step decided about a complaint (shown to users with its confidence)."""
    __tablename__ = "ai_insights"
    id = Column(Integer, primary_key=True)
    complaint_id = Column(Integer, ForeignKey("complaints.id"), nullable=False)
    kind = Column(String(30), nullable=False)      # department | duplicate | severity | fix_check
    label = Column(String(100), nullable=False)
    confidence = Column(Float, default=0.0)        # 0..1
    source = Column(String(10), default="rules")   # rules | model
    created_at = Column(DateTime, default=datetime.utcnow)


class ImageFeature(Base):
    """Photo analysis from the ML module (used for duplicate detection and priority)."""
    __tablename__ = "image_features"
    id = Column(Integer, primary_key=True)
    complaint_id = Column(Integer, ForeignKey("complaints.id"), nullable=False)
    hash = Column(String(32))
    emb = Column(Text)                       # JSON list (CLIP image vector) or null
    severity = Column(Float, default=0.5)    # 0..1
    hazard = Column(Integer, default=0)
    finding = Column(String(100))
    cv_available = Column(Integer, default=0)
    match_prob = Column(Float, default=0.0)
    created_at = Column(DateTime, default=datetime.utcnow)
