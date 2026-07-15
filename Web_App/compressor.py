#!/usr/bin/env python3
"""
Compression utilities for Project Earth.
- Headroom for structured/tool outputs (JSON, logs, code)
- Transcript-aware compression for plain text transcripts
"""

import re


def compress_transcript(text, target_ratio=0.5, min_length=80000):
    """Compress a transcript if it exceeds min_length chars. Returns (compressed_text, stats)."""
    if len(text) <= min_length:
        return text, {"original": len(text), "compressed": len(text), "ratio": 0.0}

    original_len = len(text)
    compressed = _compress_prose(text)
    ratio = round((1 - len(compressed) / original_len) * 100, 1)
    return compressed, {"original": original_len, "compressed": len(compressed), "ratio": ratio}


def compress_tool_output(text):
    """Compress structured tool output (JSON, logs) using Headroom. Returns compressed string."""
    try:
        from headroom import compress
        messages = [{"role": "assistant", "content": [{"type": "tool_use", "name": "x", "input": {}}]},
                    {"role": "user", "content": [{"type": "tool_result", "content": text}]}]
        result = compress(messages)
        return result.messages[1]["content"][0]["content"]
    except Exception:
        return text


def _compress_prose(text):
    """Compress prose/transcript by removing filler words, collapsing whitespace."""
    # Split into paragraphs (double newline) to preserve structure
    paragraphs = re.split(r"\n{2,}", text)
    out = []
    for para in paragraphs:
        lines = para.split("\n")
        compressed_lines = []
        for line in lines:
            stripped = line.strip()
            if not stripped:
                continue
            compressed = _remove_fillers(stripped)
            compressed = re.sub(r"\s{2,}", " ", compressed).strip()
            if compressed:
                compressed_lines.append(compressed)
        if compressed_lines:
            out.append("\n".join(compressed_lines))
    return "\n\n".join(out)


FILLER_PHRASES = [
    r"\bum\b",
    r"\buh\b",
    r"\ber\b",
    r"\bah\b",
    r"\byou know\b",
    r"\bI mean\b",
    r"\bbasically\b",
    r"\bactually\b",
    r"\bright\?\s*",
    r"\bokay\?\s*",
    r"\byeah\.?\s*",
    r"\bso,?\s+(?=the thing|if you|at the|to be|when you)",
    r"\bwell,?\s+(?=the thing|if you|at the|to be|when you)",
    r"\bkind of\b",
    r"\bsort of\b",
    r"\bmore or less\b",
    r"\bif you will\b",
    r"\bat the end of the day\b",
    r"\bto be honest\b",
    r"\bhonestly,?\s*",
    r"\bthe thing is,?\s*",
]


def _remove_fillers(text):
    """Remove common filler words/phrases from a line."""
    for pattern in FILLER_PHRASES:
        text = re.sub(pattern, "", text, flags=re.IGNORECASE)
    return text.strip()
