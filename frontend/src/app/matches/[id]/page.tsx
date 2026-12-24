"use client";

import React, { useEffect, useMemo, useRef, useState } from "react";
import { useParams } from "next/navigation";
import Link from "next/link";
import {
  ArrowLeft,
  BarChart3,
  Film,
  Loader2,
  RefreshCw,
  Sparkles,
  Tag,
  AlertCircle,
  DollarSign,
} from "lucide-react";
import {
  addRally,
  flipGameFirstServer,
  generateReport,
  getMatch,
  groundTruthExportUrl,
  patchRally,
  resegmentMatch,
  toggleGameDivider,
} from "@/lib/api";
import type { MatchDetailResponse, RallyItem, TagCode, WinnerState } from "@/lib/types";
import { COPY } from "@/lib/i18n";
import { useLanguage } from "@/components/LanguageContext";
import { DualVideoPlayer, type DualPlayerHandle } from "@/components/DualVideoPlayer";
import { RapidTaggingPanel } from "@/components/RapidTaggingPanel";
import { StatsDashboard } from "@/components/StatsDashboard";
import { TacticalReportPanel } from "@/components/TacticalReportPanel";

type RightTab = "tagging" | "stats" | "report";
type RallyFilter = "all" | "lost" | "untagged";

export default function MatchWorkspacePage() {
  const params = useParams<{ id: string }>();
  const matchId = params.id;
  const { lang } = useLanguage();
  const t = COPY[lang];

  const [detail, setDetail] = useState<MatchDetailResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [rightTab, setRightTab] = useState<RightTab>("tagging");
  const [playMode, setPlayMode] = useState<"rapid" | "reel">("rapid");
  const [filter, setFilter] = useState<RallyFilter>("all");
  const [gameFilter, setGameFilter] = useState<number | "all">("all");
  const [playbackRate, setPlaybackRate] = useState<number>(1);
  const [activeRallyId, setActiveRallyId] = useState<string | null>(null);

  const [generatingReport, setGeneratingReport] = useState(false);
  const [reportError, setReportError] = useState<string | null>(null);

  const playerRef = useRef<DualPlayerHandle | null>(null);

  const fetchDetail = async () => {
    try {
      const data = await getMatch(matchId);
      setDetail(data);
      setError(null);
      setActiveRallyId((prev) => {
        if (prev && data.rallies.some((r) => r.id === prev)) return prev;
        // Default to first untagged rally, or first rally
        const firstUntagged = data.rallies.find((r) => r.winner === "untagged");
        return firstUntagged?.id || data.rallies[0]?.id || null;
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load match.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void fetchDetail();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [matchId]);

  // Auto-poll while background Flash-Lite segmentation is running
  useEffect(() => {
    if (!detail) return;
    if (detail.match.status !== "queued" && detail.match.status !== "segmenting") {
      return;
    }
    const timer = window.setInterval(() => {
      void fetchDetail();
    }, 2000);
    return () => window.clearInterval(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [detail?.match.status, matchId]);

  const visibleRallies = useMemo(() => {
    if (!detail) return [];
    return detail.rallies.filter((r) => {
      if (gameFilter !== "all" && r.game_no !== gameFilter) return false;
      if (filter === "lost") return r.winner === "opponent";
      if (filter === "untagged") return r.winner === "untagged";
      return true;
    });
  }, [detail, filter, gameFilter]);

  const activeRally: RallyItem | null = useMemo(() => {
    if (visibleRallies.length === 0) return null;
    return visibleRallies.find((r) => r.id === activeRallyId) || visibleRallies[0];
  }, [visibleRallies, activeRallyId]);

  const stepRally = (delta: number, listOverride?: RallyItem[]) => {
    const list = listOverride || visibleRallies;
    if (list.length === 0) return;
    const currentIdx = list.findIndex((r) => r.id === activeRally?.id);
    const nextIdx =
      currentIdx === -1
        ? 0
        : Math.max(0, Math.min(list.length - 1, currentIdx + delta));
    const next = list[nextIdx];
    setActiveRallyId(next.id);
    playerRef.current?.playRally(next);
  };

  const handlePatchRally = async (
    rallyId: string,
    patch: {
      winner?: WinnerState;
      tag_code?: TagCode | null;
      clear_tag_code?: boolean;
      note?: string;
      start_sec?: number;
      end_sec?: number;
      server?: "me" | "opponent";
      is_deleted?: boolean;
    },
    autoAdvance = false
  ) => {
    const currentIndexInVisible = visibleRallies.findIndex((r) => r.id === rallyId);
    const updated = await patchRally(matchId, rallyId, patch);
    setDetail(updated);

    if (patch.start_sec !== undefined || patch.end_sec !== undefined) {
      const updatedRally = updated.rallies.find((r) => r.id === rallyId);
      if (updatedRally) {
        playerRef.current?.playRally(updatedRally);
      }
    }

    if (autoAdvance) {
      const nextVisible = updated.rallies.filter((r) => {
        if (gameFilter !== "all" && r.game_no !== gameFilter) return false;
        if (filter === "lost") return r.winner === "opponent";
        if (filter === "untagged") return r.winner === "untagged";
        return true;
      });
      if (nextVisible.length > 0) {
        const targetIdx = patch.is_deleted
          ? Math.min(currentIndexInVisible, nextVisible.length - 1)
          : Math.min(currentIndexInVisible + 1, nextVisible.length - 1);
        const nextItem = nextVisible[Math.max(0, targetIdx)];
        if (nextItem) {
          setActiveRallyId(nextItem.id);
          playerRef.current?.playRally(nextItem);
        }
      }
    }
  };

  const handleToggleGameDivider = async (rallyId: string) => {
    const updated = await toggleGameDivider(matchId, rallyId);
    setDetail(updated);
  };

  const handleFlipFirstServer = async (gameNo: number) => {
    const updated = await flipGameFirstServer(matchId, gameNo);
    setDetail(updated);
  };

  const handleAddMissedRally = async (currentSec: number) => {
    const start = Math.max(0, Math.round((currentSec - 1.5) * 10) / 10);
    const end = Math.round((start + 5.0) * 10) / 10;
    const updated = await addRally(matchId, { start_sec: start, end_sec: end });
    setDetail(updated);
    const added = updated.rallies.find((r) => Math.abs(r.start_sec - start) < 0.2);
    if (added) {
      setActiveRallyId(added.id);
    }
  };

  const handleGenerateReport = async () => {
    setGeneratingReport(true);
    setReportError(null);
    try {
      const updated = await generateReport(matchId, { language: lang });
      setDetail(updated);
    } catch (err) {
      setReportError(err instanceof Error ? err.message : "Report generation failed.");
    } finally {
      setGeneratingReport(false);
    }
  };

  const handleJumpToRallySeq = (seq: number) => {
    if (!detail) return;
    const target = detail.rallies.find((r) => r.sequence_no === seq);
    if (!target) return;
    setFilter("all");
    setGameFilter("all");
    setActiveRallyId(target.id);
    playerRef.current?.playRally(target);
  };

  const handleRetrySegmentation = async () => {
    const updated = await resegmentMatch(matchId);
    setDetail(updated);
  };

  if (loading) {
    return (
      <div className="flex items-center justify-center py-24 text-sm text-slate-400">
        <Loader2 className="mr-2 h-5 w-5 animate-spin text-emerald-400" />
        Loading match...
      </div>
    );
  }

  if (error || !detail) {
    return (
      <div className="rounded-2xl border border-rose-500/40 bg-rose-500/10 p-6 text-sm text-rose-300">
        <p>{error || "Match not found."}</p>
        <Link href="/" className="mt-3 inline-block text-emerald-300 underline">
          {t.backHome}
        </Link>
      </div>
    );
  }

  const { match, stats } = detail;

  return (
    <div className="space-y-4">
      {/* Top Match Header Bar */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <Link
            href="/"
            className="inline-flex items-center gap-1 rounded-lg border border-slate-800 bg-slate-900 px-3 py-1.5 text-xs font-medium text-slate-300 hover:border-slate-700 hover:text-white transition"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            <span>{t.backHome}</span>
          </Link>
          <div>
            <h1 className="text-base font-bold text-white sm:text-lg">{match.title}</h1>
            <div className="flex flex-wrap items-center gap-2 text-[11px] text-slate-400">
              {match.opponent_name && <span>vs {match.opponent_name}</span>}
              <span>
                {stats.games_won} - {stats.games_lost} (
                {stats.games.map((g) => `${g.my_score}-${g.opponent_score}`).join(", ") || "0-0"})
              </span>
              <span className="inline-flex items-center gap-0.5 font-mono text-emerald-400">
                <DollarSign className="h-3 w-3" />
                {match.estimated_cost_usd.toFixed(4)}
              </span>
              {detail.rallies.length > 0 && (
                <a
                  href={groundTruthExportUrl(match.id)}
                  download={`${match.title}.gt.json`}
                  className="rounded border border-slate-700 bg-slate-900 px-1.5 py-0.5 text-[10px] text-slate-300 hover:border-emerald-500/60 hover:text-emerald-300 transition"
                >
                  {lang === "zh" ? "导出 GT (.json)" : "Export GT (.json)"}
                </a>
              )}
            </div>
          </div>
        </div>

        {/* Mode Switcher: Rapid Tag vs Pure Rally Reel */}
        <div className="flex items-center gap-2 rounded-xl border border-slate-800 bg-slate-900 p-1 text-xs">
          <button
            type="button"
            onClick={() => setPlayMode("rapid")}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 font-semibold transition ${
              playMode === "rapid"
                ? "bg-emerald-500 text-slate-950"
                : "text-slate-400 hover:text-white"
            }`}
          >
            <Tag className="h-3.5 w-3.5" />
            <span>{t.modeRapid}</span>
          </button>
          <button
            type="button"
            onClick={() => setPlayMode("reel")}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 font-semibold transition ${
              playMode === "reel"
                ? "bg-amber-400 text-slate-950"
                : "text-slate-400 hover:text-white"
            }`}
          >
            <Film className="h-3.5 w-3.5" />
            <span>{t.modeReel}</span>
          </button>
        </div>
      </div>

      {/* Processing / Error Banner */}
      {(match.status === "queued" || match.status === "segmenting") && (
        <div className="flex items-center justify-between gap-3 rounded-2xl border border-amber-500/30 bg-amber-500/10 px-4 py-3 text-xs text-amber-200">
          <div className="flex items-center gap-2.5">
            <Loader2 className="h-4 w-4 animate-spin text-amber-400" />
            <span>
              <strong>{t.statusSegmenting}</strong> — {match.progress_message}
            </span>
          </div>
        </div>
      )}

      {match.status === "failed" && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-rose-500/40 bg-rose-500/10 px-4 py-3 text-xs text-rose-200">
          <div className="flex items-center gap-2">
            <AlertCircle className="h-4 w-4 text-rose-400 shrink-0" />
            <span>{match.error_message || t.statusFailed}</span>
          </div>
          <button
            type="button"
            onClick={handleRetrySegmentation}
            className="inline-flex items-center gap-1 rounded-lg bg-rose-500 px-3 py-1.5 font-semibold text-white hover:bg-rose-400"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            <span>{lang === "zh" ? "重试切分" : "Retry"}</span>
          </button>
        </div>
      )}

      {/* Main Split Workspace */}
      <div className="grid gap-6 lg:grid-cols-[1.25fr_1fr] items-start">
        {/* Left: Unified Video Player + Reel Filters */}
        <div className="space-y-3 lg:sticky lg:top-20">
          <DualVideoPlayer
            ref={playerRef}
            match={match}
            activeRally={activeRally}
            playMode={playMode}
            playbackRate={playbackRate}
            onPlaybackRateChange={setPlaybackRate}
            onRallyEnded={() => stepRally(1)}
            onAddMissedRally={handleAddMissedRally}
          />

          {/* Filter Strip (Pure Rally Reel / Lost Points Only / By Game) */}
          <div className="flex flex-wrap items-center gap-1.5 text-xs">
            {(
              [
                { id: "all", label: t.filterAll },
                { id: "lost", label: t.filterLost },
                { id: "untagged", label: t.filterUntagged },
              ] as const
            ).map((f) => (
              <button
                key={f.id}
                type="button"
                onClick={() => setFilter(f.id)}
                className={`rounded-full px-3 py-1 font-medium transition ${
                  filter === f.id
                    ? "bg-emerald-500/20 text-emerald-300 border border-emerald-500/40"
                    : "border border-slate-800 bg-slate-900 text-slate-400 hover:text-white"
                }`}
              >
                {f.label}
              </button>
            ))}

            {stats.games.length > 1 && (
              <>
                <span className="mx-1 text-slate-700">|</span>
                <button
                  type="button"
                  onClick={() => setGameFilter("all")}
                  className={`rounded-full px-2.5 py-1 font-mono text-[11px] ${
                    gameFilter === "all"
                      ? "bg-slate-700 text-white"
                      : "bg-slate-900 text-slate-400 hover:text-white"
                  }`}
                >
                  All G
                </button>
                {stats.games.map((g) => (
                  <button
                    key={g.game_no}
                    type="button"
                    onClick={() => setGameFilter(g.game_no)}
                    className={`rounded-full px-2.5 py-1 font-mono text-[11px] ${
                      gameFilter === g.game_no
                        ? "bg-slate-700 text-white"
                        : "bg-slate-900 text-slate-400 hover:text-white"
                    }`}
                  >
                    G{g.game_no}
                  </button>
                ))}
              </>
            )}
          </div>
        </div>

        {/* Right: 3-Tab Review & AI Coach Panel */}
        <div className="space-y-4">
          <div className="grid grid-cols-3 gap-1.5 rounded-xl border border-slate-800 bg-slate-900 p-1 text-xs">
            <button
              type="button"
              onClick={() => setRightTab("tagging")}
              className={`flex items-center justify-center gap-1.5 rounded-lg py-2 font-semibold transition ${
                rightTab === "tagging"
                  ? "bg-slate-800 text-emerald-300 shadow"
                  : "text-slate-400 hover:text-white"
              }`}
            >
              <Tag className="h-3.5 w-3.5" />
              <span>{t.tabTagging}</span>
            </button>
            <button
              type="button"
              onClick={() => setRightTab("stats")}
              className={`flex items-center justify-center gap-1.5 rounded-lg py-2 font-semibold transition ${
                rightTab === "stats"
                  ? "bg-slate-800 text-emerald-300 shadow"
                  : "text-slate-400 hover:text-white"
              }`}
            >
              <BarChart3 className="h-3.5 w-3.5" />
              <span>{t.tabStats}</span>
            </button>
            <button
              type="button"
              onClick={() => setRightTab("report")}
              className={`flex items-center justify-center gap-1.5 rounded-lg py-2 font-semibold transition ${
                rightTab === "report"
                  ? "bg-slate-800 text-emerald-300 shadow"
                  : "text-slate-400 hover:text-white"
              }`}
            >
              <Sparkles className="h-3.5 w-3.5" />
              <span>{t.tabReport}</span>
            </button>
          </div>

          {rightTab === "tagging" && (
            <RapidTaggingPanel
              detail={detail}
              visibleRallies={visibleRallies}
              activeRally={activeRally}
              onSelectRally={(r) => {
                setActiveRallyId(r.id);
                playerRef.current?.playRally(r);
              }}
              onStepRally={(delta) => stepRally(delta)}
              onPatchRally={handlePatchRally}
              onToggleGameDivider={handleToggleGameDivider}
              onFlipFirstServer={handleFlipFirstServer}
              onReplay={() => activeRally && playerRef.current?.playRally(activeRally)}
            />
          )}

          {rightTab === "stats" && <StatsDashboard stats={stats} />}

          {rightTab === "report" && (
            <TacticalReportPanel
              detail={detail}
              generating={generatingReport}
              reportError={reportError}
              onGenerateReport={handleGenerateReport}
              onJumpToRallySeq={handleJumpToRallySeq}
            />
          )}
        </div>
      </div>
    </div>
  );
}
