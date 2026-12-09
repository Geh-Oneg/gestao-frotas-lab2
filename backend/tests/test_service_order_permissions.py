import pytest

from fastapi import HTTPException
from routes.service_orders import list_os, get_os


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.mark.anyio
@pytest.mark.parametrize(
    "role",
    ["platform_admin", "desconhecido", None],
)
async def test_perfil_nao_autorizado_listar_os(role):
    user = {
        "id": "USER-TESTE",
        "role": role,
        "company_id": "EMPRESA-TESTE",
    }

    with pytest.raises(HTTPException) as erro:
        await list_os(user=user)

    assert erro.value.status_code == 403


@pytest.mark.anyio
@pytest.mark.parametrize(
    "role",
    ["platform_admin", "desconhecido", None],
)
async def test_perfil_nao_autorizado_consultar_os(role):
    user = {
        "id": "USER-TESTE",
        "role": role,
        "company_id": "EMPRESA-TESTE",
    }

    with pytest.raises(HTTPException) as erro:
        await get_os(os_id="OS-TESTE", user=user)

    assert erro.value.status_code == 403