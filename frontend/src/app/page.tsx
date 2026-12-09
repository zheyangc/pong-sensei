"use client";

import React, { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import {
  Upload,
  Youtube,
  Trash2,
  ArrowRight,
  Clock,
  CheckCircle2,
  Loader2,
  AlertCircle,
  DollarSign,
} from "lucide-react";
import {
  createYouTubeMatch,
  deleteMatch,
  listMatches,
  uploadLocalMatch,
} from "@/lib/api";
import type { MatchSummaryResponse } from "@/lib/types";
import { COPY } from "@/lib/i18n";
import { useLanguage } from "@/components/LanguageContext";
import { CameraGuideCard } from "@/components/CameraGuideCard";

export default function HomePage() {
  const router = useRouter();
  const { lang } = useLanguage();
  const t = COPY[lang];

  const [matches, setMatches] = useState<MatchSummaryResponse[]>([]);
  const [loadingList, setLoadingList] = useState(true);
  const [listError, setListError] = useState<string | null>(null);

  const [mode, setMode] = useState<"upload" | "youtube">("upload");
  const [title, setTitle] = useState("");
  const [opponentName, setOpponentName] = useState("");
  const [youtubeUrl, setYoutubeUrl] = useState("");
  const [clipStart, setClipStart] = useState("");
  const [clipEnd, setClipEnd] = useState("");
  const [myStyle, setMyStyle] = useState("");
  const [opponentStyle, setOpponentStyle] = useState("");
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [fileDurationSec, setFileDurationSec] = useState<number | null>(null);

  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);

  const refresh = async () => {
    try {
      const data = await listMatches();
      setMatches(data);
      setListError(null);
    } catch (err) {
      setListError(err instanceof Error ? err.message : "Failed to connect to backend.");
    } finally {
      setLoadingList(false);
    }
  };

  useEffect(() => {
    void refresh();
  }, []);

  const handleFileChange = (file: File | null) => {
    setSelectedFile(file);
    setFileDurationSec(null);
    if (!file) return;
    if (!title) {
      setTitle(file.name.replace(/\.[^.]+$/, ""));
    }
    // Extract duration locally in browser (zero FFmpeg needed!) so backend can 5-min chunk long matches.
    const url = URL.createObjectURL(file);
    const probe = document.createElement("video");
    probe.preload = "metadata";
    probe.onloadedmetadata = () => {
      if (Number.isFinite(probe.duration) && probe.duration > 0) {
        setFileDurationSec(Math.round(probe.duration));
      }
      URL.revokeObjectURL(url);
    };
    probe.onerror = () => URL.revokeObjectURL(url);
    probe.src = url;
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmitError(null);
    setSubmitting(true);
    try {
      if (mode === "youtube") {
        if (!youtubeUrl.trim()) {
          throw new Error(lang === "zh" ? "请输入 YouTube 链接" : "Please enter a YouTube URL.");
        }
        const detail = await createYouTubeMatch({
          title: title.trim() || "YouTube Match",
          opponent_name: opponentName.trim(),
          youtube_url: youtubeUrl.trim(),
          clip_start: clipStart.trim() || undefined,
          clip_end: clipEnd.trim() || undefined,
          my_style: myStyle.trim(),
          opponent_style: opponentStyle.trim(),
          language: lang,
        });
        router.push(`/matches/${detail.match.id}`);
      } else {
        if (!selectedFile) {
          throw new Error(lang === "zh" ? "请先选择一个本地视频文件" : "Please select a local video file.");
        }
        const fd = new FormData();
        fd.append("file", selectedFile);
        fd.append("title", title.trim() || selectedFile.name);
        fd.append("opponent_name", opponentName.trim());
        fd.append("my_style", myStyle.trim());
        fd.append("opponent_style", opponentStyle.trim());
        fd.append("language", lang);
        if (fileDurationSec) {
          fd.append("duration_sec", String(fileDurationSec));
        }
        const detail = await uploadLocalMatch(fd);
        router.push(`/matches/${detail.match.id}`);
      }
    } catch (err) {
      setSubmitError(err instanceof Error ? err.message : "Failed to create match.");
      setSubmitting(false);
    }
  };

  const handleDelete = async (e: React.MouseEvent, id: string) => {
    e.preventDefault();
    e.stopPropagation();
    await deleteMatch(id);
    await refresh();
  };

  const statusBadge = (status: MatchSummaryResponse["match"]["status"]) => {
    if (status === "ready_to_tag") {
      return (
        <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/15 px-2.5 py-0.5 text-[11px] font-medium text-emerald-300 border border-emerald-500/30">
          <CheckCircle2 className="h-3 w-3" />
          {t.statusReady}
        </span>
      );
    }
    if (status === "failed") {
      return (
        <span className="inline-flex items-center gap-1 rounded-full bg-rose-500/15 px-2.5 py-0.5 text-[11px] font-medium text-rose-300 border border-rose-500/30">
          <AlertCircle className="h-3 w-3" />
          {t.statusFailed}
        </span>
      );
    }
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-amber-500/15 px-2.5 py-0.5 text-[11px] font-medium text-amber-300 border border-amber-500/30">
        <Loader2 className="h-3 w-3 animate-spin" />
        {status === "segmenting" ? t.statusSegmenting : t.statusQueued}
      </span>
    );
  };

  return (
    <div className="grid gap-8 lg:grid-cols-[440px_1fr]">
      {/* Left: Import New Match Form */}
      <section className="space-y-4">
        <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5 shadow-xl">
          <h1 className="text-lg font-bold text-white mb-4">{t.newMatch}</h1>

          {/* Mode Tabs */}
          <div className="grid grid-cols-2 gap-2 rounded-xl bg-slate-950 p-1 mb-4 border border-slate-800">
            <button
              type="button"
              onClick={() => setMode("upload")}
              className={`flex items-center justify-center gap-1.5 rounded-lg py-2 text-xs font-semibold transition ${
                mode === "upload"
                  ? "bg-emerald-500 text-slate-950"
                  : "text-slate-400 hover:text-white"
              }`}
            >
              <Upload className="h-3.5 w-3.5" />
              <span>{t.tabUpload}</span>
            </button>
            <button
              type="button"
              onClick={() => setMode("youtube")}
              className={`flex items-center justify-center gap-1.5 rounded-lg py-2 text-xs font-semibold transition ${
                mode === "youtube"
                  ? "bg-emerald-500 text-slate-950"
                  : "text-slate-400 hover:text-white"
              }`}
            >
              <Youtube className="h-3.5 w-3.5" />
              <span>{t.tabYoutube}</span>
            </button>
          </div>

          <form onSubmit={handleSubmit} className="space-y-3.5 text-xs">
            {mode === "upload" ? (
              <div>
                <label className="block text-slate-300 font-medium mb-1.5">
                  MP4 / MOV / WebM
                </label>
                <label className="flex cursor-pointer flex-col items-center justify-center rounded-xl border-2 border-dashed border-slate-700 bg-slate-950/70 px-4 py-6 text-center hover:border-emerald-500/60 transition">
                  <Upload className="h-6 w-6 text-emerald-400 mb-2" />
                  <span className="font-medium text-slate-200">
                    {selectedFile
                      ? selectedFile.name
                      : lang === "zh"
                      ? "点击选择手机录制的整场或单局录像"
                      : "Click to pick a match video (1–25 min)"}
                  </span>
                  {selectedFile && (
                    <span className="mt-1 text-[11px] text-slate-400">
                      {(selectedFile.size / (1024 * 1024)).toFixed(1)} MB
                      {fileDurationSec ? ` · ${Math.floor(fileDurationSec / 60)}m ${fileDurationSec % 60}s` : ""}
                    </span>
                  )}
                  <input
                    type="file"
                    accept="video/mp4,video/quicktime,video/webm,.mp4,.mov,.webm"
                    className="hidden"
                    onChange={(e) => handleFileChange(e.target.files?.[0] || null)}
                  />
                </label>
              </div>
            ) : (
              <div className="space-y-3">
                <div>
                  <label className="block text-slate-300 font-medium mb-1">
                    {t.youtubeLabel}
                  </label>
                  <input
                    type="url"
                    value={youtubeUrl}
                    onChange={(e) => setYoutubeUrl(e.target.value)}
                    placeholder={t.youtubePlaceholder}
                    className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-slate-100 placeholder-slate-500 focus:border-emerald-500 focus:outline-none"
                  />
                </div>
                <div className="grid grid-cols-2 gap-2.5">
                  <div>
                    <label className="block text-slate-400 mb-1">{t.clipStart}</label>
                    <input
                      type="text"
                      value={clipStart}
                      onChange={(e) => setClipStart(e.target.value)}
                      placeholder="00:00"
                      className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 font-mono text-slate-100 placeholder-slate-600 focus:border-emerald-500 focus:outline-none"
                    />
                  </div>
                  <div>
                    <label className="block text-slate-400 mb-1">{t.clipEnd}</label>
                    <input
                      type="text"
                      value={clipEnd}
                      onChange={(e) => setClipEnd(e.target.value)}
                      placeholder="05:00"
                      className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 font-mono text-slate-100 placeholder-slate-600 focus:border-emerald-500 focus:outline-none"
                    />
                  </div>
                </div>
              </div>
            )}

            <div className="grid grid-cols-2 gap-2.5">
              <div>
                <label className="block text-slate-300 font-medium mb-1">{t.titleLabel}</label>
                <input
                  type="text"
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  placeholder={t.titlePlaceholder}
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-slate-100 placeholder-slate-500 focus:border-emerald-500 focus:outline-none"
                />
              </div>
              <div>
                <label className="block text-slate-300 font-medium mb-1">{t.opponentLabel}</label>
                <input
                  type="text"
                  value={opponentName}
                  onChange={(e) => setOpponentName(e.target.value)}
                  placeholder={t.opponentPlaceholder}
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-slate-100 placeholder-slate-500 focus:border-emerald-500 focus:outline-none"
                />
              </div>
            </div>

            <div className="grid grid-cols-2 gap-2.5">
              <div>
                <label className="block text-slate-400 mb-1">{t.myStyle}</label>
                <input
                  type="text"
                  value={myStyle}
                  onChange={(e) => setMyStyle(e.target.value)}
                  placeholder={t.myStylePlaceholder}
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-slate-100 placeholder-slate-500 focus:border-emerald-500 focus:outline-none"
                />
              </div>
              <div>
                <label className="block text-slate-400 mb-1">{t.oppStyle}</label>
                <input
                  type="text"
                  value={opponentStyle}
                  onChange={(e) => setOpponentStyle(e.target.value)}
                  placeholder={t.oppStylePlaceholder}
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-slate-100 placeholder-slate-500 focus:border-emerald-500 focus:outline-none"
                />
              </div>
            </div>

            {submitError && (
              <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-rose-300">
                {submitError}
              </div>
            )}

            <button
              type="submit"
              disabled={submitting}
              className="flex w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-emerald-500 to-teal-500 py-3 text-sm font-bold text-slate-950 shadow-lg shadow-emerald-950/60 hover:from-emerald-400 hover:to-teal-400 disabled:opacity-50 transition"
            >
              {submitting ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" />
                  <span>{t.uploading}</span>
                </>
              ) : (
                <>
                  <span>{t.startSegment}</span>
                  <ArrowRight className="h-4 w-4" />
                </>
              )}
            </button>
          </form>
        </div>

        <CameraGuideCard />
      </section>

      {/* Right: Match Library */}
      <section className="space-y-4">
        <div className="flex items-center justify-between">
          <h2 className="text-lg font-bold text-white">{t.myMatches}</h2>
          <span className="text-xs text-slate-400">{matches.length}</span>
        </div>

        {listError && (
          <div className="rounded-xl border border-amber-500/40 bg-amber-500/10 p-4 text-xs text-amber-200">
            {lang === "zh"
              ? `无法连接后端 API（${listError}）。请确认已启动 FastAPI 服务：pong-sensei serve`
              : `Cannot reach backend API (${listError}). Make sure FastAPI is running: pong-sensei serve`}
          </div>
        )}

        {loadingList ? (
          <div className="flex items-center justify-center rounded-2xl border border-slate-800 bg-slate-900/40 py-16 text-sm text-slate-400">
            <Loader2 className="mr-2 h-4 w-4 animate-spin text-emerald-400" />
            Loading...
          </div>
        ) : matches.length === 0 ? (
          <div className="rounded-2xl border border-dashed border-slate-800 bg-slate-900/30 p-12 text-center">
            <div className="mx-auto mb-3 flex h-12 w-12 items-center justify-center rounded-2xl bg-slate-800 text-2xl">
              🏓
            </div>
            <h3 className="text-base font-semibold text-white">{t.emptyTitle}</h3>
            <p className="mx-auto mt-2 max-w-md text-xs text-slate-400">{t.emptyDesc}</p>
          </div>
        ) : (
          <div className="space-y-3">
            {matches.map((item) => {
              const pct =
                item.total_rallies > 0
                  ? Math.round((item.tagged_rallies / item.total_rallies) * 100)
                  : 0;
              return (
                <Link
                  key={item.match.id}
                  href={`/matches/${item.match.id}`}
                  className="group block rounded-2xl border border-slate-800 bg-slate-900/60 p-4 hover:border-emerald-500/50 hover:bg-slate-900 transition"
                >
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0 space-y-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="truncate text-sm font-bold text-white group-hover:text-emerald-300 transition">
                          {item.match.title}
                        </span>
                        {statusBadge(item.match.status)}
                      </div>
                      <div className="flex flex-wrap items-center gap-3 text-[11px] text-slate-400">
                        <span className="inline-flex items-center gap-1">
                          {item.match.source_type === "youtube" ? (
                            <Youtube className="h-3.5 w-3.5 text-rose-400" />
                          ) : (
                            <Upload className="h-3.5 w-3.5 text-sky-400" />
                          )}
                          {item.match.source_type === "youtube" ? "YouTube" : "Local"}
                        </span>
                        {item.match.opponent_name && (
                          <span>vs {item.match.opponent_name}</span>
                        )}
                        <span className="inline-flex items-center gap-1 font-mono">
                          <Clock className="h-3 w-3" />
                          {new Date(item.match.created_at).toLocaleDateString()}
                        </span>
                        <span className="inline-flex items-center gap-0.5 font-mono text-emerald-400">
                          <DollarSign className="h-3 w-3" />
                          {item.match.estimated_cost_usd.toFixed(4)}
                        </span>
                      </div>
                    </div>

                    <div className="flex items-center gap-2">
                      {item.game_scores.length > 0 && (
                        <div className="text-right">
                          <div className="font-mono text-sm font-bold text-white">
                            {item.games_won} - {item.games_lost}
                          </div>
                          <div className="font-mono text-[10px] text-slate-400">
                            {item.game_scores.join(", ")}
                          </div>
                        </div>
                      )}
                      <button
                        type="button"
                        onClick={(e) => handleDelete(e, item.match.id)}
                        className="rounded-lg p-1.5 text-slate-500 hover:bg-rose-500/15 hover:text-rose-400 transition"
                        title="Delete"
                      >
                        <Trash2 className="h-4 w-4" />
                      </button>
                    </div>
                  </div>

                  {item.total_rallies > 0 && (
                    <div className="mt-3 flex items-center gap-3">
                      <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-slate-800">
                        <div
                          className="h-full rounded-full bg-emerald-400 transition-all"
                          style={{ width: `${pct}%` }}
                        />
                      </div>
                      <span className="font-mono text-[11px] text-slate-400">
                        {item.tagged_rallies}/{item.total_rallies} {t.taggedProgress}
                      </span>
                    </div>
                  )}
                </Link>
              );
            })}
          </div>
        )}
      </section>
    </div>
  );
}
