"""Testes unitários isolados: NÃO conectam ao MongoDB."""
import importlib
import sys
import types
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException



@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def ambiente(monkeypatch):
    fake = types.ModuleType("core.shared")
    fake.db = MagicMock()
    fake.client = MagicMock()

    session = MagicMock()
    session.__aenter__.return_value = session

    async def executar_transacao(callback):
        return await callback(session)

    session.with_transaction = AsyncMock(
        side_effect=executar_transacao
    )

    fake.client.start_session = AsyncMock(return_value=session)

    fake.db.vehicles.find_one_and_update = AsyncMock(return_value=None)

    for collection in (fake.db.vehicles, fake.db.service_orders):
        collection.find_one = AsyncMock(return_value=None)
        collection.update_one = AsyncMock(return_value=SimpleNamespace(matched_count=1))
        collection.insert_one = AsyncMock()
    fake.db.service_orders.delete_one = AsyncMock(return_value=SimpleNamespace(deleted_count=1))
    fake.db.users.find_one = AsyncMock(return_value=None)
    fake.db.maintenance_pendings.find_one = AsyncMock(return_value=None)
    fake.generate_os_number = AsyncMock(return_value="OS-TESTE-001")
    for name in (
        "hash_password", "verify_password", "create_access_token",
        "get_current_user", "require_supervisor", "clean_user",
        "require_password_changed",
    ):
        setattr(fake, name, MagicMock())
    fake.VALID_ROLES = ["motorista", "supervisor"]
    fake.VALID_STATUSES = ["Pendente", "Em Análise", "Em Manutenção", "Concluída", "Rejeitada"]

    # Injetar o módulo falso ANTES de importar qualquer rota.
    monkeypatch.setitem(sys.modules, "core.shared", fake)
    for name in ("routes.vehicles", "routes.service_orders", "routes.users"):
        monkeypatch.delitem(sys.modules, name, raising=False)
    vehicles = importlib.import_module("routes.vehicles")
    orders = importlib.import_module("routes.service_orders")
    users = importlib.import_module("routes.users")
    yield SimpleNamespace(
        vehicles=vehicles,
        orders=orders,
        users=users,
        db=fake.db,
        shared=fake
    )
    for name in ("routes.vehicles", "routes.service_orders", "routes.users"):
        monkeypatch.delitem(sys.modules, name, raising=False)


def supervisor(company="EMPRESA-A"):
    return {"id": "SUP-1", "name": "Supervisor", "role": "supervisor", "company_id": company}


def motorista(company="EMPRESA-A"):
    return {"id": "MOT-1", "name": "Motorista", "matricula": "M001", "role": "motorista", "company_id": company}


def vehicle(status="Ativo"):
    return {"id": "V-1", "company_id": "EMPRESA-A", "plate": "ABC1D23", "status": status}


def vehicle_input(plate=" abc1d23 "):
    return SimpleNamespace(
        plate=plate, vehicle_type="Ônibus", model=" Modelo ", description="",
        renavam="", licensing_due_date="", inspection_due_date="",
        survey_due_date="", additional_notes="",
    )


def os_input():
    return SimpleNamespace(vehicle_plate=" abc1d23 ", vehicle_model=" Ônibus ", km=100,
                           urgency="Média", description=" Freio ")


@pytest.mark.anyio
@pytest.mark.parametrize("role", ["motorista", "platform_admin"])
async def test_permissao_arquivar(ambiente, role):
    with pytest.raises(HTTPException) as exc:
        await ambiente.vehicles.archive_vehicle("V-1", user={"role": role, "company_id": "EMPRESA-A"})
    assert exc.value.status_code == 403
    ambiente.db.vehicles.find_one.assert_not_awaited()


@pytest.mark.anyio
async def test_arquivar_sem_empresa(ambiente):
    with pytest.raises(HTTPException) as exc:
        await ambiente.vehicles.archive_vehicle("V-1", user=supervisor(None))
    assert exc.value.status_code == 403
    ambiente.db.vehicles.find_one.assert_not_awaited()


@pytest.mark.anyio
async def test_arquivar_outra_empresa(ambiente):
    with pytest.raises(HTTPException) as exc:
        await ambiente.vehicles.archive_vehicle(
            "V-1",
            user=supervisor("EMPRESA-B")
        )

    assert exc.value.status_code == 404

    ambiente.db.vehicles.find_one.assert_awaited_once()

    assert ambiente.db.vehicles.find_one.await_args.args[0] == {
        "id": "V-1",
        "company_id": "EMPRESA-B",
    }

    assert "session" in ambiente.db.vehicles.find_one.await_args.kwargs

    ambiente.db.vehicles.update_one.assert_not_awaited()


@pytest.mark.anyio
async def test_arquivar_ja_arquivado(ambiente):
    ambiente.db.vehicles.find_one.return_value = vehicle("Arquivado")
    with pytest.raises(HTTPException) as exc:
        await ambiente.vehicles.archive_vehicle("V-1", user=supervisor())
    assert exc.value.status_code == 409
    ambiente.db.service_orders.find_one.assert_not_awaited()
    ambiente.db.vehicles.update_one.assert_not_awaited()


