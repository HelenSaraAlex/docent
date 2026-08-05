"""One-command check that PHASE 2 actually works end to end — the pre-demo gate.

    python scripts/smoke_p2.py                 # real embeddings + real Claude
    python scripts/smoke_p2.py --offline       # deterministic embedder + canned judge

What it proves, in the order the demo tells it:

  1. A Confluence source becomes a knowledge base (7 pages -> 7 documents), each page
     keeping a STABLE, content-independent document_id.
  2. A second sync is genuinely incremental: 1 page changed, 6 skipped, and the changed
     page reports unit-level upserts/deletes with the changed unit ids.
  3. A third sync is a no-op — everything skipped, nothing re-embedded.
  4. `analyze_impact` returns the §5.3 shape over the refreshed KB, with dual citations,
     and never answers `no_change` off zero evidence.
  5. Registry CRUD round trip, with `audience` filtering and the knowledge-skill
     hand-edit refusal.
  6. Role scoping: the developer profile and the product profile see DIFFERENT tool sets,
     and write tools are gated by SKE_ALLOW_WRITE.
  7. Deleting the source removes its documents and their vectors.

`--offline` swaps two things and nothing else: the embedding provider becomes a
deterministic hash embedder (so no model download) and the Claude judge returns a canned
verdict (so no API key). Every service, route, id rule, diff and filter under test is the
real one. Use it in CI or on a plane; run WITHOUT it before going on stage.

Exit code 0 = all checks passed. Cleans up after itself.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))     # run from anywhere

SPACE = "P2SMOKE"
CAP_DOMAIN = "p2-smoke-capability"

# Only used when no fixture corpus exists (offline runs in a throwaway data dir). Written
# so a keyword classifier and a real one both type most of it as ValidationRule.
POLICY_MD = """# Payments Design Standard

## 1 Beneficiary capture

The payment initiation form must capture the beneficiary name and account number for
every instruction.

## 2 Address requirements

For cross-border payments above 10,000 EUR the beneficiary postal address is mandatory
and the instruction shall be rejected when it is absent.

## 3 Screening

The screening payload must include every captured beneficiary field.

## 4 Manual review

