import uuid
from datetime import datetime, timezone
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Request
from core.shared import db, client, hash_password, verify_password, create_access_token, get_current_user, require_supervisor, clean_user, generate_os_number, VALID_ROLES, VALID_STATUSES
from models import RegisterInput, LoginInput, VehicleInput, OSCreate, OSResubmit, OSUpdateStatus, UserApprove, ChangeProfileInput, ForgotPasswordInput, ResetPasswordInput, ServiceValidationDecision, ServiceValidationStatus
from services.maintenance_pendings import (
    buscar_pendencias_ativas,
    registrar_transferencia,
)
import hashlib
import json

from pymongo.errors import DuplicateKeyError

router = APIRouter(prefix="/api")

@router.post("/service-orders")
async def create_os(data: OSCreate, user: dict = Depends(get_current_user)):
    if user.get("role") != "motorista":
        raise HTTPException(
            status_code=403,
            detail="Apenas motoristas podem abrir uma OS"
        )

    if user.get("must_change_password", False):
        raise HTTPException(
            status_code=403,
            detail="É necessário alterar a senha temporária"
        )

    company_id = user.get("company_id")
    if not company_id:
        raise HTTPException(
            status_code=403,
            detail="Usuário sem empresa vinculada"
        )

    if data.km < 0:
        raise HTTPException(status_code=400, detail="KM inválido")

    plate = data.vehicle_plate.strip().upper()
    raw_request_id = getattr(data, "request_id", None)
    request_id = str(raw_request_id) if raw_request_id else None

    payload = {
        "vehicle_plate": plate,
        "vehicle_model": data.vehicle_model.strip(),
        "km": data.km,
        "description": data.description.strip(),
        "urgency": data.urgency or "Média",
    }

    payload_hash = hashlib.sha256(
        json.dumps(
            payload,
            sort_keys=True,
            ensure_ascii=False
        ).encode("utf-8")
    ).hexdigest()

    async def buscar_repetida():
        existente = await db.service_orders.find_one({
            "company_id": company_id,
            "request_id": request_id
        })

        if existente is None:
            return None

        if (
            existente.get("driver_id") != user["id"]
            or existente.get("request_hash") != payload_hash
        ):
            raise HTTPException(
                status_code=409,
                detail="request_id já utilizado com dados diferentes"
            )

        existente.pop("_id", None)
        return existente

    # Evita gerar outro número para repetições já concluídas.
    if request_id:
        existente = await buscar_repetida()
        if existente is not None:
            return existente

    os_number = await generate_os_number()
    now = datetime.now(timezone.utc).isoformat()

    doc = {
        "id": str(uuid.uuid4()),
        "company_id": company_id,
        "os_number": os_number,
        "created_at": now,
        "updated_at": now,
        "driver_id": user["id"],
        "driver_matricula": user["matricula"],
        "driver_name": user["name"],
        "vehicle_plate": plate,
        "vehicle_model": payload["vehicle_model"],
        "km": payload["km"],
        "urgency": payload["urgency"],
        "description": payload["description"],
        "status": "Pendente",
        "supervisor_notes": "",
        "status_history": [
            {
                "status": "Pendente",
                "at": now,
                "by": user["name"]
            }
        ],
    }

    if request_id:
        doc["request_id"] = request_id
        doc["request_hash"] = payload_hash

    async def operacao(session):
        vehicle = await db.vehicles.find_one(
            {
                "plate": plate,
                "company_id": company_id
            },
            session=session
        )

        if vehicle is None:
            raise HTTPException(
                status_code=404,
                detail="Veículo não encontrado nesta empresa"
            )

        if vehicle.get("status", "Ativo") != "Ativo":
            raise HTTPException(
                status_code=409,
                detail="Veículo inativo ou arquivado não pode receber novas OS"
            )

        reservado = await db.vehicles.find_one_and_update(
            {
                "plate": plate,
                "company_id": company_id,
                "status": {"$in": ["Ativo", None]}
            },
            {"$inc": {"os_revision": 1}},
            session=session
        )

        if reservado is None:
            raise HTTPException(
                status_code=409,
                detail="Veículo ficou indisponível durante a abertura da OS"
            )
        doc["vehicle_id"] = reservado["id"]
        doc["inherited_pending_ids"] = []

        await db.service_orders.insert_one(
            doc,
            session=session
        )

        pendencias = await buscar_pendencias_ativas(
            db=db,
            company_id=company_id,
            vehicle_id=doc["vehicle_id"],
            session=session
        )

        
        for pendencia in pendencias:
            transferida = await registrar_transferencia(
                db=db,
                company_id=company_id,
                pending_id=pendencia["id"],
                nova_os_id=doc["id"],
                session=session
            )

            if not transferida:
                raise RuntimeError(
                    "Falha ao transferir pendência de manutenção"
                )

            doc["inherited_pending_ids"].append(
                pendencia["id"]
            )

        if doc["inherited_pending_ids"]:
            resultado = await db.service_orders.update_one(
                {
                    "id": doc["id"],
                    "company_id": company_id
                },
                {
                    "$set": {
                        "inherited_pending_ids": doc["inherited_pending_ids"]
                    }
                },
                session=session
            )

            if resultado.matched_count != 1:
                raise RuntimeError(
                    "Falha ao registrar pendências herdadas na OS"
                )

    try:
        async with await client.start_session() as session:
            await session.with_transaction(operacao)

    except DuplicateKeyError:
        # Uma requisição concorrente pode ter criado a mesma OS.
        if request_id:
            existente = await buscar_repetida()
            if existente is not None:
                return existente

        raise

    doc.pop("_id", None)
    return doc



