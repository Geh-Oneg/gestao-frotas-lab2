"""Testes isolados do cadastro de itens: não conectam ao MongoDB."""
import importlib
import sys
import types
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from models import ServiceItemCreate


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def oficina(monkeypatch):
    fake = types.ModuleType("core.shared")
    fake.db = MagicMock()
    fake.db.service_orders.update_one = AsyncMock(
        return_value=SimpleNamespace(matched_count=1)
    )
    fake.db.service_orders.find_one = AsyncMock(return_value=None)
    fake.get_current_user = MagicMock()
    monkeypatch.setitem(sys.modules, "core.shared", fake)
    monkeypatch.delitem(sys.modules, "routes.workshop", raising=False)
    module = importlib.import_module("routes.workshop")
    yield module, fake.db
    monkeypatch.delitem(sys.modules, "routes.workshop", raising=False)


def usuario(company_id="EMPRESA-A"):
    return {"id": "OF-1", "role": "oficina", "company_id": company_id, "name": "Ana"}


@pytest.mark.anyio
async def test_cadastra_item_na_os_em_manutencao(oficina):
    module, db = oficina
    item = await module.create_workshop_service_item(
        "OS-1",
        ServiceItemCreate(service_type="Freios", description="Trocar pastilhas", diagnosis="Desgaste"),
        usuario(),
    )
    uuid.UUID(item["id"])
    assert item["os_id"] == "OS-1"
    assert item["company_id"] == "EMPRESA-A"
    assert item["execution_status"] == "Não iniciado"
    assert item["created_by"] == "Ana"
    filtro, atualizacao = db.service_orders.update_one.await_args.args
    assert filtro == {"id": "OS-1", "company_id": "EMPRESA-A", "status": "Em Manutenção"}
    assert atualizacao["$push"]["service_items"] == item
    assert "updated_at" in atualizacao["$set"]


@pytest.mark.anyio
async def test_os_de_outra_empresa_nao_recebe_item(oficina):
    module, db = oficina
    db.service_orders.update_one.return_value = SimpleNamespace(matched_count=0)
    db.service_orders.find_one.return_value = None
    with pytest.raises(HTTPException) as erro:
        await module.create_workshop_service_item(
            "OS-B", ServiceItemCreate(service_type="Freios", description="Revisar"), usuario()
        )
    assert erro.value.status_code == 404
    db.service_orders.find_one.assert_awaited_once_with({"id": "OS-B", "company_id": "EMPRESA-A"})


@pytest.mark.anyio
async def test_os_fora_de_manutencao_nao_recebe_item(oficina):
    module, db = oficina
    db.service_orders.update_one.return_value = SimpleNamespace(matched_count=0)
    db.service_orders.find_one.return_value = {"id": "OS-1", "status": "Concluída"}
    with pytest.raises(HTTPException) as erro:
        await module.create_workshop_service_item(
            "OS-1", ServiceItemCreate(service_type="Freios", description="Revisar"), usuario()
        )
    assert erro.value.status_code == 409


@pytest.mark.anyio
async def test_acesso_restrito_a_oficina(oficina):
    module, _ = oficina
    with pytest.raises(HTTPException) as erro:
        await module.require_workshop({"role": "motorista", "company_id": "EMPRESA-A"})
    assert erro.value.status_code == 403
    with pytest.raises(HTTPException) as erro:
        await module.require_workshop({"role": "oficina"})
    assert erro.value.status_code == 403


def test_item_rejeita_campos_vazios():
    with pytest.raises(ValidationError):
        ServiceItemCreate(service_type=" ", description="Revisar")
    with pytest.raises(ValidationError):
        ServiceItemCreate(service_type="Freios", description=" ")
