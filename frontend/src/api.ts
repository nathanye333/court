import type {
  CreateMatchResponse,
  MatchView,
  ObjectResult,
  PressResult,
} from "./types";

const BASE = (import.meta as any).env?.VITE_API_BASE ?? "http://localhost:8000";

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(`${BASE}${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
  });
  if (!resp.ok) {
    const body = await resp.text();
    throw new Error(`${resp.status}: ${body}`);
  }
  return resp.json() as Promise<T>;
}

export const api = {
  createMatch(theme: string, difficulty: string, maxArcs: number) {
    return req<CreateMatchResponse>("/matches", {
      method: "POST",
      body: JSON.stringify({ theme, difficulty, max_arcs: maxArcs }),
    });
  },

  startMatch(matchId: string) {
    return req<any>(`/matches/${matchId}/start`, { method: "POST" });
  },

  getMatch(matchId: string) {
    return req<MatchView>(`/matches/${matchId}`);
  },

  getTestimony(matchId: string, arcId: string, witnessId: string) {
    return req<{ statements: { index: string; text: string; pressable: boolean }[] }>(
      `/matches/${matchId}/testimony/${arcId}/${witnessId}`
    );
  },

  press(matchId: string, playerId: string, token: string, statementIndex: string) {
    return req<PressResult>(`/matches/${matchId}/actions`, {
      method: "POST",
      headers: { "X-Player-Token": token },
      body: JSON.stringify({
        player_id: playerId,
        action_type: "press",
        statement_index: statementIndex,
      }),
    });
  },

  object(
    matchId: string,
    playerId: string,
    token: string,
    statementIndex: string,
    evidenceId: string
  ) {
    return req<ObjectResult>(`/matches/${matchId}/actions`, {
      method: "POST",
      headers: { "X-Player-Token": token },
      body: JSON.stringify({
        player_id: playerId,
        action_type: "object",
        statement_index: statementIndex,
        evidence_id: evidenceId,
      }),
    });
  },

  argument(
    matchId: string,
    playerId: string,
    token: string,
    argumentText: string,
    citations: string[]
  ) {
    return req<{ received: boolean }>(`/matches/${matchId}/argument`, {
      method: "POST",
      headers: { "X-Player-Token": token },
      body: JSON.stringify({
        player_id: playerId,
        argument_text: argumentText,
        evidence_citations: citations,
      }),
    });
  },
};
