import React, { useEffect, useMemo, useState } from "react";
import { api } from "../api.js";
import { fmtInt, fmtMs } from "../constants.js";
import {
  DocumentPicker, Notice, Score, Skeleton, Spinner, TimingChip, TokenChip,
} from "../components/ui.jsx";

const STATUS_ORDER = { contradicts: 0, impacted: 1, unclear: 2, no_change: 3 };
const SEVERITY_ORDER = { high: 0, medium: 1, low: 2 };

// One mapping, used by both the table and the detail rows, so a contradiction is the
// same colour everywhere. `violation` / `unclear` / `compliant` are the existing
// palette classes in index.css — reused rather than duplicated.
const STATUS_CLASS = {
  contradicts: "violation",
  impacted: "warn",
  unclear: "unclear",
  no_change: "compliant",
};
const STATUS_LABEL = {
  contradicts: "contradicts",
  impacted: "impacted",
  unclear: "unclear",
  no_change: "no change",
};

const statusClass = (s) => STATUS_CLASS[s] ?? "unclear";

/**
 * Tab 5 — change impact analysis against a KNOWLEDGE BASE (12_MEM_B.MD §P1,
 * contract §5.3).
 *
 * DIRECTION:
 *   base_document_id = the NEW OR UPDATED document we read change units FROM
 *   target_kb        = the knowledge base (a published knowledge skill) we judge
 *
 * The headline output is the affected-modules table: one row per area of the KB that
 * has to change, worst status first. The per-change list underneath is the audit trail
 * — every module cell traces back to a change unit and its dual citations.
 *
 * `seed` (from the Sources tab's "Run impact analysis" action, §19 north-star flow)
 * prefills base_document_id and hands over the specific changed_unit_ids a sync
 * just detected, so the report is a true delta instead of a full scan.
 */
