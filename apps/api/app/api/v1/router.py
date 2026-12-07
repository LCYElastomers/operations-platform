from fastapi import APIRouter

from app.api.v1 import health
from app.assignments import router as assignments
from app.auth import admin_router
from app.auth import router as auth
from app.documents import router as documents
from app.notifications import router as notifications
from app.quality.car import router as quality_cars
from app.quality.cost import router as quality_cost
from app.quality.moisture import ingestion_router as moisture_ingestion
from app.quality.moisture import router as moisture
from app.reports import router as reports
from app.safety import router as safety
from app.safety.observations import router as safety_observations
from app.safety.performance import router as safety_performance
from app.safety.psm import router as safety_psm
from app.safety.records import router as safety_records
from app.safety.trir import router as safety_trir

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(admin_router.router)
api_router.include_router(notifications.router)
api_router.include_router(admin_router.directory_router)
api_router.include_router(assignments.router)
api_router.include_router(documents.router)
api_router.include_router(moisture.router)
api_router.include_router(moisture_ingestion.router)
api_router.include_router(quality_cost.router)
api_router.include_router(quality_cars.router)
api_router.include_router(safety.router)
api_router.include_router(safety_records.router)
api_router.include_router(safety_observations.router)
api_router.include_router(safety_performance.router)
api_router.include_router(safety_trir.router)
api_router.include_router(safety_psm.router)
api_router.include_router(reports.router)
