# Hamzaban · همزبان

**Keep a task moving between AI agents with one local history.**

Open **کارها** (Tasks), select a task and copy its continuation command. A connected agent can use
`continue from TK-0123456789` to recover just that task. For a chat without MCP, copy the task pack and
import the closing report when you finish. Replace the example tag with yours. [Task handoff guide](docs/tasks.md)

Hamzaban keeps rules, decisions, facts and project notes in a local folder of Markdown files. Each supported chat also
gets its own tag. After an interruption, use the tag to retrieve the available history.

The core needs only the Python standard library. Autosync uses a local Graphify installation when available to
map task relationships. Hamzaban works offline without an account.

[فارسی](README.fa.md) · [How it works](docs/how-it-works.md) · [Agents](docs/agents.md) · [Continuity](docs/continuity.md) · [The app](docs/app.md) · [Privacy](docs/privacy.md) · [Troubleshooting](docs/troubleshooting.md)

---

## What it does

| | |
|---|---|
| **A shared notebook in a common language** | Your standing rules, approved facts, decisions and project state live as Markdown in your *Vault* (an Obsidian-compatible folder; Obsidian itself is optional). One neutral pack is rendered for each agent: `claude-code.md`, `codex.md`, `gemini.md`, `chatgpt.md`, `cursor`, `copilot`, three chat-API shapes, and any agent you add with a ten-line JSON file. |
| **Tags for every chat and topic** | `CC-7K3QF` is a chat, `CC-7K3QF/T3` is the third topic inside it. Tags are read from the agents' own logs (Claude Code, Codex, Chat On Steroids), so they exist even for chats you never "saved". |
| **Cut-off detection** | It reads how a chat ended. A Codex turn that stopped with *"You've hit your usage limit … try again at 2:32 AM"* shows as **cut off**, with the time the tokens come back. A chat that only hit a hiccup and carried on does not. |
| **Continue anywhere** | `memory_handoff` (MCP) or the `hamzaban-continue` skill turns a tag into a resume text: why it stopped, the topics, the last request and answer, the files it changed. |
| **A portable backup of any project or chat** | `python .ai-memory/hamzaban/cli.py continuity write --dir <project>` writes a `project-continuity/` folder (README, your rules word for word, context, a dated handoff, decisions, a test log, open questions) with evidence labels (`CONFIRMED`, `INFERRED`, `UNKNOWN` ...), so another agent or another computer can pick the work up cold. The `hamzaban-continuity` skill has an agent finish the parts that need a look at the code. `parity` checks that `CLAUDE.md`, `AGENTS.md`, `GEMINI.md` and the rest all carry your rules. See [docs/continuity.md](docs/continuity.md). |
| **The agents' own memories, translated** | Notes Claude Code keeps for itself and the memories Codex extracts are proposed to your notebook (`30-Pending`). Nothing becomes a fact until you approve it. |
| **Shared skills** | A skill you install in one agent is copied to the others. It never deletes and never overwrites a skill that differs; a conflict becomes a note for you. |
| **A control room, as an application** | One offline HTML page: active chats, cut-off chats with a *copy "continue" command* button, the skills matrix, and how the memory flows. On Windows it has an icon, a Start-menu entry and a desktop shortcut. On macOS it comes as an app in a DMG. Both have their own window and a *where is it?* button on every chat ([docs/app.md](docs/app.md)). |

Honest limits: it moves **text**, not a model's hidden state, tools or logins. A resume text is extracted from a log and is not verified, so the
receiving agent should check the real files. Topic splitting is heuristic. Web chats (claude.ai, ChatGPT, Gemini) have no local log; they
join through a *closing block* you copy once. The control room and the tags are written in Persian (RTL); the docs are English and Persian. The application window and buttons that open an application or a file work on Windows and macOS. Linux still uses the HTML page in a browser. Only Codex has a link that opens one exact chat.

## Install

