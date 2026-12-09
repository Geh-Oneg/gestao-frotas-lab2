
import os
import uuid

import pytest
from dotenv import load_dotenv
from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorCollection

load_dotenv()


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.mark.anyio
async def test_transacao_mongodb_rollback():
    # Conexão independente do banco operacional.
    uri = os.environ["MONGODB_URI"]
    client = AsyncIOMotorClient(uri)

    db = client["gestao_frotas_test"]
    collection = db["_integration_checks"]

    document_id = str(uuid.uuid4())

    try:
        # Confirma que o servidor suporta replica set.
        hello = await client.admin.command("hello")
        assert hello.get("setName") == "rs0"

        documento = {
            "id": document_id,
            "teste": "rollback",
        }

        # Provoca uma falha dentro da transação.
        with pytest.raises(RuntimeError):
            async with await client.start_session() as session:
                async with session.start_transaction():
                    await collection.insert_one(
                        documento,
                        session=session
                    )

                    raise RuntimeError("Falha simulada")

        # Confirma que a inserção foi desfeita.
        resultado = await collection.find_one({
            "id": document_id
        })

        assert resultado is None

    finally:
        client.close()

        
import asyncio

from fastapi import HTTPException
from pymongo.errors import PyMongoError
from models import OSCreate
import routes.vehicles as vehicles_route
import routes.service_orders as orders_route


@pytest.mark.anyio
async def test_concorrencia_abertura_os_e_arquivamento():
    uri = os.environ["MONGODB_URI"]
    test_client = AsyncIOMotorClient(uri)
    test_db = test_client["gestao_frotas_test"]

    company_id = "EMPRESA-TESTE-CONCORRENCIA"
    vehicle_id = str(uuid.uuid4())
    plate = "ABC1D" + uuid.uuid4().hex[:2].upper()

    supervisor = {
        "id": "SUP-TESTE",
        "role": "supervisor",
        "company_id": company_id,
    }

    motorista = {
        "id": "MOT-TESTE",
        "name": "Motorista Teste",
        "matricula": "M001",
        "role": "motorista",
        "company_id": company_id,
    }

    original_vehicle_db = vehicles_route.db
    original_vehicle_client = vehicles_route.client
    original_orders_db = orders_route.db
    original_orders_client = orders_route.client
    original_generator = orders_route.generate_os_number

    vehicles_route.db = test_db
    vehicles_route.client = test_client
    orders_route.db = test_db
    orders_route.client = test_client

    async def numero_teste():
        return "OS-TESTE-" + uuid.uuid4().hex[:12]

    orders_route.generate_os_number = numero_teste

    try:
        await test_db.vehicles.insert_one({
            "id": vehicle_id,
            "company_id": company_id,
            "plate": plate,
            "model": "Veículo de teste",
            "status": "Ativo",
        })

        dados_os = OSCreate(
            vehicle_plate=plate,
            vehicle_model="Veículo de teste",
            km=100,
            description="Teste de concorrência",
            urgency="Média",
        )

        async def abrir_os():
            try:
                return await orders_route.create_os(
                    dados_os,
                    user=motorista,
                )
            except (HTTPException, PyMongoError) as erro:
                return erro

        async def arquivar():
            try:
                return await vehicles_route.archive_vehicle(
                    vehicle_id,
                    user=supervisor,
                )
            except (HTTPException, PyMongoError) as erro:
                return erro

        resultado_os, resultado_arquivo = await asyncio.gather(
            abrir_os(),
            arquivar(),
        )

        veiculo_final = await test_db.vehicles.find_one({
            "id": vehicle_id,
            "company_id": company_id,
        })

        ordens = await test_db.service_orders.find({
            "company_id": company_id,
            "vehicle_plate": plate,
        }).to_list(100)

        assert veiculo_final is not None

        # Não pode existir OS criada para veículo arquivado.
        assert not (
            veiculo_final["status"] == "Arquivado"
            and len(ordens) > 0
        ), (
            "INCONSISTÊNCIA: veículo arquivado possui OS criada!"
        )

        print("\nResultado da abertura:", resultado_os)
        print("Resultado do arquivamento:", resultado_arquivo)
        print("Estado final do veículo:", veiculo_final["status"])
        print("Quantidade de OS:", len(ordens))

    finally:
        await test_db.service_orders.delete_many({
            "company_id": company_id,
            "vehicle_plate": plate,
        })

        await test_db.vehicles.delete_one({
            "id": vehicle_id,
            "company_id": company_id,
        })

        vehicles_route.db = original_vehicle_db
        vehicles_route.client = original_vehicle_client
        orders_route.db = original_orders_db
        orders_route.client = original_orders_client
        orders_route.generate_os_number = original_generator

        test_client.close()


@pytest.mark.anyio
async def test_repeticao_automatica_transacao():
    uri = os.environ["MONGODB_URI"]
    client = AsyncIOMotorClient(uri)
    db = client["gestao_frotas_test"]
    collection = db["_integration_checks"]

    tentativas = 0
    document_id = str(uuid.uuid4())

    try:
        async def operacao(session):
            nonlocal tentativas
            tentativas += 1

            if tentativas == 1:
                # Simula um erro transitório reconhecido
                # pelo mecanismo de repetição do MongoDB.
                from pymongo.errors import OperationFailure

                erro = OperationFailure(
                    "Conflito transitório simulado",
                    code=112
                )
                erro._add_error_label("TransientTransactionError")
                raise erro

            await collection.insert_one(
                {
                    "id": document_id,
                    "tentativas": tentativas,
                },
                session=session
            )

        async with await client.start_session() as session:
            await session.with_transaction(operacao)

        resultado = await collection.find_one({"id": document_id})

        assert tentativas >= 2
        assert resultado is not None

        print(f"\nTentativas realizadas: {tentativas}")
        print("Documento gravado:", resultado)

    finally:
        await collection.delete_one({"id": document_id})
        client.close()

