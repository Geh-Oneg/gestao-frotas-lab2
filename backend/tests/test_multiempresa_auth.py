"""Multi-company login tests: mocks only, never access MongoDB."""
import os
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from dotenv import load_dotenv
load_dotenv()
os.environ.setdefault("MONGODB_URI", "mongodb://localhost:27017")
import pytest
from fastapi import HTTPException
import routes.auth as auth

@pytest.fixture
def anyio_backend():
    return "asyncio"

@pytest.fixture
def env(monkeypatch):
    def cursor(rows):
        c = MagicMock()
        c.to_list = AsyncMock(return_value=rows)
        return c
    users = [
        {"id":"A","matricula":"001","password_hash":"hashA","company_id":"C1","role":"motorista","approved":True},
        {"id":"B","matricula":"001","password_hash":"hashB","company_id":"C2","role":"motorista","approved":True},
    ]
    db = SimpleNamespace(
        users=SimpleNamespace(find=MagicMock(return_value=cursor(users)),find_one=AsyncMock(return_value=users[0])),
        companies=SimpleNamespace(find=MagicMock(return_value=cursor([{"id":"C1","name":"Alfa"},{"id":"C2","name":"Beta"}]))),
        password_resets=SimpleNamespace(find_one=AsyncMock(return_value=None),insert_one=AsyncMock()),
    )
    monkeypatch.setattr(auth,"db",db)
    monkeypatch.setattr(auth,"verify_password",lambda password,hashed: password==hashed)
    monkeypatch.setattr(auth,"create_access_token",lambda *args:"access")
    monkeypatch.setattr(auth,"create_company_selection_token",lambda ids:"selection")
    monkeypatch.setattr(auth,"read_company_selection_token",lambda token:["A","B"])
    return db,users,cursor

@pytest.mark.anyio
async def test_login_uma_conta_identifica_empresa(env):
    from models import LoginInput
    result=await auth.login(LoginInput(matricula="001",password="hashA"))
    assert result["user"]["company_id"]=="C1"
    assert result["token"]=="access"

@pytest.mark.anyio
async def test_login_senha_errada_nao_revela_empresas(env):
    from models import LoginInput
    with pytest.raises(HTTPException) as e:
        await auth.login(LoginInput(matricula="001",password="wrong"))
    assert e.value.status_code==401
    env[0].companies.find.assert_not_called()

@pytest.mark.anyio
async def test_login_duas_contas_mesma_senha_requer_selecao(env):
    from models import LoginInput
    env[1][1]["password_hash"]="hashA"
    result=await auth.login(LoginInput(matricula="001",password="hashA"))
    assert result["requires_company_selection"] is True
    assert {u["company_name"] for u in result["accounts"]}=={"Alfa","Beta"}
    assert "token" not in result

@pytest.mark.anyio
async def test_selecao_recusa_conta_nao_autorizada(env):
    from models import CompanyLoginSelection
    with pytest.raises(HTTPException) as e:
        await auth.select_company(CompanyLoginSelection(selection_token="selection",user_id="X"))
    assert e.value.status_code==403

@pytest.mark.anyio
async def test_selecao_autorizada_emite_token(env):
    from models import CompanyLoginSelection
    result=await auth.select_company(CompanyLoginSelection(selection_token="selection",user_id="A"))
    assert result["token"]=="access"

@pytest.mark.anyio
async def test_recuperacao_matricula_ambigua_nao_cria_pedido(env):
    from models import ForgotPasswordInput
    await auth.forgot_password(ForgotPasswordInput(matricula="001"))
    env[0].password_resets.insert_one.assert_not_awaited()
