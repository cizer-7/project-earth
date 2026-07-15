"""
Step 1 — Hook Extractor
Scans knowledge base for high-virality content fragments.
Sources: blockquotes, claims, contradictions, key ideas.
"""
import re
import hashlib
from pathlib import Path
from datetime import datetime
from .models import get_db

import os as _os
INTERVIEWS_DIR = Path(_os.environ.get("PROJECT_EARTH_DIR", Path(__file__).parent.parent.parent)) / "Interviews"

# ── Viral Scoring Weights ────────────────────────────────────────────────────

CONTROVERSY_KEYWORDS = [
    "cover-up", "suppressed", "classified", "secret", "denied", "retaliation",
    "disinformation", "conspiracy", "whistleblower", "censored", "hidden",
    "black budget", "illegal", "unethical", "immoral", "lied", "fraud",
    "recovered", "crash", "retrieval", "non-human", "NHI", "spacecraft",
    "bodies", "pilots", "dead", "biological", "reverse engineer"
]

WONDER_KEYWORDS = [
    "consciousness", "dimension", "quantum", "telepathic", "psychic",
    "ancient", "pyramid", "DNA", "activation", "frequency", "vibration",
    "galactic", "cosmic", "interdimensional", "portal", "stargate",
    "remote viewing", "precognition", "out of body", "near death",
    "meditation", "enlightenment", "awakening", "transformation"
]

CREDIBLE_SPEAKERS = [
    "David Grusch", "Jacques Vallée", "Gary Nolan", "Avi Loeb",
    "Ross Coulthart", "Lue Elizondo", "Chris Bledsoe", "Diana Pasulka",
    "John Kiriakou", "Timothy Gallaudet", "Karl Nell", "Robert Bigelow",
    "Gregg Braden", "Robert Edward Grant"
]

def score_hook(text, speaker="", hook_type="quote"):
    """Score a text fragment for viral potential (0-100)."""
    score = 0
    text_lower = text.lower()

    # Controversy (+0-25)
    controversy_hits = sum(1 for kw in CONTROVERSY_KEYWORDS if kw.lower() in text_lower)
    score += min(25, controversy_hits * 5)

    # Wonder/fascination (+0-20)
    wonder_hits = sum(1 for kw in WONDER_KEYWORDS if kw.lower() in text_lower)
    score += min(20, wonder_hits * 4)

    # Specificity — names, dates, programs (+0-15)
    has_names = bool(re.search(r'[A-Z][a-z]+ [A-Z][a-z]+', text))
    has_dates = bool(re.search(r'\b(19|20)\d{2}\b', text))
    has_numbers = bool(re.search(r'\b\d+\b', text))
    score += (5 if has_names else 0) + (5 if has_dates else 0) + (5 if has_numbers else 0)

    # Speaker credibility (+0-15)
    if speaker in CREDIBLE_SPEAKERS:
        score += 15

    # Quotability — short, punchy, self-contained (+0-15)
    length = len(text)
    if length <= 150:
        score += 15
    elif length <= 280:
        score += 10
    elif length <= 500:
        score += 5

    # Hook type bonus
    if hook_type == "contradiction":
        score += 10  # Contradictions are inherently engaging
    elif hook_type == "claim":
        score += 5

    return min(100, score)


