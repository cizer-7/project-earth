#!/usr/bin/env python3
"""
Community Monitor — scans Reddit, HN, and web for UAP/UFO discussions.
Inspired by last30days-skill but self-contained for the web dashboard.
"""

import json
import sqlite3
import hashlib
import re
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import URLError

BASE_DIR = Path(__file__).resolve().parent.parent
DB_PATH = BASE_DIR / "project_earth.db"

DEFAULT_TOPICS = [
    "UAP disclosure",
    "David Grusch",
    "non-human intelligence",
    "UFO whistleblower",
    "crash retrieval program",
    "AARO report",
    "UAP Congress hearing",
]

USER_AGENT = "ProjectEarth/1.0 (Research Bot)"


def _db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_community_db():
    conn = _db()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS community_posts (
            id TEXT PRIMARY KEY,
            source TEXT,
            title TEXT,
            url TEXT,
            author TEXT,
            content TEXT,
            score INTEGER DEFAULT 0,
            comments INTEGER DEFAULT 0,
            topic TEXT,
            discovered_at TEXT,
            linked_source_id TEXT,
            linked_entity TEXT
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS community_topics (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            topic TEXT UNIQUE,
            added_at TEXT,
            active INTEGER DEFAULT 1
        )
    """)
    conn.commit()
    conn.close()


def _store_post(post):
    conn = _db()
    conn.execute("""
        INSERT OR REPLACE INTO community_posts
        (id, source, title, url, author, content, score, comments, topic, discovered_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (post["id"], post["source"], post["title"], post["url"],
          post.get("author", ""), post.get("content", ""),
          post.get("score", 0), post.get("comments", 0),
          post.get("topic", ""), datetime.now().isoformat()))
    conn.commit()
    conn.close()


def _fetch_json(url):
    req = Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urlopen(req, timeout=15) as resp:
            return json.loads(resp.read().decode())
    except Exception:
        return None


# ── Reddit ────────────────────────────────────────────────────────────────────

def scan_reddit(topic, limit=10):
    """Search Reddit via old.reddit.com RSS feeds (no API key needed)."""
    import xml.etree.ElementTree as ET
    query = topic.replace(" ", "+")
    url = f"https://www.reddit.com/search.rss?q={query}&sort=new&t=month&limit={limit}"
    req = Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urlopen(req, timeout=15) as resp:
            xml_data = resp.read().decode()
    except Exception:
        return []

    # Parse Atom feed
    try:
        root = ET.fromstring(xml_data)
    except ET.ParseError:
        return []

    ns = {"atom": "http://www.w3.org/2005/Atom"}
    posts = []
    for entry in root.findall("atom:entry", ns):
        title_el = entry.find("atom:title", ns)
        link_el = entry.find("atom:link", ns)
        author_el = entry.find("atom:author/atom:name", ns)
        content_el = entry.find("atom:content", ns)

        title = title_el.text if title_el is not None else ""
        link = link_el.get("href", "") if link_el is not None else ""
        author = author_el.text if author_el is not None else ""
        content = content_el.text if content_el is not None else ""
        # Strip HTML tags from content
        content = re.sub(r"<[^>]+>", "", content)[:500]

        post_id = hashlib.md5(link.encode()).hexdigest()[:12]
        posts.append({
            "id": f"reddit_{post_id}",
            "source": "reddit",
            "title": title,
            "url": link,
            "author": author,
            "content": content,
            "score": 0,
            "comments": 0,
            "topic": topic,
        })
    return posts


# ── Hacker News ───────────────────────────────────────────────────────────────

def scan_hn(topic, limit=10):
    """Search Hacker News via Algolia API."""
    query = topic.replace(" ", "%20")
    url = f"https://hn.algolia.com/api/v1/search_by_date?query={query}&tags=story&hitsPerPage={limit}"
    data = _fetch_json(url)
    if not data or "hits" not in data:
        return []

    posts = []
    for hit in data["hits"]:
        post_id = hashlib.md5((hit.get("url", "") or hit.get("story_text", "")).encode()).hexdigest()[:12]
        posts.append({
            "id": f"hn_{post_id}",
            "source": "hn",
            "title": hit.get("title", ""),
            "url": hit.get("url", f"https://news.ycombinator.com/item?id={hit.get('objectID', '')}"),
            "author": hit.get("author", ""),
            "content": (hit.get("story_text") or "")[:500],
            "score": hit.get("points", 0),
            "comments": hit.get("num_comments", 0),
            "topic": topic,
        })
    return posts


# ── Web (Brave fallback) ─────────────────────────────────────────────────────

def scan_web(topic, limit=5):
    """Search web via Brave Search API (if BRAVE_API_KEY is set) or return empty."""
    import os
    api_key = os.environ.get("BRAVE_API_KEY")
    if not api_key:
        return []

    query = topic.replace(" ", "%20")
    url = f"https://api.search.brave.com/res/v1/web/search?q={query}&count={limit}&freshness=pw"
    req = Request(url, headers={
        "Accept": "application/json",
        "X-Subscription-Token": api_key,
        "User-Agent": USER_AGENT,
    })
    try:
        with urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode())
    except Exception:
        return []

    posts = []
    for r in data.get("web", {}).get("results", [])[:limit]:
        post_id = hashlib.md5(r.get("url", "").encode()).hexdigest()[:12]
        posts.append({
            "id": f"web_{post_id}",
            "source": "web",
            "title": r.get("title", ""),
            "url": r.get("url", ""),
            "author": r.get("meta_url", {}).get("hostname", ""),
            "content": r.get("description", "")[:500],
            "score": 0,
            "comments": 0,
            "topic": topic,
        })
    return posts