@pytest.mark.anyio
async def test_interrupcao_controlada_transacao():
    uri = os.environ["MONGODB_URI"]

    client = AsyncIOMotorClient(uri)
    db = client["gestao_frotas_test"]
    collection = db["_integration_checks"]

    document_id = str(uuid.uuid4())

    class InterrupcaoSimulada(Exception):
        pass

    try:
        try:
            async with await client.start_session() as session:
                async with session.start_transaction():

                    await collection.insert_one(
                        {
                            "id": document_id,
                            "estado": "incompleto",
                        },
                        session=session
                    )

                    # Simula interrupção antes do commit.
                    raise InterrupcaoSimulada(
                        "Operação interrompida"
                    )

        except InterrupcaoSimulada:
            pass

        # Nova conexão para verificar o estado persistido.
        verification_client = AsyncIOMotorClient(uri)

        try:
            verification_db = verification_client[
                "gestao_frotas_test"
            ]

            resultado = await verification_db[
                "_integration_checks"
            ].find_one({"id": document_id})

            assert resultado is None

            print("\nInterrupção simulada com sucesso.")
            print("Documento parcial não foi persistido.")

        finally:
            verification_client.close()

    finally:
        client.close()

@pytest.mark.anyio
async def test_perda_conexao_durante_transacao():
    uri = os.environ["MONGODB_URI"]

    client = AsyncIOMotorClient(uri)
    db = client["gestao_frotas_test"]
    collection = db["_integration_checks"]

    document_id = str(uuid.uuid4())
    session = None

    try:
        session = await client.start_session()
        session.start_transaction()

        await collection.insert_one(
            {
                "id": document_id,
                "estado": "nao_confirmado",
            },
            session=session
        )

        # Encerra a conexão do cliente antes do commit.
        client.close()

        # Uma nova conexão verifica o estado persistido.
        verification_client = AsyncIOMotorClient(uri)
        try:
            verification_db = verification_client[
                "gestao_frotas_test"
            ]

            resultado = await verification_db[
                "_integration_checks"
            ].find_one({"id": document_id})

            assert resultado is None

            print("\nDocumento não confirmado permaneceu invisível.")
            print("Verificação realizada por uma nova conexão.")

        finally:
            verification_client.close()

    finally:
        client.close()


@pytest.mark.anyio
async def test_dez_motoristas_abrem_os_simultaneamente():
    import asyncio
    import uuid
    from datetime import datetime, timezone
    from fastapi import HTTPException
    from motor.motor_asyncio import AsyncIOMotorClient
    from models import OSCreate
    import routes.service_orders as orders_route

    uri = os.environ["MONGODB_URI"]
    test_client = AsyncIOMotorClient(uri)
    test_db = test_client["gestao_frotas_test"]

    company_id = f"empresa-concorrencia-{uuid.uuid4()}"
    plate = f"T{uuid.uuid4().hex[:6].upper()}"
    vehicle_id = str(uuid.uuid4())

    vehicle = {
        "id": vehicle_id,
        "company_id": company_id,
        "plate": plate,
        "model": "Veiculo de teste",
        "status": "Ativo",
        "os_revision": 0,
    }

    original_db = orders_route.db
    original_client = orders_route.client
    original_generator = orders_route.generate_os_number

    async def generate_test_number():
        return f"TEST-{uuid.uuid4().hex[:12]}"

    async def abrir_os(numero):
        user = {
            "id": f"motorista-{numero}",
            "matricula": f"MAT-{numero}",
            "name": f"Motorista {numero}",
            "role": "motorista",
            "company_id": company_id,
            "must_change_password": False,
        }

        data = OSCreate(
            vehicle_plate=plate,
            vehicle_model="Veiculo de teste",
            km=10000 + numero,
            description=f"Teste simultaneo {numero}",
            urgency="Média",
        )

        try:
            resultado = await orders_route.create_os(data, user)
            return {"numero": numero, "ok": True, "id": resultado["id"]}
        except Exception as exc:
            return {
                "numero": numero,
                "ok": False,
                "erro": f"{type(exc).__name__}: {exc}",
            }

    try:
        await test_db.vehicles.insert_one(vehicle)

        orders_route.db = test_db
        orders_route.client = test_client
        orders_route.generate_os_number = generate_test_number

        resultados = await asyncio.gather(
            *(abrir_os(numero) for numero in range(1, 11))
        )

        sucessos = [r for r in resultados if r["ok"]]
        falhas = [r for r in resultados if not r["ok"]]

        documentos = await test_db.service_orders.find({
            "company_id": company_id,
            "vehicle_plate": plate,
        }).to_list(length=20)

        veiculo_final = await test_db.vehicles.find_one({
            "id": vehicle_id,
            "company_id": company_id,
        })

        print(f"\nSucessos: {len(sucessos)}")
        print(f"Falhas: {len(falhas)}")
        print(f"OS gravadas: {len(documentos)}")
        print(f"Revisao do veiculo: {veiculo_final.get('os_revision')}")

        for falha in falhas:
            print(f"Motorista {falha['numero']}: {falha['erro']}")

        assert len(documentos) == len(sucessos), (
            "Quantidade de OS gravadas difere das respostas de sucesso"
        )

        assert all(
            d.get("vehicle_id") == vehicle_id
            for d in documentos
        ), "Uma ou mais OS foram gravadas sem o vehicle_id correto"

        assert len({d["id"] for d in documentos}) == len(documentos), (
            "Foram encontrados IDs de OS duplicados"
        )

        assert all(
            d.get("vehicle_id") == vehicle_id
            for d in documentos
        ), "Uma ou mais OS foram gravadas sem o vehicle_id correto"

        assert veiculo_final["os_revision"] == len(documentos), (
            "Contador de revisoes inconsistente"
        )

        assert len(sucessos) == 10, (
            f"Apenas {len(sucessos)} de 10 motoristas conseguiram abrir OS"
        )

    finally:
        orders_route.db = original_db
        orders_route.client = original_client
        orders_route.generate_os_number = original_generator

        await test_db.service_orders.delete_many({
            "company_id": company_id
        })
        await test_db.vehicles.delete_one({
            "id": vehicle_id,
            "company_id": company_id
        })

        test_client.close()

