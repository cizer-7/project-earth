import sqlite3
import json
from datetime import datetime
from pathlib import Path

import os
BASE_DIR = Path(os.environ.get("PROJECT_EARTH_DIR", Path(__file__).parent.parent))
DB_PATH = BASE_DIR / "project_earth.db"

def insert_contradiction(ca, cb, type, severity, summary):
    conn = sqlite3.connect(DB_PATH)
    cid = f"{ca}_{cb}"[:100]
    conn.execute("""
        INSERT OR REPLACE INTO contradictions (id, claim_a_id, claim_b_id, type, severity, summary, detected_at, status)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """, (cid, ca, cb, type, severity, summary, datetime.now().isoformat(), 'open'))
    conn.commit()
    conn.close()
    print(f"✅ Inserted {type}: {summary[:50]}...")

# 1. Kirkpatrick vs Gallaudet (Integrity conflict)
insert_contradiction(
    "c_816037_2026-05-04 – Timothy Gallaudet – Tim Gal",
    "c_486220_2026-05-04 – Timothy Gallaudet – Tim Gal",
    "contradiction", 10,
    "Admiral Gallaudet identifies a pattern of deceptive testimony by Sean Kirkpatrick regarding personal associations and official meetings."
)

# 2. Suppression Mechanics (Active vs Passive)
insert_contradiction(
    "c_856628_2026-05-04 – Timothy Gallaudet – Gallaud",
    "c_385826_2026-05-04 – Chris Ramsay – The DANGEROU",
    "evolution", 7,
    "The transition from active media exclusion by AARO to passive pacification of Congressional leaders using classified 'snippets'."
)

# 3. ET Benevolence vs Human Factional Violence
insert_contradiction(
    "c_578504_2026-05-04 – Darryl Anka – 2026–2027 OPE",
    "c_294981_2026-05-04 – Chris Ramsay – The DANGEROU",
    "nuance", 8,
    "Contrasts the 'whole-systems' benevolence of NHI with the extreme lethal violence of human corporate gatekeepers protecting ET tech."
)

# 4. Ancient History Convergence
insert_contradiction(
    "c_183327_2026-05-04 – Matt LaCroix – Ancient Code",
    "c_280971_2026-05-04 – Darius J. Wright – Darius J",
    "nuance", 5,
    "Both independent sources identify a pre-reset era where physical temples functioned as dimensional gateways."
)

print("\n🚀 Manual Radar injection complete!")
