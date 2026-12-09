from core.config import get_jwt_secret

JWT_ALGORITHM = "HS256"
JWT_EXPIRE_HOURS = 24


def jwt_secret() -> str:
    return get_jwt_secret()
