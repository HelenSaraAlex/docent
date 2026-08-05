import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, MOCK, resetMockIngest } from "../api.js";
import {
  CONTENT_TYPES, NOT_FOUND, TYPE_COLORS, fmtInt, slugify,
} from "../constants.js";
import {
  DegradedChip, DocumentPicker, Dot, Notice, Score, Skeleton, Spinner, TimingChip,
  TokenChip, TypeBadge,
} from "../components/ui.jsx";
import IngestStepper from "../components/IngestStepper.jsx";
import { inline } from "../components/Markdown.jsx";

const POLL_MS = 800;

export default function QueryTab({
  documents, docsLoading, refreshDocuments, activeDocumentId, setActiveDocumentId,
  onGenerateSkill,
}) {
  // --- upload + ingest ---------------------------------------------------- //
  const [domain, setDomain] = useState("");
  const [dragOver, setDragOver] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [ingestId, setIngestId] = useState(null);
  const [ingestName, setIngestName] = useState("");
  const [status, setStatus] = useState(null);
  const [uploadError, setUploadError] = useState(null);
  const fileRef = useRef(null);

  // --- query -------------------------------------------------------------- //
  const [question, setQuestion] = useState("");
  const [topK, setTopK] = useState(5);
  const [types, setTypes] = useState([]);
  const [asking, setAsking] = useState(false);
  const [result, setResult] = useState(null);
  const [queryError, setQueryError] = useState(null);
  const [flashId, setFlashId] = useState(null);
  const cardRefs = useRef({});

  const activeDoc = documents.find((d) => d.document_id === activeDocumentId) ?? null;

  // Poll the status file until the ingest finishes. The cleanup is not optional —
  // a leaked poller hammering the API during a live demo is a genuinely bad time.
  useEffect(() => {
    if (!ingestId) return undefined;
    let cancelled = false;
    let timer = null;

    const tick = async () => {
      try {
        const s = await api.status(ingestId);
        if (cancelled) return;
        setStatus(s);
        if (s.stage === "done") {
          refreshDocuments({ select: ingestId });
          return;                                   // stop polling
        }
        if (s.stage === "error") return;            // stop polling
      } catch (e) {
        if (cancelled) return;
        setStatus({ document_id: ingestId, stage: "error", progress: 0, error: e.message });
        return;
      }
      timer = setTimeout(tick, POLL_MS);
    };
    tick();

    return () => { cancelled = true; if (timer) clearTimeout(timer); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ingestId]);

  const startIngest = useCallback(async (documentId, chosenDomain) => {
    resetMockIngest();                       // no-op in live mode
    setStatus({ document_id: documentId, stage: "queued", progress: 0, error: null });
    setIngestId(null);                       // force the effect to re-run on a retry
    await api.ingest(documentId, chosenDomain || "general", []);
    setIngestId(documentId);
  }, []);

  const handleFile = useCallback(async (file) => {
    if (!file) return;
    if (!/\.(pdf|md|markdown)$/i.test(file.name)) {
      setUploadError("Only PDF and Markdown are supported.");
      return;
    }
    setUploadError(null);
    setUploading(true);
    setResult(null);
    setIngestName(file.name);
    const chosenDomain = domain || slugify(file.name);
    setDomain(chosenDomain);
    try {
      const up = await api.upload(file);
      setActiveDocumentId(up.document_id);
      if (up.already_ingested) {
        setStatus({ document_id: up.document_id, stage: "done", progress: 1, error: null });
        refreshDocuments({ select: up.document_id });
      } else {
        await startIngest(up.document_id, chosenDomain);
      }
    } catch (e) {
      setUploadError(e.message);
    } finally {
      setUploading(false);
      if (fileRef.current) fileRef.current.value = "";
    }
  }, [domain, refreshDocuments, setActiveDocumentId, startIngest]);

  const ask = useCallback(async () => {
    const q = question.trim();
    if (q.length < 3 || asking) return;
    setAsking(true);
    setQueryError(null);
    setResult(null);
    try {
      // contract §8: filters is NESTED — {filters: {content_type: [...]}}.
      const body = {
        question: q,
        document_id: activeDocumentId || null,
        filters: types.length ? { content_type: types } : null,
        top_k: Number(topK) || 5,
      };
      setResult(await api.query(body));
    } catch (e) {
      setQueryError(e.message);
    } finally {
      setAsking(false);
    }
  }, [question, asking, activeDocumentId, types, topK]);

  const onKeyDown = (e) => {
    if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) { e.preventDefault(); ask(); }
  };

  const citedIds = useMemo(
    () => new Set((result?.citations ?? []).map((c) => c.unit_id)),
    [result],
  );

  const jumpTo = (unitId) => {
    const el = cardRefs.current[unitId];
    if (!el) return;
    el.scrollIntoView({ behavior: "smooth", block: "center" });
    setFlashId(unitId);
    setTimeout(() => setFlashId((cur) => (cur === unitId ? null : cur)), 1200);
  };

  const refused = result?.answer?.trim() === NOT_FOUND;

  return (
    <>
      {/* ---------------------------------------------------- 1. document ---- */}
      <section className="card">
        <h2>Document</h2>
        <p className="hint">
          Pick an ingested document, or upload a new PDF / Markdown file to compile it.
        </p>

        <div className="row">
          {docsLoading && !documents.length
            ? <div className="grow"><Skeleton lines={1} /></div>
            : (
              <DocumentPicker
                id="q-doc"
                label="Ingested documents"
                documents={documents}
                value={activeDocumentId}
                onChange={setActiveDocumentId}
                allowEmpty
                emptyLabel="— all documents —"
              />
            )}
          <div className="col" style={{ flex: "0 0 220px" }}>
            <label className="field" htmlFor="q-domain">Domain</label>
            <input
              id="q-domain" type="text" value={domain} placeholder="e.g. swift-mt103"
              onChange={(e) => setDomain(e.target.value)}
            />
          </div>
          <button
            className="ghost"
            onClick={() => refreshDocuments()}
            disabled={docsLoading}
            aria-label="Refresh document list"
          >
            Refresh
          </button>
        </div>

        {activeDoc && (
          <div className="chips" style={{ marginTop: 12 }}>
            <span className="chip">{activeDoc.source_format?.toUpperCase() || "—"}</span>
            <span className="chip">{fmtInt(activeDoc.unit_count)} units</span>
            <span className="chip">{fmtInt(activeDoc.section_count)} sections</span>
            {Object.entries(activeDoc.type_counts ?? {})
              .sort((a, b) => b[1] - a[1])
              .map(([t, n]) => (
                <span key={t} className="chip" style={{ color: TYPE_COLORS[t] ?? undefined }}>
                  <Dot color={TYPE_COLORS[t] ?? TYPE_COLORS.Overview} />{t} {n}
                </span>
              ))}
            <button
              className="chip"
              onClick={() => onGenerateSkill(activeDoc.document_id)}
              title="Compile this document into a SKILL.md"
            >
              Generate a skill from this document →
            </button>
          </div>
        )}

        <div
          className={`dropzone${dragOver ? " over" : ""}`}
          style={{ marginTop: 14 }}
          onDragOver={(e) => { e.preventDefault(); setDragOver(true); }}
          onDragLeave={() => setDragOver(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDragOver(false);
            handleFile(e.dataTransfer.files?.[0]);
          }}
        >
          <div style={{ marginBottom: 8 }}>
            Drop a <strong>.pdf</strong> or <strong>.md</strong> file here
          </div>
          <input
            ref={fileRef} type="file" accept=".pdf,.md,.markdown"
            aria-label="Choose a document to upload"
            onChange={(e) => handleFile(e.target.files?.[0])}
            disabled={uploading}
            style={{ width: "auto" }}
          />
          {uploading && <div style={{ marginTop: 10 }}><Spinner>uploading…</Spinner></div>}
          {MOCK && (
            <div className="faint small" style={{ marginTop: 8 }}>
              mock mode: the upload is simulated and the stepper replays a canned status.
            </div>
          )}
        </div>

        {uploadError && (
          <div className="notice error" style={{ marginTop: 12 }}>{uploadError}</div>
        )}
      </section>

      {/* ------------------------------------------------------ 2. ingest ---- */}
      {status && (
        <section className="card">
          <h2>Ingestion</h2>
          <p className="hint">
            The expensive semantic work happens once, here — not on every question.
          </p>
          <IngestStepper
            status={status}
            filename={ingestName}
            onRetry={() => startIngest(status.document_id, domain)}
          />
        </section>
      )}

      {/* -------------------------------------------------------- 3. ask ---- */}
      <section className="card">
        <h2>Ask</h2>
        <p className="hint">
          Answers are generated from retrieved units only — Cmd/Ctrl + Enter to submit.
        </p>

        <textarea
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          onKeyDown={onKeyDown}
          placeholder="What are the validation rules for field 32A?"
          aria-label="Question"
        />

        <div className="row" style={{ marginTop: 12 }}>
          <div className="col" style={{ flex: "0 0 110px" }}>
            <label className="field" htmlFor="q-topk">top_k</label>
            <input
              id="q-topk" type="number" min={1} max={20} value={topK}
              onChange={(e) => setTopK(e.target.value)}
            />
          </div>
          <div className="col grow">
            <label className="field">Filter by content type</label>
            <div className="chips">
              {CONTENT_TYPES.map((t) => {
                const on = types.includes(t);
                return (
                  <button
                    key={t}
                    className="chip"
                    aria-pressed={on}
                    style={on ? { color: TYPE_COLORS[t], borderColor: TYPE_COLORS[t],
                                  background: `${TYPE_COLORS[t]}1f` } : undefined}
                    onClick={() => setTypes((cur) =>
                      cur.includes(t) ? cur.filter((x) => x !== t) : [...cur, t])}
                  >
                    <Dot color={TYPE_COLORS[t]} />{t}
                  </button>
                );
              })}
              {types.length > 0 && (
                <button className="chip" onClick={() => setTypes([])}>clear</button>
              )}
            </div>
          </div>
          <button onClick={ask} disabled={asking || question.trim().length < 3}>
            {asking ? "Asking…" : "Ask"}
          </button>
        </div>
      </section>

      {/* ----------------------------------------------------- 4. answer ---- */}
      {asking && (
        <section className="card">
          <Spinner>retrieving, reranking and generating…</Spinner>
          <div style={{ marginTop: 14 }}><Skeleton lines={4} /></div>
        </section>
      )}

      {queryError && !asking && (
        <section className="card">
          <div className="notice error">{queryError}</div>
        </section>
      )}

      {result && !asking && (
        <div className="two-col" style={{ marginTop: 18 }}>
          <section className="card" style={{ marginTop: 0 }}>
            <h2>Answer</h2>
            {refused ? (
              <div style={{ marginTop: 10 }}>
                <Notice kind="info">
                  <strong>{NOT_FOUND}</strong>
                  <div className="small" style={{ marginTop: 6 }}>
                    No supporting content was found in this document, so nothing was invented.
                    That refusal is the feature — it is what makes every other citation credible.
                  </div>
                </Notice>
              </div>
            ) : (
              <p className="answer">
                <AnswerText text={result.answer} citations={result.citations} onJump={jumpTo} />
              </p>
            )}

            <div className="chips" style={{ marginTop: 16 }}>
              <TokenChip usage={result.token_usage} />
              <TimingChip timing={result.timing_ms} />
              <DegradedChip timing={result.timing_ms} />
              {types.length > 0 && (
                <span className="chip" title="filters.content_type sent with this query">
                  filtered: {types.join(", ")}
                </span>
              )}
            </div>

            {!refused && result.citations?.length > 0 && (
              <div style={{ marginTop: 16 }}>
                <div className="split-label">Citations</div>
                {result.citations.map((c, i) => (
                  <button
                    key={c.unit_id + i}
                    className="chip"
                    style={{ marginRight: 6, marginBottom: 6 }}
                    onClick={() => jumpTo(c.unit_id)}
                    title={c.snippet}
                  >
                    <Dot color={TYPE_COLORS[c.content_type] ?? TYPE_COLORS.Overview} />
                    [{i + 1}] {c.section_path || c.heading}
                  </button>
                ))}
              </div>
            )}
          </section>

          <section className="card" style={{ marginTop: 0 }}>
            <div className="spread">
              <h2>Retrieved sections</h2>
              <span className="faint small">{result.retrieved_sections?.length ?? 0} units</span>
            </div>
            <p className="hint">Every unit the answer was allowed to see. Show your work.</p>

            {(result.retrieved_sections ?? []).length === 0 && (
              <Notice kind="info">Nothing was retrieved for this question.</Notice>
            )}

            {(result.retrieved_sections ?? []).map((u) => (
              <article
                key={u.unit_id}
                ref={(el) => { cardRefs.current[u.unit_id] = el; }}
                className={`unit-card${citedIds.has(u.unit_id) ? " cited" : ""}`
                           + (flashId === u.unit_id ? " flash" : "")}
              >
                <div className="spread" style={{ alignItems: "flex-start" }}>
                  <div style={{ minWidth: 0 }}>
                    <TypeBadge type={u.content_type} />
                    <div className="crumb clamp-2" style={{ marginTop: 6 }}>
                      § {u.section_path}{u.page ? ` · p.${u.page}` : ""}
                    </div>
                    <div className="clamp-2" title={u.heading}
                         style={{ fontWeight: 600, fontSize: 14, marginTop: 2 }}>
                      {u.heading}
                    </div>
                  </div>
                  <Score score={u.score} />
                </div>

                {u.summary && (
                  <p className="muted small" style={{ margin: "8px 0 0", fontStyle: "italic" }}>
                    {u.summary}
                  </p>
                )}

                <details>
                  <summary>Verbatim source text</summary>
                  <pre className="verbatim">{u.content}</pre>
                </details>
              </article>
            ))}
          </section>
        </div>
      )}

      {!result && !asking && !queryError && (
        <section className="card">
          <Notice kind="info">
            {activeDocumentId
              ? "Ask a question to see a grounded, cited answer."
              : "Select or upload a document first — then ask a question."}
          </Notice>
        </section>
      )}
    </>
  );
}

