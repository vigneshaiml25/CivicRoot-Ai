"""Admin dashboard data: counts, department performance, top priorities."""
from collections import Counter
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import require_roles
from ..models import (ROLE_ADMIN, STATUS_CLOSED, Complaint, Department, StatusHistory, User,
                      Verification)
from ..services.ml import ml_status
from ..services.priority import recalculate_priority

router = APIRouter(prefix="/admin", tags=["Admin"])


@router.get("/analytics")
def analytics(db: Session = Depends(get_db), _admin: User = Depends(require_roles(ROLE_ADMIN))):
    now = datetime.utcnow()
    all_rows = db.query(Complaint).all()
    originals = [c for c in all_rows if c.duplicate_of is None]
    duplicates = len(all_rows) - len(originals)
    dept_names = {d.id: d.name for d in db.query(Department).all()}

    closed_at = {h.complaint_id: h.timestamp for h in
                 db.query(StatusHistory).filter(StatusHistory.new_status == STATUS_CLOSED).all()}
    rejected = Counter()
    by_id = {c.id: c for c in originals}
    approved_total = rejected_total = 0
    for v in db.query(Verification).all():
        if v.result == "approved":
            approved_total += 1
        else:
            rejected_total += 1
            if v.complaint_id in by_id:
                rejected[by_id[v.complaint_id].department_id] += 1

    # ---- per department ----
    departments = []
    for dept_id, name in dept_names.items():
        rows = [c for c in originals if c.department_id == dept_id]
        open_rows = [c for c in rows if c.status != STATUS_CLOSED]
        hours = [(closed_at[c.id] - c.created_at).total_seconds() / 3600
                 for c in rows if c.status == STATUS_CLOSED and c.id in closed_at]
        departments.append({
            "department": name,
            "total": len(rows),
            "open": len(open_rows),
            "closed": len(rows) - len(open_rows),
            "open_over_7_days": sum(1 for c in open_rows if now - c.created_at > timedelta(days=7)),
            "avg_resolution_hours": round(sum(hours) / len(hours), 1) if hours else None,
            "fix_rejected_count": rejected[dept_id],
            "avg_open_priority": round(sum(c.priority_score for c in open_rows) / len(open_rows), 1)
            if open_rows else None,
        })

    # ---- top open complaints ----
    open_originals = [c for c in originals if c.status != STATUS_CLOSED]
    top = sorted(open_originals, key=lambda c: c.priority_score, reverse=True)[:5]

    # ---- last 7 days ----
    per_day = Counter(c.created_at.date().isoformat() for c in all_rows
                      if c.created_at and now - c.created_at <= timedelta(days=7))
    last_7_days = [{"date": (now - timedelta(days=i)).date().isoformat(),
                    "complaints": per_day.get((now - timedelta(days=i)).date().isoformat(), 0)}
                   for i in range(6, -1, -1)]

    total_checks = approved_total + rejected_total
    return {
        "totals": {
            "complaints_received": len(all_rows),
            "unique_issues": len(originals),
            "duplicates_merged": duplicates,
            "open": len(open_originals),
            "closed": len(originals) - len(open_originals),
        },
        "by_status": dict(Counter(c.status for c in originals)),
        "verification": {
            "approved": approved_total,
            "rejected": rejected_total,
            "rejection_rate_percent": round(100 * rejected_total / total_checks, 1) if total_checks else None,
        },
        "departments": departments,
        "top_priority_open": [{"id": c.id, "title": c.title, "priority_score": c.priority_score,
                               "status": c.status, "department": dept_names.get(c.department_id)}
                              for c in top],
        "last_7_days": last_7_days,
    }


@router.post("/recalculate-priorities")
def recalculate_all(db: Session = Depends(get_db), _admin: User = Depends(require_roles(ROLE_ADMIN))):
    """Refresh scores of all open complaints (the 'time open' part grows as days pass)."""
    rows = (db.query(Complaint)
            .filter(Complaint.duplicate_of.is_(None), Complaint.status != STATUS_CLOSED).all())
    for c in rows:
        recalculate_priority(db, c)
    db.commit()
    return {"updated": len(rows)}


@router.get("/ml-status")
def ml_state(_admin: User = Depends(require_roles(ROLE_ADMIN))):
    """Is the app using rules or the trained models? Shows load errors if any."""
    return ml_status()


from ..models import AIInsight  # noqa: E402
from ..services.insights import hotspots  # noqa: E402


@router.get("/hotspots")
def get_hotspots(db: Session = Depends(get_db), _admin: User = Depends(require_roles(ROLE_ADMIN))):
    """Areas with repeated complaints (DBSCAN clustering of complaint locations)."""
    return hotspots(db)


@router.get("/flagged")
def flagged(db: Session = Depends(get_db), _admin: User = Depends(require_roles(ROLE_ADMIN))):
    """Complaints the AI wants a human to look at (odd photo, reused photo, doubtful proof...)."""
    out = {}
    for a in db.query(AIInsight).filter(AIInsight.kind == "flag").order_by(AIInsight.id.desc()):
        c = db.get(Complaint, a.complaint_id)
        if c:
            out.setdefault(c.id, dict(id=c.id, title=c.title, status=c.status, reasons=[])).get("reasons").append(a.label)
    return list(out.values())
