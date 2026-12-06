"""Suggestions for the report form: issue type and severity from text and/or a photo."""
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile

from ..deps import get_current_user
from ..models import User
from ..services.ml import suggest
from .complaints import read_images

router = APIRouter(prefix="/ai", tags=["AI"])


@router.post("/suggest")
async def suggest_for_form(title: str = Form(""), description: str = Form(""), photo: UploadFile | None = File(None),
                           _user: User = Depends(get_current_user)):
    images = await read_images([photo] if photo else [])
    img = images[0][0] if images else None
    text = f"{title} {description}".strip()
    if not text and not img:
        raise HTTPException(400, "Write a few words or add a photo first")
    cat, conf, src, sev = suggest(text, img)
    return {"category": cat, "category_confidence": conf, "severity": sev, "source": src}
