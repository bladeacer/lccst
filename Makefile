.PHONY: help default build test tag release clean clean-telemetry bench-update bench-list bench-config bench-model bench-connection benchmark-free benchmark-run benchmark-report bench-cleanup telemetry-build benchmark-dryrun test_swarm test_telemetry test_e2e test_picker test_picker_tty test_mcp test_report test_bench_run test_bench_leak test_bench_connection test_sanity telemetry-settle

VERSION      ?= $(shell node -p "require('./package.json').version")
HARNESS      ?= opencode
E2E_HARNESS  ?=
# Harness for the connection sanity check. Empty checks every harness.
SANITY_HARNESS ?=
AGENT_NAME   ?= $(HARNESS)
BENCH_PICK   ?= 1
# The default run must name a model that the harness offers. A harness that
# cannot resolve the pinned model starts a different model, so the run would
# measure a model that the report does not name.
PROVIDER     ?= opencode
MODEL_NAME   ?= deepseek-v4.1-flash-free
AGENT_MODEL  := $(PROVIDER)-$(HARNESS)-$(MODEL_NAME)
BENCH_DIR    := playground/benchmarks
HARNESS_VERSION ?= $(shell python3 -c "import sys; sys.path.insert(0, '$(BENCH_DIR)'); import run_benchmark as r; print(r.detect_harness_version('$(HARNESS)'))")

# Model identifier that the harness config pins, such as `kilo/stepfun/step:free`.
BENCH_MODEL_ID ?= $(PROVIDER)/$(MODEL_NAME)
# Configuration file of the running harness.
BENCH_CONFIG   ?= $(if $(filter opencode,$(HARNESS)),opencode.json,kilo.json)
# The clean room holds its own configuration directory for the harness. The
# global configuration directory of the user holds plugins, skills, and agents
# that change the prompt and the tool list, so the run must not read it.
# Kilo2 does not read the v1 `KILO_CONFIG_DIR` variable, so each harness gets
# the variable name that it reads. A run that sets the wrong name lets the
# harness read the global configuration of the user, and the run then measures
# the permissions, the plugins, and the model of the user.
BENCH_HARNESS_CONFIG ?= $(if $(filter opencode,$(HARNESS)),OPENCODE_CONFIG_DIR,$(if $(filter kilo,$(HARNESS)),KILO_CONFIG_DIR,$(if $(filter kilo2,$(HARNESS)),KILO2_CONFIG_DIR,HARNESS_CONFIG_DIR)))
# The global configuration document of the user holds MCP servers and plugins.
# A run must not read that document, and no variable redirects it, so the run
# must not attach to the background service of the user, because that service
# read the document when it started. The flag makes the harness start a private
# server that reads only the configuration of the clean room.
BENCH_HARNESS_PRIVATE ?= $(if $(filter opencode kilo kilo2,$(HARNESS)),--standalone,)
# The state directory of a harness holds the model that the user last chose for
# each agent. A harness restores that model after it starts, and the restored
# model wins over the model in the configuration of the run. The run would then
# measure the model of the user, so the run names the model on the command line.
# Kilo and Kiro CLI accept `--model`. The OpenCode terminal interface has no
# such flag, so the run relies on the configuration of the clean room for that
# harness.
BENCH_HARNESS_MODEL ?= $(if $(filter kilo kilo2 kiro-cli,$(HARNESS)),--model $(BENCH_MODEL_ID),)
# A non-interactive run cannot answer a permission question, so the harness
# must auto-approve every action that the clean-room config allows. The config
# names the allowed actions, and this flag tells the harness to accept them
# without a prompt. OpenCode rejects an unknown flag in some versions, so the
# flag applies to the Kilo family only.
BENCH_HARNESS_AUTO ?= $(if $(filter kilo kilo2,$(HARNESS)),--auto,)
# Extra command-line options that the harness launch receives after `run`,
# before the task. A script or a caller sets `HARNESS_OPTIONS` to pass
# harness-specific flags without editing this file. The options apply to every
# harness, so a future harness needs no recipe change.
HARNESS_OPTIONS ?=
# Extra environment variables for the harness, given as `NAME=value` pairs
# separated by spaces. The launch prefixes them on each session command.
BENCH_HARNESS_ENV ?=
# The state directory also holds the prompt history and the list of recent
# models of the user. A run must not read it, so the run points the state
# directory of the harness at the clean room. Both harnesses read the state
# directory from `XDG_STATE_HOME`.
BENCH_HARNESS_STATE ?= XDG_STATE_HOME=$(BENCH_WORKSPACE)/harness-state
# The data directory of a harness holds the record of the model that the user
# last used. A harness restores that record after it starts, and the restored
# model wins over the model in the configuration of the run. The run points
# the data directory at the clean room, so the record of the user stays out.
BENCH_HARNESS_DATA ?= XDG_DATA_HOME=$(BENCH_WORKSPACE)/harness-data
# The clean room sits outside the repository, so a harness can never reach a
# tracked file of the project and no ancestor instruction file can reach it.
# The path is resolved to an absolute form, because the separation check
# compares the workspace with the repository directory.
BENCH_TMP      ?= $(if $(TMPDIR),$(TMPDIR),/tmp)
BENCH_WORKSPACE := $(abspath $(BENCH_TMP))/lccst-bench-$(AGENT_MODEL)
# Path of the telemetry server, relative to the workspace.
BENCH_MCP_PATH  = $(shell python3 -c "import os; print(os.path.relpath('$(CURDIR)/$(TELEMETRY_MCP_DIR)/build/index.js', '$(BENCH_WORKSPACE)'))")
# The task that the picker hands to the harness.
BENCH_TASK     ?= Read AGENTS.md and follow it exactly. Implement every subproject and every variant, run the tests, and record each phase with log_turn_telemetry. Begin now.
# Names of the two subprojects that every run must cover.
BENCH_SUBPROJECTS := python-http-server go-login-crud
# Variants that the run measures.
BENCH_VARIANTS := plain jh lccst jh-lccst

