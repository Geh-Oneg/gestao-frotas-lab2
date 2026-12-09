from enum import Enum
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from typing import Optional
import uuid



class RegisterInput(BaseModel):
    matricula: str
    name: str
    password: str
    role: str = "motorista"


class LoginInput(BaseModel):
    matricula: str
    password: str


class CompanyLoginSelection(BaseModel):
    selection_token: str = Field(min_length=1)
    user_id: str = Field(min_length=1)


class VehicleInput(BaseModel):
    plate: str
    vehicle_type: Optional[str] = ""
    model: str
    description: Optional[str] = ""
    renavam: Optional[str] = ""
    licensing_due_date: Optional[str] = ""
    inspection_due_date: Optional[str] = ""
    survey_due_date: Optional[str] = ""
    additional_notes: Optional[str] = ""

class OSBase(BaseModel):
    model_config = ConfigDict(extra="ignore")
    vehicle_plate: str
    vehicle_model: str
    km: int
    description: str
    urgency: Optional[str] = "Média"


class OSCreate(OSBase):
    request_id: Optional[uuid.UUID] = None


class OSResubmit(OSBase):
    pass


class OSUpdateStatus(BaseModel):
    status: str
    supervisor_notes: Optional[str] = ""

class ServiceItemCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    service_type: str = Field(min_length=1)
    description: str = Field(min_length=1)
    diagnosis: Optional[str] = None

    @field_validator("service_type", "description")
    @classmethod
    def validar_texto(cls, value: str) -> str:
        value = value.strip()

        if not value:
            raise ValueError("O campo não pode estar vazio")

        return value


class MaintenancePendingItemCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    service_item_id: str = Field(min_length=1)
    reason: str = Field(min_length=1)

    @field_validator("service_item_id", "reason")
    @classmethod
    def validar_texto(cls, value: str) -> str:
        value = value.strip()

        if not value:
            raise ValueError("O campo não pode estar vazio")

        return value

class MaintenancePendingRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    company_id: str
    vehicle_id: str
    origin_os_id: str
    service_item_id: str
    description: str
    reason: str
    status: str = "Ativa"
    os_history: list[str] = Field(default_factory=list)

    @field_validator("os_history")
    @classmethod
    def validar_historico(cls, value: list[str]) -> list[str]:
        if len(value) != len(set(value)):
            raise ValueError("O histórico não pode conter OS duplicadas")
        return value

    @model_validator(mode="after")
    def validar_origem(self):
        if not self.os_history:
            raise ValueError("O histórico deve conter a OS de origem")

        if self.os_history[0] != self.origin_os_id:
            raise ValueError("A primeira OS deve ser a OS de origem")

        return self

class ServicePriority(str, Enum):
    BAIXA = "Baixa"
    MEDIA = "Média"
    ALTA = "Alta"
    URGENTE = "Urgente"

class SchedulingRequestCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pending_item_id: str
    justification: str
    suggested_priority: ServicePriority = ServicePriority.MEDIA


class ServiceAuthorizationStatus(str, Enum):
    PENDENTE = "Pendente"
    AUTORIZADO = "Autorizado"
    NEGADO = "Não autorizado"

class ServiceAuthorizationDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: ServiceAuthorizationStatus
    justification: str = Field(min_length=1)

    @field_validator("justification")
    @classmethod
    def validar_justificativa(cls, value: str) -> str:
        value = value.strip()

        if not value:
            raise ValueError("A justificativa é obrigatória")

        return value

class ServiceExecutionRegister(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pending_items: list[MaintenancePendingItemCreate] = Field(default_factory=list)
    mechanic_name: str = Field(min_length=1)
    execution_notes: str = Field(min_length=1)

    @field_validator("pending_items")
    @classmethod
    def validar_pendencias_unicas(
        cls, value: list[MaintenancePendingItemCreate]
    ) -> list[MaintenancePendingItemCreate]:
        ids = [item.service_item_id for item in value]
        if len(ids) != len(set(ids)):
            raise ValueError("Um serviço não pode aparecer duas vezes nas pendências")
        return value

    @field_validator("mechanic_name", "execution_notes")
    @classmethod
    def validar_texto(cls, value: str) -> str:
        value = value.strip()

        if not value:
            raise ValueError("O campo não pode estar vazio")

        return value


class ServiceExecutionStatus(str, Enum):
    NAO_INICIADO = "Não iniciado"
    EM_EXECUCAO = "Em execução"
    AGUARDANDO_VALIDACAO = "Aguardando validação"
    CONCLUIDO = "Concluído"
    ADIADO = "Adiado"
    NAO_EXECUTADO = "Não executado"

class ServiceValidationStatus(str, Enum):
    PENDENTE = "Pendente"
    APROVADO = "Aprovado"
    DEVOLVIDO = "Devolvido"

class ServiceValidationDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: ServiceValidationStatus
    justification: str = Field(min_length=1)

    @field_validator("justification")
    @classmethod
    def validar_justificativa(cls, value: str) -> str:
        value = value.strip()

        if not value:
            raise ValueError("A justificativa é obrigatória")

        return value

class UserApprove(BaseModel):
    approved: bool
    role: Optional[str] = None

class ChangePasswordInput(BaseModel):
    current_password: str
    new_password: str

class ChangeProfileInput(BaseModel):
    name: Optional[str] = None
    current_password: str
    new_password: Optional[str] = None

class ForgotPasswordInput(BaseModel):
    matricula: str
    reason: Optional[str] = ""

class ResetPasswordInput(BaseModel):
    new_password: str

class CompanyCreate(BaseModel):
    name: str
    document: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    
class CompanyUserCreate(BaseModel):
    matricula: str
    name: str
    password: str
    role: str = "supervisor"

class EmployeeCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    matricula: str = Field(min_length=1)
    name: str = Field(min_length=1)
    role: str

    @field_validator("matricula", "name")
    @classmethod
    def validar_texto(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("O campo não pode estar vazio")
        return value

    @field_validator("role")
    @classmethod
    def validar_perfil(cls, value: str) -> str:
        if value not in ("motorista", "oficina"):
            raise ValueError(
                "O perfil deve ser motorista ou oficina"
            )
        return value

class FirstPasswordChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    current_password: str = Field(min_length=1)
    new_password: str = Field(min_length=12, max_length=128)

    @field_validator("new_password")
    @classmethod
    def validar_nova_senha(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("A nova senha não pode estar vazia")
        return value
