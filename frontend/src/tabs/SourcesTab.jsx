import React, { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api.js";
import { fmtDate, fmtInt, fmtMs } from "../constants.js";
import { Dot, Notice, Skeleton, Spinner } from "../components/ui.jsx";

const STATUS_COLOR = { idle: "#22c55e", syncing: "#4a9eff", error: "#ef4444" };
const REFRESH_OPTIONS = [
  { value: 0, label: "manual" },
  { value: 60, label: "1 min" },
  { value: 300, label: "5 min" },
  { value: 900, label: "15 min" },
];

/**
 * Tab 6 — Confluence sources + incremental refresh (12_MEM_B.MD §P2).
 *
 * Three parts, in order of importance:
 *   1. Add source — kind, space, label, domain, refresh interval. GitHub renders
 *      as a *planned* card with a disabled button; if clicked anyway the 501
 *      `detail` is shown verbatim, never a fake success.
 *   2. Source list — status dot, page count, last sync time, Refresh now.
 *   3. Last sync result — the money panel: pages seen/changed/skipped, units
 *      upserted/deleted, per-page v(before) -> v(after) with changed unit ids, and
 *      a "Run impact analysis" hand-off to the Impact tab (§19 north-star flow).
 */
export default function SourcesTab({ onRunImpact, onSourceSynced }) {
  const [sources, setSources] = useState([]);
  const [loading, setLoading] = useState(true);
  const [listError, setListError] = useState(null);
  const [expanded, setExpanded] = useState({});
  const [syncing, setSyncing] = useState({});      // source_id -> bool, drives polling
  const [notice, setNotice] = useState(null);
  const pollTimers = useRef({});

  const [kind, setKind] = useState("confluence");
  const [space, setSpace] = useState("");
  const [label, setLabel] = useState("");
  const [domain, setDomain] = useState("");
  const [refreshSeconds, setRefreshSeconds] = useState(300);
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState(null);

  const refresh = useCallback(async ({ keepNotice = true } = {}) => {
    if (!keepNotice) setNotice(null);
    setLoading(true);
    try {
      const list = await api.sources();
      setSources(Array.isArray(list) ? list : []);
      setListError(null);
    } catch (e) {
      setListError(e.message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { refresh(); }, [refresh]);
  useEffect(() => () => {
    Object.values(pollTimers.current).forEach(clearTimeout);
  }, []);

  // Reuse IngestStepper's polling idiom: while a source reads status:"syncing",
  // keep polling the list until it settles.
  const pollUntilSettled = useCallback((sourceId, since) => {
    // Two ways a sync is done, and we need both: `status` left "syncing", OR
    // `last_synced_at` moved past what it was when the button was clicked. The second
    // is what makes a fast sync (the fixture provider finishes in ~40ms, before the
    // first poll even lands) show its counters immediately instead of sitting behind a
    // spinner for several ticks. `ticks` is only a backstop for a record that vanishes.
    let ticks = 0;
    const tick = async () => {
      ticks += 1;
      const list = await api.sources().catch(() => null);
      if (!list) return;
      setSources(list);
      const rec = list.find((s) => s.source_id === sourceId);
      const finished = rec && rec.status !== "syncing"
        && (rec.last_synced_at !== since || ticks >= 3);
      if (!rec || finished) {
        setSyncing((cur) => ({ ...cur, [sourceId]: false }));
        onSourceSynced?.();
      } else {
        pollTimers.current[sourceId] = setTimeout(tick, 800);
      }
    };
    pollTimers.current[sourceId] = setTimeout(tick, 400);
  }, [onSourceSynced]);

  const createSource = async (e) => {
    e.preventDefault();
    if (kind === "github") return;      // planned-only; the button is disabled anyway
    setCreating(true);
    setCreateError(null);
    try {
      setNotice(null);
      const created = await api.createSource({
        kind, space: space.trim(), label: label.trim() || undefined,
        domain: domain.trim() || undefined, refresh_seconds: Number(refreshSeconds) || 0,
      });
      setSpace(""); setLabel(""); setDomain("");
      await refresh();
      setSyncing((cur) => ({ ...cur, [created.source_id]: true }));
      pollUntilSettled(created.source_id, created.last_synced_at ?? null);
    } catch (e) {
      setCreateError(e.message);
    } finally {
      setCreating(false);
    }
  };

  const tryGithub = async () => {
    setCreateError(null);
    try {
      await api.createSource({ kind: "github", space: space.trim() || "n/a" });
    } catch (e) {
      // §P2: "show the 501 detail verbatim" — api.js already throws Error(detail).
      setCreateError(e.message);
    }
  };

  const runSync = async (sourceId) => {
    const since = sources.find((s) => s.source_id === sourceId)?.last_synced_at ?? null;
    setSyncing((cur) => ({ ...cur, [sourceId]: true }));
    setNotice(null);
    try {
      await api.syncSource(sourceId);
      pollUntilSettled(sourceId, since);
    } catch (e) {
      setSyncing((cur) => ({ ...cur, [sourceId]: false }));
      setListError(e.message);
    }
  };

  const toggleEnabled = async (source) => {
    try {
      await api.patchSource(source.source_id, { enabled: !source.enabled });
      await refresh();
    } catch (e) {
      setListError(e.message);
    }
  };

  const changeInterval = async (source, value) => {
    try {
      await api.patchSource(source.source_id, { refresh_seconds: Number(value) });
      await refresh();
    } catch (e) {
      setListError(e.message);
    }
  };

  const remove = async (source) => {
    try {
      const res = await api.deleteSource(source.source_id);
      await refresh();
      // Its documents are gone from disk and from the vector store, so every other
      // tab's picker must drop them — otherwise Impact/Validate/Query keep offering
      // ids that now 404.
      onSourceSynced?.();
      if ((res?.documents_removed ?? []).length) {
        setNotice(`Deleted ${source.label ?? source.source_id} and `
                  + `${res.documents_removed.length} document(s).`);
      }
    } catch (e) {
      setListError(e.message);
    }
  };

  return (
    <>
      <section className="card">
        <h2>Add a source</h2>
        <p className="hint">
          A Confluence space becomes a knowledge base: pages sync in as documents, and
          re-syncing only touches what changed.
        </p>

        <form onSubmit={createSource}>
          <div className="row" style={{ flexWrap: "wrap" }}>
            <div className="col" style={{ flex: "0 0 160px" }}>
              <label className="field" htmlFor="src-kind">kind</label>
              <select id="src-kind" value={kind} onChange={(e) => setKind(e.target.value)}>
                <option value="confluence">Confluence</option>
                <option value="github">GitHub (planned)</option>
              </select>
            </div>
            <div className="col grow">
              <label className="field" htmlFor="src-space">space key</label>
              <input id="src-space" value={space} onChange={(e) => setSpace(e.target.value)}
                     placeholder="PAY" disabled={kind === "github"} required={kind !== "github"} />
            </div>
            <div className="col grow">
              <label className="field" htmlFor="src-label">label</label>
              <input id="src-label" value={label} onChange={(e) => setLabel(e.target.value)}
                     placeholder="Payments product space" disabled={kind === "github"} />
            </div>
            <div className="col grow">
              <label className="field" htmlFor="src-domain">domain</label>
              <input id="src-domain" value={domain} onChange={(e) => setDomain(e.target.value)}
                     placeholder="payments-product" disabled={kind === "github"} />
            </div>
            <div className="col" style={{ flex: "0 0 140px" }}>
              <label className="field" htmlFor="src-interval">refresh interval</label>
              <select id="src-interval" value={refreshSeconds} disabled={kind === "github"}
                      onChange={(e) => setRefreshSeconds(e.target.value)}>
                {REFRESH_OPTIONS.map((o) => (
                  <option key={o.value} value={o.value}>{o.label}</option>
                ))}
              </select>
            </div>
            {kind === "github" ? (
              <button type="button" className="ghost" onClick={tryGithub}
                      title="GitHub sources are planned, not implemented">
                <span className="pill medium" style={{ marginRight: 6 }}>planned</span>
                Add GitHub source
              </button>
            ) : (
              <button type="submit" disabled={creating || !space.trim()}>
                {creating ? "Adding…" : "Add source"}
              </button>
            )}
          </div>
        </form>

        {createError && <div className="notice error" style={{ marginTop: 12 }}>{createError}</div>}

        {/* §4.6: "GitHub is presentation-only and says so." A disabled card that is
            always visible — not an option hidden inside the dropdown — so the roadmap
            line is on screen without anyone clicking. The button below it is disabled;
            selecting GitHub in the dropdown above still surfaces the real 501 detail
            verbatim rather than a fake success. */}
        <div className="evidence" style={{ marginTop: 16, opacity: 0.6 }}>
          <div className="spread" style={{ alignItems: "center" }}>
            <div style={{ minWidth: 0 }}>
              <div style={{ fontWeight: 600 }}>
                GitHub repository{" "}
                <span className="pill medium" style={{ marginLeft: 6 }}>planned</span>
              </div>
              <div className="faint small" style={{ marginTop: 4 }}>
                Same source contract, a different provider: list files, skip by commit sha,
                re-ingest only what moved. Not implemented in this build — the endpoint
                returns 501 rather than pretending.
              </div>
            </div>
            <button type="button" className="ghost" disabled
                    title="GitHub source is not implemented in this build">
              Add GitHub source
            </button>
          </div>
        </div>
      </section>

      <section className="card">
        <div className="spread" style={{ marginBottom: 12 }}>
          <h2>Sources</h2>
          <span className="faint small">status dot · page count · last sync</span>
        </div>

        {loading && !sources.length && <Skeleton lines={3} />}
        {notice && <Notice kind="info">{notice}</Notice>}
        {listError && <Notice kind="error">{listError}</Notice>}
        {!loading && !sources.length && !listError && (
          <Notice kind="info">No sources yet — add a Confluence space above.</Notice>
        )}

        {sources.map((source) => {
          const isSyncing = source.status === "syncing" || syncing[source.source_id];
          const isOpen = !!expanded[source.source_id];
          const r = source.last_result;
          return (
            <article key={source.source_id} className="vrow" style={{ marginBottom: 12 }}>
              <div className="head" style={{ cursor: "default" }}>
                <Dot color={STATUS_COLOR[isSyncing ? "syncing" : source.status] ?? "#64748b"} />
                <span style={{ minWidth: 0, flex: 1, marginLeft: 8 }}>
                  <span className="chips" style={{ marginBottom: 4 }}>
                    <strong>{source.label}</strong>
                    <span className="crumb">{source.kind}:{source.space}</span>
                    {source.error && <span className="pill high">error</span>}
                  </span>
                  <span className="muted small" style={{ display: "block" }}>
                    {fmtInt(source.page_count)} pages · every{" "}
                    {source.refresh_seconds ? `${source.refresh_seconds}s` : "manual only"} ·
                    last synced {fmtDate(source.last_synced_at)}
                  </span>
                  {source.error && (
                    <div className="notice error" style={{ marginTop: 8 }}>{source.error}</div>
                  )}
                </span>
                <div className="chips">
                  <select value={source.refresh_seconds}
                          onChange={(e) => changeInterval(source, e.target.value)}
                          style={{ width: 110 }}>
                    {REFRESH_OPTIONS.map((o) => (
                      <option key={o.value} value={o.value}>{o.label}</option>
                    ))}
                  </select>
                  <button className="ghost small" onClick={() => toggleEnabled(source)}>
                    {source.enabled ? "Disable" : "Enable"}
                  </button>
                  <button className="small" disabled={isSyncing}
                          onClick={() => runSync(source.source_id)}>
                    {isSyncing ? "Syncing…" : "Refresh now"}
                  </button>
                  <button className="ghost small" onClick={() => remove(source)}>Delete</button>
                </div>
              </div>

              {isSyncing && (
                <div className="body">
                  <Spinner>syncing {source.space} — re-reading only what changed…</Spinner>
                </div>
              )}

              {!isSyncing && r && (
                <div className="body">
                  <div className="summary-strip" style={{ marginBottom: 12 }}>
                    <div className="counter"><div className="n">{fmtInt(r.pages_seen)}</div>
                      <div className="k">pages seen</div></div>
                    <div className="counter violation"><div className="n">{fmtInt(r.pages_changed)}</div>
                      <div className="k">changed</div></div>
                    <div className="counter compliant"><div className="n">{fmtInt(r.pages_skipped)}</div>
                      <div className="k">skipped</div></div>
                    <div className="counter"><div className="n">{fmtInt(r.units_upserted)}</div>
                      <div className="k">units upserted</div></div>
                    <div className="counter"><div className="n">{fmtInt(r.units_deleted)}</div>
                      <div className="k">units deleted</div></div>
                    {r.pages_deleted > 0 && (
                      <div className="counter"><div className="n">{fmtInt(r.pages_deleted)}</div>
                        <div className="k">pages removed</div></div>
                    )}
                    {r.pages_failed > 0 && (
                      <div className="counter violation"><div className="n">{fmtInt(r.pages_failed)}</div>
                        <div className="k">failed</div></div>
                    )}
                  </div>

                  {/* A page that failed to ingest must not read as "nothing changed".
                      sync() reports pages_failed + the first error verbatim. */}
                  {r.pages_failed > 0 && (
                    <div className="notice amber" style={{ marginBottom: 12 }}>
                      {fmtInt(r.pages_failed)} of {fmtInt(r.pages_seen)} page(s) failed to
                      ingest and were not indexed{r.error ? `: ${r.error}` : "."}
                    </div>
                  )}

                  {(r.changed_pages ?? []).length > 0 && (
                    <button className="ghost small" style={{ marginBottom: 8 }}
                            onClick={() => setExpanded((cur) =>
                              ({ ...cur, [source.source_id]: !cur[source.source_id] }))}>
                      {isOpen ? "Hide" : "Show"} {fmtInt(r.changed_pages.length)} changed page(s)
                    </button>
                  )}

                  {isOpen && (r.changed_pages ?? []).map((p) => (
                    <div className="evidence" key={p.page_id} style={{ marginBottom: 8 }}>
                      <div className="spread" style={{ alignItems: "flex-start" }}>
                        <div style={{ minWidth: 0 }}>
                          <div style={{ fontWeight: 600 }}>{p.title}</div>
                          <div className="crumb">
                            v{p.from_version ?? "—"} → v{p.to_version} ·{" "}
                            {fmtInt((p.changed_unit_ids ?? []).length)} unit(s) changed
                          </div>
                        </div>
                        <button className="ghost small"
                                onClick={() => onRunImpact?.({
                                  base_document_id: p.document_id,
                                  changed_unit_ids: p.changed_unit_ids,
                                })}>
                          Run impact analysis →
                        </button>
                      </div>
                    </div>
                  ))}

                  <p className="faint small" style={{ marginTop: 4, marginBottom: 0 }}>
                    completed in {fmtMs(r.took_ms)}
                  </p>
                </div>
              )}

              {!isSyncing && !r && (
                <div className="body">
                  <p className="muted small" style={{ margin: 0 }}>
                    Not synced yet — click Refresh now to populate this source.
                  </p>
                </div>
              )}
            </article>
          );
        })}
      </section>
    </>
  );
}
