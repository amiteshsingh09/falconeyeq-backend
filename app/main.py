from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.database import engine
from app.middleware.logging import RequestLoggingMiddleware
from app.middleware.rls import RLSMiddleware

from app.auth.router import router as auth_router
from app.webhook.router import router as webhook_router
from app.transactions.router import router as txn_router
from app.customers.router import router as customer_router
from app.alerts.router import router as alert_router
from app.sar.router import router as sar_router
from app.cases.router import router as case_router
from app.dashboard.router import router as dashboard_router
from app.admin.router import router as admin_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield
    await engine.dispose()


app = FastAPI(
    title="Falcon IQ — AML Platform",
    version="1.0.0",
    docs_url="/api/docs",
    redoc_url="/api/redoc",
    openapi_url="/api/openapi.json",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"] if settings.APP_ENV == "development" else [],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(RequestLoggingMiddleware)
app.add_middleware(RLSMiddleware)

PREFIX = "/api/v1"

app.include_router(auth_router,        prefix=f"{PREFIX}/auth",         tags=["Auth"])
app.include_router(webhook_router,     prefix=f"{PREFIX}/webhook",      tags=["Webhook"])
app.include_router(txn_router,         prefix=f"{PREFIX}/transactions",  tags=["Transactions"])
app.include_router(customer_router,    prefix=f"{PREFIX}/customers",     tags=["Customers"])
app.include_router(alert_router,       prefix=f"{PREFIX}/alerts",        tags=["Alerts"])
app.include_router(sar_router,         prefix=f"{PREFIX}/sar",           tags=["SAR"])
app.include_router(case_router,        prefix=f"{PREFIX}/cases",         tags=["Cases"])
app.include_router(dashboard_router,   prefix=f"{PREFIX}/dashboard",     tags=["Dashboard"])
app.include_router(admin_router,       prefix=f"{PREFIX}/admin",         tags=["Admin"])


@app.get("/health", tags=["Health"])
async def health():
    return {"status": "ok", "version": "1.0.0"}
