"""Exercise the writer protocol only in disposable state and lock directories."""
import fcntl
import json
from types import SimpleNamespace

import pytest

from maintenance import kernel_queue as q


@pytest.fixture
def run(tmp_path, monkeypatch):
    monkeypatch.setattr(q.shutil, "disk_usage", lambda p: SimpleNamespace(free=q.MIN_FREE))
    plan = tmp_path / "plan.json"
    plan.write_text(json.dumps([dict(id=name, priority=i, status="READY", requires=deps)
                                for i, (name, deps) in enumerate([("a", []), ("b", []), ("c", ["a"])])]))
    return lambda *args: q.run(tmp_path, tmp_path, *args, plan=plan)


def test_legacy_lease_lock_and_recovery(run, tmp_path, monkeypatch):
    monkeypatch.setattr(q.time, "time", lambda: 100)
    q.save(tmp_path / "lease.json", dict(until=105, owner="prior"))
    with pytest.raises(ValueError):
        run("claim")
    with (tmp_path / "research-runtime.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        with pytest.raises(BlockingIOError):
            run("claim")
    monkeypatch.setattr(q.time, "time", lambda: 106)
    token = run("claim")["owner"]
    assert run("brief")["busy"]
    assert run("renew", token)["until"] == 3706
    with pytest.raises(ValueError):
        run("release", "prior")
    run("checkpoint", token, "a", "reproduce")
    monkeypatch.setattr(q.time, "time", lambda: 3707)
    with pytest.raises(ValueError):
        run("checkpoint", token, "a", "stale")
    assert run("brief")["next"]["checkpoint"]["evidence"] == "reproduce"
    run("release", run("claim")["owner"])
    assert not run("brief")["busy"]


def test_switch_backoff_and_new_evidence(run, monkeypatch):
    start = 1000
    monkeypatch.setattr(q.time, "time", lambda: start)
    token = run("claim")["owner"]
    assert run("brief")["ready"] == ["a", "b"]
    run("failed", token, "a", "network")
    assert run("brief")["ready"] == ["b"]
    start += 901
    assert run("brief")["next"]["id"] == "a"
    assert run("failed", token, "a", "network")["status"] == "BLOCKED"
    start += 1801
    assert run("brief")["ready"] == ["b"]
    with pytest.raises(ValueError):
        run("reopen", token, "a", "network")
    run("reopen", token, "a", "source came online")
    assert run("brief")["ready"] == ["a", "b"]


def test_disk_and_invalid_dependencies(run, monkeypatch):
    monkeypatch.setattr(q.shutil, "disk_usage", lambda p: SimpleNamespace(free=q.MIN_FREE - 1))
    with pytest.raises(ValueError):
        run("claim")
    with pytest.raises(ValueError):
        q.next_work([dict(id="a", requires=["a"])], {}, 0)
    with pytest.raises(ValueError):
        q.next_work([dict(id="a", status="VERIFIED", requires=[])], {}, 0)
    for row in q.read(q.PLAN):
        if row["status"] == "VERIFIED":
            assert (q.ROOT / row["evidence"]).is_file()
    q.next_work(q.read(q.PLAN), {}, 0)
