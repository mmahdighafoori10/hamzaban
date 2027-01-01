# Moving one task between agents

A task tag such as `TK-0123456789` identifies one thread of work. Copy a real tag from **کارها** (Tasks) in the control room.

## From Claude Code to Codex, Grok and Antigravity

1. Work in Claude Code. Once sync has indexed the chat, open the task card for its topic. Each new topic starts with its own tag.
2. Click **کپی دستور ادامه** and paste the command into Codex. A connected agent can ask Hamzaban for `memory_handoff(topic="TK-0123456789", target="codex")`. A new user message that starts with `ادامه بده از TK-0123456789` or `continue from TK-0123456789` also links that chat topic on the next scan.
3. In a chat without MCP such as a Grok web chat, use **کپی بسته برای چت بدون MCP**. Review the copied text before sharing it. Ask the agent to wrap up. Save the returned fenced `hamzaban-close` block to a file and import it with `python .ai-memory/hamzaban/cli.py ingest report.txt`. Keep the `task` line provided by the pack.
4. Continue with the same tag in another connected agent. For Antigravity, use a portable pack or run `python .ai-memory/suite.py mcp-config --agent antigravity` to print setup instructions. Substitute your Python and Vault paths before running the displayed command. See [Google's MCP guide](https://antigravity.google/docs/mcp/).
5. Check the timeline. A source tag points to a chat topic or a closing report. Entries are ordered by latest activity. A resumed chat topic updates its entry. Each distinct imported report has its own entry.

The local readers cover Claude Code, Codex and Chat On Steroids. MCP lets an agent read the task. It does not watch the agent's screen or automatically write a report. Agents without a local reader must return their progress in a closing block.

After an upgrade, restart connected agents to reload the MCP tools. The installer preserves existing skills.
If a preserved skill still suggests the latest chat, pass the TK- tag explicitly to `memory_handoff`.

## Search and retrieve just enough

Run these commands from the Vault. Use `python3` where required.

```text
python .ai-memory/hamzaban/cli.py tasks --refresh
python .ai-memory/hamzaban/cli.py tasks --query "جلد کتاب"
python .ai-memory/hamzaban/cli.py tasks TK-0123456789 --limit 3
python .ai-memory/hamzaban/cli.py tasks TK-0123456789 --query "جلد کتاب"
python .ai-memory/hamzaban/cli.py pack --topic TK-0123456789 --to grok
python .ai-memory/hamzaban/cli.py pack --topic TK-0123456789 --to antigravity
```

With MCP, start with `memory_tasks(query="جلد کتاب")`, then use `memory_tasks(tag="TK-0123456789")`.
Supply both arguments to narrow the timeline to matching sources. Search includes middle turns and returns a short attributed excerpt per matching topic in the detailed view. The registry keeps up to 1,500 characters of each user message and 900 of each assistant reply. Text outside those excerpts may be missing. The control room itself filters only its visible sample of up to 80 tasks with 10 entries each.

`memory_context(topic="TK-0123456789", max_chars=1500)` gives a short brief. For older reports pass the returned `next_offset` as `offset` to `memory_tasks` or follow the CLI's `--offset` hint. Pages are newest first. Restart from the first page after new reports arrive. A closing report with a `Source` path can also be read using `memory_read`.

## Boundaries and trust

- A TK- command selects a task until a different explicit task or a named topic such as `#چاپ` is introduced. To switch to unrelated work use a fresh chat or a named topic. Automatic topic detection in other chats is approximate.
- A precise reference such as `continue from CC-7K3QF/T3` can link a single topic. A whole-chat tag still resumes the chat through the existing chat tools. It cannot reliably identify one task. Similar names and common files do not join tasks.
- A tagged handoff includes the task's recent evidence and next actions. It omits unrelated project notes, global preferences and other chats. Every summary is unverified. Validate it against the current files and user request. Facts and decisions from the closing block still require approval.
- The graph is derived from available sources. It cannot reconstruct missing logs. Private or retired closing notes are omitted on the next task read. Regenerate any earlier HTML or exported packs after changing visibility.

## Local task map

When autosync runs, it checks the graph after scanning the local chats. A change to the task links or graph backend triggers a rebuild. `tasks --refresh` does this on demand. The file `.ai-memory/task-graph.json` stores the links between TK- tags, topic tags and report identifiers. Text is read from the registry and eligible reports when needed.

If Graphify is already installed in `~/.codex/skills/graphify/.venv`, its isolated Python process builds the graph and computes connected component sizes using integer node positions and fixed link types. It receives no note text, filenames, task labels or conversation IDs as input. The engine does not install a package, scan project files or infer semantic links. It falls back to a built-in implementation if Graphify is missing, fails, times out, or the graph exceeds 8,000 nodes or 16,000 edges. Set `HAMZABAN_GRAPHIFY_PYTHON` to a trusted absolute Python path to select another installation, or to `off` to use only the built-in engine.
