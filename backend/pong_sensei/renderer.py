"""Bilingual Markdown report renderer for Pong-Sensei v0.2."""

from __future__ import annotations

from .models import MatchMeta, MatchStats, RallyItem, TacticalReport


TAG_LABELS = {
    "zh": {
        "receive_error": "吃发球",
        "fh_error": "正手进攻失误",
        "bh_error": "反手进攻失误",
        "defense_error": "防守丢分",
        "serve_fault": "发球失误",
        "luck_loss": "对手运气球",
        "serve_ace": "发球/接发得分",
        "fh_winner": "正手制胜分",
        "bh_winner": "反手制胜分",
        "opp_error": "对手失误",
        "rally_win": "相持得分",
        "luck_win": "我方运气球",
    },
    "en": {
        "receive_error": "Receive Error",
        "fh_error": "Forehand Error",
        "bh_error": "Backhand Error",
        "defense_error": "Defense Error",
        "serve_fault": "Serve Fault",
        "luck_loss": "Opponent Net/Edge",
        "serve_ace": "Serve/Receive Ace",
        "fh_winner": "Forehand Winner",
        "bh_winner": "Backhand Winner",
        "opp_error": "Opponent Error",
        "rally_win": "Rally Win",
        "luck_win": "My Net/Edge",
    },
}


def format_mmss(seconds: float) -> str:
    total = max(0, int(round(seconds)))
    mins, secs = divmod(total, 60)
    return f"{mins:02d}:{secs:02d}"


def render_markdown_report(
    match: MatchMeta,
    rallies: list[RallyItem],
    stats: MatchStats,
    report: TacticalReport,
) -> str:
    lang = match.language
    is_zh = lang == "zh"
    labels = TAG_LABELS[lang]
    game_scores = ", ".join(f"{g.my_score}-{g.opponent_score}" for g in stats.games)

    lines: list[str] = []
    if is_zh:
        lines.append(f"# 🏓 Pong-Sensei 比赛复盘报告：{match.title}")
        lines.append("")
        lines.append(
            f"- **大比分**：`{stats.games_won} - {stats.games_lost}`（各局：{game_scores or '进行中'}）"
        )
        lines.append(
            f"- **总得分率**：{stats.my_total_points}/{stats.tagged_rallies} ({stats.overall_win_rate*100:.1f}%) | "
            f"**发球轮**：{stats.serve_win_rate*100:.1f}% | **接发轮**：{stats.receive_win_rate*100:.1f}%"
        )
        lines.append("")
        lines.append("## 1. 核心结论 (TL;DR)")
        lines.append(report.tldr)
        lines.append("")
        lines.append("## 2. 核心丢分黑洞")
        for i, issue in enumerate(report.top_issues, start=1):
            cites = ", ".join(f"[#{n}]" for n in issue.evidence_rallies) or "无"
            lines.append(f"### {i}. {issue.title}")
            lines.append(f"- **影响**：{issue.impact}")
            lines.append(f"- **证据回合**：{cites}")
            lines.append(f"- **诊断**：{issue.analysis}")
            lines.append("")
        lines.append("## 3. 优势项")
        for s in report.strengths:
            lines.append(f"- {s}")
        lines.append("")
        lines.append("## 4. 下场战术调整")
        for a in report.next_match_adjustments:
            lines.append(f"- {a}")
        lines.append("")
        lines.append("## 5. 训练处方")
        for d in report.drills:
            lines.append(f"- **{d.name}**：{d.setup}（目标：{d.goal}）")
        lines.append("")
    else:
        lines.append(f"# 🏓 Pong-Sensei Match Review: {match.title}")
        lines.append("")
        lines.append(
            f"- **Match Score**: `{stats.games_won} - {stats.games_lost}` (Games: {game_scores or 'In progress'})"
        )
        lines.append(
            f"- **Points Won**: {stats.my_total_points}/{stats.tagged_rallies} ({stats.overall_win_rate*100:.1f}%) | "
            f"**Serve**: {stats.serve_win_rate*100:.1f}% | **Receive**: {stats.receive_win_rate*100:.1f}%"
        )
        lines.append("")
        lines.append("## 1. Executive Summary (TL;DR)")
        lines.append(report.tldr)
        lines.append("")
        lines.append("## 2. Top Point-Loss Issues")
        for i, issue in enumerate(report.top_issues, start=1):
            cites = ", ".join(f"[#{n}]" for n in issue.evidence_rallies) or "None"
            lines.append(f"### {i}. {issue.title}")
            lines.append(f"- **Impact**: {issue.impact}")
            lines.append(f"- **Evidence**: {cites}")
            lines.append(f"- **Analysis**: {issue.analysis}")
            lines.append("")
        lines.append("## 3. Key Strengths")
        for s in report.strengths:
            lines.append(f"- {s}")
        lines.append("")
        lines.append("## 4. Tactical Adjustments")
        for a in report.next_match_adjustments:
            lines.append(f"- {a}")
        lines.append("")
        lines.append("## 5. Targeted Practice Drills")
        for d in report.drills:
            lines.append(f"- **{d.name}**: {d.setup} (Goal: {d.goal})")
        lines.append("")

    # Compact rally appendix
    active = [r for r in sorted(rallies, key=lambda x: x.sequence_no) if not r.is_deleted]
    lines.append("## 6. Rallies")
    for r in active:
        tag_str = labels.get(r.tag_code.value, r.tag_code.value) if r.tag_code else "-"
        note_str = f" | {r.note}" if r.note else ""
        lines.append(
            f"- **#{r.sequence_no}** (G{r.game_no}, {format_mmss(r.start_sec)}-{format_mmss(r.end_sec)}): "
            f"server={r.server}, winner={r.winner}, tag={tag_str}{note_str}"
        )
    lines.append("")
    return "\n".join(lines)