def extract_quotes_from_note(filepath):
    """Extract blockquotes and their speaker from a note file."""
    content = filepath.read_text(encoding="utf-8")
    hooks = []

    # Parse speaker from filename: "2026-04-20 – Speaker Name – Title.md"
    parts = filepath.stem.split(" – ")
    speaker = parts[1].strip() if len(parts) >= 2 else "Unknown"

    # Extract blockquotes: > "text" or > text
    quotes = re.findall(r'^>\s*["\u201c]?(.+?)["\u201d]?\s*$', content, re.MULTILINE)

    # Filter out attribution lines (lines starting with > —)
    for q in quotes:
        q = q.strip().strip('"').strip('\u201c').strip('\u201d').strip()
        if q.startswith("—") or q.startswith("–") or len(q) < 30:
            continue
        hooks.append({
            "text": q,
            "speaker": speaker,
            "source": filepath.name,
            "type": "quote"
        })

    # Extract Key Ideas (H3 under ## 💡 Key Ideas)
    ideas = re.findall(
        r'### (.+?)\n-\s*\*\*What it is\*\*:\s*(.+?)(?:\n-|\n##|\Z)',
        content, re.DOTALL
    )
    for title, desc in ideas:
        desc_clean = desc.strip().split('\n')[0].strip()
        if len(desc_clean) > 40:
            hooks.append({
                "text": f"{title.strip()}: {desc_clean}",
                "speaker": speaker,
                "source": filepath.name,
                "type": "idea"
            })

    return hooks


def extract_claims_from_db():
    """Pull claims from the database as hook candidates."""
    conn = get_db()
    claims = conn.execute("SELECT * FROM claims").fetchall()
    conn.close()

    hooks = []
    for c in claims:
        hooks.append({
            "text": c["claim_text"],
            "speaker": c["speaker"],
            "source": "",
            "type": "claim"
        })
    return hooks


def extract_contradictions_from_db():
    """Pull contradictions as debate-format hooks."""
    conn = get_db()
    query = """
        SELECT 
            c1.speaker AS speaker_a, c1.claim_text AS claim_a_text,
            c2.speaker AS speaker_b, c2.claim_text AS claim_b_text
        FROM contradictions contra
        JOIN claims c1 ON contra.claim_a_id = c1.id
        JOIN claims c2 ON contra.claim_b_id = c2.id
    """
    contras = conn.execute(query).fetchall()
    conn.close()

    hooks = []
    for c in contras:
        hook_text = (
            f'{c["speaker_a"]} says: "{c["claim_a_text"]}" '
            f'but {c["speaker_b"]} says: "{c["claim_b_text"]}"'
        )
        hooks.append({
            "text": hook_text,
            "speaker": f'{c["speaker_a"]} vs {c["speaker_b"]}',
            "source": "",
            "type": "contradiction"
        })
    return hooks


def extract_all_hooks():
    """Run full extraction pipeline and store in DB."""
    conn = get_db()
    all_hooks = []

    # 1. Quotes from notes
    if INTERVIEWS_DIR.exists():
        for note in INTERVIEWS_DIR.glob("*.md"):
            all_hooks.extend(extract_quotes_from_note(note))

    # 2. Claims from DB
    all_hooks.extend(extract_claims_from_db())

    # 3. Contradictions from DB
    all_hooks.extend(extract_contradictions_from_db())

    # Score and deduplicate
    inserted = 0
    for hook in all_hooks:
        hook_id = "hook_" + hashlib.md5(hook["text"][:100].encode()).hexdigest()[:10]
        viral_score = score_hook(hook["text"], hook["speaker"], hook["type"])

        # Skip low-scoring hooks
        if viral_score < 20:
            continue

        try:
            conn.execute("""
                INSERT OR IGNORE INTO video_candidates 
                (id, hook_text, speaker, source_note, hook_type, viral_score, status, created_at)
                VALUES (?, ?, ?, ?, ?, ?, 'candidate', ?)
            """, (
                hook_id,
                hook["text"],
                hook["speaker"],
                hook["source"],
                hook["type"],
                viral_score,
                datetime.now().isoformat()
            ))
            inserted += 1
        except Exception:
            pass

    conn.commit()
    conn.close()
    return inserted


def get_top_hooks(limit=50):
    """Return top hooks sorted by viral score."""
    conn = get_db()
    hooks = conn.execute(
        "SELECT * FROM video_candidates ORDER BY viral_score DESC LIMIT ?",
        (limit,)
    ).fetchall()
    conn.close()
    return [dict(h) for h in hooks]
