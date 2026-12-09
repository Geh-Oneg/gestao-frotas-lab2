"""Etapa 8: histórico por veículo; testes unitários somente com mocks."""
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
def database(monkeypatch):
    def cursor(items):
        obj = MagicMock()
        obj.sort.return_value = obj
        obj.to_list = AsyncMock(return_value=items)
        return obj

    orders = cursor([{"id": "OS1", "vehicle_id": "V1"}])
    pendings = cursor([{"id": "P1", "vehicle_id": "V1"}])
    db = SimpleNamespace(
        vehicles=SimpleNamespace(find_one=AsyncMock(return_value={"id": "V1", "plate": "AAA1234"})),
        service_orders=SimpleNamespace(find=MagicMock(return_value=orders)),
        maintenance_pendings=SimpleNamespace(find=MagicMock(return_value=pendings)),
    )
    monkeypatch.setattr(workshop, "db", db)
    return db, orders, pendings


def actor(role="supervisor", company="EMP1"):
    return {"role": role, "company_id": company, "name": "Teste"}


@pytest.mark.anyio
async def test_retorna_historico_e_totais(database):
    result = await workshop.get_vehicle_maintenance_history("V1", actor())
    assert result["vehicle"]["plate"] == "AAA1234"
    assert result["totals"] == {"service_orders_returned": 1, "pendings_returned": 1}
    assert result["limit_per_collection"] == 200


@pytest.mark.anyio
async def test_filtros_isolam_empresa_e_veiculo(database):
    db, orders, pendings = database
    await workshop.get_vehicle_maintenance_history("V1", actor())
    assert db.vehicles.find_one.await_args.args[0] == {"id": "V1", "company_id": "EMP1"}
    assert db.service_orders.find.call_args.args[0] == {"company_id": "EMP1", "vehicle_id": "V1"}
    assert db.maintenance_pendings.find.call_args.args[0] == {"company_id": "EMP1", "vehicle_id": "V1"}
    orders.to_list.assert_awaited_once_with(200)
    pendings.to_list.assert_awaited_once_with(200)


@pytest.mark.anyio
async def test_oficina_pode_consultar(database):
    result = await workshop.get_vehicle_maintenance_history("V1", actor("oficina"))
    assert result["vehicle"]["id"] == "V1"


@pytest.mark.anyio
async def test_motorista_bloqueado(database):
    with pytest.raises(HTTPException) as exc:
        await workshop.get_vehicle_maintenance_history("V1", actor("motorista"))
    assert exc.value.status_code == 403
    database[0].vehicles.find_one.assert_not_awaited()


@pytest.mark.anyio
async def test_sem_empresa_bloqueado(database):
    with pytest.raises(HTTPException) as exc:
        await workshop.get_vehicle_maintenance_history("V1", actor(company=None))
    assert exc.value.status_code == 403


@pytest.mark.anyio
async def test_veiculo_inexistente_ou_outra_empresa(database):
    db, _, _ = database
    db.vehicles.find_one.return_value = None
    with pytest.raises(HTTPException) as exc:
        await workshop.get_vehicle_maintenance_history("V1", actor())
    assert exc.value.status_code == 404
    db.service_orders.find.assert_not_called()
    db.maintenance_pendings.find.assert_not_called()