# The task prompt names the subproject and the variant for one isolated session.
define SINGLE_VARIANT_TASK
Read AGENTS.md and follow it exactly. Implement the $(1) subproject for the $(2) variant only. Use the skill documents that the variant names. Run the tests for that variant, and record the phase with log_turn_telemetry. Begin now.
endef

# One session implements one subproject and one variant in the clean room. The
# prompt comes from SINGLE_VARIANT_TASK, so the task text of a session cannot
# drift from the task definition. The session list unrolls at expansion time,
# because a make function cannot run once per shell-loop iteration. A harness
# that leaves with a non-zero status must not stop the other sessions, so the
# failure prints a note and the next session still runs. The opencode
# subcommand `run` prints the reply and leaves, so a run needs no user input.
# The terminal interface parks on the screen after the reply and waits for
# Ctrl-C, so a run must not use it. Kilo keeps the reply text of a session in
# the part table, and the settle step reads that table, so a kilo phase can
# state the run token like an opencode phase does.
define RUN_VARIANT_SESSION
echo "[Harness] Session: $(1) / $(2)"; cd "$(BENCH_WORKSPACE)" && $(BENCH_HARNESS_ENV) $(BENCH_HARNESS_CONFIG)="$(BENCH_WORKSPACE)/harness-config" $(BENCH_HARNESS_STATE) $(BENCH_HARNESS_DATA) $(HARNESS) $(BENCH_HARNESS_PRIVATE) run $(BENCH_HARNESS_MODEL) $(BENCH_HARNESS_AUTO) $(HARNESS_OPTIONS) "$(call SINGLE_VARIANT_TASK,$(1),$(2))" || { STATUS=$$?; echo "[Harness] The harness left with status $$STATUS for $(1)/$(2). Continuing with the next session."; };
endef
CONFIG_FILE  ?=

# Refuse to remove a workspace path that is empty, the root, or a parent of the
# repository. The clean room path comes from make variables, so a bad value
# must not turn into a broad delete.
define guard_workspace
	case "$(BENCH_WORKSPACE)" in \
		"") echo "[Harness] Refusing to use an empty workspace path."; exit 1 ;; \
		"/") echo "[Harness] Refusing to use the root as a workspace."; exit 1 ;; \
	esac; \
	case "$(CURDIR)" in \
		"$(BENCH_WORKSPACE)"*) echo "[Harness] Refusing to remove the repository."; exit 1 ;; \
	esac;
endef

