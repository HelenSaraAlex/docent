import React, { useCallback, useEffect, useState } from "react";
import { api, MOCK } from "./api.js";
import QueryTab from "./tabs/QueryTab.jsx";
import SkillTab from "./tabs/SkillTab.jsx";
import RegistryTab from "./tabs/RegistryTab.jsx";
import ValidateTab from "./tabs/ValidateTab.jsx";
import ImpactTab from "./tabs/ImpactTab.jsx";
import SourcesTab from "./tabs/SourcesTab.jsx";

const TABS = [
  { id: "query", label: "1 · Semantic Query" },
  { id: "skill", label: "2 · Generate Skill" },
  { id: "registry", label: "3 · Registry" },
  { id: "validate", label: "4 · Validate" },
  { id: "impact", label: "5 · Impact" },
  { id: "sources", label: "6 · Sources" },
];

export default function App() {
  const [tab, setTab] = useState("query");

  // Shared state lives here on purpose (M4 doc P0): all four tabs need the document
  // list, and fetching it four times produces four different notions of "the
  // current document" and endless confusion on stage.
  const [documents, setDocuments] = useState([]);
  const [activeDocumentId, setActiveDocumentId] = useState(null);
  const [docsError, setDocsError] = useState(null);
  const [docsLoading, setDocsLoading] = useState(true);

  // Cross-tab hand-offs that carry the demo narrative.
  const [highlightSkill, setHighlightSkill] = useState(null);
  // Sources tab -> Impact tab north-star flow (12_MEM_B.MD §19): jump to Impact
  // with the changed page's document preselected as the base.
  const [impactSeed, setImpactSeed] = useState(null);

  const refreshDocuments = useCallback(async ({ select } = {}) => {
    setDocsLoading(true);
    try {
      const list = await api.documents();
      setDocuments(Array.isArray(list) ? list : []);
      setDocsError(null);
      setActiveDocumentId((current) => {
        if (select) return select;
        if (current && list.some((d) => d.document_id === current)) return current;
        return list[0]?.document_id ?? null;
      });
      return list;
    } catch (e) {
      setDocsError(e.message);
      return [];
    } finally {
      setDocsLoading(false);
    }
  }, []);

  useEffect(() => { refreshDocuments(); }, [refreshDocuments]);

  const goToSkillTab = (documentId) => {
    if (documentId) setActiveDocumentId(documentId);
    setTab("skill");
  };
  const goToRegistry = (domain) => {
    setHighlightSkill(domain ?? null);
    setTab("registry");
  };
  const goToImpact = (seed) => {
    setImpactSeed(seed ?? null);
    setTab("impact");
  };

  const shared = {
    documents, docsLoading, docsError, refreshDocuments,
    activeDocumentId, setActiveDocumentId,
  };

  return (
    <>
      {MOCK && (
        <div className="mockbar">
          mock mode — every response is served from <span className="mono">src/fixtures/</span>.
          Run <span className="mono">npm run dev:live</span> to hit the real API.
        </div>
      )}

      <header className="topbar">
        <div className="topbar-inner">
          <div className="brand">
            <h1>Semantic Knowledge Engine</h1>
            <span className="tagline">
              RAG answers one question. A skill teaches the model the whole domain.
            </span>
          </div>
          <nav className="tabs" role="tablist" aria-label="Sections">
            {TABS.map((t) => (
              <button
                key={t.id}
                role="tab"
                className="tab"
                aria-selected={tab === t.id}
                onClick={() => setTab(t.id)}
              >
                {t.label}
              </button>
            ))}
          </nav>
        </div>
      </header>

      <main className="shell">
        {docsError && (
          <div className="notice error" style={{ marginBottom: 18 }}>
            Could not load the document list: {docsError}
            {!MOCK && (
              <> — is the backend running? Check <span className="mono">/api/health</span>.</>
            )}
          </div>
        )}

        {tab === "query" && <QueryTab {...shared} onGenerateSkill={goToSkillTab} />}
        {tab === "skill" && <SkillTab {...shared} onPublished={goToRegistry} />}
        {tab === "registry" && (
          <RegistryTab highlight={highlightSkill} clearHighlight={() => setHighlightSkill(null)} />
        )}
        {tab === "validate" && <ValidateTab {...shared} />}
        {tab === "impact" && (
          <ImpactTab {...shared} seed={impactSeed} clearSeed={() => setImpactSeed(null)} />
        )}
        {tab === "sources" && (
          <SourcesTab onRunImpact={goToImpact} onSourceSynced={refreshDocuments} />
        )}

        <p className="footer-note">
          Typed, cited retrieval · compiled SKILL.md · cross-document validation · impact
          analysis · incremental Confluence sync · MCP. Shapes frozen in integration
          contract §8.
        </p>
      </main>
    </>
  );
}
