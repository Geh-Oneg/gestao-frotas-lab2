"""Regression tests for literal search and cumulative filters."""
import os
from types import SimpleNamespace
from unittest.mock import MagicMock, AsyncMock
from dotenv import load_dotenv
load_dotenv()
os.environ.setdefault("MONGODB_URI", "mongodb://localhost:27017")
import pytest
from fastapi import HTTPException
import routes.service_orders as route

@pytest.fixture
def anyio_backend():
    return "asyncio"

@pytest.fixture
def orders_db(monkeypatch):
    cursor = MagicMock()
    cursor.sort.return_value = cursor
    cursor.to_list = AsyncMock(return_value=[])
    orders = SimpleNamespace(find=MagicMock(return_value=cursor))
    monkeypatch.setattr(route, "db", SimpleNamespace(service_orders=orders))
    return orders

@pytest.mark.anyio
async def test_search_and_driver_are_literal_and_combined(orders_db):
    await route.list_os(user={"role":"supervisor", "company_id":"C1"}, driver="Jo.*", search="[abc]")
    query = orders_db.find.call_args.args[0]
    assert query["company_id"] == "C1"
    assert len(query["$and"]) == 2
    assert query["$and"][0]["$or"][0]["driver_name"]["$regex"] == r"Jo\.\*"
    assert query["$and"][1]["$or"][1]["description"]["$regex"] == r"\[abc\]"

@pytest.mark.anyio
async def test_driver_search_reject_long_values(orders_db):
    for field in ("driver", "search"):
        with pytest.raises(HTTPException) as error:
            await route.list_os(user={"role":"supervisor", "company_id":"C1"}, **{field:"x"*101})
        assert error.value.status_code == 422
    orders_db.find.assert_not_called()

@pytest.mark.anyio
async def test_driver_cannot_see_others(orders_db):
    await route.list_os(user={"role":"motorista", "company_id":"C1", "id":"U1"}, search="freio")
    query = orders_db.find.call_args.args[0]
    assert query["driver_id"] == "U1"
