import uuid
from datetime import datetime, timezone

from fastapi import HTTPException
from models import CompanyCreate
from core.shared import db


async def create_company(data: CompanyCreate) -> dict:
    name = data.name.strip()

    if not name:
        raise HTTPException(
            status_code=400,
            detail="O nome da empresa é obrigatório"
        )

    company = {
        "id": str(uuid.uuid4()),
        "name": name,
        "document": (data.document or "").strip(),
        "city": (data.city or "").strip(),
        "state": (data.state or "").strip().upper(),
        "active": True,
        "created_at": datetime.now(timezone.utc).isoformat()
    }

    await db.companies.insert_one(company)

    company.pop("_id", None)
    return company