@pytest.mark.anyio
@pytest.mark.parametrize("status", ["Pendente", "Em Análise", "Em Manutenção"])
async def test_arquivar_com_os_aberta(ambiente, status):
    ambiente.db.vehicles.find_one.return_value = vehicle()
    ambiente.db.service_orders.find_one.return_value = {"status": status}

    with pytest.raises(HTTPException) as exc:
        await ambiente.vehicles.archive_vehicle("V-1", user=supervisor())

    assert exc.value.status_code == 409

    ambiente.db.service_orders.find_one.assert_awaited_once()

    assert ambiente.db.service_orders.find_one.await_args.args[0] == {
        "company_id": "EMPRESA-A",
        "vehicle_plate": "ABC1D23",
        "status": {"$in": ["Pendente", "Em Análise", "Em Manutenção"]},
    }

    assert "session" in ambiente.db.service_orders.find_one.await_args.kwargs
    ambiente.db.vehicles.update_one.assert_awaited_once()


@pytest.mark.anyio
async def test_arquivar_sucesso(ambiente):
    ambiente.db.vehicles.find_one.return_value = vehicle()
    result = await ambiente.vehicles.archive_vehicle("V-1", user=supervisor())
    assert result["ok"] is True
    filtro, update = ambiente.db.vehicles.update_one.await_args.args
    assert filtro == {
    "id": "V-1",
    "company_id": "EMPRESA-A",
    "status": {"$in": ["Ativo", None]},
}
    assert update["$set"]["status"] == "Arquivado"
    assert update["$set"]["archived_at"]


@pytest.mark.anyio
async def test_arquivar_conflito_concorrente(ambiente):
    ambiente.db.vehicles.find_one.return_value = vehicle()
    ambiente.db.vehicles.update_one.return_value = SimpleNamespace(matched_count=0)
    with pytest.raises(HTTPException) as exc:
        await ambiente.vehicles.archive_vehicle("V-1", user=supervisor())
    assert exc.value.status_code == 409


@pytest.mark.anyio
async def test_reativar_sucesso(ambiente):
    result = await ambiente.vehicles.reactivate_vehicle("V-1", user=supervisor())
    assert result["ok"] is True
    ambiente.db.vehicles.update_one.assert_awaited_once_with(
        {"id": "V-1", "company_id": "EMPRESA-A", "status": "Arquivado"},
        {"$set": {"status": "Ativo"}, "$unset": {"archived_at": ""}},
    )


@pytest.mark.anyio
async def test_reativar_sem_correspondencia(ambiente):
    ambiente.db.vehicles.update_one.return_value = SimpleNamespace(matched_count=0)
    with pytest.raises(HTTPException) as exc:
        await ambiente.vehicles.reactivate_vehicle("V-1", user=supervisor())
    assert exc.value.status_code == 404


@pytest.mark.anyio
async def test_motorista_nao_reativa(ambiente):
    with pytest.raises(HTTPException) as exc:
        await ambiente.vehicles.reactivate_vehicle("V-1", user=motorista())
    assert exc.value.status_code == 403
    ambiente.db.vehicles.update_one.assert_not_awaited()


@pytest.mark.anyio
async def test_cadastro_veiculo(ambiente):
    result = await ambiente.vehicles.create_vehicle(vehicle_input(), user=supervisor())
    assert result["plate"] == "ABC1D23"
    assert result["company_id"] == "EMPRESA-A"
    assert result["status"] == "Ativo"
    ambiente.db.vehicles.insert_one.assert_awaited_once()


@pytest.mark.anyio
async def test_cadastro_placa_duplicada(ambiente):
    ambiente.db.vehicles.find_one.return_value = vehicle()
    with pytest.raises(HTTPException) as exc:
        await ambiente.vehicles.create_vehicle(vehicle_input(), user=supervisor())
    assert exc.value.status_code == 400
    ambiente.db.vehicles.insert_one.assert_not_awaited()


@pytest.mark.anyio
async def test_motorista_nao_cadastra(ambiente):
    with pytest.raises(HTTPException) as exc:
        await ambiente.vehicles.create_vehicle(vehicle_input(), user=motorista())
    assert exc.value.status_code == 403
    ambiente.db.vehicles.insert_one.assert_not_awaited()


@pytest.mark.anyio
async def test_edicao_arquivado_bloqueada(ambiente):
    ambiente.db.vehicles.find_one.return_value = vehicle("Arquivado")
    with pytest.raises(HTTPException) as exc:
        await ambiente.vehicles.update_vehicle("V-1", vehicle_input(), user=supervisor())
    assert exc.value.status_code == 409
    ambiente.db.vehicles.update_one.assert_not_awaited()


@pytest.mark.anyio
async def test_edicao_ativa(ambiente):
    ambiente.db.vehicles.find_one.side_effect = [vehicle(), None]
    result = await ambiente.vehicles.update_vehicle("V-1", vehicle_input(), user=supervisor())
    assert result["id"] == "V-1"
    filtro, update = ambiente.db.vehicles.update_one.await_args.args
    assert filtro == {"id": "V-1", "company_id": "EMPRESA-A", "status": {"$ne": "Arquivado"}}
    assert update["$set"]["plate"] == "ABC1D23"


