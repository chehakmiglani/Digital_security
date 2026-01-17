from fastapi import FastAPI
from apps.api.routers import alerts, incidents, actions

app = FastAPI(title="Incident Agent", version="0.1.0")

app.include_router(alerts.router, prefix="/alerts", tags=["alerts"])
app.include_router(incidents.router, prefix="/incidents", tags=["incidents"])
app.include_router(actions.router, tags=["actions"])


@app.get("/health")
async def health():
    return {"status": "ok"}
