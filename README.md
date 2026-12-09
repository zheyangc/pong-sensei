# 🏓 Pong-Sensei

**AI-Assisted Table Tennis Match Review & Tactical Coach**  
乒乓球自动去死球 · 60 秒极速复盘打标 · 证据化 AI 战术报告

Pong-Sensei is a full-stack web app (Next.js + FastAPI + SQLite + Google Gemini Interactions API) designed for intermediate and competitive amateur table tennis players (USATT / Kaiqiu 1200–2000) who film their league or club matches and want fast, accurate, low-cost tactical review.

---

## ✨ Key Features

- **Ultra-Low-Cost Dead-Time Removal (`gemini-3.5-flash-lite`)**
  - Automatically removes ~60–70% of dead ball-picking / towel-break time and detects active rally intervals at `1 fps`.
  - Automatically chunks long Best-of-5 match recordings (10–25+ min) into overlapping 5-minute windows to prevent timestamp drift and auto-suggests **New Game** dividers on >45s gaps.
- **Automatic Proxy Compression for Large Phone Recordings**
  - Browser playback streams your original high-FPS recording (`MP4` / `MOV` / `WebM`) directly with HTTP Range seeking.
  - Local files over 50 MB (including multi-GB 4K/1080p 60fps iPhone `.MOV` files) are automatically compressed locally into a lightweight `360p @ 1.5fps` mono-audio proxy (with Apple Silicon `videotoolbox` hardware decoding on macOS) before Gemini upload — eliminating `413 Media is too large` errors and accelerating uploads by ~50x.
- **TikTok-Style 60-Second Rapid Review & Tagging (100% Accurate)**
  - Seamless pure-rally playback for both **local videos** (`<video>`) and **public YouTube URLs** (YouTube IFrame Player).
  - 2-step keyboard/click tagging (`W`/`L` + quick reason `1`–`6`), automatic table tennis serve-rotation rules (switch every 2 points; every 1 point at 10–10 deuce), 1-click Game Dividers (`N`), and free browser Web Speech API voice notes (`V`).
  - Filter and binge-watch **Pure Rally Reel** or **Lost Points Only** without waiting for video re-encoding.
- **Live Multi-Game Stats & Evidence-Backed AI Coach Report (`gemini-4-hydrogen`)**
  - Deterministic Python statistics (zero LLM arithmetic hallucination): per-game scores, score-differential trend curves, serve/receive win rates, and loss/win reason breakdowns.
  - Text-only `gemini-4-hydrogen` tactical report citing clickable `[#rally_no]` anchors that immediately jump and loop that exact rally in the video player, plus Markdown export.
- **Bilingual UI & Reports**: 1-click `中文 / EN` switcher.

---

## 💰 Unit Economics (Target: < $1 per League Night)

| Workload | Stage 1 Segmentation (`gemini-3.5-flash-lite`) | Rapid Tagging & Voice Notes | Stage 3 Tactical Report (`gemini-4-hydrogen`, text-only) | Estimated Total |
| :--- | :---: | :---: | :---: | :---: |
| Single Game (~3 min) | ~$0.005 | $0 | ~$0.005 | **~$0.01** |
| Best-of-5 Match (~15 min) | ~$0.025 | $0 | ~$0.010 | **~$0.035** |
| Full League Night (5 matches / 25 games) | ~$0.125 | $0 | ~$0.050 | **~$0.18** |

---

## 🏗 Architecture

```text
pong-sensei/
├── docs/
│   └── mvp-requirements.md       # Full v0.2 Product Requirements Document (PRD)
├── backend/
│   ├── pyproject.toml            # Python 3.11+ package (FastAPI, google-genai>=3.5, imageio-ffmpeg)
│   ├── .env.example              # GEMINI_API_KEY configuration template
│   ├── pong_sensei/
│   │   ├── api.py                # FastAPI REST API + HTTP Range video streaming + background tasks
│   │   ├── db.py                 # SQLite WAL repository (matches, rallies, reports)
│   │   ├── gemini_pipeline.py    # Gemini Interactions API (Flash-Lite chunked segmentation + Gemini 4 report)
│   │   ├── media.py              # Duration probing + 360p/1.5fps proxy compression (VideoToolbox/CPU)
│   │   ├── stats.py              # Deterministic multi-game stats & official serve-rotation engine
│   │   ├── prompts.py            # Bilingual prompt builders
│   │   ├── renderer.py           # Bilingual Markdown report exporter
│   │   ├── models.py             # Pydantic domain schemas
│   │   └── cli.py                # CLI (`pong-sensei segment`, `pong-sensei serve`)
│   └── tests/                    # Pytest unit & FastAPI integration suite
└── frontend/                     # Next.js 15 App Router + TypeScript + Tailwind CSS + Recharts
    └── src/
        ├── app/                  # Home match library & `/matches/[id]` interactive workspace
        ├── components/           # DualVideoPlayer, RapidTaggingPanel, StatsDashboard, TacticalReportPanel
        └── lib/                  # Typed API client, i18n dictionary, domain types
```

---

## 🚀 Quick Start

### Prerequisites
- Python 3.11+
- Node.js 20+
- A Gemini API Key from [Google AI Studio](https://aistudio.google.com/api-keys)

### 1. Start the FastAPI Backend (`http://127.0.0.1:8000`)

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"

cp .env.example .env
# Edit backend/.env and set GEMINI_API_KEY=your_api_key

pong-sensei serve --reload
```

### 2. Start the Next.js Frontend (`http://localhost:3000`)

```bash
cd frontend
npm install
npm run dev
```

Open [http://localhost:3000](http://localhost:3000) to upload a match recording (`MP4`/`MOV`/`WebM`) or paste a public YouTube URL.

---

## ⌨️ Rapid Tagging Shortcuts

| Key | Action |
| :---: | :--- |
| `W` / `L` | Mark **I Won** / **I Lost** |
| `1` – `6` | Pick quick reason tag & auto-advance to next rally |
| `Space` | Skip reason tag & jump to next rally |
| `V` | Start / stop free browser voice note (Web Speech API) |
| `R` | Replay current rally |
| `←` / `→` | Previous / Next rally |
| `N` | Toggle **New Game** divider before current rally |
| `X` | Delete false-positive rally |

---

## 🧪 CLI & Tests

### Benchmark Flash-Lite Segmentation via CLI
```bash
source backend/.venv/bin/activate
pong-sensei segment \
  --url "https://www.youtube.com/watch?v=YOUR_VIDEO_ID" \
  --start 00:00 --end 03:20
```

### Run Backend Tests & Frontend Build Check
```bash
# Backend unit & API integration tests
cd backend && source .venv/bin/activate && pytest -v

# Frontend TypeScript & production build check
cd frontend && npm run build
```

---

## 📄 Documentation
- Full MVP Requirements & Design Notes: [`docs/mvp-requirements.md`](docs/mvp-requirements.md)