@pytest.mark.anyio
async def test_edicao_outra_empresa(ambiente):
    with pytest.raises(HTTPException) as exc:
        await ambiente.vehicles.update_vehicle("V-1", vehicle_input(), user=supervisor("EMPRESA-B"))
    assert exc.value.status_code == 404
    ambiente.db.vehicles.find_one.assert_awaited_once_with({"id": "V-1", "company_id": "EMPRESA-B"})
    ambiente.db.vehicles.update_one.assert_not_awaited()


@pytest.mark.anyio
@pytest.mark.parametrize("status", ["Arquivado", "Inativo"])
async def test_nao_criar_os_veiculo_indisponivel(ambiente, status):
    ambiente.db.vehicles.find_one.return_value = vehicle(status)
    with pytest.raises(HTTPException) as exc:
        await ambiente.orders.create_os(os_input(), user=motorista())
    assert exc.value.status_code == 409
    ambiente.db.service_orders.insert_one.assert_not_awaited()


@pytest.mark.anyio
async def test_criar_os_veiculo_ativo(ambiente):
    ambiente.db.vehicles.find_one.return_value = vehicle()

    ambiente.db.vehicles.find_one_and_update = AsyncMock(
        return_value=vehicle()
    )
    cursor = MagicMock()
    cursor.to_list = AsyncMock(return_value=[])

    ambiente.db.maintenance_pendings.find.return_value = cursor

    result = await ambiente.orders.create_os(
        os_input(),
        user=motorista()
    )

    assert result["status"] == "Pendente"
    assert result["company_id"] == "EMPRESA-A"
    assert result["vehicle_plate"] == "ABC1D23"

    ambiente.db.service_orders.insert_one.assert_awaited_once()


@pytest.mark.anyio
async def test_nao_criar_os_outra_empresa(ambiente):
    with pytest.raises(HTTPException) as exc:
        await ambiente.orders.create_os(
            os_input(),
            user=motorista("EMPRESA-B")
        )

    assert exc.value.status_code == 404

    ambiente.db.vehicles.find_one.assert_awaited_once()

    assert ambiente.db.vehicles.find_one.await_args.args[0] == {
        "plate": "ABC1D23",
        "company_id": "EMPRESA-B",
    }

    assert "session" in ambiente.db.vehicles.find_one.await_args.kwargs

    ambiente.db.service_orders.insert_one.assert_not_awaited()


@pytest.mark.anyio
async def test_supervisor_nao_cria_os(ambiente):
    with pytest.raises(HTTPException) as exc:
        await ambiente.orders.create_os(os_input(), user=supervisor())
    assert exc.value.status_code == 403
    ambiente.db.service_orders.insert_one.assert_not_awaited()


@pytest.mark.anyio
async def test_nao_reenviar_os_com_veiculo_arquivado(ambiente):
    ambiente.db.service_orders.find_one.return_value = {
        "id": "OS-1", "company_id": "EMPRESA-A", "driver_id": "MOT-1", "status": "Rejeitada"
    }
    ambiente.db.vehicles.find_one.return_value = vehicle("Arquivado")
    with pytest.raises(HTTPException) as exc:
        await ambiente.orders.resubmit_os("OS-1", os_input(), user=motorista())
    assert exc.value.status_code == 409
    ambiente.db.service_orders.update_one.assert_not_awaited()


@pytest.mark.anyio
async def test_nao_reenviar_os_de_outro_motorista(ambiente):
    ambiente.db.service_orders.find_one.return_value = {
        "id": "OS-1", "company_id": "EMPRESA-A", "driver_id": "OUTRO", "status": "Rejeitada"
    }
    with pytest.raises(HTTPException) as exc:
        await ambiente.orders.resubmit_os("OS-1", os_input(), user=motorista())
    assert exc.value.status_code == 403
    ambiente.db.service_orders.update_one.assert_not_awaited()

@pytest.mark.anyio
@pytest.mark.parametrize(
    "target_role,target_company,allowed",
    [
        ("motorista", "EMPRESA-A", True),
        ("oficina", "EMPRESA-A", True),
        ("motorista", "EMPRESA-B", False),
        ("supervisor", "EMPRESA-A", False),
    ],
)
async def test_exclusao_usuario_isolamento(
    ambiente, target_role, target_company, allowed
):
    ambiente.db.users.find_one.return_value = {
        "id": "SUP-1",
        "company_id": "EMPRESA-A",
        "role": "supervisor",
        "password_hash": "hash-teste",
    }
    ambiente.users.verify_password.return_value = True
    ambiente.db.users.delete_one = AsyncMock(
        return_value=SimpleNamespace(
            deleted_count=1 if allowed else 0
        )
    )

    request = MagicMock()
    request.json = AsyncMock(return_value={"password": "senha-teste"})

    if allowed:
        resultado = await ambiente.users.delete_user(
            "USUARIO-2", request, current=supervisor()
        )
        assert resultado == {"ok": True}
    else:
        with pytest.raises(HTTPException) as exc:
            await ambiente.users.delete_user(
                "USUARIO-2", request, current=supervisor()
            )
        assert exc.value.status_code == 404

    filtro = ambiente.db.users.delete_one.call_args.args[0]

    assert filtro["company_id"] == "EMPRESA-A"
    assert filtro["role"] == {"$in": ["motorista", "oficina"]}

