import jwt
import pytest

from datetime import datetime, timedelta, timezone
from fastapi import HTTPException
from starlette.requests import Request

from core.shared import get_current_user, jwt_secret


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.mark.anyio
@pytest.mark.parametrize(
    "claims",
    [
        {"purpose": "company_selection"},
        {"purpose": "company_selection", "sub": "USER-TESTE"},
        {},
        {"sub": ""},
        {"sub": "   "},
        {"sub": 123},
    ],
)
async def test_rejeita_token_inadequado(claims):
    payload = {
        **claims,
        "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
    }

    token = jwt.encode(
        payload,
        jwt_secret(),
        algorithm="HS256",
    )

    request = Request({
        "type": "http",
        "headers": [
            (b"authorization", f"Bearer {token}".encode())
        ],
    })

    with pytest.raises(HTTPException) as erro:
        await get_current_user(request)

    assert erro.value.status_code == 401