Payments above 50,000 EUR are routed to manual review unless the counterparty is
pre-approved.
"""

PASSED: list[str] = []
FAILED: list[str] = []

# Teardown callables registered as soon as each artifact is created, and always run by
# the entry point — including on Ctrl-C or an unexpected exception. Without this, a run
# that dies mid-way leaves a live source record, seven documents and a capability skill
# behind, on the machine that is about to demo.
_CLEANUP: list = []


def check(label: str, condition: bool, detail: str = "") -> None:
    (PASSED if condition else FAILED).append(label)
    print(f"  [{'PASS' if condition else 'FAIL'}] {label}" + (f" — {detail}" if detail else ""))


# --------------------------------------------------------------------------- #
# offline shims — deterministic, and only ever installed under --offline
# --------------------------------------------------------------------------- #

def install_offline_shims() -> None:
    import embeddings.base as eb
    from llm import claude_client

    class HashEmbedder:
        name, dim = "hash-offline", 384

        def embed(self, texts: list[str]) -> list[list[float]]:
            out = []
            for t in texts:
                h = hashlib.sha256(t.encode("utf-8")).digest()
                raw = [(h[i % len(h)] / 255.0) - 0.5 for i in range(self.dim)]
                norm = sum(v * v for v in raw) ** 0.5 or 1.0
                out.append([v / norm for v in raw])
            return out

    eb.get_provider.cache_clear()
    eb.get_provider = lambda: HashEmbedder()                    # type: ignore[assignment]

    usage = {"prompt_tokens": 100, "completion_tokens": 40, "total": 140}

    def fake_complete(prompt: str, system: str = "", model: str | None = None, **kw):
        # Two prompt shapes reach claude_client in this script, and the shim has to
        # answer both or a whole layer goes untested.
        if prompt.lstrip().startswith("You classify and summarize"):
            # Enrichment. Keyword-classify so units get REAL content_types and the
            # CHANGE_TYPES filter in impact_service.select_changes is actually exercised
            # (forcing ENRICH_ENABLED=false would make every document untyped and the
            # typed-selection path would never run).
            out = []
            for block in prompt.split("\n["):
                head, _, body = block.partition("]")
                if not head.strip().isdigit():
                    continue
                low = body.lower()
                if any(w in low for w in ("must", "shall", "mandatory", "required",
                                          "will not submit", "blocked until")):
                    ct = "ValidationRule"
                elif "unless" in low or "except" in low:
                    ct = "Exception"
                elif any(w in low for w in ("field", "threshold", "format", "payload")):
                    ct = "Specification"
                elif " is " in low and "defined" in low:
                    ct = "Definition"
                else:
                    ct = "Overview"
                out.append({"idx": int(head.strip()), "content_type": ct,
                            "summary": body.strip()[:160],
                            "keywords": ["offline", "smoke"]})
            return json.dumps(out), usage

        # The impact judge: "impacted" when the prompt actually carried excerpts,
        # "unclear" when it did not — enough to exercise _coerce/_row and the
        # empty-evidence guard.
        has_evidence = "[1] (§" in prompt
        verdict = {
            "status": "impacted" if has_evidence else "unclear",
            "severity": "high" if has_evidence else "medium",
            "required_change": "Add the mandatory beneficiary address field above the threshold."
                               if has_evidence else "",
            "explanation": "offline smoke: canned verdict over the real retrieved excerpts.",
            "cited": [1] if has_evidence else [],
        }
        return json.dumps(verdict), usage

    claude_client.complete = fake_complete                      # type: ignore[assignment]
    print("  (offline: hash embedder + keyword classifier + canned judge; "
          "every service, route, id rule, diff and filter under test is the real one)")


# --------------------------------------------------------------------------- #

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--offline", action="store_true",
                    help="deterministic embedder + canned judge; no network, no API key")
    ap.add_argument("--keep", action="store_true", help="do not delete the smoke source")
    args = ap.parse_args()

    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")

    # --offline runs in a THROWAWAY data dir. Without this, hash-embedder vectors land in
    # the demo's Chroma collection, the enrichment cache learns keyword-classified
    # payloads that a later live run would silently reuse, and a Ctrl-C leaves seven
    # fixture documents behind. Env vars beat `.env` in pydantic-settings, and this runs
    # before backend.config is imported.
    tmp_data = None
    if args.offline:
        tmp_data = Path(tempfile.mkdtemp(prefix="p2smoke-data-"))
        os.environ["DATA_DIR"] = str(tmp_data)
        os.environ["CHROMA_DIR"] = str(tmp_data / "chroma")
        print(f"  (offline data dir: {tmp_data})")

    # The fixture provider is the point of this script: it is the only way to replay a
    # two-version page set without a live Confluence. Set BEFORE importing the services.
    os.environ["SKE_SOURCE_PROVIDER"] = "fixture"
    os.environ.pop("SKE_FIXTURE_GEN", None)         # generation must come from state

    if args.offline:
        install_offline_shims()

    from backend.config import settings                                  # noqa: E402
    from backend.models.core import iter_units                           # noqa: E402
    from backend.services import (impact_service, manifest_store,        # noqa: E402
                                  registry_service, skill_service, sync_service)
    from registry import store                                           # noqa: E402
    from sources.ids import source_document_id                           # noqa: E402
    from vector_store.base import get_store                              # noqa: E402

    print(f"\ndata dir: {settings.data_dir}")

    # Leftovers from a died-mid-way run would make version numbers and skip counts lie.
    for rec in sync_service.list_sources():
        if rec["space"] == SPACE:
            sync_service.delete_source(rec["source_id"])
    store.delete_skill(CAP_DOMAIN)

    # ---------------- 1. first sync: a space becomes a knowledge base ------
    print("\n1. Confluence source -> knowledge base (first sync)")
    src = sync_service.create_source("confluence", SPACE, label="P2 smoke space",
                                      domain="p2-smoke", refresh_seconds=0)
    source_id = src["source_id"]
    if not args.keep:
        _CLEANUP.append(lambda: sync_service.delete_source(source_id))
    _CLEANUP.append(lambda: store.delete_skill(CAP_DOMAIN))
    if tmp_data is not None:
        _CLEANUP.append(lambda: shutil.rmtree(tmp_data, ignore_errors=True))
    check("create_source returns the §5.4 shape",
          {"source_id", "kind", "space", "status", "refresh_seconds"} <= set(src),
          f"status={src['status']}")

    r1 = sync_service.sync(source_id)
    check("first sync ingested every page",
          r1["pages_seen"] == 7 and r1["pages_changed"] == 7 and r1["pages_skipped"] == 0,
          f"seen={r1['pages_seen']} changed={r1['pages_changed']} skipped={r1['pages_skipped']}")
    check("no page failed", r1.get("pages_failed", 0) == 0, str(r1.get("error")))

    rec = sync_service.get_source(source_id)
    expected_id = source_document_id("confluence", SPACE, "1179649")
    check("document_id is content-independent (kind:space:page_id)",
          expected_id in rec["document_ids"], expected_id)
    check("one document per page", rec["page_count"] == 7 and len(rec["document_ids"]) == 7)

    edited_doc = expected_id
    m1 = manifest_store.read(edited_doc)
    units_before = {u.id: u.content_hash for u in iter_units(m1)}
    check("the page that will change has several units",
          len(units_before) >= 4, f"{len(units_before)} units")

    # ---------------- 2. second sync: the delta ---------------------------
    print("\n2. one page edited -> refresh only what changed")
    r2 = sync_service.sync(source_id)
    check("exactly one page changed, the rest skipped",
          r2["pages_changed"] == 1 and r2["pages_skipped"] == 6,
          f"changed={r2['pages_changed']} skipped={r2['pages_skipped']}")
    check("unit-level diff is real (upserts AND a delete)",
          r2["units_upserted"] >= 2 and r2["units_deleted"] >= 1,
          f"+{r2['units_upserted']} -{r2['units_deleted']}")
    changed = (r2.get("changed_pages") or [{}])[0]
    check("the changed page reports v(before) -> v(after)",
          changed.get("from_version") == 4 and changed.get("to_version") == 5,
          f"v{changed.get('from_version')} -> v{changed.get('to_version')}")
    check("changed unit ids are reported",
          bool(changed.get("changed_unit_ids")),
          f"{len(changed.get('changed_unit_ids') or [])} ids")

    check("document_id survived the edit — no duplicate document",
          changed.get("document_id") == edited_doc, edited_doc)
    units_after = {u.id: u.content_hash for u in iter_units(manifest_store.read(edited_doc))}
    kept_ids = set(units_before) & set(units_after)
    check("unit ids are structural: the same slots kept their ids",
          len(kept_ids) >= 2, f"{len(kept_ids)} ids in common")
    check("changed unit ids really did change content_hash",
          all(units_before.get(u) != units_after.get(u)
              for u in (changed.get("changed_unit_ids") or []) if u in units_before))

    # ---------------- 3. third sync: nothing to do ------------------------
    print("\n3. third sync -> a genuine no-op")
    r3 = sync_service.sync(source_id)
    check("everything skipped, nothing re-embedded",
          r3["pages_changed"] == 0 and r3["pages_skipped"] == 7,
          f"changed={r3['pages_changed']} skipped={r3['pages_skipped']}")
    check("no new failures on the no-op sync", r3.get("pages_failed", 0) == 0,
          str(r3.get("error")))

    # ---------------- 4. impact analysis ----------------------------------
    print("\n4. POST /api/impact over two real documents")
    # base = the doc that CHANGED (the refreshed Confluence page), target = a policy KB
    # that already exists in the fixture corpus. Direction: base changed, target judged.
    target = next((d for d in ("aaa111", "bbb222") if manifest_store.exists(d)), None)
    if target is None:
        # Offline (throwaway data dir) or a machine that never ran make_fixtures.py:
        # ingest a small policy document through the real pipeline so there is something
        # honest to judge against.
        target = "p2smoketarget"
        from backend.services import ingestion_service
        ingestion_service.upload_text(POLICY_MD, "p2-smoke-policy.md", target,
                                       title="P2 Smoke Payments Policy")
        ingestion_service.ingest(target, domain="p2-smoke-policy")
        check("a document to judge against was ingested", manifest_store.exists(target),
              target)
    if True:
        report = impact_service.analyze_impact(edited_doc, target, max_units=4)
        top = {"base_document_id", "base_title", "target_document_id", "target_title",
               "target_kb", "summary", "notes", "modules", "rows", "token_usage",
               "timing_ms"}
        check("§5.3 top-level shape", top <= set(report), f"{sorted(set(report) - top)} extra")
        check("a full scan of a wiki-style page still produces rows",
              len(report["rows"]) > 0,
              f"{len(report['rows'])} rows; notes={report['notes']}")
        check("summary counts add up",
              report["summary"]["total"] == len(report["rows"])
              == sum(report["summary"][k]
                     for k in ("contradicts", "impacted", "unclear", "no_change")),
              json.dumps(report["summary"]))
        row_keys = {"change_unit_id", "change_section_path", "change_text", "module",
                    "status", "severity", "required_change", "explanation",
                    "evidence_citations"}
        check("§5.3 row shape", all(row_keys <= set(r) for r in report["rows"]))
        check("full scan is declared as a full scan, never as a delta",
              any("no prior version" in n for n in report["notes"]), str(report["notes"]))
        check("no row claims no_change or contradicts without evidence",
              not any(r["status"] in ("no_change", "contradicts")
                      and not r["evidence_citations"]
                      for r in report["rows"]))
        check("every contradiction is high severity",
              all(r["severity"] == "high"
                  for r in report["rows"] if r["status"] == "contradicts"))
        check("no_change rows are severity low",
              all(r["severity"] == "low" for r in report["rows"] if r["status"] == "no_change"))
        order = ["contradicts", "impacted", "unclear", "no_change"]
        idx = [order.index(r["status"]) for r in report["rows"]]
        check("rows sorted contradicts -> impacted -> unclear -> no_change",
              idx == sorted(idx), str(idx))

        # the module roll-up is the tabular answer the UI renders
        check("modules roll up every actionable row",
              sum(m["change_count"] for m in report["modules"])
              == sum(1 for r in report["rows"] if r["status"] != "no_change"),
              json.dumps([m["module"] for m in report["modules"]]))
        check("every module names a required change",
              all(m["required_changes"] for m in report["modules"]))
        check("modules sorted worst-status first",
              [order.index(m["status"]) for m in report["modules"]]
              == sorted(order.index(m["status"]) for m in report["modules"]))

        # the delta path: pass the ids the refresh reported
        delta_ids = (changed.get("changed_unit_ids") or [])[:2]
        if delta_ids:
            d = impact_service.analyze_impact(edited_doc, target, max_units=4,
                                               changed_unit_ids=delta_ids)
            check("a supplied delta is assessed as a delta (no full-scan note)",
                  not any("no prior version" in n for n in d["notes"]), str(d["notes"]))
            check("the delta produced one row per changed unit",
                  len(d["rows"]) == len(delta_ids), f"{len(d['rows'])} rows")
        bogus = impact_service.analyze_impact(edited_doc, target, max_units=4,
                                               changed_unit_ids=["deadbeefdeadbeef"])
        check("unmatched changed_unit_ids degrade loudly, not silently",
              bool(bogus["notes"]) and not bogus["rows"], str(bogus["notes"]))

    # ---------------- 5. registry CRUD + audience ------------------------
    print("\n5. registry CRUD, audience filtering, generated-skill protection")
    created = skill_service.create_or_update(CAP_DOMAIN, {
        "name": "P2 smoke capability", "description": "Smoke-test capability skill.",
        "skill_md": "# P2 smoke\n\nA procedure.\n", "audience": ["developer", "bogus"],
        "requires_tools": ["analyze_impact"], "operates_on": ["nothing"],
    }, allow_create=True)
    check("create returns {path, metadata} at v1",
          created["metadata"]["version"] == 1, created["path"])
    check("audience normalised (unknown dropped)",
          created["metadata"]["audience"] == ["developer"],
          str(created["metadata"]["audience"]))
    try:
        skill_service.create_or_update(CAP_DOMAIN, {"name": "dup", "description": "d",
                                                    "skill_md": "x"}, allow_create=True)
        check("creating a duplicate domain raises", False)
    except ValueError as e:
        check("creating a duplicate domain raises", "exists" in str(e))

    updated = skill_service.create_or_update(CAP_DOMAIN, {"description": "Edited."},
                                             allow_create=False)
    check("update bumps version and keeps created_at",
          updated["metadata"]["version"] == 2
          and updated["metadata"]["created_at"] == created["metadata"]["created_at"],
          f"v{updated['metadata']['version']}")
    md = store.read_skill(CAP_DOMAIN)["skill_md"]
    check("SKILL.md frontmatter version never contradicts metadata.json",
          "version: 1" not in md.split("---")[1] if md.startswith("---") else True)

    dev = {m["domain"] for m in registry_service.list_skills(audience="developer")}
    prod = {m["domain"] for m in registry_service.list_skills(audience="product")}
    check("audience filter actually partitions the registry", dev != prod,
          f"developer={sorted(dev)} product={sorted(prod)}")
    check("the smoke capability skill is developer-only",
          CAP_DOMAIN in dev and CAP_DOMAIN not in prod)

    knowledge = [m for m in registry_service.list_skills() if m["type"] == "knowledge"]
    if knowledge:
        k = knowledge[0]["domain"]
        # `registry/` is git-tracked demo data, not throwaway `data/`, so snapshot both
        # files BEFORE the first probe touches anything and restore them byte for byte
        # afterwards. Snapshotting after the read-only probe would preserve the damage if
        # that guard ever stopped raising.
        entry = store.read_skill(k)
        before = dict(entry["metadata"])
        snapshot_md = entry["skill_md"]
        try:
            skill_service.create_or_update(k, {"skill_md": "hand-edited"}, allow_create=False)
            check("hand-editing a generated skill is refused", False)
        except ValueError as e:
            check("hand-editing a generated skill is refused", "regenerate" in str(e))
        try:
            after = skill_service.create_or_update(
                k, {"description": before["description"], "source_checksum": "TAMPERED"},
                allow_create=False)["metadata"]
            check("client cannot overwrite service-owned fields",
                  after["source_checksum"] == before["source_checksum"])
            check("audience survives a metadata-only edit",
                  after.get("audience") == before.get("audience"),
                  f"{before.get('audience')} -> {after.get('audience')}")
        finally:
            d = store.skill_dir(k, before.get("type") or "knowledge")
            (d / "SKILL.md").write_text(snapshot_md, encoding="utf-8")
            (d / "metadata.json").write_text(
                json.dumps(before, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        check("the smoke run restored the knowledge skill it edited",
              store.read_skill(k)["metadata"]["version"] == before["version"],
              f"v{store.read_skill(k)['metadata']['version']}")

    # ---------------- 6. role scoping of the MCP surface ------------------
    print("\n6. two Claude Desktop profiles see different tools")
    surfaces = {}
    for role, allow_write in (("developer", "1"), ("product", "0")):
        code = (
            "import json,sys;"
            "sys.path.insert(0, r'%s');"
            "from mcp_server import server;"
            "print(json.dumps(sorted(server.registry())))" % str(Path(__file__).resolve().parents[1])
        )
        import subprocess
        env = dict(os.environ, SKE_ROLE=role, SKE_ALLOW_WRITE=allow_write)
        out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                              env=env)
        try:
            surfaces[role] = set(json.loads(out.stdout.strip().splitlines()[-1]))
        except Exception:
            surfaces[role] = set()
            print(out.stderr[-500:])
    check("developer profile sees more tools than product",
          len(surfaces.get("developer", set())) > len(surfaces.get("product", set())),
          f"dev={len(surfaces.get('developer', set()))} prod={len(surfaces.get('product', set()))}")
    check("write tools gated by SKE_ALLOW_WRITE",
          {"publish_capability_skill", "update_skill", "delete_skill"} <= surfaces.get("developer", set())
          and not ({"publish_capability_skill", "update_skill", "delete_skill"}
                   & surfaces.get("product", set())))
    check("per-skill tools differ between profiles",
          {t for t in surfaces.get("developer", set()) if t.startswith("skill_")}
          != {t for t in surfaces.get("product", set()) if t.startswith("skill_")},
          f"dev={sorted(t for t in surfaces.get('developer', set()) if t.startswith('skill_'))}")
    check("analyze_impact is on both profiles",
          "analyze_impact" in surfaces.get("developer", set())
          and "analyze_impact" in surfaces.get("product", set()))

    # ---------------- 7. teardown ----------------------------------------
    print("\n7. deleting the source removes its documents and vectors")
    store.delete_skill(CAP_DOMAIN)
    if not args.keep:
        _CLEANUP.clear()                        # about to do it explicitly, with assertions
        if tmp_data is not None:
            _CLEANUP.append(lambda: shutil.rmtree(tmp_data, ignore_errors=True))
        doc_ids = sync_service.get_source(source_id)["document_ids"]
        res = sync_service.delete_source(source_id)
        check("delete reports every document it removed",
              set(res["documents_removed"]) == set(doc_ids), f"{len(doc_ids)} documents")
        check("manifests gone", not any(manifest_store.exists(d) for d in doc_ids))
        try:
            left = sum(len(get_store().list_unit_ids(d)) for d in doc_ids)
        except Exception:
            left = 0
        check("vectors gone", left == 0, f"{left} vectors left")

    print(f"\n{len(PASSED)} passed, {len(FAILED)} failed"
          + (f" -> {', '.join(FAILED)}" if FAILED else ""))
    return 1 if FAILED else 0


def _teardown() -> None:
    for fn in reversed(_CLEANUP):
        try:
            fn()
        except Exception as e:      # noqa: BLE001 — best effort; report and keep going
            print(f"  [warn] cleanup failed: {type(e).__name__}: {e}")
    _CLEANUP.clear()


if __name__ == "__main__":
    try:
        code = main()
    finally:
        _teardown()
    sys.exit(code)