@pytest.mark.anyio
async def test_cadastro_publico_bloqueado(monkeypatch):
    import importlib
    import sys
    import types

    fake = types.ModuleType("core.shared")
    fake.db = MagicMock()
    fake.db.users.find_one = AsyncMock(return_value=None)
    fake.db.users.insert_one = AsyncMock()

    for name in (
        "hash_password", "verify_password", "create_access_token",
        "get_current_user", "require_supervisor", "clean_user",
        "generate_os_number", "require_password_changed"
    ):
        setattr(fake, name, MagicMock())

    fake.VALID_ROLES = ["motorista", "supervisor"]
    fake.VALID_STATUSES = []
    # A rota de autenticação multiempresa importa estes helpers no carregamento.
    fake.create_company_selection_token = MagicMock()
    fake.read_company_selection_token = MagicMock()

    monkeypatch.setitem(sys.modules, "core.shared", fake)
    monkeypatch.delitem(sys.modules, "routes.auth", raising=False)

    try:
        auth = importlib.import_module("routes.auth")

        with pytest.raises(HTTPException) as erro:
            await auth.register(
                SimpleNamespace(
                    matricula="TESTE001",
                    name="Usuário Teste",
                    password="SenhaTeste123!",
                    role="motorista"
                )
            )

        assert erro.value.status_code == 403
        fake.db.users.insert_one.assert_not_awaited()

    finally:
        monkeypatch.delitem(sys.modules, "routes.auth", raising=False)

@pytest.mark.anyio
async def test_permissao_oficina(ambiente, monkeypatch):
    import importlib
    import sys

    monkeypatch.delitem(sys.modules, "routes.workshop", raising=False)
    workshop = importlib.import_module("routes.workshop")
    require_workshop = workshop.require_workshop

    usuario_oficina = {
        "id": "OF-1",
        "role": "oficina",
        "company_id": "EMPRESA-A"
    }

    resultado = await require_workshop(usuario_oficina)
    assert resultado == usuario_oficina

    with pytest.raises(HTTPException) as erro:
        await require_workshop({
            "id": "MOT-1",
            "role": "motorista",
            "company_id": "EMPRESA-A"
        })

    assert erro.value.status_code == 403

    with pytest.raises(HTTPException) as erro:
        await require_workshop({
            "id": "OF-2",
            "role": "oficina",
            "company_id": None
        })

    assert erro.value.status_code == 403

@pytest.mark.anyio
async def test_consulta_os_oficina_isolamento(ambiente, monkeypatch):
    import importlib
    import sys

    monkeypatch.delitem(sys.modules, "routes.workshop", raising=False)
    workshop = importlib.import_module("routes.workshop")

    usuario = {
        "id": "OF-1",
        "role": "oficina",
        "company_id": "EMPRESA-A"
    }

    ordem = {
        "id": "OS-001",
        "company_id": "EMPRESA-A",
        "status": "Em Manutenção"
    }

    ambiente.db.service_orders.find_one = AsyncMock(
        return_value=ordem
    )

    resultado = await workshop.get_workshop_order(
        "OS-001", usuario
    )

    assert resultado == ordem

    ambiente.db.service_orders.find_one.assert_awaited_with(
        {
            "id": "OS-001",
            "company_id": "EMPRESA-A"
        },
        {"_id": 0}
    )

    ambiente.db.service_orders.find_one = AsyncMock(
        return_value=None
    )

    with pytest.raises(HTTPException) as erro:
        await workshop.get_workshop_order(
            "OS-OUTRA-EMPRESA", usuario
        )

    assert erro.value.status_code == 404

@pytest.mark.anyio
async def test_devolucao_os_oficina(ambiente, monkeypatch):
    import importlib
    import sys
    from types import SimpleNamespace
    from models import ServiceExecutionRegister

    monkeypatch.delitem(sys.modules, "routes.workshop", raising=False)
    workshop = importlib.import_module("routes.workshop")

    usuario = {
        "id": "OF-1",
        "name": "Funcionário da Oficina",
        "role": "oficina",
        "company_id": "EMPRESA-A"
    }

    dados = ServiceExecutionRegister(
        mechanic_name="Carlos",
        execution_notes="Freios revisados e testados"
    )

    ambiente.db.service_orders.update_one = AsyncMock(
        return_value=SimpleNamespace(matched_count=1)
    )

    resultado = await workshop.return_workshop_order(
        "OS-001", dados, usuario
    )

    assert resultado["status"] == "Aguardando validação"

    argumentos = (
        ambiente.db.service_orders.update_one.await_args.args
    )

    filtro, atualizacao = argumentos

    assert filtro == {
        "id": "OS-001",
        "company_id": "EMPRESA-A",
        "status": "Em Manutenção"
    }

    execucao = atualizacao["$set"]["workshop_execution"]

    assert execucao["mechanic_name"] == "Carlos"
    assert execucao["execution_notes"] == "Freios revisados e testados"
    assert execucao["registered_by"] == "Funcionário da Oficina"

    historico = atualizacao["$push"]["status_history"]

    assert historico["status"] == "Aguardando validação"
    assert historico["mechanic_name"] == "Carlos"

