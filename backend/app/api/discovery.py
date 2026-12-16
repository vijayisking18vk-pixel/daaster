"""Multi-source, entity-aware Joseph Vijay discovery, scoring, and ranking endpoints."""

from fastapi import APIRouter, File, HTTPException, Query, UploadFile
from pydantic import BaseModel

from app.core.database import get_db, log_activity
from app.services.apify_service import inspect_actor_schema, list_apify_runs, run_apify_actor
from app.services.document_import_service import list_document_imports, parse_document_links
from app.services.entity_scoring import (
    EXCLUSION_KEYWORDS,
    check_authenticity,
    classify_actor_presence_and_provenance,
    classify_candidate_metadata,
    classify_with_gemini_if_ambiguous,
    compute_final_ranking,
    compute_historical_rarity,
    compute_metadata_quality,
    generate_search_queries,
    score_identity_relevance,
)
from app.services.facebook import (
    build_facebook_assisted_search_links,
    extract_facebook_video_id,
    get_facebook_capabilities,
)
from app.services.originality import check_known_famous_clips
from app.services.youtube import search_youtube_videos

router = APIRouter(prefix="/discovery", tags=["discovery"])


class KeywordCreate(BaseModel):
    keyword: str


class VideoStatusUpdate(BaseModel):
    discovery_status: str


class ManualCandidateImport(BaseModel):
    platform: str = "facebook"
    original_url: str
    title: str
    description: str = ""
    uploader_name: str = ""
    upload_date: str = ""
    view_count: int | None = None
    thumbnail_url: str = ""
    query_used: str = "manual_import"


class FamousClipCreate(BaseModel):
    title: str
    platform: str = "youtube"
    source_url: str
    uploader: str = ""
    upload_date: str = ""
    event_name: str = ""
    transcript_fingerprint: str = ""


class CandidateReviewRequest(BaseModel):
    review_status: str
    reviewer_notes: str = ""
    rights_status: str = "unverified"
    final_decision: str = "pending"


