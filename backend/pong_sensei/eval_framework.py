"""Temporal Action Localization (TAL) evaluation framework for rally segmentation.

Uses Hungarian 1-to-1 optimal bipartite matching (`scipy.optimize.linear_sum_assignment`)
following ActivityNet / SoccerNet conventions:
- Event-level Precision / Recall / F1 at tIoU >= 0.50 (primary) and tIoU >= 0.70 (strict)
- Boundary Start MAE & End MAE on matched true positives
- Second-level Dead-Time Reduction % and Active Rally Coverage %
- Append-only JSONL experiment ledger + self-contained HTML timeline diff viewer
"""

from __future__ import annotations

import html
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal, Optional

import numpy as np
from pydantic import BaseModel, Field
from scipy.optimize import linear_sum_assignment


class TimeInterval(BaseModel):
    start_sec: float = Field(ge=0.0)
    end_sec: float = Field(ge=0.0)
    note: str = ""

    @property
    def duration(self) -> float:
        return max(0.0, self.end_sec - self.start_sec)


class GroundTruthDataset(BaseModel):
    """Frozen human-verified ground truth dataset for objective accuracy measurement."""

    name: str
    split: Literal["dev", "holdout"] = "dev"
    source_type: Literal["upload", "youtube"]
    source_ref: str
    clip_start_sec: float = 0.0
    clip_end_sec: float
    rallies: list[TimeInterval] = Field(default_factory=list)
    notes: str = ""
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class MatchedPair(BaseModel):
    gt_index: int
    pred_index: int
    gt: TimeInterval
    pred: TimeInterval
    tiou: float
    start_err_sec: float
    end_err_sec: float


class EvalReport(BaseModel):
    dataset_name: str
    split: str = "dev"
    run_label: str
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    clip_start_sec: float = 0.0
    clip_end_sec: float = 0.0
    tiou_threshold: float = 0.5
    gt_count: int
    pred_count: int
    tp: int
    fp: int
    fn: int
    precision: float
    recall: float
    f1: float
    strict_f1_07: float
    start_mae_sec: float
    end_mae_sec: float
    dead_time_reduction_pct: float
    active_coverage_pct: float
    runtime_sec: float = 0.0
    estimated_cost_usd: float = 0.0
    matches: list[MatchedPair] = Field(default_factory=list)
    false_positives: list[TimeInterval] = Field(default_factory=list)
    false_negatives: list[TimeInterval] = Field(default_factory=list)


def compute_tiou(a: TimeInterval, b: TimeInterval) -> float:
    inter = max(0.0, min(a.end_sec, b.end_sec) - max(a.start_sec, b.start_sec))
    if inter <= 0.0:
        return 0.0
    union = max(a.end_sec, b.end_sec) - min(a.start_sec, b.start_sec)
    return inter / union if union > 0.0 else 0.0


def _match_intervals(
    gt_list: list[TimeInterval],
    pred_list: list[TimeInterval],
    tiou_threshold: float,
) -> tuple[list[MatchedPair], list[TimeInterval], list[TimeInterval]]:
    if not gt_list and not pred_list:
        return [], [], []
    if not gt_list:
        return [], list(pred_list), []
    if not pred_list:
        return [], [], list(gt_list)

    n_gt = len(gt_list)
    n_pred = len(pred_list)
    iou_mat = np.zeros((n_gt, n_pred), dtype=np.float64)
    for i, g in enumerate(gt_list):
        for j, p in enumerate(pred_list):
            iou_mat[i, j] = compute_tiou(g, p)

    # Hungarian algorithm maximizes total tIoU with strict 1-to-1 assignment.
    row_ind, col_ind = linear_sum_assignment(-iou_mat)

    matched_gt: set[int] = set()
    matched_pred: set[int] = set()
    pairs: list[MatchedPair] = []

    for r, c in zip(row_ind, col_ind):
        score = float(iou_mat[r, c])
        if score >= tiou_threshold:
            matched_gt.add(int(r))
            matched_pred.add(int(c))
            g = gt_list[r]
            p = pred_list[c]
            pairs.append(
                MatchedPair(
                    gt_index=int(r) + 1,
                    pred_index=int(c) + 1,
                    gt=g,
                    pred=p,
                    tiou=round(score, 4),
                    start_err_sec=round(abs(p.start_sec - g.start_sec), 3),
                    end_err_sec=round(abs(p.end_sec - g.end_sec), 3),
                )
            )

    pairs.sort(key=lambda item: item.gt.start_sec)
    fps = [pred_list[j] for j in range(n_pred) if j not in matched_pred]
    fns = [gt_list[i] for i in range(n_gt) if i not in matched_gt]
    return pairs, fps, fns


