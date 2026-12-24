/**
 * End-to-end connection check for the benchmark models.
 *
 * The model list of a harness states which models exist, but not which models
 * the account of the user can actually serve. A harness that cannot resolve
 * the pinned model falls back to a silent default, and a run would then
 * measure a model that the report does not name. This check launches the
 * harness in a clean room, asks the model for its own name, and compares the
 * answer with the name that the registry states.
 *
 * Usage:
 *   pnpm tsx scripts/test-bench-connection.ts            # pinned BENCH_MODEL_ID
 *   pnpm tsx scripts/test-bench-connection.ts --all-free # every free model
 */
import { spawnSync } from "child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import {
  HARNESSES,
  collectRegistryModels,
  isHarnessModel,
  listModels,
  toChoice,
  toV1Choice
} from "./benchmark-picker.js";

const REGISTRY_URL = "https://models.dev/api.json";

interface Args {
  allFree: boolean;
  modelId: string | null;
}

function parseArgs(argv: string[]): Args {
  let allFree = false;
  let modelId: string | null = null;
  for (const arg of argv) {
    if (arg === "--all-free") {
      allFree = true;
    } else {
      modelId = arg;
    }
  }
  return { allFree, modelId };
}

/**
 * Read the display name of one model from the registry.
 *
 * The registry states a `name` such as `DeepSeek V4.1 Flash 1214 Free`, and
 * the harness prints that name when it resolves the model. The comparison
 * ignores the case and the spaces, because a harness may shorten the name.
 */
/**
 * Read the display name of one model from the registry.
 *
 * The registry states a `name` such as `DeepSeek V4.1 Flash 1214 Free`, and
 * the harness prints that name when it resolves the model. The comparison
 * ignores the case and the spaces, because a harness may shorten the name.
 */
function expectedName(models: Map<string, { name?: string }>, id: string): string | null {
  return models.get(id)?.name ?? null;
}

function namesMatch(answer: string, expected: string): boolean {
  const clean = (value: string) => value.toLowerCase().replace(/[^a-z0-9.]/g, "");
  return clean(answer).includes(clean(expected)) || clean(expected).includes(clean(answer));
}

/**
 * Launch one harness in a clean room and ask the model for its name.
 *
 * The clean room holds only the configuration that pins the model, so no
 * global plugin, skill, or last-used model can change the run. The check
 * gives up after two minutes, because a gateway that stays silent for longer
 * cannot serve a benchmark run either.
 */
function resolveModelId(harness: string, modelId: string, workspace: string): string | null {
  const configDir = path.join(workspace, "harness-config");
  fs.mkdirSync(configDir, { recursive: true });
  const configPath = path.join(configDir, `${harness}.json`);
  fs.writeFileSync(
    configPath,
    JSON.stringify({ model: modelId, instructions: [], snapshot: false }, null, 2)
  );

  const env: NodeJS.ProcessEnv = {
    ...process.env,
    OPENCODE_CONFIG_DIR: configDir,
    XDG_STATE_HOME: path.join(workspace, "harness-state"),
    // The data directory of the harness holds the record of the model that a
    // session last used. A record from this check must not reach the user, and
    // a record of the user must not change the model that this check resolves.
    XDG_DATA_HOME: path.join(workspace, "harness-data")
  };
  const result = spawnSync(
    harness,
    [
      "run",
      "Reply with exactly one line: the exact name of the model powering you. Never name another model."
    ],
    { encoding: "utf-8", timeout: 120_000, env }
  );
  const output = `${result.stdout ?? ""}${result.stderr ?? ""}`;
  // The header line names the resolved model, as in `> build · deepseek-v4.1-flash-free`.
  const header = output.split("\n").find((line) => line.includes("·") && line.includes(">"));
  if (header) {
    const parts = header.split("·");
    const resolved = parts[parts.length - 1]?.trim();
    if (resolved) return resolved;
  }
  return null;
}

async function main(): Promise<void> {
  const args = parseArgs(process.argv.slice(2));
  const registry = await (await fetch(REGISTRY_URL)).json();
  const registryModels = collectRegistryModels(registry);

  let targets: Array<{ harness: string; id: string }> = [];
  if (args.allFree) {
    for (const harness of HARNESSES) {
      for (const raw of listModels(harness.name)) {
        const choice = toV1Choice(raw) ?? toChoice(harness.name, raw.replace(/^v1@/, `${harness.name}/`));
        if (!choice || !isHarnessModel(choice)) continue;
        const entry = registryModels.get(choice.id);
        const free = entry
          ? Object.entries(entry.cost).every(([, price]) => Number(price) === 0)
          : /(:free|-free|\/free)$/.test(choice.id);
        if (free) targets.push({ harness: harness.name, id: choice.id });
      }
    }
  } else if (args.modelId) {
    targets = [{ harness: "opencode", id: args.modelId }];
  } else {
    const pinned = process.env.BENCH_MODEL_ID ?? null;
    if (!pinned) {
      console.error("Set BENCH_MODEL_ID, pass a model id, or use --all-free.");
      process.exit(1);
    }
    targets = [{ harness: "opencode", id: pinned }];
  }

  if (targets.length === 0) {
    console.log("No free model to check.");
    return;
  }

  let failed = 0;
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "lccst-bench-conn-"));
  try {
    for (const target of targets) {
      const workspace = path.join(root, target.id.replace(/[^a-zA-Z0-9.-]/g, "_"));
      const expected = expectedName(registryModels, target.id);
      process.stdout.write(`Checking ${target.id} ... `);
      const resolved = resolveModelId(target.harness, target.id, workspace);
      if (!resolved) {
        failed++;
        console.log("FAIL: the harness named no model (timeout or empty reply).");
      } else if (
        resolved !== target.id &&
        resolved !== target.id.split("/").pop() &&
        (!expected || !namesMatch(resolved, expected))
      ) {
        failed++;
        console.log(`FAIL: resolved to "${resolved}", expected "${expected}".`);
        console.log("  The harness fell back to a different model. The run would");
        console.log("  measure a model that the report does not name.");
      } else {
        console.log(`OK: "${resolved}"`);
      }
    }
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }

  if (failed > 0) {
    console.log(`\n${failed} of ${targets.length} model checks failed.`);
    process.exit(1);
  }
  console.log(`\nAll ${targets.length} model checks passed.`);
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