@pytest.mark.anyio
async def test_arquivamento_e_reenvio_simultaneos():
    import asyncio
    import uuid
    from fastapi import HTTPException
    from motor.motor_asyncio import AsyncIOMotorClient
    from models import OSResubmit
    import routes.service_orders as orders_route
    import routes.vehicles as vehicles_route

    uri = os.environ["MONGODB_URI"]
    test_client = AsyncIOMotorClient(uri)
    test_db = test_client["gestao_frotas_test"]

    original_orders_db = orders_route.db
    original_orders_client = orders_route.client
    original_vehicles_db = vehicles_route.db
    original_vehicles_client = vehicles_route.client

    company_id = f"empresa-disputa-{uuid.uuid4()}"
    plate = f"T{uuid.uuid4().hex[:6].upper()}"
    vehicle_id = str(uuid.uuid4())
    os_id = str(uuid.uuid4())
    driver_id = str(uuid.uuid4())

    motorista = {
        "id": driver_id,
        "matricula": "TEST-001",
        "name": "Motorista Teste",
        "role": "motorista",
        "company_id": company_id,
        "must_change_password": False,
    }

    supervisor = {
        "id": str(uuid.uuid4()),
        "name": "Supervisor Teste",
        "role": "supervisor",
        "company_id": company_id,
    }

    async def tentar_reenvio():
        try:
            resultado = await orders_route.resubmit_os(
                os_id,
                OSResubmit(
                    vehicle_plate=plate,
                    vehicle_model="Veiculo de teste",
                    km=15000,
                    description="OS corrigida para teste",
                    urgency="Média",
                ),
                motorista,
            )
            return ("reenvio", True, resultado)
        except Exception as exc:
            return ("reenvio", False, str(exc))

    async def tentar_arquivamento():
        try:
            resultado = await vehicles_route.archive_vehicle(
                vehicle_id,
                supervisor,
            )
            return ("arquivamento", True, resultado)
        except Exception as exc:
            return ("arquivamento", False, str(exc))

    try:
        await test_db.vehicles.insert_one({
            "id": vehicle_id,
            "company_id": company_id,
            "plate": plate,
            "model": "Veiculo de teste",
            "status": "Ativo",
            "os_revision": 0,
        })

        await test_db.service_orders.insert_one({
            "id": os_id,
            "company_id": company_id,
            "driver_id": driver_id,
            "driver_name": motorista["name"],
            "vehicle_plate": plate,
            "vehicle_model": "Veiculo de teste",
            "km": 14000,
            "description": "OS rejeitada",
            "urgency": "Média",
            "status": "Rejeitada",
            "status_history": [
                {"status": "Rejeitada", "by": "Supervisor Teste"}
            ],
        })

        orders_route.db = test_db
        orders_route.client = test_client
        vehicles_route.db = test_db
        vehicles_route.client = test_client

        resultados = await asyncio.gather(
            tentar_reenvio(),
            tentar_arquivamento(),
        )

        veiculo_final = await test_db.vehicles.find_one({
            "id": vehicle_id,
            "company_id": company_id,
        })

        os_final = await test_db.service_orders.find_one({
            "id": os_id,
            "company_id": company_id,
        })

        print("\nResultados:", resultados)
        print("Veiculo:", veiculo_final["status"])
        print("OS:", os_final["status"])
        print("Revisao:", veiculo_final.get("os_revision"))

        assert not (
            veiculo_final["status"] == "Arquivado"
            and os_final["status"] == "Pendente"
        ), "INCONSISTENCIA: veiculo arquivado com OS reenviada"

        assert sum(1 for _, ok, _ in resultados if ok) == 1, (
            "Esperavamos exatamente uma operacao bem-sucedida"
        )

        if os_final["status"] == "Pendente":
            assert veiculo_final["status"] == "Ativo"
            assert veiculo_final["os_revision"] == 1
            assert len(os_final["status_history"]) == 2
        else:
            assert os_final["status"] == "Rejeitada"
            assert veiculo_final["status"] == "Arquivado"
            assert veiculo_final["os_revision"] == 0

    finally:
        orders_route.db = original_orders_db
        orders_route.client = original_orders_client
        vehicles_route.db = original_vehicles_db
        vehicles_route.client = original_vehicles_client

        await test_db.service_orders.delete_many({
            "company_id": company_id
        })
        await test_db.vehicles.delete_many({
            "company_id": company_id
        })

        test_client.close()

