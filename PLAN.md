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
