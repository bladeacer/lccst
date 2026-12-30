# AGENTS.md

This file gives agents the rules and limits for work in the lccst repository.
Use this file with `SKILL.md`, the protocol specification, and `README.md`,
the user-facing documentation.

When sources conflict, use `SKILL.md` for protocol mechanics. Use `README.md`
for user-facing claims.

## Project Overview

lccst (Locust) is a deterministic workspace gatekeeper. It decomposes each
workspace change into isolated, test-verified, atomic Git commits.

The main deliverables are one MCP server (`src/index.ts`) and one protocol
specification (`SKILL.md`). The server contains the complete implementation in
one file.

## Documentation Style

Write documentation with the vendored `skills/simple-english/SKILL.md` rules.
Use Simplified Technical English (STE) and British English.

### Language Rules

- Use short sentences and active voice.
- Use one term for one concept throughout a document.
- Use `must` for a requirement. Do not use `should` for an optional rule.
- Put a condition before its command.
- Keep descriptive text separate from instructions.
- Use clear subjects. Replace an unclear `it` or `this` with a named object.
- Use British spellings, such as `behaviour`, `licence`, and `normalised`.
- Keep code, identifiers, commands, paths, and quoted errors unchanged.
- Use ASCII characters only. Do not use emojis or em-dashes.
- Limit text lines to 100 characters. Limit code-block lines to 120 characters.

## Canonical Commands

Use Makefile targets and `scripts/` helpers. Do not compose raw commands when
a project command already exists.

```bash
make build              # Bundle src/index.ts -> dist/index.js with esbuild and tsc.
make test               # Run all unit and integration tests.
make test_swarm         # Run swarm unit tests.
make test_telemetry     # Run telemetry MCP unit tests.
make test_picker        # Run benchmark picker unit tests.
make test_picker_tty    # Run benchmark picker tests in a pseudo terminal.
make test_report        # Run benchmark report and README table tests.
make test_bench_leak    # Check that the seeded documents hold no scoring terms.
make test_e2e           # Run telemetry end-to-end tests on real harnesses.
make test_mcp           # Run MCP integration tests.
make test_bench_run     # Check the expanded benchmark-run recipe of the Makefile.
make test_sanity        # Open the harness without a prompt, then close it.
make benchmark-free     # Pick a model, then run the full benchmark.
make bench-list         # List the models that the picker offers.
make bench-model        # Check that the harness offers the pinned model.
make benchmark-dryrun  # Test main and telemetry MCP connections.
make clean              # Remove dist/.
make help               # List all targets.
```

The benchmark picker drives `make benchmark-free`. It asks for a harness and a
model, then calls the target again with `BENCH_PICK=0` and the chosen values.
Set `BENCH_PICK=0` to skip the picker and pass `HARNESS`, `PROVIDER`,
`MODEL_NAME`, and `BENCH_MODEL_ID` on the command line.

The picker offers a model only when the model reads text, writes text, calls
tools, and costs nothing. It reads the price and the abilities of every model
from `https://models.dev/api.json`. It drops a router, because a router leaves
the report naming a model that never ran. It drops a family that its author
rejects for agentic work. Keep the router list and the family list in
`scripts/benchmark-picker.ts`.

The picker asks for the model in a fuzzy search when `fzf` is on the path. It
falls back to a numbered menu without `fzf`.

The picker starts a real model, so it refuses to run without a terminal. Set
`BENCH_ALLOW_PIPE=1` only when a script must choose a model. `make bench-list`
needs no terminal.

