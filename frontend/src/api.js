// The flag that makes the frontend unblockable (M4 doc P0).
//
//   npm run dev        -> mode "mock" -> VITE_MOCK=1 -> fixtures only, no backend
//   npm run dev:live   -> mode "live" -> VITE_MOCK=0 -> real API on :8000
//
// Both values are resolved in vite.config.js; override with VITE_API_BASE in a
// local .env if your backend isn't on localhost:8000.
//
// Every request/response shape here is frozen in integration contract §8/§8.1.
// If a real response doesn't match its fixture, the endpoint is wrong, not the
// fixture (§10) — report it to its owner, never patch it in the UI.

import queryMock from "./fixtures/query.json";
import queryNotFoundMock from "./fixtures/query_not_found.json";
import uploadMock from "./fixtures/upload.json";
import ingestMock from "./fixtures/ingest.json";
import statusMock from "./fixtures/status.json";
import docsMock from "./fixtures/documents.json";
import sectionsMock from "./fixtures/sections.json";
import deleteMock from "./fixtures/delete.json";
import validateMock from "./fixtures/validate.json";
import genMock from "./fixtures/skills_generate.json";
import pubMock from "./fixtures/skills_publish.json";
import skillsMock from "./fixtures/registry_skills.json";
import searchMock from "./fixtures/registry_search.json";
import loadMock from "./fixtures/registry_load.json";
import healthMock from "./fixtures/health.json";
// --- phase 2 fixtures (10_INT_2.MD §3.4/§3.7) ---
import createMock from "./fixtures/registry_create.json";
import updateMock from "./fixtures/registry_update.json";
import deleteSkillMock from "./fixtures/registry_delete.json";
import impactMock from "./fixtures/impact.json";
import sourcesMock from "./fixtures/sources.json";
import kbsMock from "./fixtures/kbs.json";

const BASE = import.meta.env.VITE_API_BASE ?? "http://localhost:8000/api";
export const MOCK = import.meta.env.VITE_MOCK === "1";

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// In mock mode the status endpoint has to *move*, otherwise the stepper polls a
// frozen "enriching 0.62" forever and mock mode is useless as a demo fallback.
// Successive calls walk M2's real stage sequence and terminate at `done`.
const MOCK_STAGES = [
  ["queued", 0.0], ["extracting", 0.10], ["structuring", 0.25], ["segmenting", 0.35],
  ["enriching", 0.44], ["enriching", 0.58], ["enriching", 0.71], ["embedding", 0.80],
  ["storing", 0.92], ["done", 1.0],
];
let mockStageIdx = 0;
export function resetMockIngest() { mockStageIdx = 0; }

const MOCK_CORPUS = JSON.stringify(queryMock.retrieved_sections).toLowerCase();

function looksOffTopic(question) {
  const words = String(question ?? "").toLowerCase().match(/[a-z0-9]{4,}/g) ?? [];
  if (!words.length) return false;
  return !words.some((w) => MOCK_CORPUS.includes(w));
}

function mockStatus(id) {
  const [stage, progress] = MOCK_STAGES[Math.min(mockStageIdx, MOCK_STAGES.length - 1)];
  if (mockStageIdx < MOCK_STAGES.length - 1) mockStageIdx += 1;
  return {
    document_id: id,
    stage,
    progress,
    unit_count: mockStageIdx >= 4 ? statusMock.unit_count : 0,
    error: null,
  };
}

// Query-string builder. Lives here so nobody ever has to reopen this file to add a
// filter — api.js is frozen after the phase-2 integration commit (10_INT_2.MD §2).
function qs(params) {
  const pairs = Object.entries(params ?? {})
    .filter(([, v]) => v !== undefined && v !== null && v !== "")
    .map(([k, v]) => `${encodeURIComponent(k)}=${encodeURIComponent(v)}`);
  return pairs.length ? `?${pairs.join("&")}` : "";
}

async function call(path, { method = "GET", body, mock, mockDelay = 400 } = {}) {
  if (MOCK) {
    await sleep(mockDelay);
    // Deep-copy so a tab mutating a result can't corrupt the shared fixture module.
    return JSON.parse(JSON.stringify(mock));
  }
  const isForm = typeof FormData !== "undefined" && body instanceof FormData;
  const res = await fetch(`${BASE}${path}`, {
    method,
    headers: isForm ? undefined : body ? { "Content-Type": "application/json" } : undefined,
    body: isForm ? body : body ? JSON.stringify(body) : undefined,
  });
  // Error convention (contract §8): non-2xx returns {"detail": "..."} — render it.
  const data = await res.json().catch(() => ({ detail: res.statusText }));
  if (!res.ok) throw new Error(detailToMessage(data, res.status));
  return data;
}

/**
 * §8's error convention is `{"detail": "<string>"}` and every hand-written route
 * honours it. FastAPI's own request-validation failures (422) do not: `detail` is
 * an array of `{loc, msg, type}` objects, and throwing that raw puts
 * "[object Object]" on screen. Flatten it into something a human can act on.
 */
