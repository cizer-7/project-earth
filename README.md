# 🌍 Project Earth — Setup Guide

## Requisitos previos

### 1. Instalar dependencias del sistema

Abre Terminal y ejecuta:

```bash
# Instalar Homebrew si no lo tienes
/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"

# Instalar ffmpeg (necesario para procesar audio)
brew install ffmpeg

# Instalar Python si no lo tienes
brew install python
```

### 2. Instalar paquetes Python

```bash
pip install yt-dlp faster-whisper notion-client
```

### 3. Configurar Notion

1. Ve a https://www.notion.so/my-integrations
2. Haz clic en **"New integration"**
3. Nombre: `Project Earth`
4. Copia el token (empieza con `secret_...`)
5. Ve a tu página de Notion **Project Earth**
6. Haz clic en los `...` (arriba derecha) → **Connections** → añade tu integración `Project Earth`
7. Añade el token a tu terminal:

```bash
# Añadir al ~/.zshrc para que persista
echo 'export NOTION_TOKEN="secret_TU_TOKEN_AQUI"' >> ~/.zshrc
source ~/.zshrc
```

### 4. Copiar el proyecto

```bash
# Crea una carpeta para el script
mkdir ~/project_earth
# Copia project_earth.py y CLAUDE.md ahí
```

---

## Cómo ejecutar

### Opción A — Con Claude Code (recomendado)

```bash
cd ~/project_earth
claude  # Abre Claude Code en esta carpeta
```

Luego di: **"Run the Project Earth pipeline"** y Claude Code lo hará todo automáticamente.

### Opción B — Solo el script (transcripción sin análisis)

```bash
cd ~/project_earth
python project_earth.py
```

---

## Primer test

Para probar que todo funciona con un solo vídeo antes de lanzar el pipeline completo:

```bash
python -c "
from project_earth import search_videos, download_audio, transcribe
videos = search_videos('David Grusch', 7)
print(f'Found {len(videos)} videos')
if videos:
    print(videos[0])
    audio = download_audio(videos[0])
    print(f'Audio: {audio}')
    transcript = transcribe(audio)
    print(transcript[:500])
"
```

---

## Estructura de notas en Obsidian

Cada nota se guarda en:
```
/Users/Gerard.Cizer/Documents/Obsidian/Project Earth/Interviews/
└── 2025-01-15 – David Grusch – Interview title here.md
```

Con esta estructura interna:
- 🎙️ Executive Summary
- 💡 Key Ideas & Concepts  
- 💬 Standout Quotes
- 📚 References & Resources
- 🧩 Connections to Project Earth
- 📝 Full Transcript

---

## Automatizar (ejecutar cada día a las 8am)

```bash
crontab -e
```

Añade esta línea:
```
0 8 * * * cd /Users/Gerard.Cizer/project_earth && python project_earth.py >> ~/project_earth.log 2>&1
```

---

## Troubleshooting

**"ffmpeg not found"** → `brew install ffmpeg`

**"No module named faster_whisper"** → `pip install faster-whisper`

**Notion error 401** → El token está mal o no has compartido la página con la integración

**Transcripción muy lenta** → Cambia `WHISPER_MODEL = "small"` en el script (menos preciso pero 3x más rápido)