# Refuse a workspace that sits inside the repository. A harness reads the
# instructions of every directory above its workspace, so a workspace inside the
# repository would send the repository `AGENTS.md` to the model under test. The
# two documents have different purposes: the repository file states the rules for
# maintaining LCCST, and the playground prompt assigns the benchmark phases.
# Every target that removes the workspace calls this check before the removal,
# because `BENCH_WORKSPACE` comes from make variables and a bad value would
# otherwise delete tracked files before the refusal.
define assert_separate_instructions
	case "$(BENCH_WORKSPACE)" in \
		"$(CURDIR)"*) \
			echo "[Harness] Refusing a workspace inside the repository."; \
			echo "[Harness] The harness reads the instructions of every parent"; \
			echo "[Harness] directory, so the repository AGENTS.md would reach"; \
			echo "[Harness] the model. Set BENCH_TMP to a directory outside the"; \
			echo "[Harness] repository."; \
			exit 1 ;; \
	esac;
endef

default: help

help:
	@echo "LCCST (Locust) - Deterministic Workspace Gatekeeper"
	@echo ""
	@echo "Usage:"
	@echo "  make build              Compile TypeScript -> dist/index.js"
	@echo "  make test               Run all tests (unit + integration)"
	@echo "  make test_swarm         Run swarm library unit tests"
	@echo "  make test_telemetry     Run telemetry MCP unit tests"
	@echo "  make test_picker        Run benchmark picker unit tests"
	@echo "  make test_report        Run benchmark report and README table tests"
	@echo "  make test_bench_leak    Check that the seeded documents hold no scoring terms"
	@echo "  make bench-connection   E2E-check that every free model resolves"
	@echo "  make test_picker_tty    Run benchmark picker tests in a pseudo terminal"
	@echo "  make test_e2e           Run telemetry end-to-end tests on real harnesses"
	@echo "  make test_bench_run     Check the expanded benchmark-run recipe of the Makefile"
	@echo "  make test_sanity        Open the harness without a prompt, then close it"
	@echo "  make test_mcp           Run MCP server integration tests"
	@echo "  make tag                Create and push git tag v$(VERSION)"
	@echo "  make release            Alias for: make tag"
	@echo "  make benchmark-free     Pick a model, then run the full benchmark"
	@echo "  make bench-list         List the agentic models that the picker offers"
	@echo "  make bench-model        Check that the harness offers the pinned model"
	@echo "  make benchmark-dryrun   Build MCPs & verify connectivity (no agent session)"
	@echo "  make bench-report       Settle telemetry & write the report"
	@echo "  make bench-update       Regenerate README benchmark tables from latest reports"
	@echo "  make bench-cleanup      Remove the workspace of a run"
	@echo "  make clean              Remove dist/ directory"
	@echo "  make help               Show this message"
	@echo ""
	@echo "Variables:"
	@echo "  VERSION=$(VERSION)      HARNESS=$(HARNESS)  PROVIDER=$(PROVIDER)  MODEL_NAME=$(MODEL_NAME)"
	@echo "  AGENT_MODEL=$(AGENT_MODEL)   (provider-harness-model)"
	@echo "  BENCH_MODEL_ID=$(BENCH_MODEL_ID)   Model id pinned in the harness config"
	@echo "  BENCH_PROMPT_TOKEN=$(BENCH_PROMPT_TOKEN)   Token the model must state"
	@echo "  BENCH_WORKSPACE=$(BENCH_WORKSPACE)"
	@echo "  BENCH_PICK=$(BENCH_PICK)   Set to 0 to skip the picker and use the variables"
	@echo "  BENCH_ALLOW_PIPE   Set to 1 to let a script choose a model without a terminal"
	@echo "  BENCH_ALL_MODELS   Set to 1 to offer every model, not only the free ones"
	@echo "  BENCH_TASK             Task that the picker hands to the harness"
	@echo "  CONFIG_FILE=$(CONFIG_FILE)   Path to custom agent config template"
	@echo "  E2E_HARNESS=$(if $(E2E_HARNESS),$(E2E_HARNESS),all)   Harness for the end-to-end telemetry test"
	@echo ""
	@echo "Example:"
	@echo "  make tag VERSION=3.1.0"
	@echo "  make benchmark-free CONFIG_FILE=./claude.jsonc"

build:
	pnpm run build

