from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.db import check_db_connection
from app.routers.jobs import router as jobs_router

app = FastAPI(title="JobPilot AI Backend")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(jobs_router)


@app.get("/health")
def health():
    try:
        check_db_connection()
        return {"status": "ok", "database": "connected"}
    except Exception as exc:
        return {"status": "error", "database": "unreachable", "detail": str(exc)}
