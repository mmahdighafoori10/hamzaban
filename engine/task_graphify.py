"""Optional offline Graphify adapter. Only integer topology leaves the engine."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys


_MAX_NODES = 8000
_MAX_LINKS = 16000
_RELATIONS = ("contains", "continues", "reports")

# Fixed program, run by the optional skill's isolated interpreter. No CLI scan,
# extraction, source files or caches. Reconstruct synthetic labels here because
# Graphify may canonicalize semantic nodes by their labels and file names.
_BUILD = """
import contextlib, json, sys
with contextlib.redirect_stdout(sys.stderr):
    from graphify.build import build_from_json
    import networkx as nx
    count, edges = json.load(sys.stdin)
    ids = ['hz_' + str(i) for i in range(count)]
    nodes = [dict(id=i, label=i, file_type='concept', source_file='tasks.json') for i in ids]
    links = [dict(source=ids[a], target=ids[b], relation=r, confidence='EXTRACTED',
                  source_file='tasks.json') for a, b, r in edges]
    graph = build_from_json(dict(nodes=nodes, edges=links), directed=True)
    if set(graph) != set(ids) or set(graph.edges()) != {(ids[a], ids[b]) for a,b,_ in edges}:
        raise ValueError('changed topology')
    sizes = {}
    for group in nx.weakly_connected_components(graph):
        sizes.update(dict.fromkeys(group, len(group)))
    result = [sizes[i] for i in ids]
sys.stdout.write(json.dumps(result))
"""


def _python() -> Path | None:
    supplied = os.environ.get("HAMZABAN_GRAPHIFY_PYTHON", "")
    if supplied.casefold() == "off":
        return None
    if supplied:
        path = Path(supplied)
    else:
        home = Path(os.environ.get("SUITE_USER_HOME") or Path.home())
        path = home / ".codex/skills/graphify/.venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    # Never use PATH, a relative executable, Windows batch file or UNC share.
    if not path.is_absolute() or str(path).startswith(("//", "\\\\")) or ".." in path.parts:
        return None
    if os.name == "nt" and path.suffix.lower() != ".exe":
        return None
    try:
        return path if path.is_file() else None
    except (OSError, ValueError):
        return None


def backend_key() -> str:
    """Cache discriminator without exposing the user's installation path."""
    path = _python()
    if path is None:
        return "builtin-v1"
    try:
        lib = "Lib" if os.name == "nt" else f"lib/python{sys.version_info.major}.{sys.version_info.minor}"
        package = path.parent.parent / lib / "site-packages/graphify/build.py"
        identity = (str(path), path.stat().st_mtime_ns, package.stat().st_mtime_ns if package.is_file() else 0)
    except OSError:
        return "builtin-v1"
    return "graphify-v1-" + hashlib.sha256(repr(identity).encode("utf-8", "replace")).hexdigest()[:16]


def _builtin(count, edges):
    neighbors = [[] for _ in range(count)]
    for a, b, _ in edges:
        neighbors[a].append(b)
        neighbors[b].append(a)
    sizes = [0] * count
    for start in range(count):
        if sizes[start]:
            continue
        group = [start]
        sizes[start] = 1
        for node in group:
            for other in neighbors[node]:
                if not sizes[other]:
                    sizes[other] = 1
                    group.append(other)
        for node in group:
            sizes[node] = len(group)
    return sizes


def _run(path, count, edges):
    # At most 8000 four-digit sizes plus delimiters on stdout. Suppress
    # third-party diagnostics; a failed optional backend must not block sync.
    env = {key: os.environ[key] for key in ("SYSTEMROOT", "WINDIR", "TEMP", "TMP", "LANG") if key in os.environ}
    env["PATH"] = str(path.parent)
    proc = subprocess.run(
        [str(path), "-I", "-B", "-X", "utf8", "-c", _BUILD],
        cwd=path.parent, env=env, shell=False, timeout=8, check=True,
        input=json.dumps([count, edges]).encode("ascii"),
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if len(proc.stdout) > 6 * count:
        raise ValueError("oversized output")
    result = json.loads(proc.stdout)
    if not isinstance(result, list) or len(result) != count or any(
        type(n) is not int or not 1 <= n <= count for n in result
    ):
        raise ValueError("invalid component sizes")
    return result


def enrich(graph: dict) -> dict:
    """Count all vertices in each task's weak component, including itself."""
    nodes = graph["nodes"]
    index = dict.fromkeys(node["id"] for node in nodes)
    index = {key: i for i, key in enumerate(index)}
    edges = [(index[e["source"]], index[e["target"]], e["relation"]) for e in graph["links"]
             if e["source"] in index and e["target"] in index and e["relation"] in _RELATIONS]
    count = len(index)
    sizes = None
    if 0 < count <= _MAX_NODES and count == len(nodes) and len(edges) <= _MAX_LINKS:
        path = _python()
        if path:
            try:
                sizes = _run(path, count, edges)
            except (OSError, ValueError, subprocess.SubprocessError, RecursionError):
                pass
    backend = "graphify" if sizes is not None else "builtin"
    if sizes is None:
        sizes = _builtin(count, edges)
    return {"backend": backend, "component_sizes": {
        node["id"]: sizes[index[node["id"]]] for node in nodes if node["kind"] == "task"
    }}
