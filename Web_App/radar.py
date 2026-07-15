import os
import sqlite3
import json
from datetime import datetime
from pathlib import Path
from anthropic import Anthropic

BASE_DIR = Path(os.environ.get("PROJECT_EARTH_DIR", Path(__file__).parent.parent))
DB_PATH = BASE_DIR / "project_earth.db"

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

class RadarEngine:
    def __init__(self):
        self.anthropic = Anthropic(api_key=os.environ.get("ANTHROPIC_API_KEY"))

    def scan_topic(self, topic):
        """Cross-reference all claims for a specific topic."""
        conn = get_db()
        claims = conn.execute("SELECT * FROM claims WHERE topic = ?", (topic,)).fetchall()
        conn.close()

        if len(claims) < 2:
            return []

        # Format claims for Claude
        claims_text = []
        for c in claims:
            claims_text.append(f"ID: {c['id']} | Speaker: {c['speaker']} | Claim: {c['claim_text']} | Confidence: {c['confidence']}")

        claims_block = "\n".join(claims_text)

        system_prompt = """You are the Project Earth Contradiction Radar. 
Identify contradictions, inconsistencies, or narrative evolutions across different speakers' claims on a specific topic.
Return results as a JSON list of objects:
{
  "claim_a_id": "ID",
  "claim_b_id": "ID",
  "type": "contradiction|evolution|nuance",
  "severity": 1-10,
  "summary": "brief explanation of the conflict"
}
If no conflict is found, return an empty list []."""

        prompt = f"Topic: {topic}\n\nClaims:\n{claims_block}"

        try:
            response = self.anthropic.messages.create(
                model="claude-3-5-haiku-20241022",
                max_tokens=2048,
                system=system_prompt,
                messages=[{"role": "user", "content": prompt}]
            )
            
            # Extract JSON from response
            import re
            text = response.content[0].text
            match = re.search(r'\[.*\]', text, re.DOTALL)
            if match:
                results = json.loads(match.group(0))
                self.save_contradictions(results)
                return results
        except Exception as e:
            print(f"Error scanning topic {topic}: {e}")
        
        return []

    def save_contradictions(self, results):
        conn = get_db()
        for res in results:
            # Generate a stable ID based on claim IDs
            cid = f"{res['claim_a_id']}_{res['claim_b_id']}"
            conn.execute("""
                INSERT OR IGNORE INTO contradictions (id, claim_a_id, claim_b_id, type, severity, summary, detected_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (cid, res['claim_a_id'], res['claim_b_id'], res['type'], res['severity'], res['summary'], datetime.now().isoformat()))
        conn.commit()
        conn.close()

    def rebuild_all(self):
        """Scan all topics with multiple claims."""
        conn = get_db()
        topics = conn.execute("SELECT topic, COUNT(*) as count FROM claims GROUP BY topic HAVING count > 1").fetchall()
        conn.close()

        total = 0
        for row in topics:
            print(f"📡 Scanning topic: {row['topic']}...")
            found = self.scan_topic(row['topic'])
            total += len(found)
        
        return total

def sync_claims_from_notes():
    """Parse all Markdown notes and extract JSON claims block."""
    conn = get_db()
    OBSIDIAN_INTERVIEWS = BASE_DIR / "Interviews"
    
    notes = list(OBSIDIAN_INTERVIEWS.glob("*.md"))
    new_claims = 0

    for note_path in notes:
        content = note_path.read_text(errors="ignore")
        # Find JSON block
        import re
        match = re.search(r'## 🎯 RADAR CLAIMS \(JSON\)\s+.*?```json\s+(.*?)```', content, re.DOTALL)
        if not match:
            continue
        
        try:
            claims_data = json.loads(match.group(1))
            # Get source_id from filename or frontmatter
            source_id = note_path.stem # Default to filename stem
            speaker = ""
            
            # Extract speaker from frontmatter
            fm_match = re.search(r'^---.*?speaker:\s+"?\[\[(.*?)\]\]"?.*?---', content, re.DOTALL)
            if fm_match:
                speaker = fm_match.group(1)

            for c in claims_data:
                # Generate unique claim ID
                claim_id = f"c_{abs(hash(c['claim'])) % 1000000}_{source_id[:40]}"
                conn.execute("""
                    INSERT OR IGNORE INTO claims (id, source_id, speaker, claim_text, topic, date, confidence, extracted_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """, (claim_id, source_id, speaker, c['claim'], c['topic'], "", c.get('confidence', 0.8), datetime.now().isoformat()))
                new_claims += 1
        except Exception as e:
            print(f"Error parsing claims in {note_path.name}: {e}")

    conn.commit()
    conn.close()
    return new_claims
