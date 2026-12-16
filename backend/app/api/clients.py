"""Clients: brand lines, typography, colours, logo and guidelines per client."""
from __future__ import annotations

import subprocess
import tempfile
import uuid
from pathlib import Path

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.services import client_service as cs

router = APIRouter(prefix="/clients", tags=["clients"])


class ClientIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    kind: str = "other"
    lines: list[str] = []
    colors: dict[str, str] = {}
    font: str = ""
    tamil_font: str = ""
    guidelines: str = Field(default="", max_length=20000)


@router.get("")
def list_all():
    return {"clients": cs.list_clients(), "kinds": {k: v["label"] for k, v in cs.KINDS.items()}, "fonts": cs.fonts()}


@router.post("")
def create(c: ClientIn):
    return cs.save(c.model_dump())


@router.put("/{cid}")
def update(cid: int, c: ClientIn):
    if not cs.get(cid):
        raise HTTPException(404, "Client not found.")
    return cs.save(c.model_dump(), cid)


@router.delete("/{cid}")
def remove(cid: int):
    cs.delete(cid)
    return {"deleted": cid}


@router.post("/fonts")
async def upload_font(file: UploadFile = File(...)):
    data = await file.read()
    if len(data) > 20_000_000:
        raise HTTPException(400, "Font file is too large.")
    try:
        return {"font": cs.add_font(data, file.filename or "font.ttf"), "fonts": cs.fonts()}
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(400, f"That isn't a usable font ({str(exc)[:100]}).") from exc


@router.post("/{cid}/logo")
async def upload_logo(cid: int, file: UploadFile = File(...)):
    from app.services.ffprobe import find_binary

    if not cs.get(cid):
        raise HTTPException(404, "Client not found.")
    data = await file.read()
    if len(data) > 20_000_000:
        raise HTTPException(400, "Image is too large (max 20 MB).")
    cs.LOGO_DIR.mkdir(parents=True, exist_ok=True)
    out = cs.LOGO_DIR / f"{cid}_{uuid.uuid4().hex[:8]}.png"
    with tempfile.TemporaryDirectory() as tmp:
        raw = Path(tmp) / "in"
        raw.write_bytes(data)
        subprocess.run([find_binary("ffmpeg"), "-v", "error", "-y", "-i", str(raw), "-frames:v", "1",
                        "-vf", "scale='min(1600,iw)':-2", str(out)], capture_output=True, check=False)
    if not out.exists():
        raise HTTPException(400, "That file isn't a readable image.")
    old = cs.get(cid).get("logo")  # type: ignore[union-attr]
    cs.set_logo(cid, out)
    if old and old != str(out):
        Path(old).unlink(missing_ok=True)
    return cs.get(cid)


@router.get("/{cid}/logo")
def get_logo(cid: int):
    c = cs.get(cid)
    if not c or not c["has_logo"]:
        raise HTTPException(404, "No logo.")
    return FileResponse(c["logo"], media_type="image/png")
