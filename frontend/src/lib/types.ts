export type Language = "zh" | "en";
export type PlayerRole = "me" | "opponent";
export type WinnerState = "me" | "opponent" | "untagged";
export type SourceType = "upload" | "youtube";
export type MatchStatus = "queued" | "segmenting" | "ready_to_tag" | "failed";

export type LossTagCode =
  | "receive_error"
  | "fh_error"
  | "bh_error"
  | "defense_error"
  | "serve_fault"
  | "luck_loss";

export type WinTagCode =
  | "serve_ace"
  | "fh_winner"
  | "bh_winner"
  | "opp_error"
  | "rally_win"
  | "luck_win";

export type TagCode = LossTagCode | WinTagCode;

export interface MatchMeta {
  id: string;
  user_id?: string | null;
  title: string;
  opponent_name: string;
  source_type: SourceType;
  source_ref: string;
  clip_start_sec?: number | null;
  clip_end_sec?: number | null;
  duration_sec?: number | null;
  my_style: string;
  opponent_style: string;
  language: Language;
  status: MatchStatus;
  progress_message: string;
  error_message: string;
  total_input_tokens: number;
  total_output_tokens: number;
  estimated_cost_usd: number;
  created_at: string;
}

export interface RallyItem {
  id: string;
  match_id: string;
  sequence_no: number;
  game_no: number;
  start_sec: number;
  end_sec: number;
  server: PlayerRole;
  server_overridden: boolean;
  winner: WinnerState;
  tag_code: TagCode | null;
  note: string;
  is_deleted: boolean;
}

export interface TagBucket {
  tag_code: string;
  count: number;
  share: number;
}

export interface ScorePoint {
  rally_id: string;
  sequence_no: number;
  game_no: number;
  me_score: number;
  opponent_score: number;
  diff: number;
  winner: PlayerRole;
}

export interface GameStats {
  game_no: number;
  total_rallies: number;
  tagged_rallies: number;
  my_score: number;
  opponent_score: number;
  first_server: PlayerRole;
  game_winner: "me" | "opponent" | "in_progress";
  serve_points_total: number;
  serve_points_won: number;
  serve_win_rate: number;
  receive_points_total: number;
  receive_points_won: number;
  receive_win_rate: number;
  longest_win_streak: number;
  longest_loss_streak: number;
  score_progression: ScorePoint[];
}

export interface MatchStats {
  total_rallies: number;
  tagged_rallies: number;
  untagged_rallies: number;
  games_won: number;
  games_lost: number;
  my_total_points: number;
  opponent_total_points: number;
  overall_win_rate: number;
  serve_points_total: number;
  serve_points_won: number;
  serve_win_rate: number;
  receive_points_total: number;
  receive_points_won: number;
  receive_win_rate: number;
  games: GameStats[];
  loss_tags: TagBucket[];
  win_tags: TagBucket[];
}

export interface TacticalIssue {
  title: string;
  impact: string;
  evidence_rallies: number[];
  analysis: string;
}

export interface DrillPrescription {
  name: string;
  setup: string;
  goal: string;
}

export interface TacticalReport {
  tldr: string;
  top_issues: TacticalIssue[];
  strengths: string[];
  next_match_adjustments: string[];
  drills: DrillPrescription[];
}

export interface UsageRecord {
  stage: string;
  model: string;
  input_tokens: number;
  output_tokens: number;
  total_tokens: number;
  estimated_cost_usd: number;
}

export interface StoredReport {
  id: string;
  match_id: string;
  game_no: number | null;
  language: Language;
  model: string;
  stats_snapshot: MatchStats;
  report: TacticalReport;
  is_stale: boolean;
  usage: UsageRecord | null;
  generated_at: string;
}

export interface MatchSummaryResponse {
  match: MatchMeta;
  total_rallies: number;
  tagged_rallies: number;
  games_won: number;
  games_lost: number;
  game_scores: string[];
}

export interface MatchDetailResponse {
  match: MatchMeta;
  rallies: RallyItem[];
  stats: MatchStats;
  report: StoredReport | null;
}
