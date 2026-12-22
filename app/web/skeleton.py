"""Health-only entry point for the temporary Render deployment."""
from fastapi import FastAPI

app = FastAPI(title="NDR Rescue skeleton", docs_url=None, redoc_url=None, openapi_url=None)


@app.get("/health")
def health():
    return {"service": "ndr-rescue", "status": "ok", "mode": "skeleton"}
