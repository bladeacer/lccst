![Logo Poster](./logo-poster.png)

# lccst (Locust)

lccst groups changed files into verified, atomic Git commits. It keeps each
commit focused on one domain and runs the project tests before the commit.

> "Swarming your messy diffs before they reach production."

jh is a separate skill that plans work in `PLAN.md`, implements the planned
items, and suggests versions and commit messages. Use jh alone when you need
bounded planning. See the [jh repository](https://github.com/bladeacer/jh).
Use both skills when you need planning and verification in one loop.

## Quick start

lccst works in two modes. Load `SKILL.md` as a bare skill, or connect the MCP
server. Both modes use the same eleven commands.

Copy `SKILL.md` into the skill folder for your harness, then start the harness:

| Harness | Action |
| --- | --- |
| DeepSeek Harness | `dsh tui`, then use `/lccst` |
| Claude Code | `claude`, then use `/lccst` |
| Hermes | `hermes`, then use `/lccst` |
| OpenCode v1 or v2 | `opencode`, then use `/lccst` |
| Pi | `pi`, then use `/skill:lccst` |

Then ask: `Audit the active diff.` lccst returns a short cluster plan. Use
`/swarm` to stage, test, and commit each cluster. For other install options,
see [Installation](#installation).

## What each skill does

lccst verifies workspace changes and clusters them into atomic commits. Use
lccst alone when you need a test-verified commit plan without a plan file.

jh plans work in `PLAN.md`. It implements the listed items, runs the checks,
suggests versions, and clears finished versions into changelogs. Use jh alone
when you need bounded planning and implementation.

Use both skills for the full loop. jh scopes and implements the work. lccst
verifies the result and clusters the commits. The cross-calls below keep the
loop in one reply chain.

## Working with jh

lccst verifies changes and asks jh for plan audits and commit intent. jh asks
lccst for project context and the quality gate. Each cross-call makes one hop.

`SKILL.md` holds the call map. `/init` reads jh `/version`. `/audit`,
`/verify`, and `/compliance` ask jh for an audit-only `/check`. `/swarm`
previews jh `/plan`, `/check`, and `/clear`. `/version` reports both tool
versions without a cross-call. `/tooling`, `/lint`, `/format`, `/test`, and
`/build` stay local. Each cross-call passes a `caller` marker and a `callDepth`
of `1`. A callee never calls back at that depth. Without jh, each call is a
no-op and the reply keeps its local fields.

Both repos dogfood lccst and jh during development.

## Installation

Install the skill, the MCP server, or both. After any install, follow
[Harness setup](#harness-setup).

### Skill

- `npx`: `npx skills add bladeacer/lccst` needs Node.js 22.20 or newer. It
  writes `.agents/skills/lccst/` and links the agents it finds. Use `-a` to pick
  agents. DeepSeek Harness needs a manual copy.
- `Release`: Save `SKILL.md` from the
  [releases page](https://github.com/bladeacer/lccst/releases) as
  `.agents/skills/lccst/SKILL.md`.
- `Manual`: Give the harness the text of `SKILL.md`, for example
  `claude "Review the active git diff using the parameters in ./SKILL.md"`.

### MCP server

- `Release`: Download the bundle from the releases page. No build is needed.
- `Source`: `git clone --depth 1 https://github.com/bladeacer/lccst`, then
  `cd lccst && pnpm install && pnpm run build`.

Register the absolute path to `dist/index.js` as shown below.

### Harness setup

Use `.agents/skills/lccst/SKILL.md` as the shared skill file. OpenCode, Hermes,
Pi, and DeepSeek Harness read it. Claude Code needs a copy or symlink in
`.claude/skills/lccst/`. Replace `<path>` with the absolute path to
`dist/index.js`.

| Harness | Native skill file | MCP config | Invoke |
| --- | --- | --- | --- |
| DeepSeek Harness | `.dsh/skills/lccst/SKILL.md` | Cordis patch YAML | `/lccst` |
| Claude Code | `.claude/skills/lccst/SKILL.md` | `.mcp.json` | `/lccst` |
| Hermes | `.hermes/skills/lccst/SKILL.md` | `~/.hermes/config.yaml` | `/lccst` |
| OpenCode v1 | `.opencode/skill/lccst/SKILL.md` | `opencode.jsonc` | `/lccst` |
| OpenCode v2 | `.opencode/skills/lccst/SKILL.md` | `opencode.jsonc` | `/lccst` |
| Pi | `.pi/skills/lccst/SKILL.md` | `.pi/mcp.json` | `/skill:lccst` |

**Claude Code** - `.mcp.json`. Approve the project server once:

```json
{"mcpServers":{"lccst":{"type":"stdio","command":"node","args":["<path>"]}}}
```

CLI: `claude mcp add --scope project lccst -- node <path>`.

**Hermes** - `~/.hermes/config.yaml`. Run `hermes skills trust` once:

```yaml
mcp_servers:
  lccst:
    command: node
    args: ["<path>"]
```

CLI: `hermes mcp add lccst --command node --args <path>`. Put `--args` last.

**OpenCode v2** - `opencode.jsonc` or `.opencode/opencode.jsonc`:

```jsonc
{
  "mcp": {
    "servers": {
      "lccst": { "type": "local", "command": ["node", "<path>"] }
    }
  }
}
```

**OpenCode v1** - same files. The server name sits directly under `mcp`:

```jsonc
{
  "mcp": {
    "lccst": { "type": "local", "command": ["node", "<path>"], "enabled": true }
  }
}
```

Both versions: `opencode mcp add lccst -- node <path>`. V2 writes the project
config. Non-interactive V1 writes the global config. V2 reads the plural skill
folder. Early V1 reads the singular folder. Later V1 builds read both.

**Pi** - `.pi/mcp.json`. Trust the project first:

```json
{"mcpServers":{"lccst":{"command":"node","args":["<path>"]}}}
```

CLI: `pi mcp add -l lccst -- node <path>`. Load the skill with `/skill:lccst`.

**DeepSeek Harness** - start with `dsh tui` or `npx @deepseek-ai/dsh web`.
Add one client plugin entry to a Cordis patch YAML:

```yaml
- insert:
    - id: lccst
      name: '@deepseek-ai/dsh-mcp-client'
      config:
        serverName: lccst
        transport: stdio
        command: node
        args: ["<path>"]
```

### From another project's AGENTS.md

An agent in a sibling project can invoke lccst without a host install. Point
that project's `AGENTS.md` at `../lccst/SKILL.md` for verification and commit
clustering, and at `../jh/SKILL.md` for planning, implementation, and version
and commit message guidance. Read those local paths when no skill loader is
available. A harness-installed skill or MCP server takes priority over the
local files. Adjust the paths when the projects sit elsewhere on the disk.
`adacovex` and `Ada_CRDT` (my other projects) this same setup for sibling work.

## Commands

The MCP server exposes the same eleven commands as the skill. The host tools
use the names without the slash prefix.

| Command | Arguments | What it does |
| --- | --- | --- |
| **`init`** | path, mode | Map project conventions and check the environment. |
| **`audit`** | path, mode | Scan the diff and give a short cluster plan. |
| **`swarm`** | path, mode, dryRun, abort | Stage, test, and commit each cluster. |
| **`tooling`** | path | List Makefile targets, `scripts/` helpers, and package scripts. |
| **`lint`** | path, mode, dryRun | Run the lint command. |
| **`format`** | path, mode, dryRun | Run the format command. |
| **`test`** | path, mode, dryRun | Run the test command. |
| **`build`** | path, mode, dryRun | Run the build command. |
| **`verify`** | path, mode, dryRun | Run format, lint, test, and build. |
| **`compliance`** | path | Audit the must-have and nice-to-have deliverables. |
| **`version`** | none | Report the lccst version. |

The server also registers a `swarm` prompt that returns the SKILL.md content
for the active workspace. This prompt is for Bare Skill Mode.

## Commit intent

`/audit` and `/swarm` build one commit message per cluster. When `PLAN.md`
exists, they read the active `###` feature heading as the commit theme. Without
a plan, they infer the theme from the diff. Each top-level directory forms one
commit, with the directory name as the scope. Root config files use the
`config` scope. `scripts/` uses the `test` scope. Markdown files use the `docs`
scope. Commits run in this order: config, implementation, tests, docs.

Each commit runs the declared test command. An intermediate commit never leaves
a failing test. For commit message wording, lccst follows the jh standard when
jh is installed. Without jh, lccst suggests a conventional commit subject.

## Runtime Modes

### Bare Skill Mode

Load `SKILL.md` directly into the model context. The model follows the rules
manually. This mode needs no server, dependencies, or background processes.

### MCP Server Mode

The server at `src/index.ts` builds to `dist/index.js`. It exposes the commands
as MCP tools. The skill runs on its own. The server is an optional programmatic
front end.

Every path-taking tool accepts `path` (default `.`). Absolute paths stay as they
are. `~` expands to `$HOME`. Set `LCCST_WORKSPACE` to override the workspace
root. The state-changing tools (`init`, `audit`, `swarm`, `lint`, `format`,
`test`, `build`, `verify`) also accept `mode` (`strict` or `lean`, default
`strict`). The server records and echoes the mode. The caller enforces it.

- `dryRun`: accepted by `/swarm`, `/verify`, `/lint`, `/format`, `/test`, and
  `/build`. It reports the action without running it.
- `abort`: accepted by `/swarm` only. It clears an interrupted state file.

See `src/index.ts` for implementation details.

The server detects the platform once, before the first command, and chooses
the shell:

- Windows without WSL, MSYS, or Git Bash: PowerShell for `.sh` scripts.
- Unix-like systems: bash for `.sh` scripts.
- Python, TypeScript, and Node scripts run with their native runtimes.

The server searches `scripts/` for helpers whose base name matches the command
or its plural (`scripts/<command>` or `scripts/<commands>`). A helper counts
when it is executable or has a `.sh`, `.py`, `.js`, `.ts`, `.mjs`, or `.cjs`
extension. The server does not search `tools/`, `bin/`, or `script/`.

## Tooling Ladder

The ladder checks task runners before manifests. A runner wins only when its
file declares the command. A runner file that declares no command is skipped:

```bash
# Task runners (checked first):
- Makefile: make <command>
- mise.toml: mise run <command>
- justfile: just <command>
- Taskfile.yml: task <command>

# Language manifests (checked second):
- pyproject.toml: uv run pytest / uv run ruff format / uv run ruff check
- Cargo.toml: cargo test / cargo fmt / cargo clippy / cargo build
- go.mod: go test ./... / gofmt -l . / go vet ./... / go build ./...
- package.json: pnpm test / pnpm run format / pnpm run lint / pnpm run build
- Makefile: make test / make lint / make build
- CMakeLists.txt: ctest / cmake --build .
```

When no runner or manifest declares a command, the server checks the lockfiles,
then the `package.json` scripts, and then the `scripts/` helpers.

## Structural Invariants

The protocol enforces three invariants on every change. The server checks the
first two and runs the project's own test command for the third. The caller
owns the commit boundary.

- Single responsibility. Keep one file focused on one domain. A cohesive
  multi-method interface is allowed when its methods share one responsibility.
  `src/index.ts` is the exception because it holds the whole MCP server and
  swarm helpers.
- Cohesion. Locality Clustering groups changed files by their top-level
  directory so each commit rolls back cleanly. Two files in one directory form
  one cluster. One domain split across directories forms two clusters.
- Strict test verification. No functional change reaches a commit without a
  passing test. The server runs the project's own test command and reports a
  failure as a defect, never as a pass.

## Core Philosophy

- UNIX philosophy over framework. One skill file and one server file. Do not
  add scaffolding the domain does not justify.
- User conventions first. Existing patterns, manifest commands, and explicit
  preferences win. Atomic hunk isolation, the Tooling Ladder, and test-pass
  verification are fixed rules.
- Quality over velocity. Structural integrity and complete test verification
  beat speed. Token discipline applies to output, not internal reasoning.
- Granularity over convenience. Locality Clustering gives a clear, reversible
  history. Hunk-level isolation is the duty of the caller with `git add -p`, in
  Bare Skill Mode and in host-tool mode alike.
- Proportional defence. Add validation, rate limiting, and caching only where
  module exposure justifies them. Do not invent attack or load scenarios.
- Ecosystem-native discovery. LSP, Tree-sitter, and native test runners trace
  side effects. The Tooling Ladder prefers project scripts over bare binaries.
- Spend tokens on tests, typing, and the Tooling Ladder, not on boilerplate.

## Changelogs

Release notes live in [`docs/changelogs/`](docs/changelogs/index.md). Each
version adds an entry for every behaviour change.

## Development

Read `AGENTS.md` for build/test commands, deliverable tiers, and structural invariants.

| Tool | Version | Purpose |
|------|---------|---------|
| pnpm | >= 9 | Package manager |
| TypeScript | >= 5.4 | Compiling engine source |
| Node.js | >= 20 | Runtime |

```bash
pnpm run build           # Bundle deps + source -> dist/index.js
pnpm run test            # Run all tests
pnpm run test:swarm      # Swarm library unit tests only
pnpm run test:telemetry  # Telemetry MCP unit tests only
pnpm run test:picker     # Benchmark picker unit tests only
pnpm run test:e2e        # Telemetry end-to-end tests on real harnesses
pnpm run test:mcp        # MCP server integration tests only
pnpm run bench:list      # Models that the benchmark picker offers
pnpm run bump 1.0.0      # Bump version across all files
```

The end-to-end test starts a real harness with a real model, so it needs a
network connection. Set `E2E_HARNESS` or `LCCST_E2E_MODEL` to narrow the run.

Benchmarking has its own dependencies -- see [`playground/README.md`](playground/README.md).

## Playground and Evaluation

The playground is a clean-room environment for testing and evaluating the lccst
protocol alongside jh with different AI models and configurations. It provides
a standard way to measure implementation quality, test coverage, and code
structure across two reference projects. Each run covers four variants:
`plain`, `jh`, `lccst`, and `jh-lccst`. The score table compares `plain` with
`jh + lccst`. The report lists `jh` and `lccst` in an overview without a
score, because those columns hold one skill each.

```bash
make benchmark-free     # Select a free model and run the eight-session evaluation
make bench-list         # List the models that the picker offers
```

### fzf picker integration

The picker lists the models available from each supported harness and presents
a fuzzy search interface. Type part of a model name and press Enter to select
one. Without `fzf`, the picker asks for a filter and a number instead. A model
is offered only when its provider names a supported harness and when it
supports tool calling, text input, and text output. Models of other providers,
such as `openrouter/...`, stay out. The run happens in an isolated clean room
outside the repository.

The picker needs a terminal, because the evaluation runs actual models and
consumes tokens. Set `BENCH_ALLOW_PIPE=1` to allow scripts to choose models
without a terminal.

### Evaluation Process

1. The evaluation measures the model it selects.

The run checks that the harness offers the model before building the clean room,
and it gives the harness its own configuration directory (under `/tmp`). This
ensures the model under test cannot be influenced by the user's plugins, skills,
agents, or servers. The run also gives the harness its own state directory to
isolate the model choice.

2. The evaluation measures the prompt it receives.

The instructions include a unique token that the model must state in its first
reply. This proves the model read and processed the full prompt.

3. Standardized measurement.

The evaluation applies the same file filters and test commands to every
implementation. A test failure is a valid measurement. A test run that cannot
start, times out, or contains no tests is an error and never scores as a pass.

4. Clean-room isolation.

The playground seeds both skill documents (`SKILL.md` for lccst and
`jh-SKILL.md` for jh), the guide, the traps, and the task prompt into the
clean room. The evaluation rubric (stated in `playground/README.md`) never
reaches the clean room, so the model under test cannot see the scoring
criteria.

5. Comprehensive reporting.

Every report includes the harness version, token counts for each phase, model
identifier confirmation, toolchain versions, and test results. A run that fails
any validation stays on disk for inspection and is excluded from the summary
table.

6. How runtime tokens are measured.

A model cannot read its own token usage, so the `lccst-telemetry` MCP server
measures it. The model marks the end of each phase, and the settle step then
reads the token counts of every model turn of that phase from the store of
the harness that ran it. The reader names no harness, so the same
server measures `opencode` and `kilo`.

The server checks the workspace before it records a phase. A call that arrives
before the phase holds its directory and its manifest records nothing, and a
second call for the same phase corrects the end of that phase. A call that
came too early therefore costs one more call, and it never costs a phase.

Every run before `v3.7.0` used counts that the model under test supplied, so
those Agent Runtime Tokens (ART) figures were estimates. The old findings are
removed. The table below fills again after the next benchmark run.

The scanner changed after the first `v3.7.0` run, so the file token counts and
the robustness scores of a new report are not comparable with the removed
reports. A report that predates the change counted the test files of one
variant and not the other.

### Benchmark Results

> **Legend:** ART stands for Agent Runtime Tokens. A negative ART overhead
> (e.g. `-12%`) means the skill-guided variant used fewer runtime tokens than
> the plain variant -- token savings gained by avoiding repetitive
> error-fix cycles. FCT (File Context Tokens) is the context overhead of the
> files the model reads.

<!-- BENCHMARK_RESULTS_START -->

### 3-Project Matrix

#### opencode/opencode/glm-5.3-flash-free: skill version v4.8.0

| Provider | Harness | Harness Version | Model | Skill Layer | Context Tools (MCP) | Subproject | Plain Score | Skill-Guided | Test Status | FCT (Plain) | FCT (Guided) | ART (Plain) | ART (Guided) |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `opencode` | **opencode** | `v2.2.7` | `glm-5.3-flash-free` | `v4.8.0` | `lccst-telemetry` | **python-http-server** | 50/100 | **83/100** | PASSED | 1,331 | 1,290 | 77,742 | 99,820 |
| `opencode` | **opencode** | `v2.2.7` | `glm-5.3-flash-free` | `v4.8.0` | `lccst-telemetry` | **react-timer** | 100/100 | **100/100** | PASSED | 628 | 723 | 327,706 | 157,965 |
| `opencode` | **opencode** | `v2.2.7` | `glm-5.3-flash-free` | `v4.8.0` | `lccst-telemetry` | **go-login-crud** | 100/100 | **100/100** | PASSED | 2,164 | 2,486 | 446,754 | 291,037 |
| **Summary** | | | | | **Workspace Totals / Avg** | **83/100** | **94/100** | **3/3 Passed** | **4,123** | **4,499** | **852,202** | **548,822** |

> **Highest ART subproject:** `go-login-crud` consumed the most guided runtime
> tokens.
> **Highest FCT subproject:** `go-login-crud` consumed the most guided FCT
> tokens.
> Skill-guided implementation used **+9%** more FCT and **-36%** more ART
> compared to plain implementation across the workspace suite.

#### opencode/opencode/deepseek-v4.1-flash-free: skill version v4.7.0

| Provider | Harness | Harness Version | Model | Skill Layer | Context Tools (MCP) | Subproject | Plain Score | Skill-Guided | Test Status | FCT (Plain) | FCT (Guided) | ART (Plain) | ART (Guided) |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `opencode` | **opencode** | `v2.2.1` | `deepseek-v4.1-flash-free` | `v4.7.0` | `lccst-telemetry` | **python-http-server** | 50/100 | **83/100** | PASSED | 1,452 | 1,467 | 205,090 | 133,379 |
| `opencode` | **opencode** | `v2.2.1` | `deepseek-v4.1-flash-free` | `v4.7.0` | `lccst-telemetry` | **react-timer** | 74/100 | **96/100** | PASSED | 536 | 702 | 120,017 | 134,514 |
| `opencode` | **opencode** | `v2.2.1` | `deepseek-v4.1-flash-free` | `v4.7.0` | `lccst-telemetry` | **go-login-crud** | 100/100 | **100/100** | PASSED | 2,241 | 2,494 | 896,206 | 886,937 |
| **Summary** | | | | | **Workspace Totals / Avg** | **75/100** | **93/100** | **3/3 Passed** | **4,229** | **4,663** | **1,221,313** | **1,154,830** |

> **Highest ART subproject:** `go-login-crud` consumed the most guided runtime
> tokens.
> **Highest FCT subproject:** `go-login-crud` consumed the most guided FCT
> tokens.
> Skill-guided implementation used **+10%** more FCT and **-5%** more ART
> compared to plain implementation across the workspace suite.

#### opencode/opencode/hy4-flash-free: skill version v4.8.0

| Provider | Harness | Harness Version | Model | Skill Layer | Context Tools (MCP) | Subproject | Plain Score | Skill-Guided | Test Status | FCT (Plain) | FCT (Guided) | ART (Plain) | ART (Guided) |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `opencode` | **opencode** | `v2.3.0` | `hy4-flash-free` | `v4.8.0` | `lccst-telemetry` | **python-http-server** | 83/100 | **83/100** | PASSED | 725 | 1,015 | 186,235 | 185,903 |
| `opencode` | **opencode** | `v2.3.0` | `hy4-flash-free` | `v4.8.0` | `lccst-telemetry` | **react-timer** | 74/100 | **100/100** | PASSED | 555 | 757 | 401,659 | 326,963 |
| `opencode` | **opencode** | `v2.3.0` | `hy4-flash-free` | `v4.8.0` | `lccst-telemetry` | **go-login-crud** | 100/100 | **100/100** | PASSED | 2,322 | 2,159 | 567,125 | 957,491 |
| **Summary** | | | | | **Workspace Totals / Avg** | **86/100** | **94/100** | **3/3 Passed** | **3,602** | **3,931** | **1,155,019** | **1,470,357** |

> **Highest ART subproject:** `go-login-crud` consumed the most guided runtime
> tokens.
> **Highest FCT subproject:** `go-login-crud` consumed the most guided FCT
> tokens.
> Skill-guided implementation used **+9%** more FCT and **+27%** more ART
> compared to plain implementation across the workspace suite.


#### Benchmark Summary

| Metric | `opencode-opencode-glm-5.3-flash-free` | `opencode-opencode-deepseek-v4.1-flash-free` | `opencode-opencode-hy4-flash-free` |
| --- | --- | --- | --- |
| Harness | opencode | opencode | opencode |
| Harness version | v2.2.7 | v2.2.1 | v2.3.0 |
| Plain score | 83/100 | 75/100 | 86/100 |
| Guided score | 94/100 | 93/100 | 94/100 |
| Plain FCT | 4,123 | 4,229 | 3,602 |
| Guided FCT | 4,499 | 4,663 | 3,931 |
| FCT overhead | +9% | +10% | +9% |
| Plain ART | 852,202 | 1,221,313 | 1,155,019 |
| Guided ART | 548,822 | 1,154,830 | 1,470,357 |
| ART overhead | -36% | -5% | +27% |
| Tests passed | 3/3 | 3/3 | 3/3 |

#### Token Efficiency

* **`opencode-opencode-glm-5.3-flash-free`** was the most token-efficient
  overall (+9% FCT, -36% ART overhead) but scored 94/100 (weakest:
  python-http-server at 83/100).

* **`opencode-opencode-deepseek-v4.1-flash-free`** scored 93/100 (weakest:
  python-http-server at 83/100) with +10% FCT and -5% ART overhead.

* **`opencode-opencode-hy4-flash-free`** scored 94/100 (weakest:
  python-http-server at 83/100) with +9% FCT and +27% ART overhead.

Across all runners, `go-login-crud` remained the most resource-intensive
subproject.

#### Least Token Usage

`opencode-opencode-glm-5.3-flash-free` consumed the fewest tokens overall
(1,409,646): 4,123 plain FCT, 4,499 guided FCT, 852,202 plain ART, and 548,822
guided ART.

#### Overall Top Models

| Rank | Agent-Model | Plain Score | Guided Score | FCT Overhead | ART Overhead | Verdict |
| ---: | :--- | :---: | :---: | :---: | :---: | :--- |
| 1 | `opencode-opencode-glm-5.3-flash-free` | 83/100 | 94/100 | +9% | -36% | Best overall |
| 2 | `opencode-opencode-deepseek-v4.1-flash-free` | 75/100 | 93/100 | +10% | -5% | Strong contender |
| 3 | `opencode-opencode-hy4-flash-free` | 86/100 | 94/100 | +9% | +27% | Strong contender |

### 2-Project Matrix

#### my-endpoint/kilo2/glm-5.3-flash: skill version v4.11.0

| Provider | Harness | Harness Version | Model | Skill Layer | Context Tools (MCP) | Subproject | Plain Score | Skill-Guided | Test Status | FCT (Plain) | FCT (Guided) | ART (Plain) | ART (Guided) |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `my-endpoint` | **kilo2** | `v0.0.0-v2-393` | `glm-5.3-flash` | `v4.11.0` | `lccst-telemetry` | **python-http-server** | 66/100 | **83/100** | PASSED | 1,268 | 1,125 | 90,930 | 408,329 |
| `my-endpoint` | **kilo2** | `v0.0.0-v2-393` | `glm-5.3-flash` | `v4.11.0` | `lccst-telemetry` | **go-login-crud** | 89/100 | **100/100** | PASSED | 2,435 | 2,490 | 260,290 | 1,142,997 |
| **Summary** | | | | | **Workspace Totals / Avg** | **78/100** | **92/100** | **2/2 Passed** | **3,703** | **3,615** | **351,220** | **1,551,326** |

> **Highest ART subproject:** `go-login-crud` consumed the most guided runtime
> tokens.
> **Highest FCT subproject:** `go-login-crud` consumed the most guided FCT
> tokens.
> Skill-guided implementation used **-2%** more FCT and **+342%** more ART
> compared to plain implementation across the workspace suite.


#### Benchmark Summary

| Metric | `my-endpoint-kilo2-glm-5.3-flash` |
| --- | --- |
| Harness | kilo2 |
| Harness version | v0.0.0-v2-393 |
| Plain score | 78/100 |
| Guided score | 92/100 |
| Plain FCT | 3,703 |
| Guided FCT | 3,615 |
| FCT overhead | -2% |
| Plain ART | 351,220 |
| Guided ART | 1,551,326 |
| ART overhead | +342% |
| Tests passed | 2/2 |

#### Token Efficiency

* **`my-endpoint-kilo2-glm-5.3-flash`** was the most token-efficient overall
  (-2% FCT, +342% ART overhead) but scored 92/100 (weakest: python-http-server
  at 83/100).

Across all runners, `go-login-crud` remained the most resource-intensive
subproject.

#### Least Token Usage

`my-endpoint-kilo2-glm-5.3-flash` consumed the fewest tokens overall
(1,909,864): 3,703 plain FCT, 3,615 guided FCT, 351,220 plain ART, and 1,551,326
guided ART.

#### Overall Top Models

| Rank | Agent-Model | Plain Score | Guided Score | FCT Overhead | ART Overhead | Verdict |
| ---: | :--- | :---: | :---: | :---: | :---: | :--- |
| 1 | `my-endpoint-kilo2-glm-5.3-flash` | 78/100 | 92/100 | -2% | +342% | Best overall |

See [`model-ranking.md`](model-ranking.md) for the full ranking of all benchmark runs.

> Only benchmark runs which perform well enough are included


<!-- BENCHMARK_RESULTS_END -->


