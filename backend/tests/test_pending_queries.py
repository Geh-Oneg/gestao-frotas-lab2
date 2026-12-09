"""Testes de consultas de pendências, com banco simulado."""
import os
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from dotenv import load_dotenv
load_dotenv()
os.environ.setdefault("MONGODB_URI", "mongodb://localhost:27017")

import pytest
from fastapi import HTTPException
import routes.workshop as workshop

@pytest.fixture
def anyio_backend():
    return "asyncio"

@pytest.fixture
def fake_db(monkeypatch):
    cursor = MagicMock()
    cursor.sort.return_value = cursor
    cursor.skip.return_value = cursor
    cursor.limit.return_value = cursor
    cursor.to_list = AsyncMock(return_value=[{"id": "P1"}])
    pending = SimpleNamespace(find=MagicMock(return_value=cursor), find_one=AsyncMock(return_value={"id":"P1"}))
    fake = SimpleNamespace(maintenance_pendings=pending)
    monkeypatch.setattr(workshop, "db", fake)
    return fake, cursor

def actor(role="supervisor", company="C1"):
    return {"role":role,"company_id":company}

@pytest.mark.anyio
async def test_listagem_filtrada_e_paginada(fake_db):
    db, cursor = fake_db
    result = await workshop.list_maintenance_pendings("V1", "Ativa", 25, 10, actor())
    assert result == [{"id":"P1"}]
    assert db.maintenance_pendings.find.call_args.args[0] == {"company_id":"C1", "vehicle_id":"V1", "status":"Ativa"}
    cursor.skip.assert_called_once_with(10)
    cursor.limit.assert_called_once_with(25)
    cursor.to_list.assert_awaited_once_with(25)

@pytest.mark.anyio
async def test_listagem_bloqueia_motorista(fake_db):
    with pytest.raises(HTTPException) as e:
        await workshop.list_maintenance_pendings(user=actor("motorista"))
    assert e.value.status_code == 403

@pytest.mark.anyio
async def test_listagem_valida_limite_e_status(fake_db):
    for args in ({"limit": 201}, {"offset": -1}, {"status":"Inexistente"}):
        with pytest.raises(HTTPException) as e:
            await workshop.list_maintenance_pendings(user=actor(), **args)
        assert e.value.status_code == 422

@pytest.mark.anyio
async def test_detalhe_isolado_por_empresa(fake_db):
    db, _ = fake_db
    result = await workshop.get_maintenance_pending("P1", actor())
    assert result["id"] == "P1"
    assert db.maintenance_pendings.find_one.await_args.args[0] == {"id":"P1", "company_id":"C1"}

@pytest.mark.anyio
async def test_detalhe_inexistente(fake_db):
    db, _ = fake_db
    db.maintenance_pendings.find_one.return_value = None
    with pytest.raises(HTTPException) as e:
        await workshop.get_maintenance_pending("P1", actor())
    assert e.value.status_code == 404
