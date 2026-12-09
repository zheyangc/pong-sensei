"""Bilingual (zh/en) prompt builders for Pong-Sensei v0.2."""

from __future__ import annotations

import json

from .models import MatchMeta, MatchStats, RallyItem


def _language_directive(language: str) -> str:
    if language == "zh":
        return (
            "Write all natural-language text fields in Simplified Chinese using authentic "
            "table tennis terminology (e.g., 发抢、接抢、前三板、摆短、劈长、反手拧拉、正手弧圈、相持段、吃发球、护台还原)."
        )
    return (
        "Write all natural-language text fields in English using authentic table tennis "
        "terminology (e.g., third-ball attack, receive error, short push, flick, forehand loop, "
        "counter-loop, recovery, unforced error)."
    )


def build_segmentation_prompt() -> str:
    """Ultra-lean prompt for Stage 1 Flash-Lite dead-time removal."""
    return """You are a table tennis video editor. Watch and listen to this match clip to find EVERY active rally (point).

Rules:
- `start_sec`: Moment the server tosses the ball to serve (relative to the start of THIS clip, starting at 0.0).
- `end_sec`: Moment the point clearly ends (ball hits net/out/floor or players stop playing).
- EXCLUDE dead time: picking up balls, wiping sweat, walking around, talking, timeouts, side-swaps, and warm-up hitting.
- Keep each competitive point as ONE window (do NOT split one rally into multiple entries).
- Keep `brief_note` empty or <= 4 words to save tokens.

Return ONLY valid JSON matching the schema.
"""


def build_tactical_report_prompt(
    match: MatchMeta,
    rallies: list[RallyItem],
    stats: MatchStats,
    game_no: int | None = None,
) -> str:
    """Prompt for Stage 3: text-only Gemini 4 tactical coaching report from 100%-verified user tags."""
    target_rallies = [
        r
        for r in sorted(rallies, key=lambda x: x.sequence_no)
        if not r.is_deleted and r.winner != "untagged" and (game_no is None or r.game_no == game_no)
    ]

    rallies_payload = [
        {
            "rally_no": r.sequence_no,
            "game_no": r.game_no,
            "time": f"{r.start_sec:.1f}s-{r.end_sec:.1f}s",
            "server": r.server,
            "winner": r.winner,
            "tag": r.tag_code.value if r.tag_code else "untagged_reason",
            "player_note": r.note,
        }
        for r in target_rallies
    ]

    scope_label = f"Game {game_no} only" if game_no is not None else "Full Match (all tagged games)"
    style_lines = []
    if match.opponent_name:
        style_lines.append(f"- Opponent: {match.opponent_name}")
    if match.my_style:
        style_lines.append(f"- My playing style / equipment: {match.my_style}")
    if match.opponent_style:
        style_lines.append(f"- Opponent style / equipment: {match.opponent_style}")
    style_block = "\n".join(style_lines) if style_lines else "- Style details: not specified"

    return f"""You are Pong-Sensei, an elite table tennis coach reviewing verified point-by-point match data for an intermediate/competitive amateur player (USATT / Kaiqiu 1200-2000).

Match context:
- Title: {match.title}
- Analysis scope: {scope_label}
{style_block}

100% Verified Pre-Computed Statistics (TRUST THESE EXACT NUMBERS — do NOT miscalculate):
```json
{json.dumps(stats.model_dump(), ensure_ascii=False, indent=2)}
```

Point-by-point verified log (including player's own voice/text notes on tricky points):
```json
{json.dumps(rallies_payload, ensure_ascii=False, indent=2)}
```

Coaching instructions:
1. {_language_directive(match.language)}
2. `tldr`: Summarize the match story in 2-3 sharp sentences referencing exact game scores and the decisive turning point or pattern.
3. `top_issues`: Identify the top 2-3 biggest point-loss black holes.
   - Cite exact `evidence_rallies` (integers matching `rally_no` above where `winner == "opponent"`).
   - Incorporate insights from the player's own `player_note` fields wherever present!
   - Quantify impact using the verified stats above.
4. `strengths`: Highlight 2-3 effective winning patterns citing exact rally numbers inline like `[#4]`.
5. `next_match_adjustments`: Provide 3-4 concrete tactical adjustments for the next match against this opponent (serve variation, receive placement, third-ball tactics, pacing).
6. `drills`: Prescribe 2-3 realistic multi-ball or partner drills directly targeting the `top_issues`.

Return ONLY valid JSON matching the schema.
"""
