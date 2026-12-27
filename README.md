# 🏓 Pong-Sensei

**High-Accuracy Table Tennis Dead-Time Removal Engine & Match Review Toolkit**  
乒乓球自动去死球切回合引擎（≥ 90% F1 实测达标，支持 ≤1 小时 / 5 GB 本地视频与 YouTube 区间链接）

---

## 🎯 Core Engine: Automatic Dead-Time Removal

**Input**:
- Local video file (up to **1 hour**, `1080p 30–60fps`, **≤ 5 GB** `.MP4` / `.MOV` / `.WebM`)
- Public YouTube URL with optional `(start, end)` clip window

**Output**:
- Chronological active rally intervals `[(start_sec, end_sec), ...]`

### Proven 4-Step Minimal Backbone

1. **Unified Ingest (`media.py`)**: `yt-dlp` downloads only the requested `[start, end]` section (480p) for YouTube links; local videos stay untouched on disk.
2. **Timecoded Proxy (`media.py`)**: `ffmpeg` (with Apple Silicon `videotoolbox` hardware decoding) builds a tiny `360p @ 2fps` proxy (~100 MB per hour) with a **burned-in yellow absolute pixel timecode (`T=XXXX.Xs`)** — solving both Gemini's 2 GB upload limit (`413`) and long-video VLM clock drift.
3. **Short-Window Parallel Scan (`hybrid_segmenter.py`)**: Splits the proxy into overlapping **75s windows** (10s overlap) processed in parallel by **`gemini-4-hydrogen` @ 2fps**, reading exact timestamps directly off the on-screen `T=XXXX.Xs` badge.
4. **Edge-Aware Deduplication**: Merges overlap duplicates while preferring non-edge-clipped windows.

---

## 📊 Verified Benchmark Results (Human-Verified Golden GT)

Evaluated with strict Hungarian 1-to-1 matching (`eval_framework.py`, ActivityNet/SoccerNet TAL standard):

| Benchmark Dataset | Video Source | F1 @ tIoU 0.50 | F1 @ tIoU 0.70 | TP / FP / FN | Start / End MAE | Dead-Time Removed | Est. API Cost |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **`img1634_0_5m`** (00:00–05:00) | Local iPhone 2.4 GB `.MOV` | **100.0%** | **95.7%** | 23 / 0 / 0 | `0.13s` / `0.13s` | **97.9%** | \$0.038 |
| **`yt_tx8_0_200s`** (00:00–03:20) | YouTube URL (`Tx8ylwTUj5U`) | **100.0%** | **100.0%** | 18 / 0 / 0 | `0.00s` / `0.03s` | **100.0%** | \$0.025 |

*(Baseline comparison on `img1634_0_5m`: legacy 300s 1fps `flash-lite` scored `0.0%` F1@0.50; adding `scipy` audio + `OpenCV` degraded strict F1@0.70 from `95.7%` to `71.1%` and was removed via ablation.)*

---

## 🚀 Quick Start (CLI)

### Prerequisites
- Python 3.11+
- Gemini API Key from [Google AI Studio](https://aistudio.google.com/api-keys)

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"

cp .env.example .env
# Edit backend/.env and set GEMINI_API_KEY=your_api_key
```

### Segment a Local Video (up to 1h / 5 GB)
```bash
pong-sensei segment \
  --video /path/to/match.MOV \
  --start 00:00 --end 05:00 \
  --out-json rallies.json
```

### Segment a YouTube Match Clip
```bash
pong-sensei segment \
  --url "https://www.youtube.com/watch?v=Tx8ylwTUj5U" \
  --start 00:00 --end 03:20 \
  --out-json rallies.json
```

### Evaluate Against a Frozen Ground Truth Dataset
```bash
pong-sensei eval \
  --gt eval/datasets/img1634_0_5m.gt.json \
  --run-live \
  --label my-run
```
Generates console Precision/Recall/F1/MAE summary, appends to `eval/runs/history.jsonl`, and renders a self-contained visual timeline diff at `eval/runs/<dataset>_<label>/diff.html`.

---

## 🌐 Optional Full-Stack Web Workspace (Next.js + FastAPI)

The repository also includes a bilingual (`中文 / EN`) web app for visual verification, GT export, rapid match tagging, multi-game stats, and AI tactical reports:

```bash
# Terminal 1: FastAPI backend (http://127.0.0.1:8000)
source backend/.venv/bin/activate
pong-sensei serve --reload

# Terminal 2: Next.js frontend (http://localhost:3000)
cd frontend && npm install && npm run dev
```

---

## 🧪 Tests & Docs

```bash
# Backend unit & API integration tests
cd backend && source .venv/bin/activate && pytest -v

# Frontend TypeScript & production build check
cd frontend && npm run build
```

- **Dead-Time Removal Engine Spec (v1.0)**: [`docs/dead-time-removal-spec.md`](docs/dead-time-removal-spec.md)
- Dead-Time Removal Optimization Plan: [`docs/rally-segmentation-plan.md`](docs/rally-segmentation-plan.md)
- Full Product PRD: [`docs/mvp-requirements.md`](docs/mvp-requirements.md)