test:
	pnpm run test && make test_parity test_bench_leak

test_swarm:
	pnpm tsx scripts/test-swarm-unit.ts

test_telemetry:
	pnpm tsx scripts/test-telemetry-usage.ts

test_picker:
	pnpm tsx scripts/test-benchmark-picker.ts

test_report:
	python3 scripts/test-benchmark-report.py

test_picker_tty:
	python3 scripts/test-picker-interactive.py

test_e2e: telemetry-build
	pnpm tsx scripts/test-telemetry-e2e.ts $(E2E_HARNESS)

test_bench_leak:
	python3 scripts/test-bench-leak.py

test_bench_run:
	python3 scripts/test-bench-run.py

# The sanity check opens the harness in a clean room with the telemetry
# configuration of a benchmark run, and it closes the harness without sending
# the prompt. The harness must spawn the telemetry server of the clean room,
# because a run whose server never starts records no phase.
test_sanity: telemetry-build
	pnpm tsx scripts/test-bench-sanity.ts $(SANITY_HARNESS)

# The end-to-end model check launches every free model of the picker in a
# clean room and compares the model that the harness names with the registry.
bench-connection:
	pnpm tsx scripts/test-bench-connection.ts --all-free

test_parity:
	pnpm tsx scripts/test-parity.ts

test_mcp:
	pnpm run build && pnpm tsx scripts/test-connection.ts

tag:
	@echo "[Release] Creating and pushing git tag v$(VERSION)..."
	git tag "v$(VERSION)" -m "$(VERSION)"
	git push origin "v$(VERSION)"
	@echo "[Release] Tag pushed. GitHub Actions will draft the release."
	@echo "[Release] See https://github.com/bladeacer/lccst/actions"

release: tag

clean:
	rm -rf dist
	rm -f playground/benchmarks/runtime-telemetry.json

TELEMETRY_MCP_DIR := playground/benchmarks/mcp-telemetry

# `--frozen-lockfile` keeps the build from mutating `pnpm-lock.yaml`, so a run
# never leaves an unrelated workspace change behind.
telemetry-build:
	@echo "[Harness] Building telemetry MCP server..."
	@cd $(TELEMETRY_MCP_DIR) && pnpm install --frozen-lockfile --ignore-workspace && pnpm run build
	@if command -v uv >/dev/null 2>&1; then \
		echo "[Harness] Syncing the benchmark Python environment..."; \
		cd $(BENCH_DIR) && uv sync; \
	fi

# The token that the run puts in the instructions of the workspace. The model
# must state it, so the report can prove that the model read the instructions.
# The name of the harness file is fixed, so the token comes from the content.
BENCH_PROMPT_TOKEN ?= $(shell python3 -c "import hashlib,sys;print(hashlib.sha256(open('playground/agent-prompt.md','rb').read() + sys.argv[1].encode()).hexdigest()[:8])" $(BENCH_WORKSPACE))

# The instructions of the run are `playground/agent-prompt.md`. The `AGENTS.md`
# of this repository is a different document, and it never reaches a run. The
# repository is not an ancestor of the clean room, and the run points the
# configuration directory of the harness at the clean room.

# Every run writes its own telemetry file. The directory of the file is keyed
# by the run token, so two runs can never share one file, even when two runs
# use the same model tag. The directory sits in the clean room, so one run
# cannot reach the file of another run.
BENCH_TELEMETRY_DIR := $(BENCH_WORKSPACE)/artifacts/$(BENCH_PROMPT_TOKEN)
BENCH_TELEMETRY_FILE := $(BENCH_TELEMETRY_DIR)/runtime-telemetry.json