@router.patch("/service-orders/{os_id}/resubmit")
async def resubmit_os(
    os_id: str,
    data: OSResubmit,
    user: dict = Depends(get_current_user)
):
    company_id = user.get("company_id")

    if user.get("role") != "motorista":
        raise HTTPException(
            status_code=403,
            detail="Apenas motoristas podem reenviar uma OS"
        )

    if user.get("must_change_password", False):
        raise HTTPException(
            status_code=403,
            detail="É necessário alterar a senha temporária"
        )

    if not company_id:
        raise HTTPException(
            status_code=403,
            detail="Usuário sem empresa vinculada"
        )

    if data.km < 0:
        raise HTTPException(status_code=400, detail="KM inválido")

    plate = data.vehicle_plate.strip().upper()
    now = datetime.now(timezone.utc).isoformat()

    history_entry = {
        "status": "Pendente",
        "at": now,
        "by": user["name"],
        "notes": "OS corrigida e reenviada pelo motorista"
    }

    async def operacao(session):

        order = await db.service_orders.find_one(
            {
                "id": os_id,
                "company_id": company_id
            },
            session=session
        )

        if not order:
            raise HTTPException(
                status_code=404,
                detail="OS não encontrada"
            )

        if order["driver_id"] != user["id"]:
            raise HTTPException(
                status_code=403,
                detail="Você não pode editar esta OS"
            )

        if order["status"] != "Rejeitada":
            raise HTTPException(
                status_code=400,
                detail="Somente OS rejeitadas podem ser reenviadas"
            )

        vehicle = await db.vehicles.find_one_and_update(
            {
                "plate": plate,
                "company_id": company_id,
                "status": {"$in": ["Ativo", None]}
            },
            {"$inc": {"os_revision": 1}},
            session=session
        )

        if vehicle is None:
            raise HTTPException(
                status_code=409,
                detail="Veículo inexistente, inativo ou em arquivamento"
            )

        result = await db.service_orders.update_one(
            {
                "id": os_id,
                "company_id": company_id,
                "driver_id": user["id"],
                "status": "Rejeitada"
            },
            {
                "$set": {
                    "vehicle_plate": plate,
                    "vehicle_id": vehicle["id"],
                    "vehicle_model": data.vehicle_model.strip(),
                    "km": data.km,
                    "description": data.description.strip(),
                    "urgency": data.urgency or "Média",
                    "status": "Pendente",
                    "updated_at": now
                },
                "$push": {
                    "status_history": history_entry
                }
            },
            session=session
        )

        if result.matched_count == 0:
            raise HTTPException(
                status_code=409,
                detail="Esta OS já foi alterada. Atualize a página."
            )

        updated = await db.service_orders.find_one(
            {
                "id": os_id,
                "company_id": company_id,
                "driver_id": user["id"]
            },
            {"_id": 0},
            session=session
        )

        return updated

    async with await client.start_session() as session:
        updated = await session.with_transaction(operacao)

    return updated



