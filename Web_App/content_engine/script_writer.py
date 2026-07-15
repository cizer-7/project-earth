"""
Step 2 — Script Writer
Transforms hook candidates into structured 30-60s video scripts.
Four formats: narrator, didyouknow, listicle, debate.
"""
from .models import get_db

SCRIPT_TEMPLATES = {
    "narrator": {
        "hook": "A former {role} just went on record with a statement that changes everything.",
        "develop": "{speaker} — {credential} — stated publicly: \"{hook_text}\"\n\nThis isn't speculation. This isn't a rumor. This is testimony from someone who had direct access to classified programs.\n\nThe implications are staggering: {implication}",
        "cta": "Follow for more revelations from the intelligence community. Part 2 drops tomorrow."
    },
    "didyouknow": {
        "hook": "Did you know that {short_claim}?",
        "develop": "According to {speaker}, {hook_text}\n\nThis was stated on the record, with legal protections in place.\n\n{context}",
        "cta": "Most people have no idea this exists. Follow to stay informed."
    },
    "listicle": {
        "hook": "3 things you didn't know about {topic}:",
        "develop": "Number one: {point_1}\n\nNumber two: {point_2}\n\nNumber three: {point_3}",
        "cta": "Which one shocked you the most? Comment below. Follow for more."
    },
    "debate": {
        "hook": "{speaker_a} says one thing. {speaker_b} says the opposite. Who's right?",
        "develop": "{speaker_a} claims: \"{claim_a}\"\n\nBut {speaker_b} counters: \"{claim_b}\"\n\nBoth are credible sources with insider access. The truth might be more complex than either side admits.\n\n{analysis}",
        "cta": "What do you think? Drop your take in the comments. Follow for the full breakdown."
    }
}


def choose_format(hook):
    """Auto-select the best script format based on hook type."""
    if hook["hook_type"] == "contradiction":
        return "debate"
    if hook["hook_type"] == "claim" and hook.get("viral_score", 0) > 60:
        return "narrator"
    if hook["hook_type"] == "idea":
        return "didyouknow"
    return "narrator"  # Default for quotes


def infer_role(speaker):
    """Infer the speaker's role for script framing."""
    roles = {
        "David Grusch": "intelligence officer",
        "Jacques Vallée": "scientist and UFO researcher",
        "Gary Nolan": "Stanford professor",
        "Ross Coulthart": "investigative journalist",
        "Lue Elizondo": "Pentagon official",
        "Chris Bledsoe": "UFO experiencer",
        "Diana Pasulka": "professor of religion",
        "John Kiriakou": "CIA officer",
        "Timothy Gallaudet": "rear admiral",
        "Karl Nell": "Army colonel",
        "Robert Bigelow": "aerospace billionaire",
        "Gregg Braden": "scientist and author",
        "Matt LaCroix": "ancient history researcher",
        "Billy Carson": "researcher and author",
        "Alex Ferrari": "filmmaker and host",
        "Bashar": "channeled entity",
        "Robert Edward Grant": "polymath and entrepreneur",
        "Jake Barber": "podcaster and researcher",
        "Jack Black": "actor and commentator",
        "Michael Herrera": "Marine veteran and whistleblower",
        "Matthew Sullivan": "UAP researcher",
        "Jeremy Corbell": "investigative filmmaker",
        "Hal Puthoff": "physicist and intelligence researcher",
    }
    return roles.get(speaker, "researcher")


def generate_script(hook, format_override=None):
    """Generate a full script from a hook candidate."""
    fmt = format_override or choose_format(hook)
    hook_text = hook["hook_text"]
    speaker = hook.get("speaker", "Unknown")
    role = infer_role(speaker)

    if fmt == "debate" and " vs " in speaker:
        # Parse debate format
        speakers = speaker.split(" vs ")
        parts = hook_text.split('" but ')
        claim_a = parts[0].split('says: "')[-1].strip('"') if len(parts) > 1 else hook_text[:len(hook_text)//2]
        claim_b = parts[-1].split('says: "')[-1].strip('"') if len(parts) > 1 else hook_text[len(hook_text)//2:]

        script = (
            f"[HOOK — 0-3s]\n"
            f"{speakers[0]} says one thing. {speakers[1]} says the opposite. Who's right?\n\n"
            f"[DEVELOP — 3-45s]\n"
            f"{speakers[0]} claims: \"{claim_a}\"\n\n"
            f"But {speakers[1]} counters: \"{claim_b}\"\n\n"
            f"Both are credible sources. The truth might be more complex than either side admits.\n\n"
            f"[CTA — 45-60s]\n"
            f"What do you think? Drop your take in the comments. Follow for the full breakdown."
        )
    elif fmt == "didyouknow":
        # Shorten for the hook
        short = hook_text[:80] + "..." if len(hook_text) > 80 else hook_text
        script = (
            f"[HOOK — 0-3s]\n"
            f"Did you know that {short.lower() if short[0].isupper() else short}\n\n"
            f"[DEVELOP — 3-45s]\n"
            f"According to {speaker}, {hook_text}\n\n"
            f"This is based on direct testimony and research.\n\n"
            f"[CTA — 45-60s]\n"
            f"Most people have no idea about this. Follow to stay informed."
        )
    else:  # narrator (default)
        script = (
            f"[HOOK — 0-3s]\n"
            f"A former {role} just went on record with something extraordinary.\n\n"
            f"[DEVELOP — 3-45s]\n"
            f"{speaker} stated: \"{hook_text}\"\n\n"
            f"This isn't speculation. This is direct testimony from someone with insider access.\n\n"
            f"[CTA — 45-60s]\n"
            f"Follow for more revelations. The truth is coming out."
        )

    # Estimate duration (~2.5 words per second for narration)
    word_count = len(script.split())
    est_duration = round(word_count / 2.5)

    return {
        "script_text": script,
        "script_format": fmt,
        "estimated_duration": min(60, max(30, est_duration)),
        "language": "en"
    }


def generate_script_for_hook(hook_id, format_override=None):
    """Generate and save script for a specific hook in the DB."""
    conn = get_db()
    hook = conn.execute("SELECT * FROM video_candidates WHERE id = ?", (hook_id,)).fetchone()
    if not hook:
        conn.close()
        return None

    result = generate_script(dict(hook), format_override)

    # Generate publishing metadata
    speaker = hook["speaker"]
    title = f"{speaker}: {hook['hook_text'][:60]}..."
    description = (
        f"🔍 {hook['hook_text'][:200]}\n\n"
        f"Source: Project Earth Intelligence Network\n"
        f"Speaker: {speaker}\n\n"
        f"#projectearth #disclosure #uap #consciousness #truth"
    )
    hashtags = "#projectearth #disclosure #uap #consciousness #intelligence #truth"

    conn.execute("""
        UPDATE video_candidates 
        SET script_text = ?, script_format = ?, language = ?,
            title = ?, description = ?, hashtags = ?,
            status = CASE WHEN status = 'candidate' THEN 'scripted' ELSE status END
        WHERE id = ?
    """, (
        result["script_text"], result["script_format"], result["language"],
        title, description, hashtags,
        hook_id
    ))
    conn.commit()
    conn.close()
    return result
