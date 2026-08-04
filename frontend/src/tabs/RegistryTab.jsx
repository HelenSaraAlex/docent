import React, { useEffect, useRef, useState } from "react";
import { api } from "../api.js";
import { SKILL_TYPE_COLORS, fmtDate, fmtInt } from "../constants.js";
import { Notice, Skeleton, Spinner } from "../components/ui.jsx";
import Markdown from "../components/Markdown.jsx";

export default function RegistryTab({ highlight, clearHighlight }) {
  const [q, setQ] = useState("");
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const [selected, setSelected] = useState(null);      // metadata of the open card
  const [loaded, setLoaded] = useState(null);          // {skill_md, metadata}
  const [loadingSkill, setLoadingSkill] = useState(false);
  const [copied, setCopied] = useState(false);
  const highlightRef = useRef(null);

  // Debounced search: empty query lists everything, otherwise /registry/search.
  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    const t = setTimeout(async () => {
      try {
        const res = q.trim() ? await api.searchSkills(q.trim()) : await api.skills();
        if (!cancelled) { setItems(Array.isArray(res) ? res : []); setError(null); }
      } catch (e) {
        if (!cancelled) setError(e.message);
      } finally {
        if (!cancelled) setLoading(false);
      }
    }, 250);
    return () => { cancelled = true; clearTimeout(t); };
  }, [q]);

  // Scroll the freshly published skill into view when Tab 2 hands off.
  useEffect(() => {
    if (highlight && highlightRef.current) {
      highlightRef.current.scrollIntoView({ behavior: "smooth", block: "center" });
    }
  }, [highlight, items]);

  const openCard = async (meta) => {
    setSelected(meta);
    setLoaded(null);
    setCopied(false);
  };

  const load = async (domain) => {
    setLoadingSkill(true);
    try {
      setLoaded(await api.loadSkill(domain));
    } catch (e) {
      setError(e.message);
    } finally {
      setLoadingSkill(false);
    }
  };

  return (
    <>
      <section className="card">
        <div className="spread">
          <div>
            <h2>Skill registry</h2>
            <p className="hint" style={{ marginBottom: 0 }}>
              Two kinds of durable asset: <strong>knowledge</strong> skills compiled from
              documents, and <strong>capability</strong> skills that encode a workflow over
              the MCP tools.
            </p>
          </div>
          <div className="col" style={{ flex: "0 0 280px" }}>
            <label className="field" htmlFor="r-q">Search</label>
            <input id="r-q" type="text" value={q} placeholder="swift, payments, impact…"
                   onChange={(e) => { setQ(e.target.value); clearHighlight?.(); }} />
          </div>
        </div>

        {error && <div className="notice error" style={{ marginTop: 14 }}>{error}</div>}

        <div style={{ marginTop: 16 }}>
          {loading && !items.length ? (
            <div className="grid">
              {[0, 1, 2].map((i) => (
                <div key={i} className="skill-card is-skeleton"><Skeleton lines={4} /></div>
              ))}
            </div>
          ) : items.length === 0 ? (
            <Notice kind="info">
              {q.trim()
                ? `No skill matches "${q.trim()}".`
                : "The registry is empty — publish a skill from Tab 2."}
            </Notice>
          ) : (
            <div className="grid">
              {items.map((m) => {
                const isHi = highlight && (m.domain === highlight || m.name === highlight);
                const color = SKILL_TYPE_COLORS[m.type] ?? SKILL_TYPE_COLORS.knowledge;
                return (
                  <button
                    key={`${m.type}-${m.name}`}
                    ref={isHi ? highlightRef : null}
                    className={`skill-card${isHi ? " highlight" : ""}`}
                    onClick={() => openCard(m)}
                  >
                    <div className="spread">
                      <span className="name">{m.name}</span>
                      <span className="badge" style={{ color, background: `${color}1f` }}>
                        {m.type}
                      </span>
                    </div>
                    <div className="crumb">{m.domain}</div>
                    <div className="muted small">{m.description}</div>
                    <div className="chips">
                      {(m.tags ?? []).map((t) => <span key={t} className="chip">{t}</span>)}
                      {m.concept_count != null &&
                        <span className="chip">{fmtInt(m.concept_count)} concepts</span>}
                      {m.version != null && <span className="chip">v{m.version}</span>}
                      {m.score != null && <span className="chip">score {m.score}</span>}
                    </div>
                    <div className="spread">
                      <span className="faint small">{fmtDate(m.created_at)}</span>
                      {m.stale && (
                        <span className="badge" style={{ color: "var(--amber)",
                                                         background: "rgba(245,158,11,0.14)" }}>
                          source updated — regenerate
                        </span>
                      )}
                    </div>
                  </button>
                );
              })}
            </div>
          )}
        </div>
      </section>

      {selected && (
        <div className="drawer-scrim" onClick={() => setSelected(null)} role="presentation">
          <aside className="drawer" onClick={(e) => e.stopPropagation()}
                 aria-label={`Skill ${selected.name}`}>
            <div className="spread" style={{ marginBottom: 14 }}>
              <h2>{selected.name}</h2>
              <button className="ghost small" onClick={() => setSelected(null)}
                      aria-label="Close skill details">Close</button>
            </div>

            <div className="chips" style={{ marginBottom: 14 }}>
              <span className="chip">{selected.type}</span>
              <span className="chip">{selected.domain}</span>
              <span className="chip">v{selected.version}</span>
              {selected.concept_count != null &&
                <span className="chip">{fmtInt(selected.concept_count)} concepts</span>}
              {selected.stale && <span className="chip warn">stale</span>}
            </div>

            <p className="muted small">{selected.description}</p>

            <div className="split-label" style={{ marginTop: 16 }}>metadata.json</div>
            <pre className="raw" style={{ maxHeight: 240 }}>
              {JSON.stringify(selected, null, 2)}
            </pre>

            <div className="row" style={{ marginTop: 16 }}>
              <button onClick={() => load(selected.domain)} disabled={loadingSkill}>
                {loadingSkill ? "Loading…" : "Load skill"}
              </button>
              {loaded?.skill_md && (
                <button
                  className="ghost"
                  onClick={() => {
                    navigator.clipboard?.writeText(loaded.skill_md);
                    setCopied(true);
                    setTimeout(() => setCopied(false), 1600);
                  }}
                >
                  {copied ? "Copied ✓" : "Copy SKILL.md"}
                </button>
              )}
            </div>

            {loadingSkill && <div style={{ marginTop: 14 }}><Spinner>fetching SKILL.md…</Spinner></div>}

            {loaded?.skill_md && (
              <div style={{ marginTop: 16 }}>
                <div className="split-label">SKILL.md</div>
                <Markdown source={loaded.skill_md} />
              </div>
            )}
          </aside>
        </div>
      )}
    </>
  );
}
