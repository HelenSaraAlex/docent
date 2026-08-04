import React from "react";
import { STAGE_LABELS, STAGE_ORDER, fmtInt } from "../constants.js";

/**
 * The ingest progress beat (M4 doc P1 zone 2).
 *
 * This is what makes "we do the expensive semantic work once, at ingestion"
 * visible rather than asserted, so it gets a real vertical stepper rather than a
 * bare percentage. Labels are M2's exact stage strings from
 * ingestion_service — an unknown stage renders its raw key and is flagged, because
 * a silent fallback would hide a contract drift.
 */
export default function IngestStepper({ status, onRetry, filename }) {
  if (!status) return null;
  const { stage, progress = 0, unit_count: unitCount, error } = status;
  const failed = stage === "error";
  const currentIdx = STAGE_ORDER.indexOf(stage);
  const unknown = !failed && currentIdx === -1;

  return (
    <div>
      <div className="spread" style={{ marginBottom: 10 }}>
        <div>
          <strong style={{ fontSize: 14 }}>
            {failed ? "Ingest failed" : STAGE_LABELS[stage] ?? stage}
          </strong>
          {filename && <span className="muted small"> · {filename}</span>}
        </div>
        <div className="chips">
          {unitCount ? <span className="chip">{fmtInt(unitCount)} units</span> : null}
          <span className="chip mono">{Math.round((failed ? 1 : progress) * 100)}%</span>
        </div>
      </div>

      <div className="progress" role="progressbar" aria-valuenow={Math.round(progress * 100)}
           aria-valuemin={0} aria-valuemax={100}>
        <div style={{ width: `${Math.max(2, progress * 100)}%`,
                      background: failed ? "var(--red)" : "var(--accent)" }} />
      </div>

      <ol className="stepper" style={{ marginTop: 12 }}>
        {STAGE_ORDER.map((s, idx) => {
          const isDone = !failed && (currentIdx > idx || stage === "done");
          const isActive = !failed && currentIdx === idx && stage !== "done";
          const cls = failed && idx === Math.max(currentIdx, 0) ? "failed"
            : isDone ? "done" : isActive ? "active" : "";
          return (
            <li key={s} className={cls}>
              <span className="mark" aria-hidden="true">{isDone ? "✓" : ""}</span>
              {STAGE_LABELS[s]}
            </li>
          );
        })}
      </ol>

      {unknown && (
        <p className="small" style={{ color: "var(--amber)" }}>
          Unknown stage <span className="mono">{String(stage)}</span> — no label for it in
          STAGE_LABELS. Tell M2 rather than patching it here.
        </p>
      )}

      {failed && (
        <div className="notice error" style={{ marginTop: 12 }}>
          <div style={{ marginBottom: onRetry ? 10 : 0 }}>{error || "Ingest failed."}</div>
          {onRetry && <button className="ghost small" onClick={onRetry}>Retry ingest</button>}
        </div>
      )}
    </div>
  );
}