@pytest.mark.anyio
async def test_devolucao_os_status_invalido(ambiente, monkeypatch):
    import importlib
    import sys
    from types import SimpleNamespace
    from models import ServiceExecutionRegister

    monkeypatch.delitem(sys.modules, "routes.workshop", raising=False)
    workshop = importlib.import_module("routes.workshop")

    usuario = {
        "id": "OF-1",
        "name": "Funcionário da Oficina",
        "role": "oficina",
        "company_id": "EMPRESA-A"
    }

    dados = ServiceExecutionRegister(
        mechanic_name="Carlos",
        execution_notes="Serviço executado"
    )

    ambiente.db.service_orders.update_one = AsyncMock(
        return_value=SimpleNamespace(matched_count=0)
    )

    for status in ("Concluída", "Rejeitada", "Pendente"):
        ambiente.db.service_orders.find_one = AsyncMock(
            return_value={
                "id": "OS-001",
                "company_id": "EMPRESA-A",
                "status": status
            }
        )

        with pytest.raises(HTTPException) as erro:
            await workshop.return_workshop_order(
                "OS-001", dados, usuario
            )

        assert erro.value.status_code == 409

@pytest.mark.anyio
async def test_devolucao_os_outra_empresa(ambiente, monkeypatch):
    import importlib
    import sys
    from types import SimpleNamespace
    from models import ServiceExecutionRegister

    monkeypatch.delitem(sys.modules, "routes.workshop", raising=False)
    workshop = importlib.import_module("routes.workshop")

    usuario = {
        "id": "OF-1",
        "name": "Funcionário da Oficina",
        "role": "oficina",
        "company_id": "EMPRESA-A"
    }

    dados = ServiceExecutionRegister(
        mechanic_name="Carlos",
        execution_notes="Serviço executado"
    )

    ambiente.db.service_orders.update_one = AsyncMock(
        return_value=SimpleNamespace(matched_count=0)
    )

    ambiente.db.service_orders.find_one = AsyncMock(
        return_value=None
    )

    with pytest.raises(HTTPException) as erro:
        await workshop.return_workshop_order(
            "OS-EMPRESA-B", dados, usuario
        )

    assert erro.value.status_code == 404

    filtro = (
        ambiente.db.service_orders.update_one.await_args.args[0]
    )

    assert filtro["company_id"] == "EMPRESA-A"

    ambiente.db.service_orders.find_one.assert_awaited_with({
        "id": "OS-EMPRESA-B",
        "company_id": "EMPRESA-A"
    })

@pytest.mark.anyio
async def test_api_oficina_bloqueia_outros_perfis(ambiente, monkeypatch):
    import importlib
    import sys

    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    monkeypatch.delitem(sys.modules, "routes.workshop", raising=False)
    workshop = importlib.import_module("routes.workshop")

    app = FastAPI()
    app.include_router(workshop.router)

    dados = {
        "mechanic_name": "Carlos",
        "execution_notes": "Freios revisados"
    }

    try:
        with TestClient(app) as client:
            for perfil in ("motorista", "supervisor"):
                async def usuario_simulado(perfil=perfil):
                    return {
                        "id": "USER-1",
                        "name": "Usuário Teste",
                        "role": perfil,
                        "company_id": "EMPRESA-A"
                    }

                app.dependency_overrides[
                    workshop.get_current_user
                ] = usuario_simulado

                resposta = client.post(
                    "/api/workshop/service-orders/OS-001/return",
                    json=dados
                )

                assert resposta.status_code == 403

        ambiente.db.service_orders.update_one.assert_not_awaited()

    finally:
        app.dependency_overrides.clear()

@pytest.mark.anyio
async def test_supervisor_aprova_os_oficina(ambiente, monkeypatch):
    import importlib
    import sys
    from types import SimpleNamespace
    from models import ServiceValidationDecision

    monkeypatch.delitem(
        sys.modules, "routes.service_orders", raising=False
    )
    service_orders = importlib.import_module("routes.service_orders")

    usuario = {
        "id": "SUP-1",
        "name": "Supervisor Teste",
        "role": "supervisor",
        "company_id": "EMPRESA-A"
    }

    dados = ServiceValidationDecision(
        status="Aprovado",
        justification="Serviço conferido e aprovado"
    )

    ambiente.db.service_orders.update_one = AsyncMock(
        return_value=SimpleNamespace(matched_count=1)
    )

    resultado = await service_orders.validate_workshop_order(
        "OS-001", dados, usuario
    )

    assert resultado["status"] == "Concluída"

    filtro, atualizacao = (
        ambiente.db.service_orders.update_one.await_args.args
    )

    assert filtro == {
        "id": "OS-001",
        "company_id": "EMPRESA-A",
        "status": "Aguardando validação"
    }

    assert atualizacao["$set"]["status"] == "Concluída"
    assert (
        atualizacao["$set"]["workshop_validation"]["decision"]
        == "Aprovado"
    )
    assert (
        atualizacao["$push"]["status_history"]["by"]
        == "Supervisor Teste"
    )

