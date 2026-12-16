"""Apify public-data discovery connector (user-configured actor ID & schema inspection)."""

import json
from typing import Any
import httpx
from fastapi import HTTPException

from app.core.config import settings
from app.core.database import get_db, log_activity

APIFY_BASE = "https://api.apify.com/v2"


def _require_token() -> str:
    tok = settings.APIFY_API_TOKEN.strip()
    if not tok:
        raise HTTPException(
            status_code=400,
            detail="APIFY_API_TOKEN is not configured in backend/.env.",
        )
    return tok


def inspect_actor_schema(actor_id: str) -> dict[str, Any]:
    """Fetch actor metadata and input schema from Apify before running."""
    token = _require_token()
    clean_id = actor_id.strip().replace("/", "~")
    try:
        with httpx.Client(timeout=20.0) as client:
            resp = client.get(
                f"{APIFY_BASE}/acts/{clean_id}",
                params={"token": token},
            )
            if resp.status_code == 401:
                raise HTTPException(status_code=401, detail="Invalid APIFY_API_TOKEN.")
            if resp.status_code == 404:
                raise HTTPException(status_code=404, detail=f"Apify actor '{actor_id}' not found.")
            if resp.status_code != 200:
                raise HTTPException(status_code=502, detail=f"Apify error ({resp.status_code}): {resp.text[:300]}")
            data = resp.json().get("data", {})
            return {
                "actor_id": actor_id,
                "name": data.get("name"),
                "title": data.get("title"),
                "description": data.get("description", ""),
                "default_run_options": data.get("defaultRunOptions", {}),
            }
    except httpx.RequestError as exc:
        raise HTTPException(status_code=502, detail=f"Apify network error: {exc}") from exc


def run_apify_actor(actor_id: str, input_payload: dict[str, Any]) -> dict[str, Any]:
    """Execute a user-configured Apify actor and fetch its dataset items."""
    token = _require_token()
    clean_id = actor_id.strip().replace("/", "~")

    try:
        with httpx.Client(timeout=90.0) as client:
            run_resp = client.post(
                f"{APIFY_BASE}/acts/{clean_id}/runs",
                params={"token": token, "waitForFinish": 60},
                json=input_payload,
            )
            if run_resp.status_code not in (200, 201):
                raise HTTPException(
                    status_code=502,
                    detail=f"Apify run failed ({run_resp.status_code}): {run_resp.text[:300]}",
                )
            run_data = run_resp.json().get("data", {})
            run_id = run_data.get("id", "")
            dataset_id = run_data.get("defaultDatasetId", "")
            status = run_data.get("status", "UNKNOWN")

            items: list[dict[str, Any]] = []
            if dataset_id:
                ds_resp = client.get(
                    f"{APIFY_BASE}/datasets/{dataset_id}/items",
                    params={"token": token, "limit": 50},
                )
                if ds_resp.status_code == 200:
                    raw = ds_resp.json()
                    if isinstance(raw, list):
                        items = raw

        with get_db() as conn:
            conn.execute(
                """
                INSERT INTO apify_runs (actor_id, input_json, run_id, dataset_id, status, items_count)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (actor_id, json.dumps(input_payload), run_id, dataset_id, status, len(items)),
            )

        log_activity("apify", f"Apify actor '{actor_id}' ({status}): {len(items)} items.")
        return {
            "actor_id": actor_id,
            "run_id": run_id,
            "dataset_id": dataset_id,
            "status": status,
            "items_count": len(items),
            "items": items,
        }
    except httpx.RequestError as exc:
        raise HTTPException(status_code=502, detail=f"Apify network error: {exc}") from exc


def list_apify_runs() -> list[dict[str, Any]]:
    with get_db() as conn:
        rows = conn.execute("SELECT * FROM apify_runs ORDER BY id DESC LIMIT 20").fetchall()
    return [dict(r) for r in rows]
