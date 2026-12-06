"""
Officer + verification workflow.

submitted -> assigned -> in_progress -> resolved (needs photo proof)
          -> verified -> closed      (citizen/admin approves)
          -> reopened -> in_progress (citizen/admin rejects)
"""
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user, require_roles
from ..models import (ROLE_ADMIN, ROLE_OFFICER, STATUS_ASSIGNED, STATUS_CLOSED, STATUS_IN_PROGRESS,
                      STATUS_REOPENED, STATUS_RESOLVED, STATUS_VERIFIED, Complaint, ComplaintMedia,
                      User, Verification)
from ..schemas import ComplaintDetail, StatusUpdateIn, VerifyIn
from ..services.ml import check_fix, proof_check
from .complaints import add_insight, log_status, read_images, read_saved, save_image, to_detail

router = APIRouter(prefix="/complaints", tags=["Officer workflow"])

# which status an officer may move to, from which current status
TRANSITIONS = {
    STATUS_ASSIGNED: {STATUS_IN_PROGRESS},
    STATUS_REOPENED: {STATUS_IN_PROGRESS},
}


def get_workable(db: Session, complaint_id: int, user: User) -> Complaint:
    c = db.get(Complaint, complaint_id)
    if not c:
        raise HTTPException(404, "Complaint not found")
    if c.duplicate_of:
        raise HTTPException(400, f"This is a duplicate of complaint #{c.duplicate_of}. Work on the original.")
    if user.role == ROLE_OFFICER and user.department_id != c.department_id:
        raise HTTPException(403, "This complaint belongs to another department")
    return c


@router.patch("/{complaint_id}/status", response_model=ComplaintDetail)
def update_status(complaint_id: int, data: StatusUpdateIn, db: Session = Depends(get_db),
                  user: User = Depends(require_roles(ROLE_OFFICER))):
    c = get_workable(db, complaint_id, user)
    if data.status == STATUS_RESOLVED:
        raise HTTPException(400, "To resolve a complaint, upload photo proof at POST /complaints/{id}/evidence")
    allowed = TRANSITIONS.get(c.status, set())
    if data.status not in allowed:
        raise HTTPException(400, f"Cannot change from '{c.status}' to '{data.status}'. "
                                 f"Allowed: {sorted(allowed) or 'nothing right now'}")
    old = c.status
    c.status = data.status
    log_status(db, c, old, c.status, user.id, data.note or "Status updated by officer")
    db.commit()
    db.refresh(c)
    return to_detail(db, c)


@router.post("/{complaint_id}/evidence", response_model=ComplaintDetail)
async def upload_evidence(
    complaint_id: int,
    request: Request,
    note: str = Form(""),
    photo: UploadFile = File(...),
    db: Session = Depends(get_db),
    user: User = Depends(require_roles(ROLE_OFFICER)),
):
    """Officer uploads proof the problem is fixed. This marks the complaint as 'resolved'."""
    c = get_workable(db, complaint_id, user)
    if c.status != STATUS_IN_PROGRESS:
        raise HTTPException(400, "Set the complaint to 'in_progress' first")

    form = await request.form()
    uploads = [f for f in form.getlist("files") if not isinstance(f, str)] + [photo]
    images = await read_images(uploads)
    if not images:
        raise HTTPException(400, "At least one photo is required as proof")

    for content, ext in images:
        db.add(ComplaintMedia(complaint_id=c.id, file_url=save_image(content, ext),
                              type="resolution_evidence", uploaded_by=user.id))
    initial = next((m for m in c.media if m.type == "initial"), None)
    before = read_saved(initial.file_url) if initial else None
    if before:
        label, conf, src = check_fix(before, images[0][0], c.category)
        if label:
            add_insight(db, c, "fix_check", label, conf, src)
        for text_, conf2 in proof_check(before, images[0][0]):
            add_insight(db, c, "proof_check", text_, conf2, "model")
            if "review" in text_ or "suspicious" in text_:
                add_insight(db, c, "flag", "Proof photo: " + text_, 1.0, "model")
    old = c.status
    c.status = STATUS_RESOLVED
    log_status(db, c, old, c.status, user.id, note.strip() or "Resolution evidence uploaded")
    db.commit()
    db.refresh(c)
    return to_detail(db, c)


@router.post("/{complaint_id}/verify", response_model=ComplaintDetail)
def verify(complaint_id: int, data: VerifyIn, db: Session = Depends(get_db),
           user: User = Depends(get_current_user)):
    """Only the citizen who reported it approves or rejects the fix."""
    c = db.get(Complaint, complaint_id)
    if not c:
        raise HTTPException(404, "Complaint not found")
    if c.status != STATUS_RESOLVED:
        raise HTTPException(400, "Only a 'resolved' complaint can be verified")
    if user.id != c.user_id:
        raise HTTPException(403, "Only the person who reported this problem can confirm the fix")
    if data.result == "rejected" and not (data.remarks and data.remarks.strip()):
        raise HTTPException(400, "Please explain why the fix is not accepted (remarks)")

    db.add(Verification(complaint_id=c.id, verified_by=user.id, result=data.result, remarks=data.remarks))

    if data.result == "approved":
        log_status(db, c, STATUS_RESOLVED, STATUS_VERIFIED, user.id, data.remarks or "Fix verified")
        log_status(db, c, STATUS_VERIFIED, STATUS_CLOSED, None, "Complaint closed")
        c.status = STATUS_CLOSED
        # close complaints that were linked to this one as duplicates
        for dup in db.query(Complaint).filter(Complaint.duplicate_of == c.id).all():
            log_status(db, dup, dup.status, STATUS_CLOSED, None, f"Closed with original complaint #{c.id}")
            dup.status = STATUS_CLOSED
    else:
        log_status(db, c, STATUS_RESOLVED, STATUS_REOPENED, user.id, f"Fix rejected: {data.remarks}")
        c.status = STATUS_REOPENED

    db.commit()
    db.refresh(c)
    return to_detail(db, c)
