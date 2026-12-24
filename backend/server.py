import asyncio
import json
import os
import sys
import time
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from langchain_core.messages import HumanMessage
from sqlalchemy import select

project_root = Path(__file__).resolve().parents[1]
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

load_dotenv(project_root / ".env")

from backend.database.connection import check_db_connection, get_db_session
from backend.graph.workflow import shopping_workflow
from backend.models.product import PolicySection
from backend.services.embeddings import get_embedding_model, get_reranker
from backend.services.metrics import (
    ACTIVE_WEBSOCKET_CONNECTIONS,
    CHAT_FIRST_TOKEN_LATENCY_SECONDS,
    CHAT_TURN_DURATION_SECONDS,
    CHAT_TURNS_TOTAL,
    HTTP_REQUEST_DURATION_SECONDS,
    HTTP_REQUESTS_TOTAL,
    STREAMED_TOKENS_TOTAL,
    TOOL_CALLS_TOTAL,
    TOOL_DURATION_SECONDS,
    export_metrics,
    normalize_http_path,
)
from backend.services.product_details import get_product_details
from backend.services.product_search import run_product_search


@asynccontextmanager
async def lifespan(app: FastAPI):
    db_status = check_db_connection()
    if db_status.get("status") != "connected":
        print(f"Warning: database initialization failed: {db_status.get('error')}")
    get_embedding_model()
    get_reranker()
    yield


