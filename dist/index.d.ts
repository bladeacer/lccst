export declare function resolveTarget(raw: string | undefined, base?: string): string | null;
export interface ProjectInfo {
    type: "python" | "node" | "go" | "rust" | "cmake" | "makefile" | "unknown";
    manifest: string;
    testCommand: string[];
    formatCommand?: string[];
    lintCommand?: string[];
    buildCommand?: string[];
}
export declare function detectProject(root: string): ProjectInfo;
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
export declare function listMakeTargets(root: string): string[];
export declare function listPackageScripts(root: string): Record<string, string>;
export declare function listShellScripts(root: string): string[];
export declare function discoverTooling(root: string): ToolingReport;
export type ProjectStep = "test" | "lint" | "format" | "build";
/** Say whether a mise.toml declares the task, by section or by key. */
export declare function declaresMiseTask(root: string, kind: ProjectStep): boolean;
/** Say whether a justfile declares the recipe. */
export declare function declaresJustRecipe(root: string, kind: ProjectStep): boolean;
/** Say whether a Taskfile.yml declares the task under its tasks table. */
export declare function declaresTaskfileTask(root: string, kind: ProjectStep): boolean;
/** Resolve the command for one step through the Tooling Ladder. */
export declare function resolveCommand(root: string, kind: ProjectStep): string[] | null;
/** The most evidence paths that one reply lists. The count is always exact. */
export declare const COMPLIANCE_EVIDENCE_LIMIT = 10;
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
export declare function auditCompliance(root: string): ComplianceReport;
/** The maximum number of output characters that a reply carries. */
export declare const MAX_COMMAND_OUTPUT_CHARS = 20000;
export interface RunResult {
    command: string[];
    output: string;
    code: number;
    /** Whether the output was cut at `MAX_COMMAND_OUTPUT_CHARS`. */
    truncated: boolean;
}
export declare function runCommand(command: string[], cwd: string): RunResult;
export declare function detectTool(name: string): boolean;
export interface EnvReport {
    project: ProjectInfo;
    tools: Record<string, boolean>;
    conventions: string[];
}
export declare function scanEnvironment(root: string): EnvReport;
export interface SwarmStateData {
    phase: string;
    clusters: string[];
    currentCluster: number;
    errors: string[];
    mode?: "strict" | "lean";
    timestamp: number;
}
export declare class SwarmState {
    private filePath;
    /** Structured warnings for the caller. A tool reads them from the reply. */
    readonly warnings: string[];
    constructor(root: string);
    read(): SwarmStateData;
    write(data: Partial<SwarmStateData>): void;
    clear(): void;
    get path(): string;
}
/** The size cap of `events.jsonl` in bytes. Past the cap the file rotates. */
export declare const EVENT_FILE_MAX_BYTES: number;
/**
 * Append one JSON line to `events.jsonl`.
 *
 * When the file passes `EVENT_FILE_MAX_BYTES`, the file keeps the newest
 * entries up to half the cap. Logging must never break a tool, so a failure
 * here is silent by design; the state warnings carry the errors that a
 * caller must see.
 */
export declare function logEvent(root: string, event: Record<string, unknown>): void;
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
export declare function diffStatFiles(stat: string): string[];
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
export declare function gitChanges(root: string): GitChanges;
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
    parse: (output: string) => {
        changed: string[];
        untracked: string[];
    };
}
/**
 * Parse the one-letter status lines of jj, hg, and svn.
 *
 * A line holds a status letter, optional svn column markers, and a path. A
 * question mark marks an untracked path. Every other letter marks a change.
 */
export declare function parseShortStatus(output: string): {
    changed: string[];
    untracked: string[];
};
/**
 * Parse the word status lines of fossil.
 *
 * Fossil prints other fields, such as `repository:`. Only a known status word
 * followed by a path names a change. `EXTRA` and `UNKNOWN` name untracked paths.
 */
export declare function parseFossilStatus(output: string): {
    changed: string[];
    untracked: string[];
};
/** Adapters for the systems that have no staging area. */
export declare const VCS_ADAPTERS: Record<Exclude<VcsSystem, "git">, VcsAdapter>;
/**
 * Find the version control system of a workspace from its root marker.
 *
 * Git wins when a workspace holds more than one marker, such as a colocated jj
 * and Git repository. A workspace with no marker falls back to Git, so a caller
 * outside a repository keeps the previous behaviour.
 */
export declare function detectVcs(root: string): VcsSystem;
/**
 * Read the changed files of a workspace through its version control system.
 *
 * The root marker selects the system unless the caller names one. An absent
 * tool or a failed status command returns an empty result with `ok` false.
 */
export declare function vcsChanges(root: string, system?: VcsSystem): VcsChanges;
/**
 * Group file paths by their top-level directory into commit clusters.
 *
 * A path without a slash belongs to the `root` scope. Each cluster carries a
 * commit-message suggestion.
 */
export declare function clusterPaths(paths: string[]): Cluster[];
export declare function clusterHunks(lines: string[]): Cluster[];
/** The implementation guidance that mirrors the execution checklist of SKILL.md. */
export declare const WEAK_MODEL_GUIDANCE: string[];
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
export declare function runVerifySteps(root: string, dryRun: boolean): VerifyReport;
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
export declare const LCCST_TO_JH: Readonly<Record<string, readonly string[]>>;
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
export declare function jhCallArguments(command: string, options?: JhCallOptions): Record<string, unknown>;
/**
 * Invoke one jh MCP tool through the local server, or report absence.
 *
 * `null` means that jh is not installed. The caller keeps its local
 * behaviour in that case.
 */
export declare function invokeJh(command: string, options?: JhCallOptions): Promise<unknown | null>;
/** Read the jh tool envelope from one reply, or null when jh is absent. */
export declare function jhEnvelope(reply: unknown): Record<string, unknown> | null;
export declare const PROTOCOL_COMMANDS: ProtocolCommand[];