The run happens in a clean room outside the repository, under
`$(BENCH_TMP)/lccst-bench-$(AGENT_MODEL)`. The target checks that the harness
offers `BENCH_MODEL_ID`, because a harness that cannot resolve the model starts
a different one. The target seeds `SKILL.md`, `guide.md`,
`traps.md`, and `agent-prompt.md` into the clean room, and copies
`agent-prompt.md` to `AGENTS.md` so that the harness injects it. The rubric
stays in `playground/README.md`, which the run never copies, so the model
under test cannot read the scoring. The target
writes the run token to `prompt-token.txt` and to the last line of `AGENTS.md`.
The target then starts the harness in the foreground with the `BENCH_TASK`
prompt, so the user can steer the run. The harnesses open their terminal
interface and receive the task as the positional message of the `run`
subcommand; the run uses no headless subcommand. The run points the
configuration
directory of the harness at the clean room, and it starts a private server, so
the plugins, skills, agents, and servers of the user cannot change the
measurement. A background service of a user read the global configuration
document when it started, so a run must not attach to that service. The run also
points the state directory of the harness at the clean room through
`XDG_STATE_HOME`, and it names the model on the command line for Kilo, Kilo2,
and Kiro CLI. A harness restores the model that the user last chose for each
agent, and the restored model wins over the model in the configuration of a
run. A run that reads the
state directory of the user would measure the model of the user. A harness that
leaves with a non-zero status does not stop the target, because the settle
step and the report must still run. The target settles the token counts, writes
the report, removes the clean room, and refreshes the README table. A caller
can pass extra harness flags through `HARNESS_OPTIONS` and extra environment
variables through `BENCH_HARNESS_ENV`, so Kilo2 and a future harness accept
custom options without a recipe change.

Each run writes its own telemetry file, at
`artifacts/<run-token>/runtime-telemetry.json` inside the clean room. The
directory is keyed by the run token, so two runs can never share one file. The
harness passes the path in `LCCST_TELEMETRY_FILE`, and the report reads the
token-keyed file first and the legacy paths as fallbacks.

The scanner applies one file filter and one test command to both variants, and
it scores both with the same rubric. A run enters the README table only when
every phase holds a settled count, the host store confirms the model, the model
stated the run token, and the skill-guided variant passes all three subprojects.

Use `pnpm` version 9 or later. Pin the Node.js version in `.node-version`.

## Planning and verification skills

Use `../jh/SKILL.md` for planning, implementation, version suggestions, and
commit message suggestions. Use `../lccst/SKILL.md` for verification and commit
clustering. Read these paths directly when no skill is installed in the host.
A harness-installed skill or MCP server takes priority over the local files.

### Commit message conventions

These rules are the neutral starting point that the skills carry. A project
may add its own scopes and footers in its AGENTS.md, but it must keep these
rules.

Use Conventional Commits: `<type>(<scope>): <description>`.

- Keep the subject up to 72 characters. Start with a verb, end it without a
  full stop, and use British English.
- Choose the smallest honest type. A small docs, build, or tooling update gets
  `chore(docs)`, `chore(build)`, or `chore(tools)`, not `feat(docs)`. Reserve
  `feat` for a change that adds a capability for the user of the project.
- Never repeat the type as the scope. Write `docs: ...`, not `docs(docs)`.
  Omit the scope when it is plainly obvious, and use no scope when the change
  touches the whole repository.
- Name the scope from the scope table or the `commit.scopes` list that the
  project declares. Never invent a scope. A project with no table takes the
  top-level directory as the scope, and `config` for root config files.
- One component and one intent per commit. Split a change that touches two
  components into two commits. Explain why the change was needed. Never
  repeat what the diff shows.

### Suggesting a commit

Suggest a commit message. Do not run the commit yourself unless the user asks
for it, even when the change is complete and the tree holds the files. The
user reviews and confirms the message first.

After a user prompt that changes code, show `### <commit message>` for every
commit. One commit needs one heading, and it states why the scope fits. Several
commits need one heading each, with one staging-and-commit line per commit,
chained in order with `&&`, so a failed step stops the chain. Use the VCS that
the project uses.

Before the suggestions, run `git status --short` and read every unstaged
modification, staged entry, and untracked file. Put every path the change
produced into exactly one commit, including regenerated artifacts, so a run of
the chain leaves no work behind. A path that predates the change and is
unrelated stays out of the chain, and the suggestions name it as left alone.
Regenerated artifacts ride with the commit that triggers them.

## One Commit At A Time

Do the work for one commit only.
Stop when that work is complete.
Give the commit message in a fenced block.
State the version bump level (major, minor, patch) per the version policy in `SKILL.md`.
Wait for the user before you start the next change.

