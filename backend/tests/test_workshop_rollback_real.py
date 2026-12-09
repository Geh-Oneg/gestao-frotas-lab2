"""Rollback real da devolucao pela oficina; somente gestao_frotas_test."""
import importlib
import os
import uuid

import pytest
from dotenv import load_dotenv
from motor.motor_asyncio import AsyncIOMotorClient
from models import ServiceExecutionRegister

load_dotenv()


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.mark.anyio
async def test_rollback_real_da_oficina_apos_insercao_parcial(monkeypatch):
    # Nunca reutilizar core.shared.db: ele pode apontar para o banco historico.
    client = AsyncIOMotorClient(os.environ["MONGODB_URI"])
    test_db = client["gestao_frotas_test"]
    assert test_db.name == "gestao_frotas_test"

    company_id = "EMPRESA-TESTE-" + uuid.uuid4().hex
    os_id = "OS-TESTE-" + uuid.uuid4().hex
    vehicle_id = "VEICULO-TESTE-" + uuid.uuid4().hex
    service_ids = ["ITEM-" + uuid.uuid4().hex for _ in range(2)]
    filtro = {"id": os_id, "company_id": company_id}
    historico_original = [{"status": "Em Manutenção", "by": "Teste"}]
    documento = {
        **filtro,
        "vehicle_id": vehicle_id,
        "status": "Em Manutenção",
        "status_history": historico_original,
        "service_items": [
            {
                "id": item_id,
                "os_id": os_id,
                "company_id": company_id,
                "description": f"Servico de teste {indice}",
                "execution_status": "Não iniciado",
            }
            for indice, item_id in enumerate(service_ids, start=1)
        ],
    }

    # Falha proposital APOS inserir o primeiro documento na mesma sessao.
    # Se o rollback nao funcionar, a verificacao final encontrara o registro.
    class PendenciasComFalha:
        def __init__(self, collection):
            self.collection = collection
            self.inseriu_primeiro = False

        async def insert_many(self, docs, session=None):
            assert session is not None, "Insercao fora da transacao"
            assert len(docs) == 2
            await self.collection.insert_one(docs[0], session=session)
            self.inseriu_primeiro = True
            raise RuntimeError("FALHA_SIMULADA_APOS_PRIMEIRA_PENDENCIA")

    class BancoIsolado:
        def __init__(self, database):
            self.service_orders = database.service_orders
            self.maintenance_pendings = PendenciasComFalha(database.maintenance_pendings)

    banco_isolado = BancoIsolado(test_db)

    try:
        # Se o servidor nao aceitar transacoes, o teste falha explicitamente.
        hello = await client.admin.command("hello")
        assert hello.get("setName"), "MongoDB precisa de replica set para transacoes"
        await test_db.service_orders.insert_one(documento)

        # Importacao e redirecionamento das DUAS dependencias da rota:
        # workshop.db (importado no modulo) e core.shared.client (importado
        # dentro da funcao return_workshop_order).
        import core.shared as shared
        workshop = importlib.import_module("routes.workshop")
        monkeypatch.setattr(workshop, "db", banco_isolado)
        monkeypatch.setattr(shared, "client", client)
        assert workshop.db is banco_isolado
        assert shared.client is client

        dados = ServiceExecutionRegister(
            mechanic_name="Mecanico de Teste",
            execution_notes="Teste de rollback real",
            pending_items=[
                {"service_item_id": item_id, "reason": "Peca indisponivel"}
                for item_id in service_ids
            ],
        )
        usuario = {"name": "Oficina Teste", "role": "oficina", "company_id": company_id}

        with pytest.raises(RuntimeError, match="FALHA_SIMULADA_APOS_PRIMEIRA_PENDENCIA"):
            await workshop.return_workshop_order(os_id, dados, usuario)

        assert banco_isolado.maintenance_pendings.inseriu_primeiro
        os_depois = await test_db.service_orders.find_one(filtro)
        assert os_depois is not None
        assert os_depois["status"] == "Em Manutenção"
        assert os_depois["status_history"] == historico_original
        assert "workshop_execution" not in os_depois
        assert all(
            item["execution_status"] == "Não iniciado"
            for item in os_depois["service_items"]
        )
        assert await test_db.maintenance_pendings.count_documents(
            {"company_id": company_id, "origin_os_id": os_id}
        ) == 0
    finally:
        # Limpeza SOMENTE dos identificadores exclusivos criados neste teste.
        await test_db.maintenance_pendings.delete_many(
            {"company_id": company_id, "origin_os_id": os_id}
        )
        await test_db.service_orders.delete_one(filtro)
        client.close()
