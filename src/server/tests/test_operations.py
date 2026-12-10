"""Device claims are exclusive and persistent; monitoring never invents successful work."""
from concurrent.futures import ThreadPoolExecutor

import pytest

from daylex_server.operations.operations import DeviceDenied, OperationsStore


def test_first_device_wins_atomically_and_survives_restart(tmp_path):
    path = tmp_path / "ops.sqlite"
    stores = [OperationsStore(path), OperationsStore(path)]
    def claim(i):
        try:
            stores[i].authorize("key", "Rossi", str(i) * 43, required=True)
            return True
        except DeviceDenied:
            return False
    with ThreadPoolExecutor(2) as pool:
        outcomes = list(pool.map(claim, range(2)))
    assert sum(outcomes) == 1
    winner = outcomes.index(True)
    restarted = OperationsStore(path)
    restarted.authorize("key", "Rossi", str(winner) * 43, required=True)
    with pytest.raises(DeviceDenied):
        restarted.authorize("key", "Rossi", str(1 - winner) * 43, required=True)
    restarted.manage("key", "reset_device")
    restarted.authorize("key", "Rossi", str(1 - winner) * 43, required=True)


def test_no_missing_device_or_revoked_key_and_no_raw_secret(tmp_path):
    store = OperationsStore(tmp_path / "ops.sqlite")
    with pytest.raises(DeviceDenied):
        store.authorize("key", "Rossi", "", required=True)
    store.authorize("key", "Rossi", "x" * 43, required=True)
    store.manage("key", "revoke")
    with pytest.raises(DeviceDenied):
        store.authorize("key", "Rossi", "x" * 43, required=True)
    assert "x" * 43 not in str(store.snapshot())


def test_metrics_include_complete_duration_and_filter_content(tmp_path):
    clock = [1000.0]
    store = OperationsStore(tmp_path / "ops.sqlite", clock=lambda: clock[0])
    store.authorize("key", "Rossi", "x" * 43, required=True)
    first = store.begin("key", "Rossi", "chat", "POST", "/v1/agent/runs")
    store.prompt(first, "testo inviato", capture=False)
    store.finish(first, 200, 12.5, "done")
    second = store.begin("key", "Rossi", "review", "POST", "/v1/documents/review")
    store.finish(second, 503, 7.5, "error")
    result = store.snapshot()
    assert result["metrics"]["requests"] == 2
    assert result["metrics"]["meanSeconds"] == 10
    assert result["metrics"]["p95Seconds"] == 12.5
    assert result["metrics"]["errors"] == 1
    assert all(row["prompt"] is None for row in result["requests"])
    assert store.snapshot(holder="Bianchi")["metrics"]["requests"] == 0
    clock[0] += 100
    assert store.snapshot()["users"][0]["online"] is False
    store.purge(days=1, now=100000)
    assert store.snapshot()["metrics"]["requests"] == 0


def test_maintenance_is_persistent(tmp_path):
    path = tmp_path / "ops.sqlite"
    store = OperationsStore(path)
    store.maintenance(True, "Aggiornamento programmato")
    assert OperationsStore(path).status()["maintenance"] is True


def test_a_deleted_account_leaves_the_exemptions_and_the_list_can_be_saved_again(tmp_path):
    """10-12: an exempt account deleted and a new one created in its place; the deleted holder stayed exempt, so every
    save of the list that added the new one was refused and the new account stayed in maintenance."""
    store = OperationsStore(tmp_path / "ops.sqlite")
    old, kept, new = (store.create_account(name, "Prova", "", "")["id"] for name in ("Vecchio", "Resta", "Nuovo"))
    store.maintenance(True, "Rientro alle 18", [old, kept])
    store.account_action(old, "delete")
    control = store.control()
    assert control["exempt"] == [kept] and control["maintenance"] is True and control["message"] == "Rientro alle 18"
    store.maintenance(True, "Rientro alle 18", [*control["exempt"], new])
    assert store.status(new)["maintenance"] is False and store.status(old)["maintenance"] is True
    with pytest.raises(KeyError):
        store.maintenance(True, "", [old])
