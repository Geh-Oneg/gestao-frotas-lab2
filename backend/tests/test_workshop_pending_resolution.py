"""Etapa 6: envio da resolucao da pendencia para validacao do supervisor.

Mocks isolados: nao abre conexao nem altera bancos MongoDB.
"""
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from dotenv import load_dotenv

load_dotenv()

from fastapi import HTTPException
from models import ServiceExecutionRegister
import routes.workshop as workshop


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def ambiente(monkeypatch):
    db = SimpleNamespace(
        service_orders=SimpleNamespace(find_one=AsyncMock(return_value={
            "id": "OS-2", "company_id": "EMP-A",
            "vehicle_id": "VEIC-1", "status": "Em Manutenção",
        })),
        maintenance_pendings=SimpleNamespace(
            find_one=AsyncMock(return_value={
                "id": "P-1", "company_id": "EMP-A",
                "vehicle_id": "VEIC-1", "status": "Ativa",
                "os_history": ["OS-1", "OS-2"],
            }),
            update_one=AsyncMock(return_value=SimpleNamespace(matched_count=1)),
        ),
    )
    monkeypatch.setattr(workshop, "db", db)
    return db


def usuario():
    return {"name": "Oficina Ana", "role": "oficina", "company_id": "EMP-A"}


def dados(**kwargs):
    return ServiceExecutionRegister(
        mechanic_name="Carlos", execution_notes="Servico executado",
        **kwargs,
    )


@pytest.mark.anyio
async def test_envia_para_validacao_sem_marcar_resolvida(ambiente):
    resposta = await workshop.submit_pending_resolution("OS-2", "P-1", dados(), usuario())
    assert resposta["status"] == "Aguardando validação"
    args, kwargs = ambiente.maintenance_pendings.update_one.await_args
    assert args[0]["company_id"] == "EMP-A"
    assert args[0]["vehicle_id"] == "VEIC-1"
    assert args[0]["os_history"] == "OS-2"
    assert args[1]["$set"]["status"] == "Aguardando validação"
    assert args[1]["$set"]["resolution_submission"]["mechanic_name"] == "Carlos"
    assert args[1]["$push"]["resolution_history"]["registered_by"] == "Oficina Ana"


@pytest.mark.anyio
async def test_rejeita_os_fora_da_manutencao(ambiente):
    ambiente.service_orders.find_one.return_value = None
    with pytest.raises(HTTPException) as exc:
        await workshop.submit_pending_resolution("OS-2", "P-1", dados(), usuario())
    assert exc.value.status_code == 409
    ambiente.maintenance_pendings.update_one.assert_not_awaited()


@pytest.mark.anyio
async def test_rejeita_pendencia_de_outro_veiculo_ou_empresa(ambiente):
    ambiente.maintenance_pendings.find_one.return_value = None
    with pytest.raises(HTTPException) as exc:
        await workshop.submit_pending_resolution("OS-2", "P-1", dados(), usuario())
    assert exc.value.status_code == 404
    filtro = ambiente.maintenance_pendings.find_one.await_args.args[0]
    assert filtro["company_id"] == "EMP-A"
    assert filtro["vehicle_id"] == "VEIC-1"
    ambiente.maintenance_pendings.update_one.assert_not_awaited()


@pytest.mark.anyio
async def test_rejeita_alteracao_concorrente(ambiente):
    ambiente.maintenance_pendings.update_one.return_value = SimpleNamespace(matched_count=0)
    with pytest.raises(HTTPException) as exc:
        await workshop.submit_pending_resolution("OS-2", "P-1", dados(), usuario())
    assert exc.value.status_code == 409


@pytest.mark.anyio
async def test_rejeita_novas_pendencias_nesta_operacao(ambiente):
    with pytest.raises(HTTPException) as exc:
        await workshop.submit_pending_resolution(
            "OS-2", "P-1",
            dados(pending_items=[{"service_item_id": "S-1", "reason": "Peca"}]),
            usuario(),
        )
    assert exc.value.status_code == 422
    ambiente.service_orders.find_one.assert_not_awaited()
