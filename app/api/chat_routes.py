"""Genie chat endpoint. Streams events with Server-Sent Events (SSE): one `data: {...}` line each."""
import json
import logging

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, Field

from app.agent import genie
from app.auth import _bearer, current_user
from app.config import settings
from app.models import User

router = APIRouter(prefix="/api/chat", tags=["genie"])
log = logging.getLogger("genie")


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=1000)


@router.post("")
async def chat(body: ChatIn, user: User = Depends(current_user),
               creds: HTTPAuthorizationCredentials = Depends(_bearer)):
    async def events():
        if not settings.api_key:
            yield _sse({"type": "error", "message": "No LLM API key configured on the server (GEMINI_API_KEY)."})
            return
        try:
            async for ev in genie.run_turn(user, creds.credentials, body.message.strip()):
                yield _sse(ev)
        except Exception as e:  # report instead of silently dropping the stream
            root = _root_cause(e)
            log.exception("Genie turn failed")
            yield _sse({"type": "error", "message": f"Genie hit an error: {type(root).__name__}: {str(root)[:300]}"})

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.post("/reset")
def reset(user: User = Depends(current_user)):
    genie.reset_conversation(user.id)
    return {"ok": True}


def _root_cause(e: BaseException) -> BaseException:
    """Async libraries wrap errors in ExceptionGroups; dig out the first real one."""
    while isinstance(e, BaseExceptionGroup) and e.exceptions:
        e = e.exceptions[0]
    return e


def _sse(event: dict) -> str:
    return f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