def _f1_from_counts(tp: int, fp: int, fn: int) -> tuple[float, float, float]:
    prec = tp / (tp + fp) if (tp + fp) > 0 else (1.0 if fn == 0 else 0.0)
    rec = tp / (tp + fn) if (tp + fn) > 0 else (1.0 if fp == 0 else 0.0)
    f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) > 0 else 0.0
    return round(prec, 4), round(rec, 4), round(f1, 4)


def _coverage_metrics(
    gt_list: list[TimeInterval],
    pred_list: list[TimeInterval],
    clip_start: float,
    clip_end: float,
) -> tuple[float, float]:
    """Compute (dead_time_reduction_pct, active_coverage_pct) at 0.1s resolution."""
    span = max(0.1, clip_end - clip_start)
    n_bins = max(1, int(round(span * 10)))
    gt_mask = np.zeros(n_bins, dtype=bool)
    pred_mask = np.zeros(n_bins, dtype=bool)

    for iv in gt_list:
        s = max(0, min(n_bins, int(round((iv.start_sec - clip_start) * 10))))
        e = max(0, min(n_bins, int(round((iv.end_sec - clip_start) * 10))))
        if e > s:
            gt_mask[s:e] = True

    for iv in pred_list:
        s = max(0, min(n_bins, int(round((iv.start_sec - clip_start) * 10))))
        e = max(0, min(n_bins, int(round((iv.end_sec - clip_start) * 10))))
        if e > s:
            pred_mask[s:e] = True

    gt_active = int(gt_mask.sum())
    gt_dead = int((~gt_mask).sum())
    active_cov = (int((gt_mask & pred_mask).sum()) / gt_active) if gt_active > 0 else 0.0
    dead_removed = (int((~gt_mask & ~pred_mask).sum()) / gt_dead) if gt_dead > 0 else 0.0
    return round(dead_removed * 100.0, 2), round(active_cov * 100.0, 2)


def evaluate_predictions(
    gt_rallies: list[TimeInterval],
    pred_rallies: list[TimeInterval],
    dataset_name: str = "unnamed",
    split: str = "dev",
    run_label: str = "run",
    clip_start_sec: Optional[float] = None,
    clip_end_sec: Optional[float] = None,
    tiou_threshold: float = 0.50,
    runtime_sec: float = 0.0,
    estimated_cost_usd: float = 0.0,
) -> EvalReport:
    """Evaluate predicted rally intervals against frozen human ground truth."""
    gt_sorted = sorted(gt_rallies, key=lambda x: x.start_sec)
    pred_sorted = sorted(pred_rallies, key=lambda x: x.start_sec)

    all_starts = [x.start_sec for x in gt_sorted + pred_sorted] or [0.0]
    all_ends = [x.end_sec for x in gt_sorted + pred_sorted] or [1.0]
    c_start = clip_start_sec if clip_start_sec is not None else min(all_starts)
    c_end = clip_end_sec if clip_end_sec is not None else max(all_ends)

    pairs, fps, fns = _match_intervals(gt_sorted, pred_sorted, tiou_threshold=tiou_threshold)
    prec, rec, f1 = _f1_from_counts(len(pairs), len(fps), len(fns))

    strict_pairs, strict_fps, strict_fns = _match_intervals(gt_sorted, pred_sorted, tiou_threshold=0.70)
    _, _, strict_f1 = _f1_from_counts(len(strict_pairs), len(strict_fps), len(strict_fns))

    start_mae = (
        round(sum(m.start_err_sec for m in pairs) / len(pairs), 3) if pairs else 0.0
    )
    end_mae = (
        round(sum(m.end_err_sec for m in pairs) / len(pairs), 3) if pairs else 0.0
    )

    dead_red, active_cov = _coverage_metrics(gt_sorted, pred_sorted, c_start, c_end)

    return EvalReport(
        dataset_name=dataset_name,
        split=split,
        run_label=run_label,
        clip_start_sec=c_start,
        clip_end_sec=c_end,
        tiou_threshold=tiou_threshold,
        gt_count=len(gt_sorted),
        pred_count=len(pred_sorted),
        tp=len(pairs),
        fp=len(fps),
        fn=len(fns),
        precision=prec,
        recall=rec,
        f1=f1,
        strict_f1_07=strict_f1,
        start_mae_sec=start_mae,
        end_mae_sec=end_mae,
        dead_time_reduction_pct=dead_red,
        active_coverage_pct=active_cov,
        runtime_sec=round(runtime_sec, 2),
        estimated_cost_usd=round(estimated_cost_usd, 6),
        matches=pairs,
        false_positives=fps,
        false_negatives=fns,
    )


def append_eval_history(report: EvalReport, history_path: Path) -> None:
    history_path.parent.mkdir(parents=True, exist_ok=True)
    summary = report.model_dump(exclude={"matches", "false_positives", "false_negatives"})
    summary["timestamp"] = report.timestamp.isoformat()
    with history_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(summary, ensure_ascii=False) + "\n")


