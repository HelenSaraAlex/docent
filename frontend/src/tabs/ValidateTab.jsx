import React, { useEffect, useMemo, useState } from "react";
import { api } from "../api.js";
import { SEVERITY_ORDER, STATUS_ORDER, fmtInt, fmtMs } from "../constants.js";
import {
  DocumentPicker, Notice, Score, Skeleton, Spinner, TimingChip, TokenChip,
} from "../components/ui.jsx";

/**
 * Tab 4 — cross-document validation (contract §8.3).
 *
 * DIRECTION is the known trap on this feature, so the selects are labelled in plain
 * words and never as "target/against":
 *   rules_document_id   = the compliance checklist we READ the rules FROM
 *   checked_document_id = the policy we RETRIEVE EVIDENCE FROM and judge
 * A Relationship {type:"validates", target_document_id:X} on document B means
 * rules = B, checked = X — that is what the preselect below encodes.
 */
// Contract cap: validation_service clamps to 20 and the route rejects more than
// that outright, so the input must not offer a value that can only 422.
const MAX_RULES_CAP = 20;

function clampRules(v) {
  const n = Number(v);
  if (!Number.isFinite(n)) return "";
  return String(Math.max(1, Math.min(MAX_RULES_CAP, Math.trunc(n))));
}

export default function ValidateTab({ documents, docsLoading }) {
  const [rulesId, setRulesId] = useState(null);
  const [checkedId, setCheckedId] = useState(null);
  const [maxRules, setMaxRules] = useState(20);
  const [running, setRunning] = useState(false);
  const [report, setReport] = useState(null);
  const [error, setError] = useState(null);
  const [open, setOpen] = useState({});

  // Preselect the declared pair. One line of code, removes a fumble from the demo.
  useEffect(() => {
    if (rulesId || checkedId || !documents.length) return;
    const withRel = documents.find((d) =>
      (d.relationships ?? []).some((r) => r.type === "validates" && r.target_document_id));
    if (withRel) {
      const rel = withRel.relationships.find((r) => r.type === "validates");
      setRulesId(withRel.document_id);
      setCheckedId(rel.target_document_id);
    } else {
      setRulesId(documents[0]?.document_id ?? null);
      setCheckedId(documents[1]?.document_id ?? documents[0]?.document_id ?? null);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [documents]);

  const rulesDoc = documents.find((d) => d.document_id === rulesId);
  const checkedDoc = documents.find((d) => d.document_id === checkedId);
  const samePair = rulesId && checkedId && rulesId === checkedId;

  const run = async () => {
    if (!rulesId || !checkedId || samePair || running) return;
    setRunning(true);
    setError(null);
    setReport(null);
    setOpen({});
    try {
      setReport(await api.validate({
        rules_document_id: rulesId,
        checked_document_id: checkedId,
        max_rules: Number(clampRules(maxRules)) || MAX_RULES_CAP,
      }));
    } catch (e) {
      setError(e.message);
    } finally {
      setRunning(false);
    }
  };

  // The service already sorts violation -> unclear -> compliant, then by severity.
  // Sorting again here keeps the tab honest if a fixture or a future change doesn't.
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
        <h2>Check one document against another&apos;s rules</h2>
        <p className="hint">
          Rules are read from the first document and checked against the second.
        </p>

        <div className="row">
          {docsLoading && !documents.length
            ? <div className="grow"><Skeleton lines={1} /></div>
            : (
              <>
                <DocumentPicker
                  id="v-rules" label="Take the rules from" documents={documents}
                  value={rulesId} onChange={setRulesId}
                />
                <DocumentPicker
                  id="v-checked" label="and check this document" documents={documents}
                  value={checkedId} onChange={setCheckedId}
                />
              </>
            )}
          <div className="col" style={{ flex: "0 0 120px" }}>
            {/* Hard cap 20: backend validates max_rules with Field(le=20) and a 31
                would come back as a FastAPI 422, not a §8.3 report. */}
            <label className="field" htmlFor="v-max">max rules</label>
            <input id="v-max" type="number" min={1} max={MAX_RULES_CAP} value={maxRules}
                   onChange={(e) => setMaxRules(clampRules(e.target.value))} />
          </div>
          <button onClick={run} disabled={running || !rulesId || !checkedId || samePair}>
            {running ? "Assessing…" : "Validate"}
          </button>
        </div>

        {(rulesDoc || checkedDoc) && (
          <p className="muted small" style={{ marginTop: 12, marginBottom: 0 }}>
            Reading rules from <strong>{rulesDoc?.title ?? "—"}</strong>, judging{" "}
            <strong>{checkedDoc?.title ?? "—"}</strong>.
            {rulesDoc?.relationships?.some((r) => r.type === "validates"
                                             && r.target_document_id === checkedId)
              && " Pair preselected from the declared `validates` relationship."}
          </p>
        )}

        {samePair && (
          <div className="notice amber" style={{ marginTop: 12 }}>
            Pick two different documents — a checklist cannot be validated against itself.
          </div>
        )}
        {error && <div className="notice error" style={{ marginTop: 12 }}>{error}</div>}
      </section>

      {running && (
        <section className="card">
          <Spinner>
            assessing up to {fmtInt(maxRules)} rules against{" "}
            {checkedDoc?.title ?? "the policy"} — about 20 seconds…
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
                <h2>Compliance report</h2>
                <p className="hint" style={{ marginBottom: 0 }}>
                  Rules from <strong>{report.rules_title}</strong>{" "}
                  <span className="mono faint">{report.rules_document_id}</span> · checked
                  against <strong>{report.checked_title}</strong>{" "}
                  <span className="mono faint">{report.checked_document_id}</span>
                </p>
              </div>
              <div className="chips">
                <TokenChip usage={report.token_usage} />
                <TimingChip timing={report.timing_ms} />
              </div>
            </div>

            <div className="summary-strip">
              <div className="counter"><div className="n">{fmtInt(s?.total)}</div>
                <div className="k">rules</div></div>
              <div className="counter compliant"><div className="n">{fmtInt(s?.compliant)}</div>
                <div className="k">compliant</div></div>
              <div className="counter violation"><div className="n">{fmtInt(s?.violation)}</div>
                <div className="k">violation</div></div>
              <div className="counter unclear"><div className="n">{fmtInt(s?.unclear)}</div>
                <div className="k">unclear</div></div>
            </div>
          </section>

          <section className="card">
            <div className="spread" style={{ marginBottom: 12 }}>
              <h2>Rules</h2>
              <span className="faint small">
                violations first · click a row for the dual citations
              </span>
            </div>

            {rows.length === 0 && (
              <Notice kind="info">No rules were assessed.</Notice>
            )}

            {rows.map((r) => {
              const isOpen = !!open[r.rule_unit_id];
              return (
                <article key={r.rule_unit_id} className={`vrow ${r.status}`}>
                  <button
                    className="head"
                    aria-expanded={isOpen}
                    onClick={() => setOpen((cur) => ({ ...cur, [r.rule_unit_id]: !cur[r.rule_unit_id] }))}
                  >
                    <span className="faint" aria-hidden="true" style={{ width: 12 }}>
                      {isOpen ? "▾" : "▸"}
                    </span>
                    <span style={{ minWidth: 0, flex: 1 }}>
                      <span className="chips" style={{ marginBottom: 6 }}>
                        <span className={`pill ${r.status}`}>{r.status}</span>
                        <span className={`pill ${r.severity}`}>{r.severity}</span>
                        <span className="crumb">§ {r.rule_section_path}</span>
                      </span>
                      <span style={{ display: "block" }}>
                        {isOpen || r.rule_text.length <= 160
                          ? r.rule_text
                          : `${r.rule_text.slice(0, 160).trimEnd()}…`}
                      </span>
                      <span className="muted small" style={{ display: "block", marginTop: 6 }}>
                        {r.explanation}
                      </span>
                    </span>
                  </button>

                  {isOpen && (
                    <div className="body">
                      <div className="two-col">
                        <div>
                          <div className="split-label">Rule · {report.rules_title}</div>
                          <div className="evidence">
                            <div className="crumb" style={{ marginBottom: 6 }}>
                              § {r.rule_section_path}
                            </div>
                            <div className="small">{r.rule_text}</div>
                          </div>
                        </div>
                        <div>
                          <div className="split-label">
                            Evidence · {report.checked_title}
                          </div>
                          {(r.evidence_citations ?? []).length === 0 && (
                            <div className="evidence muted small">
                              No supporting excerpt was retrieved — that is why this rule is
                              <strong> unclear</strong> rather than a violation.
                            </div>
                          )}
                          {(r.evidence_citations ?? []).map((c, i) => (
                            <div className="evidence" key={c.unit_id + i}>
                              <div className="spread" style={{ alignItems: "flex-start" }}>
                                <div style={{ minWidth: 0 }}>
                                  <div className="crumb clamp-2">§ {c.section_path}</div>
                                  <div className="clamp-2" title={c.heading}
                                       style={{ fontWeight: 600, fontSize: 13.5 }}>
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
              Absence of evidence is reported as <strong>unclear</strong>, never as a
              violation. Assessment is advisory — a human reviews the report.
              {report.timing_ms?.total
                ? ` Completed in ${fmtMs(report.timing_ms.total)}.` : ""}
            </p>
          </section>
        </>
      )}

      {!report && !running && !error && (
        <section className="card">
          <Notice kind="info">
            Pick the checklist and the document to check, then run the validation.
          </Notice>
        </section>
      )}
    </>
  );
}
