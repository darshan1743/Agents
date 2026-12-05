from prometheus_client import Counter, Gauge, Histogram

HTTP_REQUESTS_TOTAL = Counter(
    "app_http_requests_total",
    "Total HTTP requests handled by the service",
    ["method", "path", "status_code"],
)

HTTP_REQUEST_DURATION_SECONDS = Histogram(
    "app_http_request_duration_seconds",
    "HTTP request latency in seconds",
    ["method", "path"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0),
)

HTTP_ERRORS_TOTAL = Counter(
    "app_http_errors_total",
    "Total unhandled or 5xx HTTP errors",
    ["method", "path", "error_type"],
)

DB_POOL_CHECKED_OUT = Gauge(
    "app_db_pool_checked_out",
    "Current number of checked-out SQLAlchemy database connections",
)

ACTIVE_CHAOS_FAULTS = Gauge(
    "app_active_chaos_faults",
    "Indicates whether a chaos fault is currently active (1=active, 0=inactive)",
    ["fault_type"],
)
