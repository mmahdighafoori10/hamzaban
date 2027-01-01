"""Task dashboard UI using synthetic handoffs and no user registries."""
import html
import re
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import control_room as room


class TaskViewTests(unittest.TestCase):
    def setUp(self):
        self.graph = mock.Mock()
        self.graph.dashboard.return_value = {"tasks": [], "backend": "builtin", "total": 0}
        modules = mock.patch.dict(sys.modules, {"task_graph": self.graph})
        modules.start()
        self.addCleanup(modules.stop)

    def test_empty_and_unavailable_are_distinct(self):
        self.assertIn("هنوز کاری ثبت نشده", room.tasks_html())
        self.graph.dashboard.assert_called_once_with(room.suite.ENGINE.parent)
        self.graph.dashboard.side_effect = OSError("internal path")
        warning = room.tasks_html()
        self.assertIn("خواندن فهرست کارها ممکن نشد", warning)
        self.assertNotIn("internal path", warning)

    def test_history_search_and_safe_copy(self):
        attack = '">\u202e</script><img src=x>'
        newest = dict(agent="Grok", ref="GR-12345", summary="تحویل اخیر", updated="2026-10-20T09:30:00Z",
                      tasks=["گام بعد " + attack])
        older = dict(newest, agent="Antigravity", ref="AG-12345", summary="كتاب", updated="2026-10-18T09:30:00Z")
        pack = "TK-ABCDEF0123\n" + attack + r"\u003c"
        task = dict(id="TK-ABCDEF0123", title="کار " + attack, steps=[newest, older], count=2, copy=pack)
        self.graph.dashboard.return_value = dict(tasks=[task], backend="graphify", total=1)
        body = room.tasks_html()
        self.assertIn('data-copy="ادامه بده از TK-ABCDEF0123"', body)
        self.assertIn('data-copy="AG-12345"', body)
        self.assertLess(body.index("<strong>Grok"), body.index("<strong>Antigravity"))
        self.assertIn("کتاب", re.search(r'data-hay="([^"]*)"', body).group(1))
        self.assertNotIn("\u202e", body)
        self.assertNotIn("<img", body)
        self.assertNotIn("</script>", body)
        self.assertIn(pack.replace("\u202e", ""), [html.unescape(s) for s in re.findall('data-copy="([^"]*)"', body)])
        self.assertIn("Graphify", body)
