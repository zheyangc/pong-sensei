"""FastAPI REST API for Pong-Sensei v0.2."""

from __future__ import annotations

import logging
import os
import shutil
import uuid
from pathlib import Path
from typing import Any, Callable, Optional

from dotenv import load_dotenv
from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, PlainTextResponse
from pydantic import BaseModel, Field

from .db import MatchRepository
from .eval_framework import GroundTruthDataset, TimeInterval
from .gemini_pipeline import (
    PipelineError,
    PongSenseiAI,
    is_youtube_url,
    parse_timestamp,
)
from .hybrid_segmenter import HybridRallySegmenter
from .models import (
    Language,
    MatchDetailResponse,
    MatchMeta,
    MatchSummaryResponse,
    PlayerRole,
    RallyItem,
    StoredReport,
    TagCode,
    WinnerState,
)
from .renderer import render_markdown_report
from .stats import compute_match_stats

logger = logging.getLogger(__name__)


# --- Request Payloads ---


class CreateYouTubeMatchRequest(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    opponent_name: str = ""
    youtube_url: str
    clip_start: Optional[str] = None
    clip_end: Optional[str] = None
    my_style: str = ""
    opponent_style: str = ""
    language: Language = "zh"


class PatchRallyRequest(BaseModel):
    winner: Optional[WinnerState] = None
    tag_code: Optional[TagCode] = None
    clear_tag_code: bool = False
    note: Optional[str] = None
    start_sec: Optional[float] = Field(default=None, ge=0.0)
    end_sec: Optional[float] = Field(default=None, ge=0.0)
    server: Optional[PlayerRole] = None
    server_overridden: Optional[bool] = None
    is_deleted: Optional[bool] = None


class CreateRallyRequest(BaseModel):
    start_sec: float = Field(ge=0.0)
    end_sec: float = Field(gt=0.0)
    game_no: Optional[int] = Field(default=None, ge=1)


class GenerateReportRequest(BaseModel):
    game_no: Optional[int] = Field(default=None, ge=1)
    language: Optional[Language] = None


def create_app(
    data_dir: Optional[Path] = None,
    ai_factory: Optional[Callable[[], PongSenseiAI]] = None,
    use_hybrid_segmenter: Optional[bool] = None,
) -> FastAPI:
    """Create the FastAPI app with configurable storage and AI factory (for easy testing)."""
    load_dotenv()

    base_data_dir = (
        data_dir
        or Path(os.getenv("PONG_SENSEI_DATA_DIR", str(Path(__file__).resolve().parents[2] / "data")))
    )
    uploads_dir = base_data_dir / "uploads"
    uploads_dir.mkdir(parents=True, exist_ok=True)
    repo = MatchRepository(base_data_dir / "pong_sensei.db")

    get_ai = ai_factory or (lambda: PongSenseiAI())
    # Default to high-accuracy 3-layer hybrid segmenter in production; keep injected fake ai_factory working in unit tests.
    hybrid_enabled = (ai_factory is None) if use_hybrid_segmenter is None else use_hybrid_segmenter

    app = FastAPI(title="Pong-Sensei API", version="0.2.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:3000",
            "http://127.0.0.1:3000",
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    def _build_detail(match_id: str) -> MatchDetailResponse:
        match = repo.get_match(match_id)
        if not match:
            raise HTTPException(status_code=404, detail="Match not found.")
        rallies = repo.list_rallies(match_id, include_deleted=False)
        stats = compute_match_stats(rallies)
        report = repo.get_latest_report(match_id)
        return MatchDetailResponse(match=match, rallies=rallies, stats=stats, report=report)

    def _run_segmentation_task(match_id: str) -> None:
        match = repo.get_match(match_id)
        if not match:
            return
        try:
            repo.update_match_status(
                match_id,
                status="segmenting",
                progress_message="Starting ultra-low-cost rally detection...",
                error_message="",
            )
            ai = get_ai()

            def _on_progress(msg: str) -> None:
                repo.update_match_status(match_id, progress_message=msg)

            if hybrid_enabled:
                segmenter = HybridRallySegmenter(client=ai.client)
                with_games, usage = segmenter.segment(
                    source_type=match.source_type,
                    source_ref=match.source_ref,
                    clip_start_sec=match.clip_start_sec,
                    clip_end_sec=match.clip_end_sec,
                    duration_sec=match.duration_sec,
                    cache_dir=uploads_dir / match_id,
                    progress_cb=_on_progress,
                )
            else:
                with_games, usage = ai.segment_match_video(
                    source_type=match.source_type,
                    source_ref=match.source_ref,
                    clip_start_sec=match.clip_start_sec,
                    clip_end_sec=match.clip_end_sec,
                    duration_sec=match.duration_sec,
                    progress_cb=_on_progress,
                )

            rallies = [
                RallyItem(
                    id=uuid.uuid4().hex[:12],
                    match_id=match_id,
                    sequence_no=idx,
                    game_no=game_no,
                    start_sec=win.start_sec,
                    end_sec=win.end_sec,
                    server="me",
                    winner="untagged",
                )
                for idx, (game_no, win) in enumerate(with_games, start=1)
            ]
            repo.replace_rallies(match_id, rallies)
            repo.update_match_status(
                match_id,
                status="ready_to_tag",
                progress_message=f"Detected {len(rallies)} active rallies.",
                add_usage=usage,
            )
        except Exception as exc:
            logger.exception("Segmentation failed for match %s", match_id)
            repo.update_match_status(
                match_id,
                status="failed",
                progress_message="Segmentation failed.",
                error_message=str(exc),
            )

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "version": "0.2.0"}

    @app.get("/api/matches", response_model=list[MatchSummaryResponse])
    def list_matches() -> list[MatchSummaryResponse]:
        summaries: list[MatchSummaryResponse] = []
        for match in repo.list_matches():
            rallies = repo.list_rallies(match.id, include_deleted=False)
            stats = compute_match_stats(rallies)
            summaries.append(
                MatchSummaryResponse(
                    match=match,
                    total_rallies=stats.total_rallies,
                    tagged_rallies=stats.tagged_rallies,
                    games_won=stats.games_won,
                    games_lost=stats.games_lost,
                    game_scores=[f"{g.my_score}-{g.opponent_score}" for g in stats.games],
                )
            )
        return summaries

    @app.post("/api/matches/youtube", response_model=MatchDetailResponse)
    def create_youtube_match(
        payload: CreateYouTubeMatchRequest,
        background_tasks: BackgroundTasks,
    ) -> MatchDetailResponse:
        if not is_youtube_url(payload.youtube_url):
            raise HTTPException(status_code=400, detail="Please enter a valid public YouTube URL.")
        try:
            clip_start = parse_timestamp(payload.clip_start) if payload.clip_start else None
            clip_end = parse_timestamp(payload.clip_end) if payload.clip_end else None
            if clip_start is not None and clip_end is not None and clip_end <= clip_start:
                raise ValueError("End time must be greater than start time.")
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        match = MatchMeta(
            id=uuid.uuid4().hex[:12],
            title=payload.title.strip(),
            opponent_name=payload.opponent_name.strip(),
            source_type="youtube",
            source_ref=payload.youtube_url.strip(),
            clip_start_sec=clip_start,
            clip_end_sec=clip_end,
            my_style=payload.my_style.strip(),
            opponent_style=payload.opponent_style.strip(),
            language=payload.language,
            status="queued",
            progress_message="Queued for rally segmentation...",
        )
        repo.create_match(match)
        background_tasks.add_task(_run_segmentation_task, match.id)
        return _build_detail(match.id)

    @app.post("/api/matches/upload", response_model=MatchDetailResponse)
    async def create_uploaded_match(
        background_tasks: BackgroundTasks,
        file: UploadFile = File(...),
        title: str = Form("Untitled Match"),
        opponent_name: str = Form(""),
        my_style: str = Form(""),
        opponent_style: str = Form(""),
        language: Language = Form("zh"),
        duration_sec: Optional[float] = Form(None),
    ) -> MatchDetailResponse:
        match_id = uuid.uuid4().hex[:12]
        safe_name = Path(file.filename or "match.mp4").name
        match_dir = uploads_dir / match_id
        match_dir.mkdir(parents=True, exist_ok=True)
        dest_path = match_dir / safe_name

        with dest_path.open("wb") as out:
            while chunk := await file.read(1024 * 1024):
                out.write(chunk)

        match = MatchMeta(
            id=match_id,
            title=title.strip() or safe_name,
            opponent_name=opponent_name.strip(),
            source_type="upload",
            source_ref=str(dest_path),
            duration_sec=duration_sec,
            my_style=my_style.strip(),
            opponent_style=opponent_style.strip(),
            language=language,
            status="queued",
            progress_message="Uploaded! Queued for rally segmentation...",
        )
        repo.create_match(match)
        background_tasks.add_task(_run_segmentation_task, match_id)
        return _build_detail(match_id)

    @app.get("/api/matches/{match_id}", response_model=MatchDetailResponse)
    def get_match(match_id: str) -> MatchDetailResponse:
        return _build_detail(match_id)

    @app.delete("/api/matches/{match_id}")
    def delete_match(match_id: str) -> dict[str, Any]:
        match = repo.get_match(match_id)
        if not match:
            raise HTTPException(status_code=404, detail="Match not found.")
        repo.delete_match(match_id)
        if match.source_type == "upload":
            upload_folder = uploads_dir / match_id
            if upload_folder.exists():
                shutil.rmtree(upload_folder, ignore_errors=True)
        return {"deleted": True, "id": match_id}

    @app.get("/api/matches/{match_id}/video")
    def stream_match_video(match_id: str) -> FileResponse:
        match = repo.get_match(match_id)
        if not match or match.source_type != "upload":
            raise HTTPException(status_code=404, detail="Local video not available for this match.")
        video_path = Path(match.source_ref)
        if not video_path.is_file():
            raise HTTPException(status_code=404, detail="Video file missing on disk.")
        return FileResponse(path=str(video_path), filename=video_path.name)

    @app.post("/api/matches/{match_id}/resegment", response_model=MatchDetailResponse)
    def resegment_match(match_id: str, background_tasks: BackgroundTasks) -> MatchDetailResponse:
        match = repo.get_match(match_id)
        if not match:
            raise HTTPException(status_code=404, detail="Match not found.")
        repo.update_match_status(
            match_id,
            status="queued",
            progress_message="Re-queued for rally segmentation...",
            error_message="",
        )
        background_tasks.add_task(_run_segmentation_task, match_id)
        return _build_detail(match_id)

    @app.patch("/api/matches/{match_id}/rallies/{rally_id}", response_model=MatchDetailResponse)
    def patch_rally(
        match_id: str,
        rally_id: str,
        payload: PatchRallyRequest,
    ) -> MatchDetailResponse:
        all_rallies = repo.list_rallies(match_id, include_deleted=True)
        target = next((r for r in all_rallies if r.id == rally_id), None)
        if not target:
            raise HTTPException(status_code=404, detail="Rally not found.")

        if payload.winner is not None:
            target.winner = payload.winner
            # Clear incompatible tag if switching to untagged
            if payload.winner == "untagged":
                target.tag_code = None
        if payload.clear_tag_code:
            target.tag_code = None
        elif payload.tag_code is not None:
            target.tag_code = payload.tag_code
        if payload.note is not None:
            target.note = payload.note.strip()
        if payload.start_sec is not None:
            target.start_sec = round(payload.start_sec, 2)
        if payload.end_sec is not None:
            target.end_sec = round(max(target.start_sec + 0.5, payload.end_sec), 2)
        if payload.server is not None:
            target.server = payload.server
            target.server_overridden = (
                True if payload.server_overridden is None else payload.server_overridden
            )
        elif payload.server_overridden is not None:
            target.server_overridden = payload.server_overridden
        if payload.is_deleted is not None:
            target.is_deleted = payload.is_deleted

        repo.save_rallies_and_recompute(match_id, all_rallies)
        return _build_detail(match_id)

    @app.post("/api/matches/{match_id}/rallies", response_model=MatchDetailResponse)
    def add_rally(match_id: str, payload: CreateRallyRequest) -> MatchDetailResponse:
        if not repo.get_match(match_id):
            raise HTTPException(status_code=404, detail="Match not found.")
        if payload.end_sec <= payload.start_sec:
            raise HTTPException(status_code=400, detail="end_sec must be greater than start_sec.")
        repo.insert_rally(
            match_id=match_id,
            start_sec=payload.start_sec,
            end_sec=payload.end_sec,
            game_no=payload.game_no,
        )
        return _build_detail(match_id)

    @app.post(
        "/api/matches/{match_id}/rallies/{rally_id}/toggle-game-divider",
        response_model=MatchDetailResponse,
    )
    def toggle_game_divider(match_id: str, rally_id: str) -> MatchDetailResponse:
        active = repo.list_rallies(match_id, include_deleted=False)
        idx = next((i for i, r in enumerate(active) if r.id == rally_id), None)
        if idx is None:
            raise HTTPException(status_code=404, detail="Rally not found.")
        if idx == 0:
            raise HTTPException(status_code=400, detail="Cannot toggle a divider before rally #1.")

        prev_game = active[idx - 1].game_no
        curr_game = active[idx].game_no

        if curr_game > prev_game:
            # Merge back into prev_game -> decrement game_no for idx..end
            delta = -1
        else:
            # Start a new game at idx -> increment game_no for idx..end
            delta = 1

        for r in active[idx:]:
            r.game_no = max(1, r.game_no + delta)

        repo.save_rallies_and_recompute(match_id, active)
        return _build_detail(match_id)

    @app.post(
        "/api/matches/{match_id}/games/{game_no}/flip-first-server",
        response_model=MatchDetailResponse,
    )
    def flip_first_server(match_id: str, game_no: int) -> MatchDetailResponse:
        active = repo.list_rallies(match_id, include_deleted=False)
        game_rallies = [r for r in active if r.game_no == game_no]
        if not game_rallies:
            raise HTTPException(status_code=404, detail=f"Game {game_no} not found.")

        new_first: PlayerRole = "opponent" if game_rallies[0].server == "me" else "me"
        for r in game_rallies:
            r.server_overridden = False
        repo.save_rallies_and_recompute(
            match_id,
            active,
            first_server_by_game={game_no: new_first},
        )
        return _build_detail(match_id)

    @app.post("/api/matches/{match_id}/report", response_model=MatchDetailResponse)
    def generate_report(
        match_id: str,
        payload: GenerateReportRequest,
    ) -> MatchDetailResponse:
        match = repo.get_match(match_id)
        if not match:
            raise HTTPException(status_code=404, detail="Match not found.")
        if payload.language and payload.language != match.language:
            repo.update_match_status(match_id, language=payload.language)
            match.language = payload.language

        rallies = repo.list_rallies(match_id, include_deleted=False)
        try:
            ai = get_ai()
            stats, report, usage = ai.generate_tactical_report(
                match=match,
                rallies=rallies,
                game_no=payload.game_no,
            )
        except PipelineError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except Exception as exc:
            logger.exception("Report generation failed for match %s", match_id)
            raise HTTPException(status_code=500, detail=str(exc)) from exc

        stored = StoredReport(
            id=uuid.uuid4().hex[:12],
            match_id=match_id,
            game_no=payload.game_no,
            language=match.language,
            model=ai.report_model,
            stats_snapshot=stats,
            report=report,
            is_stale=False,
            usage=usage,
        )
        repo.save_report(stored)
        repo.update_match_status(match_id, add_usage=usage)
        return _build_detail(match_id)

    @app.get("/api/matches/{match_id}/report.md", response_class=PlainTextResponse)
    def download_markdown_report(match_id: str) -> PlainTextResponse:
        match = repo.get_match(match_id)
        if not match:
            raise HTTPException(status_code=404, detail="Match not found.")
        latest = repo.get_latest_report(match_id)
        if not latest:
            raise HTTPException(status_code=404, detail="No report generated yet.")
        rallies = repo.list_rallies(match_id, include_deleted=False)
        md = render_markdown_report(match, rallies, latest.stats_snapshot, latest.report)
        return PlainTextResponse(content=md, media_type="text/markdown; charset=utf-8")

    @app.get("/api/matches/{match_id}/ground-truth.json", response_model=GroundTruthDataset)
    def export_ground_truth(match_id: str, split: str = "dev") -> GroundTruthDataset:
        """Export human-verified rallies from the UI as a frozen Golden Ground Truth dataset."""
        match = repo.get_match(match_id)
        if not match:
            raise HTTPException(status_code=404, detail="Match not found.")
        rallies = repo.list_rallies(match_id, include_deleted=False)
        c_start = match.clip_start_sec or 0.0
        c_end = (
            match.clip_end_sec
            or match.duration_sec
            or (max((r.end_sec for r in rallies), default=c_start + 60.0))
        )
        safe_split = "holdout" if split == "holdout" else "dev"
        return GroundTruthDataset(
            name=match.title.lower().replace(" ", "_"),
            split=safe_split,
            source_type=match.source_type,
            source_ref=match.source_ref,
            clip_start_sec=c_start,
            clip_end_sec=c_end,
            rallies=[
                TimeInterval(start_sec=r.start_sec, end_sec=r.end_sec, note=r.note)
                for r in rallies
            ],
            notes=f"Exported from Pong-Sensei UI match_id={match.id}",
        )

    return app


app = create_app()
