from fastapi import APIRouter, Depends

from ...core.security import require_authenticated
from . import (
    ai_assistant,
    analytics,
    chargers,
    customers,
    monitoring,
    ocpp_ops,
    partners,
    payments,
    rfid,
    settings,
    stations,
    team,
    tickets,
    upgrade,
    upi,
    wallets,
    whatsapp,
)
from ...ocpi.router import ocpi_admin_router

api_router = APIRouter(dependencies=[Depends(require_authenticated)])
for module in (
    analytics,
    monitoring,
    customers,
    partners,
    payments,
    stations,
    chargers,
    upi,
    ocpp_ops,
    rfid,
    tickets,
    whatsapp,
    wallets,
    team,
    settings,
    ai_assistant,
    upgrade,
):
    api_router.include_router(module.router)
api_router.include_router(ocpi_admin_router)
