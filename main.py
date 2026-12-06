import logging

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s — %(message)s",
)

from fastapi import FastAPI, Depends
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from database import get_db

from dependencies.auth_handler import auth_handler
from endpoints.account_deletion import account_deletion_router
from endpoints.authentication import authentication_router
from endpoints.bobobidou import bobobidou_router
from endpoints.revenuecat import revenuecat_router

logger = logging.getLogger(__name__)

# No CORS middleware: the only clients are the mobile app and the account deletion
# pages, served by this backend
app = FastAPI(title="Bobobidou backend", docs_url="/docs")

app.include_router(bobobidou_router, dependencies=[Depends(auth_handler)])
app.include_router(authentication_router)
app.include_router(account_deletion_router)
# Authenticated by the header RevenueCat sends, not by our JWTs
app.include_router(revenuecat_router)


@app.get("/health")
def health():
    return {"status": "ok"}


# Called weekly by a scheduled job: the free Supabase project is paused after 7 days
# without database activity. Unauthenticated, it only runs `SELECT 1`
@app.get("/health/db")
async def health_db(db: Session = Depends(get_db)):
    try:
        db.execute(text("SELECT 1"))
    except Exception:
        logger.exception("Database health check failed")
        return JSONResponse(status_code=503, content={"status": "error", "database": "unreachable"})
    return {"status": "ok", "database": "ok"}
