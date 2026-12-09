"""Testes isolados do fluxo transacional, sem acesso ao MongoDB."""
import importlib
import sys
import types
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException
from models import ServiceExecutionRegister


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def ambiente(monkeypatch):
    fake = types.ModuleType("core.shared")
    fake.db = MagicMock()
    fake.get_current_user = MagicMock()
    fake.db.service_orders.update_one = AsyncMock(return_value=SimpleNamespace(matched_count=1))
    fake.db.maintenance_pendings.insert_many = AsyncMock()
    fake.db.service_orders.find_one = AsyncMock(return_value={
        "id": "OS-1", "company_id": "A", "status": "Em Manutenção", "vehicle_id": "V-1",
        "service_items": [{"id": "S-1", "os_id": "OS-1", "company_id": "A",
                           "description": "Revisar freios", "execution_status": "Não iniciado"}],
    })

    class Sessao:
        async def __aenter__(self):
            return self
        async def __aexit__(self, *_):
            return False
        async def with_transaction(self, fn):
            return await fn(self)

    fake.client = MagicMock()
    fake.client.start_session = AsyncMock(return_value=Sessao())
    monkeypatch.setitem(sys.modules, "core.shared", fake)
    monkeypatch.delitem(sys.modules, "routes.workshop", raising=False)
    modulo = importlib.import_module("routes.workshop")
    yield modulo, fake.db
    monkeypatch.delitem(sys.modules, "routes.workshop", raising=False)


def dados(item="S-1"):
    return ServiceExecutionRegister(mechanic_name="Carlos", execution_notes="Revisão parcial",
        pending_items=[{"service_item_id": item, "reason": "Peça indisponível"}])


def usuario():
    return {"name": "Ana", "role": "oficina", "company_id": "A"}


@pytest.mark.anyio
async def test_grava_pendencia_e_devolve_os_na_mesma_sessao(ambiente):
    modulo, db = ambiente
    resposta = await modulo.return_workshop_order("OS-1", dados(), usuario())
    assert resposta["pending_count"] == 1
    doc = db.maintenance_pendings.insert_many.await_args.args[0][0]
    assert doc["origin_os_id"] == "OS-1"
    assert doc["os_history"] == ["OS-1"]
    assert doc["vehicle_id"] == "V-1"
    assert doc["company_id"] == "A"
    assert db.maintenance_pendings.insert_many.await_args.kwargs["session"] is not None
    assert db.service_orders.update_one.await_count == 2


@pytest.mark.anyio
async def test_rejeita_id_inexistente_sem_escrever(ambiente):
    modulo, db = ambiente
    with pytest.raises(HTTPException) as exc:
        await modulo.return_workshop_order("OS-1", dados("S-INEXISTENTE"), usuario())
    assert exc.value.status_code == 422
    db.maintenance_pendings.insert_many.assert_not_awaited()
    db.service_orders.update_one.assert_not_awaited()


@pytest.mark.anyio
async def test_rejeita_os_sem_veiculo(ambiente):
    modulo, db = ambiente
    db.service_orders.find_one.return_value.pop("vehicle_id")
    with pytest.raises(HTTPException) as exc:
        await modulo.return_workshop_order("OS-1", dados(), usuario())
    assert exc.value.status_code == 409
    db.maintenance_pendings.insert_many.assert_not_awaited()


@pytest.mark.anyio
async def test_falha_de_insercao_nao_e_silenciada(ambiente):
    modulo, db = ambiente
    db.maintenance_pendings.insert_many.side_effect = RuntimeError("falha simulada")
    with pytest.raises(RuntimeError, match="falha simulada"):
        await modulo.return_workshop_order("OS-1", dados(), usuario())


@pytest.mark.anyio
async def test_nao_pode_devolver_os_de_outra_empresa(ambiente):
    modulo, db = ambiente
    db.service_orders.find_one.return_value = None
    with pytest.raises(HTTPException) as exc:
        await modulo.return_workshop_order("OS-1", dados(), usuario())
    assert exc.value.status_code == 404
    db.maintenance_pendings.insert_many.assert_not_awaited()
