"""documents routes — owner: M2. STUB: replace with the real implementation.

Thin adapter only (contract §14): validate input, call a service, shape the
response. If a route body exceeds ~15 lines it belongs in backend/services/.
Endpoints and response shapes are frozen in contract §8.

Delete the NotImplementedError guard when you implement this file.
"""
from fastapi import APIRouter

router = APIRouter(tags=["documents"])

# TODO(M2): implement the contract §8 endpoints for "documents".
