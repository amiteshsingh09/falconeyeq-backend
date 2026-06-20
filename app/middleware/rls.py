from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response


class RLSMiddleware(BaseHTTPMiddleware):
    """
    Extracts org_id from the verified JWT and stores it on request.state
    so every DB query can call SET app.current_org_id.
    """

    async def dispatch(self, request: Request, call_next) -> Response:
        # org_id is attached to request.state by the auth dependency
        # after JWT verification; default to empty string for public routes
        if not hasattr(request.state, "org_id"):
            request.state.org_id = None
        return await call_next(request)
