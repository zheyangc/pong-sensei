"""Lightweight SQLite persistence layer for Pong-Sensei v0.2."""

from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator, Optional

from .models import (
    MatchMeta,
    MatchStats,
    PlayerRole,
    RallyItem,
    StoredReport,
    TagCode,
    TacticalReport,
    UsageRecord,
)
from .stats import recompute_serve_rotation


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS matches (
    id TEXT PRIMARY KEY,
    user_id TEXT,
    title TEXT NOT NULL,
    opponent_name TEXT NOT NULL DEFAULT '',
    source_type TEXT NOT NULL,
    source_ref TEXT NOT NULL,
    clip_start_sec REAL,
    clip_end_sec REAL,
    duration_sec REAL,
    my_style TEXT NOT NULL DEFAULT '',
    opponent_style TEXT NOT NULL DEFAULT '',
    language TEXT NOT NULL DEFAULT 'zh',
    status TEXT NOT NULL DEFAULT 'queued',
    progress_message TEXT NOT NULL DEFAULT '',
    error_message TEXT NOT NULL DEFAULT '',
    total_input_tokens INTEGER NOT NULL DEFAULT 0,
    total_output_tokens INTEGER NOT NULL DEFAULT 0,
    estimated_cost_usd REAL NOT NULL DEFAULT 0.0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS rallies (
    id TEXT PRIMARY KEY,
    match_id TEXT NOT NULL,
    sequence_no INTEGER NOT NULL,
    game_no INTEGER NOT NULL DEFAULT 1,
    start_sec REAL NOT NULL,
    end_sec REAL NOT NULL,
    server TEXT NOT NULL DEFAULT 'me',
    server_overridden INTEGER NOT NULL DEFAULT 0,
    winner TEXT NOT NULL DEFAULT 'untagged',
    tag_code TEXT,
    note TEXT NOT NULL DEFAULT '',
    is_deleted INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY (match_id) REFERENCES matches(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_rallies_match_seq ON rallies(match_id, sequence_no);

CREATE TABLE IF NOT EXISTS reports (
    id TEXT PRIMARY KEY,
    match_id TEXT NOT NULL,
    game_no INTEGER,
    language TEXT NOT NULL,
    model TEXT NOT NULL,
    stats_snapshot_json TEXT NOT NULL,
    report_json TEXT NOT NULL,
    usage_json TEXT,
    is_stale INTEGER NOT NULL DEFAULT 0,
    generated_at TEXT NOT NULL,
    FOREIGN KEY (match_id) REFERENCES matches(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_reports_match_time ON reports(match_id, generated_at DESC);
"""


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _row_to_match(row: sqlite3.Row) -> MatchMeta:
    return MatchMeta(
        id=row["id"],
        user_id=row["user_id"],
        title=row["title"],
        opponent_name=row["opponent_name"],
        source_type=row["source_type"],
        source_ref=row["source_ref"],
        clip_start_sec=row["clip_start_sec"],
        clip_end_sec=row["clip_end_sec"],
        duration_sec=row["duration_sec"],
        my_style=row["my_style"],
        opponent_style=row["opponent_style"],
        language=row["language"],
        status=row["status"],
        progress_message=row["progress_message"],
        error_message=row["error_message"],
        total_input_tokens=row["total_input_tokens"],
        total_output_tokens=row["total_output_tokens"],
        estimated_cost_usd=row["estimated_cost_usd"],
        created_at=datetime.fromisoformat(row["created_at"]),
    )


def _row_to_rally(row: sqlite3.Row) -> RallyItem:
    return RallyItem(
        id=row["id"],
        match_id=row["match_id"],
        sequence_no=row["sequence_no"],
        game_no=row["game_no"],
        start_sec=row["start_sec"],
        end_sec=row["end_sec"],
        server=row["server"],
        server_overridden=bool(row["server_overridden"]),
        winner=row["winner"],
        tag_code=TagCode(row["tag_code"]) if row["tag_code"] else None,
        note=row["note"],
        is_deleted=bool(row["is_deleted"]),
    )


def _row_to_report(row: sqlite3.Row) -> StoredReport:
    return StoredReport(
        id=row["id"],
        match_id=row["match_id"],
        game_no=row["game_no"],
        language=row["language"],
        model=row["model"],
        stats_snapshot=MatchStats.model_validate_json(row["stats_snapshot_json"]),
        report=TacticalReport.model_validate_json(row["report_json"]),
        usage=UsageRecord.model_validate_json(row["usage_json"]) if row["usage_json"] else None,
        is_stale=bool(row["is_stale"]),
        generated_at=datetime.fromisoformat(row["generated_at"]),
    )


class MatchRepository:
    """Thread-safe SQLite repository for matches, rallies, and tactical reports."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.executescript(SCHEMA_SQL)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=30.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA journal_mode = WAL;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def create_match(self, match: MatchMeta) -> MatchMeta:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO matches (
                    id, user_id, title, opponent_name, source_type, source_ref,
                    clip_start_sec, clip_end_sec, duration_sec, my_style, opponent_style,
                    language, status, progress_message, error_message,
                    total_input_tokens, total_output_tokens, estimated_cost_usd, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    match.id,
                    match.user_id,
                    match.title,
                    match.opponent_name,
                    match.source_type,
                    match.source_ref,
                    match.clip_start_sec,
                    match.clip_end_sec,
                    match.duration_sec,
                    match.my_style,
                    match.opponent_style,
                    match.language,
                    match.status,
                    match.progress_message,
                    match.error_message,
                    match.total_input_tokens,
                    match.total_output_tokens,
                    match.estimated_cost_usd,
                    match.created_at.isoformat(),
                ),
            )
        return match

    def list_matches(self) -> list[MatchMeta]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM matches ORDER BY created_at DESC").fetchall()
        return [_row_to_match(r) for r in rows]

    def get_match(self, match_id: str) -> Optional[MatchMeta]:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM matches WHERE id = ?", (match_id,)).fetchone()
        return _row_to_match(row) if row else None

    def update_match_status(
        self,
        match_id: str,
        status: Optional[str] = None,
        progress_message: Optional[str] = None,
        error_message: Optional[str] = None,
        add_usage: Optional[UsageRecord] = None,
        language: Optional[str] = None,
    ) -> None:
        fields: list[str] = []
        values: list[object] = []
        if status is not None:
            fields.append("status = ?")
            values.append(status)
        if progress_message is not None:
            fields.append("progress_message = ?")
            values.append(progress_message)
        if error_message is not None:
            fields.append("error_message = ?")
            values.append(error_message)
        if language is not None:
            fields.append("language = ?")
            values.append(language)
        if add_usage is not None:
            fields.append("total_input_tokens = total_input_tokens + ?")
            values.append(add_usage.input_tokens)
            fields.append("total_output_tokens = total_output_tokens + ?")
            values.append(add_usage.output_tokens)
            fields.append("estimated_cost_usd = ROUND(estimated_cost_usd + ?, 6)")
            values.append(add_usage.estimated_cost_usd)

        if not fields:
            return
        values.append(match_id)
        with self._connect() as conn:
            conn.execute(f"UPDATE matches SET {', '.join(fields)} WHERE id = ?", values)

    def delete_match(self, match_id: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM matches WHERE id = ?", (match_id,))
            return cur.rowcount > 0

    # --- Rallies ---

    def replace_rallies(self, match_id: str, rallies: list[RallyItem]) -> list[RallyItem]:
        recompute_serve_rotation(rallies)
        with self._connect() as conn:
            conn.execute("DELETE FROM rallies WHERE match_id = ?", (match_id,))
            for r in rallies:
                conn.execute(
                    """
                    INSERT INTO rallies (
                        id, match_id, sequence_no, game_no, start_sec, end_sec,
                        server, server_overridden, winner, tag_code, note, is_deleted
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        r.id,
                        match_id,
                        r.sequence_no,
                        r.game_no,
                        r.start_sec,
                        r.end_sec,
                        r.server,
                        int(r.server_overridden),
                        r.winner,
                        r.tag_code.value if r.tag_code else None,
                        r.note,
                        int(r.is_deleted),
                    ),
                )
        return rallies

    def list_rallies(self, match_id: str, include_deleted: bool = False) -> list[RallyItem]:
        sql = "SELECT * FROM rallies WHERE match_id = ?"
        if not include_deleted:
            sql += " AND is_deleted = 0"
        sql += " ORDER BY sequence_no ASC"
        with self._connect() as conn:
            rows = conn.execute(sql, (match_id,)).fetchall()
        return [_row_to_rally(r) for r in rows]

    def get_rally(self, match_id: str, rally_id: str) -> Optional[RallyItem]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM rallies WHERE match_id = ? AND id = ?",
                (match_id, rally_id),
            ).fetchone()
        return _row_to_rally(row) if row else None

    def save_rallies_and_recompute(
        self,
        match_id: str,
        rallies: list[RallyItem],
        first_server_by_game: dict[int, PlayerRole] | None = None,
    ) -> list[RallyItem]:
        """Re-sequence active rallies chronologically, recompute serve rotation, and persist."""
        active = sorted((r for r in rallies if not r.is_deleted), key=lambda r: (r.start_sec, r.sequence_no))
        for idx, r in enumerate(active, start=1):
            r.sequence_no = idx
        recompute_serve_rotation(active, first_server_by_game=first_server_by_game)

        with self._connect() as conn:
            for r in rallies:
                conn.execute(
                    """
                    UPDATE rallies
                    SET sequence_no = ?, game_no = ?, start_sec = ?, end_sec = ?,
                        server = ?, server_overridden = ?, winner = ?, tag_code = ?,
                        note = ?, is_deleted = ?
                    WHERE id = ? AND match_id = ?
                    """,
                    (
                        r.sequence_no,
                        r.game_no,
                        r.start_sec,
                        r.end_sec,
                        r.server,
                        int(r.server_overridden),
                        r.winner,
                        r.tag_code.value if r.tag_code else None,
                        r.note,
                        int(r.is_deleted),
                        r.id,
                        match_id,
                    ),
                )
            conn.execute("UPDATE reports SET is_stale = 1 WHERE match_id = ?", (match_id,))
        return active

    def insert_rally(
        self,
        match_id: str,
        start_sec: float,
        end_sec: float,
        game_no: Optional[int] = None,
    ) -> list[RallyItem]:
        existing = self.list_rallies(match_id, include_deleted=False)
        inferred_game = game_no or 1
        if game_no is None and existing:
            # Place into the game of the nearest preceding rally.
            preceding = [r for r in existing if r.start_sec <= start_sec]
            inferred_game = preceding[-1].game_no if preceding else existing[0].game_no

        new_rally = RallyItem(
            id=uuid.uuid4().hex[:12],
            match_id=match_id,
            sequence_no=len(existing) + 1,
            game_no=inferred_game,
            start_sec=round(max(0.0, start_sec), 2),
            end_sec=round(max(start_sec + 1.0, end_sec), 2),
        )
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO rallies (
                    id, match_id, sequence_no, game_no, start_sec, end_sec,
                    server, server_overridden, winner, tag_code, note, is_deleted
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    new_rally.id,
                    match_id,
                    new_rally.sequence_no,
                    new_rally.game_no,
                    new_rally.start_sec,
                    new_rally.end_sec,
                    new_rally.server,
                    0,
                    new_rally.winner,
                    None,
                    "",
                    0,
                ),
            )
        all_active = self.list_rallies(match_id, include_deleted=False)
        return self.save_rallies_and_recompute(match_id, all_active)

    # --- Reports ---

    def save_report(self, report: StoredReport) -> StoredReport:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO reports (
                    id, match_id, game_no, language, model,
                    stats_snapshot_json, report_json, usage_json, is_stale, generated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    report.id,
                    report.match_id,
                    report.game_no,
                    report.language,
                    report.model,
                    report.stats_snapshot.model_dump_json(),
                    report.report.model_dump_json(),
                    report.usage.model_dump_json() if report.usage else None,
                    int(report.is_stale),
                    report.generated_at.isoformat(),
                ),
            )
        return report

    def get_latest_report(self, match_id: str) -> Optional[StoredReport]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM reports WHERE match_id = ? ORDER BY generated_at DESC LIMIT 1",
                (match_id,),
            ).fetchone()
        return _row_to_report(row) if row else None
