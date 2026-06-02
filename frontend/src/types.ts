export interface PlayerCredential {
  player_id: string;
  role: string;
  token: string;
}

export interface CreateMatchResponse {
  match_id: string;
  state: string;
  players: PlayerCredential[];
}

export interface ClientStatement {
  index: string;
  text: string;
  pressable: boolean;
}

export interface ClientEvidence {
  id: string;
  type: string;
  summary: string;
  lifecycle: string;
  owner_side: string | null;
}

export interface PlayerView {
  player_id: string;
  role: string;
  confidence: number;
}

export interface ScoreEventView {
  player_id: string;
  arc_id: string;
  kind: string;
  points: number;
}

export interface CaseSummary {
  title: string;
  premise: string;
  tone: string;
  cast: { character_id: string; name: string; role: string }[];
  arc_plan: { arc_id: string; focus: string }[];
}

export interface MatchView {
  state: string;
  status: string;
  ledger_view: {
    match_id: string;
    status: string;
    current_arc_id: string | null;
    current_witness_id: string | null;
    active_player_id: string | null;
    players: PlayerView[];
    evidence_pool: ClientEvidence[];
    score_events: ScoreEventView[];
    case_summary?: CaseSummary;
  };
  recent_events: { kind: string; arc_id: string | null; payload: any; timestamp: string }[];
  confidence: Record<string, number>;
  arc_results: Record<string, any>;
}

export interface PressResult {
  press_text: string;
  new_statement: { index: string; text: string } | null;
  witness_state: string;
}

export interface ObjectResult {
  outcome: string;
  reason: string;
  confidence_remaining: number;
  points_awarded: number;
  new_statements_unlocked: string[];
  evidence_revealed: string | null;
}
