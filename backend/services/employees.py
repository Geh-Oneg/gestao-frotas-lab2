import secrets
import string
import uuid
from datetime import datetime, timezone

from fastapi import HTTPException
from pymongo.errors import DuplicateKeyError

from core.shared import db, hash_password
from models import EmployeeCreate


def generate_temporary_password() -> str:
    alphabet = string.ascii_letters + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(16))


async def create_employee(
    supervisor: dict,
    data: EmployeeCreate
) -> dict:

    if supervisor.get("role") != "supervisor":
        raise HTTPException(
            status_code=403,
            detail="Apenas supervisores podem cadastrar funcionários"
        )

    company_id = supervisor.get("company_id")

    if not company_id:
        raise HTTPException(
            status_code=403,
            detail="Supervisor sem empresa vinculada"
        )

    company = await db.companies.find_one({
        "id": company_id,
        "active": True
    })

    if not company:
        raise HTTPException(
            status_code=403,
            detail="Empresa inexistente ou inativa"
        )

    matricula = data.matricula.strip().upper()

    existing = await db.users.find_one({
        "matricula": matricula,
        "company_id": company_id
    })

    if existing:
        raise HTTPException(
            status_code=409,
            detail="Matrícula já cadastrada"
        )

    temporary_password = generate_temporary_password()

    user = {
        "id": str(uuid.uuid4()),
        "company_id": company_id,
        "matricula": matricula,
        "name": data.name.strip(),
        "password_hash": hash_password(temporary_password),
        "role": data.role,
        "approved": True,
        "must_change_password": True,
        "created_at": datetime.now(timezone.utc).isoformat()
    }

    try:
        await db.users.insert_one(user)
    except DuplicateKeyError:
        raise HTTPException(
            status_code=409,
            detail="Matrícula já cadastrada"
        )

    return {
        "id": user["id"],
        "matricula": user["matricula"],
        "name": user["name"],
        "role": user["role"],
        "company_id": company_id,
        "temporary_password": temporary_password,
        "must_change_password": True
    }