function detailToMessage(data, status) {
  const d = data?.detail;
  if (typeof d === "string" && d) return d;
  if (Array.isArray(d)) {
    const parts = d.map((e) => {
      const field = Array.isArray(e?.loc) ? e.loc.filter((x) => x !== "body").join(".") : "";
      return [field, e?.msg].filter(Boolean).join(": ");
    }).filter(Boolean);
    if (parts.length) return `Invalid request — ${parts.join("; ")}`;
  }
  if (d && typeof d === "object") return JSON.stringify(d);
  return `HTTP ${status}`;
}

export const api = {
  health: () => call("/health", { mock: healthMock, mockDelay: 120 }),

  // --- documents (M2) ---------------------------------------------------- //
  upload: (file) => {
    const f = new FormData();
    f.append("file", file);
    return call("/documents/upload", { method: "POST", body: f, mock: uploadMock });
  },
  ingest: (id, domain, relationships) =>
    call(`/documents/${id}/ingest`, {
      method: "POST",
      body: { domain, relationships: relationships ?? [] },
      mock: ingestMock,
    }),
  status: (id) =>
    MOCK
      ? sleep(120).then(() => mockStatus(id))
      : call(`/documents/${id}/status`, { mockDelay: 120 }),
  documents: () => call("/documents", { mock: docsMock, mockDelay: 200 }),
  sections: (id) => call(`/documents/${id}/sections`, { mock: sectionsMock }),
  remove: (id) => call(`/documents/${id}`, { method: "DELETE", mock: deleteMock }),

  // --- query (M3) -------------------------------------------------------- //
  // body: {question, document_id?, filters:{content_type:[...]}, top_k?}
  // `filters` is NESTED (contract §8) — the known M3<->M4 integration trap.
  query: (body) =>
    call("/query", {
      method: "POST",
      body,
      // Mock mode has to be able to demo the refusal beat too, so an off-topic
      // question (no word in common with any retrieved unit) returns the exact
      // §8.2 refusal shape instead of the canned answer.
      mock: looksOffTopic(body?.question) ? queryNotFoundMock : queryMock,
      mockDelay: 900,
    }),

  // --- validation (M3) --------------------------------------------------- //
  // rules_document_id  = the checklist we read the rules FROM
  // checked_document_id = the policy we judge
  validate: (body) =>
    call("/validate", { method: "POST", body, mock: validateMock, mockDelay: 1600 }),

  // --- skills + registry (M1) -------------------------------------------- //
  genSkill: (body) =>
    call("/skills/generate", { method: "POST", body, mock: genMock, mockDelay: 1800 }),
  publishSkill: (body) =>
    call("/skills/publish", { method: "POST", body, mock: pubMock, mockDelay: 600 }),
  // `params` is optional: {audience, type} (phase 2, §5.2). Omitted -> everything.
  skills: (params) =>
    call(`/registry/skills${qs(params)}`, { mock: skillsMock, mockDelay: 250 }),
  searchSkills: (q, audience) =>
    call(`/registry/search${qs({ q, audience })}`, { mock: searchMock, mockDelay: 250 }),
  loadSkill: (domain) => call(`/registry/skills/${domain}`, { mock: loadMock, mockDelay: 400 }),

  // --- phase 2: registry write (Member A) -------------------------------- //
  // The client sends name/description/tags/audience (+ skill_md for capability
  // skills). type/domain/source_*/created_at/updated_at/version are service-owned —
  // contract §8.4 precedence, unchanged.
  createSkill: (body) =>
    call("/registry/skills", { method: "POST", body, mock: createMock, mockDelay: 500 }),
  updateSkill: (domain, body) =>
    call(`/registry/skills/${domain}`, { method: "PUT", body, mock: updateMock, mockDelay: 450 }),
  deleteSkill: (domain) =>
    call(`/registry/skills/${domain}`, { method: "DELETE", mock: deleteSkillMock, mockDelay: 350 }),

  // --- knowledge bases (B) ------------------------------------------------- //
  // A knowledge base IS a published knowledge skill; /kbs resolves each one to the
  // ingested documents it covers, which is what the impact fan-out needs.
  kbs: () => call("/kbs", { mock: kbsMock, mockDelay: 250 }),
  kb: (domain) => call(`/kbs/${domain}`, { mock: kbsMock[0], mockDelay: 250 }),

  // --- impact analysis (B) ------------------------------------------------ //
  // body: {base_document_id, target_kb, max_units?, changed_unit_ids?}
  // base      = the NEW OR UPDATED document we read change units FROM
  // target_kb = the knowledge base we retrieve evidence from and judge
  // `target_document_id` is still accepted for the pre-KB single-document form.
  impact: (body) =>
    call("/impact", { method: "POST", body, mock: impactMock, mockDelay: 1600 }),

  // --- sources (B) --------------------------------------------------------- //
  sources: () => call("/sources", { mock: sourcesMock.list, mockDelay: 250 }),
  createSource: (body) =>
    call("/sources", { method: "POST", body, mock: sourcesMock.created, mockDelay: 400 }),
  syncSource: (id) =>
    call(`/sources/${id}/sync`, { method: "POST", mock: sourcesMock.syncQueued, mockDelay: 300 }),
  patchSource: (id, body) =>
    call(`/sources/${id}`, { method: "PATCH", body, mock: sourcesMock.patched, mockDelay: 300 }),
  deleteSource: (id) =>
    call(`/sources/${id}`, { method: "DELETE", mock: sourcesMock.deleted, mockDelay: 300 }),
};
