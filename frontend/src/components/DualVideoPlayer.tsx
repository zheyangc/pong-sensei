"use client";

import React, { useEffect, useImperativeHandle, useRef, useState } from "react";
import { Play, Pause, RotateCcw, FastForward, PlusCircle } from "lucide-react";
import type { MatchMeta, RallyItem } from "@/lib/types";
import { extractYouTubeId, localVideoUrl } from "@/lib/api";
import { COPY, formatTime } from "@/lib/i18n";
import { useLanguage } from "./LanguageContext";

declare global {
  interface Window {
    YT?: {
      Player: new (
        element: HTMLElement | string,
        config: Record<string, unknown>
      ) => YTPlayer;
      PlayerState: { PLAYING: number; PAUSED: number; ENDED: number };
    };
    onYouTubeIframeAPIReady?: () => void;
  }
}

interface YTPlayer {
  seekTo: (seconds: number, allowSeekAhead: boolean) => void;
  playVideo: () => void;
  pauseVideo: () => void;
  getCurrentTime: () => number;
  setPlaybackRate: (rate: number) => void;
  destroy: () => void;
}

export interface DualPlayerHandle {
  playRally: (rally: RallyItem) => void;
  getCurrentTime: () => number;
}

interface DualVideoPlayerProps {
  match: MatchMeta;
  activeRally: RallyItem | null;
  playMode: "rapid" | "reel";
  playbackRate: number;
  onPlaybackRateChange: (rate: number) => void;
  onRallyEnded: () => void;
  onAddMissedRally: (currentSec: number) => void;
}

const PADDING_BEFORE = 0.5;
const PADDING_AFTER = 0.6;