## Deliverable Tiers

The `/compliance` tool checks two deliverable tiers.

### Must-have deliverables

These items block a commit:

- Add unit tests next to every functional module. Run `make test`. All tests
  must pass.
- Add docstrings to every public export, class, and function.

Match test and docstring size to the module. Test public behaviour. Do not test
trivial internals. Do not add scaffolding unless the domain requires it.

### Nice-to-have deliverables

These items do not block a commit for an internal-only change:

- Add API documentation in `docs/api-docs/`.
- Add a changelog entry in `docs/changelogs/`.
- Examine licence compatibility. Stop when copyleft code conflicts with the
  MIT licence.

## Changelog Convention

Store each version changelog in `docs/changelogs/lccst-<version>.md`. Add the
file to `docs/changelogs/index.md`.

Use the Ada_CRDT structure:

1. Start with `### lccst <version>`.
2. Add the release date in the existing italic format.
3. Add one summary line.
4. Add relevant sections: `## Correctness`, `## Consistency`,
   `## New Features`, `## Breaking Changes`, and `## Version`.

Add a changelog entry for every behaviour change. State breaking changes
explicitly.

## Version Bumping

Run the version command with a semantic version:

```bash
pnpm run bump <major.minor.patch>
```

The command updates `package.json`, `src/index.ts`, `dist/index.js`,
`tests/init_handshake.test.ts`, the telemetry MCP files, and `SKILL.md`
metadata. Run `make build` after the command.

## MCP Server

The server exposes eleven tools:

- `init`: Map project conventions and examine the environment.
- `audit`: Scan workspace diffs and give a commit plan.
- `swarm`: Run the discovery, clustering, testing, and commit loop.
- `tooling`: List Makefile targets, script helpers, and package scripts.
- `lint`: Run lint. Use the Makefile target first, then the manifest fallback.
- `format`: Run the project format command.
- `test`: Run the project test command.
- `build`: Run the project build command.
- `verify`: Run the full quality gate: format, lint, test, and build.
- `compliance`: Audit must-have and nice-to-have deliverables.
- `version`: Report the current lccst version.

The `lccst` server is registered in `opencode.jsonc`. It is disabled by
default (`enabled: false`). In benchmark playgrounds, it stays disabled. Only
`lccst-telemetry` is active there.

## Code Layout

```text
src/index.ts          MCP server and swarm helpers in one file
scripts/              Version bump, test runners, and benchmark aggregation
tests/                JSON-RPC integration test payloads
playground/           Benchmark harness and agent sandboxes
docs/changelogs/      Per-version changelogs and the index
```

## Committing Changes

The shared planning section in this file states the commit message rules and
the suggestion flow. lccst adds these project rules:

- Name the scope of the component that the change serves, such as `audit`,
  `swarm`, or `telemetry`.
- Use no scope when the change touches the whole repository.

### One Commit At A Time

Do one thing in a commit. Split the rest into another commit.
Solve the problem in the task. Never solve the next task.
Keep the diff small. A large diff hides a large defect.
Commit no secret and no `.env` file.

### Editing SKILL.md

When editing `SKILL.md`:
- Keep the skill focused on behaviour, not implementation details.
- Prefer concise instructions over prose.
- Test the skill in Bare Skill Mode before committing.
- Update `README.md` when the skill gains a new capability.
- Do not hardcode language-specific commands unless the codebase does.
- Add a parity test when the skill gains a new feature.

## Structural Invariants

- Keep one file focused on one domain. `src/index.ts` is the exception because
  it contains the complete MCP server and swarm helpers.
- Use strict TypeScript. Do not use `any`, unchecked casts, or disabled type
  checks unless the language or host makes them unavoidable.
- Use hermetic lockfiles and workspace runners: `pnpm`, `uv`, `cargo`, and
  `go`.
- Do not create commands that already exist as Makefile targets, scripts, or
  package scripts. Use `/tooling` or `make help` before writing a command.
- Remove temporary files created during the task before `git status`.