@pytest.mark.anyio
async def test_idempotencia_abertura_os():
    import asyncio
    import uuid
    from fastapi import HTTPException
    from motor.motor_asyncio import AsyncIOMotorClient
    from models import OSCreate
    import routes.service_orders as orders_route

    uri = os.environ["MONGODB_URI"]
    test_client = AsyncIOMotorClient(uri)
    test_db = test_client["gestao_frotas_test"]

    company_id = f"empresa-idempotencia-{uuid.uuid4()}"
    plate = f"T{uuid.uuid4().hex[:6].upper()}"
    vehicle_id = str(uuid.uuid4())

    original_db = orders_route.db
    original_client = orders_route.client
    original_generator = orders_route.generate_os_number

    async def generate_test_number():
        return f"TEST-{uuid.uuid4().hex[:12]}"

    user = {
        "id": "motorista-idempotencia",
        "matricula": "MAT-IDEMP",
        "name": "Motorista Teste",
        "role": "motorista",
        "company_id": company_id,
        "must_change_password": False,
    }

    def dados(request_id, descricao="Teste de idempotencia"):
        return OSCreate(
            vehicle_plate=plate,
            vehicle_model="Veiculo de teste",
            km=10000,
            description=descricao,
            urgency="Média",
            request_id=request_id,
        )

    async def abrir(data):
        return await orders_route.create_os(data, user)

    try:
        await test_db.vehicles.insert_one({
            "id": vehicle_id,
            "company_id": company_id,
            "plate": plate,
            "model": "Veiculo de teste",
            "status": "Ativo",
            "os_revision": 0,
        })

        orders_route.db = test_db
        orders_route.client = test_client
        orders_route.generate_os_number = generate_test_number

        # 1. Primeira abertura.
        request_id = uuid.uuid4()
        primeira = await abrir(dados(request_id))

        # 2. Reenvio idêntico.
        repetida = await abrir(dados(request_id))

        assert primeira["id"] == repetida["id"]
        assert primeira["os_number"] == repetida["os_number"]

        # 3. Mesmo UUID com dados diferentes.
        try:
            await abrir(dados(request_id, "Descricao diferente"))
            pytest.fail("Era esperado HTTP 409")
        except HTTPException as exc:
            assert exc.status_code == 409

        # 4. Dez requisições simultâneas com o mesmo UUID.
        outro_request_id = uuid.uuid4()

        resultados = await asyncio.gather(
            *(abrir(dados(outro_request_id)) for _ in range(10)),
            return_exceptions=True,
        )

        erros = [
            r for r in resultados
            if isinstance(r, BaseException)
        ]

        sucessos = [
            r for r in resultados
            if isinstance(r, dict)
        ]

        documentos = await test_db.service_orders.find({
            "company_id": company_id
        }).to_list(length=20)

        veiculo = await test_db.vehicles.find_one({
            "id": vehicle_id,
            "company_id": company_id
        })

        print(f"\nRespostas com sucesso: {len(sucessos)}")
        print(f"Erros: {len(erros)}")
        print(f"OS gravadas: {len(documentos)}")
        print(f"Revisao do veiculo: {veiculo['os_revision']}")

        for erro in erros:
            print(f"Erro: {type(erro).__name__}: {erro}")

        assert len(erros) == 0, (
            "Algumas requisicoes simultaneas falharam"
        )

        assert len(sucessos) == 10

        assert len({r["id"] for r in sucessos}) == 1, (
            "As respostas apontam para OS diferentes"
        )

        assert len(documentos) == 2, (
            "Foram criadas OS duplicadas"
        )

        assert veiculo["os_revision"] == 2, (
            "A revisao do veiculo aumentou indevidamente"
        )

    finally:
        orders_route.db = original_db
        orders_route.client = original_client
        orders_route.generate_os_number = original_generator

        await test_db.service_orders.delete_many({
            "company_id": company_id
        })

        await test_db.vehicles.delete_one({
            "id": vehicle_id,
            "company_id": company_id
        })

        test_client.close()

@pytest.mark.anyio
async def test_idempotencia_isolamento_entre_empresas():
    import uuid
    from motor.motor_asyncio import AsyncIOMotorClient
    from models import OSCreate
    import routes.service_orders as orders_route

    uri = os.environ["MONGODB_URI"]
    test_client = AsyncIOMotorClient(uri)
    test_db = test_client["gestao_frotas_test"]

    empresa_a = f"empresa-a-{uuid.uuid4()}"
    empresa_b = f"empresa-b-{uuid.uuid4()}"
    request_id = uuid.uuid4()

    # Mesma placa em empresas diferentes, para testar o isolamento.
    plate = f"T{uuid.uuid4().hex[:6].upper()}"

    original_db = orders_route.db
    original_client = orders_route.client
    original_generator = orders_route.generate_os_number

    async def generate_test_number():
        return f"TEST-{uuid.uuid4().hex[:12]}"

    def motorista(empresa, identificador):
        return {
            "id": f"motorista-{identificador}",
            "matricula": f"MAT-{identificador}",
            "name": f"Motorista {identificador}",
            "role": "motorista",
            "company_id": empresa,
            "must_change_password": False,
        }

    def dados():
        return OSCreate(
            vehicle_plate=plate,
            vehicle_model="Veiculo de teste",
            km=10000,
            description="Teste de isolamento",
            urgency="Média",
            request_id=request_id,
        )

    try:
        await test_db.vehicles.insert_many([
            {
                "id": str(uuid.uuid4()),
                "company_id": empresa_a,
                "plate": plate,
                "model": "Veiculo de teste",
                "status": "Ativo",
                "os_revision": 0,
            },
            {
                "id": str(uuid.uuid4()),
                "company_id": empresa_b,
                "plate": plate,
                "model": "Veiculo de teste",
                "status": "Ativo",
                "os_revision": 0,
            },
        ])

        orders_route.db = test_db
        orders_route.client = test_client
        orders_route.generate_os_number = generate_test_number

        user_a = motorista(empresa_a, "A")
        user_b = motorista(empresa_b, "B")

        os_a = await orders_route.create_os(dados(), user_a)
        os_b = await orders_route.create_os(dados(), user_b)

        # O mesmo UUID deve ser permitido em empresas diferentes.
        assert os_a["id"] != os_b["id"]
        assert os_a["company_id"] == empresa_a
        assert os_b["company_id"] == empresa_b

        # Repetir o pedido deve devolver a OS da empresa correta.
        repetida_a = await orders_route.create_os(dados(), user_a)
        repetida_b = await orders_route.create_os(dados(), user_b)

        assert repetida_a["id"] == os_a["id"]
        assert repetida_b["id"] == os_b["id"]

        documentos_a = await test_db.service_orders.find({
            "company_id": empresa_a
        }).to_list(length=10)

        documentos_b = await test_db.service_orders.find({
            "company_id": empresa_b
        }).to_list(length=10)

        assert len(documentos_a) == 1
        assert len(documentos_b) == 1

        veiculo_a = await test_db.vehicles.find_one({
            "company_id": empresa_a,
            "plate": plate,
        })

        veiculo_b = await test_db.vehicles.find_one({
            "company_id": empresa_b,
            "plate": plate,
        })

        assert veiculo_a["os_revision"] == 1
        assert veiculo_b["os_revision"] == 1

        print("\nIsolamento entre empresas: APROVADO")
        print("Mesmo request_id em empresas diferentes: OK")
        print("OS por empresa: 1")
        print("Revisao de cada veiculo: 1")

    finally:
        orders_route.db = original_db
        orders_route.client = original_client
        orders_route.generate_os_number = original_generator

        await test_db.service_orders.delete_many({
            "company_id": {"$in": [empresa_a, empresa_b]}
        })

        await test_db.vehicles.delete_many({
            "company_id": {"$in": [empresa_a, empresa_b]}
        })

        test_client.close()
