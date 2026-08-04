import React from "react";
import { TYPE_COLORS, fmtInt, fmtMs } from "../constants.js";

/** Content-type badge — same colour for the same type on every tab. */
export function TypeBadge({ type }) {
  const color = TYPE_COLORS[type] ?? TYPE_COLORS.Overview;
  return (
    <span className="badge" style={{ color, background: `${color}1f` }}>
      {type ?? "Overview"}
    </span>
  );
}

export function Dot({ color }) {
  return <span className="dot" style={{ background: color }} />;
}

/** A read-only metric chip. `title` becomes the hover breakdown. */
export function Metric({ label, title, warn = false }) {
  return (
    <span className={`chip metric${warn ? " warn" : ""}`} title={title}>
      {label}
    </span>
  );
}

export function TokenChip({ usage }) {
  if (!usage) return null;
  const parts = [];
  if (usage.embedding_tokens != null) parts.push(`embedding ${fmtInt(usage.embedding_tokens)}`);
  if (usage.prompt_tokens != null) parts.push(`prompt ${fmtInt(usage.prompt_tokens)}`);
  if (usage.completion_tokens != null) parts.push(`completion ${fmtInt(usage.completion_tokens)}`);
  return <Metric label={`${fmtInt(usage.total)} tokens`} title={parts.join(" · ") || "token usage"} />;
}

export function TimingChip({ timing }) {
  if (!timing) return null;
  const parts = Object.entries(timing)
    .filter(([k, v]) => k !== "total" && k !== "degraded" && typeof v === "number")
    .map(([k, v]) => `${k} ${fmtMs(v)}`);
  return <Metric label={fmtMs(timing.total)} title={parts.join(" · ") || "elapsed"} />;
}

/** Cut-line #3: the cross-encoder is off or failed to load, so ranking is plain cosine. */
export function DegradedChip({ timing }) {
  if (!timing?.degraded) return null;
  return (
    <Metric
      warn
      label="degraded ranking"
      title="The cross-encoder reranker is disabled or failed to load; results are ordered by cosine similarity only."
    />
  );
}

export function Score({ score }) {
  const s = Math.max(0, Math.min(1, Number(score) || 0));
  return (
    <span className="score" title={`relevance score ${Number(score).toFixed(3)}`}>
      <span className="bar"><span style={{ width: `${s * 100}%` }} /></span>
      {s.toFixed(2)}
    </span>
  );
}

export function Notice({ kind = "info", children }) {
  return <div className={`notice ${kind}`}>{children}</div>;
}

export function Skeleton({ lines = 3 }) {
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 9 }}>
      {Array.from({ length: lines }).map((_, i) => (
        <div key={i} className="skeleton" style={{ width: `${100 - i * 11}%` }} />
      ))}
    </div>
  );
}

export function Spinner({ children }) {
  return (
    <span className="muted small" style={{ display: "inline-flex", alignItems: "center", gap: 9 }}>
      <span className="spin" aria-hidden="true" /> {children}
    </span>
  );
}

/**
 * The shared document picker. `documents` and the selected id are lifted to App so
 * all four tabs agree on what "the current document" is.
 */
export function DocumentPicker({
  documents, value, onChange, label = "Document", allowEmpty = false,
  emptyLabel = "— all documents —", id, disabled = false,
}) {
  return (
    <div className="col grow">
      <label className="field" htmlFor={id}>{label}</label>
      <select
        id={id}
        value={value ?? ""}
        disabled={disabled}
        onChange={(e) => onChange(e.target.value || null)}
      >
        {(allowEmpty || !value) && <option value="">{emptyLabel}</option>}
        {documents.map((d) => (
          <option key={d.document_id} value={d.document_id}>
            {d.title || d.filename || d.document_id}
            {d.unit_count ? ` · ${d.unit_count} units` : ""}
          </option>
        ))}
      </select>
    </div>
  );
}

export function Toast({ children, onClose }) {
  return (
    <div className="toast" role="status">
      <span>{children}</span>
      <button className="ghost small" onClick={onClose} aria-label="Dismiss notification">
        Dismiss
      </button>
    </div>
  );
}