# The harness reads the telemetry file from this variable. The path sits in the
# clean room, so one run cannot reach the file of another run.
define GENERATE_HARNESS_CONFIG
{
  "model": "$(BENCH_MODEL_ID)",
  "instructions": ["AGENTS.md"],
  "snapshot": false,
  "providers": {
    "$(PROVIDER)": {
      "package": "@opencode/ai/providers/openai-compatible",
      "settings": {
        "baseURL": "{env:INF_URL}",
        "apiKey": "{env:INF_KEY}"
      },
      "models": {
        "$(MODEL_NAME)": { "modelID": "$(MODEL_NAME)", "name": "$(MODEL_NAME)" }
      }
    }
  },
  "permissions": [
    { "action": "read", "resource": "*", "effect": "allow" },
    { "action": "edit", "resource": "*", "effect": "allow" },
    { "action": "shell", "resource": "*", "effect": "allow" }
  ],
  "mcp": {
    "servers": {
      "lccst": {
        "disabled": true
      },
      "headroom": {
        "disabled": true
      },
      "lccst-telemetry": {
        "type": "local",
        "command": ["node", "$(BENCH_MCP_PATH)"],
        "cwd": "$(BENCH_WORKSPACE)",
        "environment": {
          "LCCST_TELEMETRY_FILE": "$(BENCH_TELEMETRY_FILE)"
        },
        "disabled": false
      }
    }
  }
}
endef
export GENERATE_HARNESS_CONFIG

benchmark-free: telemetry-build
	@if [ "$(BENCH_PICK)" = "1" ]; then \
		pnpm tsx scripts/benchmark-picker.ts benchmark-free; \
	else \
		$(MAKE) --no-print-directory benchmark-run; \
	fi

# A harness that cannot resolve the pinned model starts a different model. The
# report would then name a model that never ran, so the check refuses the run
# before the clean room is built.
#
# A caller that knows the harness resolves a model which the `models` list does
# not name can set `BENCH_SKIP_MODEL_CHECK=1` to skip the check. The report
# still names the model that ran, so a wrong pin shows up in the report.
bench-model:
	@if [ "$(BENCH_SKIP_MODEL_CHECK)" = "1" ]; then \
		echo "[Harness] Skipping the model check for $(BENCH_MODEL_ID) (BENCH_SKIP_MODEL_CHECK=1)."; \
	elif [ "$(HARNESS)" = "opencode" ]; then \
		echo "[Harness] End-to-end check that $(HARNESS) resolves $(BENCH_MODEL_ID)..."; \
		pnpm tsx scripts/test-bench-connection.ts "$(BENCH_MODEL_ID)" || { \
			echo "[Harness] The harness cannot resolve the model $(BENCH_MODEL_ID)."; \
			echo "[Harness] A harness that falls back starts a different model, so the"; \
			echo "[Harness] run would measure a model that the report does not name."; \
			exit 1; \
		}; \
	elif [ "$(HARNESS)" = "kiro-cli" ]; then \
		echo "[Harness] Checking that $(HARNESS) offers $(BENCH_MODEL_ID)..."; \
		MODELS="$$(timeout 120 $(HARNESS) chat --list-models 2>/dev/null | tr -d '\r')"; \
		# kiro-cli lists bare model names, so match the model part of BENCH_MODEL_ID. \
		BENCH_MODEL_SUGGEST="$$(echo "$(BENCH_MODEL_ID)" | sed 's|.*/||')"; \
		if [ -z "$$MODELS" ]; then \
			echo "[Harness] The command '$(HARNESS) chat --list-models' returned no model."; \
			echo "[Harness] The run needs the list to check the pinned model."; \
			exit 1; \
		fi; \
		if ! printf '%s\n' "$$MODELS" | grep -qF "$$BENCH_MODEL_SUGGEST"; then \
			echo "[Harness] The harness $(HARNESS) does not offer the model $(BENCH_MODEL_ID)."; \
			echo "[Harness] A harness that cannot resolve the model starts a different one, so"; \
			echo "[Harness] the run would measure a model that the report does not name."; \
			echo "[Harness] Run 'make bench-list' to see the models, or set BENCH_MODEL_ID."; \
			exit 1; \
		fi; \
	else \
		echo "[Harness] Checking that $(HARNESS) offers $(BENCH_MODEL_ID)..."; \
		MODELS="$$(timeout 120 $(HARNESS) models 2>/dev/null | tr -d '\r')"; \
		if [ -z "$$MODELS" ]; then \
			echo "[Harness] The command '$(HARNESS) models' returned no model."; \
			echo "[Harness] The run needs the list to check the pinned model."; \
			exit 1; \
		fi; \
		if ! printf '%s\n' "$$MODELS" | grep -qxF "$(BENCH_MODEL_ID)"; then \
			echo "[Harness] The harness $(HARNESS) does not offer the model $(BENCH_MODEL_ID)."; \
			echo "[Harness] A harness that cannot resolve the model starts a different one, so"; \
			echo "[Harness] the run would measure a model that the report does not name."; \
			echo "[Harness] Run 'make bench-list' to see the models, or set BENCH_MODEL_ID."; \
			exit 1; \
		fi; \
	fi; \
	echo "[Harness] Model confirmed: $(BENCH_MODEL_ID)"

