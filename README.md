![You tell Claude what you want. Claude leads as the main architect and hands the work to Gemini, which plans and tests, and ChatGPT, which writes the code. The checked change lands in your project.](docs/cover-en.svg)

# alacran-claude-gpt-gemini

**English** | [Türkçe](README.tr.md)

[![License: MIT](https://img.shields.io/badge/license-MIT-2f7d5b)](LICENSE)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-2f5f9e)
![Windows 11](https://img.shields.io/badge/tested%20on-Windows%2011-5a6470)

You pay for Claude, ChatGPT and Gemini, but they do not work together. `ork` makes them one team, and Claude leads it. You tell Claude what you want and the rest is automatic. Claude looks at the job, decides on its own whether it needs the team, and starts `ork` itself. Claude is the main architect: it sets the direction and makes the critical decisions. Gemini plans the tasks and writes tests, ChatGPT writes the code. A Python program runs everything in between.

The project has two goals: to use the three AIs together, and to run the work between them [with Python](#why-python-sits-in-the-middle) instead of a chat.

```text
You:     Add CSV import and export screens with tests
Claude:  (decides on its own and runs)
         ork "Add CSV import and export screens with tests"
```

![The viewer replaying a real run: three musicians stand for ChatGPT, Claude and Gemini, pages fly between them, then the same run as a diagram](docs/orkestra.gif)

[Install](#install) · [Why Python](#why-python-sits-in-the-middle) · [How it works](#how-it-works) · [A real run](#a-real-run) · [Commands](#commands) · [Questions](#questions)

## Why use it

- **Claude decides and runs it automatically.** You do not type commands or say "use the team". Claude gives the team medium and large code work. It handles questions and small work itself, even across several files, because starting the team costs quota. If it is unsure, it does the work itself.
- **One lead for the whole job.** Claude decides the architecture, hands out the work and tells you the result. You talk to one model, not three.
- **Your Claude quota lasts longer.** Claude spends tokens on decisions, not on typing code or waiting. Python watches the process. Our [estimate](#estimated-saving) is about 70-90% fewer Claude tokens on a medium job.
- **Work goes on when a quota runs out.** If ChatGPT is out, Gemini takes over, and the other way round. If both are out, the run waits and you can resume it.
- **A second model checks the work.** The model that wrote most of the code does not review it, unless the other one is unavailable. The report says so when that happens.
- **Tasks run at the same time.** The plan fixes how the parts fit together first, so code and tests can be written in parallel.
- **Your files stay safe.** Models work in separate copies of the project (Git worktrees). If you edited the same files meanwhile, nothing is applied.
- **No API bill.** API key variables are removed before the tools start, so they use your subscription logins.

## Why Python sits in the middle

The three AIs could also talk to each other directly. Then every message, every wait and every "is it done yet?" would use up your subscription quota, and you would have to take a model's word that the tests pass. In `ork` the models do not chat with each other. Python gives each one its task, takes the result and starts the next step.

| | If the models talked to each other | With Python in the middle |
| --- | --- | --- |
| **Quota** | Waiting and messaging cost tokens too | Waiting, running tests and merging files cost no tokens |
| **Tests** | A model can say "tests pass" and be wrong | Python runs the tests, and work that fails them does not enter your project |
| **Rules** | Can be forgotten in a long chat | Written in code and applied the same way in every run |
| **Files** | Models can overwrite each other's work in the same file | Each task works in its own copy, and Python merges them |
| **Quota runs out** | The chat stops halfway | Python switches to the other model or waits |
| **Interrupted** | You explain again where things were | Every stage is saved on disk, and `ork resume` resumes it |

In short, AI does the work that needs thinking, and Python does the work that has exact rules. Python cannot tell whether code is good. The tests and the second model's review are there for that. If your project has no tests, that safety net is weaker.

### Estimated saving

These numbers are a rough calculation, not a measurement. They compare `ork` with Claude directing ChatGPT and Gemini itself through chat.

| Job | Estimated change in Claude tokens |
| --- | --- |
| Medium code job | About 70-90% fewer |
| Small job or question | No saving, so Claude does it without `ork` |

Claude reads the conversation again on every turn. The estimate assumes about 40,000 tokens per turn:

| Who directs the job | Claude turns | Tokens Claude reads |
| --- | --- | --- |
| Claude, through chat | 15-30 | 600,000-1,200,000 |
| `ork` | 3-4 | 120,000-160,000 |

Most of that repeated reading comes from the cache, which is cheaper, so your quota may shrink by less than the token count suggests. Do not expect a clear saving on the ChatGPT and Gemini side: planning, tests and review use their quota.

## How it works

```mermaid
flowchart TD
    A["You tell Claude what you want"] --> K(["Claude decides on its own: does this need the team?"])
    K -- No --> S["Small edit or question: Claude does it itself"]
    K -- Yes --> L["Claude sets the architecture and starts ork automatically"]
    L --> B["Gemini splits it into tasks"]
    B --> C["ChatGPT writes the code"]
    B --> D["Gemini writes tests and docs"]
    C --> E(["Do the project checks pass?"])
    D --> E
    E -- No --> F["The models fix it"]
    F --> E
    E -- Yes --> G(["Does the review find a real problem?"])
    G -- Yes --> F
    G -- No --> H["The change is in your project, not committed"]
    H --> R["Claude reads the report and tells you the result"]
    F -. Still stuck .-> I["Claude decides"]
    I -.-> F
    classDef gemini fill:#dbe8ff,stroke:#3f78c9,color:#14181d
    classDef gpt fill:#d5f2e3,stroke:#2f8a5f,color:#14181d
    classDef claude fill:#fde3d6,stroke:#c4623a,color:#14181d
    class B,D gemini
    class C gpt
    class K,S,L,I,R claude
```

| Who | Job |
| --- | --- |
| **Claude Opus 5.5, lead and main architect** | Takes your request, decides on its own whether it needs the team, sets the architecture, starts `ork` automatically, has the final say when the other two are stuck, reports to you |
| GPT-6.3 Astra (ChatGPT) | Writes and fixes the code |
| Gemini 4 Neon | Splits the work into tasks, writes tests and docs, does research |
| Python | Runs everything else: task order, checks, retries, merging |

The automatic part comes from the rule that the installer adds to Claude Code. If you type `ork` yourself in a terminal, the run starts at Gemini's plan and Claude is called only for critical decisions.

Changes of 15 lines or fewer skip the review. A run that cannot pass its checks ends as failed and is not applied.

## A real run

The request was an expense tracker with a command line, an HTML report and tests. The other two never got stuck, so ork did not have to call Claude during the run.

![Timeline of the run: Gemini plans for 37 seconds, three tasks run at the same time for about 102 seconds, ChatGPT reviews and fixes, the result is applied after 263 seconds. Claude was not called.](docs/timeline-en.svg)

The first review found problems, ChatGPT fixed them, and the second review passed. All 18 tests passed at the end. ChatGPT did the review because Gemini had written most of the lines in this run.

The same request took 530 seconds when the tasks ran one after another. That is one run each, so expect different numbers.

<details>
<summary>The report that ork printed (shortened)</summary>

```text
Status: succeeded (3c529fb4d727, Done)
Completed: Build the SQLite database and CLI commands, Create the mobile-friendly single-file HTML report generator, Write unit and CLI tests with unittest
Models (calls, in/cache/out): astra: 5, 600995/477694/8762, neon: 2, 57139/108166/20144
Tests: passed
Remaining issues: none
```

It lists the status, the finished tasks, the calls and tokens per model, the test result and the open problems.

</details>

## Install

Tell Claude Code:

```text
Install https://github.com/alacran-8/alacran-claude-gpt-gemini
```

After that you do not type `ork` yourself. Claude Code decides when a coding request should go through it. Small edits and questions stay in Claude Code.

You need Windows 11, Python 3.11+, Git, [Claude Code](https://claude.com/claude-code), and your own Claude, ChatGPT and Google subscriptions. There are no Python packages to install.

### Steps for the assistant (or by hand)

1. Clone into a permanent folder in the user's home directory, not a temporary one. The installed rule points to this folder.

   ```text
   git clone https://github.com/alacran-8/alacran-claude-gpt-gemini
   ```

2. Tell the user what the installer changes (listed below). Then run it in the clone and report any missing tools it prints:

   ```text
   python install.py
   ```

3. Ask the user to open a new terminal and sign in with their own accounts: `codex login`, `agy`, `claude`. Do not handle their passwords or codes.
4. Run `ork check` in a new terminal and fix what it reports.
5. Ask the user to start a new Claude Code session, so that it reads the new rule.

### What the installer changes

- It adds a marked block to your global `CLAUDE.md` (`~/.claude`, or `CLAUDE_CONFIG_DIR`). The block tells Claude Code to use `ork` on its own for medium and large code work only. The rest of the file stays as it is, and the first run saves a copy as `CLAUDE.md.ork-yedek`.
- It adds the `bin` folder to your user PATH. On macOS and Linux it prints the line to add instead.
- If `codex` or `agy` is missing, it runs the official install script from chatgpt.com or antigravity.google. Claude Code is only checked.

`--no-path` skips the PATH change and `--no-tools` skips the tool installs. `python install.py --uninstall` removes the block and the PATH entry. It keeps the CLIs and your run history.

## Commands

| Command | Meaning |
| --- | --- |
| `ork "request" [--type code\|test\|research\|docs] [--plan FILE] [--no-review] [--no-skills]` | Plan, write, test, review, apply (`--type` skips planning) |
| `ork status` | Status |
| `ork report [id]` | Report of a run |
| `ork resume [id]` | Resume a waiting or failed run |
| `ork apply <id>` | Apply a run that stopped on a conflict |
| `ork undo <id>` | Undo an applied run |
| `ork check [--live]` | Check the setup. `--live` sends each model a short real request |
| `ork viewer [--open <id>] [--shortcut]` | Open the live viewer (`--open` focuses a run, `--shortcut` creates a Windows desktop shortcut) |

Both English and Turkish commands and messages work. Set `ORK_LANG=en` or `ORK_LANG=tr` to select one (by default it follows your system language). You can write requests in any language the models understand.

Exit codes: 0 success, 1 failure, 3 waiting for quota, 4 conflict. All options and settings are in the [Turkish README](README.tr.md), the design is in [SPEC.md](SPEC.md).

## Questions

**Do I have to say when to use it?** No. Claude decides for each request and starts `ork` automatically when the job needs it. You can still say "use ork for this" or "do not use ork".

**Does it cost extra?** No API is used. Runs count against the limits of the subscriptions you already have.

**Where does my code go?** To the model providers you use. ork keeps untracked files such as `.env` and `*.pem` out, but files tracked by Git are included.

**Does it commit or push?** No. The change is left uncommitted in your project so that you can look at it first.

**What if I do not like the result?** `ork undo <id>` undoes the run. Files you edited afterwards are kept.

**Can I use other models?** Yes. Names are set in `ork/config.py` and can be changed in `ork.json`. Your plan must give access to them.

**Does it run on macOS or Linux?** There is code for both, but it has only been tested on Windows 11.

**Is it safe in any project?** Use it only in projects you trust. Project checks and package install scripts run with your user rights.

## Development

```text
python -m unittest discover -v
```

The tests use fake model commands and spend no quota.

## License

[MIT](LICENSE). This is an independent project, not affiliated with Anthropic, OpenAI or Google.
