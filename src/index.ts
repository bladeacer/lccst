import { McpServer } from "@modelcontextprotocol/sdk/server/mcp.js";
import { StdioServerTransport } from "@modelcontextprotocol/sdk/server/stdio.js";
import { z } from "zod";
import fs from "fs";
import os from "os";
import path from "path";
import { fileURLToPath } from "url";
import { execFileSync, spawn } from "child_process";

// --- Structured JSON envelope ------------------------------------
interface Envelope {
  success: boolean;
  step: string;
  payload: Record<string, unknown>;
  next_action: string;
  [key: string]: unknown;
}

/**
 * The output schema that every tool declares. Each tool reply is one
 * envelope, so one schema serves every tool. The SDK validates the
 * structured content of a reply against this schema.
 */
const ENVELOPE_OUTPUT_SCHEMA = {
  success: z.boolean().describe("Whether the step ran without a protocol error."),
  step: z.string().describe("The protocol step that produced this reply."),
  payload: z.record(z.string(), z.unknown()).describe("Step-specific fields."),
  next_action: z.string().describe("The next action for the caller."),
};

function envelope(
  step: string,
  payload: Record<string, unknown>,
  next_action: string,
  success: boolean = true,
): ToolReply {
  const env: Envelope = { success, step, payload, next_action };
  return { content: [{ type: "text", text: JSON.stringify(env) }], structuredContent: env };
}

/** One tool reply: an envelope with structured content, or a plain error. */
type ToolReply =
  | { content: { type: "text"; text: string }[]; structuredContent: Envelope }
  | { content: { type: "text"; text: string }[]; isError: true };

/**
 * Reply through the envelope with `success: false` and a `payload.error`
 * object. Every reply uses one envelope shape, so a client never parses two
 * reply forms.
 */
function errorReply(step: string, text: string): ToolReply {
  return envelope(step, { error: text }, text, false);
}

// --- Runtime context ------------------------------------------------
const __dirname = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(__dirname, ".."); // lccst install root (SKILL.md, package.json)
const WORKSPACE = process.env.LCCST_WORKSPACE || process.cwd(); // client project root

// --- Target path resolution -----------------------------------------
// Tools default to the client workspace root (the cwd of the MCP server,
// which hosts spawn as the project being edited), not the lccst install dir.
export function resolveTarget(raw: string | undefined, base?: string): string | null {
  const b = base ?? WORKSPACE;
  let p = (raw ?? "").trim();
  if (!p || p === ".") return isDirectory(b) ? b : null;
  if (p === "~") p = os.homedir();
  else if (p.startsWith("~/")) p = path.join(os.homedir(), p.slice(2));
  const abs = path.isAbsolute(p) ? path.normalize(p) : path.resolve(b, p);
  return isDirectory(abs) ? abs : null;
}

/** Say whether a path names an existing directory. */
function isDirectory(target: string): boolean {
  try { return fs.statSync(target).isDirectory(); } catch { return false; }
}

function targetError(raw?: string): string {
  const shown = raw && raw.trim() ? raw.trim() : ".";
  return `Error: path "${shown}" does not exist. Workspace root: ${WORKSPACE}`;
}

// --- Tooling Ladder: project detection -------------------------------
export interface ProjectInfo {
  type: "python" | "node" | "go" | "rust" | "cmake" | "makefile" | "unknown";
  manifest: string;
  testCommand: string[];
  formatCommand?: string[];
  lintCommand?: string[];
  buildCommand?: string[];
}

const MANIFEST_PRIORITY: Array<{ manifest: string; type: ProjectInfo["type"]; test: string[]; format?: string[]; lint?: string[]; build?: string[] }> = [
  { manifest: "pyproject.toml", type: "python", test: ["uv", "run", "pytest"], format: ["uv", "run", "ruff", "format"], lint: ["uv", "run", "ruff", "check"] },
  { manifest: "Cargo.toml", type: "rust", test: ["cargo", "test"], format: ["cargo", "fmt"], lint: ["cargo", "clippy"], build: ["cargo", "build"] },
  { manifest: "go.mod", type: "go", test: ["go", "test", "./..."], format: ["gofmt", "-l", "."], lint: ["go", "vet", "./..."], build: ["go", "build", "./..."] },
  { manifest: "package.json", type: "node", test: ["pnpm", "test"], format: ["pnpm", "run", "format"], lint: ["pnpm", "run", "lint"], build: ["pnpm", "run", "build"] },
  { manifest: "Makefile", type: "makefile", test: ["make", "test"], build: ["make", "build"] },
  { manifest: "CMakeLists.txt", type: "cmake", test: ["ctest"], build: ["cmake", "--build", "."] },
];

export function detectProject(root: string): ProjectInfo {
  for (const entry of MANIFEST_PRIORITY) {
    if (fs.existsSync(path.join(root, entry.manifest))) {
      return {
        type: entry.type,
        manifest: entry.manifest,
        testCommand: entry.test,
        formatCommand: entry.format,
        lintCommand: entry.lint,
        buildCommand: entry.build,
      };
    }
  }
  return { type: "unknown", manifest: "", testCommand: [] };
}

interface LockfileInfo {
  lockfile: string;
  commands: Partial<Record<ProjectStep, string[]>>;
}

const LOCKFILE_PRIORITY: LockfileInfo[] = [
  {
    lockfile: "Cargo.lock",
    commands: { test: ["cargo", "test"], format: ["cargo", "fmt"], lint: ["cargo", "clippy"], build: ["cargo", "build"] },
  },
  {
    lockfile: "go.sum",
    commands: { test: ["go", "test", "./..."], format: ["gofmt", "-l", "."], lint: ["go", "vet", "./..."], build: ["go", "build", "./..."] },
  },
  {
    lockfile: "pnpm-lock.yaml",
    commands: { test: ["pnpm", "test"], format: ["pnpm", "run", "format"], lint: ["pnpm", "run", "lint"], build: ["pnpm", "run", "build"] },
  },
  {
    lockfile: "package-lock.json",
    commands: { test: ["npm", "test"], format: ["npm", "run", "format"], lint: ["npm", "run", "lint"], build: ["npm", "run", "build"] },
  },
  {
    lockfile: "yarn.lock",
    commands: { test: ["yarn", "test"], format: ["yarn", "format"], lint: ["yarn", "lint"], build: ["yarn", "build"] },
  },
  {
    lockfile: "bun.lock",
    commands: { test: ["bun", "test"], format: ["bun", "run", "format"], lint: ["bun", "run", "lint"], build: ["bun", "run", "build"] },
  },
  {
    lockfile: "uv.lock",
    commands: { test: ["uv", "run", "pytest"], format: ["uv", "run", "ruff", "format"], lint: ["uv", "run", "ruff", "check"] },
  },
  {
    lockfile: "poetry.lock",
    commands: { test: ["poetry", "run", "pytest"], format: ["poetry", "run", "ruff", "format"], lint: ["poetry", "run", "ruff", "check"] },
  },
  {
    lockfile: "mix.lock",
    commands: { test: ["mix", "test"], format: ["mix", "format"], build: ["mix", "compile"] },
  },
  {
    lockfile: "Gemfile.lock",
    commands: { test: ["bundle", "exec", "rake"], lint: ["bundle", "exec", "rubocop"] },
  },
  { lockfile: "composer.lock", commands: { test: ["composer", "test"] } },
  {
    lockfile: "deno.lock",
    commands: { test: ["deno", "task", "test"], format: ["deno", "fmt"], lint: ["deno", "lint"], build: ["deno", "task", "build"] },
  },
  { lockfile: "gradle.lockfile", commands: { test: ["gradle", "test"], build: ["gradle", "build"] } },
];

