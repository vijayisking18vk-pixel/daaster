"""YouTube Data API v3 discovery service (metadata-only, no downloading)."""

import re
import httpx
from fastapi import HTTPException

from app.core.config import settings

YOUTUBE_API_BASE = "https://www.googleapis.com/youtube/v3"

_DURATION_RE = re.compile(
    r"^PT(?:(?P<hours>\d+)H)?(?:(?P<minutes>\d+)M)?(?:(?P<seconds>\d+)S)?$"
)


def parse_iso8601_duration(duration: str | None) -> int | None:
    """Convert YouTube ISO 8601 duration (e.g. PT4M13S) into integer seconds."""
    if not duration:
        return None
    match = _DURATION_RE.match(duration)
    if not match:
        return None
    hours = int(match.group("hours") or 0)
    minutes = int(match.group("minutes") or 0)
    seconds = int(match.group("seconds") or 0)
    return hours * 3600 + minutes * 60 + seconds


def search_youtube_videos(
    query: str,
    max_results: int = 15,
    order: str = "relevance",
    published_before: str | None = None,
    video_definition: str | None = None,
) -> list[dict]:
    """Search public YouTube videos via search.list + videos.list (metadata only)."""
    api_key = settings.YOUTUBE_API_KEY.strip()
    if not api_key:
        raise HTTPException(
            status_code=400,
            detail="YOUTUBE_API_KEY is not configured in backend/.env.",
        )

    search_params: dict[str, str | int] = {
        "part": "snippet",
        "type": "video",
        "q": query,
        "maxResults": max(1, min(max_results, 25)),
        "order": order,
        "key": api_key,
    }
    if published_before:
        search_params["publishedBefore"] = published_before
    if video_definition in {"high", "standard"}:
        search_params["videoDefinition"] = video_definition

    try:
        with httpx.Client(timeout=20.0) as client:
            search_resp = client.get(f"{YOUTUBE_API_BASE}/search", params=search_params)
            if search_resp.status_code == 403:
                raise HTTPException(
                    status_code=429,
                    detail="YouTube API quota exceeded or access forbidden (403).",
                )
            if search_resp.status_code != 200:
                raise HTTPException(
                    status_code=502,
                    detail=f"YouTube search.list error ({search_resp.status_code}): {search_resp.text[:300]}",
                )

            items = search_resp.json().get("items", [])
            video_ids = [
                item["id"]["videoId"]
                for item in items
                if item.get("id", {}).get("videoId")
            ]
            if not video_ids:
                return []

            videos_resp = client.get(
                f"{YOUTUBE_API_BASE}/videos",
                params={
                    "part": "snippet,statistics,contentDetails",
                    "id": ",".join(video_ids),
                    "key": api_key,
                },
            )
            if videos_resp.status_code != 200:
                raise HTTPException(
                    status_code=502,
                    detail=f"YouTube videos.list error ({videos_resp.status_code}): {videos_resp.text[:300]}",
                )

            results: list[dict] = []
            for v in videos_resp.json().get("items", []):
                vid = v.get("id")
                snippet = v.get("snippet", {})
                stats = v.get("statistics", {})
                content = v.get("contentDetails", {})
                thumbs = snippet.get("thumbnails", {})
                thumb_url = (
                    thumbs.get("high", {}).get("url")
                    or thumbs.get("medium", {}).get("url")
                    or thumbs.get("default", {}).get("url")
                    or ""
                )
                results.append(
                    {
                        "youtube_video_id": vid,
                        "title": snippet.get("title", "Untitled"),
                        "description": snippet.get("description", ""),
                        "channel_name": snippet.get("channelTitle", "Unknown"),
                        "published_at": snippet.get("publishedAt", ""),
                        "view_count": int(stats.get("viewCount", 0) or 0),
                        "duration_seconds": parse_iso8601_duration(
                            content.get("duration")
                        ),
                        "video_definition": content.get("definition", "unknown"),
                        "thumbnail_url": thumb_url,
                        "video_url": f"https://www.youtube.com/watch?v={vid}",
                    }
                )
            return results
    except httpx.RequestError as exc:
        raise HTTPException(
            status_code=502,
            detail=f"YouTube API network error: {exc}",
        ) from exc
