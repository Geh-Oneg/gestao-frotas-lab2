import uuid
from datetime import datetime, timezone
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Request
from core.shared import client, db, hash_password, verify_password, create_access_token, get_current_user, require_supervisor, clean_user, generate_os_number, VALID_ROLES, VALID_STATUSES
from models import RegisterInput, LoginInput, VehicleInput, OSCreate, OSResubmit, OSUpdateStatus, UserApprove, ChangeProfileInput, ForgotPasswordInput, ResetPasswordInput
from services.employees import generate_temporary_password

router = APIRouter(prefix="/api")

@router.get("/password-resets")
async def list_resets(
    supervisor: dict = Depends(require_supervisor),
    status: Optional[str] = "pending"
):
    if supervisor.get("role") != "supervisor":
        raise HTTPException(
            status_code=403,
            detail="Apenas supervisores podem consultar solicitações de redefinição de senha"
        )
    company_id = supervisor.get("company_id")

    if not company_id:
        raise HTTPException(
            status_code=403,
            detail="Supervisor sem empresa vinculada"
        )

    query = {"company_id": company_id}

    if status != "all":
        query["status"] = status
    items = await db.password_resets.find(
        query,
        {"_id": 0, "temp_password": 0}
    ).sort("created_at", -1).to_list(500)
    return items


@router.post("/password-resets/{reset_id}/approve")
async def approve_reset(
    reset_id: str,
    supervisor: dict = Depends(require_supervisor)
):
    if supervisor.get("role") != "supervisor":
        raise HTTPException(
            status_code=403,
            detail="Apenas supervisores podem aprovar solicitações de redefinição de senha"
        )

    
    company_id = supervisor.get("company_id")

    if not company_id:
        raise HTTPException(
            status_code=403,
            detail="Supervisor sem empresa vinculada"
        )

    # Gera uma senha temporária criptograficamente segura.
    temporary_password = generate_temporary_password()

    # Calcula o hash antes de iniciar a transação.
    password_hash = hash_password(temporary_password)

    async def executar_transacao(session):
        reset = await db.password_resets.find_one(
            {
                "id": reset_id,
                "company_id": company_id
            },
            session=session
        )

        if not reset:
            raise HTTPException(
                status_code=404,
                detail="Solicitação não encontrada"
            )

        if reset.get("status") != "pending":
            raise HTTPException(
                status_code=409,
                detail="Solicitação já tratada"
            )

        result_user = await db.users.update_one(
            {
                "id": reset["user_id"],
                "company_id": company_id,
                "role": {"$in": ["motorista", "oficina"]}
            },
            {
                "$set": {
                    "password_hash": password_hash,
                    "must_change_password": True
                }
            },
            session=session
        )

        if result_user.matched_count != 1:
            raise HTTPException(
                status_code=404,
                detail="Usuário não encontrado na empresa"
            )

        result_reset = await db.password_resets.update_one(
            {
                "id": reset_id,
                "company_id": company_id,
                "status": "pending"
            },
            {
                "$set": {
                    "status": "approved",
                    "resolved_at": datetime.now(timezone.utc).isoformat(),
                    "resolved_by": supervisor["name"]
                }
            },
            session=session
        )

        if result_reset.matched_count != 1:
            raise HTTPException(
                status_code=409,
                detail="Solicitação já tratada"
            )

        return await db.password_resets.find_one(
            {
                "id": reset_id,
                "company_id": company_id
            },
            {"_id": 0},
            session=session
        )

    async with await client.start_session() as session:
        result = await session.with_transaction(executar_transacao)

    result.pop("temp_password", None)

    return {
        **result,
        "temporary_password": temporary_password
    }

@router.post("/password-resets/{reset_id}/reject")
async def reject_reset(reset_id: str, supervisor: dict = Depends(require_supervisor)):
    if supervisor.get("role") != "supervisor":
        raise HTTPException(
            status_code=403,
            detail="Apenas supervisores podem rejeitar solicitações de redefinição de senha"
        )

    company_id = supervisor.get("company_id")

    if not company_id:
        raise HTTPException(
            status_code=403,
            detail="Supervisor sem empresa vinculada"
        )


    reset = await db.password_resets.find_one({
        "id": reset_id,
        "company_id": company_id
    })

    if not reset:
        raise HTTPException(
            status_code=404,
            detail="Solicitação não encontrada"
        )

    result = await db.password_resets.update_one(
        {
            "id": reset_id,
            "company_id": company_id,
            "status": "pending"
        },
        {"$set": {
            "status": "rejected",
            "resolved_at": datetime.now(timezone.utc).isoformat(),
            "resolved_by": supervisor["name"],
        }}
    )

    if result.matched_count == 0:
        raise HTTPException(
            status_code=409,
            detail="Solicitação já tratada"
        )
    return {"ok": True}