@pytest.mark.anyio
async def test_supervisor_devolve_os_para_correcao(ambiente, monkeypatch):
    import importlib
    import sys
    from types import SimpleNamespace
    from models import ServiceValidationDecision

    monkeypatch.delitem(
        sys.modules, "routes.service_orders", raising=False
    )
    service_orders = importlib.import_module("routes.service_orders")

    usuario = {
        "id": "SUP-1",
        "name": "Supervisor Teste",
        "role": "supervisor",
        "company_id": "EMPRESA-A"
    }

    dados = ServiceValidationDecision(
        status="Devolvido",
        justification="Revisar o sistema de freios"
    )

    ambiente.db.service_orders.update_one = AsyncMock(
        return_value=SimpleNamespace(matched_count=1)
    )

    resultado = await service_orders.validate_workshop_order(
        "OS-001", dados, usuario
    )

    assert resultado["status"] == "Em Manutenção"

    filtro, atualizacao = (
        ambiente.db.service_orders.update_one.await_args.args
    )

    assert filtro == {
        "id": "OS-001",
        "company_id": "EMPRESA-A",
        "status": "Aguardando validação"
    }

    assert atualizacao["$set"]["status"] == "Em Manutenção"
    assert (
        atualizacao["$set"]["workshop_validation"]["decision"]
        == "Devolvido"
    )
    assert (
        atualizacao["$set"]["supervisor_notes"]
        == "Revisar o sistema de freios"
    )

@pytest.mark.anyio
async def test_supervisor_nao_pode_validar_como_pendente(
    ambiente, monkeypatch
):
    import importlib
    import sys
    from models import ServiceValidationDecision

    monkeypatch.delitem(
        sys.modules, "routes.service_orders", raising=False
    )
    service_orders = importlib.import_module(
        "routes.service_orders"
    )

    usuario = {
        "id": "SUP-1",
        "name": "Supervisor Teste",
        "role": "supervisor",
        "company_id": "EMPRESA-A"
    }

    dados = ServiceValidationDecision(
        status="Pendente",
        justification="Ainda não conferido"
    )

    ambiente.db.service_orders.update_one = AsyncMock()

    with pytest.raises(HTTPException) as erro:
        await service_orders.validate_workshop_order(
            "OS-001", dados, usuario
        )

    assert erro.value.status_code == 400
    ambiente.db.service_orders.update_one.assert_not_awaited()

@pytest.mark.anyio
async def test_validacao_os_bloqueia_outros_perfis(
    ambiente, monkeypatch
):
    import importlib
    import sys
    from models import ServiceValidationDecision

    monkeypatch.delitem(
        sys.modules, "routes.service_orders", raising=False
    )
    service_orders = importlib.import_module(
        "routes.service_orders"
    )

    dados = ServiceValidationDecision(
        status="Aprovado",
        justification="Serviço conferido"
    )

    ambiente.db.service_orders.update_one = AsyncMock()

    for perfil in ("motorista", "oficina"):
        usuario = {
            "id": "USER-1",
            "name": "Usuário Teste",
            "role": perfil,
            "company_id": "EMPRESA-A"
        }

        with pytest.raises(HTTPException) as erro:
            await service_orders.validate_workshop_order(
                "OS-001", dados, usuario
            )

        assert erro.value.status_code == 403

    ambiente.db.service_orders.update_one.assert_not_awaited()

@pytest.mark.anyio
async def test_validacao_os_outra_empresa(ambiente, monkeypatch):
    import importlib
    import sys
    from types import SimpleNamespace
    from models import ServiceValidationDecision

    monkeypatch.delitem(
        sys.modules, "routes.service_orders", raising=False
    )
    service_orders = importlib.import_module(
        "routes.service_orders"
    )

    usuario = {
        "id": "SUP-1",
        "name": "Supervisor Teste",
        "role": "supervisor",
        "company_id": "EMPRESA-A"
    }

    dados = ServiceValidationDecision(
        status="Aprovado",
        justification="Serviço conferido"
    )

    ambiente.db.service_orders.update_one = AsyncMock(
        return_value=SimpleNamespace(matched_count=0)
    )

    ambiente.db.service_orders.find_one = AsyncMock(
        return_value=None
    )

    with pytest.raises(HTTPException) as erro:
        await service_orders.validate_workshop_order(
            "OS-EMPRESA-B", dados, usuario
        )

    assert erro.value.status_code == 404

    filtro = (
        ambiente.db.service_orders.update_one.await_args.args[0]
    )

    assert filtro == {
        "id": "OS-EMPRESA-B",
        "company_id": "EMPRESA-A",
        "status": "Aguardando validação"
    }

    ambiente.db.service_orders.find_one.assert_awaited_with({
        "id": "OS-EMPRESA-B",
        "company_id": "EMPRESA-A"
    })

@pytest.mark.anyio
async def test_api_validacao_bloqueia_outros_perfis(
    ambiente, monkeypatch
):
    import importlib
    import sys
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    monkeypatch.delitem(
        sys.modules, "routes.service_orders", raising=False
    )
    service_orders = importlib.import_module(
        "routes.service_orders"
    )

    app = FastAPI()
    app.include_router(service_orders.router)

    dados = {
        "status": "Aprovado",
        "justification": "Serviço conferido"
    }

    try:
        with TestClient(app) as client:
            for perfil in ("motorista", "oficina"):

                async def usuario_simulado(perfil=perfil):
                    return {
                        "id": "USER-1",
                        "name": "Usuário Teste",
                        "role": perfil,
                        "company_id": "EMPRESA-A"
                    }

                app.dependency_overrides[
                    service_orders.require_supervisor
                ] = usuario_simulado

                resposta = client.post(
                    "/api/service-orders/OS-001/validate",
                    json=dados
                )

                assert resposta.status_code == 403

        ambiente.db.service_orders.update_one.assert_not_awaited()

    finally:
        app.dependency_overrides.clear()

