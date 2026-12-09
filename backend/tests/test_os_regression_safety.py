"""Regression checks for OS vehicle association and bounded searches.

These tests parse source code only; they do not connect to MongoDB.
"""
import ast
from pathlib import Path


SOURCE = Path(__file__).resolve().parents[1] / "routes" / "service_orders.py"


def _function(name):
    tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
    return next(node for node in ast.walk(tree) if isinstance(node, ast.AsyncFunctionDef) and node.name == name)


def test_resubmit_updates_vehicle_id_together_with_plate():
    function = _function("resubmit_os")
    source = ast.unparse(function)
    assert "'vehicle_id': vehicle['id']" in source
    assert "'vehicle_plate': plate" in source


def test_driver_and_search_use_literal_regex():
    source = ast.unparse(_function("list_os"))
    assert "re.escape(driver)" in source
    assert "re.escape(search)" in source
    assert "len(driver) > 100" in source
    assert "len(search) > 100" in source


def test_list_os_limits_result_size():
    source = ast.unparse(_function("list_os"))
    assert ".to_list(200)" in source
