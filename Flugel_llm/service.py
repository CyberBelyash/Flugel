import os
from typing import Any

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from llm_functions import llm_completion, llm_message


app = FastAPI(title="Flugel LLM Service")


class ChatRequest(BaseModel):
    system_prompt: str
    user_prompt: str
    timeout_seconds: float = Field(default=120, gt=0, le=600)


class CompletionRequest(BaseModel):
    messages: list[dict[str, Any]] = Field(min_length=1)
    tools: list[dict[str, Any]] = Field(min_length=1)
    timeout_seconds: float = Field(default=150, gt=0, le=600)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "flugel-llm"}


@app.post("/chat")
def chat(request: ChatRequest) -> dict[str, Any]:
    if not os.getenv("OPENROUTER_API_KEY"):
        raise HTTPException(status_code=503, detail="OPENROUTER_API_KEY is not configured")

    manager, task_id = llm_message(request.system_prompt, request.user_prompt)
    try:
        content, reasoning_details = manager.get_result(
            task_id,
            timeout=request.timeout_seconds,
        )
        return {"content": content, "reasoning_details": reasoning_details}
    except TimeoutError as exc:
        raise HTTPException(status_code=504, detail="LLM request timed out") from exc
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail=f"LLM request failed: {type(exc).__name__}",
        ) from exc
    finally:
        manager.cleanup()


@app.post("/completion")
def completion(request: CompletionRequest) -> dict[str, Any]:
    if not os.getenv("OPENROUTER_API_KEY"):
        raise HTTPException(status_code=503, detail="OPENROUTER_API_KEY is not configured")

    manager, task_id = llm_completion(request.messages, request.tools)
    try:
        message = manager.get_result(task_id, timeout=request.timeout_seconds)
        return {"message": message}
    except TimeoutError as exc:
        raise HTTPException(status_code=504, detail="LLM completion timed out") from exc
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail=f"LLM completion failed: {type(exc).__name__}: {exc}",
        ) from exc
    finally:
        manager.cleanup()