@pytest.mark.anyio
async def test_exclusao_usuario_isolamento_mongodb(monkeypatch):
    from unittest.mock import AsyncMock, MagicMock
    from types import SimpleNamespace
    import routes.users as users_route

    uri = os.environ["MONGODB_URI"]
    test_client = AsyncIOMotorClient(uri)
    test_db = test_client["gestao_frotas_test"]

    empresa_a = "EMPRESA-A-" + uuid.uuid4().hex
    empresa_b = "EMPRESA-B-" + uuid.uuid4().hex

    supervisor_id = str(uuid.uuid4())
    motorista_a_id = str(uuid.uuid4())
    motorista_b_id = str(uuid.uuid4())
    supervisor_b_id = str(uuid.uuid4())

    # A rota utiliza exclusivamente o banco de testes.
    monkeypatch.setattr(users_route, "db", test_db)
    monkeypatch.setattr(users_route, "verify_password", lambda senha, hash: True)

    supervisor = {
        "id": supervisor_id,
        "company_id": empresa_a,
        "role": "supervisor",
    }

    request = MagicMock()
    request.json = AsyncMock(return_value={"password": "senha-teste"})

    try:
        await test_db.users.insert_many([
            {
                "id": supervisor_id,
                "company_id": empresa_a,
                "role": "supervisor",
                "password_hash": "hash-teste",
            },
            {
                "id": motorista_a_id,
                "company_id": empresa_a,
                "role": "motorista",
            },
            {
                "id": motorista_b_id,
                "company_id": empresa_b,
                "role": "motorista",
            },
            {
                "id": supervisor_b_id,
                "company_id": empresa_a,
                "role": "supervisor",
            },
        ])

        # Supervisor pode excluir motorista da própria empresa.
        resultado = await users_route.delete_user(
            motorista_a_id, request, current=supervisor
        )
        assert resultado == {"ok": True}
        assert await test_db.users.find_one({"id": motorista_a_id}) is None

        # Supervisor não pode excluir motorista de outra empresa.
        with pytest.raises(HTTPException) as exc:
            await users_route.delete_user(
                motorista_b_id, request, current=supervisor
            )
        assert exc.value.status_code == 404
        assert await test_db.users.find_one({"id": motorista_b_id}) is not None

        # Supervisor não pode excluir outro supervisor.
        with pytest.raises(HTTPException) as exc:
            await users_route.delete_user(
                supervisor_b_id, request, current=supervisor
            )
        assert exc.value.status_code == 404
        assert await test_db.users.find_one({"id": supervisor_b_id}) is not None

    finally:
        await test_db.users.delete_many({
            "company_id": {"$in": [empresa_a, empresa_b]}
        })
        test_client.close()

@pytest.mark.anyio
async def test_aprovacao_recuperacao_senha_mongodb(monkeypatch):
    import routes.password_resets as resets_route
    from core.shared import verify_password

    uri = os.environ["MONGODB_URI"]
    test_client = AsyncIOMotorClient(uri)
    test_db = test_client["gestao_frotas_test"]

    company_id = "EMPRESA-RESET-" + uuid.uuid4().hex
    user_id = str(uuid.uuid4())
    reset_id = str(uuid.uuid4())

    supervisor = {
        "id": str(uuid.uuid4()),
        "name": "Supervisor Teste",
        "role": "supervisor",
        "company_id": company_id,
    }

    # Isola a rota no banco e no cliente de testes.
    monkeypatch.setattr(resets_route, "db", test_db)
    monkeypatch.setattr(resets_route, "client", test_client)

    try:
        await test_db.users.insert_one({
            "id": user_id,
            "company_id": company_id,
            "role": "motorista",
            "password_hash": "hash-antigo",
            "must_change_password": False,
        })

        await test_db.password_resets.insert_one({
            "id": reset_id,
            "user_id": user_id,
            "company_id": company_id,
            "status": "pending",
        })

        resultado = await resets_route.approve_reset(
            reset_id,
            supervisor=supervisor,
        )

        usuario = await test_db.users.find_one({"id": user_id})
        solicitacao = await test_db.password_resets.find_one({"id": reset_id})

        senha_temporaria = resultado["temporary_password"]

        assert resultado["status"] == "approved"
        assert solicitacao["status"] == "approved"
        assert usuario["must_change_password"] is True
        assert usuario["password_hash"] != "hash-antigo"

        assert len(senha_temporaria) == 16
        assert senha_temporaria.isalnum()

        assert verify_password(
            senha_temporaria,
            usuario["password_hash"]
        )

        assert senha_temporaria not in str(usuario)
        assert senha_temporaria not in str(solicitacao)

        assert "temp_password" not in solicitacao
        assert "temporary_password" not in solicitacao
        assert "temp_password" not in resultado

    finally:
        await test_db.users.delete_many({"company_id": company_id})
        await test_db.password_resets.delete_many({"company_id": company_id})
        test_client.close()

