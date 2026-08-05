"""One-command check that M1's half of the pipeline actually works — owner: M1.

    python scripts/smoke_m1.py

Needs no API key, no ChromaDB, no server, no real PDF: it builds a synthetic regulatory
PDF, runs it through stages 1-3, types the units with the regex classifier (M2's
ENRICH_ENABLED=false path), generates a SKILL.md, and round-trips it through the registry.
Every published/written artifact is removed again at the end.

With ANTHROPIC_API_KEY set in .env it exercises the real map-reduce; without one it
exercises the deterministic fallback and says so. Both are supposed to pass.

Exit code 0 = all checks passed.
"""
from __future__ import annotations

import logging
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))     # run from anywhere

from backend.config import settings                                     # noqa: E402
from backend.models.core import iter_units                              # noqa: E402
from backend.services import manifest_store, registry_service, skill_service  # noqa: E402
from parser.base import parse_document                                  # noqa: E402
from parser.segmenter import SOFT_MAX_TOKENS, heuristic_type            # noqa: E402
from registry import store                                              # noqa: E402
from scripts.make_test_pdf import build                                 # noqa: E402

DOC_ID = "m1smoke01"
DOMAIN = "m1-smoke"

PASSED: list[str] = []
FAILED: list[str] = []


def check(label: str, condition: bool, detail: str = "") -> None:
    (PASSED if condition else FAILED).append(label)
    mark = "PASS" if condition else "FAIL"
    print(f"  [{mark}] {label}" + (f" — {detail}" if detail else ""))