def _fmt_ts(sec: float) -> str:
    m, s = divmod(max(0.0, sec), 60.0)
    return f"{int(m):02d}:{s:04.1f}"


def format_console_summary(report: EvalReport) -> str:
    status = "PASS >=90%" if report.f1 >= 0.90 else "BELOW 90%"
    lines = [
        f"=== Pong-Sensei Eval [{report.dataset_name} | {report.run_label}] ({status}) ===",
        f"  F1@0.50 : {report.f1 * 100:5.1f}%  (Precision={report.precision * 100:.1f}%, Recall={report.recall * 100:.1f}%)",
        f"  F1@0.70 : {report.strict_f1_07 * 100:5.1f}%  (Strict boundary alignment)",
        f"  Counts  : GT={report.gt_count}, Pred={report.pred_count} -> TP={report.tp}, FP={report.fp}, FN={report.fn}",
        f"  MAE     : Start={report.start_mae_sec:.2f}s, End={report.end_mae_sec:.2f}s",
        f"  Coverage: Active={report.active_coverage_pct:.1f}%, Dead-Time Removed={report.dead_time_reduction_pct:.1f}%",
        f"  Perf    : Runtime={report.runtime_sec:.1f}s, Est.Cost=${report.estimated_cost_usd:.5f}",
    ]
    if report.false_positives:
        fp_str = ", ".join(f"{_fmt_ts(x.start_sec)}-{_fmt_ts(x.end_sec)}" for x in report.false_positives[:8])
        lines.append(f"  False Positives ({len(report.false_positives)}): {fp_str}")
    if report.false_negatives:
        fn_str = ", ".join(f"{_fmt_ts(x.start_sec)}-{_fmt_ts(x.end_sec)}" for x in report.false_negatives[:8])
        lines.append(f"  False Negatives ({len(report.false_negatives)}): {fn_str}")
    return "\n".join(lines)


