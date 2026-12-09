"""Pydantic domain models for Pong-Sensei v0.2 (Match-First, Rapid Tagging, Multi-Game)."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Literal, Optional

from pydantic import BaseModel, Field, model_validator


Language = Literal["zh", "en"]
PlayerRole = Literal["me", "opponent"]
WinnerState = Literal["me", "opponent", "untagged"]
SourceType = Literal["upload", "youtube"]
MatchStatus = Literal["queued", "segmenting", "ready_to_tag", "failed"]


class TagCode(str, Enum):
    """Fast 1-click outcome reason tags for rapid tagging."""

    # Loss reasons (when winner == 'opponent')
    RECEIVE_ERROR = "receive_error"
    FH_ERROR = "fh_error"
    BH_ERROR = "bh_error"
    DEFENSE_ERROR = "defense_error"
    SERVE_FAULT = "serve_fault"
    LUCK_LOSS = "luck_loss"

    # Win reasons (when winner == 'me')
    SERVE_ACE = "serve_ace"
    FH_WINNER = "fh_winner"
    BH_WINNER = "bh_winner"
    OPP_ERROR = "opp_error"
    RALLY_WIN = "rally_win"
    LUCK_WIN = "luck_win"


class UsageRecord(BaseModel):
    """Tracks Gemini API token usage and estimated USD cost for transparency."""

    stage: str
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    estimated_cost_usd: float = 0.0


# --- Stage 1: Rally Segmentation Schema (Flash-Lite @ 1fps) ---


class RawRallyWindow(BaseModel):
    start_sec: float = Field(ge=0.0, description="Rally start timestamp in seconds (serve toss).")
    end_sec: float = Field(ge=0.0, description="Rally end timestamp in seconds (point decided).")
    brief_note: str = Field(default="", description="Optional ultra-short note.")

    @model_validator(mode="after")
    def validate_bounds(self) -> "RawRallyWindow":
        if self.end_sec < self.start_sec:
            self.start_sec, self.end_sec = self.end_sec, self.start_sec
        return self


class RallySegmentationOutput(BaseModel):
    rallies: list[RawRallyWindow] = Field(
        default_factory=list,
        description="Chronological list of active table tennis rallies excluding dead ball-picking time.",
    )


# --- Core Match & Rally Domain Objects ---


class RallyItem(BaseModel):
    id: str
    match_id: str
    sequence_no: int = Field(ge=1)
    game_no: int = Field(ge=1, default=1)
    start_sec: float = Field(ge=0.0)
    end_sec: float = Field(ge=0.0)
    server: PlayerRole = "me"
    server_overridden: bool = False
    winner: WinnerState = "untagged"
    tag_code: Optional[TagCode] = None
    note: str = ""
    is_deleted: bool = False


class MatchMeta(BaseModel):
    id: str
    user_id: Optional[str] = None
    title: str
    opponent_name: str = ""
    source_type: SourceType
    source_ref: str
    clip_start_sec: Optional[float] = None
    clip_end_sec: Optional[float] = None
    duration_sec: Optional[float] = None
    my_style: str = ""
    opponent_style: str = ""
    language: Language = "zh"
    status: MatchStatus = "queued"
    progress_message: str = ""
    error_message: str = ""
    total_input_tokens: int = 0
    total_output_tokens: int = 0
    estimated_cost_usd: float = 0.0
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


# --- Deterministic Multi-Game & Whole-Match Stats ---


class TagBucket(BaseModel):
    tag_code: str
    count: int
    share: float = Field(description="Share of total wins or losses in [0.0, 1.0].")


class ScorePoint(BaseModel):
    rally_id: str
    sequence_no: int
    game_no: int
    me_score: int
    opponent_score: int
    diff: int
    winner: PlayerRole


class GameStats(BaseModel):
    game_no: int
    total_rallies: int
    tagged_rallies: int
    my_score: int
    opponent_score: int
    first_server: PlayerRole
    game_winner: Literal["me", "opponent", "in_progress"]
    serve_points_total: int
    serve_points_won: int
    serve_win_rate: float
    receive_points_total: int
    receive_points_won: int
    receive_win_rate: float
    longest_win_streak: int
    longest_loss_streak: int
    score_progression: list[ScorePoint]


class MatchStats(BaseModel):
    total_rallies: int
    tagged_rallies: int
    untagged_rallies: int
    games_won: int
    games_lost: int
    my_total_points: int
    opponent_total_points: int
    overall_win_rate: float
    serve_points_total: int
    serve_points_won: int
    serve_win_rate: float
    receive_points_total: int
    receive_points_won: int
    receive_win_rate: float
    games: list[GameStats]
    loss_tags: list[TagBucket]
    win_tags: list[TagBucket]


# --- Stage 3: Evidence-Backed Tactical Report (Text-Only Gemini 4) ---


class TacticalIssue(BaseModel):
    title: str = Field(description="Concise title of this key point-loss pattern.")
    impact: str = Field(description="Quantified impact referencing exact stats.")
    evidence_rallies: list[int] = Field(
        description="List of rally sequence_no integers supporting this finding (e.g., [3, 7, 12])."
    )
    analysis: str = Field(description="Coach-level explanation of why these points were lost.")


class DrillPrescription(BaseModel):
    name: str = Field(description="Concrete drill name (multi-ball or single-ball).")
    setup: str = Field(description="Exact setup, ball placement, and partner/feeder pattern.")
    goal: str = Field(description="Measurable target or focus cue during practice.")


class TacticalReport(BaseModel):
    tldr: str = Field(description="2-3 sentence high-level takeaway of the match or game.")
    top_issues: list[TacticalIssue] = Field(
        description="Top 2-3 biggest point-loss black holes with exact rally citations."
    )
    strengths: list[str] = Field(
        description="2-3 concrete scoring strengths citing rally numbers like [#3]."
    )
    next_match_adjustments: list[str] = Field(
        description="3-4 actionable tactical adjustments for the next match vs this opponent."
    )
    drills: list[DrillPrescription] = Field(
        description="2-3 targeted practice drills directly addressing the top issues."
    )


class StoredReport(BaseModel):
    id: str
    match_id: str
    game_no: Optional[int] = None
    language: Language
    model: str
    stats_snapshot: MatchStats
    report: TacticalReport
    is_stale: bool = False
    usage: Optional[UsageRecord] = None
    generated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class MatchSummaryResponse(BaseModel):
    match: MatchMeta
    total_rallies: int
    tagged_rallies: int
    games_won: int
    games_lost: int
    game_scores: list[str]


class MatchDetailResponse(BaseModel):
    match: MatchMeta
    rallies: list[RallyItem]
    stats: MatchStats
    report: Optional[StoredReport] = None