# `telemetry-build` is a prerequisite, so a direct `make benchmark-run` also
# builds the telemetry server. Without it the generated harness config points
# at a missing `build/index.js`, the telemetry MCP never starts, and the run
# records no phase.
benchmark-run: telemetry-build clean-telemetry bench-model
	@echo "[Harness] Building the clean room for $(AGENT_MODEL)..."
	@$(call guard_workspace)
	@$(call assert_separate_instructions)
	@rm -rf "$(BENCH_WORKSPACE)"
	@mkdir -p "$(BENCH_WORKSPACE)/harness-config" "$(BENCH_WORKSPACE)/harness-state" "$(BENCH_WORKSPACE)/harness-data" "$(BENCH_TELEMETRY_DIR)"
	@echo "[Harness] Seeding the workspace files once for all sessions..."
	@# The run seeds both skills, the guide, the traps, and the prompt only.
	@# The rubric stays in `playground/README.md`, which the run never copies,
	@# so the model under test cannot read the scoring. `make test_bench_leak`
	@# guards the rule. `SKILL.md` is the lccst skill; `jh-SKILL.md` is jh.
	@cp SKILL.md "$(BENCH_WORKSPACE)/SKILL.md"
	@cp ../jh/SKILL.md "$(BENCH_WORKSPACE)/jh-SKILL.md"
	@cp playground/guide.md "$(BENCH_WORKSPACE)/guide.md"
	@cp playground/traps.md "$(BENCH_WORKSPACE)/traps.md"
	@cp playground/agent-prompt.md "$(BENCH_WORKSPACE)/agent-prompt.md"
	@cp playground/agent-prompt.md "$(BENCH_WORKSPACE)/AGENTS.md"
	@printf '%s\n' "$(BENCH_PROMPT_TOKEN)" > "$(BENCH_WORKSPACE)/prompt-token.txt"
	@echo "$(BENCH_PROMPT_TOKEN)" >> "$(BENCH_WORKSPACE)/AGENTS.md"
	+$(MAKE) --no-print-directory bench-config
	@echo "[Harness] Workspace: $(BENCH_WORKSPACE)"
	@echo "[Harness] Harness:  $(HARNESS) with $(BENCH_MODEL_ID)"
	@echo "[Harness] Version: $(HARNESS_VERSION)"
	@echo "[Harness] Run token: $(BENCH_PROMPT_TOKEN) for $(AGENT_MODEL) (the model must state it)"
	@echo "[Harness] Starting one session per subproject variant. Each session runs in the same clean room."
	@$(foreach subproject,$(BENCH_SUBPROJECTS),$(foreach variant,$(BENCH_VARIANTS),$(call RUN_VARIANT_SESSION,$(subproject),$(variant))))
	@$(MAKE) -C "$(CURDIR)" --no-print-directory bench-report HARNESS_VERSION="$(HARNESS_VERSION)"
	@$(MAKE) -C "$(CURDIR)" --no-print-directory bench-cleanup
	@exit 0

bench-config:
ifdef CONFIG_FILE
	@echo "[Harness] Using custom agent config template: $(CONFIG_FILE)"
	@cp "$(CONFIG_FILE)" "$(BENCH_WORKSPACE)/harness-config/"
else
	@echo "[Harness] Writing the $(BENCH_CONFIG) agent configuration..."
	@mkdir -p "$(BENCH_WORKSPACE)/harness-config"
	@echo "$$GENERATE_HARNESS_CONFIG" > "$(BENCH_WORKSPACE)/harness-config/$(BENCH_CONFIG)"
ifneq ($(filter kilo2,$(HARNESS)),)
	@echo "[Harness] Writing the workspace-root config for kilo2..."
	@echo "$$GENERATE_HARNESS_CONFIG" > "$(BENCH_WORKSPACE)/kilo.json"
endif
endif

