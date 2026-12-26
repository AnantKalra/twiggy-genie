"""MCP server package. `build_mcp_app()` returns the ASGI app served at /mcp."""
from mcp.server.transport_security import TransportSecuritySettings
from starlette.responses import JSONResponse

from app.auth import user_from_token
from app.db import SessionLocal
from app.mcp_server.server import mcp


def build_mcp_app():
    # stateless_http: every request stands alone (no server-side session), so it survives
    # restarts and needs no sticky routing. json_response: plain JSON replies, simplest for clients.
    # DNS-rebinding protection is for localhost-only servers; ours is public and token-protected.
    inner = mcp.streamable_http_app(
        streamable_http_path="/mcp", stateless_http=True, json_response=True,
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )

    async def app(scope, receive, send):
        """Reject requests without a valid bearer token before they reach MCP (HTTP 401)."""
        if scope["type"] == "http" and scope["path"].rstrip("/") == "/mcp":
            headers = {k.decode().lower(): v.decode() for k, v in scope["headers"]}
            auth = headers.get("authorization", "")
            token = auth[7:] if auth.lower().startswith("bearer ") else ""
            with SessionLocal() as db:
                ok = bool(token) and user_from_token(db, token) is not None
            if not ok:
                resp = JSONResponse({"error": "UNAUTHORIZED",
                                     "message": "Send 'Authorization: Bearer <token>'. "
                                                "Get a test token from POST /api/eval/token."},
                                    status_code=401, headers={"WWW-Authenticate": "Bearer"})
                return await resp(scope, receive, send)
        return await inner(scope, receive, send)

    return app