@pytest.mark.anyio
async def test_rollback_aprovacao_recuperacao_senha(monkeypatch):
    import routes.password_resets as resets_route
    
    uri = os.environ["MONGODB_URI"]
    test_client = AsyncIOMotorClient(uri)
    test_db = test_client["gestao_frotas_test"]

    company_id = "EMPRESA-ROLLBACK-" + uuid.uuid4().hex
    user_id = str(uuid.uuid4())
    reset_id = str(uuid.uuid4())

    supervisor = {
        "id": str(uuid.uuid4()),
        "name": "Supervisor Teste",
        "role": "supervisor",
        "company_id": company_id,
    }

    monkeypatch.setattr(resets_route, "db", test_db)
    monkeypatch.setattr(resets_route, "client", test_client)

    # Guarda o método original da coleção.
    from motor.motor_asyncio import AsyncIOMotorCollection

    original_update = AsyncIOMotorCollection.update_one

    async def simular_falha(self, *args, **kwargs):
        if self.name == "password_resets":
            raise RuntimeError("Falha simulada na aprovação")

        return await original_update(self, *args, **kwargs)

    try:
        await test_db.users.insert_one({
            "id": user_id,
            "company_id": company_id,
            "role": "motorista",
            "password_hash": "hash-antigo",
            "must_change_password": False,
        })

        await test_db.password_resets.insert_one({
            "id": reset_id,
            "user_id": user_id,
            "company_id": company_id,
            "status": "pending",
        })

        # Substitui temporariamente somente o update_one
        # da coleção de solicitações.
        monkeypatch.setattr(
            AsyncIOMotorCollection,
            "update_one",
            simular_falha
        )

        with pytest.raises(RuntimeError, match="Falha simulada"):
            await resets_route.approve_reset(
                reset_id,
                supervisor=supervisor,
            )

        # Verifica que nenhuma alteração foi persistida.
        usuario = await test_db.users.find_one({"id": user_id})
        solicitacao = await test_db.password_resets.find_one({
            "id": reset_id
        })

        assert usuario["password_hash"] == "hash-antigo"
        assert usuario["must_change_password"] is False
        assert solicitacao["status"] == "pending"

    finally:
        monkeypatch.setattr(
            AsyncIOMotorCollection,
            "update_one",
            original_update
        )

        await test_db.users.delete_many({
            "company_id": company_id
        })
        await test_db.password_resets.delete_many({
            "company_id": company_id
        })
        test_client.close()

@pytest.mark.anyio
async def test_aprovacoes_simultaneas_recuperacao_senha(monkeypatch):
    import asyncio
    import routes.password_resets as resets_route
    from core.shared import verify_password

    uri = os.environ["MONGODB_URI"]
    test_client = AsyncIOMotorClient(uri)
    test_db = test_client["gestao_frotas_test"]

    company_id = "EMPRESA-CONCORRENCIA-RESET-" + uuid.uuid4().hex
    user_id = str(uuid.uuid4())
    reset_id = str(uuid.uuid4())

    supervisor = {
        "id": str(uuid.uuid4()),
        "name": "Supervisor Teste",
        "role": "supervisor",
        "company_id": company_id,
    }

    monkeypatch.setattr(resets_route, "db", test_db)
    monkeypatch.setattr(resets_route, "client", test_client)

   
    try:
        await test_db.users.insert_one({
            "id": user_id,
            "company_id": company_id,
            "role": "motorista",
            "password_hash": "hash-antigo",
            "must_change_password": False,
        })

        await test_db.password_resets.insert_one({
            "id": reset_id,
            "user_id": user_id,
            "company_id": company_id,
            "status": "pending",
        })

        async def aprovar():
            return await resets_route.approve_reset(
                reset_id,
                supervisor=supervisor,
            )

        resultados = await asyncio.gather(
            aprovar(),
            aprovar(),
            return_exceptions=True,
        )

        sucessos = [
            r for r in resultados
            if isinstance(r, dict) and r.get("status") == "approved"
        ]

        erros = [
            r for r in resultados
            if isinstance(r, Exception)
        ]

        assert len(sucessos) == 1
        assert len(erros) == 1

        usuario = await test_db.users.find_one({"id": user_id})
        solicitacao = await test_db.password_resets.find_one({
            "id": reset_id
        })

        assert solicitacao["status"] == "approved"
        assert usuario["must_change_password"] is True

        # Obtém a senha gerada pela aprovação vencedora.
        senha_vencedora = sucessos[0]["temporary_password"]

        assert len(senha_vencedora) == 16

        assert verify_password(
            senha_vencedora,
            usuario["password_hash"]
        )

        assert senha_vencedora not in str(usuario)
        assert senha_vencedora not in str(solicitacao)
        assert "temporary_password" not in solicitacao

        assert getattr(erros[0], "status_code", None) == 409

    finally:
        await test_db.users.delete_many({"company_id": company_id})
        await test_db.password_resets.delete_many({
            "company_id": company_id
        })
        test_client.close()

@pytest.mark.anyio
async def test_listagem_resets_oculta_senha_temporaria(monkeypatch):
    import routes.password_resets as resets_route

    uri = os.environ["MONGODB_URI"]
    test_client = AsyncIOMotorClient(uri)
    test_db = test_client["gestao_frotas_test"]

    company_id = "EMPRESA-SEGURANCA-" + uuid.uuid4().hex
    reset_id = str(uuid.uuid4())

    supervisor = {
        "id": str(uuid.uuid4()),
        "name": "Supervisor Teste",
        "role": "supervisor",
        "company_id": company_id,
    }

    monkeypatch.setattr(resets_route, "db", test_db)

    try:
        await test_db.password_resets.insert_one({
            "id": reset_id,
            "user_id": str(uuid.uuid4()),
            "company_id": company_id,
            "status": "approved",
            "created_at": "2026-11-04T12:00:00+00:00",
            "temp_password": "SENHA-SECRETA-TESTE",
        })

        resultado = await resets_route.list_resets(
            supervisor=supervisor,
            status="all",
        )

        registro = next(
            item for item in resultado if item["id"] == reset_id
        )

        assert registro["status"] == "approved"
        assert "temp_password" not in registro
        assert "SENHA-SECRETA-TESTE" not in str(resultado)

        # O campo permanece no banco; apenas não é exposto.
        original = await test_db.password_resets.find_one({
            "id": reset_id
        })
        assert original["temp_password"] == "SENHA-SECRETA-TESTE"

    finally:
        await test_db.password_resets.delete_many({
            "company_id": company_id
        })
        test_client.close()