export default function ImpactTab({ documents, docsLoading, seed, clearSeed }) {
  const [baseId, setBaseId] = useState(null);
  const [kbs, setKbs] = useState([]);
  const [kbsLoading, setKbsLoading] = useState(true);
  const [kbDomain, setKbDomain] = useState("");
  const [maxUnits, setMaxUnits] = useState(20);
  const [changedUnitIds, setChangedUnitIds] = useState(null);
  const [running, setRunning] = useState(false);
  const [report, setReport] = useState(null);
  const [error, setError] = useState(null);
  const [open, setOpen] = useState({});

  useEffect(() => {
    let alive = true;
    api.kbs()
      .then((list) => { if (alive) setKbs(Array.isArray(list) ? list : []); })
      .catch((e) => { if (alive) setError(e.message); })
      .finally(() => { if (alive) setKbsLoading(false); });
    return () => { alive = false; };
  }, []);

  // Default: the newest document as the change, the first knowledge base as the target.
  useEffect(() => {
    if (!baseId && documents.length) setBaseId(documents[0]?.document_id ?? null);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [documents]);

  useEffect(() => {
    if (!kbDomain && kbs.length) setKbDomain(kbs[0].domain);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [kbs]);

  // Sources tab hand-off: seed = {base_document_id, changed_unit_ids}.
  useEffect(() => {
    if (!seed) return;
    if (seed.base_document_id) setBaseId(seed.base_document_id);
    setChangedUnitIds(seed.changed_unit_ids ?? null);
    clearSeed?.();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [seed]);

  const baseDoc = documents.find((d) => d.document_id === baseId);
  const kb = kbs.find((k) => k.domain === kbDomain);

  // The service excludes the base document from the KB automatically; saying so up
  // front is what makes "a new page added to this space" a legible demo beat rather
  // than a surprise in `notes`.
  const baseInKb = !!(kb && baseId && (kb.document_ids ?? []).includes(baseId));
  const kbEmptyForBase = !!kb
    && (kb.document_ids ?? []).filter((id) => id !== baseId).length === 0;
  const canRun = !!baseId && !!kbDomain && !kbEmptyForBase && !running;

  const run = async () => {
    if (!canRun) return;
    setRunning(true);
    setError(null);
    setReport(null);
    setOpen({});
    try {
      setReport(await api.impact({
        base_document_id: baseId,
        target_kb: kbDomain,
        max_units: Number(maxUnits) || 20,
        ...(changedUnitIds?.length ? { changed_unit_ids: changedUnitIds } : {}),
      }));
    } catch (e) {
      setError(e.message);
    } finally {
      setRunning(false);
    }
  };

  // The service already sorts; re-sorting here keeps the table honest if a fixture or
  // an older server hands back an unsorted payload.
  const modules = useMemo(() => {
    const list = [...(report?.modules ?? [])];
    list.sort((a, b) =>
      (STATUS_ORDER[a.status] ?? 9) - (STATUS_ORDER[b.status] ?? 9)
      || (SEVERITY_ORDER[a.severity] ?? 9) - (SEVERITY_ORDER[b.severity] ?? 9)
      || (b.change_count ?? 0) - (a.change_count ?? 0));
    return list;
  }, [report]);

  const rows = useMemo(() => {
    const list = [...(report?.rows ?? [])];
    list.sort((a, b) =>
      (STATUS_ORDER[a.status] ?? 9) - (STATUS_ORDER[b.status] ?? 9)
      || (SEVERITY_ORDER[a.severity] ?? 9) - (SEVERITY_ORDER[b.severity] ?? 9));
    return list;
  }, [report]);

  const s = report?.summary;
  const kbDocs = report?.target_kb?.documents ?? [];

  return (
    <>
      <section className="card">
        <h2>Find what a new or updated document breaks in a knowledge base</h2>
        <p className="hint">
          Change units are read from one document and judged against every document in
          the selected knowledge base — a contradiction with what the KB already says is
          called out separately from a downstream change.
        </p>

        <div className="row">
          {docsLoading && !documents.length
            ? <div className="grow"><Skeleton lines={1} /></div>
            : (
              <DocumentPicker
                id="i-base" label="New / updated document" documents={documents}
                value={baseId} onChange={(v) => { setBaseId(v); setChangedUnitIds(null); }}
              />
            )}

          <div className="col grow">
            <label className="field" htmlFor="i-kb">Knowledge base to check</label>
            <select
              id="i-kb"
              value={kbDomain}
              disabled={kbsLoading || !kbs.length}
              onChange={(e) => setKbDomain(e.target.value)}
            >
              {kbsLoading && <option value="">loading knowledge bases…</option>}
              {!kbsLoading && !kbs.length
                && <option value="">no knowledge bases published</option>}
              {kbs.map((k) => (
                <option key={k.domain} value={k.domain}>
                  {k.name || k.domain}
                  {k.document_count ? ` · ${k.document_count} docs` : " · empty"}
                </option>
              ))}
            </select>
          </div>

          <div className="col" style={{ flex: "0 0 120px" }}>
            <label className="field" htmlFor="i-max">max units</label>
            <input id="i-max" type="number" min={1} max={20} value={maxUnits}
                   onChange={(e) => setMaxUnits(e.target.value)} />
          </div>
          <button onClick={run} disabled={!canRun}>
            {running ? "Assessing…" : "Run impact analysis"}
          </button>
        </div>

        {(baseDoc || kb) && (
          <p className="muted small" style={{ marginTop: 12, marginBottom: 0 }}>
            Reading changes from <strong>{baseDoc?.title ?? "—"}</strong>, judging the{" "}
            <strong>{kb?.name ?? "—"}</strong> knowledge base
            {kb ? ` (${fmtInt(kb.document_count ?? 0)} document(s), ${fmtInt(kb.unit_count ?? 0)} units)` : ""}.
            {changedUnitIds?.length
              ? ` Scoped to ${fmtInt(changedUnitIds.length)} unit(s) a Confluence refresh just changed.`
              : ""}
          </p>
        )}

        {!kbsLoading && !kbs.length && (
          <div className="notice amber" style={{ marginTop: 12 }}>
            No knowledge bases yet. A knowledge base is a published knowledge skill —
            generate and publish one from Tab 3, then it appears here.
          </div>
        )}
        {baseInKb && !kbEmptyForBase && (
          <div className="notice" style={{ marginTop: 12 }}>
            This document is already a member of the knowledge base, so it is excluded
            from its own evidence — exactly the “a page in this space was updated” case.
          </div>
        )}
        {kbEmptyForBase && (
          <div className="notice amber" style={{ marginTop: 12 }}>
            That knowledge base has no other ingested document to judge against. Pick a
            different knowledge base, or ingest the rest of its documents first.
          </div>
        )}
        {error && <div className="notice error" style={{ marginTop: 12 }}>{error}</div>}
      </section>

      {running && (
        <section className="card">
          <Spinner>
            assessing up to {fmtInt(maxUnits)} changed units against{" "}
            {kb?.name ?? "the knowledge base"} — about 20 seconds…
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
                  against knowledge base <strong>{report.target_kb?.name ?? report.target_title}</strong>{" "}
                  <span className="mono faint">{report.target_kb?.domain ?? ""}</span>
                </p>
              </div>
              <div className="chips">
                <TokenChip usage={report.token_usage} />
                <TimingChip timing={report.timing_ms} />
              </div>
            </div>

            {kbDocs.length > 0 && (
              <p className="muted small" style={{ marginTop: 0 }}>
                Evidence retrieved from {fmtInt(kbDocs.length)} document(s):{" "}
                {kbDocs.map((d) => d.title || d.document_id).join(" · ")}
              </p>
            )}

            <div className="summary-strip five">
              <div className="counter"><div className="n">{fmtInt(s?.total)}</div>
                <div className="k">changes</div></div>
              <div className="counter violation"><div className="n">{fmtInt(s?.contradicts)}</div>
                <div className="k">contradicts</div></div>
              <div className="counter warn"><div className="n">{fmtInt(s?.impacted)}</div>
                <div className="k">impacted</div></div>
              <div className="counter unclear"><div className="n">{fmtInt(s?.unclear)}</div>
                <div className="k">unclear</div></div>
              <div className="counter compliant"><div className="n">{fmtInt(s?.no_change)}</div>
                <div className="k">no change</div></div>
            </div>
          </section>

          <section className="card">
            <div className="spread" style={{ marginBottom: 12 }}>
              <h2>Affected modules</h2>
              <span className="faint small">
                contradictions first · one row per area of the knowledge base
              </span>
            </div>

            {modules.length === 0 && (
              <Notice kind="info">
                No module of this knowledge base needs a change from the units assessed.
              </Notice>
            )}

            {modules.length > 0 && (
              <div className="table-wrap">
                <table className="itable">
                  <thead>
                    <tr>
                      <th style={{ width: "18%" }}>Module</th>
                      <th style={{ width: "12%" }}>Status</th>
                      <th style={{ width: "22%" }}>Where in the KB</th>
                      <th>Required change</th>
                      <th style={{ width: "8%" }}>Changes</th>
                    </tr>
                  </thead>
                  <tbody>
                    {modules.map((m) => (
                      <tr key={m.module} className={statusClass(m.status)}>
                        <td><strong>{m.module}</strong></td>
                        <td>
                          <span className={`pill ${statusClass(m.status)}`}>
                            {STATUS_LABEL[m.status] ?? m.status}
                          </span>
                          <span className={`pill ${m.severity}`} style={{ marginLeft: 6 }}>
                            {m.severity}
                          </span>
                        </td>
                        <td>
                          <div className="small">{(m.documents ?? []).join(", ") || "—"}</div>
                          {(m.sections ?? []).length > 0 && (
                            <div className="crumb small">
                              § {(m.sections ?? []).join(" · ")}
                            </div>
                          )}
                        </td>
                        <td>
                          {(m.required_changes ?? []).length === 0 && <span className="muted">—</span>}
                          {(m.required_changes ?? []).length === 1
                            ? <span>{m.required_changes[0]}</span>
                            : (
                              <ul className="tight">
                                {(m.required_changes ?? []).map((c, i) => <li key={i}>{c}</li>)}
                              </ul>
                            )}
                        </td>
                        <td className="mono">{fmtInt(m.change_count)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            <p className="faint small" style={{ marginTop: 14, marginBottom: 0 }}>
              A module is named by the judge from the knowledge-base excerpts it actually
              read. Its status and severity are the worst of the changes rolled into it —
              one contradiction makes the whole module a contradiction.
            </p>
          </section>

          <section className="card">
            <div className="spread" style={{ marginBottom: 12 }}>
              <h2>Changes</h2>
              <span className="faint small">
                contradictions first · click a row for the required change and dual citations
              </span>
            </div>

            {rows.length === 0 && (
              <Notice kind="info">No change units were assessed.</Notice>
            )}

            {rows.map((r) => {
              const isOpen = !!open[r.change_unit_id];
              const cls = statusClass(r.status);
              return (
                <article key={r.change_unit_id} className={`vrow ${cls}`}>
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
                        <span className={`pill ${cls}`}>{STATUS_LABEL[r.status] ?? r.status}</span>
                        <span className={`pill ${r.severity}`}>{r.severity}</span>
                        {r.module && <span className="pill">{r.module}</span>}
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
                            Evidence · {report.target_kb?.name ?? report.target_title}
                          </div>
                          {(r.evidence_citations ?? []).length === 0 && (
                            <div className="evidence muted small">
                              No supporting excerpt was retrieved from the knowledge base.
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
                                  {c.document_title && (
                                    <div className="split-label" style={{ marginBottom: 2 }}>
                                      {c.document_title}
                                    </div>
                                  )}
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
              impacted or contradicting. Assessment is advisory — a human reviews the
              report.
              {report.timing_ms?.total
                ? ` Completed in ${fmtMs(report.timing_ms.total)}.` : ""}
            </p>
          </section>
        </>
      )}

      {!report && !running && !error && (
        <section className="card">
          <Notice kind="info">
            Pick the document that changed and the knowledge base to check, then run the
            analysis.
          </Notice>
        </section>
      )}
    </>
  );
}
