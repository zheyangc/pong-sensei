"use client";

import React, { useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { MatchStats } from "@/lib/types";
import { COPY, tagLabel } from "@/lib/i18n";
import { useLanguage } from "./LanguageContext";

interface StatsDashboardProps {
  stats: MatchStats;
}

function pct(val: number): string {
  return `${(val * 100).toFixed(1)}%`;
}

export function StatsDashboard({ stats }: StatsDashboardProps) {
  const { lang } = useLanguage();
  const t = COPY[lang];

  const [selectedGameNo, setSelectedGameNo] = useState<number>(
    stats.games[0]?.game_no ?? 1
  );

  const activeGame =
    stats.games.find((g) => g.game_no === selectedGameNo) || stats.games[0];

  const lossChartData = stats.loss_tags.map((b) => ({
    name: tagLabel(b.tag_code, lang),
    count: b.count,
  }));

  const winChartData = stats.win_tags.map((b) => ({
    name: tagLabel(b.tag_code, lang),
    count: b.count,
  }));

  return (
    <div className="space-y-4">
      {/* Top KPI Cards */}
      <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4">
        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-3">
          <div className="text-[11px] text-slate-400">{t.overallWinRate}</div>
          <div className="mt-1 font-mono text-xl font-bold text-white">
            {pct(stats.overall_win_rate)}
          </div>
          <div className="text-[11px] text-slate-400">
            {stats.my_total_points} - {stats.opponent_total_points}
          </div>
        </div>

        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-3">
          <div className="text-[11px] text-slate-400">{t.serveWinRate}</div>
          <div className="mt-1 font-mono text-xl font-bold text-emerald-400">
            {pct(stats.serve_win_rate)}
          </div>
          <div className="text-[11px] text-slate-400">
            {stats.serve_points_won}/{stats.serve_points_total}
          </div>
        </div>

        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-3">
          <div className="text-[11px] text-slate-400">{t.receiveWinRate}</div>
          <div className="mt-1 font-mono text-xl font-bold text-amber-300">
            {pct(stats.receive_win_rate)}
          </div>
          <div className="text-[11px] text-slate-400">
            {stats.receive_points_won}/{stats.receive_points_total}
          </div>
        </div>

        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-3">
          <div className="text-[11px] text-slate-400">{t.taggedProgress}</div>
          <div className="mt-1 font-mono text-xl font-bold text-sky-300">
            {stats.tagged_rallies}/{stats.total_rallies}
          </div>
          <div className="text-[11px] text-slate-400">
            {stats.games_won} - {stats.games_lost}
          </div>
        </div>
      </div>

      {/* Per-Game Score Trend Chart */}
      {stats.games.length > 0 && (
        <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-xs font-bold text-white">{t.scoreTrend}</h3>
            <div className="flex flex-wrap gap-1.5">
              {stats.games.map((g) => (
                <button
                  key={g.game_no}
                  type="button"
                  onClick={() => setSelectedGameNo(g.game_no)}
                  className={`rounded-lg px-2.5 py-1 text-[11px] font-mono font-semibold transition ${
                    activeGame?.game_no === g.game_no
                      ? "bg-emerald-500 text-slate-950"
                      : "bg-slate-800 text-slate-300 hover:bg-slate-700"
                  }`}
                >
                  G{g.game_no} ({g.my_score}-{g.opponent_score})
                </button>
              ))}
            </div>
          </div>

          {activeGame && activeGame.score_progression.length > 0 ? (
            <div className="h-44 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={activeGame.score_progression}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                  <XAxis
                    dataKey="sequence_no"
                    tick={{ fill: "#94a3b8", fontSize: 11 }}
                    tickFormatter={(v) => `#${v}`}
                  />
                  <YAxis tick={{ fill: "#94a3b8", fontSize: 11 }} allowDecimals={false} />
                  <ReferenceLine y={0} stroke="#475569" strokeDasharray="4 4" />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: "#0f172a",
                      border: "1px solid #334155",
                      borderRadius: "10px",
                      fontSize: "12px",
                    }}
                    formatter={(value: unknown, _name: unknown, props: { payload?: { me_score?: number; opponent_score?: number } }) => [
                      `${value} (${props?.payload?.me_score ?? 0}-${props?.payload?.opponent_score ?? 0})`,
                      lang === "zh" ? "分差" : "Diff",
                    ]}
                  />
                  <Line
                    type="monotone"
                    dataKey="diff"
                    stroke="#34d399"
                    strokeWidth={2.5}
                    dot={{ r: 3.5, fill: "#34d399" }}
                  />
                </LineChart>
              </ResponsiveContainer>
            </div>
          ) : (
            <p className="py-6 text-center text-xs text-slate-500">
              {lang === "zh" ? "标完本局几分后即可显示走势曲线。" : "Tag points in this game to see score trend."}
            </p>
          )}
        </div>
      )}

      {/* Loss Attribution & Win Patterns */}
      <div className="grid gap-4 sm:grid-cols-2">
        <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-4">
          <h3 className="mb-3 text-xs font-bold text-rose-300">{t.lossBreakdown}</h3>
          {lossChartData.length > 0 ? (
            <div className="h-44 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={lossChartData} layout="vertical" margin={{ left: 8, right: 16 }}>
                  <XAxis type="number" allowDecimals={false} tick={{ fill: "#94a3b8", fontSize: 11 }} />
                  <YAxis
                    type="category"
                    dataKey="name"
                    width={78}
                    tick={{ fill: "#e2e8f0", fontSize: 11 }}
                  />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: "#0f172a",
                      border: "1px solid #334155",
                      borderRadius: "10px",
                      fontSize: "12px",
                    }}
                  />
                  <Bar dataKey="count" fill="#f43f5e" radius={[0, 6, 6, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          ) : (
            <p className="py-8 text-center text-xs text-slate-500">--</p>
          )}
        </div>

        <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-4">
          <h3 className="mb-3 text-xs font-bold text-emerald-300">{t.winBreakdown}</h3>
          {winChartData.length > 0 ? (
            <div className="h-44 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={winChartData} layout="vertical" margin={{ left: 8, right: 16 }}>
                  <XAxis type="number" allowDecimals={false} tick={{ fill: "#94a3b8", fontSize: 11 }} />
                  <YAxis
                    type="category"
                    dataKey="name"
                    width={78}
                    tick={{ fill: "#e2e8f0", fontSize: 11 }}
                  />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: "#0f172a",
                      border: "1px solid #334155",
                      borderRadius: "10px",
                      fontSize: "12px",
                    }}
                  />
                  <Bar dataKey="count" fill="#10b981" radius={[0, 6, 6, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          ) : (
            <p className="py-8 text-center text-xs text-slate-500">--</p>
          )}
        </div>
      </div>
    </div>
  );
}
