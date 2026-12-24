# PLAN

lccst is a deterministic workspace gatekeeper at 4.10.0. The tests run with
`make test`, and the benchmark picker drives the model runs of the
playground. This plan scopes the picker to opencode, fixes the model
picker, and states the maintainer benchmark runs that this release needs.

## v4.10.0

### feat(benchmark): Fix the model picker

Files:
- edit `scripts/benchmark-picker.ts`
- edit `scripts/test-benchmark-picker.ts`
- edit `Makefile`

Check: make test_picker

- [x] Keep the picker scoped to the `opencode` harness, because kilo2 lists
  no free model endpoints, and drop the kilo and kiro-cli entries.
- [x] Filter the models of the `openrouter` provider out of every harness
  list, because an openrouter entry routes the request to a different
  upstream model than the one the menu showed.
- [x] Distinguish the opencode v1 model list from the opencode v2 model list,
  so a run records which flavour produced the model, and the menu does not
  offer one entry that resolves to the other flavour's provider.
- [x] Cover the opencode-only scope, the openrouter filter, and the v1/v2
  distinction in `scripts/test-benchmark-picker.ts`.

### fix(benchmark): Isolate the harness data directory in the clean room

Files:
- edit `Makefile`
- edit `scripts/test-bench-connection.ts`
- edit `scripts/test-bench-run.py`

Check: make test_picker

- [ ] Add `BENCH_HARNESS_DATA ?= XDG_DATA_HOME=$(BENCH_WORKSPACE)/harness-data`
  next to `BENCH_HARNESS_STATE`, and pass it in every session command. A
  harness that restores the last used model reads it from the data directory,
  so a run must not read the data directory of the user.
- [ ] Create `harness-data` in the workspace in `benchmark-run`, next to
  `harness-config` and `harness-state`.
- [ ] Set `XDG_DATA_HOME` in the environment of `resolveModelId` in
  `scripts/test-bench-connection.ts`. The check wrote its sessions into the
  data directory of the user, and the restored model there then leaked into
  later runs.
- [ ] Cover in `scripts/test-bench-run.py` that the session command carries
  `XDG_DATA_HOME` and that it points inside the workspace.

### feat(benchmark): Run every benchmark session without user input

Files:
- edit `Makefile`
- edit `scripts/test-bench-run.py`

Check: make test_bench_run

- [x] Run the opencode sessions with `opencode run` instead of the terminal
  interface. The terminal interface parks on the screen after the reply, and
  the user must press Ctrl-C to reach the next session. `opencode run` prints
  the reply and leaves, so a run needs no user input.
- [x] Pass the task as the positional message of `opencode run`, because the
  subcommand reads no `--prompt` flag.

### test(benchmark): Run the maintainer benchmark campaign

Check: make test_bench_setup

- [ ] The maintainer runs the benchmark campaign for v4.10.0 with
  `make benchmark-free`, and the report lands in the committed benchmark
  files. This item blocks the changelog below and stays unchecked until the
  maintainer runs it.

### docs(changelog): Extend the v4.10.0 changelog

Files:
- edit `docs/changelogs/v4.10.0.md`
- edit `package.json`
- edit `src/index.ts`
- edit `SKILL.md`
- edit `dist/index.js` (rebuild)

Check: make test

- [ ] Blocked by the benchmark item above. Extend
  `docs/changelogs/v4.10.0.md` with the picker fixes,
  run `pnpm run bump`, and rebuild the bundle.
