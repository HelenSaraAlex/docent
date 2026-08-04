"""Cross-document validation (design doc §18) — owner: M3. STUB.

Response shape is FROZEN in contract §8.3 (it drives Tab 4).

DIRECTION (frozen, deliberately named to be unambiguous):
  rules_document_id   -- the doc we READ ValidationRule/Exception units FROM (the checklist)
  checked_document_id -- the doc we RETRIEVE EVIDENCE FROM and judge (the policy)

A Relationship {type:"validates", target_document_id: X} on document B means
rules_document_id = B, checked_document_id = X. This is the one thing everyone
gets backwards — read contract §7 before writing this or its UI.

A rule with no relevant section in the checked doc is `unclear`, never a false pass.
"""
from __future__ import annotations


def validate(rules_document_id: str, checked_document_id: str,
             max_rules: int = 20) -> dict:
    raise NotImplementedError("M3: validation_service.validate")
