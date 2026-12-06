import json
import os
import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user
from ..models import (STATUS_ASSIGNED, STATUS_CLOSED, STATUS_SUBMITTED, Complaint, ComplaintMedia, Department,
                      StatusHistory, Upvote, User, AIInsight, ImageFeature)
from ..schemas import ComplaintCreated, ComplaintDetail, ComplaintOut
from ..services.categories import ISSUE_DEPT, department_for
from ..services.insights import fix_time_estimate
from ..services.ml import analyze_photo, find_duplicate, photo_reuse, predict_category, screen_photo
from ..services.priority import frustrated, recalculate_priority, urgent_hits

router = APIRouter(prefix="/complaints", tags=["Complaints"])

UPLOAD_DIR = "uploads"
ALLOWED_TYPES = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}
MAX_BYTES = 5 * 1024 * 1024


# ---------- helpers ----------
def log_status(db: Session, c: Complaint, old: str | None, new: str, user_id: int | None, note: str):
    db.add(StatusHistory(complaint_id=c.id, old_status=old, new_status=new, changed_by=user_id, note=note))


def add_insight(db: Session, c: Complaint, kind: str, label: str, confidence: float, source: str):
    db.add(AIInsight(complaint_id=c.id, kind=kind, label=label, confidence=round(confidence, 2), source=source))


def read_saved(file_url: str) -> bytes | None:
    try:
        with open(os.path.join(UPLOAD_DIR, os.path.basename(file_url)), "rb") as fh:
            return fh.read()
    except OSError:
        return None


def to_out(db: Session, c: Complaint) -> dict:
    dept = db.get(Department, c.department_id) if c.department_id else None
    return dict(id=c.id, user_id=c.user_id, title=c.title, description=c.description, category=c.category,
                lat=c.lat, lng=c.lng, address=c.address, status=c.status, priority_score=c.priority_score,
                support_count=c.support_count, department_id=c.department_id,
                department_name=dept.name if dept else None, duplicate_of=c.duplicate_of,
                created_at=c.created_at)


def to_detail(db: Session, c: Complaint) -> dict:
    data = to_out(db, c)
    data["factors"] = [dict(factor_name=f.factor_name, value=f.value, weight=f.weight,
                            contribution=round(f.value * f.weight * 100, 1)) for f in c.factors]
    data["history"] = sorted(c.history, key=lambda h: (h.timestamp, h.id))
    data["media"] = c.media
    data["ai"] = db.query(AIInsight).filter(AIInsight.complaint_id == c.id).order_by(AIInsight.id).all()
    data["eta"] = None if c.status == STATUS_CLOSED else fix_time_estimate(db, c)
    return data


async def read_images(files: list[UploadFile]) -> list[tuple[bytes, str]]:
    """Validate first (type + size) so we never save a half-valid complaint."""
    out = []
    for f in files:
        if not f.filename:
            continue
        if f.content_type not in ALLOWED_TYPES:
            raise HTTPException(400, f"'{f.filename}': only JPG, PNG or WEBP images are allowed")
        content = await f.read()
        if len(content) > MAX_BYTES:
            raise HTTPException(400, f"'{f.filename}' is larger than 5 MB")
        out.append((content, ALLOWED_TYPES[f.content_type]))
    return out


def save_image(content: bytes, ext: str) -> str:
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    name = f"{uuid.uuid4().hex}{ext}"
    with open(os.path.join(UPLOAD_DIR, name), "wb") as fh:
        fh.write(content)
    return f"/uploads/{name}"


