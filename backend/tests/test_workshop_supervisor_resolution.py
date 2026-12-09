"""Etapa 7: validação de resolução de pendência pelo supervisor (sem Mongo real)."""
from types import SimpleNamespace
from unittest.mock import AsyncMock
import os
from dotenv import load_dotenv
load_dotenv()
os.environ.setdefault("MONGODB_URI", "mongodb://localhost:27017")

import pytest
from fastapi import HTTPException
from pydantic import ValidationError
import routes.workshop as workshop


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def db_mock(monkeypatch):
    fake = SimpleNamespace(
        service_orders=SimpleNamespace(find_one=AsyncMock(return_value={
            "id": "OS2", "company_id": "EMP1", "vehicle_id": "V1"
        })),
        maintenance_pendings=SimpleNamespace(
            update_one=AsyncMock(return_value=SimpleNamespace(matched_count=1))
        ),
    )
    monkeypatch.setattr(workshop, "db", fake)
    return fake


def supervisor():
    return {"name": "Supervisora", "role": "supervisor", "company_id": "EMP1"}


@pytest.mark.anyio
async def test_aprovacao_marca_resolvida_e_audita(db_mock):
    result = await workshop.validate_pending_resolution(
        "OS2", "P1", workshop.PendingResolutionDecision(
            approved=True, justification="  Serviço conferido  "
        ), supervisor())
    assert result["status"] == "Resolvida"
    filtro, update = db_mock.maintenance_pendings.update_one.await_args.args
    assert filtro["company_id"] == "EMP1"
    assert filtro["vehicle_id"] == "V1"
    assert filtro["status"] == "Aguardando validação"
    assert filtro["resolution_submission.os_id"] == "OS2"
    assert update["$set"]["status"] == "Resolvida"
    assert update["$set"]["resolution_validation"]["justification"] == "Serviço conferido"
    assert update["$push"]["resolution_history"]["validated_by"] == "Supervisora"
    assert "$unset" not in update


@pytest.mark.anyio
async def test_rejeicao_reabre_pendencia_e_preserva_historico(db_mock):
    result = await workshop.validate_pending_resolution(
        "OS2", "P1", workshop.PendingResolutionDecision(
            approved=False, justification="Reparar novamente"
        ), supervisor())
    assert result["status"] == "Ativa"
    _, update = db_mock.maintenance_pendings.update_one.await_args.args
    assert update["$set"]["status"] == "Ativa"
    assert update["$unset"] == {"resolution_submission": ""}
    assert update["$push"]["resolution_history"]["action"] == "Resolução devolvida"


@pytest.mark.anyio
async def test_bloqueia_usuario_nao_supervisor(db_mock):
    with pytest.raises(HTTPException) as err:
        await workshop.validate_pending_resolution(
            "OS2", "P1", workshop.PendingResolutionDecision(
                approved=True, justification="OK"
            ), {"name": "Oficina", "role": "oficina", "company_id": "EMP1"})
    assert err.value.status_code == 403
    db_mock.maintenance_pendings.update_one.assert_not_awaited()


@pytest.mark.anyio
async def test_bloqueia_os_de_outra_empresa(db_mock):
    db_mock.service_orders.find_one.return_value = None
    with pytest.raises(HTTPException) as err:
        await workshop.validate_pending_resolution(
            "OS2", "P1", workshop.PendingResolutionDecision(
                approved=True, justification="OK"
            ), supervisor())
    assert err.value.status_code == 404
    assert db_mock.service_orders.find_one.await_args.args[0]["company_id"] == "EMP1"
    db_mock.maintenance_pendings.update_one.assert_not_awaited()


@pytest.mark.anyio
async def test_bloqueia_validacao_repetida_ou_concorrente(db_mock):
    db_mock.maintenance_pendings.update_one.return_value = SimpleNamespace(matched_count=0)
    with pytest.raises(HTTPException) as err:
        await workshop.validate_pending_resolution(
            "OS2", "P1", workshop.PendingResolutionDecision(
                approved=True, justification="OK"
            ), supervisor())
    assert err.value.status_code == 409


def test_justificativa_obrigatoria():
    with pytest.raises(ValidationError):
        workshop.PendingResolutionDecision(approved=False, justification="   ")
