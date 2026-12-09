import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator

from models import ServiceExecutionRegister, ServiceItemCreate, MaintenancePendingRecord

from core.shared import db, get_current_user

router = APIRouter(prefix="/api")

async def require_workshop(
    user: dict = Depends(get_current_user)
) -> dict:
    if user.get("role") != "oficina":
        raise HTTPException(
            status_code=403,
            detail="Acesso restrito à Oficina"
        )

    if not user.get("company_id"):
        raise HTTPException(
            status_code=403,
            detail="Usuário sem empresa vinculada"
        )

    return user

@router.get("/workshop/service-orders/{os_id}")
async def get_workshop_order(
    os_id: str,
    user: dict = Depends(require_workshop)
):
    order = await db.service_orders.find_one(
        {
            "id": os_id,
            "company_id": user["company_id"]
        },
        {"_id": 0}
    )

    if not order:
        raise HTTPException(
            status_code=404,
            detail="OS não encontrada nesta empresa"
        )

    return order

@router.post("/workshop/service-orders/{os_id}/items", status_code=201)
async def create_workshop_service_item(
    os_id: str,
    data: ServiceItemCreate,
    user: dict = Depends(require_workshop)
):
    """Cadastra um item individual somente enquanto a OS está em manutenção.

    A inclusão é atômica no documento da OS; não cria pendências ainda.
    """
    now = datetime.now(timezone.utc).isoformat()
    item = {
        "id": str(uuid.uuid4()),
        "company_id": user["company_id"],
        "os_id": os_id,
        "service_type": data.service_type,
        "description": data.description,
        "diagnosis": data.diagnosis,
        "execution_status": "Não iniciado",
        "created_at": now,
        "created_by": user["name"],
    }
    filtro = {
        "id": os_id,
        "company_id": user["company_id"],
        "status": "Em Manutenção",
    }
    result = await db.service_orders.update_one(
        filtro,
        {"$push": {"service_items": item}, "$set": {"updated_at": now}},
    )
    if result.matched_count == 0:
        order = await db.service_orders.find_one({
            "id": os_id,
            "company_id": user["company_id"],
        })
        if order is None:
            raise HTTPException(status_code=404, detail="OS não encontrada nesta empresa")
        raise HTTPException(
            status_code=409,
            detail="A OS precisa estar Em Manutenção para cadastrar serviços",
        )
    return item


@router.post("/workshop/service-orders/{os_id}/return")
async def return_workshop_order(
    os_id: str,
    data: ServiceExecutionRegister,
    user: dict = Depends(require_workshop)
):
    now = datetime.now(timezone.utc).isoformat()

    filtro = {
        "id": os_id,
        "company_id": user["company_id"],
        "status": "Em Manutenção"
    }

    history_entry = {
        "status": "Aguardando validação",
        "at": now,
        "by": user["name"],
        "notes": data.execution_notes,
        "mechanic_name": data.mechanic_name
    }

    # Compatibilidade com o fluxo anterior: nenhuma pendência a registrar.
    if data.pending_items:
        async def operacao(session):
            order = await db.service_orders.find_one(filtro, session=session)
            if order is None:
                existente = await db.service_orders.find_one(
                    {"id": os_id, "company_id": user["company_id"]}, session=session
                )
                if existente is None:
                    raise HTTPException(status_code=404, detail="OS não encontrada nesta empresa")
                raise HTTPException(status_code=409, detail="A OS precisa estar Em Manutenção para ser devolvida")

            vehicle_id = order.get("vehicle_id")
            if not isinstance(vehicle_id, str) or not vehicle_id.strip():
                raise HTTPException(status_code=409, detail="OS sem veículo identificado")

            items = {item.get("id"): item for item in order.get("service_items", [])}
            if len(items) != len(order.get("service_items", [])):
                raise HTTPException(status_code=409, detail="Itens de serviço inconsistentes")
            pendencias = []
            for pendente in data.pending_items:
                item = items.get(pendente.service_item_id)
                if item is None or item.get("company_id") != user["company_id"] or item.get("os_id") != os_id:
                    raise HTTPException(status_code=422, detail="Serviço pendente não pertence a esta OS")
                if item.get("execution_status") not in ("Não iniciado", "Adiado", "Não executado"):
                    raise HTTPException(status_code=409, detail="Serviço não pode ser marcado como pendente")
                pendencias.append(MaintenancePendingRecord(
                    id=uuid.uuid4(), company_id=user["company_id"], vehicle_id=vehicle_id,
                    origin_os_id=os_id, service_item_id=item["id"],
                    description=item["description"], reason=pendente.reason,
                    os_history=[os_id],
                ).model_dump(mode="json"))

            # Reserva a mudança de status na mesma transação das inserções.
            resultado = await db.service_orders.update_one(
                filtro,
                {
                    "$set": {
                        "status": "Aguardando validação",
                        "workshop_execution": {
                            "mechanic_name": data.mechanic_name,
                            "execution_notes": data.execution_notes,
                            "registered_by": user["name"],
                            "registered_at": now,
                        },
                        "updated_at": now,
                    },
                    "$push": {"status_history": history_entry},
                },
                session=session,
            )
            if resultado.matched_count != 1:
                raise HTTPException(status_code=409, detail="OS alterada durante a devolução")
            for pendente in data.pending_items:
                atualizado = await db.service_orders.update_one(
                    {"id": os_id, "company_id": user["company_id"], "status": "Aguardando validação", "service_items.id": pendente.service_item_id},
                    {"$set": {"service_items.$.execution_status": "Não executado"}},
                    session=session,
                )
                if atualizado.matched_count != 1:
                    raise RuntimeError("Falha ao atualizar o serviço pendente")
            await db.maintenance_pendings.insert_many(pendencias, session=session)
            return len(pendencias)

        from core.shared import client
        async with await client.start_session() as session:
            quantidade = await session.with_transaction(operacao)
        return {
            "message": "OS devolvida ao supervisor para validação",
            "status": "Aguardando validação",
            "pending_count": quantidade,
        }

    result = await db.service_orders.update_one(
        filtro,
        {
            "$set": {
                "status": "Aguardando validação",
                "workshop_execution": {
                    "mechanic_name": data.mechanic_name,
                    "execution_notes": data.execution_notes,
                    "registered_by": user["name"],
                    "registered_at": now
                },
                "updated_at": now
            },
            "$push": {
                "status_history": history_entry
            }
        }
    )

    if result.matched_count == 0:
        order = await db.service_orders.find_one({
            "id": os_id,
            "company_id": user["company_id"]
        })

        if not order:
            raise HTTPException(
                status_code=404,
                detail="OS não encontrada nesta empresa"
            )

        raise HTTPException(
            status_code=409,
            detail="A OS precisa estar Em Manutenção para ser devolvida"
        )

    return {
        "message": "OS devolvida ao supervisor para validação",
        "status": "Aguardando validação"
    }

