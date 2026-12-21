"""Engineering fixtures only; no market or investment evidence."""
import importlib.util
from pathlib import Path
import tempfile
import unittest

spec = importlib.util.spec_from_file_location("runtime", Path(__file__).parents[1] / "scripts/research_runtime/run.py")
runtime = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runtime)


class RuntimeTests(unittest.TestCase):
    def test_content_change_without_size_change_requires_new_attempt(self):
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "input"
            file.write_bytes(b"one")
            first, missing = runtime.fingerprint([file], "revision")
            self.assertEqual(missing, [])
            file.write_bytes(b"two")
            second, _ = runtime.fingerprint([file], "revision")
            self.assertNotEqual(first, second)

    def test_missing_is_recorded_then_changes_when_supplied(self):
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "missing.parquet"
            first, missing = runtime.fingerprint([file], "revision")
            self.assertEqual(missing, [str(file)])
            file.write_bytes(b"")
            second, missing = runtime.fingerprint([file], "revision")
            self.assertNotEqual(first, second)
            self.assertEqual(missing, [])

    def test_atomic_state_is_valid_json(self):
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "state.json"
            runtime.write(file, {"status": "BLOCKED"})
            self.assertEqual(runtime.json.loads(file.read_text())["status"], "BLOCKED")
            self.assertFalse(file.with_suffix(".tmp").exists())


if __name__ == "__main__":
    unittest.main()
