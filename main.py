from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from backend.api import router
from backend.config import settings
from backend.mcp_server import mcp, reset_request_token, set_request_token
from backend.security import decode_access_token
from backend.seed import initialize_database


@asynccontextmanager
async def lifespan(_: FastAPI):
    if settings.environment.casefold() in {"prod", "production"} and (
        settings.jwt_secret == "development-only-change-this-secret" or len(settings.jwt_secret) < 32
    ):
        raise RuntimeError("Production requires a JWT_SECRET of at least 32 characters")
    initialize_database()
    async with mcp.session_manager.run():
        yield


app = FastAPI(title="Twiggy Genie Commerce API", version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def authenticate_mcp(request: Request, call_next):
    if request.url.path == "/mcp" or request.url.path.startswith("/mcp/"):
        if request.method == "OPTIONS":
            return await call_next(request)
        authorization = request.headers.get("authorization", "")
        scheme, _, token = authorization.partition(" ")
        if scheme.lower() != "bearer" or not token:
            return JSONResponse(status_code=401, content={"detail": "Bearer token required"})
        try:
            decode_access_token(token)
        except HTTPException:
            return JSONResponse(status_code=401, content={"detail": "Invalid or expired bearer token"})
        marker = set_request_token(token)
        try:
            return await call_next(request)
        finally:
            reset_request_token(marker)
    return await call_next(request)


app.include_router(router)


@app.get("/health")
def health():
    return {"status": "ok"}


app.mount("/", mcp.streamable_http_app())