@router.post("/workshop/service-orders/{os_id}/pendings/{pending_id}/submit-resolution")
async def submit_pending_resolution(
    os_id: str,
    pending_id: str,
    data: ServiceExecutionRegister,
    user: dict = Depends(require_workshop),
):
    """Encaminha a resolucao de uma pendencia ao supervisor, sem conclui-la.

    A pendencia permanece rastreavel e so sera marcada como Resolvida
    apos uma decisao explicita do supervisor (etapa seguinte).
    """
    if data.pending_items:
        raise HTTPException(
            status_code=422,
            detail="A resolucao de uma pendencia nao aceita novas pendencias",
        )

    company_id = user["company_id"]
    os_doc = await db.service_orders.find_one({
        "id": os_id, "company_id": company_id, "status": "Em Manutenção"
    })
    if os_doc is None:
        raise HTTPException(
            status_code=409,
            detail="OS inexistente ou fora de Em Manutenção",
        )

    pendencia = await db.maintenance_pendings.find_one({
        "id": pending_id, "company_id": company_id,
        "vehicle_id": os_doc.get("vehicle_id"),
        "status": "Ativa", "os_history": os_id,
    })
    if pendencia is None:
        raise HTTPException(
            status_code=404,
            detail="Pendencia ativa nao encontrada nesta OS e empresa",
        )

    now = datetime.now(timezone.utc).isoformat()
    registro = {
        "os_id": os_id,
        "mechanic_name": data.mechanic_name,
        "execution_notes": data.execution_notes,
        "registered_by": user["name"],
        "registered_at": now,
    }
    resultado = await db.maintenance_pendings.update_one(
        {
            "id": pending_id, "company_id": company_id,
            "vehicle_id": os_doc.get("vehicle_id"),
            "status": "Ativa", "os_history": os_id,
        },
        {
            "$set": {
                "status": "Aguardando validação",
                "resolution_submission": registro,
                "updated_at": now,
            },
            "$push": {"resolution_history": {
                "action": "Enviada para validação",
                **registro,
            }},
        },
    )
    if resultado.matched_count != 1:
        raise HTTPException(
            status_code=409,
            detail="Pendencia alterada durante o registro",
        )
    return {
        "pending_id": pending_id,
        "status": "Aguardando validação",
        "message": "Resolucao encaminhada ao supervisor",
    }


async def require_supervisor(user: dict = Depends(get_current_user)) -> dict:
    """Valida perfil e empresa para a rota de resolucao de pendencias."""
    if user.get("role") != "supervisor" or not user.get("company_id"):
        raise HTTPException(status_code=403, detail="Acesso restrito ao supervisor")
    return user


class PendingResolutionDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    approved: bool
    justification: str = Field(min_length=1, max_length=2000)

    @field_validator("justification")
    @classmethod
    def normalize_justification(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("A justificativa é obrigatória")
        return value


@router.post("/supervisor/service-orders/{os_id}/pendings/{pending_id}/validate-resolution")
async def validate_pending_resolution(
    os_id: str,
    pending_id: str,
    data: PendingResolutionDecision,
    user: dict = Depends(require_supervisor),
):
    """Supervisor aprova a resolução ou devolve a pendência para a oficina.

    Apenas o estado da pendência é alterado. A validação da OS continua
    independente na rota /service-orders/{os_id}/validate.
    """
    if user.get("role") != "supervisor" or not user.get("company_id"):
        raise HTTPException(status_code=403, detail="Acesso restrito ao supervisor")

    company_id = user["company_id"]
    order = await db.service_orders.find_one({
        "id": os_id, "company_id": company_id,
    })
    if order is None:
        raise HTTPException(status_code=404, detail="OS não encontrada nesta empresa")

    filtro = {
        "id": pending_id,
        "company_id": company_id,
        "vehicle_id": order.get("vehicle_id"),
        "status": "Aguardando validação",
        "resolution_submission.os_id": os_id,
    }
    now = datetime.now(timezone.utc).isoformat()
    new_status = "Resolvida" if data.approved else "Ativa"
    validation = {
        "decision": "Aprovado" if data.approved else "Devolvido",
        "justification": data.justification,
        "validated_by": user["name"],
        "validated_at": now,
        "os_id": os_id,
    }
    update = {
        "$set": {
            "status": new_status,
            "resolution_validation": validation,
            "updated_at": now,
        },
        "$push": {"resolution_history": {
            "action": "Resolução aprovada" if data.approved else "Resolução devolvida",
            **validation,
        }},
    }
    if not data.approved:
        update["$unset"] = {"resolution_submission": ""}

    result = await db.maintenance_pendings.update_one(filtro, update)
    if result.matched_count != 1:
        raise HTTPException(
            status_code=409,
            detail="Pendência não está aguardando validação desta OS",
        )
    return {
        "pending_id": pending_id,
        "status": new_status,
        "message": "Resolução aprovada" if data.approved else "Resolução devolvida à oficina",
    }


@router.get("/vehicles/{vehicle_id}/maintenance-history")
async def get_vehicle_maintenance_history(
    vehicle_id: str,
    user: dict = Depends(get_current_user),
):
    """Histórico operacional, limitado e isolado por empresa, sem alterar dados."""
    if user.get("role") not in {"supervisor", "oficina"} or not user.get("company_id"):
        raise HTTPException(status_code=403, detail="Acesso restrito à oficina e ao supervisor")

    company_id = user["company_id"]
    vehicle = await db.vehicles.find_one(
        {"id": vehicle_id, "company_id": company_id}, {"_id": 0}
    )
    if vehicle is None:
        raise HTTPException(status_code=404, detail="Veículo não encontrado nesta empresa")

    orders = await db.service_orders.find(
        {"company_id": company_id, "vehicle_id": vehicle_id},
        {"_id": 0},
    ).sort("created_at", -1).to_list(200)

    pendings = await db.maintenance_pendings.find(
        {"company_id": company_id, "vehicle_id": vehicle_id},
        {"_id": 0},
    ).sort("created_at", -1).to_list(200)

    return {
        "vehicle": vehicle,
        "service_orders": orders,
        "maintenance_pendings": pendings,
        "totals": {
            "service_orders_returned": len(orders),
            "pendings_returned": len(pendings),
        },
        "limit_per_collection": 200,
    }


@router.get("/maintenance-pendings")
async def list_maintenance_pendings(
    vehicle_id: str | None = None,
    status: str | None = None,
    limit: int = 100,
    offset: int = 0,
    user: dict = Depends(get_current_user),
):
    """Consulta paginada de pendências da empresa, sem alterações de dados."""
    if user.get("role") not in {"supervisor", "oficina"} or not user.get("company_id"):
        raise HTTPException(status_code=403, detail="Acesso restrito à supervisão e oficina")
    if not 1 <= limit <= 200 or not 0 <= offset <= 100000:
        raise HTTPException(status_code=422, detail="Paginação inválida")
    allowed = {"Ativa", "Aguardando validação", "Resolvida"}
    if status is not None and status not in allowed:
        raise HTTPException(status_code=422, detail="Status de pendência inválido")
    query = {"company_id": user["company_id"]}
    if vehicle_id:
        query["vehicle_id"] = vehicle_id
    if status:
        query["status"] = status
    cursor = db.maintenance_pendings.find(query, {"_id": 0})
    return await cursor.sort("created_at", -1).skip(offset).limit(limit).to_list(limit)


@router.get("/maintenance-pendings/{pending_id}")
async def get_maintenance_pending(
    pending_id: str,
    user: dict = Depends(get_current_user),
):
    """Detalhe e trilha de auditoria de uma pendência da empresa."""
    if user.get("role") not in {"supervisor", "oficina"} or not user.get("company_id"):
        raise HTTPException(status_code=403, detail="Acesso restrito à supervisão e oficina")
    pending = await db.maintenance_pendings.find_one(
        {"id": pending_id, "company_id": user["company_id"]}, {"_id": 0}
    )
    if pending is None:
        raise HTTPException(status_code=404, detail="Pendência não encontrada")
    return pending
