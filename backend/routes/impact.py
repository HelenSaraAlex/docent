"""/api/impact — owner: Member B (12_MEM_B.MD P1).

Placeholder from the phase-2 integration commit: the router exists so app.py can mount
it and the frontend can be built against the fixture. B fills in the single POST.
Shape frozen in 10_INT_2.MD §5.3.
"""
from __future__ import annotations

from fastapi import APIRouter

router = APIRouter(tags=["impact"])
