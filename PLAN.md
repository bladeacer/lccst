# PLAN

## v4.9.0

### docs(agents): Document lccst setup in sibling agent instructions

Files:
- edit `README.md`
- edit `../adacovex/AGENTS.md`
- edit `../Ada_CRDT/AGENTS.md`

- [x] Add a README section for invoking lccst from another project's AGENTS.md.
- [x] Fall back to `../lccst` when no skill is available.
- [x] Point both sibling AGENTS.md files at `../lccst` and `../jh`.

### feat(tooling): Add a fallback for unknown languages

Files:
- edit `SKILL.md`
- edit `src/index.ts`
- edit `scripts/test-swarm-unit.ts`

- [x] Describe the manifest and lockfile fallback in SKILL.md.
- [x] Resolve a command from a lockfile when no runner or manifest matches.
- [x] Add a unit test for the fallback.

### docs(readme): Align README style with jh

Files:
- edit `README.md`

- [ ] Follow the jh installation and setup layout.
- [ ] Use bold and emphasis sparingly.
- [ ] Keep the prose in STE without AI-isms.

### docs(protocol): Defer commit guidance to jh

Files:
- edit `SKILL.md`

- [ ] Point `/audit` commit message suggestions at the jh standard.
- [ ] Keep lccst focused on clustering and verification.

### docs(commit): Consume jh commit intent in audit and swarm

Files:
- edit `SKILL.md`
- edit `README.md`

- [ ] Read the active ### feature heading as the commit theme.
- [ ] Adapt the scope to each top-level directory cluster.
- [ ] Use test scope for scripts and docs scope for Markdown files.
- [ ] Order clusters as config, implementation, tests, then docs.
- [ ] Keep every intermediate commit test-clean.
- [ ] Infer the message from the diff when PLAN.md is absent.

## v4.10.0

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
- edit `scripts/test-swarm-unit.ts`

- [ ] Invoke jh plan, check, and clear from swarm when jh is available.
- [ ] Keep swarm usable without jh.
- [ ] Test both the delegated and local paths.

### docs(integration): Map cross-command calls to jh

Files:
- edit `SKILL.md`
- edit `README.md`

- [ ] Let `/init` read jh `/version` for plan and version context.
- [ ] Let `/audit` call jh `/check` in audit-only mode.
- [ ] Keep `/swarm` delegation to jh plan, check, and clear.
- [ ] Let `/verify` end with jh `/check` in audit-only mode.
- [ ] Let `/compliance` call jh `/check` in audit-only mode.
- [ ] Report both tool versions in `/version` without a cross-call.
- [ ] Keep `/tooling`, `/lint`, `/format`, `/test`, and `/build` local.
- [ ] Treat jh calls as no-ops when jh is not installed.
- [ ] Pass a caller marker or call-depth flag in MCP mode.
- [ ] Keep the audit-only call strict and never re-invoke `/verify`.
- [ ] Use one-hop calls and never call a command that calls back.

### docs(synergy): Document cross-skill boundaries and invocations

Files:
- edit `README.md`

- [ ] State that lccst is a deterministic gatekeeper for verification.
- [ ] Keep planning and commit-message guidance in jh.
- [ ] Explain that lccst swarm can invoke jh plan, check, and clear.
- [ ] Keep each skill useful on its own, with soft fallbacks.
- [ ] Briefly compare with heavier frameworks in the synergy section.
- [ ] State that PLAN.md and Git history stay human-readable and editable.
- [ ] State that plain-text conventions give graceful degradation and no lock-in.
- [ ] State the day-100 goal: small diffs, bounded versions, human control.
- [ ] Record how both repos dogfood lccst and jh during development.
