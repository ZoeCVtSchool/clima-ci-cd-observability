from contextlib import asynccontextmanager
import logging
import os
import sqlite3
from pathlib import Path
from typing import AsyncIterator

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from opentelemetry import metrics, trace
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.sqlite3 import SQLite3Instrumentor
from opentelemetry.sdk.resources import Resource

DATABASE_PATH = Path(os.getenv("DATABASE_PATH", "/tmp/clima-demo.db"))
STATIC_DIR = Path(__file__).parent / "static"
SEED_DATA = (
    ("queretaro", "Querétaro", 25, "Soleado", 45),
    ("monterrey", "Monterrey", 31, "Parcialmente nublado", 38),
    ("ciudad-de-mexico", "Ciudad de México", 22, "Nublado", 56),
)

logger = logging.getLogger("clima")


def configure_telemetry() -> None:
    endpoint = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT")
    if not endpoint:
        return

    from opentelemetry.exporter.otlp.proto.http._log_exporter import OTLPLogExporter
    from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.sdk._logs import LoggerProvider, LoggingHandler
    from opentelemetry.sdk._logs.export import BatchLogRecordProcessor
    from opentelemetry.sdk.metrics import MeterProvider
    from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor

    base = endpoint.rstrip("/")
    resource = Resource.create(
        {
            "service.name": os.getenv("OTEL_SERVICE_NAME", "clima-api"),
            "service.version": "1.0.0",
            "deployment.environment": os.getenv("APP_ENV", "development"),
        }
    )

    trace_provider = TracerProvider(resource=resource)
    trace_provider.add_span_processor(
        BatchSpanProcessor(OTLPSpanExporter(endpoint=f"{base}/v1/traces"))
    )
    trace.set_tracer_provider(trace_provider)

    metric_reader = PeriodicExportingMetricReader(
        OTLPMetricExporter(endpoint=f"{base}/v1/metrics"),
        export_interval_millis=10_000,
    )
    metrics.set_meter_provider(
        MeterProvider(resource=resource, metric_readers=[metric_reader])
    )

    logger_provider = LoggerProvider(resource=resource)
    logger_provider.add_log_record_processor(
        BatchLogRecordProcessor(OTLPLogExporter(endpoint=f"{base}/v1/logs"))
    )
    logging.getLogger().addHandler(
        LoggingHandler(level=logging.INFO, logger_provider=logger_provider)
    )
    logging.getLogger().setLevel(logging.INFO)


configure_telemetry()
if os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT"):
    SQLite3Instrumentor().instrument()

def initialize_database() -> None:
    DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(DATABASE_PATH) as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS weather (
                slug TEXT PRIMARY KEY,
                city TEXT NOT NULL,
                temperature_c INTEGER NOT NULL,
                condition TEXT NOT NULL,
                humidity_pct INTEGER NOT NULL
            )
            """
        )
        connection.executemany(
            """
            INSERT OR IGNORE INTO weather
                (slug, city, temperature_c, condition, humidity_pct)
            VALUES (?, ?, ?, ?, ?)
            """,
            SEED_DATA,
        )


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    initialize_database()
    logger.info("Application started")
    yield


app = FastAPI(title="Clima Demo API", version="1.0.0", lifespan=lifespan)
if os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT"):
    FastAPIInstrumentor.instrument_app(app)


@app.get("/", include_in_schema=False)
def home() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/weather/{city}")
def get_weather(city: str) -> dict[str, object]:
    connection = sqlite3.connect(DATABASE_PATH)
    try:
        connection.row_factory = sqlite3.Row
        cursor = connection.cursor()
        cursor.execute(
            """
            SELECT city, temperature_c, condition, humidity_pct
            FROM weather
            WHERE slug = ?
            """,
            (city.casefold(),),
        )
        row = cursor.fetchone()
    finally:
        connection.close()

    if row is None:
        logger.warning("Weather lookup not found", extra={"city": city})
        raise HTTPException(status_code=404, detail="Ciudad no encontrada")

    logger.info("Weather lookup completed", extra={"city": row["city"]})
    return dict(row)


@app.get("/api/error")
def simulated_error() -> None:
    logger.error("Simulated application error requested")
    raise HTTPException(status_code=500, detail="Error de demostración")