@pytest.mark.anyio
async def test_transferencias_simultaneas_sem_duplicacao():
    from services.maintenance_pendings import registrar_transferencia

    uri = os.environ["MONGODB_URI"]
    client = AsyncIOMotorClient(uri)
    db = client["gestao_frotas_test"]

    company_id = f"empresa-teste-{uuid.uuid4()}"
    vehicle_id = str(uuid.uuid4())
    pending_id = str(uuid.uuid4())
    origin_os_id = str(uuid.uuid4())
    nova_os_id = str(uuid.uuid4())

    try:
        await db.service_orders.insert_one({
            "id": nova_os_id,
            "company_id": company_id,
            "vehicle_id": vehicle_id,
            "status": "Pendente"
        })

        await db.maintenance_pendings.insert_one({
            "id": pending_id,
            "company_id": company_id,
            "vehicle_id": vehicle_id,
            "origin_os_id": origin_os_id,
            "status": "Ativa",
            "os_history": [origin_os_id]
        })

        resultados = await asyncio.gather(
            *(
                registrar_transferencia(
                    db=db,
                    company_id=company_id,
                    pending_id=pending_id,
                    nova_os_id=nova_os_id
                )
                for _ in range(10)
            )
        )

        pendencia = await db.maintenance_pendings.find_one({
            "id": pending_id,
            "company_id": company_id
        })

        assert all(resultados)
        assert pendencia["origin_os_id"] == origin_os_id
        assert pendencia["os_history"] == [
            origin_os_id,
            nova_os_id
        ]

    finally:
        await db.maintenance_pendings.delete_many({
            "company_id": company_id
        })
        await db.service_orders.delete_many({
            "company_id": company_id
        })
        client.close()

@pytest.mark.anyio
async def test_nova_os_herda_pendencia_ativa():
    from models import OSCreate
    import routes.service_orders as orders_route

    uri = os.environ["MONGODB_URI"]
    test_client = AsyncIOMotorClient(uri)
    test_db = test_client["gestao_frotas_test"]

    assert test_db.name == "gestao_frotas_test"

    company_id = f"empresa-heranca-{uuid.uuid4()}"
    vehicle_id = str(uuid.uuid4())
    plate = f"H{uuid.uuid4().hex[:6].upper()}"

    origin_os_id = str(uuid.uuid4())
    pending_id = str(uuid.uuid4())

    original_db = orders_route.db
    original_client = orders_route.client
    original_generator = orders_route.generate_os_number

    async def generate_test_number():
        return f"TEST-{uuid.uuid4().hex[:12]}"

    user = {
        "id": str(uuid.uuid4()),
        "matricula": "MAT-TESTE",
        "name": "Motorista Teste",
        "role": "motorista",
        "company_id": company_id,
        "must_change_password": False,
    }

    data = OSCreate(
        vehicle_plate=plate,
        vehicle_model="Veiculo de teste",
        km=15000,
        description="Nova OS com pendencia herdada",
        urgency="Média",
    )

    try:
        await test_db.vehicles.insert_one({
            "id": vehicle_id,
            "company_id": company_id,
            "plate": plate,
            "model": "Veiculo de teste",
            "status": "Ativo",
            "os_revision": 0,
        })

        await test_db.maintenance_pendings.insert_one({
            "id": pending_id,
            "company_id": company_id,
            "vehicle_id": vehicle_id,
            "origin_os_id": origin_os_id,
            "service_item_id": str(uuid.uuid4()),
            "description": "Trocar amortecedor",
            "reason": "Peca indisponivel",
            "status": "Ativa",
            "os_history": [origin_os_id],
        })

        orders_route.db = test_db
        orders_route.client = test_client
        orders_route.generate_os_number = generate_test_number

        nova_os = await orders_route.create_os(data, user)

        pendencia = await test_db.maintenance_pendings.find_one({
            "id": pending_id,
            "company_id": company_id,
        })

        os_gravada = await test_db.service_orders.find_one({
            "id": nova_os["id"],
            "company_id": company_id,
        })

        assert os_gravada is not None
        assert pendencia is not None

        assert os_gravada["vehicle_id"] == vehicle_id
        assert os_gravada["inherited_pending_ids"] == [pending_id]

        assert pendencia["origin_os_id"] == origin_os_id
        assert pendencia["os_history"] == [
            origin_os_id,
            nova_os["id"],
        ]

        assert nova_os["inherited_pending_ids"] == [pending_id]

    finally:
        orders_route.db = original_db
        orders_route.client = original_client
        orders_route.generate_os_number = original_generator

        await test_db.maintenance_pendings.delete_many({
            "company_id": company_id
        })
        await test_db.service_orders.delete_many({
            "company_id": company_id
        })
        await test_db.vehicles.delete_many({
            "company_id": company_id
        })

        test_client.close()

