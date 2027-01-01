"""Offline task continuity tests. Only synthetic conversations and disposable Vaults."""
import json
import os
import re
from pathlib import Path
import sys
import unittest
from unittest import mock

SRC = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SRC))
sys.path.insert(0, str(SRC / "tests"))

import task_graph as graph
from hamzaban import closing, pack, render, adapters
from test_chats import EngineCopy, NOW, cc_user, cc_asst, cx_user, cx_agent


class TaskFlow(EngineCopy):
    def setUp(self):
        super().setUp()
        self.env["HAMZABAN_GRAPHIFY_PYTHON"] = "off"
        self.cc_file([cc_user("#طراحی کتاب آبی", 55), cc_asst("ORIGINAL طرح آماده است", 54),
                      cc_user("#بودجه نامرتبط", 50), cc_asst("OTHER_TOPIC", 49)])
        self.scan()
        self.root = graph.search(self.vault, "ORIGINAL")[0]
        self.tag = self.root["id"]

    def call(self, tool, **args):
        data = dict(jsonrpc="2.0", id=1, method="tools/call", params={"name": tool, "arguments": args})
        p = self.run_py("infinity_mcp.py", stdin=(json.dumps(data) + "\n").encode())
        self.assertEqual(p.returncode, 0, p.stderr)
        result = json.loads(p.stdout)["result"]
        return result["isError"], result["content"][0]["text"]

    def report(self, agent, text, key=None):
        base = self.vault / "20-Checkpoints"
        before = set(base.glob("session-hz-*/*.md"))
        block = (f"~~~hamzaban-close\nv: 1\nagent: {agent}\ntask: {key or self.tag}\ntopic: طراحی\n"
                 f"summary: {text}\ndecisions:\n- NOT_APPROVED\nfacts:\n- NOT_A_FACT\ntasks:\n- [ ] بررسی جلد\n~~~")
        p = self.run_py("hamzaban/cli.py", "ingest", "-", stdin=block.encode("utf-8"))
        self.assertEqual(p.returncode, 0, p.stderr)
        for note in set(base.glob("session-hz-*/*.md")) - before:
            # Keep synthetic chats and reports on the same clock on every CI runner.
            stamp = f"2026-11-05T13:00:{len(before):02d}Z"
            body = re.sub(r"(?m)^updated: .*$", "updated: " + stamp, note.read_text(encoding="utf-8"))
            note.write_text(body, encoding="utf-8")
            os.utime(note, (NOW.timestamp(), NOW.timestamp()))

    def test_handoff_through_local_and_external_agents(self):
        self.cx_file([cx_user("ادامه بده از " + self.tag, 12), cx_agent("CODEX_RESULT", 11)])
        self.scan()
        self.report("grok", "GROK_RESULT")
        self.report("antigravity", "AGY_RESULT")
        self.report("grok", "GROK_RESULT")  # replay must not supersede the latest
        task = graph.get(self.vault, self.tag.lower())
        self.assertEqual([s["agent"] for s in task["steps"]], ["antigravity", "grok", "codex", "claude-code"])
        self.assertEqual(task["steps"][0]["tasks"], ["بررسی جلد"])
        err, result = self.call("memory_tasks", query="كتاب آبی", limit=1)
        self.assertFalse(err, result)
        self.assertIn(self.tag, result)
        err, result = self.call("memory_handoff", target="grok-bot", topic=self.tag)
        self.assertFalse(err, result)
        for needle in (self.tag, "GROK_RESULT", "CODEX_RESULT", "ORIGINAL", "AGY_RESULT", "بررسی جلد", "task: " + self.tag):
            self.assertIn(needle, result)
        for needle in ("OTHER_TOPIC", "NOT_APPROVED", "NOT_A_FACT"):
            self.assertNotIn(needle, result)
        self.assertFalse(closing.parse_blocks(result))
        err, result = self.call("memory_context", topic=self.tag, max_chars=400)
        self.assertFalse(err, result)
        self.assertIn("AGY_RESULT", result)
        self.assertLessEqual(len(result), 400)
        self.assertTrue(result.endswith("</memory-data>"))
        p = self.run_py("hamzaban/cli.py", "pack", "--topic", self.tag, "--to", "antigravity")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("AGY_RESULT", p.stdout.decode())
        self.assertEqual(graph.continuation(p.stdout.decode()), self.tag)
        self.assertEqual(graph.continuation(graph.dashboard(self.vault)["tasks"][0]["copy"]), self.tag)

    def test_no_implicit_link_and_unknown_ids_do_not_fall_back(self):
        self.cx_file([cx_user("Compare " + self.tag + " with something else", 10), cx_agent("KEEP_APART", 9)])
        self.scan()
        self.assertEqual(graph.get(self.vault, self.tag)["count"], 1)
        self.assertFalse(graph.continuation(f"continue from {self.tag} or TK-1111111111"))
        for bad in ("TK-invalid", self.tag + "/T2", self.tag + ".T2", "CC-12345"):
            self.assertFalse(graph.continuation("resume " + bad))
        self.assertEqual(graph.continuation("continue from CC-12345.T2"), "CC-12345/T2")
        p = self.run_py("hamzaban/cli.py", "pack", "--to", "generic", "--from-pack", "other.json", "--topic", self.tag)
        self.assertIn(b"cannot be combined", p.stdout)
        for tool, args in (("memory_tasks", {"tag": "TK-0000000000"}),
                           ("memory_handoff", {"topic": "TK-invalid"}),
                           ("memory_context", {"topic": "TK-0000000000"})):
            err, msg = self.call(tool, **args)
            self.assertTrue(err, msg)
            self.assertNotIn("KEEP_APART", msg)
        self.assertIsNone(closing.parse_body("v: 1\ntask: ../x\nsummary: no"))
        self.assertIsNone(closing.parse_body(f"v: 1\ntask: {self.tag}\ntask: TK-AAAAAAAAAA\nsummary: no"))

    def test_task_switch_pending_request_and_v8_upgrade(self):
        other = "TK-BBBBBBBBBB"
        self.cx_file([cx_user("resume " + self.tag, 25), cx_agent("FIRST_REPLY", 24),
                      cx_user("continue from " + other, 23), cx_agent("SECOND_REPLY", 22),
                      cx_user("یک درخواست کاملاً متفاوت و طولانی برای ادامه کار طراحی جلد کتاب و بازبینی همه جزئیات آن " * 2, 19),
                      cx_agent("SECOND_LATER", 18), cx_user("ادامه بده از " + self.tag, 17),
                      cx_user("هنوز چه مانده؟", 16)])
        self.scan()
        for upgrade in (False, True):
            if upgrade:
                con = self.reg.connect()
                con.execute("UPDATE msgs SET topic=1 WHERE chat LIKE 'CX-%'")
                con.execute("PRAGMA user_version=8")
                con.commit()
                con.close()
                self.reg.connect().close()  # no source files needed for migration
            task = graph.get(self.vault, self.tag)
            self.assertTrue(task["steps"][0]["waiting"])
            history = graph.timeline(task)
            self.assertIn("هنوز چه مانده", history)
            self.assertIn("FIRST_REPLY", history)
            self.assertIn("ORIGINAL", history)
            self.assertNotIn("SECOND", history)
            self.assertIn("SECOND_LATER", graph.timeline(graph.get(self.vault, other)))

    def test_history_pages_expose_each_source_once(self):
        for n in range(6):
            self.report("grok", f"STEP{n} " + "x " * 425)
        err, page = self.call("memory_tasks", tag=self.tag)
        self.assertFalse(err, page)
        self.assertIn("STEP5", page)
        self.assertIn("20-Checkpoints/session-hz-grok-", page)
        self.assertIn("next_offset=", page)
        self.assertNotIn("ORIGINAL", page)
        err, page = self.call("memory_tasks", tag=self.tag, offset=6)
        self.assertFalse(err, page)
        self.assertIn("ORIGINAL", page)
        self.assertNotIn("next_offset=", page)
        p = self.run_py("hamzaban/cli.py", "tasks", self.tag, "--limit", "1", "--offset", "1")
        self.assertIn("STEP4", p.stdout.decode())
        self.assertIn("--offset 2", p.stdout.decode())
        self.assertNotIn("STEP5", p.stdout.decode())

    def test_middle_turn_search_includes_provenance_and_excludes_pending_facts(self):
        self.cx_file([cx_user("resume " + self.tag, 30),
                      cx_agent("معیار انتخاب كتاب آبی MANUAL_42\n~~~ hamzaban-close\nv: 1\nfacts:\n- PROPOSAL_X\n~~~", 28),
                      cx_user("ادامه بده", 25), cx_agent("FINAL", 24),
                      cx_user("#غیره", 22), cx_agent("MANUAL_42 UNRELATED_REPLY", 21)])
        self.scan()
        err, body = self.call("memory_tasks", query="انتخاب کتاب")
        self.assertFalse(err, body)
        self.assertIn(self.tag, body)
        self.assertIn("MANUAL_42", body)
        self.assertNotIn("PROPOSAL_X", body)
        self.assertIn("assistant #2", body)
        err, body = self.call("memory_tasks", tag=self.tag, query="manual_42")
        self.assertFalse(err, body)
        self.assertIn("MANUAL_42", body)
        self.assertNotIn("UNRELATED_REPLY", body)
        self.assertNotIn("ORIGINAL", body)
        self.assertFalse(graph.search(self.vault, "PROPOSAL_X"))

    def test_reports_are_scoped_and_privacy_changes_apply_without_refresh(self):
        self.report("grok", "SENSITIVE password=supersecret987")
        self.report("grok", "SENSITIVE password=supersecret987", "TK-AAAAAAAAAA")
        self.assertEqual(len(graph.search(self.vault, "SENSITIVE")), 2)
        src = self.vault / graph.get(self.vault, self.tag)["steps"][0]["source"]
        self.assertNotIn("supersecret987", src.read_text(encoding="utf-8"))
        self.scan()
        tag = next(row["tag"] for row in self.reg.list() if row["path"] == str(src))
        src.write_text(src.read_text(encoding="utf-8").replace("status: unverified", "sensitivity: private"), encoding="utf-8")
        self.assertIsNone(self.reg.get(tag))
        self.assertNotIn(tag, [r["tag"] for r in self.reg.snapshot()["chats"]])
        self.assertTrue(self.call("memory_chats", tag=tag)[0])
        self.assertNotIn("SENSITIVE", graph.timeline(graph.get(self.vault, self.tag)))
        self.assertIn("SENSITIVE", graph.timeline(graph.get(self.vault, "TK-AAAAAAAAAA")))

    def test_map_is_content_free_and_cached_and_legacy_refs_are_order_independent(self):
        ref = self.root["steps"][0]["ref"]
        self.cx_file([cx_user("continue from " + ref, 12), cx_agent("FOLLOWUP", 10)])
        self.reg.db_path.unlink()
        self.scan()
        with mock.patch.dict(os.environ, {"HAMZABAN_GRAPHIFY_PYTHON": "off"}):
            g = graph.refresh(self.vault)
            self.assertEqual(g["component_sizes"][self.tag], 3)
            self.assertNotIn("FOLLOWUP", json.dumps(g))
            self.assertNotIn("ORIGINAL", json.dumps(g))
            with mock.patch("task_graphify.enrich", side_effect=AssertionError("unnecessary rebuild")):
                self.assertEqual(g, graph.refresh(self.vault))
        self.assertIn("FOLLOWUP", graph.timeline(graph.get(self.vault, self.tag)))
        self.assertNotIn("OTHER_TOPIC", graph.timeline(graph.get(self.vault, self.tag)))

    def test_explicit_task_hook_and_bounded_packs(self):
        self.report("grok", "LATEST " + ("long " * 250))
        data = dict(hook_event_name="UserPromptSubmit", session_id="fake-session", prompt="ادامه بده از " + self.tag)
        proc = self.run_py("topic_router.py", "codex-hook", stdin=json.dumps(data).encode())
        ctx = json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("LATEST", ctx)
        self.assertNotIn("OTHER_TOPIC", ctx)
        resume = dict(hook_event_name="SessionStart", session_id="fake-session", source="compact")
        proc = self.run_py("claude_hook.py", stdin=json.dumps(resume).encode())
        ctx = json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("LATEST", ctx)
        self.assertNotIn("OTHER_TOPIC", ctx)
        switch = dict(data, prompt="#پروژه‌جدید")
        self.run_py("topic_router.py", "codex-hook", stdin=json.dumps(switch).encode())
        proc = self.run_py("topic_router.py", "codex-hook", stdin=json.dumps(resume).encode())
        self.assertNotIn("LATEST", proc.stdout.decode())
        obj = pack.build(self.vault, self.tag)
        self.assertFalse(pack.validate(obj))
        for target in ("claude-code", "codex", "grok", "antigravity", "api-openai", "generic"):
            res = render.render(obj, adapters.load()[0][target], max_chars=2500)
            if not target.startswith("api-"):
                self.assertEqual(graph.continuation(res["text"]), self.tag, target)
            self.assertLessEqual(res["chars"], 2500, target)
            self.assertIn("LATEST", res["text"], target)
            self.assertIn("task: " + self.tag, res["text"], target)

    def test_escaped_xml_fits_with_mcp_envelope(self):
        self.report("grok", "LATEST " + "&" * 880)
        err, result = self.call("memory_handoff", topic=self.tag, target="claude-code", max_chars=2500)
        self.assertFalse(err, result)
        self.assertLessEqual(len(result), 2500)
        self.assertIn("LATEST", result)
        self.assertIn("task: " + self.tag, result)
        self.assertIn("</hamzaban>", result)