# A run points the data directory of the harness at the clean room, so the
# session store of the run sits under `harness-data`. The settle step runs
# from the repository, so it must read the same data directory, or the reader
# scans only the stores of the user and finds no session of the run.
telemetry-settle:
	@echo "[Harness] Settling phase token counts from the host store..."
	@if [ -f "$(BENCH_TELEMETRY_FILE)" ]; then \
		FILE="$(BENCH_TELEMETRY_FILE)"; \
	else \
		FILE=$(BENCH_DIR)/runtime-telemetry.json; \
	fi; \
	echo "[Harness] Settling from $$FILE"; \
	XDG_DATA_HOME="$(BENCH_WORKSPACE)/harness-data" node $(TELEMETRY_MCP_DIR)/build/settle.js "$$FILE" "$(BENCH_WORKSPACE)"

bench-report: telemetry-settle
	@echo "[Harness] Parsing compiled outputs and runtime telemetry logs..."
	@HARNESS_VERSION="$(HARNESS_VERSION)"; \
	if [ -z "$$HARNESS_VERSION" ]; then \
		HARNESS_VERSION="$$(python3 -c "import sys; sys.path.insert(0, '$(BENCH_DIR)'); import run_benchmark as r; print(r.detect_harness_version('$(HARNESS)'))")"; \
	fi; \
	if command -v uv >/dev/null 2>&1; then \
		cd $(BENCH_DIR) && uv run python3 run_benchmark.py $(AGENT_MODEL) \
			--provider $(PROVIDER) --harness $(HARNESS) --model $(MODEL_NAME) \
			--model-id "$(BENCH_MODEL_ID)" \
			--workspace "$(BENCH_WORKSPACE)" --install-deps \
			--harness-version "$$HARNESS_VERSION"; \
	else \
		python3 $(BENCH_DIR)/run_benchmark.py $(AGENT_MODEL) \
			--provider $(PROVIDER) --harness $(HARNESS) --model $(MODEL_NAME) \
			--model-id "$(BENCH_MODEL_ID)" \
			--workspace "$(BENCH_WORKSPACE)" --install-deps \
			--harness-version "$$HARNESS_VERSION"; \
	fi
	@echo "[Harness] Report generated. Use 'make bench-cleanup' to remove the workspace."

bench-cleanup:
	@echo "[Harness] Removing the transient workspace..."
	@$(call guard_workspace)
	@$(call assert_separate_instructions)
	@rm -rf "$(BENCH_WORKSPACE)"
	@rm -f $(BENCH_TELEMETRY_FILE)
	@echo "[Harness] Workspace cleaned. Report preserved at $(BENCH_DIR)/$(AGENT_MODEL)/"
	$(MAKE) bench-update

benchmark-dryrun: telemetry-build
	@echo "[Dry-Run] Building main MCP server..."
	pnpm run build
	@echo "[Dry-Run] Verifying main MCP server connectivity..."
	@pnpm tsx scripts/test-connection.ts && echo "[Dry-Run] Main MCP server OK" || echo "[Dry-Run] Main MCP server FAILED"
	@echo "[Dry-Run] Verifying telemetry MCP server connectivity..."
	@printf '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2024-11-05","capabilities":{},"clientInfo":{"name":"lccst-dryrun","version":"3.0.0"}}}\n' | timeout 5 node playground/benchmarks/mcp-telemetry/build/index.js 2>/dev/null | python3 -c "import sys,json; d=json.loads(sys.stdin.readline()); name=d.get('result',{}).get('serverInfo',{}).get('name',''); assert name=='lccst-telemetry', f'Expected lccst-telemetry, got {name}'; print(f'OK: {name} MCP connected')" && echo "[Dry-Run] Telemetry MCP server OK" || echo "[Dry-Run] Telemetry MCP server FAILED"
	@echo "[Dry-Run] Done."

bench-update:
	@echo "[Harness] Aggregating latest benchmark reports..."
	python3 scripts/update_readme_benchmarks.py

bench-list:
	@echo "[Harness] Models that the picker offers..."
	@pnpm tsx scripts/benchmark-picker.ts --list

clean-telemetry:
	@echo "[Harness] Flushing trace telemetry caches..."
	@$(call guard_workspace)
	@$(call assert_separate_instructions)
	@rm -rf "$(BENCH_WORKSPACE)"
	@rm -f "$(BENCH_TELEMETRY_FILE)"
