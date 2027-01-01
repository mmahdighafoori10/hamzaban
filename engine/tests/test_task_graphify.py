"""No dependency on a real Graphify installation or a personal home."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import task_graphify as tg  # noqa: E402


class TaskGraphifyTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.python = self.home / ".codex/skills/graphify/.venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        env = mock.patch.dict(os.environ, {"SUITE_USER_HOME": tmp.name, "HAMZABAN_GRAPHIFY_PYTHON": ""})
        env.start()
        self.addCleanup(env.stop)
        self.graph = {
            "nodes": [{"id": "private-task", "kind": "task", "title": "private-title"},
                      {"id": "chat", "kind": "chat"}, {"id": "topic", "kind": "topic"},
                      {"id": "isolated", "kind": "task"}],
            "links": [{"source": "private-task", "target": "chat", "relation": "reports"},
                      {"source": "topic", "target": "chat", "relation": "contains"}],
        }
        self.expected = {"backend": "builtin", "component_sizes": {"private-task": 3, "isolated": 1}}

    def test_activation_and_opt_out(self):
        initial = tg.backend_key()
        self.assertEqual(tg.enrich(self.graph), self.expected)
        self.python.parent.mkdir(parents=True)
        self.python.touch()
        self.assertNotEqual(initial, tg.backend_key())
        self.assertNotIn(str(self.home), tg.backend_key())
        with mock.patch.object(subprocess, "run") as run:
            for value in ("off", "python", "../python", "//server/share/python.exe"):
                os.environ["HAMZABAN_GRAPHIFY_PYTHON"] = value
                self.assertEqual(initial, tg.backend_key())
                self.assertEqual(tg.enrich(self.graph), self.expected)
            run.assert_not_called()

    def test_only_positions_and_fixed_relations_pass_to_child(self):
        os.environ["HAMZABAN_GRAPHIFY_PYTHON"] = str(self.home / self.python.name)
        Path(os.environ["HAMZABAN_GRAPHIFY_PYTHON"]).touch()
        self.graph["links"].append(dict(source="chat", target="isolated", relation="untrusted"))
        with mock.patch.object(subprocess, "run", return_value=mock.Mock(stdout=b"[3,3,3,1]")) as run:
            self.assertEqual(tg.enrich(self.graph), dict(self.expected, backend="graphify"))
            args, opts = run.call_args
            self.assertEqual(args[0][0], os.environ["HAMZABAN_GRAPHIFY_PYTHON"])
            self.assertIn("-I", args[0])
            self.assertFalse(opts["shell"])
            self.assertEqual(json.loads(opts["input"]), [4, [[0, 1, "reports"], [2, 1, "contains"]]])
            self.assertNotIn("private", str(run.call_args))

    def test_failed_and_oversized_builds_fall_back(self):
        self.python.parent.mkdir(parents=True)
        self.python.touch()
        with mock.patch.object(subprocess, "run") as run:
            run.side_effect = [subprocess.TimeoutExpired("python", 8), OSError(),
                               mock.Mock(stdout=b"bad"), mock.Mock(stdout=b"[true,1,1,1]"),
                               mock.Mock(stdout=b" " * 100 + b"[1,1,1,1]")]
            for _ in range(5):
                self.assertEqual(tg.enrich(self.graph), self.expected)
            run.reset_mock()
            with mock.patch.object(tg, "_MAX_NODES", 3):
                self.assertEqual(tg.enrich(self.graph), self.expected)
            with mock.patch.object(tg, "_MAX_LINKS", 1):
                self.assertEqual(tg.enrich(self.graph), self.expected)
            run.assert_not_called()
