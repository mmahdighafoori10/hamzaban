"""A local task timeline derived from topic-scoped chat evidence and closing reports.

One task per source topic unless the user explicitly resumes a tag. Never join by
shared vocabulary, project name or guessed file ownership. The graph cache stores
only topology. Resolve text against the sources on every read, including privacy.
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from collections import defaultdict
from contextlib import closing as close_db
from datetime import datetime, timezone
from pathlib import Path

import handoff
from chat_sources import visible_report
from chat_topics import continuation
from hamzaban import closing, outbox, pack, render
from hamzaban.adapters import BUILTIN
from infinite_context import normalized

CACHE = "task-graph.json"
_REPORT = re.compile(r"session-hz-([a-z0-9._-]{1,40})-([0-9a-f]{12})")


def _id(source: str) -> str:
    return "TK-" + hashlib.sha256(source.encode("utf-8")).hexdigest()[:10].upper()


def report_id(agent: str, digest: str) -> str:
    return _id(f"report/{agent}/{digest}")


def _iso(value: str | None) -> str:
    if not value:
        return ""
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if dt.tzinfo:
            return dt.astimezone(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")
    except (ValueError, OverflowError):
        pass
    return ""


def _clean(text, limit):
    # An agent's unreviewed facts and decisions belong to the approval queue.
    text = re.split(r"(?im)^[ \t]*[~\x60]{3,}[ \t]*hamzaban-close\b", text, 1)[0]
    return pack.line(text, limit)


def _registry(vault):
    db = Path(vault) / ".ai-memory" / "chat-registry.sqlite3"
    if not db.is_file() or db.is_symlink() or db.parent.is_symlink():
        return None
    con = sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True, timeout=3)
    con.row_factory = sqlite3.Row
    return con


def _topics(vault):
    db = _registry(vault)
    if db is None:
        return
    # Only read first/last requests and the latest answer for each topic.
    sql = """
        WITH bounds AS (
          SELECT chat, topic, MIN(CASE WHEN role='user' THEN seq END) AS first,
                 MAX(CASE WHEN role='user' THEN seq END) AS last,
                 MAX(CASE WHEN role='assistant' THEN seq END) AS reply_seq
          FROM msgs WHERE topic>0 GROUP BY chat, topic
        )
        SELECT c.tag, c.source_id, c.agent, c.open_tasks, b.topic, first.text AS prompt,
               last.text AS request, last.ts AS asked, reply.text AS answer, reply.ts AS answered,
               coalesce(b.reply_seq,-1)<b.last AS waiting,
               COUNT(*) OVER (PARTITION BY c.tag) AS topic_count
        FROM bounds b JOIN chats c ON c.tag=b.chat
        JOIN msgs first ON first.chat=b.chat AND first.seq=b.first
        JOIN msgs last ON last.chat=b.chat AND last.seq=b.last
        LEFT JOIN msgs reply ON reply.chat=b.chat AND reply.seq=b.reply_seq
        WHERE c.kind!='subagent' AND c.entry!='hamzaban-close'
    """
    with close_db(db) as con:
        for row in con.execute(sql):
            ref = f"{row['tag']}/T{row['topic']}"
            origin = _id(f"topic/{row['agent']}/{row['source_id']}/{row['topic']}")
            link = continuation(row["prompt"])
            request = _clean(row["request"], 300)
            if continuation(row["request"]):
                request = "" if row["request"].lstrip().startswith(("#", "<", "HAMZABAN", "بستهٔ")) else request
            answer = _clean(row["answer"] or "", 600)
            tasks = []
            if row["topic_count"] == 1:  # chat-level plans are ambiguous in a multi-topic session
                tasks = [_clean(t, 160) for t in json.loads(row["open_tasks"])[:8] if isinstance(t, str)]
            yield dict(origin=origin, link=link, ref=ref, kind="topic", agent=pack.line(row["agent"], 40),
                       title="" if link else _clean(row["prompt"], 100),
                       updated=max(_iso(row["answered"]), _iso(row["asked"])), tasks=tasks, waiting=bool(row["waiting"]),
                       request=request, summary=answer or request, source=ref)


def _reports(vault):
    base = vault / "20-Checkpoints"
    if base.is_symlink() or not base.is_dir():
        return
    for folder in base.glob("session-hz-*"):
        m = _REPORT.fullmatch(folder.name)
        if not m or folder.is_symlink() or not folder.is_dir():
            continue
        agent, digest = m.groups()
        note = max(folder.glob("*.md"), default=None)
        if note is None:
            continue
        rel = note.relative_to(vault).as_posix()
        report = visible_report(vault, note)
        if not report:
            continue
        meta, body = report
        if meta.get("source") != "hamzaban-close:" + agent:
            continue
        key = meta.get("task", "").upper()
        if key and not closing.TASK_ID.fullmatch(key):
            continue
        title = body.strip().split("\n", 1)[0].lstrip("# ").removesuffix(f" ({agent})")
        summary = next((s for header, s in pack.sections(body) if header.lower().startswith("summary")), "")
        actions = [_clean(t, 250) for _, t in handoff.checkpoint_tasks(body) if t != "-"]
        yield dict(origin=report_id(agent, digest), link=key, ref="HZ-" + digest.upper(),
                   kind="checkpoint", agent=agent, title=_clean(title, 100), updated=_iso(meta.get("updated", "")),
                   tasks=list(dict.fromkeys(actions))[:8], request="", summary=_clean(summary, 900), source=rel)


def _group(steps):
    by_ref = {s["ref"]: s for s in steps}
    # Resolve explicit CC-.../Tn links after collecting all sources, in either scan order.
    roots = {}
    groups = defaultdict(list)
    for step in steps:
        path, seen = [], set()
        cur = step
        while cur["origin"] not in roots:
            if cur["origin"] in seen:
                break
            seen.add(cur["origin"])
            path.append(cur)
            link = cur["link"]
            if link not in by_ref:
                key = link if closing.TASK_ID.fullmatch(link) else cur["origin"]
                for item in path:
                    roots[item["origin"]] = key
                break
            cur = by_ref[link]
        if cur["origin"] in roots:
            for item in path:
                roots[item["origin"]] = roots[cur["origin"]]
        else:  # no defensible lineage in a cycle
            for item in path:
                roots[item["origin"]] = item["origin"]
        groups[roots[step["origin"]]].append(step)
    for key, members in groups.items():
        members.sort(key=lambda s: (s["updated"], s["ref"]), reverse=True)
        title = next((s["title"] for s in reversed(members) if s["title"]), key)
        yield dict(id=key, title=title, updated=members[0]["updated"], steps=members, count=len(members))


def records(vault):
    vault = Path(vault)
    return sorted(_group([*_topics(vault), *_reports(vault)]), key=lambda t: (t["updated"], t["id"]), reverse=True)


def get(vault, tag):
    key = tag.strip().upper()
    if not closing.TASK_ID.fullmatch(key):
        raise ValueError("invalid task tag")
    for task in records(vault):
        if task["id"] == key:
            return task
    raise ValueError("unknown task tag; check memory_tasks or refresh the chat registry")


def _matching_messages(vault, tasks, needle):
    """One short, attributed hit per matching topic, including its middle turns.

    Do not index a second copy of messages. Restrict evidence to the selected sources
    and skip pasted packs and fenced close proposals, even in the middle of a chat.
    """
    wanted = {s["ref"] for t in tasks for s in t["steps"] if s["kind"] == "topic"}
    if not wanted or not needle:
        return {}
    db = _registry(vault)
    if db is None:
        return {}
    hits = {}
    with close_db(db) as con:
        sql = """SELECT chat,topic,seq,role,text FROM msgs WHERE topic>0
                 AND role IN ('user','assistant') ORDER BY rowid DESC"""
        for row in con.execute(sql):
            ref = f"{row['chat']}/T{row['topic']}"
            if ref not in wanted:
                continue
            text = row["text"]
            if needle not in normalized(text):
                continue
            if continuation(text) and text.lstrip().startswith(("#", "<", "HAMZABAN", "بستهٔ")):
                continue
            clean = _clean(text, 1500)
            pos = normalized(clean).find(needle)
            if pos < 0:
                continue
            start = max(0, pos - 65)
            excerpt = ("…" if start else "") + clean[start:start+240]
            hits[ref] = f"{ref} · {row['role']} #{row['seq']+1} · {excerpt}"
            wanted.remove(ref)
            if not wanted:
                break
    return hits


def search(vault, query="", limit=12, offset=0):
    # Search before applying the limit, even for old tasks outside the dashboard.
    needle = normalized(query)
    matches = []
    tasks = records(vault)
    hits = _matching_messages(vault, tasks, needle)
    for item in tasks:
        hay = [item["id"], item["title"]]
        for step in item["steps"]:
            hay.extend([step["agent"], step["ref"], step["summary"], step["request"], *step["tasks"]])
            if step["ref"] in hits:
                item["match"] = hits[step["ref"]]
                break
        if not needle or "match" in item or needle in normalized(" ".join(hay)):
            if offset:
                offset -= 1
                continue
            matches.append(item)
            if len(matches) == limit:
                break
    return matches


def matching_sources(vault, task, query):
    """Narrow an existing task to matching sources without admitting other tasks."""
    needle = normalized(query)
    if not needle:
        return task
    hits = _matching_messages(vault, [task], needle)
    selected = []
    for step in task["steps"]:
        match = hits.get(step["ref"])
        fields = [step["title"], step["agent"], step["ref"], step["summary"], step["request"], *step["tasks"]]
        if match or needle in normalized(" ".join(fields)):
            selected.append(dict(step, match=match))
    return dict(task, steps=selected, count=len(selected))


def page(task, offset=0, limit=12, budget=4200, sources=True):
    """Newest first. Page boundaries never split a report. Even the longest item fits alone."""
    lines = [f"{task['id']} · {task['title']}"]
    used = len(lines[0])
    returned = 0
    for s in task["steps"][offset:offset + limit]:
        parts = [f"{s['updated'][:19]} UTC · {s['agent']} · {s['ref']}"]
        if s.get("match"):
            parts.append("Match: " + s["match"])
        if s.get("waiting"):
            parts.append("Unanswered: " + (s["request"] or "resume"))
        elif s["request"] and s["request"] != s["summary"]:
            parts.append("Request: " + s["request"])
        if s["summary"] and not (s.get("waiting") and s["request"] == s["summary"]):
            parts.append(("Previous reply: " if s.get("waiting") else "") + s["summary"])
        if s["tasks"]:
            parts.append("Next: " + " · ".join(s["tasks"]))
        if sources and s["source"] != s["ref"]:
            parts.append("Source: " + s["source"])
        item = "\n".join(parts)
        if returned and used + len(item) + 1 > budget:
            break
        lines.append(item)
        used += len(item) + 1
        returned += 1
    if not returned:
        lines.append("No more reports.")
    return "\n".join(lines)[:budget], returned


def timeline(task, budget=4200):
    return page(task, budget=budget, sources=False)[0]


def as_pack(task: dict, generated=None):
    """Task-only transfer: no implicit latest chat, project rules, or unrelated notes."""
    last = task["steps"][0]
    text = timeline(task)
    result = {
        "format": pack.PACK_FORMAT, "version": pack.PACK_VERSION, "generator": f"hamzaban/{pack.VERSION}",
        "id": "", "generated": generated or pack.now_iso(),
        "topic": {"name": task["id"], "resolved": task["id"], "how": "task"},
        "source": {"agent": last["agent"], "session": "", "conversation": "", "checkpoint": last["source"]},
        "languages": {"pivot": "en", "content": pack.languages_of(text)},
        "user": {"preferences": []},
        "harness": {"rules": [], "skills": [], "projects": [], "tools": []},
        "state": {"project": None, "facts": [],
                  "checkpoint": {"source": last["source"], "updated": last["updated"], "text": text},
                  "tasks": [{"text": t, "source": last["ref"], "kind": "next", "status": "unverified"}
                            for t in last["tasks"]]},
        "recent": [], "protocol": {"close_marker": pack.CLOSE_MARKER, "version": pack.CLOSE_VERSION},
    }
    result["id"] = pack.digest(result)
    return result


def topology(tasks):
    nodes, links = [], []
    for task in sorted(tasks, key=lambda t: t["id"]):
        nodes.append({"id": task["id"], "kind": "task"})
        for step in sorted(task["steps"], key=lambda s: s["ref"]):
            nodes.append({"id": step["ref"], "kind": step["kind"]})
            relation = "reports" if step["kind"] == "checkpoint" else "continues" if step["link"] else "contains"
            links.append({"source": task["id"], "target": step["ref"], "relation": relation})
    return {"nodes": nodes, "links": links}


def _cache(path):
    if path.is_symlink() or path.parent.is_symlink() or not path.is_file():
        return {}
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError, RecursionError):
        return {}


def refresh(vault):
    """Autosync writer. Content changes never require rerunning the graph engine."""
    import task_graphify
    path = Path(vault) / ".ai-memory" / CACHE
    if path.parent.is_symlink() or path.is_symlink():
        raise ValueError("unsafe task map location")
    graph = topology(records(vault))
    graph["backend_key"] = task_graphify.backend_key()
    old = _cache(path)
    if all(old.get(k) == v for k, v in graph.items()) and "component_sizes" in old:
        return old
    graph.update(task_graphify.enrich(graph))
    outbox.write_atomic(path, json.dumps(graph, ensure_ascii=False, separators=(",", ":")) + "\n")
    return graph


def dashboard(vault):
    tasks = records(vault)
    cache = _cache(Path(vault) / ".ai-memory" / CACHE)
    current = all(cache.get(k) == v for k, v in topology(tasks).items())
    sizes = cache.get("component_sizes") if current else {}
    cards = []
    for task in tasks[:80]:
        portable = render.render(as_pack(task), dict(BUILTIN["generic"], name="generic"), lang="fa", max_chars=3200)
        size = sizes.get(task["id"]) if isinstance(sizes, dict) else None
        count = size - 1 if type(size) is int and size == task["count"] + 1 else task["count"]
        cards.append(dict(task, count=count, steps=task["steps"][:10], copy=portable["text"]))
    return {"backend": cache.get("backend", "builtin") if current else "builtin",
            "tasks": cards, "total": len(tasks)}
