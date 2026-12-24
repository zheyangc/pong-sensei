import type {
  Language,
  MatchDetailResponse,
  MatchSummaryResponse,
  PlayerRole,
  TagCode,
  WinnerState,
} from "./types";

export const API_BASE =
  process.env.NEXT_PUBLIC_API_BASE || "http://127.0.0.1:8000";

async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    cache: "no-store",
  });
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const body = await res.json();
      detail = body.detail || detail;
    } catch {
      // ignore json parse error
    }
    throw new Error(detail);
  }
  return (await res.json()) as T;
}

export function listMatches(): Promise<MatchSummaryResponse[]> {
  return apiFetch<MatchSummaryResponse[]>("/api/matches");
}

export function getMatch(matchId: string): Promise<MatchDetailResponse> {
  return apiFetch<MatchDetailResponse>(`/api/matches/${matchId}`);
}

export function createYouTubeMatch(payload: {
  title: string;
  opponent_name?: string;
  youtube_url: string;
  clip_start?: string;
  clip_end?: string;
  my_style?: string;
  opponent_style?: string;
  language: Language;
}): Promise<MatchDetailResponse> {
  return apiFetch<MatchDetailResponse>("/api/matches/youtube", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function uploadLocalMatch(formData: FormData): Promise<MatchDetailResponse> {
  return apiFetch<MatchDetailResponse>("/api/matches/upload", {
    method: "POST",
    body: formData,
  });
}

export function deleteMatch(matchId: string): Promise<{ deleted: boolean }> {
  return apiFetch<{ deleted: boolean }>(`/api/matches/${matchId}`, {
    method: "DELETE",
  });
}

export function resegmentMatch(matchId: string): Promise<MatchDetailResponse> {
  return apiFetch<MatchDetailResponse>(`/api/matches/${matchId}/resegment`, {
    method: "POST",
  });
}

export function patchRally(
  matchId: string,
  rallyId: string,
  payload: {
    winner?: WinnerState;
    tag_code?: TagCode | null;
    clear_tag_code?: boolean;
    note?: string;
    start_sec?: number;
    end_sec?: number;
    server?: PlayerRole;
    server_overridden?: boolean;
    is_deleted?: boolean;
  }
): Promise<MatchDetailResponse> {
  return apiFetch<MatchDetailResponse>(
    `/api/matches/${matchId}/rallies/${rallyId}`,
    {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }
  );
}

export function addRally(
  matchId: string,
  payload: { start_sec: number; end_sec: number; game_no?: number }
): Promise<MatchDetailResponse> {
  return apiFetch<MatchDetailResponse>(`/api/matches/${matchId}/rallies`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function toggleGameDivider(
  matchId: string,
  rallyId: string
): Promise<MatchDetailResponse> {
  return apiFetch<MatchDetailResponse>(
    `/api/matches/${matchId}/rallies/${rallyId}/toggle-game-divider`,
    { method: "POST" }
  );
}

export function flipGameFirstServer(
  matchId: string,
  gameNo: number
): Promise<MatchDetailResponse> {
  return apiFetch<MatchDetailResponse>(
    `/api/matches/${matchId}/games/${gameNo}/flip-first-server`,
    { method: "POST" }
  );
}

export function generateReport(
  matchId: string,
  payload: { game_no?: number | null; language?: Language }
): Promise<MatchDetailResponse> {
  return apiFetch<MatchDetailResponse>(`/api/matches/${matchId}/report`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function localVideoUrl(matchId: string): string {
  return `${API_BASE}/api/matches/${matchId}/video`;
}

export function markdownReportUrl(matchId: string): string {
  return `${API_BASE}/api/matches/${matchId}/report.md`;
}

export function groundTruthExportUrl(matchId: string, split: "dev" | "holdout" = "dev"): string {
  return `${API_BASE}/api/matches/${matchId}/ground-truth.json?split=${split}`;
}

export function extractYouTubeId(url: string): string | null {
  try {
    const parsed = new URL(url);
    if (parsed.hostname.includes("youtu.be")) {
      return parsed.pathname.replace(/^\//, "").split("/")[0] || null;
    }
    const v = parsed.searchParams.get("v");
    if (v) return v;
    const match = parsed.pathname.match(/\/(?:shorts|embed|live)\/([A-Za-z0-9_-]{6,})/);
    return match ? match[1] : null;
  } catch {
    return null;
  }
}