def render_html_diff(report: EvalReport, output_path: Path) -> Path:
    """Render a zero-dependency visual timeline diff HTML report for fast error inspection."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    span = max(1.0, report.clip_end_sec - report.clip_start_sec)

    def _bar_style(iv: TimeInterval) -> str:
        left = max(0.0, min(100.0, ((iv.start_sec - report.clip_start_sec) / span) * 100.0))
        width = max(0.35, min(100.0 - left, (iv.duration / span) * 100.0))
        return f"left:{left:.3f}%;width:{width:.3f}%;"

    gt_bars = []
    for m in report.matches:
        tip = f"TP GT#{m.gt_index} {_fmt_ts(m.gt.start_sec)}-{_fmt_ts(m.gt.end_sec)} (tIoU={m.tiou:.2f})"
        gt_bars.append(f'<div class="bar gt-tp" style="{_bar_style(m.gt)}" title="{html.escape(tip)}"></div>')
    for fn in report.false_negatives:
        tip = f"MISSED (FN) {_fmt_ts(fn.start_sec)}-{_fmt_ts(fn.end_sec)} ({fn.duration:.1f}s)"
        gt_bars.append(f'<div class="bar gt-fn" style="{_bar_style(fn)}" title="{html.escape(tip)}"></div>')

    pred_bars = []
    for m in report.matches:
        tip = f"TP Pred#{m.pred_index} {_fmt_ts(m.pred.start_sec)}-{_fmt_ts(m.pred.end_sec)} (tIoU={m.tiou:.2f})"
        pred_bars.append(f'<div class="bar pred-tp" style="{_bar_style(m.pred)}" title="{html.escape(tip)}"></div>')
    for fp in report.false_positives:
        tip = f"FALSE POS (FP) {_fmt_ts(fp.start_sec)}-{_fmt_ts(fp.end_sec)} ({fp.duration:.1f}s)"
        pred_bars.append(f'<div class="bar pred-fp" style="{_bar_style(fp)}" title="{html.escape(tip)}"></div>')

    fp_rows = "\n".join(
        f"<tr><td>FP</td><td>{_fmt_ts(x.start_sec)}</td><td>{_fmt_ts(x.end_sec)}</td><td>{x.duration:.1f}s</td><td>{html.escape(x.note)}</td></tr>"
        for x in report.false_positives
    )
    fn_rows = "\n".join(
        f"<tr><td>FN (Missed)</td><td>{_fmt_ts(x.start_sec)}</td><td>{_fmt_ts(x.end_sec)}</td><td>{x.duration:.1f}s</td><td>{html.escape(x.note)}</td></tr>"
        for x in report.false_negatives
    )

    page = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>Pong-Sensei Eval Diff — {html.escape(report.dataset_name)}</title>
<style>
  body {{ background:#090d16; color:#e5e7eb; font-family:-apple-system,BlinkMacSystemFont,sans-serif; margin:24px; }}
  h1 {{ font-size:20px; margin:0 0 8px; }}
  .sub {{ color:#94a3b8; font-size:13px; margin-bottom:20px; }}
  .kpis {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(150px,1fr)); gap:12px; margin-bottom:24px; }}
  .kpi {{ background:#111827; border:1px solid #1f2937; border-radius:12px; padding:12px 14px; }}
  .kpi .lbl {{ color:#94a3b8; font-size:11px; text-transform:uppercase; }}
  .kpi .val {{ font-size:22px; font-weight:700; margin-top:4px; font-family:ui-monospace,monospace; }}
  .ok {{ color:#34d399; }} .warn {{ color:#fbbf24; }} .bad {{ color:#fb7185; }}
  .track-wrap {{ background:#111827; border:1px solid #1f2937; border-radius:14px; padding:16px; margin-bottom:24px; }}
  .track-label {{ font-size:12px; color:#cbd5e1; margin:8px 0 4px; font-weight:600; }}
  .track {{ position:relative; height:26px; background:#020617; border-radius:8px; overflow:hidden; border:1px solid #1e293b; }}
  .bar {{ position:absolute; top:2px; bottom:2px; border-radius:3px; opacity:0.92; }}
  .gt-tp {{ background:#10b981; }}
  .gt-fn {{ background:#f59e0b; border:1px solid #fef08a; }}
  .pred-tp {{ background:#38bdf8; }}
  .pred-fp {{ background:#f43f5e; border:1px solid #fecdd3; }}
  .legend {{ display:flex; gap:16px; font-size:12px; color:#cbd5e1; margin-top:12px; }}
  .dot {{ display:inline-block; width:10px; height:10px; border-radius:2px; margin-right:6px; }}
  table {{ width:100%; border-collapse:collapse; background:#111827; border-radius:12px; overflow:hidden; font-size:13px; }}
  th, td {{ text-align:left; padding:10px 12px; border-bottom:1px solid #1f2937; }}
  th {{ color:#94a3b8; font-size:11px; text-transform:uppercase; }}
</style>
</head>
<body>
  <h1>🏓 Pong-Sensei Eval: {html.escape(report.dataset_name)} ({html.escape(report.run_label)})</h1>
  <div class="sub">Split: {html.escape(report.split)} · Window: {_fmt_ts(report.clip_start_sec)} – {_fmt_ts(report.clip_end_sec)} · Runtime: {report.runtime_sec:.1f}s · Est. Cost: ${report.estimated_cost_usd:.5f}</div>

  <div class="kpis">
    <div class="kpi"><div class="lbl">F1 @ tIoU 0.50</div><div class="val {'ok' if report.f1 >= 0.90 else 'warn'}">{report.f1 * 100:.1f}%</div></div>
    <div class="kpi"><div class="lbl">Precision</div><div class="val">{report.precision * 100:.1f}%</div></div>
    <div class="kpi"><div class="lbl">Recall</div><div class="val">{report.recall * 100:.1f}%</div></div>
    <div class="kpi"><div class="lbl">Strict F1 @ 0.70</div><div class="val">{report.strict_f1_07 * 100:.1f}%</div></div>
    <div class="kpi"><div class="lbl">Boundary MAE</div><div class="val">{report.start_mae_sec:.2f}s / {report.end_mae_sec:.2f}s</div></div>
    <div class="kpi"><div class="lbl">TP / FP / FN</div><div class="val">{report.tp} / <span class="bad">{report.fp}</span> / <span class="warn">{report.fn}</span></div></div>
  </div>

  <div class="track-wrap">
    <div class="track-label">Human Ground Truth ({report.gt_count} rallies)</div>
    <div class="track">{''.join(gt_bars)}</div>
    <div class="track-label">Model Prediction ({report.pred_count} rallies)</div>
    <div class="track">{''.join(pred_bars)}</div>
    <div class="legend">
      <span><i class="dot" style="background:#10b981"></i>GT Matched (TP)</span>
      <span><i class="dot" style="background:#f59e0b"></i>GT Missed (FN)</span>
      <span><i class="dot" style="background:#38bdf8"></i>Pred Matched (TP)</span>
      <span><i class="dot" style="background:#f43f5e"></i>Pred False Positive (FP)</span>
    </div>
  </div>

  <table>
    <thead><tr><th>Error Type</th><th>Start</th><th>End</th><th>Duration</th><th>Note</th></tr></thead>
    <tbody>{fp_rows}{fn_rows if (fp_rows or fn_rows) else '<tr><td colspan="5">Zero errors — 100% match!</td></tr>'}</tbody>
  </table>
</body>
</html>
"""
    output_path.write_text(page, encoding="utf-8")
    return output_path