@pytest.mark.anyio
async def test_rollback_falha_transferencia_pendencia(monkeypatch):
    from models import OSCreate
    import routes.service_orders as orders_route

    uri = os.environ["MONGODB_URI"]
    test_client = AsyncIOMotorClient(uri)
    test_db = test_client["gestao_frotas_test"]

    assert test_db.name == "gestao_frotas_test"

    company_id = f"empresa-rollback-{uuid.uuid4()}"
    vehicle_id = str(uuid.uuid4())
    plate = f"R{uuid.uuid4().hex[:6].upper()}"
    pending_id = str(uuid.uuid4())
    origin_os_id = str(uuid.uuid4())

    async def generate_test_number():
        return f"TEST-{uuid.uuid4().hex[:12]}"

    async def transferencia_com_falha(*args, **kwargs):
        raise RuntimeError("Falha simulada na transferência")

    user = {
        "id": str(uuid.uuid4()),
        "matricula": "MAT-TESTE",
        "name": "Motorista Teste",
        "role": "motorista",
        "company_id": company_id,
        "must_change_password": False,
    }

    data = OSCreate(
        vehicle_plate=plate,
        vehicle_model="Veiculo de teste",
        km=15000,
        description="Teste de rollback da transferência",
        urgency="Média",
    )

    try:
        await test_db.vehicles.insert_one({
            "id": vehicle_id,
            "company_id": company_id,
            "plate": plate,
            "model": "Veiculo de teste",
            "status": "Ativo",
            "os_revision": 0,
        })

        await test_db.maintenance_pendings.insert_one({
            "id": pending_id,
            "company_id": company_id,
            "vehicle_id": vehicle_id,
            "origin_os_id": origin_os_id,
            "service_item_id": str(uuid.uuid4()),
            "description": "Trocar amortecedor",
            "reason": "Peça indisponível",
            "status": "Ativa",
            "os_history": [origin_os_id],
        })

        monkeypatch.setattr(orders_route, "db", test_db)
        monkeypatch.setattr(orders_route, "client", test_client)
        monkeypatch.setattr(
            orders_route,
            "generate_os_number",
            generate_test_number
        )
        monkeypatch.setattr(
            orders_route,
            "registrar_transferencia",
            transferencia_com_falha
        )

        with pytest.raises(
            RuntimeError,
            match="Falha simulada na transferência"
        ):
            await orders_route.create_os(data, user)

        ordens = await test_db.service_orders.find({
            "company_id": company_id
        }).to_list(length=None)

        pendencia = await test_db.maintenance_pendings.find_one({
            "id": pending_id,
            "company_id": company_id
        })

        veiculo = await test_db.vehicles.find_one({
            "id": vehicle_id,
            "company_id": company_id
        })

        assert ordens == []
        assert pendencia["origin_os_id"] == origin_os_id
        assert pendencia["os_history"] == [origin_os_id]
        assert veiculo["os_revision"] == 0

    finally:
        await test_db.service_orders.delete_many({
            "company_id": company_id
        })
        await test_db.maintenance_pendings.delete_many({
            "company_id": company_id
        })
        await test_db.vehicles.delete_many({
            "company_id": company_id
        })

        test_client.close()

@pytest.mark.anyio
async def test_rollback_apos_primeira_transferencia(monkeypatch):
    from models import OSCreate
    import routes.service_orders as orders_route

    uri = os.environ["MONGODB_URI"]
    test_client = AsyncIOMotorClient(uri)
    test_db = test_client["gestao_frotas_test"]

    assert test_db.name == "gestao_frotas_test"

    company_id = f"empresa-rollback-{uuid.uuid4()}"
    vehicle_id = str(uuid.uuid4())
    plate = f"R{uuid.uuid4().hex[:6].upper()}"
    pending_id = str(uuid.uuid4())
    pending_id_2 = str(uuid.uuid4())
    origin_os_id = str(uuid.uuid4())

    async def generate_test_number():
        return f"TEST-{uuid.uuid4().hex[:12]}"

    from services.maintenance_pendings import registrar_transferencia

    transferencias_realizadas = 0

    async def transferencia_com_falha(*args, **kwargs):
        nonlocal transferencias_realizadas

        transferencias_realizadas += 1

        if transferencias_realizadas == 2:
            raise RuntimeError(
                "Falha simulada na segunda transferência"
            )

        return await registrar_transferencia(*args, **kwargs)

    user = {
        "id": str(uuid.uuid4()),
        "matricula": "MAT-TESTE",
        "name": "Motorista Teste",
        "role": "motorista",
        "company_id": company_id,
        "must_change_password": False,
    }

    data = OSCreate(
        vehicle_plate=plate,
        vehicle_model="Veiculo de teste",
        km=15000,
        description="Teste de rollback da transferência",
        urgency="Média",
    )

    try:
        await test_db.vehicles.insert_one({
            "id": vehicle_id,
            "company_id": company_id,
            "plate": plate,
            "model": "Veiculo de teste",
            "status": "Ativo",
            "os_revision": 0,
        })

        await test_db.maintenance_pendings.insert_one({
            "id": pending_id,
            "company_id": company_id,
            "vehicle_id": vehicle_id,
            "origin_os_id": origin_os_id,
            "service_item_id": str(uuid.uuid4()),
            "description": "Trocar amortecedor",
            "reason": "Peça indisponível",
            "status": "Ativa",
            "os_history": [origin_os_id],
        })

        await test_db.maintenance_pendings.insert_one({
            "id": pending_id_2,
            "company_id": company_id,
            "vehicle_id": vehicle_id,
            "origin_os_id": origin_os_id,
            "service_item_id": str(uuid.uuid4()),
            "description": "Revisar sistema de freios",
            "reason": "Aguardando peça",
            "status": "Ativa",
            "os_history": [origin_os_id],
        })

        monkeypatch.setattr(orders_route, "db", test_db)
        monkeypatch.setattr(orders_route, "client", test_client)
        monkeypatch.setattr(
            orders_route,
            "generate_os_number",
            generate_test_number
        )
        monkeypatch.setattr(
            orders_route,
            "registrar_transferencia",
            transferencia_com_falha
        )

        with pytest.raises(
            RuntimeError,
            match="Falha simulada na segunda transferência"
        ):
            await orders_route.create_os(data, user)

        ordens = await test_db.service_orders.find({
            "company_id": company_id
        }).to_list(length=None)

        pendencia = await test_db.maintenance_pendings.find_one({
            "id": pending_id,
            "company_id": company_id
        })
        pendencia_2 = await test_db.maintenance_pendings.find_one({
            "id": pending_id_2,
            "company_id": company_id
        })

        veiculo = await test_db.vehicles.find_one({
            "id": vehicle_id,
            "company_id": company_id
        })

        assert ordens == []
        assert pendencia["origin_os_id"] == origin_os_id
        assert pendencia["os_history"] == [origin_os_id]
        assert pendencia_2 is not None
        assert pendencia_2["origin_os_id"] == origin_os_id
        assert pendencia_2["os_history"] == [origin_os_id]

        assert transferencias_realizadas == 2
        assert veiculo["os_revision"] == 0

    finally:
        await test_db.service_orders.delete_many({
            "company_id": company_id
        })
        await test_db.maintenance_pendings.delete_many({
            "company_id": company_id
        })
        await test_db.vehicles.delete_many({
            "company_id": company_id
        })

        test_client.close()