export const DualVideoPlayer = React.forwardRef<DualPlayerHandle, DualVideoPlayerProps>(
  function DualVideoPlayer(
    {
      match,
      activeRally,
      playMode,
      playbackRate,
      onPlaybackRateChange,
      onRallyEnded,
      onAddMissedRally,
    },
    ref
  ) {
    const { lang } = useLanguage();
    const t = COPY[lang];

    const htmlVideoRef = useRef<HTMLVideoElement | null>(null);
    const ytContainerRef = useRef<HTMLDivElement | null>(null);
    const ytPlayerRef = useRef<YTPlayer | null>(null);
    const [ytReady, setYtReady] = useState(false);
    const [isPlaying, setIsPlaying] = useState(false);
    const [currentSec, setCurrentSec] = useState(0);

    const activeRallyRef = useRef<RallyItem | null>(activeRally);
    activeRallyRef.current = activeRally;
    const playModeRef = useRef(playMode);
    playModeRef.current = playMode;
    const onRallyEndedRef = useRef(onRallyEnded);
    onRallyEndedRef.current = onRallyEnded;
    const endedGuardRef = useRef<string | null>(null);

    const youtubeId =
      match.source_type === "youtube" ? extractYouTubeId(match.source_ref) : null;

    // Load YouTube IFrame API when needed
    useEffect(() => {
      if (match.source_type !== "youtube" || !youtubeId) return;

      let cancelled = false;
      const mountPlayer = () => {
        if (cancelled || !ytContainerRef.current || !window.YT?.Player) return;
        ytPlayerRef.current?.destroy();
        ytPlayerRef.current = new window.YT.Player(ytContainerRef.current, {
          videoId: youtubeId,
          width: "100%",
          height: "100%",
          playerVars: {
            rel: 0,
            modestbranding: 1,
            playsinline: 1,
          },
          events: {
            onReady: () => {
              if (!cancelled) setYtReady(true);
            },
            onStateChange: (ev: { data: number }) => {
              if (!cancelled && window.YT?.PlayerState) {
                setIsPlaying(ev.data === window.YT.PlayerState.PLAYING);
              }
            },
          },
        });
      };

      if (window.YT?.Player) {
        mountPlayer();
      } else {
        const existing = document.querySelector(
          'script[src="https://www.youtube.com/iframe_api"]'
        );
        if (!existing) {
          const script = document.createElement("script");
          script.src = "https://www.youtube.com/iframe_api";
          document.body.appendChild(script);
        }
        const prev = window.onYouTubeIframeAPIReady;
        window.onYouTubeIframeAPIReady = () => {
          prev?.();
          mountPlayer();
        };
      }

      return () => {
        cancelled = true;
        ytPlayerRef.current?.destroy();
        ytPlayerRef.current = null;
      };
    }, [match.source_type, youtubeId]);

    const seekAndPlay = (rally: RallyItem) => {
      const targetStart = Math.max(0, rally.start_sec - PADDING_BEFORE);
      endedGuardRef.current = null;

      if (match.source_type === "upload" && htmlVideoRef.current) {
        htmlVideoRef.current.currentTime = targetStart;
        htmlVideoRef.current.playbackRate = playbackRate;
        void htmlVideoRef.current.play().catch(() => {});
        setIsPlaying(true);
      } else if (match.source_type === "youtube" && ytPlayerRef.current && ytReady) {
        ytPlayerRef.current.setPlaybackRate(playbackRate);
        ytPlayerRef.current.seekTo(targetStart, true);
        ytPlayerRef.current.playVideo();
        setIsPlaying(true);
      }
    };

    useImperativeHandle(ref, () => ({
      playRally: seekAndPlay,
      getCurrentTime: () => {
        if (match.source_type === "upload" && htmlVideoRef.current) {
          return htmlVideoRef.current.currentTime || 0;
        }
        if (match.source_type === "youtube" && ytPlayerRef.current && ytReady) {
          try {
            return ytPlayerRef.current.getCurrentTime() || 0;
          } catch {
            return currentSec;
          }
        }
        return currentSec;
      },
    }));

    // Auto-play whenever activeRally changes
    useEffect(() => {
      if (!activeRally) return;
      if (match.source_type === "youtube" && !ytReady) return;
      seekAndPlay(activeRally);
      // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [activeRally?.id, ytReady]);

    // Sync playback speed
    useEffect(() => {
      if (match.source_type === "upload" && htmlVideoRef.current) {
        htmlVideoRef.current.playbackRate = playbackRate;
      } else if (match.source_type === "youtube" && ytPlayerRef.current && ytReady) {
        ytPlayerRef.current.setPlaybackRate(playbackRate);
      }
    }, [playbackRate, match.source_type, ytReady]);

    // Poll current time to enforce rally end boundary (seamless dead-time skip!)
    useEffect(() => {
      const timer = window.setInterval(() => {
        let now = 0;
        let playing = false;
        if (match.source_type === "upload" && htmlVideoRef.current) {
          now = htmlVideoRef.current.currentTime || 0;
          playing = !htmlVideoRef.current.paused;
        } else if (match.source_type === "youtube" && ytPlayerRef.current && ytReady) {
          try {
            now = ytPlayerRef.current.getCurrentTime() || 0;
            playing = isPlaying;
          } catch {
            return;
          }
        }
        setCurrentSec(now);

        const r = activeRallyRef.current;
        if (!r || !playing) return;

        const stopAt = r.end_sec + PADDING_AFTER;
        if (now >= stopAt && endedGuardRef.current !== r.id) {
          endedGuardRef.current = r.id;
          if (playModeRef.current === "reel") {
            onRallyEndedRef.current();
          } else {
            // In rapid tag mode, pause cleanly at rally end waiting for W/L key!
            if (match.source_type === "upload" && htmlVideoRef.current) {
              htmlVideoRef.current.pause();
              setIsPlaying(false);
            } else if (match.source_type === "youtube" && ytPlayerRef.current) {
              ytPlayerRef.current.pauseVideo();
              setIsPlaying(false);
            }
          }
        }
      }, 150);

      return () => window.clearInterval(timer);
    }, [match.source_type, ytReady, isPlaying]);

    const togglePlayPause = () => {
      if (match.source_type === "upload" && htmlVideoRef.current) {
        if (htmlVideoRef.current.paused) {
          void htmlVideoRef.current.play();
          setIsPlaying(true);
        } else {
          htmlVideoRef.current.pause();
          setIsPlaying(false);
        }
      } else if (match.source_type === "youtube" && ytPlayerRef.current && ytReady) {
        if (isPlaying) {
          ytPlayerRef.current.pauseVideo();
          setIsPlaying(false);
        } else {
          ytPlayerRef.current.playVideo();
          setIsPlaying(true);
        }
      }
    };

    return (
      <div className="space-y-3">
        <div className="relative aspect-video w-full overflow-hidden rounded-2xl border border-slate-800 bg-black shadow-2xl">
          {match.source_type === "upload" ? (
            <video
              ref={htmlVideoRef}
              src={localVideoUrl(match.id)}
              controls
              playsInline
              onPlay={() => setIsPlaying(true)}
              onPause={() => setIsPlaying(false)}
              className="h-full w-full object-contain"
            />
          ) : (
            <div ref={ytContainerRef} className="h-full w-full" />
          )}

          {activeRally && (
            <div className="pointer-events-none absolute left-3 top-3 flex items-center gap-2 rounded-full bg-black/75 px-3 py-1 text-xs font-semibold text-white backdrop-blur border border-white/10">
              <span className="text-emerald-400">
                #{activeRally.sequence_no}
              </span>
              <span className="text-slate-400">·</span>
              <span>
                {t.gamePrefix}
                {activeRally.game_no}
                {t.gameSuffix}
              </span>
              <span className="text-slate-400">·</span>
              <span className="font-mono text-slate-200">
                {formatTime(activeRally.start_sec)} – {formatTime(activeRally.end_sec)}
              </span>
            </div>
          )}
        </div>

        {/* Transport & Quick Tools Bar */}
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-800 bg-slate-900/70 px-3 py-2 text-xs">
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={togglePlayPause}
              className="inline-flex items-center gap-1.5 rounded-lg bg-slate-800 px-3 py-1.5 font-medium text-white hover:bg-slate-700 transition"
            >
              {isPlaying ? <Pause className="h-3.5 w-3.5" /> : <Play className="h-3.5 w-3.5" />}
              <span className="font-mono">{formatTime(currentSec)}</span>
            </button>

            <button
              type="button"
              disabled={!activeRally}
              onClick={() => activeRally && seekAndPlay(activeRally)}
              className="inline-flex items-center gap-1.5 rounded-lg bg-slate-800 px-3 py-1.5 font-medium text-slate-200 hover:bg-slate-700 disabled:opacity-40 transition"
            >
              <RotateCcw className="h-3.5 w-3.5 text-emerald-400" />
              <span>{t.replay}</span>
            </button>

            <button
              type="button"
              onClick={() => onPlaybackRateChange(playbackRate === 1 ? 0.5 : 1)}
              className={`inline-flex items-center gap-1 rounded-lg px-3 py-1.5 font-semibold transition ${
                playbackRate === 0.5
                  ? "bg-amber-500/20 text-amber-300 border border-amber-500/40"
                  : "bg-slate-800 text-slate-300 hover:bg-slate-700"
              }`}
            >
              <FastForward className="h-3.5 w-3.5" />
              <span>{playbackRate}x</span>
            </button>
          </div>

          <button
            type="button"
            onClick={() => onAddMissedRally(currentSec)}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800/80 px-3 py-1.5 font-medium text-slate-200 hover:border-emerald-500/50 hover:text-emerald-300 transition"
          >
            <PlusCircle className="h-3.5 w-3.5" />
            <span>{t.addMissedRally}</span>
          </button>
        </div>
      </div>
    );
  }
);
