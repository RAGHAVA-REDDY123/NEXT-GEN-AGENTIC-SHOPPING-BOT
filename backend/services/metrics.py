from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, Histogram, generate_latest

HTTP_REQUESTS_TOTAL = Counter(
    "shoppilot_http_requests_total",
    "Total HTTP requests served by the API",
    ["method", "path", "status_code"],
)

HTTP_REQUEST_DURATION_SECONDS = Histogram(
    "shoppilot_http_request_duration_seconds",
    "HTTP request latency in seconds",
    ["method", "path"],
    buckets=(0.01, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0),
)

ACTIVE_WEBSOCKET_CONNECTIONS = Gauge(
    "shoppilot_active_websocket_connections",
    "Current active WebSocket chat sessions",
)

CHAT_TURNS_TOTAL = Counter(
    "shoppilot_chat_turns_total",
    "Total chat turns processed",
    ["route", "status"],
)

CHAT_TURN_DURATION_SECONDS = Histogram(
    "shoppilot_chat_turn_duration_seconds",
    "End-to-end chat turn duration in seconds",
    ["route"],
    buckets=(0.25, 0.5, 1.0, 2.0, 4.0, 8.0, 15.0, 30.0),
)

CHAT_FIRST_TOKEN_LATENCY_SECONDS = Histogram(
    "shoppilot_chat_first_token_latency_seconds",
    "Time from user message to first streamed response token in seconds",
    buckets=(0.1, 0.25, 0.5, 1.0, 2.0, 4.0, 8.0, 15.0),
)

STREAMED_TOKENS_TOTAL = Counter(
    "shoppilot_streamed_tokens_total",
    "Total token chunks streamed to chat clients",
)

TOOL_CALLS_TOTAL = Counter(
    "shoppilot_tool_calls_total",
    "Total backend tool executions",
    ["tool_name"],
)

TOOL_DURATION_SECONDS = Histogram(
    "shoppilot_tool_duration_seconds",
    "Tool execution latency in seconds",
    ["tool_name"],
    buckets=(0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0),
)

CATALOGUE_SEARCH_TOTAL = Counter(
    "shoppilot_catalogue_search_total",
    "Total product catalogue searches by status and match type",
    ["status", "match_type"],
)

CATALOGUE_SEARCH_TOP_SIMILARITY = Histogram(
    "shoppilot_catalogue_search_top_similarity",
    "Distribution of top semantic similarity scores in product searches",
    buckets=(0.2, 0.35, 0.45, 0.52, 0.6, 0.7, 0.8, 0.9, 1.0),
)


def normalize_http_path(request):
    route = request.scope.get("route")
    if route is not None and getattr(route, "path", None):
        return route.path
    return request.url.path


def record_search_result(result):
    status = str(result.get("status", "ok"))
    match_type = str(result.get("match_type", "exact"))
    CATALOGUE_SEARCH_TOTAL.labels(status=status, match_type=match_type).inc()

    top_sim = float(result.get("top_similarity", 0.0) or 0.0)
    if top_sim > 0.0:
        CATALOGUE_SEARCH_TOP_SIMILARITY.observe(top_sim)
    return result


def export_metrics():
    return generate_latest(), CONTENT_TYPE_LATEST
