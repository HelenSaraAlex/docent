import React, { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api.js";
import { AUDIENCE_COLORS, AUDIENCES, SKILL_TYPE_COLORS, fmtDate, fmtInt } from "../constants.js";
import { Notice, Skeleton, Spinner } from "../components/ui.jsx";
import SkillEditor from "../components/SkillEditor.jsx";
import Markdown from "../components/Markdown.jsx";

export default function RegistryTab({ highlight, clearHighlight }) {
  const [q, setQ] = useState("");
  const [role, setRole] = useState("all");             // phase 2: audience scoping
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [reloadKey, setReloadKey] = useState(0);       // bumped after every write

  const [selected, setSelected] = useState(null);      // metadata of the open card
  const [loaded, setLoaded] = useState(null);          // {skill_md, metadata}
  const [loadingSkill, setLoadingSkill] = useState(false);
  const [copied, setCopied] = useState(false);
  const [editing, setEditing] = useState(null);        // {mode, initial, skillMd} | null
  const [toast, setToast] = useState(null);
  const highlightRef = useRef(null);

  const audienceParam = role === "all" ? undefined : role;

  // Debounced search: empty query lists everything, otherwise /registry/search. Both
  // paths carry the audience filter so the role selector means the same thing either way.
  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    const t = setTimeout(async () => {
      try {
        const res = q.trim()
          ? await api.searchSkills(q.trim(), audienceParam)
          : await api.skills(audienceParam ? { audience: audienceParam } : undefined);
        if (!cancelled) { setItems(Array.isArray(res) ? res : []); setError(null); }
      } catch (e) {
        if (!cancelled) setError(e.message);
      } finally {
        if (!cancelled) setLoading(false);
      }
    }, 250);
    return () => { cancelled = true; clearTimeout(t); };
  }, [q, audienceParam, reloadKey]);

  // Scroll the freshly published skill into view when Tab 2 hands off.
  useEffect(() => {
    if (highlight && highlightRef.current) {
      highlightRef.current.scrollIntoView({ behavior: "smooth", block: "center" });
    }
  }, [highlight, items]);

  const flash = useCallback((msg) => {
    setToast(msg);
    setTimeout(() => setToast(null), 2600);
  }, []);

  const openCard = async (meta) => {
    setSelected(meta);
    setLoaded(null);
    setCopied(false);
  };

  const load = async (domain) => {
    setLoadingSkill(true);
    try {
      const res = await api.loadSkill(domain);
      setLoaded(res);
      return res;
    } catch (e) {
      setError(e.message);
      return null;
    } finally {
      setLoadingSkill(false);
    }
  };

  // Editing a capability skill needs its markdown, which the grid doesn't carry.
  const openEditor = async (meta, opts = {}) => {
    // Deleting needs no markdown, so don't make the drawer wait on a SKILL.md fetch —
    // that pause is visible on stage.
    const cached = loaded?.metadata?.domain === meta.domain ? loaded : null;
    if (opts.focusDelete) {
      setEditing({ mode: "edit", initial: meta, skillMd: cached?.skill_md ?? "",
                   armDelete: true });
      if (!cached) {
        // Fetch the markdown anyway, without blocking the drawer: if the user changes
        // their mind and edits instead of deleting, the textarea must not be empty.
        load(meta.domain).then((entry) => setEditing((cur) => (
          cur && cur.initial?.domain === meta.domain
            ? { ...cur, skillMd: entry?.skill_md ?? "" }
            : cur
        ))).catch(() => {});
      }
      return;
    }
    const entry = cached ?? await load(meta.domain);
    setEditing({ mode: "edit", initial: meta, skillMd: entry?.skill_md ?? "",
                 armDelete: false });
  };

  const afterWrite = (res, message) => {
    setEditing(null);
    setLoaded(null);
    setSelected(res?.metadata ?? null);      // keep the drawer on the affected skill
    setReloadKey((n) => n + 1);
    flash(message);
  };

  const afterDelete = (domain) => {
    setEditing(null);
    setSelected(null);
    setLoaded(null);
    setReloadKey((n) => n + 1);
    flash(`Deleted ${domain}.`);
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
              the MCP tools. Both are editable here, and both are exposed to Claude Desktop
              as tools scoped to the connecting team.
            </p>
          </div>
          <div className="col" style={{ flex: "0 0 280px" }}>
            <label className="field" htmlFor="r-q">Search</label>
            <input id="r-q" type="text" value={q} placeholder="swift, payments, impact…"
                   onChange={(e) => { setQ(e.target.value); clearHighlight?.(); }} />
          </div>
        </div>

        <div className="spread" style={{ marginTop: 14, alignItems: "flex-end" }}>
          <div className="col">
            <span className="field">Viewing as</span>
            <div className="chips">
              {AUDIENCES.map((a) => {
                const on = role === a;
                const color = AUDIENCE_COLORS[a];
                return (
                  <button key={a} type="button" className="chip" aria-pressed={on}
                          onClick={() => setRole(a)}
                          style={on
                            ? { color, background: `${color}22`, borderColor: `${color}66` }
                            : { opacity: 0.55 }}>
                    {a === "all" ? "everyone" : a}
                  </button>
                );
              })}
            </div>
          </div>
          <button onClick={() => setEditing({ mode: "create", initial: null, skillMd: "" })}>
            + New capability skill
          </button>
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
                ? `No skill matches "${q.trim()}"${role === "all" ? "" : ` for ${role}`}.`
                : role === "all"
                  ? "The registry is empty — publish a skill from Tab 2, or author a capability skill here."
                  : `No skill is scoped to ${role} yet.`}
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
                      {(m.audience ?? ["all"]).map((a) => {
                        const c = AUDIENCE_COLORS[a] ?? AUDIENCE_COLORS.all;
                        return (
                          <span key={a} className="chip"
                                style={{ color: c, background: `${c}1a`, borderColor: `${c}44` }}>
                            {a}
                          </span>
                        );
                      })}
                      {(m.tags ?? []).map((t) => <span key={t} className="chip">{t}</span>)}
                      {m.concept_count != null &&
                        <span className="chip">{fmtInt(m.concept_count)} concepts</span>}
                      {m.version != null && <span className="chip">v{m.version}</span>}
                      {m.score != null && <span className="chip">score {m.score}</span>}
                    </div>
                    <div className="spread">
                      <span className="faint small">{fmtDate(m.updated_at || m.created_at)}</span>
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

      {selected && !editing && (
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
              {(selected.audience ?? ["all"]).map((a) => {
                const c = AUDIENCE_COLORS[a] ?? AUDIENCE_COLORS.all;
                return <span key={a} className="chip"
                             style={{ color: c, background: `${c}1a` }}>{a}</span>;
              })}
              {selected.concept_count != null &&
                <span className="chip">{fmtInt(selected.concept_count)} concepts</span>}
              {selected.stale && <span className="chip warn">stale</span>}
            </div>

            <p className="muted small">{selected.description}</p>

            {(selected.requires_tools?.length > 0) && (
              <>
                <div className="split-label" style={{ marginTop: 14 }}>composes these tools</div>
                <div className="chips">
                  {selected.requires_tools.map((t) => (
                    <span key={t} className="chip mono">{t}</span>
                  ))}
                </div>
              </>
            )}

            <div className="split-label" style={{ marginTop: 16 }}>metadata.json</div>
            <pre className="raw" style={{ maxHeight: 240 }}>
              {JSON.stringify(selected, null, 2)}
            </pre>

            <div className="row" style={{ marginTop: 16 }}>
              <button onClick={() => load(selected.domain)} disabled={loadingSkill}>
                {loadingSkill ? "Loading…" : "Load skill"}
              </button>
              <button className="ghost" onClick={() => openEditor(selected)}>
                {selected.type === "capability" ? "Edit" : "Edit metadata"}
              </button>
              {/* Contract-side ask: Edit (capability) AND Delete (both types) reachable
                  from the detail drawer. Delete opens the same editor drawer, where the
                  two-step inline confirm lives — never window.confirm, which blocks the
                  tab and reads as a crash on stage. */}
              <button className="ghost" style={{ color: "var(--red)", borderColor: "var(--red)" }}
                      onClick={() => openEditor(selected, { focusDelete: true })}>
                Delete…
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

            <p className="faint small" style={{ marginTop: 10 }}>
              Available in Claude Desktop as{" "}
              <span className="mono">skill_{String(selected.domain ?? "").replace(/-/g, "_")}</span>
              {" "}for profiles scoped to {(selected.audience ?? ["all"]).join(", ")}.
            </p>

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

      {editing && (
        <SkillEditor
          mode={editing.mode}
          initial={editing.initial}
          skillMd={editing.skillMd}
          armDelete={editing.armDelete}
          onClose={() => setEditing(null)}
          onSaved={(res) => afterWrite(
            res,
            editing.mode === "create"
              ? `Created ${res?.metadata?.name ?? "skill"}.`
              : `Saved ${res?.metadata?.name ?? "skill"} — now v${res?.metadata?.version}.`,
          )}
          onDeleted={afterDelete}
        />
      )}

      {toast && <div className="toast" role="status"><span>{toast}</span></div>}
    </>
  );
}
