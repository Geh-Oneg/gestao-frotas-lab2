import uuid
from datetime import datetime, timezone
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Request
from core.shared import db, hash_password, verify_password, create_access_token, get_current_user, require_supervisor, clean_user, generate_os_number, VALID_ROLES, VALID_STATUSES
from models import RegisterInput, LoginInput, VehicleInput, OSCreate, OSResubmit, OSUpdateStatus, UserApprove, ChangeProfileInput, ForgotPasswordInput, ResetPasswordInput
from models import EmployeeCreate
from services.employees import create_employee
router = APIRouter(prefix="/api")

@router.get("/users")
async def list_users(
    user: dict = Depends(require_supervisor),
    approved: Optional[bool] = None
):

    if user.get("role") != "supervisor":
        raise HTTPException(
            status_code=403,
            detail="Apenas supervisores podem listar funcionários"
        )
    company_id = user.get("company_id")

    if not company_id:
        raise HTTPException(
            status_code=403,
            detail="Usuário sem empresa vinculada"
        )

    query = {"company_id": company_id}

    if approved is not None:
        query["approved"] = approved

    users = await db.users.find(
        query,
        {"_id": 0, "password_hash": 0}
    ).sort("created_at", -1).to_list(500)

    return users


@router.patch("/users/{user_id}")
async def update_user(
    user_id: str,
    data: UserApprove,
    supervisor: dict = Depends(require_supervisor)
):
    if supervisor.get("role") != "supervisor":
        raise HTTPException(
            status_code=403,
            detail="Apenas supervisores podem gerenciar funcionários"
        )

    if user_id == supervisor.get("id"):
        raise HTTPException(
            status_code=403,
            detail="Supervisor não pode alterar o próprio perfil"
        )

    company_id = supervisor.get("company_id")

    if not company_id:
        raise HTTPException(
            status_code=403,
            detail="Usuário sem empresa vinculada"
        )

    filtro = {
        "id": user_id,
        "company_id": company_id,
        "role": {"$in": ["motorista", "oficina"]}
    }

    update = {"approved": data.approved}

    if data.role is not None:
        if data.role not in ("motorista", "oficina"):
            raise HTTPException(
                status_code=403,
                detail="Supervisor não pode atribuir função administrativa"
            )

        update["role"] = data.role

    result = await db.users.update_one(
        filtro,
        {"$set": update}
    )

    if result.matched_count == 0:
        raise HTTPException(
            status_code=404,
            detail="Funcionário não encontrado ou alteração não permitida"
        )

    user = await db.users.find_one(
        {"id": user_id, "company_id": company_id},
        {"_id": 0, "password_hash": 0}
    )

    return user


@router.delete("/users/{user_id}")
async def delete_user(
    user_id: str,
    request: Request,
    current: dict = Depends(require_supervisor)
):

    if current.get("role") != "supervisor":
        raise HTTPException(
            status_code=403,
            detail="Apenas supervisores podem excluir funcionários"
        )
    if current["id"] == user_id:
        raise HTTPException(
            status_code=400,
            detail="Não é possível excluir a si mesmo"
        )

    data = await request.json()
    password = data.get("password")

    if not isinstance(password, str) or not password:
        raise HTTPException(
            status_code=400,
            detail="Informe a senha do supervisor"
        )

    company_id = current.get("company_id")

    if not company_id:
        raise HTTPException(
            status_code=403,
            detail="Usuário sem empresa vinculada"
        )

    supervisor = await db.users.find_one({
        "id": current["id"],
        "company_id": company_id,
        "role": "supervisor"
    })

    if not supervisor or not verify_password(
        password, supervisor["password_hash"]
    ):
        raise HTTPException(
            status_code=403,
            detail="Senha do supervisor incorreta"
        )

    result = await db.users.delete_one({
        "id": user_id,
        "company_id": company_id,
        "role": {"$in": ["motorista", "oficina"]}
    })

    if result.deleted_count == 0:
        raise HTTPException(
            status_code=404,
            detail="Usuário não encontrado"
        )

    return {"ok": True}

@router.post("/users/employees", status_code=201)
async def register_employee(
    data: EmployeeCreate,
    user: dict = Depends(require_supervisor)
):
    return await create_employee(user, data)

