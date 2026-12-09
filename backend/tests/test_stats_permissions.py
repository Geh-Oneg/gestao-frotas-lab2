import pytest
from unittest.mock import AsyncMock, MagicMock
from fastapi import HTTPException
from routes import stats as stats_route


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def mock_db(monkeypatch):
    fake_db = MagicMock()

    fake_db.service_orders.count_documents = AsyncMock(
        return_value=0
    )
    fake_db.users.count_documents = AsyncMock(
        return_value=0
    )
    fake_db.password_resets.count_documents = AsyncMock(
        return_value=0
    )

    monkeypatch.setattr(stats_route, "db", fake_db)

    return fake_db


@pytest.mark.anyio
async def test_supervisor_estatisticas_empresa(mock_db):
    user = {
        "id": "SUP-001",
        "role": "supervisor",
        "company_id": "EMPRESA-A",
    }

    await stats_route.stats(user=user)

    for chamada in mock_db.service_orders.count_documents.call_args_list:
        assert chamada.args[0]["company_id"] == "EMPRESA-A"

    mock_db.users.count_documents.assert_awaited_once_with({
        "company_id": "EMPRESA-A",
        "approved": False,
    })

    mock_db.password_resets.count_documents.assert_awaited_once_with({
        "company_id": "EMPRESA-A",
        "status": "pending",
    })


@pytest.mark.anyio
async def test_motorista_estatisticas_individuais(mock_db):
    user = {
        "id": "MOT-001",
        "role": "motorista",
        "company_id": "EMPRESA-A",
    }

    await stats_route.stats(user=user)

    for chamada in mock_db.service_orders.count_documents.call_args_list:
        filtro = chamada.args[0]

        assert filtro["company_id"] == "EMPRESA-A"
        assert filtro["driver_id"] == "MOT-001"

    mock_db.users.count_documents.assert_not_called()
    mock_db.password_resets.count_documents.assert_not_called()


@pytest.mark.anyio
@pytest.mark.parametrize(
    "role",
    ["platform_admin", "desconhecido", None],
)
async def test_perfil_nao_autorizado(mock_db, role):
    user = {
        "id": "USER-001",
        "role": role,
        "company_id": "EMPRESA-A",
    }

    with pytest.raises(HTTPException) as erro:
        await stats_route.stats(user=user)

    assert erro.value.status_code == 403
    mock_db.service_orders.count_documents.assert_not_called()


@pytest.mark.anyio
async def test_usuario_sem_empresa(mock_db):
    user = {
        "id": "SUP-001",
        "role": "supervisor",
    }

    with pytest.raises(HTTPException) as erro:
        await stats_route.stats(user=user)

    assert erro.value.status_code == 403
    mock_db.service_orders.count_documents.assert_not_called()