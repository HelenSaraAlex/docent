"""FastAPI composition root — tolerant router mounting (contract §7.3).

Owner: M2. This is the ONLY place routers are mounted.

Every router mounts inside try/except so a missing or broken module never blocks
another member's demo path. Check GET /api/health to see what actually mounted.
"""
import asyncio
import importlib
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

logging.basicConfig(level=logging.INFO,
                    format="%(asctime)s %(levelname)s %(name)s %(message)s")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Warm the embedding model here (3-8s, ~90MB) so the first user request isn't
    # the one that pays for it. Tolerant: if torch or the model is missing, the API
    # still comes up and only the embedding paths fail.
    try:
        from embeddings.base import get_provider

        p = get_provider()
        logging.info("embedding provider ready: %s dim=%d", p.name, p.dim)
    except Exception as e:      # noqa: BLE001
        logging.warning("embedding provider not ready: %s: %s", type(e).__name__, e)

    # B's Confluence sync scheduler (12_MEM_B.MD §P2). Tolerant like everything else
    # here: a missing/broken sources package must never block the rest of the API.
    scheduler_task = None
    try:
        from backend.services import sync_service

        scheduler_task = asyncio.create_task(sync_service.start_scheduler())
        logging.info("source sync scheduler started")
    except Exception as e:      # noqa: BLE001
        logging.warning("source sync scheduler not started: %s: %s", type(e).__name__, e)

    yield

    if scheduler_task is not None:
        scheduler_task.cancel()


app = FastAPI(title="Semantic Knowledge Engine", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

MOUNTED: list[str] = []
FAILED: dict[str, str] = {}

for mod, name in [("documents", "documents"), ("query", "query"), ("validation", "validation"),
                  ("skills", "skills"), ("registry", "registry"),
                  ("impact", "impact"), ("sources", "sources"),
                  ("kbs", "kbs")]:
    try:
        m = importlib.import_module(f"backend.routes.{mod}")
        app.include_router(m.router, prefix="/api")
        MOUNTED.append(name)
        logging.info("router %s mounted", name)
    except Exception as e:      # noqa: BLE001 — deliberate: a broken module must not block others
        FAILED[name] = f"{type(e).__name__}: {e}"
        logging.warning("router %s not mounted: %s", name, e)


@app.get("/api/health")
def health():
    # NOTE: the contract §7.3 snippet is `[r.path for r in app.routes]`, which raises
    # AttributeError on current FastAPI — app.routes also holds _IncludedRouter entries
    # with no .path. Same response shape, version-safe access.
    return {"ok": True,
            "routers": sorted({p for r in app.routes if (p := getattr(r, "path", None))}),
            "mounted": MOUNTED,      # module names, so an empty stub router still shows up
            "failed": FAILED}        # name -> import error, for "find its owner immediately"