function detectLockfile(root: string): LockfileInfo | null {
  for (const entry of LOCKFILE_PRIORITY) {
    if (fs.existsSync(path.join(root, entry.lockfile))) return entry;
  }
  return null;
}

// --- Native tooling discovery (Makefile, package scripts, shell utils) --
export interface TaskRunnerInfo {
  mise: boolean;
  just: boolean;
  taskfile: boolean;
}

export interface ToolingReport {
  makeTargets: string[];
  packageScripts: Record<string, string>;
  shellScripts: string[];
  taskRunners: TaskRunnerInfo;
}

export function listMakeTargets(root: string): string[] {
  const targets = new Set<string>();
  const visiting = new Set<string>();
  const makefile = path.join(root, "Makefile");
  if (fs.existsSync(makefile)) {
    readMakefile(makefile, targets, visiting);
  }
  return [...targets].sort();
}

function readMakefile(filePath: string, targets: Set<string>, visiting: Set<string>): void {
  if (visiting.has(filePath)) return;
  visiting.add(filePath);
  const lines = fs.readFileSync(filePath, "utf-8").split("\n");
  let continuation = "";
  for (const line of lines) {
    // Recipe lines start with a tab and are not targets.
    if (line.startsWith("\t")) continue;
    // Handle line continuations: a trailing backslash joins the next line.
    const combined = continuation + line.trimEnd();
    if (combined.endsWith("\\")) {
      continuation = combined.slice(0, -1);
      continue;
    }
    continuation = "";
    const trimmed = combined.trim();
    if (!trimmed || trimmed.startsWith("#")) continue;
    if (trimmed.startsWith(".")) continue;
    if (/[:+?]=/.test(trimmed)) continue;
    const includeMatch = trimmed.match(/^include\s+(.+)$/);
    if (includeMatch) {
      for (const pattern of includeMatch[1].split(/\s+/)) {
        if (!pattern || pattern.startsWith("#")) continue;
        const included = path.resolve(path.dirname(filePath), pattern);
        if (fs.existsSync(included)) {
          readMakefile(included, targets, visiting);
        }
      }
      continue;
    }
    const m = trimmed.match(/^([A-Za-z0-9_][A-Za-z0-9_.%/-]*)\s*:/);
    if (m) targets.add(m[1]);
  }
  visiting.delete(filePath);
}

export function listPackageScripts(root: string): Record<string, string> {
  const pkgPath = path.join(root, "package.json");
  if (!fs.existsSync(pkgPath)) return {};
  try {
    const pkg = JSON.parse(fs.readFileSync(pkgPath, "utf-8"));
    return (pkg.scripts ?? {}) as Record<string, string>;
  } catch {
    return {};
  }
}

export function listShellScripts(root: string): string[] {
  const dir = path.join(root, "scripts");
  const out: string[] = [];
  if (!fs.existsSync(dir)) return out;
  for (const entry of fs.readdirSync(dir).sort()) {
    const full = path.join(dir, entry);
    let stat;
    try { stat = fs.statSync(full); } catch { continue; }
    if (!stat.isFile()) continue;
    const isExec = (stat.mode & 0o111) !== 0;
    if (isExec || /\.(sh|py|js|ts|mjs|cjs)$/.test(entry)) out.push(path.join("scripts", entry));
  }
  return out;
}

export function discoverTooling(root: string): ToolingReport {
  return {
    makeTargets: listMakeTargets(root),
    packageScripts: listPackageScripts(root),
    shellScripts: listShellScripts(root),
    taskRunners: {
      mise: declaresMiseTask(root, "test") || declaresMiseTask(root, "lint") || declaresMiseTask(root, "format") || declaresMiseTask(root, "build"),
      just: declaresJustRecipe(root, "test") || declaresJustRecipe(root, "lint") || declaresJustRecipe(root, "format") || declaresJustRecipe(root, "build"),
      taskfile: declaresTaskfileTask(root, "test") || declaresTaskfileTask(root, "lint") || declaresTaskfileTask(root, "format") || declaresTaskfileTask(root, "build"),
    },
  };
}

// --- Command resolution & execution ----------------------------------
export type ProjectStep = "test" | "lint" | "format" | "build";

