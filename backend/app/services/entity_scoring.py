"""Entity-aware query generator, Joseph Vijay relevance scoring, classification, authenticity, and ranking."""

from typing import Any
from app.services.gemini_ai import assess_candidate_with_gemini

ENGLISH_QUERIES = [
    '"Joseph Vijay"',
    '"Actor Joseph Vijay"',
    '"Thalapathy Vijay"',
    '"Actor Vijay" Tamil',
    '"Vijay" old interview',
    '"Joseph Vijay" rare interview',
    '"Vijay" early career interview',
    '"Vijay" old TV interview',
    '"Vijay" old speech',
    '"Vijay" old audio launch',
    '"Vijay" old press meet',
    '"Vijay" rare public appearance',
    '"Vijay" behind the scenes',
    '"Vijay" old event recording',
    '"Joseph Vijay" archive footage',
]

TAMIL_QUERIES = [
    "நடிகர் விஜய்",
    "ஜோசப் விஜய்",
    "தளபதி விஜய்",
    "விஜய் பழைய பேட்டி",
    "விஜய் அரிய காணொளி",
    "விஜய் பழைய நிகழ்ச்சி",
    "விஜய் பழைய பேச்சு",
    "விஜய் ஆரம்பகால பேட்டி",
]

EXCLUSION_KEYWORDS = [
    "vijay sethupathi",
    "vijaysethupathi",
    "vijay deverakonda",
    "vijay devarakonda",
    "vijayraj",
    "vijay raj",
    "vijay antony",
    "vijay yesudas",
    "vijay raghavendra",
    "vijayraghavendra",
    "vijay varma",
    "vijay raaz",
    "vijay gangawane",
    "super singer",
    "cooku with comali",
    "bigg boss tamil",
    "kalakka povathu yaaru",
    "star vijay",
    "vijay television",
    "neymar",
    "sunny leone",
    "super mario",
    "emraan hashmi",
    "bhuvan bam",
    "actor sumanth",
]

NOISE_CONTENT_KEYWORDS = [
    "lyric video",
    "full video song",
    "video song",
    "ringtone",
    "dubsmash",
    "recreated by",
    "hindi dubbed movie",
    "full movie",
    "bgm",
    "mashup",
    "remix",
    "status video",
    "whatsapp status",
]

SYNTHETIC_OR_ALTERED_KEYWORDS = [
    "ai voice",
    "ai generated",
    "deepfake",
    "voice clone",
    "fan made",
    "concept trailer",
    "parody",
    "spoof",
    "fake trailer",
]

CLASSIFICATIONS = [
    "Old interview",
    "Rare interview",
    "Public appearance",
    "Audio launch",
    "Press meet",
    "Stage speech",
    "Behind the scenes",
    "Television appearance",
    "Event recording",
    "Film-related promotional appearance",
    "Unclassified",
]


PRESENCE_CLASSES = [
    "ACTOR_VISIBLE",
    "ACTOR_MENTIONED_ONLY",
    "MOVIE_SCENE",
    "ARCHIVAL_EVENT",
    "FAN_EDIT",
    "UNRELATED",
    "UNCERTAIN",
]

DISCUSSION_ONLY_PHRASES = [
    "speaks about vijay",
    "talks about vijay",
    "about thalapathy vijay",
    "about actor vijay",
    "reacts to vijay",
    "reaction to vijay",
    "review of vijay",
    "journalist about vijay",
    "anchor about vijay",
    "debate on vijay",
    "tribute to vijay",
    "விஜய் பற்றி",
    "விஜய்யை பற்றி",
]


