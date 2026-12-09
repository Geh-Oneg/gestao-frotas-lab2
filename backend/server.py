from dotenv import load_dotenv
from pathlib import Path
import os
from fastapi import FastAPI
from starlette.middleware.cors import CORSMiddleware

load_dotenv(Path(__file__).parent / ".env")

from core.shared import client, db, seed_admin
from routes import auth, password_resets, users, vehicles, service_orders, stats, companies, workshop    

app = FastAPI()

@app.on_event("startup")
async def startup():
    # Non-destructive: legacy global indexes may remain until a controlled migration.
    await db.users.create_index([("company_id", 1), ("matricula", 1)], unique=True,
                                partialFilterExpression={"company_id": {"$type": "string"}},
                                name="company_matricula_unique")
    await db.vehicles.create_index([("company_id", 1), ("plate", 1)], unique=True,
                                   partialFilterExpression={"company_id": {"$type": "string"}},
                                   name="company_plate_unique")
    await db.service_orders.create_index("os_number", unique=True)
    await seed_admin()

from fastapi import Depends
from core.shared import require_password_changed

for module in (auth, password_resets, users, vehicles, service_orders, stats, companies, workshop):
    if module is auth:
        app.include_router(module.router)
    else:
        app.include_router(
            module.router,
            dependencies=[Depends(require_password_changed)]
        )

cors_origins = [
    origin.strip()
    for origin in os.environ["CORS_ORIGINS"].split(",")
    if origin.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_credentials=True,
    allow_origins=cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.on_event("shutdown")
async def shutdown():
    client.close()
