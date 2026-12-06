from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user, require_roles
from ..models import ROLE_ADMIN, ROLE_CITIZEN, Department, User
from ..schemas import RegisterIn, StaffCreateIn, TokenOut, UserOut
from ..security import create_access_token, hash_password, verify_password

router = APIRouter(prefix="/auth", tags=["Auth"])


@router.post("/register", response_model=UserOut, status_code=201)
def register(data: RegisterIn, db: Session = Depends(get_db)):
    """Public signup. Always creates a citizen."""
    email = data.email.lower()
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(status.HTTP_409_CONFLICT, "Email already registered")
    user = User(name=data.name, email=email, password_hash=hash_password(data.password), role=ROLE_CITIZEN)
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


@router.post("/login", response_model=TokenOut)
def login(form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    """Form-encoded: username=<email>&password=<password>."""
    user = db.query(User).filter(User.email == form.username.lower()).first()
    if not user or not verify_password(form.password, user.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Incorrect email or password")
    return TokenOut(access_token=create_access_token(user.id, user.role), user=user)


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return user


@router.post("/staff", response_model=UserOut, status_code=201)
def create_staff(data: StaffCreateIn, db: Session = Depends(get_db),
                 _admin: User = Depends(require_roles(ROLE_ADMIN))):
    """Admin-only: create officer/admin accounts."""
    email = data.email.lower()
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(status.HTTP_409_CONFLICT, "Email already registered")
    if data.department_id and not db.get(Department, data.department_id):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Unknown department")
    user = User(name=data.name, email=email, password_hash=hash_password(data.password),
                role=data.role, department_id=data.department_id)
    db.add(user)
    db.commit()
    db.refresh(user)
    return user
