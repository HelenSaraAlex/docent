import React, { useEffect, useMemo, useState } from "react";
import { api } from "../api.js";
import { AUDIENCES, AUDIENCE_COLORS, slugify } from "../constants.js";
import { Notice, Spinner } from "./ui.jsx";

/**
 * Create / edit a registry skill — owner: Member A (11_MEM_A.MD P2).
 *
 * A drawer, not a page: authoring a capability skill is a side task next to browsing the
 * registry, and a full-page form would lose the grid behind it.
 *
 * Two rules the server enforces and this form mirrors, so the user never discovers them
 * as a 400:
 *  - `domain` is the skill's identity, so it is fixed once created.
 *  - a KNOWLEDGE skill's markdown is generated and read-only here. Metadata is editable;
 *    the body is regenerated from its source document on Tab 2. Hand-editing it is how a
 *    skill silently stops matching the document it claims to describe.
 */
export default function SkillEditor({ mode = "create", initial = null, skillMd = "",
                                      armDelete = false, onSaved, onDeleted, onClose }) {
  const isEdit = mode === "edit";
  const type = initial?.type ?? "capability";
  const isKnowledge = type === "knowledge";

  const [domain, setDomain] = useState(initial?.domain ?? "");
  const [name, setName] = useState(initial?.name ?? "");
  const [description, setDescription] = useState(initial?.description ?? "");
  const [tags, setTags] = useState((initial?.tags ?? []).join(", "));
  const [audience, setAudience] = useState(initial?.audience ?? ["all"]);
  const [requiresTools, setRequiresTools] = useState((initial?.requires_tools ?? []).join(", "));
  const [operatesOn, setOperatesOn] = useState((initial?.operates_on ?? []).join(", "));
  const [md, setMd] = useState(skillMd ?? "");

  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(null);
  // Arrived via the drawer's "Delete…" button: that click IS step one of the two-step
  // confirm, so the next click is "Confirm delete" rather than a third one.
  const [confirmDelete, setConfirmDelete] = useState(Boolean(armDelete));
  const [deleting, setDeleting] = useState(false);

  useEffect(() => { setMd(skillMd ?? ""); }, [skillMd]);
  // The drawer can already be mounted when "Delete…" is clicked, and a useState
  // initializer only runs on mount — without this the arm silently does nothing and the
  // user needs a third click.
  useEffect(() => { if (armDelete) setConfirmDelete(true); }, [armDelete, initial?.domain]);

  const slug = useMemo(() => slugify(domain), [domain]);
  const canSave = isEdit
    ? true
    : Boolean(slug && name.trim() && md.trim());

  // "all" wins alone — same rule as skill_service.normalise_audience, so the form can
  // never submit a combination the service would silently rewrite.
  const toggleAudience = (value) => {
    setAudience((current) => {
      if (value === "all") return ["all"];
      const next = current.filter((a) => a !== "all");
      return next.includes(value)
        ? (next.filter((a) => a !== value).length ? next.filter((a) => a !== value) : ["all"])
        : [...next, value];
    });
  };

  const listOf = (s) => s.split(",").map((t) => t.trim()).filter(Boolean);

  const save = async () => {
    if (!canSave || saving) return;
    setSaving(true);
    setError(null);
    try {
      const body = {
        name: name.trim() || slug,
        description: description.trim(),
        tags: listOf(tags),
        audience,
      };
      if (!isKnowledge) {
        body.skill_md = md;
        body.requires_tools = listOf(requiresTools);
        body.operates_on = listOf(operatesOn);
      }
      const res = isEdit
        ? await api.updateSkill(initial.domain, body)
        : await api.createSkill({ ...body, domain: slug, type: "capability" });
      onSaved?.(res);
    } catch (e) {
      setError(e.message);
    } finally {
      setSaving(false);
    }
  };

  const remove = async () => {
    if (!confirmDelete) { setConfirmDelete(true); return; }
    setDeleting(true);
    setError(null);
    try {
      await api.deleteSkill(initial.domain);
      onDeleted?.(initial.domain);
    } catch (e) {
      setError(e.message);
      setConfirmDelete(false);
    } finally {
      setDeleting(false);
    }
  };

  return (
    <div className="drawer-scrim" onClick={onClose} role="presentation">
      <aside className="drawer" onClick={(e) => e.stopPropagation()}
             aria-label={isEdit ? `Edit skill ${initial?.name}` : "New capability skill"}>
        <div className="spread" style={{ marginBottom: 14 }}>
          <h2>{isEdit ? `Edit ${initial?.name}` : "New capability skill"}</h2>
          <button className="ghost small" onClick={onClose} aria-label="Close editor">Close</button>
        </div>

        {isKnowledge && (
          <Notice kind="info">
            This is a <strong>generated</strong> knowledge skill. Metadata is editable here;
            the body is recompiled from its source document on the Generate Skill tab.
          </Notice>
        )}

        <div className="col" style={{ gap: 12, marginTop: 14 }}>
          <div className="col">
            <label className="field" htmlFor="se-domain">Domain</label>
            <input id="se-domain" type="text" value={domain} disabled={isEdit}
                   placeholder="release-readiness-review"
                   onChange={(e) => setDomain(e.target.value)} />
            {!isEdit && domain.trim() && slug !== domain.trim() && (
              <span className="faint small">saved as <span className="mono">{slug}</span></span>
            )}
          </div>

          <div className="col">
            <label className="field" htmlFor="se-name">Name</label>
            <input id="se-name" type="text" value={name}
                   placeholder="release-readiness-review"
                   onChange={(e) => setName(e.target.value)} />
          </div>

          <div className="col">
            <label className="field" htmlFor="se-desc">
              Description — one sentence saying when an agent should load this
            </label>
            <input id="se-desc" type="text" value={description}
                   placeholder="Load before signing off a release to walk the readiness checklist."
                   onChange={(e) => setDescription(e.target.value)} />
          </div>

          <div className="col">
            <label className="field" htmlFor="se-tags">Tags (comma separated)</label>
            <input id="se-tags" type="text" value={tags} placeholder="workflow, release"
                   onChange={(e) => setTags(e.target.value)} />
          </div>

          <div className="col">
            <span className="field">Audience — which teams see this skill</span>
            <div className="chips">
              {AUDIENCES.map((a) => {
                const on = audience.includes(a);
                const color = AUDIENCE_COLORS[a];
                return (
                  <button
                    key={a}
                    type="button"
                    className="chip"
                    aria-pressed={on}
                    onClick={() => toggleAudience(a)}
                    style={on
                      ? { color, background: `${color}22`, borderColor: `${color}66` }
                      : { opacity: 0.55 }}
                  >
                    {a}
                  </button>
                );
              })}
            </div>
            <span className="faint small">
              Scoping, not security: the MCP profile a team connects with decides what they see.
            </span>
          </div>

          {!isKnowledge && (
            <>
              <div className="col">
                <label className="field" htmlFor="se-tools">
                  Requires tools (comma separated) — the MCP tools this procedure composes
                </label>
                <input id="se-tools" type="text" value={requiresTools}
                       placeholder="compress_document, query_document, validate_document"
                       onChange={(e) => setRequiresTools(e.target.value)} />
              </div>

              <div className="col">
                <label className="field" htmlFor="se-operates">Operates on (comma separated)</label>
                <input id="se-operates" type="text" value={operatesOn}
                       placeholder="any two registered knowledge bases"
                       onChange={(e) => setOperatesOn(e.target.value)} />
              </div>

              <div className="col">
                <label className="field" htmlFor="se-md">
                  SKILL.md — YAML frontmatter, then the procedure
                </label>
                <textarea id="se-md" value={md} rows={14} spellCheck={false}
                          className="mono"
                          style={{ resize: "vertical", minHeight: 220 }}
                          placeholder={"---\nname: release-readiness-review\ntype: capability\n---\n\n# Release Readiness Review\n\n## When to use this skill\n\n## Procedure\n"}
                          onChange={(e) => setMd(e.target.value)} />
              </div>
            </>
          )}
        </div>

        {error && <div className="notice error" style={{ marginTop: 14 }}>{error}</div>}

        <div className="row" style={{ marginTop: 18 }}>
          <button onClick={save} disabled={!canSave || saving}>
            {saving ? "Saving…" : isEdit ? "Save changes" : "Create skill"}
          </button>
          {isEdit && (
            // Two-step confirm, never window.confirm: a native modal blocks the tab and,
            // on a projector, a frozen page reads as a crash.
            <button className="ghost" onClick={remove} disabled={deleting}
                    style={confirmDelete
                      ? { color: "var(--red)", borderColor: "var(--red)" }
                      : undefined}>
              {deleting ? "Deleting…" : confirmDelete ? "Confirm delete" : "Delete skill"}
            </button>
          )}
          {confirmDelete && !deleting && (
            <button className="ghost small" onClick={() => setConfirmDelete(false)}>Cancel</button>
          )}
        </div>

        {confirmDelete && !deleting && (
          <p className="faint small" style={{ marginTop: 8 }}>
            Removes the registry entry only. The source document and its search index are
            untouched{isKnowledge ? " — you can recompile this skill from Tab 2." : "."}
          </p>
        )}

        {saving && <div style={{ marginTop: 12 }}><Spinner>writing to the registry…</Spinner></div>}
      </aside>
    </div>
  );
}
