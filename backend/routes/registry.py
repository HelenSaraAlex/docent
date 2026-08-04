"""registry routes — owner: M1 (Day 2). STUB: replace with the real implementation.

Thin adapter only (contract §14): validate input, call a service, shape the
response. If a route body exceeds ~15 lines it belongs in backend/services/.
Endpoints and response shapes are frozen in contract §8.

Delete the NotImplementedError guard when you implement this file.
"""
from fastapi import APIRouter

router = APIRouter(tags=["registry"])

# TODO(M1 (Day 2)): implement the contract §8 endpoints for "registry".
