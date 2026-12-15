# alacran-claude-gpt-gemini

[Türkçe](README.tr.md)

One command, three AI subscriptions. `ork` is a small Python program that splits a coding request between ChatGPT (Codex CLI), Gemini (Antigravity CLI) and Claude (Claude Code), tests the result and applies it to your project.

```text
ork "Skip empty lines on import and add tests"
```

## Who does what

| Model | Job |
| --- | --- |
| Gemini 4 Neon | Plans, writes tests and docs, does research |
| GPT-6.3 Astra | Writes and fixes the code |
| Claude Opus 5.5 | Called only for critical architecture decisions or when the other two are stuck |
| Python | Runs everything else: task order, checks, retries, merging |

- **Claude quota is spared.** Python drives the process, so Claude does not sit in a loop.
- **Quota switching.** When Astra or Neon runs out, the other one takes over. If both are out, the run waits and can be resumed.
- **Second pair of eyes.** The model that wrote most of the code does not review it.
- **Parallel work.** The plan fixes the shared interface first, so code and tests are written at the same time.
- **Your files stay safe.** Work happens in separate Git worktrees. Nothing is applied if you edited the same files meanwhile, and `ork geri-al` undoes a run.
- **No API billing.** API key variables are removed before the CLIs start, so they use your subscription logins.

## Setup

Tell Claude Code:

```text
Install https://github.com/alacran-8/alacran-claude-gpt-gemini
```

After that you do not type `ork` yourself. Claude Code decides when a coding request should go through it.

You need Windows 11, Python 3.11+, Git, [Claude Code](https://claude.com/claude-code), and your own Claude, ChatGPT and Google subscriptions.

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
4. Run `ork kontrol` in a new terminal and fix what it reports.
5. Ask the user to start a new Claude Code session, so that it reads the new rule.

### What the installer changes

- It adds a marked block to your global `CLAUDE.md` (`~/.claude`, or `CLAUDE_CONFIG_DIR`). The block tells Claude Code to use `ork` on its own for work that touches several files, new features and tests. The rest of the file stays as it is, and the first run saves a copy as `CLAUDE.md.ork-yedek`.
- It adds the `bin` folder to your user PATH. On macOS and Linux it prints the line to add instead.
- If `codex` or `agy` is missing, it runs the official install script from chatgpt.com or antigravity.google. Claude Code is only checked.

`--pathsiz` skips the PATH change and `--aracsiz` skips the tool installs. `python install.py --kaldir` removes the block and the PATH entry. It keeps the CLIs and your run history.

There are no Python packages to install. Commands and messages are in Turkish. You can write requests in any language the models understand.

## Commands

| Command | Meaning |
| --- | --- |
| `ork "request"` | Plan, write, test, review, apply |
| `ork durum` | Status |
| `ork rapor [id]` | Report of a run |
| `ork devam [id]` | Resume a waiting or failed run |
| `ork uygula <id>` | Apply a run that stopped on a conflict |
| `ork geri-al <id>` | Undo an applied run |
| `ork kontrol [--canli]` | Check the setup. `--canli` sends each model a short real request |

Exit codes: 0 success, 1 failure, 3 waiting for quota, 4 conflict. All options and settings are in the [Turkish README](README.tr.md), the design is in [SPEC.md](SPEC.md).

## Measured once

The same request (an expense tracker with a CLI, an HTML report and tests) took 530 seconds when tasks ran one after another and 263 seconds with parallel tasks. Claude was not called in the 263-second run. This is one run each, so expect different numbers.

## Limits

- Tested only on Windows 11. There is code for macOS and Linux, but it has not been tried.
- Model names are set in `ork/config.py` and can be changed in `ork.json`. Your plan must give access to them.
- Use it only in projects you trust. Project checks and package install scripts run with your user rights.
- Your code is sent to the model providers you use. ork keeps untracked files such as `.env` and `*.pem` out, but files tracked by Git are included.
- ork does not commit or push for you.

Run the tests with `python -m unittest discover -v`. They use fake model commands and spend no quota.

## License

[MIT](LICENSE). This is an independent project, not affiliated with Anthropic, OpenAI or Google.