def test_pendencia_aceita_origem_correta():
    import uuid
    from models import MaintenancePendingRecord

    pendencia = MaintenancePendingRecord(
        id=uuid.uuid4(),
        company_id="empresa-teste",
        vehicle_id="veiculo-1",
        origin_os_id="OS-125",
        service_item_id="servico-1",
        description="Reparo na lataria",
        reason="Aguardando peça",
        os_history=["OS-125", "OS-138", "OS-152"]
    )

    assert pendencia.origin_os_id == "OS-125"
    assert pendencia.os_history == ["OS-125", "OS-138", "OS-152"]


def test_pendencia_bloqueia_origem_incorreta():
    import uuid
    from pydantic import ValidationError
    from models import MaintenancePendingRecord

    with pytest.raises(ValidationError):
        MaintenancePendingRecord(
            id=uuid.uuid4(),
            company_id="empresa-teste",
            vehicle_id="veiculo-1",
            origin_os_id="OS-125",
            service_item_id="servico-1",
            description="Reparo na lataria",
            reason="Aguardando peça",
            os_history=["OS-138", "OS-152"]
        )


def test_pendencia_bloqueia_os_duplicada():
    import uuid
    from pydantic import ValidationError
    from models import MaintenancePendingRecord

    with pytest.raises(ValidationError):
        MaintenancePendingRecord(
            id=uuid.uuid4(),
            company_id="empresa-teste",
            vehicle_id="veiculo-1",
            origin_os_id="OS-125",
            service_item_id="servico-1",
            description="Reparo na lataria",
            reason="Aguardando peça",
            os_history=["OS-125", "OS-138", "OS-138"]
        )

def test_transferencia_pendencia_sem_duplicacao():
    from services.maintenance_pendings import adicionar_os_ao_historico

    historico_original = ["OS-125", "OS-138"]

    # Adiciona uma nova OS
    resultado = adicionar_os_ao_historico(
        historico_original, "OS-152"
    )

    assert resultado == ["OS-125", "OS-138", "OS-152"]

    # Tenta adicionar a mesma OS novamente
    repetido = adicionar_os_ao_historico(
        resultado, "OS-152"
    )

    assert repetido == ["OS-125", "OS-138", "OS-152"]

    # Confirma que o histórico original não foi alterado
    assert historico_original == ["OS-125", "OS-138"]

    # Confirma que a OS de origem foi preservada
    assert repetido[0] == "OS-125"

@pytest.mark.anyio
async def test_registrar_transferencia_pendencia():
    from services.maintenance_pendings import registrar_transferencia

    db = MagicMock()

    db.maintenance_pendings.find_one = AsyncMock(
        return_value={
            "id": "pendencia-1",
            "company_id": "empresa-1",
            "vehicle_id": "veiculo-1",
            "status": "Ativa",
            "origin_os_id": "OS-125"
        }
    )

    db.service_orders.find_one = AsyncMock(
        return_value={
            "id": "OS-138",
            "company_id": "empresa-1",
            "vehicle_id": "veiculo-1"
        }
    )

    db.maintenance_pendings.update_one = AsyncMock(
        return_value=SimpleNamespace(matched_count=1)
    )

    resultado = await registrar_transferencia(
        db=db,
        company_id="empresa-1",
        pending_id="pendencia-1",
        nova_os_id="OS-138"
    )

    assert resultado is True

    db.maintenance_pendings.find_one.assert_awaited_once_with(
        {
            "id": "pendencia-1",
            "company_id": "empresa-1",
            "status": "Ativa"
        },
        session=None
    )

    db.service_orders.find_one.assert_awaited_once_with(
        {
            "id": "OS-138",
            "company_id": "empresa-1",
            "vehicle_id": "veiculo-1"
        },
        session=None
    )

    db.maintenance_pendings.update_one.assert_awaited_once_with(
        {
            "id": "pendencia-1",
            "company_id": "empresa-1",
            "status": "Ativa"
        },
        {
            "$addToSet": {
                "os_history": "OS-138"
            }
        },
        session=None
    )

@pytest.mark.anyio
async def test_pendencia_bloqueia_transferencia_outro_veiculo():
    from services.maintenance_pendings import registrar_transferencia

    db = MagicMock()

    db.maintenance_pendings.find_one = AsyncMock(
        return_value={
            "id": "pendencia-1",
            "company_id": "empresa-1",
            "vehicle_id": "veiculo-A",
            "status": "Ativa",
            "origin_os_id": "OS-125"
        }
    )

    # A consulta exige o veículo A, mas nenhuma OS correspondente é encontrada.
    db.service_orders.find_one = AsyncMock(return_value=None)
    db.maintenance_pendings.update_one = AsyncMock()

    resultado = await registrar_transferencia(
        db=db,
        company_id="empresa-1",
        pending_id="pendencia-1",
        nova_os_id="OS-138"
    )

    assert resultado is False

    db.service_orders.find_one.assert_awaited_once_with(
        {
            "id": "OS-138",
            "company_id": "empresa-1",
            "vehicle_id": "veiculo-A"
        },
        session=None
    )

    # Nenhuma transferência pode ser gravada.
    db.maintenance_pendings.update_one.assert_not_awaited()