@router.get("/service-orders")
async def list_os(
    user: dict = Depends(get_current_user),
    status: Optional[str] = None,
    plate: Optional[str] = None,
    driver: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    search: Optional[str] = None,
):
    if user.get("role") not in ("motorista", "supervisor", "oficina"):
        raise HTTPException(
            status_code=403,
            detail="Perfil sem permissão para consultar OS"
        )
    company_id = user.get("company_id")
    if not company_id:
        raise HTTPException(
            status_code=403,
            detail="Usuário sem empresa vinculada"
        )

    query: dict = {"company_id": company_id}

    if user["role"] == "motorista":
        query["driver_id"] = user["id"]
    if status:
        query["status"] = status
    if plate:
        import re
        if len(plate) > 32:
            raise HTTPException(status_code=422, detail="Filtro de placa muito longo")
        normalized_plate = re.sub(r"[^A-Za-z0-9]", "", plate).upper()
        flexible_pattern = r"[-\s]*".join(map(re.escape, normalized_plate))
        query["vehicle_plate"] = {
            "$regex": f"^{flexible_pattern}$",
            "$options": "i"
        }
    if driver:
        import re
        driver = driver.strip()
        if len(driver) > 100:
            raise HTTPException(status_code=422, detail="Filtro de motorista muito longo")
        if driver:
            escaped_driver = re.escape(driver)
            query.setdefault("$and", []).append({"$or": [
                {"driver_name": {"$regex": escaped_driver, "$options": "i"}},
                {"driver_matricula": {"$regex": escaped_driver, "$options": "i"}},
            ]})
    if date_from or date_to:
        rng = {}
        if date_from:
            rng["$gte"] = date_from
        if date_to:
            rng["$lte"] = date_to + "T23:59:59"
        query["created_at"] = rng
    if search:
        import re
        search = search.strip()
        if len(search) > 100:
            raise HTTPException(status_code=422, detail="Busca muito longa")
        if search:
            escaped_search = re.escape(search)
            query.setdefault("$and", []).append({"$or": [
                {"os_number": {"$regex": escaped_search, "$options": "i"}},
                {"description": {"$regex": escaped_search, "$options": "i"}},
                {"vehicle_plate": {"$regex": escaped_search, "$options": "i"}},
            ]})
    orders = await db.service_orders.find(query, {"_id": 0}).sort("created_at", -1).to_list(200)
    return orders


@router.get("/service-orders/{os_id}")
async def get_os(
    os_id: str,
    user: dict = Depends(get_current_user)
):

    if user.get("role") not in ("motorista", "supervisor", "oficina"):
        raise HTTPException(
            status_code=403,
            detail="Perfil sem permissão para consultar OS"
        )
    company_id = user.get("company_id")

    if not company_id:
        raise HTTPException(
            status_code=403,
            detail="Usuário sem empresa vinculada"
        )

    order = await db.service_orders.find_one(
        {
            "id": os_id,
            "company_id": company_id
        },
        {"_id": 0}
    )

    if not order:
        raise HTTPException(
            status_code=404,
            detail="OS não encontrada"
        )

    if (
        user["role"] == "motorista"
        and order["driver_id"] != user["id"]
    ):
        raise HTTPException(
            status_code=403,
            detail="Acesso negado"
        )

    return order



@router.patch("/service-orders/{os_id}")
async def update_os_status(
    os_id: str,
    data: OSUpdateStatus,
    user: dict = Depends(require_supervisor)
):
    if user.get("role") != "supervisor":
        raise HTTPException(
            status_code=403,
            detail="Apenas supervisores podem atualizar uma OS"
        )

    company_id = user.get("company_id")

    if not company_id:
        raise HTTPException(
            status_code=403,
            detail="Usuário sem empresa vinculada"
        )

    if data.status not in VALID_STATUSES:
        raise HTTPException(
            status_code=400,
            detail="Status inválido"
        )

    if data.status == "Rejeitada" and not (
        data.supervisor_notes or ""
    ).strip():
        raise HTTPException(
            status_code=400,
            detail="Informe o motivo da rejeição"
        )

    filtro = {
        "id": os_id,
        "company_id": company_id
    }

    order = await db.service_orders.find_one(filtro)

    if not order:
        raise HTTPException(
            status_code=404,
            detail="OS não encontrada"
        )
    if order["status"] == data.status:
        
        raise HTTPException(
            status_code=409,
            detail="A OS já está neste status"
        )
    if data.status == "Concluída":
        raise HTTPException(
            status_code=409,
            detail="A conclusão deve ser aprovada pela validação da Oficina"
        )

    if data.status == "Aguardando validação":
        raise HTTPException(
            status_code=409,
            detail="Somente a Oficina pode enviar a OS para validação"
        )

    now = datetime.now(timezone.utc).isoformat()

    history_entry = {
        "status": data.status,
        "at": now,
        "by": user["name"],
        "notes": data.supervisor_notes or ""
    }

    update = {
        "$set": {
            "status": data.status,
            "supervisor_notes": (
                data.supervisor_notes
                or order.get("supervisor_notes", "")
            ),
            "updated_at": now
        },
        "$push": {
            "status_history": history_entry
        }
    }

    result = await db.service_orders.update_one(
        {
            **filtro,
            "status": order["status"]
        },
        update
    )

    if result.matched_count == 0:
        raise HTTPException(
            status_code=409,
            detail="Esta OS foi alterada por outra operação. Atualize a página."
        )

    updated = await db.service_orders.find_one(
        filtro,
        {"_id": 0}
    )

    return updated

