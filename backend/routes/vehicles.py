import uuid
from datetime import datetime, timezone
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Request
from core.shared import db, client, hash_password, verify_password, create_access_token, get_current_user, require_supervisor, clean_user, generate_os_number, VALID_ROLES, VALID_STATUSES
from models import RegisterInput, LoginInput, VehicleInput, OSCreate, OSResubmit, OSUpdateStatus, UserApprove, ChangeProfileInput, ForgotPasswordInput, ResetPasswordInput
from core.shared import require_password_changed

router = APIRouter(prefix="/api")



@router.get("/vehicles")
async def list_vehicles(user: dict = Depends(require_password_changed)):

    # O administrador da plataforma não consulta frotas operacionais
    if user.get("role") == "platform_admin":
        raise HTTPException(
            status_code=403,
            detail="Administrador da plataforma não possui acesso direto às frotas"
        )

    # Todo usuário operacional precisa pertencer a uma empresa
    company_id = user.get("company_id")

    if not company_id:
        raise HTTPException(
            status_code=403,
            detail="Usuário sem empresa vinculada"
        )

    # Consultar somente veículos da empresa do usuário
    vehicles = await db.vehicles.find(
        {"company_id": company_id},
        {"_id": 0}
    ).sort("plate", 1).to_list(500)

    return vehicles


@router.post("/vehicles")
async def create_vehicle(
    data: VehicleInput,
    user: dict = Depends(require_supervisor)
):
    # Somente supervisores de empresas podem cadastrar veículos
    if user.get("role") != "supervisor":
        raise HTTPException(
            status_code=403,
            detail="Apenas supervisores de empresas podem cadastrar veículos"
        )

    company_id = user.get("company_id")

    if not company_id:
        raise HTTPException(
            status_code=403,
            detail="Supervisor sem empresa vinculada"
        )

    plate = data.plate.strip().upper()

    if await db.vehicles.find_one({
    "plate": plate,
    "company_id": company_id
}):
        raise HTTPException(
            status_code=400,
            detail="Placa já cadastrada"
        )

    vehicle = {
        "id": str(uuid.uuid4()),
        "company_id": company_id,
        "plate": plate,
        "status": "Ativo",
        "vehicle_type": data.vehicle_type or "",
        "model": data.model.strip(),
        "description": data.description or "",
        "renavam": data.renavam or "",
        "licensing_due_date": data.licensing_due_date or "",
        "inspection_due_date": data.inspection_due_date or "",
        "survey_due_date": data.survey_due_date or "",
        "additional_notes": data.additional_notes or "",
        "created_at": datetime.now(timezone.utc).isoformat(),
    }

    await db.vehicles.insert_one(vehicle)
    vehicle.pop("_id", None)

    return vehicle


@router.put("/vehicles/{vehicle_id}")
async def update_vehicle(
    vehicle_id: str,
    data: VehicleInput,
    user: dict = Depends(require_supervisor)
):
    # Validar o perfil do usuário
    if user.get("role") != "supervisor":
        raise HTTPException(
            status_code=403,
            detail="Apenas supervisores de empresas podem atualizar veículos"
        )

    company_id = user.get("company_id")

    if not company_id:
        raise HTTPException(
            status_code=403,
            detail="Supervisor sem empresa vinculada"
        )

    # Restringir a operação à empresa autenticada
    filtro = {
        "id": vehicle_id,
        "company_id": company_id
    }

    vehicle = await db.vehicles.find_one(filtro)

    if not vehicle:
        raise HTTPException(
            status_code=404,
            detail="Veículo não encontrado"
        )

    if vehicle.get("status", "Ativo") == "Arquivado":
        raise HTTPException(
            status_code=409,
            detail="Veículo arquivado. Reative antes de editar."
        )

    plate = data.plate.strip().upper()

    # Verificar duplicidade de placa
    existing = await db.vehicles.find_one({
        "plate": plate,
        "company_id": company_id,
        "id": {"$ne": vehicle_id}
    })
  
    if existing:
        raise HTTPException(
            status_code=400,
            detail="Placa já cadastrada em outro veículo"
        )

    updates = {
        "plate": plate,
        "vehicle_type": data.vehicle_type or "",
        "model": data.model.strip(),
        "description": data.description or "",
        "renavam": data.renavam or "",
        "licensing_due_date": data.licensing_due_date or "",
        "inspection_due_date": data.inspection_due_date or "",
        "survey_due_date": data.survey_due_date or "",
        "additional_notes": data.additional_notes or "",
    }

    resultado = await db.vehicles.update_one(
        {
            **filtro,
            "status": {"$ne": "Arquivado"}
        },
        {"$set": updates}
    )

    if resultado.matched_count == 0:
        raise HTTPException(
            status_code=404,
            detail="Veículo não encontrado"
        )

    return {
        "message": "Veículo atualizado com sucesso",
        "id": vehicle_id
    }



