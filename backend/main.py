import os
import asyncio
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from . import models
from .config import ADMIN_EMAIL, ADMIN_PASSWORD, DEMO_OFFICER_PASSWORD, FRONTEND_ORIGIN
from .database import Base, SessionLocal, engine, get_db
from .deps import get_current_user
from sqlalchemy.orm import Session
from .routers import admin, ai, auth, complaints, workflow
from .services.categories import ISSUE_DEPT
from .services.ml import warmup
from .security import hash_password
from .services.priority import recalculate_all_open

DEFAULT_DEPARTMENTS = ["Roads", "Water Supply", "Sanitation", "Electricity", "Parks", "Other"]


def seed():
    db = SessionLocal()
    try:
        for name in DEFAULT_DEPARTMENTS:
            if not db.query(models.Department).filter_by(name=name).first():
                db.add(models.Department(name=name))
        if not db.query(models.User).filter_by(role=models.ROLE_ADMIN).first():
            db.add(models.User(name="Admin", email=ADMIN_EMAIL.lower(),
                               password_hash=hash_password(ADMIN_PASSWORD), role=models.ROLE_ADMIN))
        db.flush()
        # one demo officer per department: roads@example.com, water@example.com, ...
        for d in db.query(models.Department).all():
            email = f"{d.name.split()[0].lower()}@example.com"
            if not db.query(models.User).filter_by(email=email).first():
                db.add(models.User(name=f"{d.name} Officer", email=email, role=models.ROLE_OFFICER,
                                   password_hash=hash_password(DEMO_OFFICER_PASSWORD), department_id=d.id))
        db.commit()
    finally:
        db.close()


def _refresh_priorities():
    db = SessionLocal()
    try:
        recalculate_all_open(db)
    finally:
        db.close()


async def _escalator():
    """Every hour, refresh priorities so complaints that keep waiting rise automatically."""
    while True:
        await asyncio.sleep(3600)
        try:
            await asyncio.to_thread(_refresh_priorities)
        except Exception:  # noqa: BLE001
            pass


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    seed()
    warmup()
    task = asyncio.create_task(_escalator())
    yield
    task.cancel()


app = FastAPI(title="Civic Issue Management API", version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[FRONTEND_ORIGIN],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

os.makedirs("uploads", exist_ok=True)
app.mount("/uploads", StaticFiles(directory="uploads"), name="uploads")

app.include_router(auth.router)
app.include_router(complaints.router)
app.include_router(workflow.router)
app.include_router(ai.router)
app.include_router(admin.router)


@app.get("/categories", tags=["Meta"])
def categories(_user: models.User = Depends(get_current_user)):
    return [{"name": k, "department": v} for k, v in ISSUE_DEPT.items()]


@app.get("/departments", tags=["Meta"])
def departments(db: Session = Depends(get_db), _user: models.User = Depends(get_current_user)):
    return [{"id": d.id, "name": d.name} for d in db.query(models.Department).order_by(models.Department.id)]


@app.get("/health", tags=["Meta"])
def health():
    return {"status": "ok"}