def classify_actor_presence_and_provenance(
    title: str,
    description: str = "",
    uploader: str = "",
    upload_date: str = "",
    transcript_text: str = "",
) -> tuple[str, str, str, str]:
    """Classify whether Joseph Vijay is actually present vs only discussed, plus provenance & event_date."""
    text = f"{title} {description} {transcript_text}".lower()
    up_l = (uploader or "").lower()

    # Extract earliest archival year mentioned in title/description as event_date
    years = sorted(int(y) for y in re.findall(r"\b(199\d|20[0-2]\d)\b", f"{title} {description}"))
    event_date = str(years[0]) if years else ""

    # Provenance classification
    if any(k in text for k in ("fan made", "tribute", "compilation", "mashup", "whatsapp status", "edits")):
        provenance = "Fan compilation"
    elif any(k in text for k in ("reupload", "re-upload", "repost")):
        provenance = "Re-upload"
    elif event_date and upload_date[:4].isdigit() and int(event_date) < int(upload_date[:4]) - 2:
        provenance = "Re-upload"
    elif any(k in up_l for k in ("tv", "sun tv", "jaya tv", "vijay tv", "vikatan", "galatta", "behindwoods", "official")):
        provenance = "Original upload"
    else:
        provenance = "Unknown provenance"

    # Presence classification
    for excl in EXCLUSION_KEYWORDS:
        if excl in text and "joseph vijay" not in text and "thalapathy vijay" not in text:
            return "UNRELATED", f"Excluded entity matched: '{excl}'", provenance, event_date

    if any(p in text for p in DISCUSSION_ONLY_PHRASES):
        return (
            "ACTOR_MENTIONED_ONLY",
            "Title/description indicates third-party discussion about Vijay rather than footage featuring him.",
            provenance,
            event_date,
        )

    if provenance == "Fan compilation":
        return "FAN_EDIT", "Fan compilation / edit indicators found.", provenance, event_date

    if any(k in text for k in ("movie scene", "climax scene", "comedy scene", "mass scene", "full movie")):
        return "MOVIE_SCENE", "Film scene metadata detected.", provenance, event_date

    if any(k in text for k in ("audio launch", "press meet", "stage speech", "event", "function", "public appearance")):
        return (
            "ARCHIVAL_EVENT",
            "Archival event/stage appearance metadata detected; visual confirmation required.",
            provenance,
            event_date,
        )

    if any(k in text for k in ("interview", "பேட்டி", "behind the scenes", "shooting spot", "rare video", "அரிய காணொளி")):
        return (
            "ACTOR_VISIBLE",
            "Interview/BTS/rare footage metadata indicates actor appearance; pending human visual confirmation.",
            provenance,
            event_date,
        )

    return "UNCERTAIN", "Insufficient metadata to confirm actor presence.", provenance, event_date


def generate_search_queries(include_tamil: bool = True) -> list[str]:
    """Return exact-phrase and entity-aware queries (never bare 'Vijay')."""
    queries = list(ENGLISH_QUERIES)
    if include_tamil:
        queries.extend(TAMIL_QUERIES)
    return queries


def classify_candidate_metadata(title: str, description: str = "") -> str:
    """Classify a candidate video into one of the standard DAASTER categories."""
    text = f"{title} {description}".lower()
    if any(k in text for k in ("audio launch", "music launch", "இசை வெளியீடு")):
        return "Audio launch"
    if any(k in text for k in ("press meet", "press conference", "media interaction", "பத்திரிகையாளர்")):
        return "Press meet"
    if any(k in text for k in ("behind the scenes", "making of", "shooting spot", "bts")):
        return "Behind the scenes"
    if any(k in text for k in ("rare interview", "unseen interview", "அரிய பேட்டி", "அரிய காணொளி")):
        return "Rare interview"
    if any(k in text for k in ("old tv", "television", "doordarshan", "sun tv", "jaya tv", "tv interview", "நிகழ்ச்சி")):
        return "Television appearance"
    if any(k in text for k in ("interview", "பேட்டி", "talk show", "exclusive")):
        return "Old interview"
    if any(k in text for k in ("speech", "பேச்சு", "addressed", "stage")):
        return "Stage speech"
    if any(k in text for k in ("event", "award", "function", "celebration", "silver jubilee")):
        return "Event recording"
    if any(k in text for k in ("promo", "promotional", "success meet", "teaser launch", "trailer launch")):
        return "Film-related promotional appearance"
    if any(k in text for k in ("public appearance", "spotted", "airport", "arrival", "visited")):
        return "Public appearance"
    return "Unclassified"


import re
from datetime import datetime