/** Say whether a mise.toml declares the task, by section or by key. */
export function declaresMiseTask(root: string, kind: ProjectStep): boolean {
  const file = path.join(root, "mise.toml");
  if (!fs.existsSync(file)) return false;
  const text = fs.readFileSync(file, "utf-8");
  if (new RegExp(`^\\s*\\[tasks\\.${kind}\\]`, "m").test(text)) return true;
  const lines = text.split("\n");
  let inTasks = false;
  for (const line of lines) {
    if (/^\s*\[tasks\]\s*(#.*)?$/.test(line)) { inTasks = true; continue; }
    if (/^\s*\[/.test(line)) { inTasks = false; continue; }
    if (inTasks && new RegExp(`^\\s*${kind}\\s*=`).test(line)) return true;
  }
  return false;
}

/** Say whether a justfile declares the recipe. */
export function declaresJustRecipe(root: string, kind: ProjectStep): boolean {
  const file = path.join(root, "justfile");
  if (!fs.existsSync(file)) return false;
  const text = fs.readFileSync(file, "utf-8");
  return new RegExp(`^${kind}(\\s+\\S+)*\\s*:`, "m").test(text);
}

/** Say whether a Taskfile.yml declares the task under its tasks table. */
export function declaresTaskfileTask(root: string, kind: ProjectStep): boolean {
  const file = path.join(root, "Taskfile.yml");
  if (!fs.existsSync(file)) return false;
  const text = fs.readFileSync(file, "utf-8");
  if (!/^tasks\s*:/m.test(text)) return false;
  return new RegExp(`^\\s+${kind}\\s*:(\\s|$)`, "m").test(text);
}

/** Resolve the command for one step through the Tooling Ladder. */
export function resolveCommand(root: string, kind: ProjectStep): string[] | null {
  // Task runners first: a runner wins only when its file exists in the root
  // and declares the task. A runner file that declares no task is skipped,
  // because a runner command that names no task cannot succeed.
  const makeTargets = listMakeTargets(root);
  if (makeTargets.includes(kind)) return ["make", kind];
  if (declaresMiseTask(root, kind)) return ["mise", "run", kind];
  if (declaresJustRecipe(root, kind)) return ["just", kind];
  if (declaresTaskfileTask(root, kind)) return ["task", kind];
  const project = detectProject(root);
  const map: Record<ProjectStep, string[] | undefined> = {
    test: project.testCommand,
    lint: project.lintCommand,
    format: project.formatCommand,
    build: project.buildCommand,
  };
  const cmd = map[kind];
  // A Makefile manifest won above only when the target exists. When the
  // target is missing, `make <kind>` cannot succeed, so fall through.
  if (cmd && cmd.length > 0 && project.type !== "makefile") return cmd;
  // A lockfile names the tool when no runner or manifest names a command.
  const lockCommand = detectLockfile(root)?.commands[kind];
  if (lockCommand && lockCommand.length > 0) return lockCommand;
  // Tooling Ladder completion: when no runner, manifest, or lockfile names a
  // command, use a package.json script of the same name, then a scripts/
  // helper of the same name. A Makefile target already won above.
  const scripts = listPackageScripts(root);
  if (scripts[kind]) return ["pnpm", "run", kind];
  const helper = listShellScripts(root).find(s => {
    const base = path.basename(s).replace(/\.[^.]+$/, "");
    return base === kind || base === `${kind}s`;
  });
  if (helper) {
    if (helper.endsWith(".sh")) {
      if (process.platform === "win32" &&
          !process.env.MSYSTEM &&
          !process.env.WSL_DISTRO_NAME &&
          !process.env.OSTYPE?.includes("msys")) {
        return ["pwsh", "-Command", `& \"${helper}\"`];
      }
      return ["bash", helper];
    }
    if (helper.endsWith(".py")) return ["python3", helper];
    if (helper.endsWith(".ts")) return ["npx", "tsx", helper];
    return ["node", helper];
  }
  return null;
}

// --- Deliverable tier audit ------------------------------------------
/** The most evidence paths that one reply lists. The count is always exact. */
export const COMPLIANCE_EVIDENCE_LIMIT = 10;

/** Directories that hold generated or installed output, not deliverables. */
const COMPLIANCE_SKIP_DIRS = ["node_modules", "dist", ".venv", "target", "build", "vendor", "coverage"];

export interface ComplianceEvidence {
  /** The first `COMPLIANCE_EVIDENCE_LIMIT` matched paths. */
  paths: string[];
  /** The total number of matched paths. */
  count: number;
}

export interface ComplianceReport {
  mustHave: {
    unitTests: boolean;
    docstrings: boolean;
    unitTestFiles: ComplianceEvidence;
    docstringFiles: ComplianceEvidence;
  };
  niceToHave: {
    apiDocs: boolean;
    changelog: boolean;
    apiDocPaths: string[];
    changelogPaths: string[];
  };
}

/**
 * Collect the paths under `root` whose file name matches a pattern.
 *
 * The result holds the first `COMPLIANCE_EVIDENCE_LIMIT` matched paths and
 * the total count, so a reply stays small while the count stays exact.
 */
function collectMatches(root: string, patterns: RegExp[]): ComplianceEvidence {
  const paths: string[] = [];
  let count = 0;
  const walk = (current: string, depth: number): void => {
    if (depth > 4) return;
    for (const entry of fs.readdirSync(current, { withFileTypes: true })) {
      if (entry.name.startsWith(".") || COMPLIANCE_SKIP_DIRS.includes(entry.name)) continue;
      const full = path.join(current, entry.name);
      if (entry.isDirectory()) { walk(full, depth + 1); continue; }
      if (patterns.some(p => p.test(entry.name))) {
        count++;
        if (paths.length < COMPLIANCE_EVIDENCE_LIMIT) paths.push(path.relative(root, full));
      }
    }
  };
  if (fs.existsSync(root)) walk(root, 0);
  return { paths, count };
}

export function auditCompliance(root: string): ComplianceReport {
  const testPatterns = [
    /\.test\.(ts|tsx|js|jsx)$/,
    /\.spec\.(ts|tsx|js|jsx)$/,
    /^test_.*\.py$/,
    /_test\.py$/,
    /_test\.go$/,
    /\.test\.rs$/,
    /.*_test\.rs$/,
  ];
  const unitTestFiles = collectMatches(root, testPatterns);
  const srcDir = path.join(root, "src");
  const docstringFiles = collectDocstrings(fs.existsSync(srcDir) ? srcDir : root, root);

  const apiDocCandidates = ["docs/api-docs", "docs/reference", "docs/api", "api-docs", "reference"];
  const apiDocPaths = apiDocCandidates.filter(rel => fs.existsSync(path.join(root, rel)));
  const changelogCandidates = ["docs/changelogs", "CHANGELOG.md", "changelog.md"];
  const changelogPaths = changelogCandidates.filter(rel => fs.existsSync(path.join(root, rel)));

  return {
    mustHave: {
      unitTests: unitTestFiles.count > 0,
      docstrings: docstringFiles.count > 0,
      unitTestFiles,
      docstringFiles,
    },
    niceToHave: {
      apiDocs: apiDocPaths.length > 0,
      changelog: changelogPaths.length > 0,
      apiDocPaths,
      changelogPaths,
    },
  };
}

/**
 * Collect the source files under `dir` that hold a docstring marker.
 *
 * The paths are relative to `root`, so the evidence names project paths.
 */
function collectDocstrings(dir: string, root: string): ComplianceEvidence {
  const paths: string[] = [];
  let count = 0;
  if (!fs.existsSync(dir)) return { paths, count };
  const markers = ["/**", "\"\"\"", "///", "## "];
  const walk = (current: string, depth: number): void => {
    if (depth > 4) return;
    for (const entry of fs.readdirSync(current, { withFileTypes: true })) {
      if (entry.name.startsWith(".") || COMPLIANCE_SKIP_DIRS.includes(entry.name)) continue;
      const full = path.join(current, entry.name);
      if (entry.isDirectory()) { walk(full, depth + 1); continue; }
      if (/\.(py|ts|tsx|js|jsx|go|rs)$/.test(entry.name)) {
        try {
          const head = fs.readFileSync(full, "utf-8").slice(0, 2000);
          if (markers.some(m => head.includes(m))) {
            count++;
            if (paths.length < COMPLIANCE_EVIDENCE_LIMIT) paths.push(path.relative(root, full));
          }
        } catch { continue; }
      }
    }
  };
  walk(dir, 0);
  return { paths, count };
}

/** The maximum number of output characters that a reply carries. */
export const MAX_COMMAND_OUTPUT_CHARS = 20000;

export interface RunResult {
  command: string[];
  output: string;
  code: number;
  /** Whether the output was cut at `MAX_COMMAND_OUTPUT_CHARS`. */
  truncated: boolean;
}

/** Cut a string at the output cap and report whether a cut happened. */
function capOutput(text: string): { text: string; truncated: boolean } {
  if (text.length <= MAX_COMMAND_OUTPUT_CHARS) return { text, truncated: false };
  return { text: text.slice(0, MAX_COMMAND_OUTPUT_CHARS), truncated: true };
}

export function runCommand(command: string[], cwd: string): RunResult {
  // The executor buffer sits above the cap, so a large log is cut by the
  // cap instead of failing with ENOBUFS.
  const maxBuffer = MAX_COMMAND_OUTPUT_CHARS * 500;
  const timeout = Number(process.env.LCCST_COMMAND_TIMEOUT ?? 300) * 1000;
  try {
    const raw = execFileSync(command[0], command.slice(1), { cwd, encoding: "utf-8", stdio: ["ignore", "pipe", "pipe"], maxBuffer, timeout }).toString().trim();
    const capped = capOutput(raw);
    return { command, output: capped.text, code: 0, truncated: capped.truncated };
  } catch (e: any) {
    const stderr = e?.stderr?.toString?.() ?? "";
    const stdout = e?.stdout?.toString?.() ?? "";
    if (e?.code === 'ETIMEDOUT' || e?.signal === 'SIGTERM') {
      const capped = capOutput((stdout + stderr).trim() || `The command exceeded ${timeout / 1000} seconds.`);
      return { command, output: capped.text, code: 124, truncated: capped.truncated };
    }
    const capped = capOutput((stdout + stderr).trim() || String(e?.message ?? e));
    return { command, output: capped.text, code: e?.status ?? 1, truncated: capped.truncated };
  }
}

export function detectTool(name: string): boolean {
  if (!name) return false;
  const suffixes = process.platform === "win32"
    ? (process.env.PATHEXT ?? ".EXE;.CMD;.BAT;.COM").split(";")
    : [""];
  const dirs = (process.env.PATH ?? "").split(path.delimiter).filter(Boolean);
  for (const dir of dirs) {
    for (const suffix of suffixes) {
      try { fs.accessSync(path.join(dir, name + suffix), fs.constants.X_OK); return true; }
      catch { /* keep looking */ }
    }
  }
  return false;
}

export interface EnvReport {
  project: ProjectInfo;
  tools: Record<string, boolean>;
  conventions: string[];
}

export function scanEnvironment(root: string): EnvReport {
  const project = detectProject(root);
  // Only the executable token names a tool. The later tokens of a test command
  // are arguments, such as the `run` and `pytest` of `uv run pytest`, so the
  // probe must not report them as installed tools.
  const executable = project.testCommand[0];
  const tools: Record<string, boolean> = {};
  if (executable) tools[executable] = detectTool(executable);
  for (const name of ["git", "jj", "hg", "svn", "fossil"]) tools[name] = detectTool(name);
  const conventions: string[] = [];
  if (fs.existsSync(path.join(root, ".editorconfig"))) conventions.push("editorconfig");
  if (fs.existsSync(path.join(root, ".prettierrc")) || fs.existsSync(path.join(root, ".prettierrc.json"))) conventions.push("prettier");
  if (fs.existsSync(path.join(root, "rustfmt.toml"))) conventions.push("rustfmt");
  if (fs.existsSync(path.join(root, ".golangci.yml"))) conventions.push("golangci-lint");
  return { project, tools, conventions };
}

// --- Atomic file write ----------------------------------------------
/**
 * Write a file through a temporary file and a rename.
 *
 * A stop in the middle of a plain write leaves a corrupt file. A rename is
 * atomic on the same file system, so a reader sees the old file or the new
 * file, never a half-written one.
 */
function writeFileAtomic(filePath: string, data: string): void {
  const tmpPath = filePath + ".tmp";
  fs.writeFileSync(tmpPath, data);
  fs.renameSync(tmpPath, filePath);
}

// --- State persistence (.lccst/state.json) ---------------------------
export interface SwarmStateData {
  phase: string;
  clusters: string[];
  currentCluster: number;
  errors: string[];
  mode?: "strict" | "lean";
  timestamp: number;
}

const DEFAULT_STATE: SwarmStateData = {
  phase: "init", clusters: [], currentCluster: 0, errors: [], timestamp: Date.now(),
};

export class SwarmState {
  private filePath: string;
  /** Structured warnings for the caller. A tool reads them from the reply. */
  readonly warnings: string[] = [];

  constructor(root: string) {
    this.filePath = path.resolve(root, ".lccst", "state.json");
    fs.mkdirSync(path.dirname(this.filePath), { recursive: true });
  }

  read(): SwarmStateData {
    try {
      if (fs.existsSync(this.filePath)) {
        const raw = fs.readFileSync(this.filePath, "utf-8").trim();
        if (raw) return { ...DEFAULT_STATE, ...JSON.parse(raw), timestamp: Date.now() };
      }
    } catch (e) {
      this.warnings.push(`corrupt state file at ${this.filePath}, returned the default state: ${String((e as Error)?.message ?? e)}`);
    }
    return { ...DEFAULT_STATE, timestamp: Date.now() };
  }

  write(data: Partial<SwarmStateData>): void {
    const merged = { ...this.read(), ...data, timestamp: Date.now() };
    try {
      writeFileAtomic(this.filePath, JSON.stringify(merged, null, 2) + "\n");
    } catch (e) {
      this.warnings.push(`state write failed at ${this.filePath}: ${String((e as Error)?.message ?? e)}`);
    }
  }

  clear(): void {
    try { if (fs.existsSync(this.filePath)) fs.unlinkSync(this.filePath); }
    catch (e) { this.warnings.push(`state clear failed at ${this.filePath}: ${String((e as Error)?.message ?? e)}`); }
  }

  get path(): string { return this.filePath; }
}

// --- Observability event logging (.lccst/events.jsonl) ---------------
/** The size cap of `events.jsonl` in bytes. Past the cap the file rotates. */
export const EVENT_FILE_MAX_BYTES = 256 * 1024;

/**
 * Append one JSON line to `events.jsonl`.
 *
 * When the file passes `EVENT_FILE_MAX_BYTES`, the file keeps the newest
 * entries up to half the cap. Logging must never break a tool, so a failure
 * here is silent by design; the state warnings carry the errors that a
 * caller must see.
 */
export function logEvent(root: string, event: Record<string, unknown>): void {
  try {
    const dir = path.resolve(root, ".lccst");
    fs.mkdirSync(dir, { recursive: true });
    const file = path.join(dir, "events.jsonl");
    const entry = { ...event, timestamp: Date.now() };
    fs.appendFileSync(file, JSON.stringify(entry) + "\n");
    if (fs.statSync(file).size > EVENT_FILE_MAX_BYTES) {
      const lines = fs.readFileSync(file, "utf-8").split("\n").filter(Boolean);
      const kept: string[] = [];
      let bytes = 0;
      for (let i = lines.length - 1; i >= 0; i--) {
        if (bytes + lines[i].length + 1 > EVENT_FILE_MAX_BYTES / 2) break;
        kept.unshift(lines[i]);
        bytes += lines[i].length + 1;
      }
      writeFileAtomic(file, kept.length > 0 ? kept.join("\n") + "\n" : "");
    }
  } catch { /* a logging failure must not fail a tool call */ }
}

// --- Hunk clustering helper -----------------------------------------
export interface Cluster {
  scope: string;
  files: string[];
  suggestion: string;
}

/**
 * Read the file lines of a `git diff --stat` output.
 *
 * The output ends with a summary line, such as `3 files changed, 7
 * insertions(+)`, which names no file. A file line holds a `|` separator, so
 * the helper keeps those lines only. The count of the result is the file count.
 */
export function diffStatFiles(stat: string): string[] {
  return stat.split("\n").map(line => line.trim()).filter(line => line.includes("|"));
}

export interface GitChanges {
  /** Whether git answered. A false value means the path is no repository. */
  ok: boolean;
  /** File lines of `git diff --cached --stat`. */
  staged: string[];
  /** File lines of `git diff --stat`. */
  unstaged: string[];
  /** Paths that `git status --porcelain` marks untracked (`??`). */
  untracked: string[];
}

/**
 * Read the changed files of a Git working tree.
 *
 * A commit plan must see a new file, so the untracked paths join the staged
 * and the unstaged file lines. The commands run without a shell.
 */
export function gitChanges(root: string): GitChanges {
  const empty: GitChanges = { ok: false, staged: [], unstaged: [], untracked: [] };
  try {
    const stat = (args: string[]): string[] =>
      diffStatFiles(execFileSync("git", args, { cwd: root, encoding: "utf-8", stdio: ["ignore", "pipe", "pipe"] }).toString().trim());
    const staged = stat(["diff", "--cached", "--stat"]);
    const unstaged = stat(["diff", "--stat"]);
    const porcelain = execFileSync("git", ["status", "--porcelain"], { cwd: root, encoding: "utf-8", stdio: ["ignore", "pipe", "pipe"] }).toString();
    const untracked = porcelain.split("\n")
      .map(line => line.trim())
      .filter(line => line.startsWith("??"))
      .map(line => line.slice(2).trim())
      .filter(Boolean);
    return { ok: true, staged, unstaged, untracked };
  } catch {
    return empty;
  }
}

// --- Version control adapters ---------------------------------------
/** Version control systems whose changes the server reads. */
export type VcsSystem = "git" | "jj" | "hg" | "svn" | "fossil";

/** Changed files as one version control system reports them. */
export interface VcsChanges extends GitChanges {
  /** The system that read the changes. */
  system: VcsSystem;
}

/** One adapter for a system that has no staging area. */
export interface VcsAdapter {
  system: Exclude<VcsSystem, "git">;
  /** Entry that marks the workspace root. */
  marker: string;
  /** Executable that lists the workspace changes. */
  executable: string;
  /** Arguments for the status command. */
  args: string[];
  /** Split status output into changed paths and untracked paths. */
  parse: (output: string) => { changed: string[]; untracked: string[] };
}

/**
 * Parse the one-letter status lines of jj, hg, and svn.
 *
 * A line holds a status letter, optional svn column markers, and a path. A
 * question mark marks an untracked path. Every other letter marks a change.
 */
export function parseShortStatus(output: string): { changed: string[]; untracked: string[] } {
  const changed: string[] = [];
  const untracked: string[] = [];
  for (const line of output.split("\n")) {
    const match = /^\s*([MADRC?!])\s+(?:\+\s+)?(\S.*?)\s*$/.exec(line);
    if (!match) continue;
    if (match[1] === "?") untracked.push(match[2]);
    else changed.push(match[2]);
  }
  return { changed, untracked };
}

/**
 * Parse the word status lines of fossil.
 *
 * Fossil prints other fields, such as `repository:`. Only a known status word
 * followed by a path names a change. `EXTRA` and `UNKNOWN` name untracked paths.
 */
export function parseFossilStatus(output: string): { changed: string[]; untracked: string[] } {
  const changed: string[] = [];
  const untracked: string[] = [];
  for (const line of output.split("\n")) {
    const match = /^\s*(ADDED|CHANGED|DELETED|MISSING|CONFLICT|EXTRA|UNKNOWN)\s+(\S.*?)\s*$/i.exec(line);
    if (!match) continue;
    if (["EXTRA", "UNKNOWN"].includes(match[1].toUpperCase())) untracked.push(match[2]);
    else changed.push(match[2]);
  }
  return { changed, untracked };
}

/** Adapters for the systems that have no staging area. */
export const VCS_ADAPTERS: Record<Exclude<VcsSystem, "git">, VcsAdapter> = {
  jj: { system: "jj", marker: ".jj", executable: "jj", args: ["status"], parse: parseShortStatus },
  hg: { system: "hg", marker: ".hg", executable: "hg", args: ["status"], parse: parseShortStatus },
  svn: { system: "svn", marker: ".svn", executable: "svn", args: ["status"], parse: parseShortStatus },
  fossil: {
    system: "fossil", marker: ".fslckout", executable: "fossil",
    args: ["changes", "--differ"], parse: parseFossilStatus,
  },
};

/**
 * Find the version control system of a workspace from its root marker.
 *
 * Git wins when a workspace holds more than one marker, such as a colocated jj
 * and Git repository. A workspace with no marker falls back to Git, so a caller
 * outside a repository keeps the previous behaviour.
 */
export function detectVcs(root: string): VcsSystem {
  const markers: Array<[VcsSystem, string]> = [["git", ".git"]];
  for (const adapter of Object.values(VCS_ADAPTERS)) {
    markers.push([adapter.system, adapter.marker]);
  }
  for (const [system, marker] of markers) {
    if (fs.existsSync(path.join(root, marker))) return system;
  }
  return "git";
}

/**
 * Read the changed files of a workspace through its version control system.
 *
 * The root marker selects the system unless the caller names one. An absent
 * tool or a failed status command returns an empty result with `ok` false.
 */
export function vcsChanges(root: string, system: VcsSystem = detectVcs(root)): VcsChanges {
  if (system === "git") return { ...gitChanges(root), system };
  const adapter = VCS_ADAPTERS[system];
  const empty: VcsChanges = { ok: false, system, staged: [], unstaged: [], untracked: [] };
  if (!detectTool(adapter.executable)) return empty;
  try {
    const output = execFileSync(adapter.executable, adapter.args, {
      cwd: root, encoding: "utf-8", stdio: ["ignore", "pipe", "pipe"],
    }).toString();
    const { changed, untracked } = adapter.parse(output);
    return { ...empty, ok: true, unstaged: changed, untracked };
  } catch {
    return empty;
  }
}

/**
 * Group file paths by their top-level directory into commit clusters.
 *
 * A path without a slash belongs to the `root` scope. Each cluster carries a
 * commit-message suggestion.
 */
export function clusterPaths(paths: string[]): Cluster[] {
  if (paths.length === 0) return [];
  const groups: Record<string, string[]> = {};
  for (const f of paths) {
    const dir = f.includes("/") ? f.split("/")[0] : "root";
    if (!groups[dir]) groups[dir] = [];
    groups[dir].push(f);
  }
  return Object.entries(groups).map(([scope, fileList]) => {
    const type = scope === "root" ? "chore" : "feat";
    return { scope, files: fileList, suggestion: `${type}(${scope}): apply ${fileList.length} file change(s)` };
  });
}

export function clusterHunks(lines: string[]): Cluster[] {
  const files = lines
    .map(line => (line.includes("|") ? (line.split("|")[0] || "") : line).trim())
    .filter(Boolean);
  if (files.length === 0) return [{ scope: "root", files: lines, suggestion: "chore: apply workspace changes" }];
  return clusterPaths(files);
}

// --- MCP Server -----------------------------------------------------
const server = new McpServer({
  name: "lccst-locust",
  version: "4.10.0",
});

// Prompt: load SKILL.md into context
server.registerPrompt("swarm", {
  description: "Return the SKILL.md content for the active workspace.",
}, async () => {
  try {
    const skillContent = fs.readFileSync(path.resolve(ROOT, "SKILL.md"), "utf-8");
    return {
      messages: [{
        role: "user",
        content: { type: "text", text: `Active workspace root: ${WORKSPACE}\n\nExecute the following system skill framework precisely:\n\n${skillContent}` },
      }],
    };
  } catch (error: any) {
    return {
      messages: [{
        role: "user",
        content: { type: "text", text: `Internal Error loading downstream blueprint: ${error.message}` },
      }],
    };
  }
});

// Tool: /init
/** The implementation guidance that mirrors the execution checklist of SKILL.md. */
export const WEAK_MODEL_GUIDANCE: string[] = [
  "Implement only the behaviour the task asks for, write each part once, and do not restate the rules in comments. A docstring that describes the behaviour of a public export is content, not a restatement. Do not pad the test file. Extra lines that the behaviour needs are acceptable; extra lines that add no behaviour are waste.",
  "Put each required behaviour into the source file itself. A behaviour that exists only in a test or in reply commentary is not implemented.",
  "Make one plan and implement it in bounded steps. Do not restate the plan between steps, do not re-read a file you already read, and do not loop on read-only inspection.",
];

/** The `mode` argument that every state-changing tool accepts. */
const MODE_ARG = z.enum(["strict", "lean"]).optional().default("strict").describe(
  "Protocol defence level. The server records the mode; the caller enforces it."
);

server.registerTool("init", {
  description: "Map project conventions and verify local environment state.",
  inputSchema: {
    path: z.string().optional().default(".").describe("Workspace-relative or absolute target path; default is the workspace root."),
    mode: MODE_ARG,
  },
  outputSchema: ENVELOPE_OUTPUT_SCHEMA,
}, async (args) => {
  const target = resolveTarget(args?.path);
  if (!target) {
    return errorReply("/init", targetError(args?.path));
  }

  const mode = args?.mode ?? "strict";
  const env = scanEnvironment(target);
  const tooling = discoverTooling(target);
  const state = new SwarmState(target);
  state.write({ phase: "init", mode });
  logEvent(target, { event: "init", project: env.project.type, manifest: env.project.manifest, mode });
  const jh = await jhCall("version");

  return envelope("/init", {
    target,
    project_type: env.project.type,
    manifest: env.project.manifest || "(none detected)",
    tools_available: Object.entries(env.tools).filter(([, v]) => v).map(([k]) => k).join(", ") || "none",
    test_command: env.project.testCommand.join(" ") || "(none)",
    make_targets: tooling.makeTargets.join(", ") || "(none)",
    script_helpers: tooling.shellScripts.join(", ") || "(none)",
    task_runners: tooling.taskRunners,
    conventions: env.conventions,
    mode,
    mode_enforcement: "caller_duty",
    guidance: [...WEAK_MODEL_GUIDANCE],
    ...(jh ? { jh } : {}),
    ...(state.warnings.length > 0 ? { state_warnings: state.warnings } : {}),
  }, "Run /swarm to begin execution.");
});

// Tool: /audit
server.registerTool("audit", {
  description: "Scan workspace diffs and present an ultra-lean commit plan.",
  inputSchema: {
    path: z.string().optional().default(".").describe("Workspace-relative or absolute target path; default is the workspace root."),
    mode: MODE_ARG,
  },
  outputSchema: ENVELOPE_OUTPUT_SCHEMA,
}, async (args) => {
  const target = resolveTarget(args?.path);
  if (!target) {
    return errorReply("/audit", targetError(args?.path));
  }

  const mode = args?.mode ?? "strict";
  const state = new SwarmState(target);
  logEvent(target, { event: "audit_start", mode });
  const jh = await jhCall("check", { path: target, auditOnly: true });

  const changes = vcsChanges(target);
  if (!changes.ok) {
    return errorReply("/audit", `${target} has no readable version control system, or its tool is unavailable.`);
  }
  state.write({ phase: "audit", mode });

  if (changes.staged.length === 0 && changes.unstaged.length === 0 && changes.untracked.length === 0) {
    return envelope("/audit", {
      phase: "clean",
      path: target,
      vcs: changes.system,
      mode,
      mode_enforcement: "caller_duty",
      ...(jh ? { jh } : {}),
    }, "Working tree clean.");
  }

  const stagedClusters = clusterHunks(changes.staged);
  const unstagedClusters = clusterHunks(changes.unstaged);
  const untrackedClusters = clusterPaths(changes.untracked);
  const totalFiles = changes.staged.length + changes.unstaged.length + changes.untracked.length;

  if (changes.staged.length > 0) {
    state.write({ clusters: stagedClusters.map(c => c.suggestion) });
  }

  return envelope("/audit", {
    path: target,
    vcs: changes.system,
    staged_files: changes.staged.length,
    unstaged_files: changes.unstaged.length,
    untracked_files: changes.untracked.length,
    total_files: totalFiles,
    staged: stagedClusters.map(c => ({ scope: c.scope, files: c.files, suggestion: c.suggestion })),
    unstaged: unstagedClusters.map(c => ({ scope: c.scope, files: c.files, suggestion: c.suggestion })),
    untracked: untrackedClusters.map(c => ({ scope: c.scope, files: c.files, suggestion: c.suggestion })),
    mode,
    mode_enforcement: "caller_duty",
    guidance: [...WEAK_MODEL_GUIDANCE],
    ...(jh ? { jh } : {}),
    ...(state.warnings.length > 0 ? { state_warnings: state.warnings } : {}),
  }, "Review the commit plan above. Stage each cluster and commit it; the server does not commit.");
});

// Tool: /swarm
server.registerTool("swarm", {
  description: "Discover and cluster workspace changes into a commit plan. The caller stages and commits each cluster; the server does not lint, split, or commit.",
  inputSchema: {
    path: z.string().optional().default(".").describe("Workspace-relative or absolute target path; default is the workspace root."),
    dryRun: z.boolean().optional().default(false).describe("Dry-run mode (no mutations)."),
    abort: z.boolean().optional().default(false).describe("Abort an interrupted swarm and clear state."),
    mode: MODE_ARG,
  },
  outputSchema: ENVELOPE_OUTPUT_SCHEMA,
}, async (args) => {
  const target = resolveTarget(args?.path);
  if (!target) {
    return errorReply("/swarm", targetError(args?.path));
  }
  const dryRun = args?.dryRun === true;
  const abort = args?.abort === true;
  const mode = args?.mode ?? "strict";

  if (abort) {
    const state = new SwarmState(target);
    state.clear();
    return envelope("/swarm", { phase: "aborted", path: target, mode }, "State cleared. Run /init to begin again.");
  }

  const state = new SwarmState(target);

  const project = detectProject(target);
  const testCmd = resolveCommand(target, "test");
  logEvent(target, { event: "swarm_start", project: project.type, dryRun, mode });
  if (!testCmd) {
    return envelope("/swarm", { phase: "error", reason: "no_test_runner", mode }, "No test runner detected. Cannot execute swarm.", false);
  }

  const formatCmd = resolveCommand(target, "format");
  const changes = vcsChanges(target);
  const statPath = (line: string): string => (line.split("|")[0] || "").trim();
  const changedFiles = [...new Set([
    ...changes.staged.map(statPath),
    ...changes.unstaged.map(statPath),
    ...changes.untracked,
  ].filter(Boolean))];
  const clusterPlan = clusterPaths(changedFiles).map(c => ({
    scope: c.scope,
    files: c.files,
    suggestion: c.suggestion,
    test_command: testCmd.join(" "),
    format_command: formatCmd ? formatCmd.join(" ") : "(none detected)",
  }));

  if (!dryRun) {
    state.write({ phase: "swarm_cluster", clusters: clusterPlan.map(c => c.suggestion), mode });
  }
  logEvent(target, { event: "swarm_cluster", clusters: clusterPlan.length, dryRun });
  const jhResults = {
    plan: await jhCall("plan", { path: target }),
    check: await jhCall("check", { path: target, auditOnly: true }),
    clear: await jhCall("clear", { path: target, dryRun: true }),
  };
  const hasJh = Object.values(jhResults).some((value) => value !== null);

  return envelope("/swarm", {
    phase: "swarm_cluster",
    project: project.type,
    manifest: project.manifest,
    vcs: changes.system,
    dry_run: dryRun,
    changes_ok: changes.ok,
    changed_files: changedFiles.length,
    clusters: clusterPlan,
    test_command: testCmd.join(" "),
    format_command: formatCmd ? formatCmd.join(" ") : "(none detected)",
    mode,
    mode_enforcement: "caller_duty",
    commit_boundary: "The server does not commit. The caller stages each cluster and creates the atomic commit.",
    ...(hasJh ? { jh: jhResults } : {}),
    ...(state.warnings.length > 0 ? { state_warnings: state.warnings } : {}),
  }, dryRun
    ? "Dry-run complete. No state persisted. Stage each cluster and commit it."
    : "Stage each cluster in turn and commit it. The server does not commit.");
});

// --- Shared runner for project-step tools ----------------------------
function runStepTool(kind: ProjectStep, args?: { path?: string; dryRun?: boolean; mode?: "strict" | "lean" }): ToolReply {
  const target = resolveTarget(args?.path);
  if (!target) {
    return errorReply(`/${kind}`, targetError(args?.path));
  }
  const dryRun = args?.dryRun === true;
  const mode = args?.mode ?? "strict";
  const cmd = resolveCommand(target, kind);
  if (!cmd) {
    return envelope(`/${kind}`, { phase: "skipped", reason: "no_command", mode, mode_enforcement: "caller_duty" }, `No ${kind} command detected.`);
  }
  if (dryRun) {
    return envelope(`/${kind}`, { phase: "dry_run", command: cmd.join(" "), mode, mode_enforcement: "caller_duty" }, `[DRY-RUN] ${cmd.join(" ")}`);
  }
  const result = runCommand(cmd, target);
  logEvent(target, { event: `${kind}_run`, command: cmd.join(" "), exitCode: result.code });
  return envelope(`/${kind}`, {
    phase: "complete",
    command: cmd.join(" "),
    exitCode: result.code,
    output: result.output || "(no output)",
    truncated: result.truncated,
    mode,
    mode_enforcement: "caller_duty",
  }, result.code === 0
    ? `The ${kind} step passed. Continue with the next step.`
    : `The ${kind} step failed. Fix the failure, then run /${kind} again.`);
}

// Tool: /tooling
server.registerTool("tooling", {
  description: "Inventory native tooling: Makefile targets, package.json scripts, and scripts/ helpers.",
  inputSchema: { path: z.string().optional().default(".").describe("Workspace-relative or absolute target path; default is the workspace root.") },
  outputSchema: ENVELOPE_OUTPUT_SCHEMA,
}, async (args) => {
  const target = resolveTarget(args?.path);
  if (!target) {
    return errorReply("/tooling", targetError(args?.path));
  }
  const t = discoverTooling(target);
  return envelope("/tooling", {
    make_targets: t.makeTargets,
    shell_scripts: t.shellScripts,
    package_scripts: Object.keys(t.packageScripts),
    task_runners: t.taskRunners,
  }, "Tooling inventory complete.");
});

// Tool: /lint
server.registerTool("lint", {
  description: "Run the project lint command (Makefile `lint` target first, then manifest lint).",
  inputSchema: {
    path: z.string().optional().default(".").describe("Workspace-relative or absolute target path; default is the workspace root."),
    dryRun: z.boolean().optional().default(false).describe("Dry-run mode (no mutations)."),
    mode: MODE_ARG,
  },
  outputSchema: ENVELOPE_OUTPUT_SCHEMA,
}, async (args) => runStepTool("lint", args));

// Tool: /format
server.registerTool("format", {
  description: "Run the project format command (Makefile `format` target first, then manifest format).",
  inputSchema: {
    path: z.string().optional().default(".").describe("Workspace-relative or absolute target path; default is the workspace root."),
    dryRun: z.boolean().optional().default(false).describe("Dry-run mode (no mutations)."),
    mode: MODE_ARG,
  },
  outputSchema: ENVELOPE_OUTPUT_SCHEMA,
}, async (args) => runStepTool("format", args));

// Tool: /test
server.registerTool("test", {
  description: "Run the project test command (Makefile `test` target first, then manifest test).",
  inputSchema: {
    path: z.string().optional().default(".").describe("Workspace-relative or absolute target path; default is the workspace root."),
    dryRun: z.boolean().optional().default(false).describe("Dry-run mode (no mutations)."),
    mode: MODE_ARG,
  },
  outputSchema: ENVELOPE_OUTPUT_SCHEMA,
}, async (args) => runStepTool("test", args));

// Tool: /build
server.registerTool("build", {
  description: "Run the project build command (Makefile `build` target first, then manifest build).",
  inputSchema: {
    path: z.string().optional().default(".").describe("Workspace-relative or absolute target path; default is the workspace root."),
    dryRun: z.boolean().optional().default(false).describe("Dry-run mode (no mutations)."),
    mode: MODE_ARG,
  },
  outputSchema: ENVELOPE_OUTPUT_SCHEMA,
}, async (args) => runStepTool("build", args));

// --- Verify gate ----------------------------------------------------
export interface VerifyReport {
  /** One entry per step. A later step after a failure is reported, not run. */
  results: Record<string, unknown>;
  /** The number of steps that ran and failed. */
  failures: number;
}

/**
 * Run the quality gate: format, lint, test, build.
 *
 * The gate covers all four steps. A step with no command is `skipped`, a
 * step after a failure is `skipped_after_failure`, and a dry run reports
 * `dry_run` for every runnable step. A failed step is never hidden.
 */
export function runVerifySteps(root: string, dryRun: boolean): VerifyReport {
  const steps: ProjectStep[] = ["format", "lint", "test", "build"];
  const results: Record<string, unknown> = {};
  let failed = 0;
  let failedEarlier = false;
  for (const step of steps) {
    const cmd = resolveCommand(root, step);
    if (!cmd) {
      results[step] = "skipped";
      continue;
    }
    if (dryRun) {
      results[step] = "dry_run";
      continue;
    }
    if (failedEarlier) {
      results[step] = "skipped_after_failure";
      continue;
    }
    const result = runCommand(cmd, root);
    logEvent(root, { event: `${step}_run`, command: cmd.join(" "), exitCode: result.code });
    results[step] = { exitCode: result.code, output: result.output, truncated: result.truncated };
    if (result.code !== 0) {
      failed++;
      failedEarlier = true;
    }
  }
  return { results, failures: failed };
}

// Tool: /verify
server.registerTool("verify", {
  description: "Run the full quality gate: format, lint, test, build. Reports a later step as skipped_after_failure when an earlier step fails.",
  inputSchema: {
    path: z.string().optional().default(".").describe("Workspace-relative or absolute target path; default is the workspace root."),
    dryRun: z.boolean().optional().default(false).describe("Dry-run mode (no mutations)."),
    mode: MODE_ARG,
  },
  outputSchema: ENVELOPE_OUTPUT_SCHEMA,
}, async (args) => {
  const target = resolveTarget(args?.path);
  if (!target) {
    return errorReply("/verify", targetError(args?.path));
  }
  const dryRun = args?.dryRun === true;
  const mode = args?.mode ?? "strict";
  const report = runVerifySteps(target, dryRun);
  const state = new SwarmState(target);
  state.clear();
  const jh = await jhCall("check", { path: target, auditOnly: true });
  return envelope("/verify", {
    dry_run: dryRun,
    steps: report.results,
    failures: report.failures,
    mode,
    mode_enforcement: "caller_duty",
    ...(jh ? { jh } : {}),
    ...(state.warnings.length > 0 ? { state_warnings: state.warnings } : {}),
  }, report.failures === 0 ? "PASS" : `Fix the ${report.failures} failing step(s), then run /verify again.`);
});

// Tool: /compliance
server.registerTool("compliance", {
  description: "Audit deliverable tiers: must-haves (unit tests, docstrings) and nice-to-haves (API docs, changelog).",
  inputSchema: { path: z.string().optional().default(".").describe("Workspace-relative or absolute target path; default is the workspace root.") },
  outputSchema: ENVELOPE_OUTPUT_SCHEMA,
}, async (args) => {
  const target = resolveTarget(args?.path);
  if (!target) {
    return errorReply("/compliance", targetError(args?.path));
  }
  const report = auditCompliance(target);
  logEvent(target, { event: "compliance_audit", report });
  const jh = await jhCall("check", { path: target, auditOnly: true });
  return envelope("/compliance", {
    must_have: {
      unit_tests: report.mustHave.unitTests,
      unit_tests_count: report.mustHave.unitTestFiles.count,
      unit_tests_evidence: report.mustHave.unitTestFiles.paths,
      docstrings: report.mustHave.docstrings,
      docstrings_count: report.mustHave.docstringFiles.count,
      docstrings_evidence: report.mustHave.docstringFiles.paths,
    },
    nice_to_have: {
      api_docs: report.niceToHave.apiDocs,
      api_docs_evidence: report.niceToHave.apiDocPaths,
      changelog: report.niceToHave.changelog,
      changelog_evidence: report.niceToHave.changelogPaths,
    },
    ...(jh ? { jh } : {}),
  }, "Audit complete.");
});

// Tool: /version
server.registerTool("version", {
description: "Report the lccst protocol and server version.",
  inputSchema: {},
  outputSchema: ENVELOPE_OUTPUT_SCHEMA,
}, async () => {
  let pkgVersion = "(unknown)";
  try {
    const pkg = JSON.parse(fs.readFileSync(path.resolve(ROOT, "package.json"), "utf-8"));
    pkgVersion = pkg.version ?? "(unknown)";
  } catch { /* ignore */ }
  let jhVersion = "(not installed)";
  try {
    const jhPkg = JSON.parse(fs.readFileSync(path.resolve(ROOT, "..", "jh", "package.json"), "utf-8"));
    jhVersion = jhPkg.version ?? jhVersion;
  } catch { /* ignore */ }
  return envelope("/version", {
    version: pkgVersion,
    jh_version: jhVersion,
  }, `lccst v${pkgVersion}; jh v${jhVersion}`);
});

// --- Protocol command definitions ----------------------------------
export interface ProtocolCommand {
  name: string;
  description: string;
  args: string[];
}

/**
 * Cross-skill calls that lccst declares to jh, keyed by lccst command.
 *
 * The entries mirror the table in SKILL.md. An empty list names a command
 * that makes no call into jh. Calls are skill-level guidance unless the
 * tool payload names an `jh` field.
 */
export const LCCST_TO_JH: Readonly<Record<string, readonly string[]>> = {
  "/init": ["/jh:version"],
  "/audit": ["/jh:check"],
  "/swarm": ["/jh:plan", "/jh:check", "/jh:clear"],
  "/tooling": [],
  "/lint": [],
  "/format": [],
  "/test": [],
  "/build": [],
  "/verify": ["/jh:check"],
  "/compliance": ["/jh:check"],
  "/version": [],
};

/** Options for one call into jh. */
export interface JhCallOptions {
  /** Workspace path passed to jh. */
  path?: string;
  /** Use jh check in audit-only mode so it never calls lccst back. */
  auditOnly?: boolean;
  /** Preview a state-changing jh command. */
  dryRun?: boolean;
}

/**
 * Build the arguments of one MCP call into jh.
 *
 * The caller marker and call depth enforce the one-hop rule. A check call
 * defaults to audit-only mode.
 */
export function jhCallArguments(command: string, options: JhCallOptions = {}): Record<string, unknown> {
  const args: Record<string, unknown> = { caller: "lccst", callDepth: 1 };
  if (options.path !== undefined) args.path = options.path;
  if (command === "check") args.auditOnly = options.auditOnly ?? true;
  if (options.dryRun !== undefined) args.dryRun = options.dryRun;
  return args;
}

/** Resolve the local jh MCP server, or return null when jh is absent. */
function jhServerPath(): string | null {
  const configured = process.env.LCCST_JH_PATH?.trim();
  if (configured?.toLowerCase() === "none") return null;
  const candidates = configured
    ? [path.resolve(configured), path.resolve(ROOT, "..", "jh", "dist", "index.js")]
    : [path.resolve(ROOT, "..", "jh", "dist", "index.js")];
  return candidates.find((candidate) => fs.existsSync(candidate)) ?? null;
}

/**
 * Invoke one jh MCP tool through the local server, or report absence.
 *
 * `null` means that jh is not installed. The caller keeps its local
 * behaviour in that case.
 */
export async function invokeJh(
  command: string,
  options: JhCallOptions = {},
): Promise<unknown | null> {
  const server = jhServerPath();
  if (!server) return null;
  return new Promise((resolve, reject) => {
    const child = spawn(process.execPath, [server], { stdio: ["pipe", "pipe", "pipe"] });
    let buffer = "";
    let settled = false;
    const timer = setTimeout(() => finish(new Error("jh call timed out")), 20000);
    const finish = (error: Error | null, value?: unknown) => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      child.kill();
      if (error) reject(error);
      else resolve(value);
    };
    child.stdout.setEncoding("utf-8");
    child.stdout.on("data", (chunk: string) => {
      buffer += chunk;
      let end = buffer.indexOf("\n");
      while (end >= 0 && !settled) {
        const line = buffer.slice(0, end).trim();
        buffer = buffer.slice(end + 1);
        if (line) {
          try {
            const frame = JSON.parse(line) as { id?: number };
            if (frame.id === 2) {
              finish(null, frame);
              return;
            }
          } catch {
            // A non-JSON line is a server log, not a reply frame.
          }
        }
        end = buffer.indexOf("\n");
      }
    });
    child.on("error", (error) => finish(error));
    child.on("exit", () => finish(new Error("jh call ended without a reply")));
    child.stdin.on("error", (error) => finish(error));
    child.stderr.resume();
    child.stdin.write(
      JSON.stringify({
        jsonrpc: "2.0",
        id: 1,
        method: "initialize",
        params: {
          protocolVersion: "2025-06-18",
          capabilities: {},
          clientInfo: { name: "lccst", version: "4.10.0" },
        },
      }) + "\n",
    );
    child.stdin.write(JSON.stringify({ jsonrpc: "2.0", method: "notifications/initialized" }) + "\n");
    child.stdin.write(
      JSON.stringify({
        jsonrpc: "2.0",
        id: 2,
        method: "tools/call",
        params: { name: command, arguments: jhCallArguments(command, options) },
      }) + "\n",
    );
  });
}

/** Read the jh tool envelope from one reply, or null when jh is absent. */
export function jhEnvelope(reply: unknown): Record<string, unknown> | null {
  if (!reply || typeof reply !== "object") return null;
  const result = (reply as { result?: { structuredContent?: unknown } }).result;
  if (!result || typeof result !== "object") return null;
  const envelope = (result as { structuredContent?: unknown }).structuredContent;
  if (!envelope || typeof envelope !== "object") return null;
  const value = envelope as Record<string, unknown>;
  if (value.success === false) return null;
  return value;
}

/** Invoke jh and read its envelope, or report absence as null. */
async function jhCall(command: string, options: JhCallOptions = {}): Promise<unknown | null> {
  try {
    return jhEnvelope(await invokeJh(command, options));
  } catch {
    return null;
  }
}

export const PROTOCOL_COMMANDS: ProtocolCommand[] = [
  { name: "init", description: "Map project conventions and verify local environment state.", args: ["path", "mode"] },
  { name: "audit", description: "Scan workspace diffs and present an ultra-lean commit plan.", args: ["path", "mode"] },
  { name: "swarm", description: "Discover and cluster workspace changes into a commit plan. The caller stages and commits each cluster; the server does not lint, split, or commit.", args: ["path", "mode", "dryRun", "abort"] },
  { name: "tooling", description: "Inventory native tooling: Makefile targets, package.json scripts, and scripts/ helpers.", args: ["path"] },
  { name: "lint", description: "Run the project lint command (Makefile `lint` target first, then manifest lint).", args: ["path", "mode", "dryRun"] },
  { name: "format", description: "Run the project format command (Makefile `format` target first, then manifest format).", args: ["path", "mode", "dryRun"] },
  { name: "test", description: "Run the project test command (Makefile `test` target first, then manifest test).", args: ["path", "mode", "dryRun"] },
  { name: "build", description: "Run the project build command (Makefile `build` target first, then manifest build).", args: ["path", "mode", "dryRun"] },
  { name: "verify", description: "Run the full quality gate: format, lint, test, build. Reports a later step as skipped_after_failure when an earlier step fails.", args: ["path", "mode", "dryRun"] },
  { name: "compliance", description: "Audit deliverable tiers: must-haves (unit tests, docstrings) and nice-to-haves (API docs, changelog).", args: ["path"] },
  { name: "version", description: "Report the lccst protocol and server version.", args: [] },
];

// --- Start transport (only when run directly, not when imported) ----
const isMainModule = process.argv[1] && (
  fileURLToPath(import.meta.url) === path.resolve(process.argv[1])
);
if (isMainModule) {
  const transport = new StdioServerTransport();
  await server.connect(transport);
}
