"""Source sync + refresh scheduler — owner: Member B (12_MEM_B.MD P2).

Placeholder from the phase-2 integration commit: `backend/app.py`'s lifespan calls
`start_scheduler()` inside a try/except, so this stub keeps the API bootable until B
lands the real loop. Signatures are fixed in 10_INT_2.MD §5.4.
"""
from __future__ import annotations

import logging

log = logging.getLogger(__name__)


async def start_scheduler() -> None:
    """No-op until the source scheduler lands (12_MEM_B.MD P2)."""
    log.info("[sources] scheduler stub — no sources configured yet")