def classify_with_gemini_if_ambiguous(
    title: str,
    description: str,
    uploader: str,
    upload_date: str,
    current_class: str,
    fingerprint_summary: str = "",
) -> dict[str, Any] | None:
    """Use Google Gemini to classify ambiguous candidates from metadata/fingerprints only."""
    if current_class != "Unclassified":
        return None
    res = assess_candidate_with_gemini(
        title=title,
        description=description,
        uploader=uploader,
        upload_date=upload_date,
        allowed_classifications=CLASSIFICATIONS,
        fingerprint_summary=fingerprint_summary,
    )
    if not res:
        return None
    return res.model_dump()


def score_identity_relevance(
    title: str,
    description: str = "",
    uploader: str = "",
    query_used: str = "",
) -> tuple[float, str, list[str]]:
    """Compute Joseph Vijay identity relevance score (0-100) and diagnostic reasons."""
    text = f"{title} {description} {uploader}".lower()
    reasons: list[str] = []

    has_exact_joseph = "joseph vijay" in text or "ஜோசப் விஜய்" in text
    has_thalapathy = (
        "thalapathy vijay" in text
        or "ilayathalapathy vijay" in text
        or "தளபதி விஜய்" in text
    )
    has_actor_vijay = (
        "actor vijay" in text
        or "நடிகர் விஜய்" in text
        or ("thalapathy" in text and "vijay" in text)
        or ("kollywood" in text and "vijay" in text)
    )
    has_tamil_vijay = "விஜய்" in text

    # Hard exclusion check for other Vijays & unrelated TV/people
    for excl in EXCLUSION_KEYWORDS:
        if excl in text and not (has_exact_joseph or has_thalapathy):
            reasons.append(f"Excluded entity/programme matched: '{excl}'")
            return 10.0, "Reject", reasons

    if "vijay tv" in text and not (has_exact_joseph or has_thalapathy or has_actor_vijay):
        reasons.append("Unrelated Vijay TV reference without actor Joseph Vijay context")
        return 25.0, "Reject", reasons

    score = 0.0
    if has_exact_joseph:
        score += 55
        reasons.append("Exact Joseph Vijay name match")
    elif has_thalapathy:
        score += 50
        reasons.append("Thalapathy Vijay match")
    elif has_actor_vijay:
        score += 42
        reasons.append("Actor Vijay + Tamil cinema context")
    elif has_tamil_vijay:
        score += 38
        reasons.append("Tamil Vijay reference")
    elif "vijay" in text and any(
        ctx in text for ctx in ("tamil", "interview", "speech", "audio launch", "kollywood", "cinema")
    ):
        score += 32
        reasons.append("Vijay with Tamil/interview/event context")
    else:
        reasons.append("No reliable Joseph Vijay identity signals")
        return 15.0, "Reject", reasons

    # Positive context signals
    if any(ctx in text for ctx in ("tamil", "kollywood", "தமிழ்", "நடிகர்", "film", "cinema")):
        score += 18
        reasons.append("Tamil film context")
    if any(
        ctx in text
        for ctx in (
            "interview",
            "பேட்டி",
            "speech",
            "பேச்சு",
            "audio launch",
            "press meet",
            "rare",
            "அரிய",
            "archive",
            "early career",
            "behind the scenes",
            "public appearance",
        )
    ):
        score += 20
        reasons.append("Interview/speech/appearance context")
    if uploader and any(
        ch in uploader.lower()
        for ch in ("tv", "media", "cinema", "archive", "tamil", "news", "galatta", "behindwoods", "vikatan")
    ):
        score += 10
        reasons.append("Consistent media/archive uploader")

    # Noise penalties (music videos, ringtones, dubbed movies, fan edits)
    for noise in NOISE_CONTENT_KEYWORDS:
        if noise in text:
            score -= 35
            reasons.append(f"Non-interview/promotional noise: '{noise}'")
            break

    score = max(0.0, min(100.0, round(score, 1)))
    if score >= 90:
        tier = "Very strong match"
    elif score >= 80:
        tier = "Strong candidate requiring review"
    elif score >= 60:
        tier = "Uncertain; manual review"
    else:
        tier = "Reject"
    return score, tier, reasons


