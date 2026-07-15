# Project Earth — Claude Code Instructions

## What this project does
Daily pipeline that:
1. Searches YouTube for new podcast/interview videos from a list of researchers
2. Downloads the audio
3. Transcribes it locally using Whisper (runs on Apple Silicon)
4. You (Claude Code) analyze the transcript and produce structured Markdown
5. Saves the note to Obsidian and Notion

## How to run the full pipeline

```bash
python project_earth.py
```

## Your role as Claude Code

When the script produces a prompt file at `/tmp/project_earth_audio/<video_id>_prompt.txt`, you should:

1. **Read the prompt file**
2. **Analyze the transcript** following the structure in the prompt
3. **Generate the full Markdown note**
4. **Save it to Obsidian** using `save_to_obsidian()` from the script
5. **Save it to Notion** using `save_to_notion()` from the script

### To process a single prompt file manually:
```bash
# Read the prompt
cat /tmp/project_earth_audio/<video_id>_prompt.txt

# Then generate the structured note and save it
python -c "
from project_earth import save_to_obsidian, save_to_notion
import json

video = json.loads(open('/tmp/project_earth_audio/<video_id>_meta.json').read())
content = '''<YOUR GENERATED MARKDOWN HERE>'''
save_to_obsidian(video, content)
save_to_notion(video, content)
"
```

## Environment variables needed

```bash
export NOTION_TOKEN="your_notion_integration_token"
```

### How to get your Notion token:
1. Go to https://www.notion.so/my-integrations
2. Create a new integration called "Project Earth"
3. Copy the token (starts with `secret_...`)
4. Share your Project Earth Notion page with this integration
5. Add the token to your ~/.zshrc: `export NOTION_TOKEN="secret_..."`

## Running daily automatically (optional)

Add to crontab to run every morning at 8am:
```bash
crontab -e
# Add this line:
0 8 * * * cd /path/to/project_earth && python project_earth.py >> ~/project_earth.log 2>&1
```

## File structure

```
project_earth/
├── project_earth.py      ← Main script
├── CLAUDE.md             ← These instructions
└── README.md             ← Setup guide

/tmp/project_earth_audio/ ← Temporary audio files (auto-deleted after transcription)
~/.project_earth_cache.json ← Tracks already-processed videos

Obsidian vault:
/Users/Gerard.Cizer/Documents/Obsidian/Project Earth/
└── Interviews/
    └── 2025-01-15 – David Grusch – Interview title.md
```

## Analysis quality guidelines

When analyzing transcripts, focus on:
- **UAP/UFO themes**: craft, phenomena, government programs, whistleblowers
- **Consciousness**: non-ordinary states, NDE, remote viewing, psychic phenomena  
- **Ancient civilizations**: suppressed history, lost technology, mythological parallels
- **Non-human intelligence**: contact experiences, communication, intentions
- **Systemic patterns**: who controls information, why it's suppressed, cui bono

Always look for **connections between speakers** — when two different guests mention the same person, place, program, or concept, that's a high-signal node for the Project Earth knowledge graph.
