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

You need Windows 11, Python 3.11+, Git, and these CLIs signed in with your own accounts:

- [Codex CLI](https://github.com/openai/codex) (`codex`)
- [Antigravity](https://antigravity.google) CLI (`agy`)
- [Claude Code](https://claude.com/claude-code) (`claude`)

```text
git clone https://github.com/alacran-8/alacran-claude-gpt-gemini
```

Add the `bin` folder of the clone to your PATH, then run this inside a project:

```text
ork kontrol
```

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
