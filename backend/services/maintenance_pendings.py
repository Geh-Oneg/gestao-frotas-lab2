"""Serviço de pendências de manutenção.

Responsável por preservar a OS de origem,
controlar o histórico e evitar transferências duplicadas.
"""

def adicionar_os_ao_historico(
    historico: list[str],
    nova_os_id: str
) -> list[str]:
    """Adiciona uma OS ao histórico sem duplicá-la."""

    if not nova_os_id or not nova_os_id.strip():
        raise ValueError("O ID da OS é obrigatório")

    if nova_os_id in historico:
        return historico.copy()

    return [*historico, nova_os_id]

async def registrar_transferencia(
    db,
    company_id: str,
    pending_id: str,
    nova_os_id: str,
    session=None
) -> bool:
    """Registra uma OS no histórico de uma pendência ativa."""

    if not all(
        isinstance(valor, str) and valor.strip()
        for valor in (company_id, pending_id, nova_os_id)
    ):
        raise ValueError("Os identificadores são obrigatórios")

    pendencia = await db.maintenance_pendings.find_one(
        {
            "id": pending_id,
            "company_id": company_id,
            "status": "Ativa"
        },
        session=session
    )

    if pendencia is None:
        return False

    nova_os = await db.service_orders.find_one(
        {
            "id": nova_os_id,
            "company_id": company_id,
            "vehicle_id": pendencia["vehicle_id"]
        },
        session=session
    )

    if nova_os is None:
        return False

    resultado = await db.maintenance_pendings.update_one(
        {
            "id": pending_id,
            "company_id": company_id,
            "status": "Ativa"
        },
        {
            "$addToSet": {
                "os_history": nova_os_id
            }
        },
        session=session
    )

    return resultado.matched_count == 1

async def buscar_pendencias_ativas(
    db,
    company_id: str,
    vehicle_id: str,
    session=None
) -> list[dict]:
    """Busca pendências ativas de um veículo da empresa."""

    if not company_id or not vehicle_id:
        raise ValueError("Empresa e veículo são obrigatórios")

    cursor = db.maintenance_pendings.find(
        {
            "company_id": company_id,
            "vehicle_id": vehicle_id,
            "status": "Ativa"
        },
        session=session
    )

    return await cursor.to_list(length=None)