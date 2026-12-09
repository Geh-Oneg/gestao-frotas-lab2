import uuid
from datetime import datetime, timezone
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Request
from core.shared import db, hash_password, verify_password, create_access_token, get_current_user, require_supervisor, clean_user, generate_os_number, VALID_ROLES, VALID_STATUSES, require_password_changed
from models import RegisterInput, LoginInput, VehicleInput, OSCreate, OSResubmit, OSUpdateStatus, UserApprove, ChangeProfileInput, ForgotPasswordInput, ResetPasswordInput
from models import FirstPasswordChange, CompanyLoginSelection
from core.shared import create_company_selection_token, read_company_selection_token

router = APIRouter(prefix="/api")

@router.post("/auth/register")
async def register(data: RegisterInput):
    raise HTTPException(
        status_code=403,
        detail="Cadastro público desativado. Solicite acesso ao supervisor."
    )


@router.post("/auth/login")
async def login(data: LoginInput):
    matricula = data.matricula.strip().upper()
    if not matricula or len(matricula) > 100:
        raise HTTPException(status_code=401, detail="Matrícula ou senha incorretos")

    # Matrícula pode existir em várias empresas. Validar a senha de CADA
    # cadastro antes de revelar qualquer nome de empresa.
    candidates = await db.users.find({"matricula": matricula}).to_list(length=50)
    if len(candidates) == 50:
        raise HTTPException(status_code=409, detail="Matrícula com muitos vínculos; contate o administrador")
    matched = [u for u in candidates if verify_password(data.password, u["password_hash"])]
    if not matched:
        raise HTTPException(status_code=401, detail="Matrícula ou senha incorretos")
    active = [u for u in matched if u.get("approved", False)]
    if not active:
        raise HTTPException(status_code=403, detail="Cadastro aguardando aprovação do supervisor")
    if len(active) == 1:
        u = active[0]
        return {"token": create_access_token(u["id"], u["matricula"], u["role"]), "user": clean_user(dict(u))}

    ids = [u["id"] for u in active]
    companies = {c["id"]: c["name"] for c in await db.companies.find(
        {"id": {"$in": list({u.get("company_id") for u in active if u.get("company_id")})}},
        {"_id": 0, "id": 1, "name": 1}
    ).to_list(length=50)}
    return {
        "requires_company_selection": True,
        "selection_token": create_company_selection_token(ids),
        "accounts": [{"user_id": u["id"], "company_id": u.get("company_id"),
                      "company_name": companies.get(u.get("company_id"), "Empresa não identificada")}
                     for u in active],
    }


@router.post("/auth/select-company")
async def select_company(data: CompanyLoginSelection):
    ids = read_company_selection_token(data.selection_token)
    if data.user_id not in ids:
        raise HTTPException(status_code=403, detail="Conta não autorizada nesta seleção")
    u = await db.users.find_one({"id": data.user_id, "approved": True})
    if not u:
        raise HTTPException(status_code=401, detail="Conta indisponível")
    return {"token": create_access_token(u["id"], u["matricula"], u["role"]), "user": clean_user(dict(u))}


@router.get("/auth/me")
async def me(user: dict = Depends(get_current_user)):
    return user


@router.put("/auth/profile")
async def update_profile(data: ChangeProfileInput, user: dict = Depends(require_password_changed)):
    current = await db.users.find_one({"id": user["id"]})
    if not current or not verify_password(data.current_password, current["password_hash"]):
        raise HTTPException(status_code=400, detail="Senha atual incorreta")
    update = {}
    if data.name and data.name.strip():
        update["name"] = data.name.strip()
    if data.new_password:
        if len(data.new_password) < 4:
            raise HTTPException(status_code=400, detail="Nova senha deve ter pelo menos 4 caracteres")
        update["password_hash"] = hash_password(data.new_password)
    if not update:
        raise HTTPException(status_code=400, detail="Nenhuma alteração enviada")
    await db.users.update_one({"id": user["id"]}, {"$set": update})
    updated = await db.users.find_one({"id": user["id"]}, {"_id": 0, "password_hash": 0})
    return updated


@router.post("/auth/forgot-password")
async def forgot_password(data: ForgotPasswordInput):
    matricula = data.matricula.strip().upper()
    matches = await db.users.find({"matricula": matricula}).to_list(length=3)
    # Uma matrícula ambígua não identifica uma conta para recuperação.
    # O usuário deve solicitar diretamente ao supervisor da sua empresa.
    if len(matches) == 1:
        user = matches[0]

        if user.get("role") not in ("motorista", "oficina"):
            return {
                "message": "Se a matrícula existir, o supervisor receberá sua solicitação de recuperação."
            }
    
        existing = await db.password_resets.find_one({"user_id": user["id"], "status": "pending"})
        if not existing:
            await db.password_resets.insert_one({
                "id": str(uuid.uuid4()), "user_id": user["id"],
                "company_id": user.get("company_id"), "matricula": user["matricula"],
                "user_name": user["name"], "reason": (data.reason or "").strip()[:300],
                "status": "pending", "created_at": datetime.now(timezone.utc).isoformat(),
            })
    return {"message": "Se a matrícula existir, o supervisor receberá sua solicitação de recuperação."}

@router.post("/auth/first-password-change")
async def first_password_change(
    data: FirstPasswordChange,
    user: dict = Depends(get_current_user)
):
    stored_user = await db.users.find_one({"id": user["id"]})

    if not stored_user:
        raise HTTPException(
            status_code=404,
            detail="Usuário não encontrado"
        )

    if not verify_password(
        data.current_password,
        stored_user["password_hash"]
    ):
        raise HTTPException(
            status_code=401,
            detail="Senha atual incorreta"
        )

    if not stored_user.get("must_change_password", False):
        raise HTTPException(
            status_code=409,
            detail="A troca inicial de senha não está pendente"
        )

    if verify_password(
        data.new_password,
        stored_user["password_hash"]
    ):
        raise HTTPException(
            status_code=400,
            detail="A nova senha deve ser diferente da senha atual"
        )

    await db.users.update_one(
        {"id": user["id"], "must_change_password": True},
        {
            "$set": {
                "password_hash": hash_password(data.new_password),
                "must_change_password": False,
                "password_changed_at": datetime.now(timezone.utc).isoformat()
            }
        }
    )

    return {
        "message": "Senha alterada com sucesso"
    }