def check_authenticity(
    title: str,
    description: str = "",
    uploader: str = "",
    upload_date: str = "",
    is_famous_repost: bool = False,
) -> tuple[str, float, list[str]]:
    """Run authenticity & credibility heuristics. Returns (status, credibility_score, notes)."""
    text = f"{title} {description}".lower()
    notes: list[str] = []

    if any(k in text for k in SYNTHETIC_OR_ALTERED_KEYWORDS):
        notes.append("Contains synthetic/altered/fan-made indicator keywords.")
        if any(k in text for k in ("ai voice", "deepfake", "voice clone", "ai generated")):
            return "Possible synthetic content", 20.0, notes
        return "Possible altered content", 30.0, notes

    if is_famous_repost:
        notes.append("Matches known famous clip registry.")
        return "Likely repost", 45.0, notes

    # Check for suspicious year mismatch (e.g. claims 1995 but upload_date is 2025 with 'repost'/'shorts' etc.)
    years_in_title = [int(y) for y in re.findall(r"\b(199\d|20[0-2]\d)\b", title)]
    upload_year = None
    if upload_date and len(upload_date) >= 4 and upload_date[:4].isdigit():
        upload_year = int(upload_date[:4])

    credibility = 65.0
    if uploader:
        up_l = uploader.lower()
        if any(k in up_l for k in ("tv", "news", "vikatan", "galatta", "behindwoods", "cinema", "official", "archive")):
            credibility += 20.0
            notes.append("Established media or archive channel.")
        elif any(k in up_l for k in ("status", "bgm", "edits", "whatsapp", "reels")):
            credibility -= 25.0
            notes.append("Short-form repost/edit channel.")

    if years_in_title and upload_year and min(years_in_title) <= 2005 and upload_year >= 2020:
        notes.append(f"Claims archival year {min(years_in_title)} uploaded in {upload_year}; verify provenance.")
        return "Needs human verification", max(35.0, credibility - 15.0), notes

    if credibility >= 75:
        return "Source reasonably credible", min(100.0, credibility), notes
    if credibility >= 50:
        return "Source uncertain", credibility, notes
    return "Needs human verification", credibility, notes


def compute_metadata_quality(video_definition: str, duration_seconds: int | None) -> tuple[float, str]:
    """Assess metadata-only quality score without claiming unverified HD."""
    if video_definition == "hd":
        score = 80.0
        label = "YouTube metadata reports HD (unverified until source file inspected)"
    elif video_definition == "sd":
        score = 45.0
        label = "YouTube metadata reports SD"
    else:
        score = 55.0
        label = "Unknown (metadata only)"

    if duration_seconds is not None and duration_seconds < 20:
        score = max(20.0, score - 20.0)
    return score, label


def compute_historical_rarity(upload_date: str, view_count: int | None) -> float:
    """Prioritise older upload dates; do not treat low view count alone as proof of rarity."""
    score = 40.0
    if upload_date and len(upload_date) >= 4 and upload_date[:4].isdigit():
        yr = int(upload_date[:4])
        current_yr = datetime.now().year
        age = max(0, current_yr - yr)
        if age >= 12:
            score += 45.0
        elif age >= 7:
            score += 30.0
        elif age >= 3:
            score += 15.0
    if view_count is not None and view_count < 50_000:
        score += 10.0  # minor signal only, never standalone proof
    return min(100.0, score)


def compute_final_ranking(
    identity_score: float,
    source_credibility_score: float,
    quality_score: float,
    originality_score: float,
    historical_rarity_score: float,
    originality_status: str,
) -> tuple[float, str]:
    """Compute weighted discovery score: 35% identity, 20% credibility, 20% quality, 20% originality, 5% rarity."""
    if identity_score < 60 or originality_status == "Exact duplicate":
        return 0.0, "Rejected"

    weighted = (
        identity_score * 0.35
        + source_credibility_score * 0.20
        + quality_score * 0.20
        + originality_score * 0.20
        + historical_rarity_score * 0.05
    )
    weighted = round(weighted, 1)
    if weighted >= 90:
        cat = "Excellent candidate"
    elif weighted >= 80:
        cat = "Strong candidate"
    elif weighted >= 70:
        cat = "Review required"
    else:
        cat = "Do not prioritise"
    return weighted, cat