# ---------- endpoints ----------
@router.post("", response_model=ComplaintCreated, status_code=201)
async def create_complaint(
    request: Request,
    title: str = Form(..., min_length=3, max_length=200),
    description: str = Form(..., min_length=10),
    lat: float = Form(...),
    lng: float = Form(...),
    address: str = Form(""),
    category: str | None = Form(None),
    severity: int = Form(3, ge=1, le=5),
    photo: UploadFile | None = File(None),      # one photo (easy to test in /docs)
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    # Real frontend can send many photos under the field name "files".
    # Read them by hand so an empty "files" value never causes a 422 error.
    form = await request.form()
    uploads = [f for f in form.getlist("files") if not isinstance(f, str)]
    if photo is not None:
        uploads.append(photo)
    images = await read_images(uploads)

    # 1. category (use the citizen's choice if valid, otherwise ask the ML model)
    valid = set(ISSUE_DEPT) | {d.name for d in db.query(Department).all()}
    text = f"{title} {description}"
    first_img = images[0][0] if images else None
    ai_cat, ai_conf, ai_src = predict_category(text, first_img)
    if ai_cat not in valid:
        ai_cat = "Other Civic Issue"
    if not category or category not in valid:
        category = ai_cat
    feat = analyze_photo(first_img, category)
    dept = db.query(Department).filter(Department.name == department_for(category)).first()

    # 2. save complaint
    c = Complaint(user_id=user.id, title=title.strip(), description=description.strip(),
                  category=category, lat=lat, lng=lng, address=address.strip(), status=STATUS_SUBMITTED)
    db.add(c)
    db.flush()
    log_status(db, c, None, STATUS_SUBMITTED, user.id, "Complaint submitted")
    add_insight(db, c, "department", ai_cat, ai_conf, ai_src)
    photo_note = ""
    if feat:
        db.add(ImageFeature(complaint_id=c.id, hash=feat["hash"], emb=json.dumps(feat["emb"]) if feat["emb"] else None,
                            severity=feat["severity"], hazard=int(feat["hazard"]), finding=feat["finding"],
                            cv_available=int(feat["available"]), match_prob=feat.get("category_match_prob") or 0.0))
        if feat["available"]:
            add_insight(db, c, "finding", feat["finding"], -1, "model")
            if feat["hazard"]:
                add_insight(db, c, "hazard", "Immediate danger visible in the photo", -1, "model")
            if feat["matches_category"] is False:
                add_insight(db, c, "photo_check", "Photo may not match the issue type (needs review)", feat.get("category_match_prob", 0), "model")
                add_insight(db, c, "flag", "Photo may not match the chosen issue type", 1.0, "model")
                photo_note = " The photo may not match the chosen issue type, so it is flagged for review."
            else:
                add_insight(db, c, "photo_check", "Photo matches the issue type", feat.get("category_match_prob", 0), "model")

    # 3. route to department
    if dept:
        c.department_id = dept.id
        c.status = STATUS_ASSIGNED
        log_status(db, c, STATUS_SUBMITTED, STATUS_ASSIGNED, None, f"Auto-routed to {dept.name}")

    # 4. duplicate check
    scr = screen_photo(first_img)
    if scr and not scr["ok"]:
        add_insight(db, c, "photo_quality", "Photo does not look like a civic problem", round(1 - scr["civic"], 2), "model")
        add_insight(db, c, "flag", "Photo does not look like a civic problem", 1.0, "model")
    reused = photo_reuse(db, feat["hash"], c.id, lat, lng) if feat else None
    if reused:
        add_insight(db, c, "flag", f"This photo was already used in complaint #{reused} at a different place", 1.0, "model")
    hits = urgent_hits(text)
    if hits:
        add_insight(db, c, "urgency", "Urgent wording: " + ", ".join(hits), -1, "rules")
    if frustrated(text):
        add_insight(db, c, "tone", "The citizen sounds frustrated, please handle with care", -1, "rules")
    original, similarity, dup_src, how = find_duplicate(db, text, lat, lng, category, exclude_id=c.id, feat=feat)
    message = "Complaint submitted and routed."
    if original:
        c.duplicate_of = original.id
        add_insight(db, c, "duplicate", f"#{original.id} ({how})", similarity, dup_src)
        original.support_count += 1
        recalculate_priority(db, original)
        message = f"Similar complaint #{original.id} already exists nearby. Yours was linked to it as support."

    # 5. photos
    for content, ext in images:
        db.add(ComplaintMedia(complaint_id=c.id, file_url=save_image(content, ext),
                              type="initial", uploaded_by=user.id))

    # 6. priority (with saved reasons)
    recalculate_priority(db, c, severity=severity)
    db.commit()
    db.refresh(c)

    message += photo_note
    data = to_detail(db, c)
    data.update(duplicate_detected=original is not None,
                duplicate_similarity=similarity if original else None, message=message)
    return data


@router.get("", response_model=list[ComplaintOut])
def list_complaints(
    status_: str | None = None,
    category: str | None = None,
    department_id: int | None = None,
    mine: bool = False,
    include_duplicates: bool = False,
    skip: int = 0,
    limit: int = 20,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Sorted by priority (highest first). Filters: status_, category, department_id, mine."""
    q = db.query(Complaint)
    if status_:
        q = q.filter(Complaint.status == status_)
    if category:
        q = q.filter(Complaint.category == category)
    if department_id:
        q = q.filter(Complaint.department_id == department_id)
    if mine:
        q = q.filter(Complaint.user_id == user.id)
    if not include_duplicates:
        q = q.filter(Complaint.duplicate_of.is_(None))
    rows = (q.order_by(Complaint.priority_score.desc(), Complaint.created_at.desc())
            .offset(max(skip, 0)).limit(min(max(limit, 1), 100)).all())
    return [to_out(db, c) for c in rows]


@router.get("/{complaint_id}", response_model=ComplaintDetail)
def get_complaint(complaint_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    c = db.get(Complaint, complaint_id)
    if not c:
        raise HTTPException(404, "Complaint not found")
    return to_detail(db, c)


@router.post("/{complaint_id}/upvote", response_model=ComplaintDetail)
def upvote(complaint_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    c = db.get(Complaint, complaint_id)
    if not c:
        raise HTTPException(404, "Complaint not found")
    if c.duplicate_of:                       # support goes to the original issue
        c = db.get(Complaint, c.duplicate_of)
    if c.user_id == user.id:
        raise HTTPException(400, "You cannot upvote your own complaint")
    try:
        db.add(Upvote(complaint_id=c.id, user_id=user.id))
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "You have already supported this complaint")
    c.support_count += 1
    recalculate_priority(db, c)
    db.commit()
    db.refresh(c)
    return to_detail(db, c)
