"""Facebook discovery modes: Meta Content Library, Authorised Graph API, and Assisted Manual Discovery."""

import os
import re
from urllib.parse import quote_plus
from typing import Any

from app.services.entity_scoring import generate_search_queries


def get_facebook_capabilities() -> dict[str, Any]:
    """Report available Facebook API modes honestly without bypassing access controls."""
    mcl_token = os.environ.get("META_CONTENT_LIBRARY_TOKEN", "").strip()
    graph_token = os.environ.get("FACEBOOK_PAGE_ACCESS_TOKEN", "").strip()

    return {
        "meta_content_library": {
            "configured": bool(mcl_token),
            "message": (
                "Meta Content Library researcher token configured."
                if mcl_token
                else "Not configured: Meta Content Library requires independently approved researcher access. "
                "Ordinary Graph API credentials do not provide unrestricted public video search."
            ),
        },
        "graph_api_pages": {
            "configured": bool(graph_token),
            "message": (
                "Authorised Facebook Page access token configured."
                if graph_token
                else "Not configured: Set FACEBOOK_PAGE_ACCESS_TOKEN for Pages you are authorised to access."
            ),
        },
        "manual_assisted_discovery": {
            "configured": True,
            "message": "Available: Use generated Facebook search query links and import candidate URLs manually.",
        },
    }


def build_facebook_assisted_search_links(include_tamil: bool = True) -> list[dict[str, str]]:
    """Generate safe public Facebook video search links for manual discovery."""
    links = []
    for q in generate_search_queries(include_tamil=include_tamil):
        links.append(
            {
                "query": q,
                "facebook_search_url": f"https://www.facebook.com/search/videos/?q={quote_plus(q)}",
            }
        )
    return links


def extract_facebook_video_id(url: str) -> str:
    """Extract a stable external ID from a Facebook video/reel/watch URL."""
    clean = url.strip()
    m = re.search(r"(?:/videos/|/reel/|v=)(\d+)", clean)
    if m:
        return m.group(1)
    return f"fb_{abs(hash(clean)) % 10**10}"
