"""2.2.1: the fixes from Gemini's audit of the server (December 2026).
All data here is synthetic."""

import json

import pytest
import olca_schema as o

from conftest import Harness, make_server
from b280_olca_mcp import python_exec
from b280_olca_mcp.checked_client import CheckedClient, WriteRefused
from shortcut_cases import CALC, SYSTEM, widget
from olcabasic.engine.entities import OWN_TAG


@pytest.fixture
def harness(client, monkeypatch, tmp_path):
    monkeypatch.setenv("OLCA_MCP_ALLOW_PYTHON", "1")
    monkeypatch.setenv("OLCA_MCP_PYTHON_LOG", str(tmp_path / "log.jsonl"))
    return Harness(make_server(client))


def run(harness, code, why="no command for this"):
    return harness.call("python_exec", {"code": code, "why_not_basic": why})


def built(harness):
    r = harness.call("olcabasic_run", {"code": widget() + SYSTEM})
    assert r["ok"], r


# ── a system changed from Python is checked again ────────────

def test_a_system_changed_from_python_needs_validate(harness, client):
    built(harness)
    assert harness.call("olcabasic_run", {"code": CALC})["ok"]
    system = client.by_name(o.ProductSystem, "Widget")[0]
    r = run(harness, f"s = client.get(o.ProductSystem, '{system.id}')\n"
                     "s.target_amount = 2\nclient.put(s)")
    assert r["ok"], r
    assert ("Widget", "") in harness.server.session.runtime.revalidate
    r = harness.call("olcabasic_run", {"code": CALC})
    assert not r["ok"] and "VALIDATE" in r["errors"][0]["message"] \
        + r["errors"][0]["hint"]


# ── the write checks ─────────────────────────────────────────

def test_a_raw_write_without_a_type_is_refused(harness, client):
    r = run(harness, "client.rpc_call('data/delete', {'@id': 'x'})")
    assert not r["ok"] and "needs the object's @type" in r["error"]
    r = run(harness, "client.rpc_call('data/put', {'@type': 'Nothing', "
                     "'@id': 'x', 'category': '00: Test'})")
    assert not r["ok"] and "needs the object's @type" in r["error"]


def test_a_write_whose_target_cannot_be_read_is_refused(client):
    class Failing:
        def get(self, cls, uid):
            raise RuntimeError("IPC timed out")

        def rpc_call(self, method, params=None):
            raise AssertionError("must not be reached")
    checked = CheckedClient(Failing())
    with pytest.raises(WriteRefused, match="could not be read"):
        checked.rpc_call("data/delete", {"@type": "Process", "@id": "p1"})


def test_folders_are_left_to_olcabasic(harness):
    r = run(harness, "client.rpc_call('data/delete', "
                     "{'@type': 'Category', '@id': 'c1'})")
    assert not r["ok"] and "DELETE FOLDER" in r["error"]


def test_a_second_global_parameter_of_a_name_is_refused(harness, client):
    client.put(o.Parameter(id="p1", name="grid_share", value=0.4,
                           parameter_scope=o.ParameterScope.GLOBAL_SCOPE,
                           is_input_parameter=True))
    r = run(harness, "client.put(o.Parameter(id='p2', name='GRID_SHARE', "
                     "value=9, category='00: Test', "
                     "parameter_scope=o.ParameterScope.GLOBAL_SCOPE, "
                     "is_input_parameter=True))")
    assert not r["ok"] and "there is one of that name already" in r["error"]
    assert "p2" not in client.store.get("Parameter", {})


def test_an_elementary_flow_from_python_carries_the_tag(harness, client):
    r = run(harness, "client.put(o.Flow(id='f1', name='Odd gas', "
                     "category='00: Test', "
                     "flow_type=o.FlowType.ELEMENTARY_FLOW))")
    assert r["ok"], r
    assert OWN_TAG in client.store["Flow"]["f1"].tags


def test_client_url_is_not_open(harness):
    r = run(harness, "client.url")
    assert not r["ok"] and "client.url is not open" in r["error"]


def test_model_folders_are_read_as_olcabasic_reads_them(harness, client):
    r = run(harness, "client.put(o.Actor(id='a2', name='Tight', "
                     "category='00:Tight'))")
    assert r["ok"], r


# ── python_exec ──────────────────────────────────────────────

def test_python_exec_without_openlca_says_so(monkeypatch):
    monkeypatch.setenv("OLCA_MCP_ALLOW_PYTHON", "1")
    from olcabasic import Session
    from b280_olca_mcp.server import OpenLCAMCPServer
    server = OpenLCAMCPServer(Session(port=1))
    server.setup_handlers()
    r = Harness(server).call("python_exec", {"code": "1",
                                             "why_not_basic": "test"})
    assert not r["ok"] and "Not connected to openLCA" in r["error"]


def test_the_port_in_use_is_an_address_too():
    assert python_exec.going_round("print('x:8099')", 8099)
    assert python_exec.going_round("print('x:8099')", 8080) is None


def test_python_exec_is_in_the_session_trace(harness):
    written = []

    class Tracer:
        def write(self, event, **fields):
            written.append((event, fields))
    harness.server.session.tracer = Tracer()
    run(harness, "client.put(o.Actor(name='Loose'))")
    run(harness, "import socket")
    calls = [f for e, f in written if e == "python_exec"]
    assert len(calls) == 2
    assert not calls[0]["ok"] and "WriteRefused" in calls[0]["error"]
    assert "imports socket" in calls[1]["refused"]


# ── server ───────────────────────────────────────────────────

def test_a_long_table_is_cut_in_the_reply_only(harness, monkeypatch):
    from olcabasic.session import RunResult
    table = {"rows": [[i, "x" * 500] for i in range(200)]}
    session = harness.server.session
    monkeypatch.setattr(session, "run", lambda *a, **k: RunResult(
        ok=True, text="", data=[{"call": "q", "result": table}],
        errors=[], warnings=[]))
    reply = harness.call("olcabasic_run", {"code": "PRINT 1"})
    assert len(table["rows"]) == 200
    assert len(reply["data"][0]["result"]["rows"]) == 50


def test_database_info_is_read_under_the_lock(harness):
    text = harness.read_resource("lca://database/info")
    assert "processes" in text
