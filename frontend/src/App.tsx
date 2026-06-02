import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "./api";
import type {
  ClientStatement,
  CreateMatchResponse,
  MatchView,
  ObjectResult,
  PressResult,
} from "./types";

export function App() {
  const [creds, setCreds] = useState<CreateMatchResponse | null>(null);
  const [view, setView] = useState<MatchView | null>(null);
  const [statements, setStatements] = useState<ClientStatement[]>([]);
  const [selStmt, setSelStmt] = useState<string | null>(null);
  const [selEv, setSelEv] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<
    { kind: string; text: string } | null
  >(null);
  const [argText, setArgText] = useState("");
  const [error, setError] = useState<string | null>(null);

  // Create-match form.
  const [theme, setTheme] = useState("corporate mystery");
  const [difficulty, setDifficulty] = useState("medium");
  const [maxArcs, setMaxArcs] = useState(2);

  const lastWitnessKey = useRef<string>("");

  const tokenFor = useCallback(
    (playerId: string | null) =>
      creds?.players.find((p) => p.player_id === playerId)?.token ?? "",
    [creds]
  );

  const refresh = useCallback(async () => {
    if (!creds) return;
    try {
      const v = await api.getMatch(creds.match_id);
      setView(v);
    } catch (e: any) {
      setError(String(e.message ?? e));
    }
  }, [creds]);

  // Poll the authoritative match view.
  useEffect(() => {
    if (!creds) return;
    refresh();
    const id = setInterval(refresh, 2000);
    return () => clearInterval(id);
  }, [creds, refresh]);

  // Load testimony whenever the active witness changes.
  useEffect(() => {
    const lv = view?.ledger_view;
    if (!creds || !lv?.current_arc_id || !lv?.current_witness_id) return;
    const key = `${lv.current_arc_id}:${lv.current_witness_id}`;
    if (key === lastWitnessKey.current && statements.length) return;
    lastWitnessKey.current = key;
    setSelStmt(null);
    setSelEv(null);
    api
      .getTestimony(creds.match_id, lv.current_arc_id, lv.current_witness_id)
      .then((r) => setStatements(r.statements))
      .catch(() => setStatements([]));
  }, [creds, view, statements.length]);

  const reloadTestimony = useCallback(async () => {
    const lv = view?.ledger_view;
    if (!creds || !lv?.current_arc_id || !lv?.current_witness_id) return;
    const r = await api.getTestimony(
      creds.match_id,
      lv.current_arc_id,
      lv.current_witness_id
    );
    setStatements(r.statements);
  }, [creds, view]);

  async function onCreate() {
    setError(null);
    try {
      const c = await api.createMatch(theme, difficulty, maxArcs);
      await api.startMatch(c.match_id);
      setCreds(c);
    } catch (e: any) {
      setError(String(e.message ?? e));
    }
  }

  const activeId = view?.ledger_view.active_player_id ?? null;
  const activeRole =
    view?.ledger_view.players.find((p) => p.player_id === activeId)?.role ?? "";

  async function onPress() {
    if (!creds || !activeId || !selStmt) return;
    setError(null);
    try {
      const r: PressResult = await api.press(
        creds.match_id,
        activeId,
        tokenFor(activeId),
        selStmt
      );
      setFeedback({ kind: "press", text: `"${r.press_text}"` });
      await reloadTestimony();
      await refresh();
    } catch (e: any) {
      setError(String(e.message ?? e));
    }
  }

  async function onObject() {
    if (!creds || !activeId || !selStmt || !selEv) return;
    setError(null);
    try {
      const r: ObjectResult = await api.object(
        creds.match_id,
        activeId,
        tokenFor(activeId),
        selStmt,
        selEv
      );
      setFeedback({
        kind: r.outcome,
        text: `${r.outcome.toUpperCase()} — ${r.reason}${
          r.points_awarded ? ` (+${r.points_awarded} pts)` : ""
        }`,
      });
      await reloadTestimony();
      await refresh();
    } catch (e: any) {
      setError(String(e.message ?? e));
    }
  }

  async function onArgument() {
    if (!creds || !activeId) return;
    setError(null);
    try {
      const citations = selEv && selStmt ? [`${selEv}:${selStmt}`] : [];
      await api.argument(
        creds.match_id,
        activeId,
        tokenFor(activeId),
        argText,
        citations
      );
      setArgText("");
      setFeedback({ kind: "press", text: "Closing argument submitted." });
      await refresh();
    } catch (e: any) {
      setError(String(e.message ?? e));
    }
  }

  if (!creds) {
    return (
      <div className="app">
        <h1>Courtroom</h1>
        <div className="panel" style={{ maxWidth: 420 }}>
          <h2>New Match</h2>
          <label className="muted">Theme</label>
          <input value={theme} onChange={(e) => setTheme(e.target.value)} />
          <div style={{ height: 10 }} />
          <label className="muted">Difficulty</label>
          <select value={difficulty} onChange={(e) => setDifficulty(e.target.value)}>
            <option value="easy">easy</option>
            <option value="medium">medium</option>
            <option value="hard">hard</option>
          </select>
          <div style={{ height: 10 }} />
          <label className="muted">Arcs</label>
          <input
            type="number"
            min={1}
            max={4}
            value={maxArcs}
            onChange={(e) => setMaxArcs(Number(e.target.value))}
          />
          <div style={{ height: 14 }} />
          <button className="primary" onClick={onCreate}>
            Begin Trial
          </button>
          {error && <div className="error">{error}</div>}
        </div>
      </div>
    );
  }

  const lv = view?.ledger_view;
  const summary = lv?.case_summary;
  const complete = view?.state === "MATCH_COMPLETE";

  return (
    <div className="app">
      <h1>{summary?.title ?? "Courtroom"}</h1>
      <div className="banner">
        <strong>State:</strong> {view?.state} &nbsp;|&nbsp;
        <strong> Arc:</strong> {lv?.current_arc_id ?? "-"} &nbsp;|&nbsp;
        <strong> Now cross-examining:</strong>{" "}
        {activeId ? (
          <span className={`tag ${activeRole}`}>{activeRole}</span>
        ) : (
          "-"
        )}
      </div>
      {summary && <div className="muted" style={{ marginBottom: 12 }}>{summary.premise}</div>}

      <div className="panel">
        <h2>Confidence</h2>
        {lv?.players.map((p) => (
          <div className="confidence" key={p.player_id}>
            <span>
              <span className={`tag ${p.role}`}>{p.role}</span> {p.player_id}
            </span>
            <strong>{p.confidence}</strong>
          </div>
        ))}
      </div>

      {complete && (
        <div className="panel">
          <h2>Final Result</h2>
          {Object.entries(view!.arc_results).map(([arcId, res]) => (
            <div key={arcId} style={{ marginBottom: 8 }}>
              <strong>{arcId}:</strong> decision {res.decision} —{" "}
              {res.scores
                .map((s: any) => `${s.player_id}=${s.total}`)
                .join(", ")}
            </div>
          ))}
        </div>
      )}

      {!complete && (
        <div className="row">
          <div className="col">
            <div className="panel">
              <h2>Testimony — {lv?.current_witness_id}</h2>
              {statements.map((s, i) => {
                const stmtId = String(s.index ?? i + 1);
                return (
                  <div
                    key={`${i}-${stmtId}`}
                    className={`statement ${selStmt === stmtId ? "selected" : ""}`}
                    onClick={() => setSelStmt(stmtId)}
                  >
                    <span className="idx">{stmtId}</span>
                    {s.text}
                  </div>
                );
              })}
              {!statements.length && (
                <div className="muted">No testimony loaded.</div>
              )}

              <div className="row" style={{ marginTop: 12 }}>
                <button disabled={!selStmt || !activeId} onClick={onPress}>
                  PRESS
                </button>
                <button
                  className="primary"
                  disabled={!selStmt || !selEv || !activeId}
                  onClick={onObject}
                >
                  OBJECT!
                </button>
              </div>
              {!activeId && (
                <div className="muted" style={{ marginTop: 8 }}>
                  Waiting for cross-examination to begin…
                </div>
              )}
              {feedback && (
                <div className={`feedback ${feedback.kind}`}>{feedback.text}</div>
              )}
              {error && <div className="error">{error}</div>}
            </div>

            <div className="panel">
              <h2>Closing Argument ({activeRole})</h2>
              <textarea
                rows={4}
                value={argText}
                placeholder="Make your case, then submit to end this cross-examination..."
                onChange={(e) => setArgText(e.target.value)}
              />
              <div style={{ height: 10 }} />
              <button onClick={onArgument}>Rest &amp; Submit Argument</button>
            </div>
          </div>

          <div className="col">
            <div className="panel">
              <h2>Evidence</h2>
              {lv?.evidence_pool.map((e) => (
                <div
                  key={e.id}
                  className={`evidence ${selEv === e.id ? "selected" : ""}`}
                  onClick={() => setSelEv(e.id)}
                >
                  <strong>{e.id}</strong>{" "}
                  {e.owner_side && (
                    <span className={`tag ${e.owner_side}`}>{e.owner_side}</span>
                  )}
                  <div>{e.summary}</div>
                  <div className="muted">{e.type}</div>
                </div>
              ))}
              {!lv?.evidence_pool.length && (
                <div className="muted">No evidence revealed.</div>
              )}
            </div>

            <div className="panel">
              <h2>Recent Events</h2>
              {view?.recent_events
                .slice()
                .reverse()
                .slice(0, 8)
                .map((ev, i) => (
                  <div key={i} className="muted">
                    {ev.kind}
                    {ev.payload?.outcome ? ` — ${ev.payload.outcome}` : ""}
                  </div>
                ))}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
