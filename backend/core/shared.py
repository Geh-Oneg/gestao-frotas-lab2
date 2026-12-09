import os
import uuid
import logging
import bcrypt
import jwt
from datetime import datetime, timezone, timedelta
from fastapi import Depends, HTTPException, Request
from motor.motor_asyncio import AsyncIOMotorClient
from core.config import get_mongodb_uri, get_database_name, get_jwt_secret

logger = logging.getLogger(__name__)
JWT_ALGORITHM = "HS256"
JWT_EXPIRE_HOURS = 24
VALID_STATUSES = [
    "Pendente",
    "Em Análise",
    "Em Manutenção",
    "Aguardando validação",
    "Concluída",
    "Rejeitada"
]
VALID_ROLES = ["motorista", "supervisor"]
client = AsyncIOMotorClient(get_mongodb_uri())
db = client[get_database_name()]

def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(plain: str, hashed: str) -> bool:
    return bcrypt.checkpw(plain.encode("utf-8"), hashed.encode("utf-8"))


def jwt_secret() -> str:
    return get_jwt_secret()


def create_access_token(user_id: str, matricula: str, role: str) -> str:
    payload = {
        "sub": user_id,
        "matricula": matricula,
        "role": role,
        "exp": datetime.now(timezone.utc) + timedelta(hours=JWT_EXPIRE_HOURS),
    }
    return jwt.encode(payload, jwt_secret(), algorithm=JWT_ALGORITHM)


async def get_current_user(request: Request) -> dict:
    auth_header = request.headers.get("Authorization", "")

    if not auth_header.startswith("Bearer "):
        raise HTTPException(
            status_code=401,
            detail="Não autenticado"
        )

    token = auth_header[7:]

    try:
        payload = jwt.decode(
            token,
            jwt_secret(),
            algorithms=[JWT_ALGORITHM]
        )
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Token expirado")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Token inválido")

    if payload.get("purpose") not in (None, "access"):
        raise HTTPException(
            status_code=401,
            detail="Tipo de token inválido"
        )

    user_id = payload.get("sub")

    if not isinstance(user_id, str) or not user_id.strip():
        raise HTTPException(
            status_code=401,
            detail="Token inválido"
        )

    user = await db.users.find_one(
        {"id": user_id},
        {"_id": 0, "password_hash": 0}
    )   

    if not user:
        raise HTTPException(
            status_code=401,
            detail="Usuário não encontrado"
        )

    if not user.get("approved", False):
        raise HTTPException(
            status_code=403,
            detail="Usuário aguardando aprovação do supervisor"
        )

    return user


async def require_password_changed(
    user: dict = Depends(get_current_user)
) -> dict:
    if user.get("must_change_password", False):
        raise HTTPException(
            status_code=403,
            detail="É necessário alterar a senha temporária"
        )

    return user


async def require_supervisor(
    user: dict = Depends(get_current_user)
) -> dict:
    if user.get("role") not in ("supervisor", "platform_admin"):
        raise HTTPException(
            status_code=403,
            detail="Acesso restrito à supervisão"
        )
    return user

async def require_platform_admin(
    user: dict = Depends(get_current_user)
) -> dict:
    if user.get("role") != "platform_admin":
        raise HTTPException(
            status_code=403,
            detail="Acesso restrito ao administrador da plataforma"
        )
    return user


async def seed_admin():
    matricula = os.environ["ADMIN_MATRICULA"]
    password = os.environ["ADMIN_PASSWORD"]
    name = os.environ["ADMIN_NAME"]
    existing = await db.users.find_one({"matricula": matricula})
    if existing is None:
        await db.users.insert_one({
            "id": str(uuid.uuid4()),
            "matricula": matricula,
            "name": name,
            "password_hash": hash_password(password),
            "role": "supervisor",
            "approved": True,
            "created_at": datetime.now(timezone.utc).isoformat(),
        })
        logger.info(f"Admin seeded: {matricula}")


async def generate_os_number() -> str:
    from pymongo import ReturnDocument
    from pymongo.errors import DuplicateKeyError

    year = datetime.now(timezone.utc).year
    prefix = f"OS-{year}-"

    last_order = await db.service_orders.find_one(
        {"os_number": {"$regex": f"^{prefix}[0-9]+$"}},
        sort=[("os_number", -1)]
    )

    last_number = 0
    if last_order:
        last_number = int(last_order["os_number"].split("-")[-1])

    try:
        await db.counters.update_one(
            {"_id": f"service_orders_{year}"},
            {"$max": {"seq": last_number}},
            upsert=True
        )
    except DuplicateKeyError:
        pass

    counter = await db.counters.find_one_and_update(
        {"_id": f"service_orders_{year}"},
        {"$inc": {"seq": 1}},
        return_document=ReturnDocument.AFTER
    )

    return f"{prefix}{counter['seq']:04d}"


def clean_user(u: dict) -> dict:
    u.pop("_id", None)
    u.pop("password_hash", None)
    return u



def create_company_selection_token(user_ids: list[str]) -> str:
    """Short-lived, signed selection; contains only authenticated user IDs."""
    return jwt.encode({
        "purpose": "company_selection",
        "user_ids": user_ids,
        "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
    }, jwt_secret(), algorithm=JWT_ALGORITHM)


def read_company_selection_token(token: str) -> list[str]:
    try:
        payload = jwt.decode(token, jwt_secret(), algorithms=[JWT_ALGORITHM])
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Seleção expirada ou inválida")
    ids = payload.get("user_ids")
    if payload.get("purpose") != "company_selection" or not isinstance(ids, list) or not ids or len(ids) > 20 or any(not isinstance(i, str) for i in ids):
        raise HTTPException(status_code=401, detail="Seleção inválida")
    return ids
