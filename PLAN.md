# PLAN

## v4.10.0

### tests(integration): Verify jh invocation mappings

Files:
- edit `SKILL.md`
- edit `README.md`
- create `scripts/test-cross-skill.ts`
- edit `package.json`

Check: pnpm run test:cross

- [x] Export one map of lccst commands to jh commands from the server.
- [x] Parse the mapping table in SKILL.md and compare it with that map.
- [x] Check each mapped command against the jh command list.
- [x] Fail the test when the doc and the map drift.
- [x] Test the audit-only arguments used for calls into jh.
- [x] Keep local commands free of jh calls.

### docs(protocol): Support other version control systems

Files:
- edit `SKILL.md`

- [ ] Replace Git-only wording with VCS-neutral wording.
- [ ] Name jj, Mercurial, Subversion, and Fossil as supported systems.

### refactor(vcs): Implement VCS adapters

Files:
- edit `src/index.ts`
- edit `scripts/test-swarm-unit.ts`

- [ ] Detect jj, hg, svn, and fossil in the workspace.
- [ ] Read workspace changes from the detected system.
- [ ] Add a unit test for each adapter.

### feat(swarm): Delegate planning to jh

Files:
- edit `SKILL.md`
- edit `src/index.ts`
- edit `scripts/test-cross-skill.ts`

- [x] Invoke jh plan, check, and clear from swarm when jh is available.
- [x] Keep swarm usable without jh.
- [x] Test both the delegated and local paths.

### docs(integration): Map cross-command calls to jh

Files:
- edit `SKILL.md`
- edit `README.md`

- [x] Let `/init` read jh `/version` for plan and version context.
- [x] Let `/audit` call jh `/check` in audit-only mode.
- [x] Keep `/swarm` delegation to jh plan, check, and clear.
- [x] Let `/verify` end with jh `/check` in audit-only mode.
- [x] Let `/compliance` call jh `/check` in audit-only mode.
- [x] Report both tool versions in `/version` without a cross-call.
- [x] Keep `/tooling`, `/lint`, `/format`, `/test`, and `/build` local.
- [x] Treat jh calls as no-ops when jh is not installed.
- [x] Pass a caller marker or call-depth flag in MCP mode.
- [x] Keep the audit-only call strict and never re-invoke `/verify`.
- [x] Use one-hop calls and never call a command that calls back.

### docs(synergy): Document cross-skill boundaries and invocations

Files:
- edit `README.md`

- [x] State that lccst is a deterministic gatekeeper for verification.
- [x] Keep planning and commit-message guidance in jh.
- [x] Explain that lccst swarm can invoke jh plan, check, and clear.
- [x] Keep each skill useful on its own, with soft fallbacks.
- [x] Briefly compare with heavier frameworks in the synergy section.
- [x] State that PLAN.md and Git history stay human-readable and editable.
- [x] State that plain-text conventions give graceful degradation and no lock-in.
- [x] State the end goal: small diffs, bounded versions, human control.
- [x] Record how both repos dogfood lccst and jh during development.
