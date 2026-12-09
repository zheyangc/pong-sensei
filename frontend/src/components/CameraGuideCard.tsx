"use client";

import { useState } from "react";
import { Camera, ChevronDown, ChevronUp } from "lucide-react";
import { useLanguage } from "./LanguageContext";
import { COPY } from "@/lib/i18n";

export function CameraGuideCard() {
  const { lang } = useLanguage();
  const t = COPY[lang];
  const [open, setOpen] = useState(false);

  return (
    <div className="rounded-xl border border-slate-800 bg-slate-900/60 overflow-hidden">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="flex w-full items-center justify-between px-4 py-3 text-left text-xs font-medium text-slate-200 hover:bg-slate-800/50 transition"
      >
        <span className="flex items-center gap-2">
          <Camera className="h-4 w-4 text-emerald-400" />
          {t.cameraGuideTitle}
        </span>
        {open ? (
          <ChevronUp className="h-4 w-4 text-slate-400" />
        ) : (
          <ChevronDown className="h-4 w-4 text-slate-400" />
        )}
      </button>

      {open && (
        <div className="grid gap-4 border-t border-slate-800 p-4 sm:grid-cols-[180px_1fr] items-center">
          {/* Minimalist top-down court angle diagram */}
          <svg
            viewBox="0 0 200 130"
            className="w-full rounded-lg bg-slate-950 p-2 border border-slate-800"
            aria-label="Recommended camera placement"
          >
            {/* Table */}
            <rect
              x="55"
              y="28"
              width="90"
              height="52"
              rx="3"
              fill="#1e3a5f"
              stroke="#60a5fa"
              strokeWidth="1.5"
            />
            {/* Net */}
            <line
              x1="52"
              y1="54"
              x2="148"
              y2="54"
              stroke="#e2e8f0"
              strokeWidth="1.5"
              strokeDasharray="3 2"
            />
            {/* Center line */}
            <line x1="100" y1="28" x2="100" y2="80" stroke="#93c5fd" strokeWidth="0.7" opacity="0.5" />
            {/* Players */}
            <circle cx="100" cy="16" r="5" fill="#f59e0b" />
            <circle cx="100" cy="92" r="5" fill="#10b981" />
            {/* Tripod at 35 deg rear corner */}
            <circle cx="168" cy="112" r="6" fill="#10b981" />
            <path
              d="M 164 107 L 60 32 M 164 107 L 142 78"
              stroke="#34d399"
              strokeWidth="1"
              strokeDasharray="3 3"
              opacity="0.7"
            />
            <text x="194" y="125" textAnchor="end" fontSize="8" fill="#34d399">
              30°–45° / 1.6m
            </text>
          </svg>

          <ul className="space-y-1.5 text-xs text-slate-300">
            {t.cameraTips.map((tip, i) => (
              <li key={i} className="flex items-start gap-2">
                <span className="mt-1 h-1.5 w-1.5 shrink-0 rounded-full bg-emerald-400" />
                <span>{tip}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