@router.post("/service-orders/{os_id}/validate")
async def validate_workshop_order(
    os_id: str,
    data: ServiceValidationDecision,
    user: dict = Depends(require_supervisor)
):
    if user.get("role") != "supervisor" or not user.get("company_id"):
        raise HTTPException(status_code=403, detail="Acesso negado")

    if data.status == ServiceValidationStatus.PENDENTE:
        raise HTTPException(
            status_code=400,
            detail="Informe Aprovação ou Devolução"
        )

    novo_status = (
        "Concluída"
        if data.status == ServiceValidationStatus.APROVADO
        else "Em Manutenção"
    )

    now = datetime.now(timezone.utc).isoformat()

    filtro = {
        "id": os_id,
        "company_id": user["company_id"],
        "status": "Aguardando validação"
    }

    historico = {
        "status": novo_status,
        "at": now,
        "by": user["name"],
        "notes": data.justification
    }

    atualizacao = {
        "$set": {
            "status": novo_status,
            "supervisor_notes": data.justification,
            "updated_at": now,
            "workshop_validation": {
                "decision": data.status.value,
                "justification": data.justification,
                "validated_by": user["name"],
                "validated_at": now
            }
        },
        "$push": {"status_history": historico}
    }

    if data.status == ServiceValidationStatus.APROVADO:
        # A leitura das pendências e a aprovação da OS são uma operação
        # transacional: falha de escrita/concorrência não pode aprovar parcialmente.
        async def aprovar_na_transacao(session):
            pendencia = await db.maintenance_pendings.find_one(
                {
                    "company_id": user["company_id"],
                    "status": "Aguardando validação",
                    "resolution_submission.os_id": os_id,
                },
                {"_id": 1},
                session=session,
            )
            if pendencia is not None:
                raise HTTPException(
                    status_code=409,
                    detail="Existem pendências aguardando validação do supervisor",
                )
            return await db.service_orders.update_one(
                filtro, atualizacao, session=session,
            )

        async with await client.start_session() as session:
            resultado = await session.with_transaction(aprovar_na_transacao)
    else:
        # Devolução não conclui a OS; permanece possível mesmo com pendências.
        resultado = await db.service_orders.update_one(filtro, atualizacao)

    if resultado.matched_count == 0:
        ordem = await db.service_orders.find_one({
            "id": os_id,
            "company_id": user["company_id"]
        })

        if not ordem:
            raise HTTPException(
                status_code=404,
                detail="OS não encontrada nesta empresa"
            )

        raise HTTPException(
            status_code=409,
            detail="A OS não está aguardando validação"
        )

    return {
        "message": "Validação registrada com sucesso",
        "status": novo_status
    }


@router.delete("/service-orders/{os_id}")
async def delete_os(
    os_id: str,
    request: Request,
    user: dict = Depends(require_supervisor)
):
    if user.get("role") != "supervisor":
        raise HTTPException(
            status_code=403,
            detail="Apenas supervisores podem deletar uma OS"
        )   
    company_id = user.get("company_id")

    if not company_id:
        raise HTTPException(
            status_code=403,
            detail="Usuário sem empresa vinculada"
        )
    data = await request.json()
    password = data.get("password")

    if not isinstance(password, str) or not password:
        raise HTTPException(
            status_code=400,
            detail="Informe a senha do supervisor"
        )

    supervisor = await db.users.find_one({"id": user["id"]})

    if not supervisor or not verify_password(
        password, supervisor["password_hash"]
    ):
        raise HTTPException(
            status_code=403,
            detail="Senha do supervisor incorreta"
        )

    result = await db.service_orders.delete_one({
        "id": os_id,
        "company_id": company_id
    })

    if result.deleted_count == 0:
        raise HTTPException(
            status_code=404,
            detail="OS não encontrada"
        )

    return {"ok": True}

