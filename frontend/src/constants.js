// Shared vocabulary. Defined ONCE here and used everywhere — the content-type
// badges are what make the "typed retrieval" claim visible at a glance, and they
// only work as a credibility signal if the same colour means the same thing on
// every tab.

// contract §4 ContentType — all nine members of the enum, Overview last (fallback).
export const CONTENT_TYPES = [
  "Definition", "Procedure", "ValidationRule", "Warning", "Example",
  "Specification", "FAQ", "Exception", "Overview",
];

export const TYPE_COLORS = {
  Definition: "#4a9eff",
  Procedure: "#22c55e",
  ValidationRule: "#f59e0b",
  Warning: "#ef4444",
  Example: "#a855f7",
  Specification: "#14b8a6",
  FAQ: "#8b5cf6",
  Exception: "#f97316",
  Overview: "#64748b",
};

// M2's ingest stages, in order, with the progress values they report
// (ingestion_service: queued 0.0 · extracting 0.10 · structuring 0.25 ·
//  segmenting 0.35 · enriching 0.40->0.75 · embedding 0.80 · storing 0.92 · done 1.0).
// The keys are M2's exact stage strings — never rename them here, and if a stage
// string arrives that isn't in this map, tell M2 rather than patching around it.
export const STAGE_LABELS = {
  queued: "Queued",
  extracting: "Extracting blocks",
  structuring: "Building section tree",
  segmenting: "Segmenting into units",
  enriching: "Enriching with Claude",
  embedding: "Generating embeddings",
  storing: "Writing to index",
  done: "Ready",
  error: "Failed",
};

export const STAGE_ORDER = [
  "queued", "extracting", "structuring", "segmenting",
  "enriching", "embedding", "storing", "done",
];

// contract §8.2 — the exact refusal string. Treated as a feature, never an error.
export const NOT_FOUND = "Not found in the provided document.";

export const STATUS_ORDER = { violation: 0, unclear: 1, compliant: 2 };
export const SEVERITY_ORDER = { high: 0, medium: 1, low: 2 };

export const SKILL_TYPE_COLORS = { knowledge: "#4a9eff", capability: "#a855f7" };

export function slugify(s) {
  return String(s || "")
    .toLowerCase()
    .replace(/\.[a-z0-9]+$/, "")      // drop a file extension
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 48) || "general";
}

export function fmtDate(iso) {
  if (!iso) return "—";
  const d = new Date(iso);
  return Number.isNaN(d.getTime())
    ? iso
    : d.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

export function fmtInt(n) {
  return Number(n || 0).toLocaleString();
}

export function fmtMs(ms) {
  const n = Number(ms || 0);
  return n >= 1000 ? `${(n / 1000).toFixed(1)}s` : `${Math.round(n)}ms`;
}