def main() -> int:
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")
    tmp = Path(tempfile.mkdtemp(prefix="m1smoke"))
    pdf = tmp / "demo.pdf"
    build(str(pdf))

    # A previous run that died mid-way must not fail this one: version numbers and
    # "already exists" checks are only meaningful from a clean slate.
    for leftover in (DOMAIN, f"{DOMAIN}-workflow"):
        store.delete_skill(leftover)
    manifest_store.delete(DOC_ID)

    # ---------------- stages 1-3 -------------------------------------------
    print("\n1. parser (PDF -> section tree -> units)")
    stages: list[str] = []
    manifest = parse_document(str(pdf), DOC_ID, "M1 Smoke Manual", "c0ffee" * 10,
                              domain=DOMAIN, on_stage=lambda s, p: stages.append(s))
    units = iter_units(manifest)
    sections = _flat(manifest.sections)
    check("on_stage reported all three stages", stages == ["extracting", "structuring",
                                                          "segmenting"], str(stages))
    check("manifest carries title + checksum", bool(manifest.title and manifest.checksum))
    check("section tree built", len(sections) >= 8, f"{len(sections)} sections")
    check("units produced", len(units) >= 10, f"{len(units)} units")
    check("every unit has a citable section_path", all(u.section_path for u in units))
    check("unit ids are unique", len({u.id for u in units}) == len(units))
    check("order_index is monotonic", [u.order_index for u in units]
          == sorted(u.order_index for u in units))

    tables = [u for u in units if u.block_kind == "table"]
    check("tables survived as pipe markdown", bool(tables)
          and all(t.content.lstrip().startswith("|") for t in tables),
          f"{len(tables)} table unit(s)")
    check("no table text duplicated as prose",
          not any("| Field | Name |" in u.content for u in units if u.block_kind != "table"))
    check("running header stripped", not any("Internal" in u.content for u in units))
    check("page numbers stripped", not any(u.content.strip().startswith("Page ") for u in units))
    check("hyphenated line break healed", any("documentation" in u.content for u in units))
    oversized = [u for u in units if u.token_count > SOFT_MAX_TOKENS
                 and u.block_kind != "table"]
    check(f"prose units within the {SOFT_MAX_TOKENS}-token soft cap", not oversized,
          f"{len(oversized)} over")
    check("callouts kept as their own units",
          any(u.block_kind == "callout" for u in units))

    # ---------------- typing (M2's ENRICH_ENABLED=false path) --------------
    print("\n2. heuristic classifier (the no-API-key fallback M2 imports)")
    for u in units:
        u.content_type = heuristic_type(u.content, u.block_kind)
    kinds = {u.content_type.value for u in units}
    check("at least four content types found", len(kinds) >= 4, ", ".join(sorted(kinds)))
    check("validation rules detected", "ValidationRule" in kinds)
    check("definitions detected", "Definition" in kinds)

    manifest.stats = {"unit_count": len(units), "section_count": len(sections)}
    manifest_store.write(manifest)
    check("manifest written to data/manifests", manifest_store.exists(DOC_ID))

    # ---------------- skill generation ------------------------------------
    print("\n3. skill generation (map-reduce, or the deterministic fallback)")
    res = skill_service.generate(DOC_ID, DOMAIN)
    md, stats = res["skill_md"], res["stats"]
    degraded = bool(stats.get("notes"))
    print(f"     mode: {'DEGRADED (no LLM) — expected without ANTHROPIC_API_KEY' if degraded else 'live LLM map-reduce'}")
    check("frontmatter present", md.startswith("---\n") and "type: knowledge" in md)
    check("source_document in frontmatter", f"source_document: {DOC_ID}" in md)
    for heading in ("## Domain Overview", "## Key Concepts", "## Terminology",
                    "## Workflows", "## Constraints & Validation Rules",
                    "## Common Mistakes", "## References"):
        check(f"section {heading!r}", heading in md)
    check("rules carry inline citations", "(§ " in md)
    check("stats shaped per contract §8.4",
          {"unit_count", "section_count", "token_usage", "concept_count"} <= set(stats))
    if not degraded:
        check("token usage recorded", stats["token_usage"].get("total", 0) > 0,
              str(stats["token_usage"]))

    # ---------------- registry round trip ---------------------------------
    print("\n4. registry (publish -> list -> search -> load -> stale)")
    pub = skill_service.publish(DOC_ID, DOMAIN, md, {
        "name": DOMAIN, "description": "Smoke-test skill for the M1 pipeline.",
        "tags": ["smoke", "payments"], "concept_count": stats["concept_count"],
        # deliberately wrong: the service must overwrite all three
        "type": "capability", "source_checksum": "TAMPERED", "version": 99})
    meta = pub["metadata"]
    check("publish returns a path", bool(pub["path"]), pub["path"])
    check("type forced to knowledge", meta["type"] == "knowledge")
    check("source_checksum taken from the manifest",
          meta["source_checksum"] == manifest.checksum)
    check("client version ignored", meta["version"] == 1)

    again = skill_service.publish(DOC_ID, DOMAIN, md, {"name": DOMAIN})
    check("re-publish bumps the version", again["metadata"]["version"] == 2)

    listed = {m["name"]: m for m in registry_service.list_skills()}
    check("skill appears in the registry", DOMAIN in listed)
    check("seeded capability skill is in the registry",
          "change-impact-analysis" in listed,
          "type=" + str(listed.get("change-impact-analysis", {}).get("type")))
    hits = registry_service.search("smoke")
    check("keyword search finds it", bool(hits) and hits[0]["name"] == DOMAIN,
          f"score={hits[0]['score'] if hits else '-'}")
    check("search results carry a score", all("score" in h for h in hits))
    loaded = registry_service.load_skill(DOMAIN)
    check("load returns skill_md + metadata",
          loaded["skill_md"].startswith("---") and loaded["metadata"]["domain"] == DOMAIN)
    check("stale is False while the source is unchanged",
          loaded["metadata"]["stale"] is False)

    changed = manifest_store.read(DOC_ID)
    changed.checksum = "deadbeef" * 8              # what a re-ingested, edited PDF looks like
    manifest_store.write(changed)
    check("stale flips to True when the source changes",
          registry_service.load_skill(DOMAIN)["metadata"]["stale"] is True)

    # ---------------- phase 2: CRUD + audience scoping --------------------
    print("\n5. phase 2 — skill CRUD, audience scoping, role-scoped MCP tools")
    cap = f"{DOMAIN}-workflow"
    cap_md = ("---\nname: " + cap + "\ntype: capability\n---\n\n"
              "# Smoke workflow\n\n## Procedure\n1. compress_document\n2. query_document\n")
    try:
        skill_service.create_or_update(cap, {"name": cap, "skill_md": cap_md,
                                             "type": "knowledge"}, allow_create=True)
        check("authoring a knowledge skill is refused", False)
    except ValueError as e:
        check("authoring a knowledge skill is refused", "compiled, not authored" in str(e))

    created = skill_service.create_or_update(cap, {
        "name": cap, "description": "Smoke-test capability skill.", "skill_md": cap_md,
        "tags": ["smoke"], "audience": ["developer"],
        "requires_tools": ["compress_document", "query_document"],
        # the service must ignore both of these
        "version": 42, "source_checksum": "TAMPERED"}, allow_create=True)
    cmeta = created["metadata"]
    check("create returns a capability skill", cmeta["type"] == "capability", created["path"])
    check("create ignores client-owned fields",
          cmeta["version"] == 1 and cmeta["source_checksum"] == "")
    check("capability skill is never stale", cmeta["stale"] is False)

    try:
        skill_service.create_or_update(cap, {"name": cap, "skill_md": cap_md}, allow_create=True)
        check("duplicate create is rejected", False)
    except ValueError as e:
        check("duplicate create is rejected", str(e).startswith("exists:"))

    edited = skill_service.create_or_update(
        cap, {"description": "Edited.", "audience": ["developer", "product"]},
        allow_create=False)
    check("update bumps the version", edited["metadata"]["version"] == 2)
    check("update sets updated_at", bool(edited["metadata"]["updated_at"]))
    check("update rewrites audience", edited["metadata"]["audience"] == ["developer", "product"])

    try:
        skill_service.create_or_update(DOMAIN, {"skill_md": "# hand written"}, allow_create=False)
        check("generated skill_md is read-only", False)
    except ValueError as e:
        check("generated skill_md is read-only", "regenerate" in str(e))

    check("audience filter hides scoped skills",
          cap not in [m["name"] for m in registry_service.list_skills(audience="compliance")]
          and cap in [m["name"] for m in registry_service.list_skills(audience="product")])
    check("type filter works",
          all(m["type"] == "capability"
              for m in registry_service.list_skills(type="capability")))
    check("'all' audience is visible to every role",
          registry_service.visible_to({"audience": ["all"]}, "product") is True)

    try:
        from mcp_server import roles
        from mcp_server.tools import skills_dyn

        os.environ["SKE_ROLE"] = "product"
        tools = skills_dyn.dynamic_tools()
        check("MCP exposes one tool per visible skill",
              skills_dyn.tool_name(cap) in tools, ", ".join(sorted(tools)))
        os.environ["SKE_ROLE"] = "compliance"
        check("MCP tools respect the role", skills_dyn.tool_name(cap)
              not in skills_dyn.dynamic_tools())
        os.environ.pop("SKE_ROLE", None)
        check("write tools are off by default", roles.allow_write() is False)
    except Exception as e:      # noqa: BLE001 — the MCP SDK may be absent in a bare venv
        check("MCP tool modules importable", False, f"{type(e).__name__}: {e}")

    skill_service.delete(cap)
    check("delete removes the skill", not store.exists(cap))
    try:
        skill_service.delete(cap)
        check("deleting twice raises", False)
    except FileNotFoundError:
        check("deleting twice raises", True)

    # ---------------- cleanup ---------------------------------------------
    store.delete_skill(DOMAIN)
    manifest_store.delete(DOC_ID)
    pdf.unlink(missing_ok=True)
    tmp.rmdir()
    check("cleanup left nothing behind",
          not store.exists(DOMAIN) and not manifest_store.exists(DOC_ID))

    print(f"\n{len(PASSED)} passed, {len(FAILED)} failed"
          + (f" -> {', '.join(FAILED)}" if FAILED else ""))
    print(f"(data dir: {settings.data_dir})")
    return 1 if FAILED else 0


def _flat(sections: list) -> list:
    out = []
    for s in sections:
        out.append(s)
        out.extend(_flat(s.children))
    return out


if __name__ == "__main__":
    sys.exit(main())
