import feedparser
import trafilatura
import fitz # PyMuPDF
from pathlib import Path
import requests
from datetime import datetime
import re

class SourceAdapter:
    def get_metadata(self, source_input):
        raise NotImplementedError

    def get_content(self, source_input):
        raise NotImplementedError

class RSSAdapter(SourceAdapter):
    def get_latest_episodes(self, feed_url, limit=5):
        feed = feedparser.parse(feed_url)
        episodes = []
        for entry in feed.entries[:limit]:
            # Try to find audio enclosure
            audio_url = None
            if hasattr(entry, 'enclosures'):
                for enc in entry.enclosures:
                    if 'audio' in enc.type:
                        audio_url = enc.href
                        break
            
            if not audio_url and hasattr(entry, 'links'):
                 for link in entry.links:
                    if 'audio' in link.get('type', ''):
                        audio_url = link.href
                        break

            episodes.append({
                "id": entry.get("id", entry.link),
                "title": entry.title,
                "url": entry.link,
                "audio_url": audio_url,
                "upload_date": datetime(*entry.published_parsed[:6]).strftime("%Y%m%d") if hasattr(entry, 'published_parsed') else datetime.now().strftime("%Y%m%d"),
                "channel": feed.feed.title if hasattr(feed.feed, 'title') else "Podcast"
            })
        return episodes

class ArticleAdapter(SourceAdapter):
    def extract(self, url):
        downloaded = trafilatura.fetch_url(url)
        content = trafilatura.extract(downloaded, include_comments=False, include_tables=True)
        metadata = trafilatura.extract_metadata(downloaded)
        
        return {
            "content": content,
            "title": metadata.title if metadata and metadata.title else "Web Article",
            "author": metadata.author if metadata and metadata.author else "Unknown",
            "date": metadata.date if metadata and metadata.date else datetime.now().strftime("%Y-%m-%d"),
            "url": url
        }

class PDFAdapter(SourceAdapter):
    def extract(self, file_path):
        doc = fitz.open(file_path)
        text = ""
        for page in doc:
            text += page.get_text()
        
        metadata = doc.metadata
        title = metadata.get('title') or Path(file_path).stem
        author = metadata.get('author') or "Unknown"
        
        return {
            "content": text,
            "title": title,
            "author": author,
            "filename": Path(file_path).name
        }

class DocumentAdapter(SourceAdapter):
    SUPPORTED = {
        '.docx', '.pptx', '.xlsx', '.xls', '.csv', '.json', '.xml',
        '.html', '.htm', '.epub', '.ipynb', '.msg', '.zip',
        '.png', '.jpg', '.jpeg', '.gif', '.bmp', '.tiff', '.webp',
        '.pdf', '.md', '.txt', '.rtf',
    }

    def __init__(self):
        from markitdown import MarkItDown
        self.md = MarkItDown()

    def extract(self, file_path):
        p = Path(file_path)
        result = self.md.convert(str(p))
        title = p.stem
        return {
            "content": result.text_content,
            "title": title,
            "filename": p.name,
        }
