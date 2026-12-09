import pytest

from unittest.mock import MagicMock
from fastapi import HTTPException
from routes import users as users_route
from services.employees import create_employee
from models import EmployeeCreate
from pydantic import ValidationError


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.mark.anyio
@pytest.mark.parametrize(
    "role",
    ["platform_admin", "motorista", "oficina"],
)
async def test_bloqueia_listagem_usuarios(role):
    user = {
        "id": "USER-001",
        "role": role,
        "company_id": "EMPRESA-A",
    }

    with pytest.raises(HTTPException) as erro:
        await users_route.list_users(user=user)

    assert erro.value.status_code == 403


@pytest.mark.anyio
@pytest.mark.parametrize(
    "role",
    ["platform_admin", "motorista", "oficina"],
)
async def test_bloqueia_exclusao_usuario(role):
    user = {
        "id": "USER-001",
        "role": role,
        "company_id": "EMPRESA-A",
    }

    with pytest.raises(HTTPException) as erro:
        await users_route.delete_user(
            user_id="USER-002",
            request=MagicMock(),
            current=user,
        )

    assert erro.value.status_code == 403


@pytest.mark.anyio
@pytest.mark.parametrize(
    "role",
    ["platform_admin", "motorista", "oficina"],
)
async def test_bloqueia_cadastro_funcionario(role):
    user = {
        "id": "USER-001",
        "role": role,
        "company_id": "EMPRESA-A",
    }

    data = EmployeeCreate(
        matricula="TESTE001",
        name="Funcionario Teste",
        role="motorista",
    )

    with pytest.raises(HTTPException) as erro:
        await create_employee(user, data)

    assert erro.value.status_code == 403


@pytest.mark.parametrize(
    "role",
    ["platform_admin", "supervisor", "desconhecido"],
)
def test_bloqueia_criacao_perfil_indevido(role):
    with pytest.raises(ValidationError):
        EmployeeCreate(
            matricula="TESTE001",
            name="Funcionario Teste",
            role=role,
        )

from unittest.mock import AsyncMock
from models import UserApprove


@pytest.mark.anyio
async def test_supervisor_nao_altera_usuario_outra_empresa(
    monkeypatch
):
    fake_db = MagicMock()

    fake_db.users.update_one = AsyncMock(
        return_value=MagicMock(matched_count=0)
    )

    monkeypatch.setattr(users_route, "db", fake_db)

    supervisor = {
        "id": "SUP-001",
        "role": "supervisor",
        "company_id": "EMPRESA-A",
    }

    data = UserApprove(approved=True)

    with pytest.raises(HTTPException) as erro:
        await users_route.update_user(
            user_id="USER-EMPRESA-B",
            data=data,
            supervisor=supervisor,
        )

    assert erro.value.status_code == 404

    fake_db.users.update_one.assert_awaited_once_with(
        {
            "id": "USER-EMPRESA-B",
            "company_id": "EMPRESA-A",
            "role": {"$in": ["motorista", "oficina"]},
        },
        {"$set": {"approved": True}},
    )

    fake_db.users.find_one.assert_not_called()

@pytest.mark.anyio
async def test_supervisor_nao_exclui_usuario_outra_empresa(
    monkeypatch
):
    fake_db = MagicMock()

    fake_db.users.find_one = AsyncMock(
        return_value={"password_hash": "hash-ficticio"}
    )

    fake_db.users.delete_one = AsyncMock(
        return_value=MagicMock(deleted_count=0)
    )

    monkeypatch.setattr(users_route, "db", fake_db)

    monkeypatch.setattr(
        users_route,
        "verify_password",
        lambda password, password_hash: True
    )

    supervisor = {
        "id": "SUP-001",
        "role": "supervisor",
        "company_id": "EMPRESA-A",
    }

    request = MagicMock()
    request.json = AsyncMock(
        return_value={"password": "SenhaTeste123"}
    )

    with pytest.raises(HTTPException) as erro:
        await users_route.delete_user(
            user_id="USER-EMPRESA-B",
            request=request,
            current=supervisor,
        )

    assert erro.value.status_code == 404

    fake_db.users.delete_one.assert_awaited_once_with({
        "id": "USER-EMPRESA-B",
        "company_id": "EMPRESA-A",
        "role": {"$in": ["motorista", "oficina"]},
    })