def _score_and_upsert_candidate(
    conn,
    *,
    platform: str,
    external_video_id: str,
    original_url: str,
    title: str,
    description: str = "",
    thumbnail_url: str = "",
    uploader_name: str = "",
    upload_date: str = "",
    view_count: int | None = None,
    duration_seconds: int | None = None,
    video_definition: str = "unknown",
    query_used: str = "",
    use_gemini_fallback: bool = False,
) -> tuple[bool, dict]:
    """Score a candidate with identity, classification, authenticity, famous-clip, and weighted ranking."""
    existing = conn.execute(
        "SELECT id FROM discovery_candidates WHERE platform = ? AND external_video_id = ?",
        (platform, external_video_id),
    ).fetchone()
    if existing:
        row = conn.execute(
            "SELECT * FROM discovery_candidates WHERE id = ?", (existing["id"],)
        ).fetchone()
        return False, dict(row)

    identity_score, _tier, _reasons = score_identity_relevance(
        title=title,
        description=description,
        uploader=uploader_name,
        query_used=query_used,
    )
    presence_class, presence_evidence, provenance_type, event_date = classify_actor_presence_and_provenance(
        title=title,
        description=description,
        uploader=uploader_name,
        upload_date=upload_date,
    )
    if presence_class in {"ACTOR_MENTIONED_ONLY", "UNRELATED"}:
        identity_score = min(identity_score, 40.0)

    classification = classify_candidate_metadata(title, description)
    if use_gemini_fallback and classification == "Unclassified" and identity_score >= 60:
        gemini_res = classify_with_gemini_if_ambiguous(
            title=title,
            description=description,
            uploader=uploader_name,
            upload_date=upload_date,
            current_class=classification,
        )
        if gemini_res:
            classification = gemini_res.get("classification", classification)
            if gemini_res.get("is_joseph_vijay") is False:
                identity_score = min(identity_score, 25.0)

    is_famous, _famous_ref = check_known_famous_clips(title=title, url=original_url)
    auth_status, credibility_score, _auth_notes = check_authenticity(
        title=title,
        description=description,
        uploader=uploader_name,
        upload_date=upload_date,
        is_famous_repost=is_famous,
    )
    quality_score, metadata_quality_conf = compute_metadata_quality(
        video_definition=video_definition, duration_seconds=duration_seconds
    )

    if is_famous:
        originality_status = "Possible duplicate"
        originality_score = 20.0
    else:
        originality_status = "Insufficient evidence"
        originality_score = 55.0

    rarity_score = compute_historical_rarity(upload_date, view_count)
    final_score, _final_cat = compute_final_ranking(
        identity_score=identity_score,
        source_credibility_score=credibility_score,
        quality_score=quality_score,
        originality_score=originality_score,
        historical_rarity_score=rarity_score,
        originality_status=originality_status,
    )

    if identity_score < 60:
        discovery_status = "rejected"
    elif identity_score >= 80:
        discovery_status = "needs_review"
    else:
        discovery_status = "candidate"

    cur = conn.execute(
        """
        INSERT INTO discovery_candidates (
            platform, external_video_id, original_url, title, description,
            thumbnail_url, uploader_name, upload_date, view_count,
            duration_seconds, video_definition, query_used,
            identity_score, source_credibility_score, quality_score,
            originality_score, historical_rarity_score, final_score,
            classification, authenticity_status, originality_status,
            metadata_quality_confidence, discovery_status, is_famous_repost,
            presence_classification, presence_evidence, provenance_type, event_date
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            platform,
            external_video_id,
            original_url,
            title,
            description[:1500],
            thumbnail_url,
            uploader_name,
            upload_date,
            view_count,
            duration_seconds,
            video_definition,
            query_used,
            identity_score,
            credibility_score,
            quality_score,
            originality_score,
            rarity_score,
            final_score,
            classification,
            auth_status,
            originality_status,
            metadata_quality_conf,
            discovery_status,
            1 if is_famous else 0,
            presence_class,
            presence_evidence,
            provenance_type,
            event_date,
        ),
    )
    row = conn.execute(
        "SELECT * FROM discovery_candidates WHERE id = ?", (cur.lastrowid,)
    ).fetchone()
    return True, dict(row)


@router.get("/queries")
def get_query_generator():
    """Return exact-match English & Tamil queries and active exclusion list."""
    return {
        "queries": generate_search_queries(include_tamil=True),
        "exclusions": EXCLUSION_KEYWORDS,
    }


@router.get("/keywords")
def list_keywords():
    with get_db() as conn:
        rows = conn.execute(
            "SELECT id, keyword, is_default, created_at FROM discovery_keywords ORDER BY id ASC"
        ).fetchall()
    return {"keywords": [dict(r) for r in rows]}


@router.post("/keywords")
def add_keyword(payload: KeywordCreate):
    kw = payload.keyword.strip()
    if not kw or kw.lower() == "vijay":
        raise HTTPException(
            status_code=400,
            detail="Keyword cannot be empty or bare 'Vijay'. Include Joseph Vijay / Thalapathy / Actor Vijay context.",
        )
    with get_db() as conn:
        try:
            cur = conn.execute(
                "INSERT INTO discovery_keywords (keyword, is_default) VALUES (?, 0)",
                (kw,),
            )
            row = conn.execute(
                "SELECT id, keyword, is_default, created_at FROM discovery_keywords WHERE id = ?",
                (cur.lastrowid,),
            ).fetchone()
        except Exception as exc:
            raise HTTPException(status_code=409, detail=f"Keyword already exists: {exc}") from exc
    return dict(row)


@router.delete("/keywords/{keyword_id}")
def delete_keyword(keyword_id: int):
    with get_db() as conn:
        cur = conn.execute("DELETE FROM discovery_keywords WHERE id = ?", (keyword_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Keyword not found.")
    return {"deleted": True, "id": keyword_id}


@router.get("/facebook/search-links")
def facebook_discovery_info(include_tamil: bool = True):
    """Return Facebook API capability status (no fake scraping) and assisted public search links."""
    return {
        "capabilities": get_facebook_capabilities(),
        "assisted_search_links": build_facebook_assisted_search_links(
            include_tamil=include_tamil
        ),
    }


@router.post("/facebook/import")
def import_facebook_candidate(payload: ManualCandidateImport):
    """Manually import a candidate Facebook video or Page post URL for scoring and review."""
    if not payload.original_url.strip():
        raise HTTPException(status_code=400, detail="original_url is required.")
    ext_id = extract_facebook_video_id(payload.original_url)
    with get_db() as conn:
        created, row = _score_and_upsert_candidate(
            conn,
            platform="facebook",
            external_video_id=ext_id,
            original_url=payload.original_url.strip(),
            title=payload.title.strip(),
            description=payload.description,
            thumbnail_url=payload.thumbnail_url,
            uploader_name=payload.uploader_name,
            upload_date=payload.upload_date,
            view_count=payload.view_count,
            query_used=payload.query_used or "facebook_manual",
        )
    log_activity("discovery", f"Imported Facebook candidate '{payload.title}' (score {row['final_score']}).")
    return {"created": created, "candidate": row}


@router.post("/candidates/import")
def import_other_candidate(payload: ManualCandidateImport):
    """Import a candidate from any public archive or supported platform."""
    if not payload.original_url.strip():
        raise HTTPException(status_code=400, detail="original_url is required.")
    platform = payload.platform.strip().lower() or "other"
    if platform not in {"facebook", "youtube", "other"}:
        platform = "other"
    ext_id = f"{platform}_{abs(hash(payload.original_url.strip())) % 10**10}"
    with get_db() as conn:
        created, row = _score_and_upsert_candidate(
            conn,
            platform=platform,
            external_video_id=ext_id,
            original_url=payload.original_url.strip(),
            title=payload.title.strip(),
            description=payload.description,
            thumbnail_url=payload.thumbnail_url,
            uploader_name=payload.uploader_name,
            upload_date=payload.upload_date,
            view_count=payload.view_count,
            query_used=payload.query_used,
        )
    return {"created": created, "candidate": row}


@router.get("/search")
def discovery_search(
    query: str | None = Query(default=None),
    max_results: int = Query(default=15, ge=1, le=25),
    order: str = Query(default="relevance", pattern="^(relevance|date|viewCount)$"),
    published_before: str | None = Query(default=None),
    max_views: int | None = Query(default=None, ge=0),
    hd_only: bool = Query(default=False, description="Apply YouTube videoDefinition=high"),
):
    """Search YouTube Data API v3, filter non-Joseph-Vijay results, score, and rank."""
    search_query = (query or "").strip()
    if not search_query or search_query.lower() == "vijay":
        search_query = '"Joseph Vijay"'

    items = search_youtube_videos(
        query=search_query,
        max_results=max_results,
        order=order,
        published_before=published_before,
        video_definition="high" if hd_only else None,
    )

    inserted = 0
    rejected_irrelevant = 0
    skipped_duplicates = 0
    filtered_out = 0

    with get_db() as conn:
        for item in items:
            if max_views is not None and item["view_count"] > max_views:
                filtered_out += 1
                continue

            # Keep legacy discovered_videos table synced
            conn.execute(
                """
                INSERT OR IGNORE INTO discovered_videos (
                    youtube_video_id, title, channel_name, published_at,
                    view_count, duration_seconds, thumbnail_url, video_url, discovery_status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'candidate')
                """,
                (
                    item["youtube_video_id"],
                    item["title"],
                    item["channel_name"],
                    item["published_at"],
                    item["view_count"],
                    item["duration_seconds"],
                    item["thumbnail_url"],
                    item["video_url"],
                ),
            )

            created, row = _score_and_upsert_candidate(
                conn,
                platform="youtube",
                external_video_id=item["youtube_video_id"],
                original_url=item["video_url"],
                title=item["title"],
                description=item.get("description", ""),
                thumbnail_url=item["thumbnail_url"],
                uploader_name=item["channel_name"],
                upload_date=item["published_at"],
                view_count=item["view_count"],
                duration_seconds=item["duration_seconds"],
                video_definition=item.get("video_definition", "unknown"),
                query_used=search_query,
            )
            if not created:
                skipped_duplicates += 1
            elif row["discovery_status"] == "rejected":
                rejected_irrelevant += 1
            else:
                inserted += 1

    log_activity(
        "discovery",
        f"YouTube '{search_query}': {len(items)} fetched, {inserted} relevant saved, {rejected_irrelevant} rejected, {skipped_duplicates} duplicates.",
    )
    return {
        "query": search_query,
        "fetched": len(items),
        "inserted": inserted,
        "rejected_irrelevant": rejected_irrelevant,
        "skipped_duplicates": skipped_duplicates,
        "filtered_out": filtered_out,
    }


@router.post("/rescore")
def rescore_legacy_videos():
    """Migrate & score any legacy discovered_videos rows into discovery_candidates."""
    migrated = 0
    with get_db() as conn:
        rows = conn.execute("SELECT * FROM discovered_videos").fetchall()
        for r in rows:
            created, _ = _score_and_upsert_candidate(
                conn,
                platform="youtube",
                external_video_id=r["youtube_video_id"],
                original_url=r["video_url"],
                title=r["title"],
                thumbnail_url=r["thumbnail_url"] or "",
                uploader_name=r["channel_name"] or "",
                upload_date=r["published_at"] or "",
                view_count=r["view_count"],
                duration_seconds=r["duration_seconds"],
                query_used="legacy_migration",
            )
            if created:
                migrated += 1
    return {"migrated": migrated}


@router.get("/videos")
def list_discovery_candidates(
    q: str | None = None,
    platform: str | None = Query(default=None, pattern="^(all|facebook|youtube|other)$"),
    filter_mode: str = Query(
        default="joseph_vijay_only",
        pattern="^(all|joseph_vijay_only|oldest|lowest_views|high_quality|strong_credibility|possible_original|possible_duplicate|needs_review|rejected)$",
    ),
    sort_by: str = Query(
        default="highest_ranked",
        pattern="^(highest_ranked|oldest|lowest_views|newest|identity_desc)$",
    ),
    max_views: int | None = Query(default=None, ge=0),
    exclude_processed: bool = False,
):
    """List ranked discovery candidates with platform and authenticity/quality filters."""
    with get_db() as conn:
        # Auto-migrate legacy discovered_videos if discovery_candidates is empty
        cnt = conn.execute("SELECT COUNT(*) FROM discovery_candidates").fetchone()[0]
        if cnt == 0:
            legacy = conn.execute("SELECT * FROM discovered_videos").fetchall()
            for r in legacy:
                _score_and_upsert_candidate(
                    conn,
                    platform="youtube",
                    external_video_id=r["youtube_video_id"],
                    original_url=r["video_url"],
                    title=r["title"],
                    thumbnail_url=r["thumbnail_url"] or "",
                    uploader_name=r["channel_name"] or "",
                    upload_date=r["published_at"] or "",
                    view_count=r["view_count"],
                    duration_seconds=r["duration_seconds"],
                    query_used="legacy_migration",
                )

        clauses = []
        params: list = []

        if q:
            clauses.append("(title LIKE ? OR uploader_name LIKE ? OR description LIKE ?)")
            params.extend([f"%{q}%", f"%{q}%", f"%{q}%"])
        if platform and platform != "all":
            clauses.append("platform = ?")
            params.append(platform)
        if max_views is not None:
            clauses.append("COALESCE(view_count, 0) <= ?")
            params.append(max_views)
        if exclude_processed:
            clauses.append("discovery_status != 'processed'")

        if filter_mode == "joseph_vijay_only":
            clauses.append("identity_score >= 60 AND discovery_status != 'rejected'")
        elif filter_mode == "high_quality":
            clauses.append("quality_score >= 70 AND discovery_status != 'rejected'")
        elif filter_mode == "strong_credibility":
            clauses.append("source_credibility_score >= 75 AND discovery_status != 'rejected'")
        elif filter_mode == "possible_original":
            clauses.append("is_famous_repost = 0 AND originality_score >= 50 AND discovery_status != 'rejected'")
        elif filter_mode == "possible_duplicate":
            clauses.append("(is_famous_repost = 1 OR originality_status LIKE '%duplicate%')")
        elif filter_mode == "needs_review":
            clauses.append("discovery_status IN ('needs_review', 'candidate') AND identity_score >= 60")
        elif filter_mode == "rejected":
            clauses.append("discovery_status = 'rejected'")

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        order_map = {
            "highest_ranked": "final_score DESC, identity_score DESC",
            "oldest": "upload_date ASC",
            "lowest_views": "COALESCE(view_count, 999999999) ASC",
            "newest": "upload_date DESC",
            "identity_desc": "identity_score DESC",
        }
        order_sql = order_map.get(sort_by, "final_score DESC")
        if filter_mode == "oldest":
            order_sql = "upload_date ASC"
        elif filter_mode == "lowest_views":
            order_sql = "COALESCE(view_count, 999999999) ASC"

        rows = conn.execute(
            f"SELECT * FROM discovery_candidates {where_sql} ORDER BY {order_sql} LIMIT 200",
            params,
        ).fetchall()

    return {"videos": [dict(r) for r in rows]}


@router.post("/videos/{candidate_id}/status")
def update_video_status(candidate_id: int, payload: VideoStatusUpdate):
    allowed = {"candidate", "needs_review", "shortlisted", "rejected", "duplicate", "processed"}
    if payload.discovery_status not in allowed:
        raise HTTPException(status_code=400, detail=f"Invalid status. Allowed: {sorted(allowed)}")
    with get_db() as conn:
        cur = conn.execute(
            "UPDATE discovery_candidates SET discovery_status = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (payload.discovery_status, candidate_id),
        )
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Candidate not found.")
    return {"id": candidate_id, "discovery_status": payload.discovery_status}


@router.post("/candidates/{candidate_id}/review")
def review_candidate(candidate_id: int, payload: CandidateReviewRequest):
    """Record manual review decision (mark irrelevant, duplicate, approve for review, etc.)."""
    with get_db() as conn:
        cand = conn.execute(
            "SELECT * FROM discovery_candidates WHERE id = ?", (candidate_id,)
        ).fetchone()
        if not cand:
            raise HTTPException(status_code=404, detail="Candidate not found.")

        conn.execute(
            """
            INSERT INTO candidate_review (candidate_id, review_status, reviewer_notes, rights_status, final_decision, updated_at)
            VALUES (?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(candidate_id) DO UPDATE SET
                review_status = excluded.review_status,
                reviewer_notes = excluded.reviewer_notes,
                rights_status = excluded.rights_status,
                final_decision = excluded.final_decision,
                updated_at = CURRENT_TIMESTAMP
            """,
            (
                candidate_id,
                payload.review_status,
                payload.reviewer_notes,
                payload.rights_status,
                payload.final_decision,
            ),
        )
        new_status = payload.final_decision if payload.final_decision in {"rejected", "duplicate", "shortlisted", "needs_review"} else cand["discovery_status"]
        conn.execute(
            "UPDATE discovery_candidates SET discovery_status = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (new_status, candidate_id),
        )
    return {"candidate_id": candidate_id, "review_status": payload.review_status, "discovery_status": new_status}


@router.get("/famous-clips")
def list_famous_clips():
    """List known famous Vijay clips registered to prevent repost repetition."""
    with get_db() as conn:
        rows = conn.execute(
            "SELECT * FROM known_famous_clips ORDER BY id DESC"
        ).fetchall()
    return {"famous_clips": [dict(r) for r in rows]}


@router.post("/famous-clips")
def add_famous_clip(payload: FamousClipCreate):
    """Register a known famous video/URL and flag matching candidates as POSSIBLE REPOST OF KNOWN VIDEO."""
    with get_db() as conn:
        try:
            cur = conn.execute(
                """
                INSERT INTO known_famous_clips (
                    title, platform, source_url, uploader, upload_date, event_name, transcript_fingerprint
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    payload.title.strip(),
                    payload.platform.strip().lower(),
                    payload.source_url.strip(),
                    payload.uploader.strip(),
                    payload.upload_date.strip(),
                    payload.event_name.strip(),
                    payload.transcript_fingerprint.strip(),
                ),
            )
            row = conn.execute(
                "SELECT * FROM known_famous_clips WHERE id = ?", (cur.lastrowid,)
            ).fetchone()
        except Exception as exc:
            raise HTTPException(status_code=409, detail=f"Famous clip already registered: {exc}") from exc

    # Re-flag matching candidates after committing the new famous clip
    with get_db() as conn:
        cands = conn.execute("SELECT id, title, original_url FROM discovery_candidates").fetchall()
        flagged = 0
        for c in cands:
            is_match, _ = check_known_famous_clips(title=c["title"], url=c["original_url"])
            if is_match:
                conn.execute(
                    """
                    UPDATE discovery_candidates
                    SET is_famous_repost = 1,
                        originality_status = 'Possible duplicate',
                        authenticity_status = 'Likely repost',
                        originality_score = 20.0,
                        final_score = ROUND(final_score * 0.5, 1),
                        updated_at = CURRENT_TIMESTAMP
                    WHERE id = ?
                    """,
                    (c["id"],),
                )
                flagged += 1

    log_activity("discovery", f"Added famous clip '{payload.title}' (flagged {flagged} candidates).")
    return {"famous_clip": dict(row), "flagged_candidates": flagged}


class ApifyRunRequest(BaseModel):
    actor_id: str
    input_payload: dict = {}
    platform_hint: str = "other"


class DocumentApproveRequest(BaseModel):
    urls: list[str]


@router.get("/apify/schema")
def apify_inspect_schema(actor_id: str = Query(...)):
    """Inspect a user-specified Apify actor's metadata before running."""
    return inspect_actor_schema(actor_id)


@router.post("/apify/run")
def apify_execute_actor(payload: ApifyRunRequest):
    """Run a user-configured Apify actor and pass results through Joseph Vijay relevance/duplicate filters."""
    run_res = run_apify_actor(payload.actor_id, payload.input_payload)
    imported = 0
    rejected = 0
    with get_db() as conn:
        for item in run_res.get("items", []):
            url = str(item.get("url") or item.get("videoUrl") or item.get("link") or "").strip()
            title = str(item.get("title") or item.get("text") or item.get("caption") or "").strip()
            if not url or not title:
                continue
            ext_id = str(item.get("id") or abs(hash(url)) % 10**10)
            created, row = _score_and_upsert_candidate(
                conn,
                platform=payload.platform_hint if payload.platform_hint in {"facebook", "youtube", "other"} else "other",
                external_video_id=ext_id,
                original_url=url,
                title=title,
                description=str(item.get("description") or ""),
                thumbnail_url=str(item.get("thumbnailUrl") or item.get("thumbnail") or ""),
                uploader_name=str(item.get("channelName") or item.get("author") or item.get("pageName") or ""),
                upload_date=str(item.get("date") or item.get("publishedAt") or ""),
                view_count=int(item["views"]) if isinstance(item.get("views"), int) else None,
                query_used=f"apify:{payload.actor_id}",
            )
            if created:
                if row["discovery_status"] == "rejected":
                    rejected += 1
                else:
                    imported += 1
    return {**run_res, "imported_relevant": imported, "rejected_irrelevant": rejected}


@router.get("/apify/runs")
def apify_runs_history():
    """List past Apify actor runs."""
    return {"runs": list_apify_runs()}


@router.post("/documents/upload")
async def upload_discovery_document(file: UploadFile = File(...)):
    """Upload PDF, DOCX, TXT, CSV, or XLSX and extract/classify video URLs."""
    content = await file.read()
    return parse_document_links(file.filename or "document.txt", content)


@router.get("/documents")
def get_discovery_documents():
    """List uploaded discovery documents and extracted link reports."""
    return {"documents": list_document_imports()}


@router.post("/documents/{doc_id}/approve")
def approve_document_links(doc_id: int, payload: DocumentApproveRequest):
    """Import approved document URLs into discovery_candidates (reference only, no download)."""
    import json as _json

    with get_db() as conn:
        doc = conn.execute("SELECT * FROM document_imports WHERE id = ?", (doc_id,)).fetchone()
        if not doc:
            raise HTTPException(status_code=404, detail="Document import record not found.")
        items = _json.loads(doc["items_json"] or "[]")
        item_map = {it["url"]: it for it in items}

        imported = 0
        for url in payload.urls:
            it = item_map.get(url)
            if not it or it.get("status") == "invalid":
                continue
            ext_id = it.get("external_video_id") or f"doc_{abs(hash(url)) % 10**10}"
            created, _ = _score_and_upsert_candidate(
                conn,
                platform=it["platform"] if it["platform"] in {"facebook", "youtube", "other"} else "other",
                external_video_id=ext_id,
                original_url=url,
                title=f"Imported from {doc['document_name']} ({it['platform']})",
                query_used=f"doc:{doc['document_name']}",
            )
            if created:
                imported += 1

    return {"doc_id": doc_id, "imported": imported}
