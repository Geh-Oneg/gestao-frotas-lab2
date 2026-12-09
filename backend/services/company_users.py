import uuid
from datetime import datetime, timezone

from fastapi import HTTPException

from core.shared import db, hash_password
from models import CompanyUserCreate


async def create_company_supervisor(
    company_id: str,
    data: CompanyUserCreate
) -> dict:

    # 1. Verificar se a empresa existe e está ativa
    company = await db.companies.find_one({
        "id": company_id,
        "active": True
    })

    if not company:
        raise HTTPException(
            status_code=404,
            detail="Empresa não encontrada ou inativa"
        )

    # 2. Validar os dados do supervisor
    matricula = data.matricula.strip().upper()
    name = data.name.strip()

    if not matricula or not name or not data.password:
        raise HTTPException(
            status_code=400,
            detail="Preencha todos os campos"
        )

    # Esta operação cria exclusivamente supervisores
    if data.role != "supervisor":
        raise HTTPException(
            status_code=400,
            detail="Esta operação permite apenas supervisores"
        )

    # 3. Verificar se a matrícula já está cadastrada
    existing = await db.users.find_one({
        "matricula": matricula,
        "company_id": company_id
    })

    if existing:
        raise HTTPException(
            status_code=409,
            detail="Matrícula já cadastrada"
        )

    # 4. Criar usuário vinculado à empresa
    user = {
        "id": str(uuid.uuid4()),
        "company_id": company_id,
        "matricula": matricula,
        "name": name,
        "password_hash": hash_password(data.password),
        "role": "supervisor",
        "approved": True,
        "created_at": datetime.now(timezone.utc).isoformat()
    }

    await db.users.insert_one(user)

    # Não devolver o hash da senha
    user.pop("_id", None)
    user.pop("password_hash", None)

    return user