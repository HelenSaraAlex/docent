import React, { useEffect, useMemo, useState } from "react";
import { api } from "../api.js";
import { fmtInt, slugify } from "../constants.js";
import {
  DocumentPicker, Notice, Skeleton, Spinner, TokenChip, Toast,
} from "../components/ui.jsx";
import Markdown from "../components/Markdown.jsx";

export default function SkillTab({
  documents, docsLoading, activeDocumentId, setActiveDocumentId, onPublished,
}) {
  const activeDoc = useMemo(
    () => documents.find((d) => d.document_id === activeDocumentId) ?? null,
    [documents, activeDocumentId],
  );

  const [domain, setDomain] = useState("");
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [tags, setTags] = useState("");
  const [view, setView] = useState("rendered");

  const [generating, setGenerating] = useState(false);
  const [publishing, setPublishing] = useState(false);
  const [gen, setGen] = useState(null);
  const [error, setError] = useState(null);
  const [published, setPublished] = useState(null);

  // Follow the shared document selection: the domain and skill name default from
  // whatever document is active, so the Tab 1 -> Tab 2 hand-off lands ready to click.
  useEffect(() => {
    if (!activeDoc) return;
    const d = activeDoc.domain && activeDoc.domain !== "general"
      ? activeDoc.domain
      : slugify(activeDoc.title || activeDoc.filename);
    setDomain(d);
    setName(d);
    setDescription((cur) => cur || `Knowledge compiled from "${activeDoc.title}".`);
    setGen(null);
    setPublished(null);
    setError(null);
  }, [activeDoc]);

  const generate = async () => {
    if (!activeDocumentId || !domain.trim() || generating) return;
    setGenerating(true);
    setError(null);
    setGen(null);
    setPublished(null);
    try {
      setGen(await api.genSkill({ document_id: activeDocumentId, domain: domain.trim() }));
    } catch (e) {
      setError(e.message);
    } finally {
      setGenerating(false);
    }
  };

  const publish = async () => {
    if (!gen?.skill_md || publishing) return;
    setPublishing(true);
    setError(null);
    try {
      // contract §8.4 metadata precedence: the client supplies ONLY name,
      // description, tags (+ concept_count, passed straight back from generate).
      // The service always overwrites type, domain, source_document,
      // source_checksum, created_at and version — do not send those from here.
      const res = await api.publishSkill({
        document_id: activeDocumentId,
        domain: domain.trim(),
        skill_md: gen.skill_md,
        metadata: {
          name: (name || domain).trim(),
          description: description.trim(),
          tags: tags.split(",").map((t) => t.trim()).filter(Boolean),
          concept_count: gen.stats?.concept_count ?? 0,
        },
      });
      setPublished(res);
    } catch (e) {
      setError(e.message);
    } finally {
      setPublishing(false);
    }
  };

  const stats = gen?.stats ?? null;
  const busyCopy = activeDoc
    ? `Distilling ${fmtInt(activeDoc.unit_count)} units across `
      + `${fmtInt(activeDoc.section_count)} sections…`
    : "Distilling the document…";

  return (
    <>
      <section className="card">
        <h2>Compile a document into a skill</h2>
        <p className="hint">
          Map–reduce over the section tree, then one SKILL.md a Claude agent can load.
          Generation takes 20–40 seconds.
        </p>

        <div className="row">
          {docsLoading && !documents.length
            ? <div className="grow"><Skeleton lines={1} /></div>
            : (
              <DocumentPicker
                id="s-doc" label="Source document" documents={documents}
                value={activeDocumentId} onChange={setActiveDocumentId}
              />
            )}
          <div className="col" style={{ flex: "0 0 200px" }}>
            <label className="field" htmlFor="s-domain">Domain</label>
            <input id="s-domain" type="text" value={domain}
                   onChange={(e) => setDomain(e.target.value)} placeholder="swift-mt103" />
          </div>
          <button onClick={generate}
                  disabled={generating || !activeDocumentId || !domain.trim()}>
            {generating ? "Generating…" : "Generate"}
          </button>
        </div>

        <div className="row" style={{ marginTop: 12 }}>
          <div className="col" style={{ flex: "0 0 200px" }}>
            <label className="field" htmlFor="s-name">Skill name</label>
            <input id="s-name" type="text" value={name}
                   onChange={(e) => setName(e.target.value)} />
          </div>
          <div className="col grow">
            <label className="field" htmlFor="s-desc">
              Description (when should an agent load this?)
            </label>
            <input id="s-desc" type="text" value={description}
                   onChange={(e) => setDescription(e.target.value)} />
          </div>
          <div className="col" style={{ flex: "0 0 220px" }}>
            <label className="field" htmlFor="s-tags">Tags (comma separated)</label>
            <input id="s-tags" type="text" value={tags} placeholder="swift, payments"
                   onChange={(e) => setTags(e.target.value)} />
          </div>
        </div>

        {!activeDocumentId && (
          <div style={{ marginTop: 14 }}>
            <Notice kind="info">Select a document to compile.</Notice>
          </div>
        )}
        {error && <div className="notice error" style={{ marginTop: 14 }}>{error}</div>}
      </section>

      {generating && (
        <section className="card">
          <Spinner>{busyCopy}</Spinner>
          <div style={{ marginTop: 14 }}><Skeleton lines={6} /></div>
        </section>
      )}

      {/* skill_service.generate returns stats.notes for degraded conditions — e.g.
          "skill assembled deterministically (no LLM reduce)" when the reduce call
          failed and the fallback assembled the skill from the digests. Same
          convention as §8.3's notes, so it gets the same amber banner. Silently
          dropping it would let a degraded skill look like a clean one on stage. */}
      {gen?.stats?.notes?.length > 0 && !generating && (
        <div className="notice amber" style={{ marginTop: 18 }}>
          {gen.stats.notes.map((n, i) => <div key={i}>{n}</div>)}
        </div>
      )}

      {gen && !generating && (
        <section className="card">
          <div className="spread" style={{ marginBottom: 12 }}>
            <div>
              <h2>SKILL.md</h2>
              <div className="chips" style={{ marginTop: 8 }}>
                <span className="chip">domain: {gen.domain}</span>
                {stats?.unit_count != null &&
                  <span className="chip">{fmtInt(stats.unit_count)} units</span>}
                {stats?.section_count != null &&
                  <span className="chip">{fmtInt(stats.section_count)} sections</span>}
                {stats?.concept_count != null &&
                  <span className="chip">{fmtInt(stats.concept_count)} concepts</span>}
                <TokenChip usage={stats?.token_usage} />
              </div>
            </div>
            <div className="row" style={{ alignItems: "center" }}>
              <div className="toggle-group" role="group" aria-label="Preview mode">
                <button aria-pressed={view === "rendered"} onClick={() => setView("rendered")}>
                  Rendered
                </button>
                <button aria-pressed={view === "raw"} onClick={() => setView("raw")}>
                  Raw
                </button>
              </div>
              <button className="ghost"
                      onClick={() => navigator.clipboard?.writeText(gen.skill_md)}>
                Copy
              </button>
              <button onClick={publish} disabled={publishing}>
                {publishing ? "Publishing…" : "Publish to registry"}
              </button>
            </div>
          </div>

          {view === "raw"
            ? <pre className="raw">{gen.skill_md}</pre>
            : <Markdown source={gen.skill_md} />}
        </section>
      )}

      {published && (
        <Toast onClose={() => setPublished(null)}>
          Published to <span className="mono">{published.path}</span>
          {" · "}
          <button className="ghost small"
                  onClick={() => { onPublished(published.metadata?.domain ?? domain);
                                   setPublished(null); }}>
            View in registry
          </button>
        </Toast>
      )}
    </>
  );
}
