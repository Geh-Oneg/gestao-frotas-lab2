"""Integracao real: oficina registra pendencia e proxima OS a herda.

Todas as operacoes ficam restritas ao banco gestao_frotas_test.
"""
import importlib
import os
import uuid

import pytest
from dotenv import load_dotenv
from motor.motor_asyncio import AsyncIOMotorClient
from models import OSCreate, ServiceExecutionRegister

load_dotenv()


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.mark.anyio
async def test_pendencia_da_oficina_e_herdada_na_proxima_os(monkeypatch):
    client = AsyncIOMotorClient(os.environ["MONGODB_URI"])
    test_db = client["gestao_frotas_test"]
    assert test_db.name == "gestao_frotas_test"

    company_id = "EMPRESA-TESTE-FLUXO-" + uuid.uuid4().hex
    vehicle_id = "VEICULO-TESTE-" + uuid.uuid4().hex
    origin_os_id = "OS-ORIGEM-TESTE-" + uuid.uuid4().hex
    service_id = "ITEM-TESTE-" + uuid.uuid4().hex
    plate = "TST" + uuid.uuid4().hex[:4].upper()
    origin_filter = {"id": origin_os_id, "company_id": company_id}

    try:
        hello = await client.admin.command("hello")
        assert hello.get("setName"), "MongoDB precisa suportar transacoes"

        await test_db.vehicles.insert_one({
            "id": vehicle_id, "company_id": company_id,
            "plate": plate, "model": "Veiculo de teste",
            "status": "Ativo", "os_revision": 0,
        })
        await test_db.service_orders.insert_one({
            **origin_filter,
            "vehicle_id": vehicle_id,
            "status": "Em Manutenção",
            "status_history": [{"status": "Em Manutenção", "by": "Supervisor teste"}],
            "service_items": [{
                "id": service_id, "os_id": origin_os_id,
                "company_id": company_id,
                "description": "Substituir componente",
                "execution_status": "Não iniciado",
            }],
        })

        import core.shared as shared
        workshop = importlib.import_module("routes.workshop")
        orders = importlib.import_module("routes.service_orders")

        # IMPORTANTE: workshop importa db no modulo, mas client dentro da funcao.
        # A abertura da OS importa ambos no modulo.
        monkeypatch.setattr(workshop, "db", test_db)
        monkeypatch.setattr(shared, "client", client)
        monkeypatch.setattr(orders, "db", test_db)
        monkeypatch.setattr(orders, "client", client)

        async def numero_teste():
            return "OS-TESTE-" + uuid.uuid4().hex[:12]

        monkeypatch.setattr(orders, "generate_os_number", numero_teste)
        assert workshop.db.name == orders.db.name == "gestao_frotas_test"
        assert orders.client is client and shared.client is client

        retorno = await workshop.return_workshop_order(
            origin_os_id,
            ServiceExecutionRegister(
                mechanic_name="Mecanico Teste",
                execution_notes="Componente indisponivel",
                pending_items=[{
                    "service_item_id": service_id,
                    "reason": "Peca indisponivel",
                }],
            ),
            {"name": "Oficina Teste", "role": "oficina", "company_id": company_id},
        )
        assert retorno["pending_count"] == 1

        origem = await test_db.service_orders.find_one(origin_filter)
        assert origem["status"] == "Aguardando validação"
        assert origem["service_items"][0]["execution_status"] == "Não executado"

        pendencias = await test_db.maintenance_pendings.find({
            "company_id": company_id, "origin_os_id": origin_os_id
        }).to_list(length=10)
        assert len(pendencias) == 1
        pendencia = pendencias[0]
        assert pendencia["status"] == "Ativa"
        assert pendencia["os_history"] == [origin_os_id]
        assert pendencia["vehicle_id"] == vehicle_id

        nova_os = await orders.create_os(
            OSCreate(
                vehicle_plate=plate, vehicle_model="Veiculo de teste",
                km=12345, description="Nova solicitacao do motorista",
            ),
            {
                "id": "MOTORISTA-TESTE-" + uuid.uuid4().hex,
                "matricula": "MAT-TESTE", "name": "Motorista Teste",
                "role": "motorista", "company_id": company_id,
                "must_change_password": False,
            },
        )

        nova_gravada = await test_db.service_orders.find_one({
            "id": nova_os["id"], "company_id": company_id
        })
        pendencia_atualizada = await test_db.maintenance_pendings.find_one({
            "id": pendencia["id"], "company_id": company_id
        })

        assert nova_gravada is not None
        assert nova_gravada["vehicle_id"] == vehicle_id
        assert nova_gravada["inherited_pending_ids"] == [pendencia["id"]]
        assert pendencia_atualizada["origin_os_id"] == origin_os_id
        assert pendencia_atualizada["status"] == "Ativa"
        assert pendencia_atualizada["os_history"] == [origin_os_id, nova_os["id"]]
    finally:
        # Exclusivamente documentos desta empresa ficticia no banco de testes.
        await test_db.maintenance_pendings.delete_many({"company_id": company_id})
        await test_db.service_orders.delete_many({"company_id": company_id})
        await test_db.vehicles.delete_many({"company_id": company_id})
        client.close()
