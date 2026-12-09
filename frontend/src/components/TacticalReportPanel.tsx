"use client";

import React from "react";
import { Sparkles, Download, AlertTriangle, Loader2, PlayCircle } from "lucide-react";
import type { MatchDetailResponse } from "@/lib/types";
import { COPY } from "@/lib/i18n";
import { markdownReportUrl } from "@/lib/api";
import { useLanguage } from "./LanguageContext";

interface TacticalReportPanelProps {
  detail: MatchDetailResponse;
  generating: boolean;
  reportError: string | null;
  onGenerateReport: () => Promise<void>;
  onJumpToRallySeq: (sequenceNo: number) => void;
}

export function TacticalReportPanel({
  detail,
  generating,
  reportError,
  onGenerateReport,
  onJumpToRallySeq,
}: TacticalReportPanelProps) {
  const { lang } = useLanguage();
  const t = COPY[lang];

  const stored = detail.report;
  const hasTagged = detail.stats.tagged_rallies > 0;

  const renderTextWithCitations = (text: string) => {
    const parts = text.split(/(\[#\d+\])/g);
    return parts.map((part, idx) => {
      const m = part.match(/^\[#(\d+)\]$/);
      if (!m) return <React.Fragment key={idx}>{part}</React.Fragment>;
      const seq = Number(m[1]);
      return (
        <button
          key={idx}
          type="button"
          onClick={() => onJumpToRallySeq(seq)}
          className="mx-0.5 inline-flex items-center gap-0.5 rounded bg-emerald-500/20 px-1.5 py-0.5 font-mono text-[11px] font-bold text-emerald-300 hover:bg-emerald-500 hover:text-slate-950 transition"
        >
          #{seq}
        </button>
      );
    });
  };

  return (
    <div className="space-y-4">
      {/* Action Header */}
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-slate-800 bg-slate-900/70 p-4">
        <div className="text-xs text-slate-300">
          {stored?.is_stale ? (
            <span className="inline-flex items-center gap-1.5 text-amber-300">
              <AlertTriangle className="h-4 w-4 shrink-0" />
              {t.reportStale}
            </span>
          ) : !hasTagged ? (
            <span className="text-slate-400">{t.needTagsForReport}</span>
          ) : (
            <span className="text-slate-400">
              {t.estCost}:{" "}
              <span className="font-mono text-emerald-400">
                ${detail.match.estimated_cost_usd.toFixed(4)}
              </span>
            </span>
          )}
        </div>

        <div className="flex items-center gap-2">
          {stored && (
            <a
              href={markdownReportUrl(detail.match.id)}
              download={`${detail.match.title}-report.md`}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800 px-3 py-2 text-xs font-medium text-slate-200 hover:border-slate-500 transition"
            >
              <Download className="h-3.5 w-3.5" />
              <span>{t.downloadMd}</span>
            </a>
          )}

          <button
            type="button"
            disabled={!hasTagged || generating}
            onClick={onGenerateReport}
            className="inline-flex items-center gap-1.5 rounded-lg bg-gradient-to-r from-emerald-500 to-teal-500 px-4 py-2 text-xs font-bold text-slate-950 shadow-lg hover:from-emerald-400 hover:to-teal-400 disabled:opacity-40 transition"
          >
            {generating ? (
              <>
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
                <span>{t.generating}</span>
              </>
            ) : (
              <>
                <Sparkles className="h-3.5 w-3.5" />
                <span>{stored ? t.regenerateReport : t.generateReport}</span>
              </>
            )}
          </button>
        </div>
      </div>

      {reportError && (
        <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 p-3 text-xs text-rose-300">
          {reportError}
        </div>
      )}

      {stored ? (
        <div className="space-y-4">
          {/* TL;DR */}
          <div className="rounded-2xl border border-emerald-500/30 bg-emerald-500/5 p-4">
            <h3 className="mb-1.5 text-xs font-bold uppercase tracking-wider text-emerald-300">
              {t.tldr}
            </h3>
            <p className="text-sm leading-relaxed text-slate-100">
              {renderTextWithCitations(stored.report.tldr)}
            </p>
          </div>

          {/* Top Issues with Clickable Evidence Rallies */}
          <div className="space-y-3">
            <h3 className="text-xs font-bold uppercase tracking-wider text-rose-300">
              {t.topIssues}
            </h3>
            {stored.report.top_issues.map((issue, idx) => (
              <div
                key={idx}
                className="rounded-2xl border border-slate-800 bg-slate-900/70 p-4 space-y-2"
              >
                <div className="flex items-start justify-between gap-2">
                  <h4 className="text-sm font-bold text-white">
                    {idx + 1}. {issue.title}
                  </h4>
                  <span className="shrink-0 rounded-full bg-rose-500/15 px-2.5 py-0.5 text-[11px] font-medium text-rose-300 border border-rose-500/30">
                    {issue.impact}
                  </span>
                </div>
                <p className="text-xs leading-relaxed text-slate-300">
                  {renderTextWithCitations(issue.analysis)}
                </p>
                {issue.evidence_rallies.length > 0 && (
                  <div className="flex flex-wrap items-center gap-1.5 pt-1">
                    {issue.evidence_rallies.map((seq) => (
                      <button
                        key={seq}
                        type="button"
                        onClick={() => onJumpToRallySeq(seq)}
                        className="inline-flex items-center gap-1 rounded-full bg-slate-800 px-2.5 py-1 font-mono text-[11px] font-semibold text-emerald-300 hover:bg-emerald-500 hover:text-slate-950 transition"
                      >
                        <PlayCircle className="h-3 w-3" />
                        <span>#{seq}</span>
                      </button>
                    ))}
                  </div>
                )}
              </div>
            ))}
          </div>

          {/* Strengths & Adjustments */}
          <div className="grid gap-4 sm:grid-cols-2">
            <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-4">
              <h3 className="mb-2 text-xs font-bold uppercase tracking-wider text-emerald-300">
                {t.strengths}
              </h3>
              <ul className="space-y-2 text-xs text-slate-300">
                {stored.report.strengths.map((s, i) => (
                  <li key={i} className="leading-relaxed">
                    • {renderTextWithCitations(s)}
                  </li>
                ))}
              </ul>
            </div>

            <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-4">
              <h3 className="mb-2 text-xs font-bold uppercase tracking-wider text-amber-300">
                {t.adjustments}
              </h3>
              <ul className="space-y-2 text-xs text-slate-300">
                {stored.report.next_match_adjustments.map((a, i) => (
                  <li key={i} className="leading-relaxed">
                    • {renderTextWithCitations(a)}
                  </li>
                ))}
              </ul>
            </div>
          </div>

          {/* Drills */}
          <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-4 space-y-3">
            <h3 className="text-xs font-bold uppercase tracking-wider text-sky-300">
              {t.drills}
            </h3>
            <div className="space-y-2.5">
              {stored.report.drills.map((d, i) => (
                <div
                  key={i}
                  className="rounded-xl border border-slate-800 bg-slate-950/60 p-3 text-xs space-y-1"
                >
                  <div className="font-bold text-white">{d.name}</div>
                  <div className="text-slate-300">{d.setup}</div>
                  <div className="text-emerald-300 font-medium">🎯 {d.goal}</div>
                </div>
              ))}
            </div>
          </div>

          {stored.usage && (
            <div className="text-right font-mono text-[11px] text-slate-500">
              Model: {stored.model} · Tokens: {stored.usage.total_tokens.toLocaleString()} ·
              Report cost: ~${stored.usage.estimated_cost_usd.toFixed(5)}
            </div>
          )}
        </div>
      ) : (
        <div className="rounded-2xl border border-dashed border-slate-800 bg-slate-900/30 p-10 text-center text-xs text-slate-400">
          {hasTagged ? (
            <span>
              {lang === "zh"
                ? "点击上方「生成 AI 战术报告」，AI 教练将基于你 100% 确认过的比分、失误原因和语音备注生成专属复盘。"
                : "Click 'Generate AI Coach Report' above to synthesize tactical insights from your verified tags and notes."}
            </span>
          ) : (
            <span>{t.needTagsForReport}</span>
          )}
        </div>
      )}
    </div>
  );
}