/**
 * Turn `[n]` markers in the answer into clickable superscripts that scroll to and
 * flash the matching retrieved section. Twenty lines, and the most persuasive
 * thing in the UI: it proves the citation is a pointer, not decoration.
 */
function AnswerText({ text, citations = [], onJump }) {
  const parts = [];
  const re = /\[(\d+)\]/g;
  let last = 0;
  let m;
  let k = 0;
  while ((m = re.exec(text)) !== null) {
    if (m.index > last) parts.push(...inline(text.slice(last, m.index), `a-${k}`));
    const n = Number(m[1]);
    const cite = citations[n - 1];
    parts.push(
      cite ? (
        <button
          key={`c-${k++}`}
          className="cite-marker"
          onClick={() => onJump(cite.unit_id)}
          title={`§ ${cite.section_path} — ${cite.heading}`}
          aria-label={`Jump to citation ${n}: ${cite.section_path}`}
        >
          {n}
        </button>
      ) : (
        <span key={`c-${k++}`} className="cite-marker" title="no matching citation">{n}</span>
      ),
    );
    last = m.index + m[0].length;
  }
  if (last < text.length) parts.push(...inline(text.slice(last), `a-end`));
  return <>{parts.map((p, i) => <React.Fragment key={i}>{p}</React.Fragment>)}</>;
}