You need **Python 3.10 or newer** ([python.org](https://www.python.org/downloads/); on Windows tick *Add python.exe to PATH*).

**Windows** (the main target)

1. Download this project (green **Code** button → *Download ZIP*) and unzip it, or `git clone` it.
2. Double-click **`INSTALL.cmd`**. It asks where your Vault should live and then asks before each change outside it.

**macOS app**: Download the DMG from [GitHub Releases](https://github.com/mmahdighafoori10/hamzaban/releases), open it and drag Hamzaban into Applications. Version 1.1.1 and later supports Apple Silicon and Intel Macs in the same DMG. Install Python 3.10 or newer first. On first launch, choose a Vault and the integrations you want. The app is ad-hoc signed and not Apple-notarized; macOS may require Control-click → Open on first launch. See [the app guide](docs/app.md).

**macOS / Linux command-line installer** (experimental: written to be portable and covered by the same tests, but not yet field-tested the way Windows is)

```bash
sh install.sh
```

**From a terminal**

Windows (PowerShell):

```powershell
git clone https://github.com/mmahdighafoori10/hamzaban.git; cd hamzaban; python install.py
```

Without git (PowerShell):

```powershell
Invoke-WebRequest https://github.com/mmahdighafoori10/hamzaban/archive/refs/heads/main.zip -OutFile hamzaban.zip; Expand-Archive hamzaban.zip -DestinationPath .; cd hamzaban-main; python install.py
```

macOS / Linux:

```bash
git clone https://github.com/mmahdighafoori10/hamzaban.git && cd hamzaban && python3 install.py
```

**Let an agent install it** (Codex, Claude Code, ...): paste this into a new chat.

```text
Install Hamzaban for me from https://github.com/mmahdighafoori10/hamzaban. Clone it, read its AGENTS.md and follow it: show me the dry run first, ask me where my Vault should live and which steps I want, and only then install.
```

[AGENTS.md](AGENTS.md) tells the agent how: a dry run first, your answers before anything changes, a health check at the end. The agent will ask for permission to write outside its folder; that is expected.

Useful options (the same on every system):

```text
python install.py --dry-run              show everything it would do, change nothing
python install.py --vault ~/Memory       choose the folder
python install.py --yes                  say yes to every step
python install.py --skip hooks,schedule  leave steps out (skills, mcp, hooks, schedule, shortcuts, open)
python install.py --doctor               health check of an installed copy
python install.py --uninstall            remove the background task, hooks and MCP entries; keeps all notes
```

What the installer does, in order. The first three stay inside the Vault; every later step asks first (or use `--yes`):

1. folders and a short Welcome note in the Vault; 2. the engine into `<Vault>/.ai-memory` (an older copy is backed up first);
3. a starter rules file `00-Context/Harness.md` if you have none; 4. **skills**: `hamzaban-continue`, `hamzaban-continuity`, `hamzaban-close`, `infinite-context`;
5. **mcp**: the memory server `infinity-memory` in Claude Code, Codex and Claude Desktop (their config files are backed up first);
6. **hooks**: Claude Code hooks that record chats and hand over context (backup first);
7. **schedule**: a background task once a minute, no admin rights (Windows Task Scheduler; launchd or cron elsewhere);
8. **shortcuts** (Windows): a Start-menu entry and a desktop shortcut with the Hamzaban icon, and the `hamzaban:` link behind the *where is it?* buttons; 9. a first run, then the control room opens as its own window.

Every change outside the Vault is backed up first and logged to `<Vault>/.ai-memory/logs/install.log`.

## Using it

- **Find work across agents** with `memory_tasks(query="book cover")`. Pass its TK- tag to `memory_handoff` as `topic`. In a terminal inside the Vault, use `python .ai-memory/hamzaban/cli.py tasks --query "book cover"`.

- **Start a new chat** in Claude Code or Codex and say *"continue from my last chat"*, or *"continue from CX-7K3QF"* (a tag from the control room).
- **Open the control room**: on Windows the **Hamzaban همزبان** icon on your desktop or in the Start menu; on macOS, Hamzaban in Applications; anywhere, `00-Dashboard/control-room.html` in your Vault. Each chat card has a *copy "continue" command* button and a *where is it?* (کجاست؟) button.
- **Review proposals**: `python .ai-memory/pending.py list`, then `approve <id>` or `reject <id>`. Facts, decisions, the agents' own memories and closing blocks all wait here.
- **Make a work or a chat transferable**: ask an agent *"make a continuity package for this project"*, or run `python .ai-memory/hamzaban/cli.py continuity write --dir <project>`. Check that your agents' instruction files agree with `python .ai-memory/hamzaban/cli.py parity --dir <project> --home`, and write the same rules into them with `export --to <agent> --dir <folder> --rules-only` (see [docs/continuity.md](docs/continuity.md)).
- **Close a web chat**: ask the agent *"wrap up for memory"*; it writes one `hamzaban-close` block. Copy it and run `HAMZABAN-CLOSE.cmd` (Windows, reads the clipboard) or `python .ai-memory/hamzaban/cli.py ingest <file>`.
- **Your rules**: edit `00-Context/Harness.md`. Every agent that reads a pack gets them as *your* instructions; everything else it reads is labelled reference data.

## Privacy in one paragraph

It reads the local logs of the agents you use, redacts common secret patterns, and stores short excerpts (your messages clipped to 1,500 characters,
replies to 900) as Markdown and SQLite inside your Vault. It never opens a network connection (no networking module is imported anywhere
in the engine, and the control room page loads nothing remote). Redaction is pattern-based and cannot catch everything: do not paste secrets into chats and
keep the Vault out of cloud sync folders you do not trust. Details: [docs/privacy.md](docs/privacy.md).

## Project layout

```text
install.py · INSTALL.cmd · install.sh   the installer (and UNINSTALL.cmd)
engine/                                 what gets copied to <Vault>/.ai-memory (plain Python, standard library only)
  hamzaban/                             packs, dialect adapters, the closing block, SPEC.md (the format)
  tests/                                the engine's tests (not installed)
skills/                                 the skills the installer adds
tests/                                  the installer's tests
tools/                                  draws the icon (python tools/make_icon.py)
docs/                                   how it works, per-agent guide, privacy, troubleshooting, development
```

## Contributing

Bug reports, adapters for more agents, translations of the control room and macOS/Linux fixes are welcome: see [CONTRIBUTING.md](CONTRIBUTING.md).
Security issues: see [SECURITY.md](SECURITY.md).

## License

[MIT](LICENSE). Hamzaban is an independent project and is not affiliated with Anthropic, OpenAI, Google, Obsidian or Chat On Steroids; product names are used
only to say which tools it works with. The hub-and-spoke idea (one neutral format, one thin adapter per agent) was checked against the MIT-licensed
OmniRoute project; only the idea was used, no code was copied.
