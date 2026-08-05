import React, { useEffect, useMemo, useState } from "react";
import { api } from "../api.js";
import { fmtInt, fmtMs } from "../constants.js";
import {
  DocumentPicker, Notice, Score, Skeleton, Spinner, TimingChip, TokenChip,
} from "../components/ui.jsx";

const STATUS_ORDER = { impacted: 0, unclear: 1, no_change: 2 };
const SEVERITY_ORDER = { high: 0, medium: 1, low: 2 };

/**
 * Tab 5 — impact analysis (12_MEM_B.MD §P1, contract §5.3). Clones ValidateTab's
 * layout so the two read as siblings, but the question is "what has to change",
 * not "is this compliant" — statuses are impacted / unclear / no_change and the
 * actionable line per row is `required_change`, not an explanation of a verdict.
 *
 * DIRECTION, same discipline as validate:
 *   base_document_id   = the CHANGED POLICY we read change units FROM
 *   target_document_id = the DESIGN / PRODUCT KB we retrieve evidence from and judge
 *
 * `seed` (from the Sources tab's "Run impact analysis" action, §19 north-star flow)
 * prefills base_document_id and hands over the specific changed_unit_ids a sync
 * just detected, so the report is a true delta instead of a full scan.
 */
export default function ImpactTab({ documents, docsLoading, seed, clearSeed }) {
  const [baseId, setBaseId] = useState(null);
  const [targetId, setTargetId] = useState(null);
  const [maxUnits, setMaxUnits] = useState(20);
  const [changedUnitIds, setChangedUnitIds] = useState(null);
  const [running, setRunning] = useState(false);
  const [report, setReport] = useState(null);
  const [error, setError] = useState(null);
  const [open, setOpen] = useState({});

  // Default pair: first two distinct documents, same fallback ValidateTab uses.
  useEffect(() => {
    if (baseId || targetId || !documents.length) return;
    setBaseId(documents[0]?.document_id ?? null);
    setTargetId(documents[1]?.document_id ?? documents[0]?.document_id ?? null);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [documents]);

  // Sources tab hand-off: seed = {base_document_id, changed_unit_ids}.
  useEffect(() => {
    if (!seed) return;
    if (seed.base_document_id) setBaseId(seed.base_document_id);
    setChangedUnitIds(seed.changed_unit_ids ?? null);
    clearSeed?.();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [seed]);

  const baseDoc = documents.find((d) => d.document_id === baseId);
  const targetDoc = documents.find((d) => d.document_id === targetId);
  const samePair = baseId && targetId && baseId === targetId;

  const run = async () => {
    if (!baseId || !targetId || samePair || running) return;
    setRunning(true);
    setError(null);
    setReport(null);
    setOpen({});
    try {
      setReport(await api.impact({
        base_document_id: baseId,
        target_document_id: targetId,
        max_units: Number(maxUnits) || 20,
        ...(changedUnitIds?.length ? { changed_unit_ids: changedUnitIds } : {}),
      }));
    } catch (e) {
      setError(e.message);
    } finally {
      setRunning(false);
    }
  };

  // The service already sorts impacted -> unclear -> no_change, then by severity.
  const rows = useMemo(() => {
    const list = [...(report?.rows ?? [])];
    list.sort((a, b) =>
      (STATUS_ORDER[a.status] ?? 9) - (STATUS_ORDER[b.status] ?? 9)
      || (SEVERITY_ORDER[a.severity] ?? 9) - (SEVERITY_ORDER[b.severity] ?? 9));
    return list;
  }, [report]);

  const s = report?.summary;

  return (
    <>
      <section className="card">
        <h2>Find what a policy change breaks downstream</h2>
        <p className="hint">
          Change units are read from the first document; a design or product KB is judged
          against each one.
        </p>

        <div className="row">
          {docsLoading && !documents.length
            ? <div className="grow"><Skeleton lines={1} /></div>
            : (
              <>
                <DocumentPicker
                  id="i-base" label="Changed policy (base)" documents={documents}
                  value={baseId} onChange={(v) => { setBaseId(v); setChangedUnitIds(null); }}
                />
                <DocumentPicker
                  id="i-target" label="Design / product KB (target)" documents={documents}
                  value={targetId} onChange={setTargetId}
                />
              </>
            )}
          <div className="col" style={{ flex: "0 0 120px" }}>
            <label className="field" htmlFor="i-max">max units</label>
            <input id="i-max" type="number" min={1} max={20} value={maxUnits}
                   onChange={(e) => setMaxUnits(e.target.value)} />
          </div>
          <button onClick={run} disabled={running || !baseId || !targetId || samePair}>
            {running ? "Assessing…" : "Run impact analysis"}
          </button>
        </div>

        {(baseDoc || targetDoc) && (
          <p className="muted small" style={{ marginTop: 12, marginBottom: 0 }}>
            Reading changes from <strong>{baseDoc?.title ?? "—"}</strong>, judging{" "}
            <strong>{targetDoc?.title ?? "—"}</strong>.
            {changedUnitIds?.length
              ? ` Scoped to ${fmtInt(changedUnitIds.length)} unit(s) a Confluence refresh just changed.`
              : ""}
          </p>
        )}

        {samePair && (
          <div className="notice amber" style={{ marginTop: 12 }}>
            Pick two different documents — a document cannot be judged against itself.
          </div>
        )}
        {error && <div className="notice error" style={{ marginTop: 12 }}>{error}</div>}
      </section>

      {running && (
        <section className="card">
          <Spinner>
            assessing up to {fmtInt(maxUnits)} changed units against{" "}
            {targetDoc?.title ?? "the design KB"} — about 20 seconds…
          </Spinner>
          <div style={{ marginTop: 14 }}><Skeleton lines={5} /></div>
        </section>
      )}

      {report && !running && (
        <>
          {(report.notes ?? []).length > 0 && (
            <div className="notice amber" style={{ marginTop: 18 }}>
              {report.notes.map((n, i) => <div key={i}>{n}</div>)}
            </div>
          )}

          <section className="card">
            <div className="spread" style={{ marginBottom: 14 }}>
              <div>
                <h2>Impact report</h2>
                <p className="hint" style={{ marginBottom: 0 }}>
                  Changes from <strong>{report.base_title}</strong>{" "}
                  <span className="mono faint">{report.base_document_id}</span> · judged
                  against <strong>{report.target_title}</strong>{" "}
                  <span className="mono faint">{report.target_document_id}</span>
                </p>
              </div>
              <div className="chips">
                <TokenChip usage={report.token_usage} />
                <TimingChip timing={report.timing_ms} />
              </div>
            </div>

            <div className="summary-strip">
              <div className="counter"><div className="n">{fmtInt(s?.total)}</div>
                <div className="k">changes</div></div>
              <div className="counter violation"><div className="n">{fmtInt(s?.impacted)}</div>
                <div className="k">impacted</div></div>
              <div className="counter unclear"><div className="n">{fmtInt(s?.unclear)}</div>
                <div className="k">unclear</div></div>
              <div className="counter compliant"><div className="n">{fmtInt(s?.no_change)}</div>
                <div className="k">no change</div></div>
            </div>
          </section>

          <section className="card">
            <div className="spread" style={{ marginBottom: 12 }}>
              <h2>Changes</h2>
              <span className="faint small">
                impacted first · click a row for the required change and dual citations
              </span>
            </div>

            {rows.length === 0 && (
              <Notice kind="info">No change units were assessed.</Notice>
            )}

            {rows.map((r) => {
              const isOpen = !!open[r.change_unit_id];
              const statusClass = r.status === "impacted" ? "violation"
                : r.status === "unclear" ? "unclear" : "compliant";
              return (
                <article key={r.change_unit_id} className={`vrow ${statusClass}`}>
                  <button
                    className="head"
                    aria-expanded={isOpen}
                    onClick={() => setOpen((cur) =>
                      ({ ...cur, [r.change_unit_id]: !cur[r.change_unit_id] }))}
                  >
                    <span className="faint" aria-hidden="true" style={{ width: 12 }}>
                      {isOpen ? "▾" : "▸"}
                    </span>
                    <span style={{ minWidth: 0, flex: 1 }}>
                      <span className="chips" style={{ marginBottom: 6 }}>
                        <span className={`pill ${statusClass}`}>{r.status}</span>
                        <span className={`pill ${r.severity}`}>{r.severity}</span>
                        <span className="crumb">§ {r.change_section_path}</span>
                      </span>
                      <span style={{ display: "block" }}>
                        {isOpen || r.change_text.length <= 160
                          ? r.change_text
                          : `${r.change_text.slice(0, 160).trimEnd()}…`}
                      </span>
                      {r.required_change && (
                        <span style={{ display: "block", marginTop: 6, fontWeight: 600 }}>
                          → {r.required_change}
                        </span>
                      )}
                      <span className="muted small" style={{ display: "block", marginTop: 6 }}>
                        {r.explanation}
                      </span>
                    </span>
                  </button>

                  {isOpen && (
                    <div className="body">
                      <div className="two-col">
                        <div>
                          <div className="split-label">Change · {report.base_title}</div>
                          <div className="evidence">
                            <div className="crumb" style={{ marginBottom: 6 }}>
                              § {r.change_section_path}
                            </div>
                            <div className="small">{r.change_text}</div>
                          </div>
                        </div>
                        <div>
                          <div className="split-label">
                            Evidence · {report.target_title}
                          </div>
                          {(r.evidence_citations ?? []).length === 0 && (
                            <div className="evidence muted small">
                              No supporting excerpt was retrieved from the target document.
                              {r.status === "unclear"
                                ? <> That is why this row is <strong>unclear</strong> rather
                                    than impacted — absence of evidence is not absence of
                                    impact.</>
                                : <> This row was judged <strong>{r.status}</strong> without
                                    retrieved evidence; treat it as unverified.</>}
                            </div>
                          )}
                          {(r.evidence_citations ?? []).map((c, i) => (
                            <div className="evidence" key={c.unit_id + i}>
                              <div className="spread" style={{ alignItems: "flex-start" }}>
                                <div style={{ minWidth: 0 }}>
                                  <div className="crumb">§ {c.section_path}</div>
                                  <div style={{ fontWeight: 600, fontSize: 13.5 }}>
                                    {c.heading}
                                  </div>
                                </div>
                                <Score score={c.score} />
                              </div>
                              <div className="small muted" style={{ marginTop: 6 }}>
                                {c.snippet}
                              </div>
                            </div>
                          ))}
                        </div>
                      </div>
                    </div>
                  )}
                </article>
              );
            })}

            <p className="faint small" style={{ marginTop: 16 }}>
              Absence of evidence is reported as <strong>unclear</strong>, never as
              impacted. Assessment is advisory — a human reviews the report.
              {report.timing_ms?.total
                ? ` Completed in ${fmtMs(report.timing_ms.total)}.` : ""}
            </p>
          </section>
        </>
      )}

      {!report && !running && !error && (
        <section className="card">
          <Notice kind="info">
            Pick the changed policy and the design KB to check, then run the analysis.
          </Notice>
        </section>
      )}
    </>
  );
}
