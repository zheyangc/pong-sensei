"use client";

import React, { useEffect, useRef, useState } from "react";
import {
  Check,
  Mic,
  MicOff,
  Scissors,
  Trash2,
  ArrowLeftRight,
  ChevronLeft,
  ChevronRight,
  SkipForward,
} from "lucide-react";
import type { MatchDetailResponse, RallyItem, TagCode, WinnerState } from "@/lib/types";
import { COPY, LOSS_TAGS, WIN_TAGS, formatTime, tagLabel } from "@/lib/i18n";
import { useLanguage } from "./LanguageContext";

interface RapidTaggingPanelProps {
  detail: MatchDetailResponse;
  visibleRallies: RallyItem[];
  activeRally: RallyItem | null;
  onSelectRally: (rally: RallyItem) => void;
  onStepRally: (delta: number) => void;
  onPatchRally: (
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
    autoAdvance?: boolean
  ) => Promise<void>;
  onToggleGameDivider: (rallyId: string) => Promise<void>;
  onFlipFirstServer: (gameNo: number) => Promise<void>;
  onReplay: () => void;
}

export function RapidTaggingPanel({
  detail,
  visibleRallies,
  activeRally,
  onSelectRally,
  onStepRally,
  onPatchRally,
  onToggleGameDivider,
  onFlipFirstServer,
  onReplay,
}: RapidTaggingPanelProps) {
  const { lang } = useLanguage();
  const t = COPY[lang];

  const [noteDraft, setNoteDraft] = useState("");
  const [listening, setListening] = useState(false);
  const recognitionRef = useRef<{ stop: () => void } | null>(null);
  const noteInputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    setNoteDraft(activeRally?.note || "");
  }, [activeRally?.id, activeRally?.note]);

  // Build running score map per rally id
  const scoreByRallyId = new Map<string, string>();
  for (const g of detail.stats.games) {
    for (const pt of g.score_progression) {
      scoreByRallyId.set(pt.rally_id, `${pt.me_score}-${pt.opponent_score}`);
    }
  }

  const startVoiceNote = () => {
    if (!activeRally) return;
    if (listening) {
      recognitionRef.current?.stop();
      setListening(false);
      return;
    }

    const w = window as unknown as {
      SpeechRecognition?: new () => {
        lang: string;
        interimResults: boolean;
        maxAlternatives: number;
        onresult: (ev: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void;
        onend: () => void;
        onerror: () => void;
        start: () => void;
        stop: () => void;
      };
      webkitSpeechRecognition?: new () => {
        lang: string;
        interimResults: boolean;
        maxAlternatives: number;
        onresult: (ev: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void;
        onend: () => void;
        onerror: () => void;
        start: () => void;
        stop: () => void;
      };
    };

    const SpeechRec = w.SpeechRecognition || w.webkitSpeechRecognition;
    if (!SpeechRec) {
      alert(
        lang === "zh"
          ? "当前浏览器不支持免费语音转写（请使用 Chrome/Safari，或直接手动输入文字备注）。"
          : "Web Speech API is not supported in this browser. Use Chrome/Safari or type your note."
      );
      return;
    }

    const rec = new SpeechRec();
    rec.lang = lang === "zh" ? "zh-CN" : "en-US";
    rec.interimResults = false;
    rec.maxAlternatives = 1;
    rec.onresult = (ev) => {
      const transcript = ev.results?.[0]?.[0]?.transcript?.trim();
      if (transcript && activeRally) {
        const merged = noteDraft ? `${noteDraft}；${transcript}` : transcript;
        setNoteDraft(merged);
        void onPatchRally(activeRally.id, { note: merged }, false);
      }
    };
    rec.onend = () => setListening(false);
    rec.onerror = () => setListening(false);
    recognitionRef.current = rec;
    setListening(true);
    rec.start();
  };

  // Global keyboard shortcuts for 60-second rapid tagging!
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (!activeRally) return;
      const tag = (e.target as HTMLElement | null)?.tagName;
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
      if (e.metaKey || e.ctrlKey || e.altKey) return;

      const key = e.key.toLowerCase();
      if (key === "w") {
        e.preventDefault();
        void onPatchRally(activeRally.id, { winner: "me", clear_tag_code: true }, false);
      } else if (key === "l") {
        e.preventDefault();
        void onPatchRally(activeRally.id, { winner: "opponent", clear_tag_code: true }, false);
      } else if (key === " ") {
        e.preventDefault();
        onStepRally(1);
      } else if (key === "r") {
        e.preventDefault();
        onReplay();
      } else if (key === "arrowleft" || key === "k") {
        e.preventDefault();
        onStepRally(-1);
      } else if (key === "arrowright" || key === "j") {
        e.preventDefault();
        onStepRally(1);
      } else if (key === "n" && activeRally.sequence_no > 1) {
        e.preventDefault();
        void onToggleGameDivider(activeRally.id);
      } else if (key === "x") {
        e.preventDefault();
        void onPatchRally(activeRally.id, { is_deleted: true }, true);
      } else if (key === "v") {
        e.preventDefault();
        startVoiceNote();
      } else if (["1", "2", "3", "4", "5", "6"].includes(key)) {
        if (activeRally.winner === "me") {
          const item = WIN_TAGS.find((t) => t.hotkey === key);
          if (item) {
            e.preventDefault();
            void onPatchRally(activeRally.id, { tag_code: item.code }, true);
          }
        } else if (activeRally.winner === "opponent") {
          const item = LOSS_TAGS.find((t) => t.hotkey === key);
          if (item) {
            e.preventDefault();
            void onPatchRally(activeRally.id, { tag_code: item.code }, true);
          }
        }
      }
    };

    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeRally, noteDraft, listening]);

  const reasonTags =
    activeRally?.winner === "me"
      ? WIN_TAGS
      : activeRally?.winner === "opponent"
      ? LOSS_TAGS
      : [];

  return (
    <div className="flex flex-col gap-4">
      {/* Active Rally Rapid-Tag Deck */}
      {activeRally ? (
        <div className="rounded-2xl border border-slate-800 bg-slate-900/80 p-4 space-y-4">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <span className="rounded-lg bg-emerald-500/15 px-2.5 py-1 text-xs font-bold text-emerald-300 border border-emerald-500/30">
                #{activeRally.sequence_no}
              </span>
              <span className="text-xs font-semibold text-slate-200">
                {t.gamePrefix}
                {activeRally.game_no}
                {t.gameSuffix}
              </span>
              <button
                type="button"
                onClick={() => onFlipFirstServer(activeRally.game_no)}
                className="inline-flex items-center gap-1 rounded-md border border-slate-700 bg-slate-800 px-2 py-0.5 text-[11px] text-slate-300 hover:border-emerald-500/50 hover:text-white transition"
                title={t.flipServer}
              >
                <ArrowLeftRight className="h-3 w-3 text-emerald-400" />
                <span>{activeRally.server === "me" ? t.meServe : t.oppServe}</span>
              </button>
            </div>

            <div className="flex items-center gap-1">
              <button
                type="button"
                onClick={() => onStepRally(-1)}
                className="rounded-lg bg-slate-800 p-1.5 text-slate-300 hover:bg-slate-700"
                title="Prev"
              >
                <ChevronLeft className="h-4 w-4" />
              </button>
              <button
                type="button"
                onClick={() => onStepRally(1)}
                className="rounded-lg bg-slate-800 p-1.5 text-slate-300 hover:bg-slate-700"
                title="Next"
              >
                <ChevronRight className="h-4 w-4" />
              </button>
            </div>
          </div>

          {/* Step 1: Big W / L Buttons */}
          <div className="grid grid-cols-2 gap-3">
            <button
              type="button"
              onClick={() =>
                onPatchRally(activeRally.id, { winner: "me", clear_tag_code: true }, false)
              }
              className={`flex items-center justify-center gap-2 rounded-xl py-3.5 text-sm font-bold transition ${
                activeRally.winner === "me"
                  ? "bg-emerald-500 text-slate-950 shadow-lg shadow-emerald-950/60 ring-2 ring-emerald-300"
                  : "bg-emerald-500/15 text-emerald-300 border border-emerald-500/30 hover:bg-emerald-500/25"
              }`}
            >
              {activeRally.winner === "me" && <Check className="h-4 w-4" />}
              <span>{t.iWon}</span>
            </button>

            <button
              type="button"
              onClick={() =>
                onPatchRally(activeRally.id, { winner: "opponent", clear_tag_code: true }, false)
              }
              className={`flex items-center justify-center gap-2 rounded-xl py-3.5 text-sm font-bold transition ${
                activeRally.winner === "opponent"
                  ? "bg-rose-500 text-white shadow-lg shadow-rose-950/60 ring-2 ring-rose-300"
                  : "bg-rose-500/15 text-rose-300 border border-rose-500/30 hover:bg-rose-500/25"
              }`}
            >
              {activeRally.winner === "opponent" && <Check className="h-4 w-4" />}
              <span>{t.iLost}</span>
            </button>
          </div>

          {/* Step 2: Dynamic 1-click Reason Pills (auto-advance on click!) */}
          {reasonTags.length > 0 && (
            <div className="space-y-2">
              <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
                {reasonTags.map((item) => {
                  const selected = activeRally.tag_code === item.code;
                  return (
                    <button
                      key={item.code}
                      type="button"
                      onClick={() =>
                        onPatchRally(activeRally.id, { tag_code: item.code }, true)
                      }
                      className={`flex items-center justify-between rounded-lg px-2.5 py-2 text-xs font-medium transition ${
                        selected
                          ? "bg-amber-400 text-slate-950 font-bold"
                          : "border border-slate-700 bg-slate-800/90 text-slate-200 hover:border-amber-400/60 hover:text-white"
                      }`}
                    >
                      <span className="truncate">{item[lang]}</span>
                      <span
                        className={`ml-1 rounded px-1 py-0.5 text-[10px] font-mono ${
                          selected ? "bg-black/20 text-slate-950" : "bg-slate-900 text-slate-400"
                        }`}
                      >
                        {item.hotkey}
                      </span>
                    </button>
                  );
                })}
              </div>

              <button
                type="button"
                onClick={() => onStepRally(1)}
                className="flex w-full items-center justify-center gap-1.5 rounded-lg border border-slate-800 bg-slate-950/70 py-1.5 text-[11px] text-slate-400 hover:text-slate-200 transition"
              >
                <SkipForward className="h-3.5 w-3.5" />
                <span>{t.skipReason}</span>
              </button>
            </div>
          )}

          {/* Voice Note & Quick Text Note */}
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={startVoiceNote}
              className={`inline-flex shrink-0 items-center gap-1.5 rounded-lg px-3 py-2 text-xs font-medium transition ${
                listening
                  ? "bg-rose-500 text-white animate-pulse"
                  : "border border-slate-700 bg-slate-800 text-slate-200 hover:border-emerald-500/60"
              }`}
            >
              {listening ? <MicOff className="h-3.5 w-3.5" /> : <Mic className="h-3.5 w-3.5 text-emerald-400" />}
              <span>{listening ? t.voiceListening : t.voiceHold}</span>
            </button>
            <input
              ref={noteInputRef}
              type="text"
              value={noteDraft}
              onChange={(e) => setNoteDraft(e.target.value)}
              onBlur={() => {
                if (noteDraft !== activeRally.note) {
                  void onPatchRally(activeRally.id, { note: noteDraft }, false);
                }
              }}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  void onPatchRally(activeRally.id, { note: noteDraft }, false);
                  noteInputRef.current?.blur();
                }
              }}
              placeholder={t.notePlaceholder}
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-slate-100 placeholder-slate-500 focus:border-emerald-500 focus:outline-none"
            />
          </div>

          {/* Rally Utility Actions: Fine-tune Start & End (0.1s precision), Game Divider, Delete */}
          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-800 pt-3 text-[11px]">
            <div className="flex flex-wrap items-center gap-2 text-slate-300">
              <div className="inline-flex items-center gap-1 rounded-lg border border-slate-800 bg-slate-950 px-2 py-1">
                <span className="text-slate-500">{lang === "zh" ? "起" : "Start"}</span>
                <button
                  type="button"
                  onClick={() =>
                    onPatchRally(
                      activeRally.id,
                      { start_sec: Math.max(0, Math.round((activeRally.start_sec - 0.5) * 10) / 10) },
                      false
                    )
                  }
                  className="rounded bg-slate-800 px-1.5 py-0.5 font-mono hover:bg-slate-700 hover:text-white"
                >
                  -0.5s
                </button>
                <span className="font-mono font-semibold text-emerald-300">
                  {formatTime(activeRally.start_sec)}.{Math.floor((activeRally.start_sec % 1) * 10)}
                </span>
                <button
                  type="button"
                  onClick={() =>
                    onPatchRally(
                      activeRally.id,
                      {
                        start_sec: Math.min(
                          Math.max(0, activeRally.end_sec - 0.5),
                          Math.round((activeRally.start_sec + 0.5) * 10) / 10
                        ),
                      },
                      false
                    )
                  }
                  className="rounded bg-slate-800 px-1.5 py-0.5 font-mono hover:bg-slate-700 hover:text-white"
                >
                  +0.5s
                </button>
              </div>

              <div className="inline-flex items-center gap-1 rounded-lg border border-slate-800 bg-slate-950 px-2 py-1">
                <span className="text-slate-500">{lang === "zh" ? "止" : "End"}</span>
                <button
                  type="button"
                  onClick={() =>
                    onPatchRally(
                      activeRally.id,
                      {
                        end_sec: Math.max(
                          activeRally.start_sec + 0.5,
                          Math.round((activeRally.end_sec - 0.5) * 10) / 10
                        ),
                      },
                      false
                    )
                  }
                  className="rounded bg-slate-800 px-1.5 py-0.5 font-mono hover:bg-slate-700 hover:text-white"
                >
                  -0.5s
                </button>
                <span className="font-mono font-semibold text-amber-300">
                  {formatTime(activeRally.end_sec)}.{Math.floor((activeRally.end_sec % 1) * 10)}
                </span>
                <button
                  type="button"
                  onClick={() =>
                    onPatchRally(
                      activeRally.id,
                      { end_sec: Math.round((activeRally.end_sec + 0.5) * 10) / 10 },
                      false
                    )
                  }
                  className="rounded bg-slate-800 px-1.5 py-0.5 font-mono hover:bg-slate-700 hover:text-white"
                >
                  +0.5s
                </button>
              </div>
            </div>

            <div className="flex items-center gap-2">
              {activeRally.sequence_no > 1 && (
                <button
                  type="button"
                  onClick={() => onToggleGameDivider(activeRally.id)}
                  className="inline-flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-800/80 px-2 py-1 text-slate-300 hover:border-amber-400/50 hover:text-amber-300 transition"
                >
                  <Scissors className="h-3 w-3" />
                  <span>{t.newGameDivider}</span>
                </button>
              )}
              <button
                type="button"
                onClick={() => onPatchRally(activeRally.id, { is_deleted: true }, true)}
                className="inline-flex items-center gap-1 rounded-lg border border-rose-500/30 bg-rose-500/10 px-2 py-1 text-rose-300 hover:bg-rose-500/20 transition"
              >
                <Trash2 className="h-3 w-3" />
                <span>{t.deleteRally}</span>
              </button>
            </div>
          </div>
        </div>
      ) : (
        <div className="rounded-2xl border border-slate-800 bg-slate-900/60 p-6 text-center text-sm text-slate-400">
          {lang === "zh" ? "当前筛选条件下没有回合。" : "No rallies match this filter."}
        </div>
      )}

      {/* Compact Point-by-Point Timeline */}
      <div className="max-h-[420px] space-y-1.5 overflow-y-auto pr-1">
        {visibleRallies.map((rally, idx) => {
          const prev = idx > 0 ? visibleRallies[idx - 1] : null;
          const showGameHeader = !prev || prev.game_no !== rally.game_no;
          const gStat = detail.stats.games.find((g) => g.game_no === rally.game_no);
          const isSelected = activeRally?.id === rally.id;

          return (
            <React.Fragment key={rally.id}>
              {showGameHeader && (
                <div className="sticky top-0 z-10 flex items-center justify-between rounded-lg bg-slate-950/95 px-3 py-1.5 text-[11px] font-semibold text-slate-300 border border-slate-800/90 backdrop-blur">
                  <span>
                    {t.gamePrefix}
                    {rally.game_no}
                    {t.gameSuffix}
                    {gStat ? ` · ${gStat.my_score} - ${gStat.opponent_score}` : ""}
                  </span>
                  <button
                    type="button"
                    onClick={() => onFlipFirstServer(rally.game_no)}
                    className="text-emerald-400 hover:underline"
                  >
                    {t.flipServer}
                  </button>
                </div>
              )}

              <button
                type="button"
                onClick={() => onSelectRally(rally)}
                className={`flex w-full items-center justify-between gap-2 rounded-xl border px-3 py-2 text-left text-xs transition ${
                  isSelected
                    ? "border-emerald-500 bg-emerald-500/10 text-white"
                    : "border-slate-800/80 bg-slate-900/50 text-slate-300 hover:border-slate-700 hover:bg-slate-900"
                }`}
              >
                <div className="flex min-w-0 items-center gap-2">
                  <span
                    className={`h-2.5 w-2.5 shrink-0 rounded-full ${
                      rally.winner === "me"
                        ? "bg-emerald-400"
                        : rally.winner === "opponent"
                        ? "bg-rose-400"
                        : "bg-slate-600"
                    }`}
                  />
                  <span className="font-mono font-semibold text-slate-200">
                    #{rally.sequence_no}
                  </span>
                  <span className="font-mono text-[11px] text-slate-500">
                    {formatTime(rally.start_sec)}
                  </span>
                  <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[10px] text-slate-400">
                    {rally.server === "me" ? t.meServe : t.oppServe}
                  </span>
                  {rally.tag_code && (
                    <span className="truncate rounded bg-slate-800/90 px-1.5 py-0.5 text-[11px] text-amber-300">
                      {tagLabel(rally.tag_code, lang)}
                    </span>
                  )}
                  {rally.note && (
                    <span className="truncate text-[11px] text-slate-400">· {rally.note}</span>
                  )}
                </div>

                <span className="shrink-0 font-mono text-xs font-bold text-slate-200">
                  {scoreByRallyId.get(rally.id) || "--"}
                </span>
              </button>
            </React.Fragment>
          );
        })}
      </div>
    </div>
  );
}