app = FastAPI(title="Product & Policy Intelligence Concierge API", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def record_http_metrics(request: Request, call_next):
    if request.url.path == "/metrics":
        return await call_next(request)

    start_time = time.perf_counter()
    status_code = 500
    try:
        response = await call_next(request)
        status_code = response.status_code
        return response
    finally:
        elapsed = time.perf_counter() - start_time
        path_label = normalize_http_path(request)
        HTTP_REQUESTS_TOTAL.labels(
            method=request.method,
            path=path_label,
            status_code=str(status_code),
        ).inc()
        HTTP_REQUEST_DURATION_SECONDS.labels(
            method=request.method,
            path=path_label,
        ).observe(elapsed)


@app.get("/metrics")
def prometheus_metrics():
    payload, content_type = export_metrics()
    return Response(content=payload, media_type=content_type)


@app.get("/api/health")
def health_check():
    db_status = check_db_connection()
    return {
        "status": "ok",
        "database": db_status.get("status"),
        "pgvector": db_status.get("pgvector_installed"),
    }


@app.get("/api/products/featured")
def get_featured_products(limit: int = 8):
    with get_db_session() as db:
        result = run_product_search(db, limit=min(max(limit, 1), 24))
    return {"products": result.get("products", [])}


@app.get("/api/products/{identifier}")
def get_product(identifier: str, review_topic: str = "summary"):
    with get_db_session() as db:
        product = get_product_details(db, identifier, review_topic=review_topic)
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")
    return product


@app.get("/api/policy")
def get_store_policy():
    with get_db_session() as db:
        rows = db.execute(select(PolicySection).order_by(PolicySection.section_code)).scalars().all()

    sections = []
    for row in rows:
        sections.append(
            {
                "section_code": row.section_code,
                "category": row.category,
                "title": row.title,
                "content": row.content,
            }
        )
    return {"sections": sections}


_TOOL_LABELS = {
    "search_catalogue": "Searching product catalogue...",
    "get_product_details": "Checking specs, stock & verified reviews...",
    "search_policy": "Reading official store policy...",
    "comparison_pipeline": "Comparing product specifications...",
}


def _extract_products_from_tool(tool_name, raw_output):
    content = raw_output.content if hasattr(raw_output, "content") else raw_output
    if not isinstance(content, str):
        return []

    try:
        parsed = json.loads(content)
    except ValueError:
        return []

    if not isinstance(parsed, dict) or parsed.get("status") != "ok":
        return []
    if tool_name == "search_catalogue":
        products = parsed.get("products")
        return products[:6] if isinstance(products, list) else []
    if tool_name == "get_product_details" and "pid" in parsed:
        return [parsed]
    return []


async def _run_chat_turn(websocket, thread_id, user_message, request_id):
    def with_request_id(payload):
        if request_id:
            payload["request_id"] = request_id
        return payload

    turn_start = time.perf_counter()
    route_name = "shopping_agent"
    tool_starts = {}
    config = {"configurable": {"thread_id": thread_id}}
    await websocket.send_json(with_request_id({"type": "thinking_start"}))
    full_response = ""
    sent_tokens = False

    def observe_first_token():
        if not sent_tokens:
            CHAT_FIRST_TOKEN_LATENCY_SECONDS.observe(time.perf_counter() - turn_start)

    try:
        async for event in shopping_workflow.astream_events(
            {"messages": [HumanMessage(content=user_message)]},
            config=config,
            version="v2",
        ):
            kind = event.get("event")
            name = event.get("name", "")
            metadata = event.get("metadata", {}) or {}
            node_name = metadata.get("langgraph_node", "")

            if node_name == "comparison_pipeline":
                route_name = "comparison_pipeline"

            if kind == "on_tool_start" and name in _TOOL_LABELS:
                tool_starts[name] = time.perf_counter()
                TOOL_CALLS_TOTAL.labels(tool_name=name).inc()
                await websocket.send_json(with_request_id({"type": "tool_start", "tool": name, "label": _TOOL_LABELS[name]}))

            elif kind == "on_tool_end" and name in _TOOL_LABELS:
                if name in tool_starts:
                    TOOL_DURATION_SECONDS.labels(tool_name=name).observe(time.perf_counter() - tool_starts.pop(name))
                await websocket.send_json(with_request_id({"type": "tool_end", "tool": name}))
                products = _extract_products_from_tool(name, event.get("data", {}).get("output"))
                if products:
                    await websocket.send_json(with_request_id({"type": "products_found", "products": products}))

            elif kind == "on_chat_model_stream" and node_name in ("shopping_agent", "comparison_pipeline"):
                chunk = event.get("data", {}).get("chunk")
                if chunk and not getattr(chunk, "tool_calls", None) and not getattr(chunk, "tool_call_chunks", None):
                    token = getattr(chunk, "content", "")
                    if isinstance(token, str) and token:
                        observe_first_token()
                        STREAMED_TOKENS_TOTAL.inc()
                        full_response += token
                        sent_tokens = True
                        await websocket.send_json(with_request_id({"type": "token", "token": token}))

            elif kind == "on_chain_end" and node_name in ("shopping_agent", "comparison_pipeline"):
                output = event.get("data", {}).get("output")
                if isinstance(output, dict) and output.get("messages"):
                    last_msg = output["messages"][-1]
                    text_content = getattr(last_msg, "content", "")
                    if text_content and not getattr(last_msg, "tool_calls", None) and not sent_tokens:
                        observe_first_token()
                        STREAMED_TOKENS_TOTAL.inc()
                        full_response = text_content
                        sent_tokens = True
                        await websocket.send_json(with_request_id({"type": "token", "token": text_content}))

        CHAT_TURNS_TOTAL.labels(route=route_name, status="ok").inc()
        CHAT_TURN_DURATION_SECONDS.labels(route=route_name).observe(time.perf_counter() - turn_start)
        await websocket.send_json(with_request_id({"type": "done", "content": full_response}))
    except asyncio.CancelledError:
        CHAT_TURNS_TOTAL.labels(route=route_name, status="cancelled").inc()
        return
    except Exception as exc:
        CHAT_TURNS_TOTAL.labels(route=route_name, status="error").inc()
        CHAT_TURN_DURATION_SECONDS.labels(route=route_name).observe(time.perf_counter() - turn_start)
        await websocket.send_json(with_request_id({"type": "error", "message": str(exc)}))


@app.websocket("/ws/chat/{session_id}")
async def websocket_chat_endpoint(websocket: WebSocket, session_id: str):
    await websocket.accept()
    ACTIVE_WEBSOCKET_CONNECTIONS.inc()
    active_thread_id = session_id
    active_task = None

    async def cancel_active_turn():
        nonlocal active_task
        if active_task and not active_task.done():
            active_task.cancel()
            try:
                await active_task
            except (asyncio.CancelledError, Exception):
                pass
        active_task = None

    try:
        while True:
            raw_text = await websocket.receive_text()
            msg_type = "message"
            user_message = raw_text.strip()
            request_id = None
            try:
                payload = json.loads(raw_text)
                if isinstance(payload, dict):
                    msg_type = str(payload.get("type", "message")).lower()
                    user_message = str(payload.get("message") or payload.get("content") or "").strip()
                    raw_rid = payload.get("request_id")
                    request_id = str(raw_rid) if raw_rid else None
            except ValueError:
                pass

            if msg_type == "stop":
                await cancel_active_turn()
                continue

            if msg_type == "clear":
                await cancel_active_turn()
                active_thread_id = f"{session_id}-{os.urandom(3).hex()}"
                await websocket.send_json({"type": "cleared"})
                continue

            if not user_message:
                continue

            await cancel_active_turn()
            active_task = asyncio.create_task(
                _run_chat_turn(websocket, active_thread_id, user_message, request_id)
            )
    except WebSocketDisconnect:
        await cancel_active_turn()
        return
    finally:
        ACTIVE_WEBSOCKET_CONNECTIONS.dec()


if __name__ == "__main__":
    import uvicorn

    port = int(os.getenv("PORT", "8000"))
    uvicorn.run("backend.server:app", host="0.0.0.0", port=port, reload=True)
