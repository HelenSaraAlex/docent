"""/api/sources/* — owner: Member B (12_MEM_B.MD P2).

Placeholder from the phase-2 integration commit. Shapes frozen in 10_INT_2.MD §5.4.
`POST` with kind:"github" must return 501 — presentation-only, never a fake success.
"""
from __future__ import annotations

from fastapi import APIRouter

router = APIRouter(tags=["sources"])
