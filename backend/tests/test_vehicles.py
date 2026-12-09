
import sys
import types
import importlib
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException


@pytest.fixture
def ambiente_veiculos(monkeypatch):
    """
    Prepara um banco simulado antes de importar a rota.
    Não utiliza MongoDB real.
    """
    fake_shared = types.ModuleType("core.shared")
    fake_shared.db = MagicMock()

    fake_shared.client = MagicMock()

    session = MagicMock()
    session.__aenter__.return_value = session

    async def executar_transacao(callback):
        return await callback(session)

    session.with_transaction = AsyncMock(
        side_effect=executar_transacao
    )

    fake_shared.client.start_session = AsyncMock(return_value=session)

    # Cada teste recebe operações independentes.
    fake_shared.db.vehicles.find_one = AsyncMock()
    fake_shared.db.vehicles.update_one = AsyncMock()
    fake_shared.db.service_orders.find_one = AsyncMock()

    nomes = [
        "hash_password",
        "verify_password",
        "create_access_token",
        "get_current_user",
        "require_supervisor",
        "clean_user",
        "generate_os_number",
        "require_password_changed",
    ]

    for nome in nomes:
        setattr(fake_shared, nome, MagicMock())

    fake_shared.VALID_ROLES = ["motorista", "supervisor"]
    fake_shared.VALID_STATUSES = [
        "Pendente",
        "Em Análise",
        "Em Manutenção",
        "Concluída",
        "Rejeitada",
    ]

    monkeypatch.setitem(sys.modules, "core.shared", fake_shared)

    # Evita reutilizar uma rota importada em outro teste.
    monkeypatch.delitem(sys.modules, "routes.vehicles", raising=False)

    modulo = importlib.import_module("routes.vehicles")

    yield modulo, fake_shared.db

    # Remove a referência ao módulo criado com o banco falso.
    monkeypatch.delitem(sys.modules, "routes.vehicles", raising=False)


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.mark.anyio
async def test_nao_arquivar_veiculo_com_os_aberta(ambiente_veiculos):
    modulo, db = ambiente_veiculos

    db.vehicles.find_one.return_value = {
        "id": "VEICULO-TESTE",
        "company_id": "EMPRESA-TESTE",
        "plate": "ABC1D23",
        "status": "Ativo",
    }

    db.service_orders.find_one.return_value = {
        "id": "OS-TESTE",
        "status": "Pendente",
    }

    with pytest.raises(HTTPException) as erro:
        await modulo.archive_vehicle(
            vehicle_id="VEICULO-TESTE",
            user={
                "role": "supervisor",
                "company_id": "EMPRESA-TESTE",
            },
        )

    assert erro.value.status_code == 409
    db.vehicles.update_one.assert_awaited_once()


@pytest.mark.anyio
async def test_nao_arquivar_veiculo_de_outra_empresa(ambiente_veiculos):
    modulo, db = ambiente_veiculos

    # A consulta não encontra o veículo dentro da Empresa B.
    db.vehicles.find_one.return_value = None

    with pytest.raises(HTTPException) as erro:
        await modulo.archive_vehicle(
            vehicle_id="VEICULO-EMPRESA-A",
            user={
                "role": "supervisor",
                "company_id": "EMPRESA-B",
            },
        )

    assert erro.value.status_code == 404

    # Confirma que a consulta exige a empresa autenticada.
    db.vehicles.find_one.assert_awaited_once()

    assert db.vehicles.find_one.await_args.args[0] == {
        "id": "VEICULO-EMPRESA-A",
        "company_id": "EMPRESA-B",
    }

    assert "session" in db.vehicles.find_one.await_args.kwargs


@pytest.mark.anyio
async def test_reativar_veiculo_arquivado(ambiente_veiculos):
    modulo, db = ambiente_veiculos

    # Simula que o MongoDB encontrou o veículo arquivado.
    db.vehicles.update_one.return_value.matched_count = 1

    resultado = await modulo.reactivate_vehicle(
        vehicle_id="VEICULO-TESTE",
        user={
            "role": "supervisor",
            "company_id": "EMPRESA-TESTE",
        },
    )

    assert resultado["ok"] is True

    # Verifica exatamente o filtro e a atualização enviados ao banco.
    db.vehicles.update_one.assert_awaited_once_with(
        {
            "id": "VEICULO-TESTE",
            "company_id": "EMPRESA-TESTE",
            "status": "Arquivado",
        },
        {
            "$set": {"status": "Ativo"},
            "$unset": {"archived_at": ""},
        },
    )

@pytest.mark.anyio
async def test_reativar_veiculo_nao_arquivado(ambiente_veiculos):
    modulo, db = ambiente_veiculos

    # Simula que nenhum veículo arquivado corresponde ao filtro.
    db.vehicles.update_one.return_value.matched_count = 0

    with pytest.raises(HTTPException) as erro:
        await modulo.reactivate_vehicle(
            vehicle_id="VEICULO-TESTE",
            user={
                "role": "supervisor",
                "company_id": "EMPRESA-TESTE",
            },
        )

    assert erro.value.status_code == 404

    db.vehicles.update_one.assert_awaited_once_with(
        {
            "id": "VEICULO-TESTE",
            "company_id": "EMPRESA-TESTE",
            "status": "Arquivado",
        },
        {
            "$set": {"status": "Ativo"},
            "$unset": {"archived_at": ""},
        },
    )
