import asyncio
import logging
from fastapi import FastAPI
from app.routers.search_router import router as search_router
from app import rabbitmq
from app.logging_config import configure_logging

configure_logging("search_service")

logger = logging.getLogger(__name__)

app = FastAPI(title="Search Service")

from prometheus_fastapi_instrumentator import Instrumentator

Instrumentator().instrument(app).expose(
    app,
    endpoint="/metrics",
    include_in_schema=False
)

@app.on_event("startup")
async def startup():
    loop = asyncio.get_event_loop()
    asyncio.ensure_future(rabbitmq.consume(loop))
    logger.info("Search service started")
    
app.include_router(search_router)