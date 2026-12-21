"""Filesystem and scheduling fixtures only. No security or investment observations."""
import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("worker", Path(__file__).parents[1] / "scripts/research_runtime/worker.py")
w = importlib.util.module_from_spec(spec)
spec.loader.exec_module(w)


class TestWorker(unittest.TestCase):
    def setUp(self):
        space = tempfile.TemporaryDirectory()
        self.addCleanup(space.cleanup)
        self.root = Path(space.name)
        self.plan = {"a": ((),"worker.py"), "b": (("a",),"worker.py"), "c": ((),"worker.py")}
        overrides = patch.multiple(w, PLAN=self.plan, STATE=self.root, DATA=self.root,
            check_revision=lambda **kwargs: "head", source_key=lambda:"capture")
        overrides.start()
        self.addCleanup(overrides.stop)
        quota = patch.object(w.shutil,"disk_usage",return_value=w.shutil._ntuple_diskusage(2**40,0,2**40))
        quota.start()
        self.addCleanup(quota.stop)

    def test_shared_lock(self):
        with w.writer(self.root):
            with self.assertRaises(BlockingIOError), w.writer(self.root):
                self.fail("two writers")

    @staticmethod
    def fixture(name, tmp, lock):
        w.save(tmp/"result.json", {"task":name})

    def test_immediate_chain_then_no_replay(self):
        with patch.object(w,"launch",side_effect=self.fixture):
            self.assertEqual(w.drain(None)["ran"], ["a","b","c"])
            self.assertEqual(w.drain(None)["ran"], [])
            w.save(self.root/"a/result.json", {"task":"z"})
            result = w.drain(None)
            self.assertEqual(set(result["blocked"]), {"a","b"})
            self.assertEqual(result["ran"], [])

    def test_failure_does_not_stop_independent_task(self):
        def fail(name,tmp,lock):
            if name == "a":
                raise ValueError("input error")
            self.fixture(name,tmp,lock)
        with patch.object(w,"launch",side_effect=fail):
            self.assertEqual(w.drain(None)["ran"], ["a","c"])
            self.assertEqual(w.drain(None)["blocked"], {"a":"backoff","b":"dependency"})
            with patch.object(w.time, "time", return_value=w.time.time()+3601):
                self.assertEqual(w.drain(None)["ran"], ["a"])
                self.assertEqual(w.drain(None)["blocked"]["a"], "blocked")

    def test_interrupted_publication_is_completed_without_recalculation(self):
        tmp = self.root/".a-work"
        tmp.mkdir()
        self.fixture("a",tmp,None)
        w.record({}, "a", status="PREPARED", key=w.key_for("a","capture",{}),
                 temp=tmp.name, receipt=w.outputs(tmp))
        with patch.object(w,"launch",side_effect=self.fixture):
            self.assertEqual(w.drain(None)["ran"], ["b","c"])
        self.assertTrue((self.root/"a/result.json").exists())

    def test_interrupted_attempts_are_bounded(self):
        old = dict(status="RUNNING", key="id", attempt=1)
        self.assertEqual(w.decide(old,"id",self.root/"a",0),"run")
        old["attempt"] = 2
        self.assertEqual(w.decide(old,"id",self.root/"a",0),"blocked")
        self.assertEqual(w.decide(old,"changed",self.root/"a",0),"run")

    def test_discovery_continues_during_the_same_drain(self):
        def capture(name,tmp,lock):
            if name == "withheld":
                w.save(tmp/"result.json", {"quarters":["2015-03-31","2015-06-30"]})
            else:
                self.fixture(name,tmp,lock)
        with patch.object(w,"PLAN",{"withheld":((),"worker.py")}), patch.object(w,"launch",side_effect=capture):
            self.assertEqual(w.drain(None)["ran"], ["withheld","comparison_2015-03-31",
                                                   "comparison_2015-06-30","external_summary"])
            self.assertEqual(w.drain(None)["ran"], [])

    def test_unsafe_or_repeated_periods_do_not_become_tasks(self):
        folder = self.root/"withheld"
        folder.mkdir()
        for quarters in [["../bad"],["2022-03-31"],["2019-06-30"]*2,[]]:
            w.save(folder/"result.json", {"quarters":quarters})
            with self.assertRaises(ValueError):
                w.discover(self.root)

    def test_no_space(self):
        with patch.object(w.shutil,"disk_usage",return_value=w.shutil._ntuple_diskusage(1,1,0)):
            self.assertEqual(w.drain(None)["ran"], [])

    def test_fetch_backoff(self):
        with patch.object(w,"check_revision",side_effect=OSError("offline")) as call:
            for _ in range(2):
                self.assertEqual(w.drain(None)["status"], "BLOCKED")
            self.assertEqual(call.call_count, 1)

    def test_realized_groups_then_summary_and_next_task(self):
        self.plan.clear()
        self.plan.update(pool=((),"worker.py"),next_step=(("pool_links",),"worker.py"))
        def complete(name,tmp,lock):
            w.save(tmp/"result.json", {"batches":[0,2,27]} if name=="pool" else {"job":name})
        with patch.object(w,"launch",side_effect=complete),patch.object(w,"development",return_value=["review"]):
            result = w.drain(None)
            self.assertEqual(result["ran"],["pool","pool_group_00","pool_group_02","pool_group_27",
                                            "pool_links","next_step"])
            self.assertEqual(result["status"],"DEVELOPMENT_READY")
            self.assertEqual(result["next_work"],["review"])
            self.assertEqual(w.drain(None)["ran"],[])

    def test_group_numbers_are_unique_bounded_and_sorted(self):
        folder = self.root/"pool"
        folder.mkdir()
        for groups in [[1,1],[1,0],[True],[28],[-1],["../"],[],None]:
            w.save(folder/"result.json", {"batches":groups})
            with self.assertRaises(ValueError):
                w.pool_jobs(self.root)

    def test_manager_tiers_use_disjoint_receipts_and_resume(self):
        self.plan.clear()
        self.plan.update(tier1=((),"worker.py"),tier2=(("tier1_links",),"worker.py"))
        def finish(name,tmp,lock):
            w.save(tmp/"result.json",{"batches":[0,1]} if name in w.TIERS else {"name":name})
        with patch.object(w,"launch",side_effect=finish):
            expected = [tier+suffix for tier in w.TIERS for suffix in ("","_group_00","_group_01","_links")]
            self.assertEqual(w.drain(None)["ran"],expected)
            self.assertEqual(w.drain(None)["ran"],[])
        with self.assertRaises(ValueError):
            w.pool_jobs(self.root,"../bad")

    def test_brief_distinguishes_current_job_from_last_pass(self):
        w.save(self.root/"last.json",dict(status="DEVELOPMENT_READY"))
        w.save(self.root/"ledger.json",dict(a=dict(status="DONE"),b=dict(status="RUNNING")))
        result = w.brief()
        self.assertEqual(result["completed"],1)
        self.assertEqual(result["pending"],1)
        self.assertEqual(result["running"],["b"])
        self.assertEqual(result["last_pass"],"DEVELOPMENT_READY")

    def test_noop_probe_does_not_change_last_completed_time(self):
        w.save(self.root/"last.json",dict(status="DEVELOPMENT_READY",time=321,ran=[]))
        w.save(self.root/"ledger.json",dict(a=dict(status="DONE",time=123)))
        result = w.brief()
        self.assertEqual(result["last_check_unix"],321)
        self.assertEqual(result["last_completion_unix"],123)
        self.assertEqual(result["running"],[])
