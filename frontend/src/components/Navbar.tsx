"use client";

import Link from "next/link";
import { Languages } from "lucide-react";
import { useLanguage } from "./LanguageContext";
import { COPY } from "@/lib/i18n";

export function Navbar() {
  const { lang, toggleLang } = useLanguage();
  const t = COPY[lang];

  return (
    <header className="sticky top-0 z-30 border-b border-slate-800/80 bg-[#090d16]/90 backdrop-blur">
      <div className="mx-auto flex max-w-7xl items-center justify-between px-4 py-3 sm:px-6">
        <Link href="/" className="flex items-center gap-3 group">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-emerald-500 to-teal-600 text-lg shadow-lg shadow-emerald-950/50">
            🏓
          </div>
          <div>
            <div className="flex items-center gap-2">
              <span className="text-base font-bold tracking-tight text-white group-hover:text-emerald-300 transition-colors">
                Pong-Sensei
              </span>
              <span className="rounded-full bg-emerald-500/15 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-emerald-300 border border-emerald-500/30">
                v0.2 MVP
              </span>
            </div>
            <p className="hidden text-xs text-slate-400 sm:block">{t.brandSub}</p>
          </div>
        </Link>

        <button
          onClick={toggleLang}
          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs font-medium text-slate-200 hover:border-emerald-500/50 hover:text-white transition"
          title="Switch language"
        >
          <Languages className="h-3.5 w-3.5 text-emerald-400" />
          <span>{lang === "zh" ? "中文 / EN" : "EN / 中文"}</span>
        </button>
      </div>
    </header>
  );
}
