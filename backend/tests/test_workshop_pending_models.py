"""Testes de contrato, sem acesso a banco de dados."""
import pytest
from pydantic import ValidationError
from models import ServiceExecutionRegister


def test_execucao_antiga_continua_aceita():
    data = ServiceExecutionRegister(mechanic_name="Carlos", execution_notes="Revisado")
    assert data.pending_items == []


def test_execucao_com_pendencia():
    data = ServiceExecutionRegister(
        mechanic_name="Carlos",
        execution_notes="Pastilhas substituídas; discos adiados",
        pending_items=[{"service_item_id": "ITEM-2", "reason": "Peça indisponível"}],
    )
    assert data.pending_items[0].service_item_id == "ITEM-2"
    assert data.pending_items[0].reason == "Peça indisponível"


def test_execucao_rejeita_pendencia_duplicada():
    with pytest.raises(ValidationError):
        ServiceExecutionRegister(
            mechanic_name="Carlos",
            execution_notes="Revisado",
            pending_items=[
                {"service_item_id": "ITEM-2", "reason": "Peça indisponível"},
                {"service_item_id": "ITEM-2", "reason": "Falta tempo"},
            ],
        )


def test_execucao_rejeita_id_ou_motivo_vazio():
    with pytest.raises(ValidationError):
        ServiceExecutionRegister(
            mechanic_name="Carlos",
            execution_notes="Revisado",
            pending_items=[{"service_item_id": " ", "reason": "Peça indisponível"}],
        )