# ── Main scan ─────────────────────────────────────────────────────────────────

def scan_topic(topic):
    """Scan all sources for a topic and store results."""
    posts = []
    posts.extend(scan_reddit(topic))
    posts.extend(scan_hn(topic))
    posts.extend(scan_web(topic))
    for post in posts:
        _store_post(post)
    return posts


def scan_all():
    """Scan all active topics."""
    conn = _db()
    topics = [r["topic"] for r in conn.execute("SELECT topic FROM community_topics WHERE active = 1").fetchall()]
    conn.close()

    if not topics:
        # Initialize with defaults
        for t in DEFAULT_TOPICS:
            add_topic(t)
        topics = DEFAULT_TOPICS

    total = 0
    for topic in topics:
        posts = scan_topic(topic)
        total += len(posts)
    return total


def add_topic(topic):
    conn = _db()
    conn.execute("INSERT OR IGNORE INTO community_topics (topic, added_at) VALUES (?, ?)",
                 (topic, datetime.now().isoformat()))
    conn.commit()
    conn.close()


def remove_topic(topic):
    conn = _db()
    conn.execute("UPDATE community_topics SET active = 0 WHERE topic = ?", (topic,))
    conn.commit()
    conn.close()


def get_posts(source=None, topic=None, limit=50):
    conn = _db()
    q = "SELECT * FROM community_posts WHERE 1=1"
    params = []
    if source:
        q += " AND source = ?"
        params.append(source)
    if topic:
        q += " AND topic = ?"
        params.append(topic)
    q += " ORDER BY discovered_at DESC LIMIT ?"
    params.append(limit)
    rows = conn.execute(q, params).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_topics():
    conn = _db()
    rows = conn.execute("SELECT * FROM community_topics WHERE active = 1 ORDER BY topic").fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_stats():
    conn = _db()
    stats = {
        "total_posts": conn.execute("SELECT COUNT(*) FROM community_posts").fetchone()[0],
        "by_source": {},
        "by_topic": {},
    }
    for row in conn.execute("SELECT source, COUNT(*) as cnt FROM community_posts GROUP BY source"):
        stats["by_source"][row["source"]] = row["cnt"]
    for row in conn.execute("SELECT topic, COUNT(*) as cnt FROM community_posts GROUP BY topic ORDER BY cnt DESC"):
        stats["by_topic"][row["topic"]] = row["cnt"]
    conn.close()
    return stats


if __name__ == "__main__":
    init_community_db()
    print("Scanning community...")
    total = scan_all()
    print(f"Found {total} posts")
    stats = get_stats()
    print(json.dumps(stats, indent=2))