@pytest.mark.anyio
async def test_pendencia_bloqueia_transferencia_outra_empresa():
    from services.maintenance_pendings import registrar_transferencia

    db = MagicMock()

    # A pendência não pertence à empresa solicitante.
    db.maintenance_pendings.find_one = AsyncMock(
        return_value=None
    )

    db.service_orders.find_one = AsyncMock()
    db.maintenance_pendings.update_one = AsyncMock()

    resultado = await registrar_transferencia(
        db=db,
        company_id="empresa-B",
        pending_id="pendencia-empresa-A",
        nova_os_id="OS-138"
    )

    assert resultado is False

    db.maintenance_pendings.find_one.assert_awaited_once_with(
        {
            "id": "pendencia-empresa-A",
            "company_id": "empresa-B",
            "status": "Ativa"
        },
        session=None
    )

    # Não deve consultar a OS nem gravar a transferência.
    db.service_orders.find_one.assert_not_awaited()
    db.maintenance_pendings.update_one.assert_not_awaited()

@pytest.mark.anyio
async def test_buscar_pendencias_ativas_do_veiculo():
    from services.maintenance_pendings import buscar_pendencias_ativas

    db = MagicMock()

    pendencias = [
        {
            "id": "pendencia-1",
            "company_id": "empresa-1",
            "vehicle_id": "veiculo-1",
            "origin_os_id": "OS-125",
            "status": "Ativa",
            "os_history": ["OS-125"]
        }
    ]

    cursor = MagicMock()
    cursor.to_list = AsyncMock(return_value=pendencias)
    db.maintenance_pendings.find.return_value = cursor

    resultado = await buscar_pendencias_ativas(
        db=db,
        company_id="empresa-1",
        vehicle_id="veiculo-1"
    )

    assert resultado == pendencias

    db.maintenance_pendings.find.assert_called_once_with(
        {
            "company_id": "empresa-1",
            "vehicle_id": "veiculo-1",
            "status": "Ativa"
        },
        session=None
    )

    cursor.to_list.assert_awaited_once_with(length=None)
@pytest.mark.anyio
async def test_aprovacao_os_bloqueada_por_pendencia_aguardando_validacao(ambiente):
    from models import ServiceValidationDecision

    ambiente.db.maintenance_pendings.find_one.return_value = {"id": "P-1"}
    with pytest.raises(HTTPException) as exc:
        await ambiente.orders.validate_workshop_order(
            "OS-001",
            ServiceValidationDecision(status="Aprovado", justification="Tudo certo"),
            supervisor(),
        )
    assert exc.value.status_code == 409
    filtro = ambiente.db.maintenance_pendings.find_one.await_args.args[0]
    assert filtro["company_id"] == "EMPRESA-A"
    assert filtro["resolution_submission.os_id"] == "OS-001"
    ambiente.db.service_orders.update_one.assert_not_awaited()


@pytest.mark.anyio
async def test_devolucao_os_permitida_com_pendencia_aguardando_validacao(ambiente):
    from models import ServiceValidationDecision

    resultado = await ambiente.orders.validate_workshop_order(
        "OS-001",
        ServiceValidationDecision(status="Devolvido", justification="Revisar novamente"),
        supervisor(),
    )
    assert resultado["status"] == "Em Manutenção"
    ambiente.db.maintenance_pendings.find_one.assert_not_awaited()

@pytest.mark.anyio
async def test_aprovacao_consulta_pendencias_e_atualiza_na_mesma_transacao(ambiente):
    from models import ServiceValidationDecision

    result = await ambiente.orders.validate_workshop_order(
        "OS-001",
        ServiceValidationDecision(
            status="Aprovado",
            justification="Conferido"
        ),
        supervisor(),
    )

    assert result["status"] == "Concluída"

    ambiente.shared.client.start_session.assert_awaited_once()

    session = await ambiente.shared.client.start_session()

    assert (
        ambiente.db.maintenance_pendings.find_one.await_args.kwargs["session"]
        is session
    )

    assert (
        ambiente.db.service_orders.update_one.await_args.kwargs["session"]
        is session
    )

    session.with_transaction.assert_awaited_once()


@pytest.mark.anyio
async def test_falha_transacional_nao_conclui_os(ambiente):
    from models import ServiceValidationDecision

    ambiente.db.maintenance_pendings.find_one.side_effect = RuntimeError(
        "Falha de leitura"
    )

    with pytest.raises(RuntimeError, match="Falha de leitura"):
        await ambiente.orders.validate_workshop_order(
            "OS-001",
            ServiceValidationDecision(
                status="Aprovado",
                justification="Conferido"
            ),
            supervisor(),
        )

    ambiente.db.service_orders.update_one.assert_not_awaited()