@router.patch("/vehicles/{vehicle_id}/archive")
async def archive_vehicle(
    vehicle_id: str,
    user: dict = Depends(require_supervisor)
):
    if user.get("role") != "supervisor":
        raise HTTPException(
            status_code=403,
            detail="Apenas supervisores de empresas podem arquivar veículos"
        )

    company_id = user.get("company_id")
    if not company_id:
        raise HTTPException(
            status_code=403,
            detail="Supervisor sem empresa vinculada"
        )

    async def operacao(session):
        vehicle = await db.vehicles.find_one(
            {
                "id": vehicle_id,
                "company_id": company_id
            },
            session=session
        )

        if not vehicle:
            raise HTTPException(
                status_code=404,
                detail="Veículo não encontrado"
            )

        if vehicle.get("status") == "Arquivado":
            raise HTTPException(
                status_code=409,
                detail="Veículo já está arquivado"
            )

        if vehicle.get("status") == "Arquivando":
            raise HTTPException(
                status_code=409,
                detail="Veículo com arquivamento anterior pendente"
            )

        resultado = await db.vehicles.update_one(
            {
                "id": vehicle_id,
                "company_id": company_id,
                "status": {"$in": ["Ativo", None]}
            },
            {
                "$set": {
                    "status": "Arquivado",
                    "archived_at": datetime.now(timezone.utc).isoformat()
                },
                "$unset": {
                    "archiving_started_at": ""
                }
            },
            session=session
        )

        if resultado.matched_count != 1:
            raise HTTPException(
                status_code=409,
                detail="Veículo não está disponível para arquivamento"
            )

        os_aberta = await db.service_orders.find_one(
            {
                "company_id": company_id,
                "vehicle_plate": vehicle["plate"],
                "status": {
                    "$in": [
                        "Pendente",
                        "Em Análise",
                        "Em Manutenção"
                    ]
                }
            },
            session=session
        )

        if os_aberta:
            raise HTTPException(
                status_code=409,
                detail="Veículo possui OS em andamento. Resolva as pendências antes de arquivar."
            )

    async with await client.start_session() as session:
        await session.with_transaction(operacao)

    return {
        "ok": True,
        "message": "Veículo arquivado com sucesso"
    }


@router.patch("/vehicles/{vehicle_id}/reactivate")
async def reactivate_vehicle(
    vehicle_id: str,
    user: dict = Depends(require_supervisor)
):
    if user.get("role") != "supervisor":
        raise HTTPException(
            status_code=403,
            detail="Apenas supervisores podem reativar veículos"
        )

    company_id = user.get("company_id")

    if not company_id:
        raise HTTPException(
            status_code=403,
            detail="Supervisor sem empresa vinculada"
        )

    resultado = await db.vehicles.update_one(
        {
            "id": vehicle_id,
            "company_id": company_id,
            "status": "Arquivado"
        },
        {
            "$set": {"status": "Ativo"},
            "$unset": {"archived_at": ""}
        }
    )

    if resultado.matched_count == 0:
        raise HTTPException(
            status_code=404,
            detail="Veículo arquivado não encontrado nesta empresa"
        )

    return {
        "ok": True,
        "message": "Veículo reativado com sucesso"
    }

