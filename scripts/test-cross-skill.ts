import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import {
  invokeJh,
  jhCallArguments,
  jhEnvelope,
  LCCST_TO_JH,
} from "../src/index.ts";

let passed = 0;

function check(name: string, fn: () => void): void {
  fn();
  passed++;
  console.log(`Pass: ${name}`);
}

async function checkAsync(name: string, fn: () => Promise<void>): Promise<void> {
  await fn();
  passed++;
  console.log(`Pass: ${name}`);
}

function parseSkillCommands(content: string): string[] {
  const match = /enum:\s*\[([^\]]+)\]/.exec(content);
  assert.ok(match, "the skill lists a command enum");
  return [...match[1].matchAll(/"([^"]+)"/g)].map((item) => item[1]);
}

function parseMappingTable(content: string, heading: string): Map<string, string[]> {
  const lines = content.split("\n");
  const start = lines.findIndex((line) => line.trim() === heading);
  assert.ok(start >= 0, `the skill holds ${heading}`);
  const rows = new Map<string, string[]>();
  let started = false;
  for (const line of lines.slice(start + 1)) {
    const trimmed = line.trim();
    if (!trimmed.startsWith("|")) {
      if (started) break;
      continue;
    }
    started = true;
    if (/^\|[|\s:-]+\|$/.test(trimmed)) continue;
    const cells = trimmed.slice(1, -1).split("|").map((cell) => cell.trim());
    if (!cells[0] || cells[0].endsWith("command")) continue;
    const targets = cells[1]
      .split(",")
      .map((cell) => cell.replace(/`/g, "").trim())
      .filter((cell) => cell && cell !== "none");
    rows.set(cells[0].replace(/`/g, ""), targets);
  }
  return rows;
}

const skill = fs.readFileSync(path.join(process.cwd(), "SKILL.md"), "utf-8");
const jhSkill = fs.readFileSync(path.join(process.cwd(), "..", "jh", "SKILL.md"), "utf-8");

check("the cross-call map matches the SKILL.md table", () => {
  const rows = parseMappingTable(skill, "## Cross-command calls");
  assert.equal(rows.size, Object.keys(LCCST_TO_JH).length);
  for (const [command, targets] of Object.entries(LCCST_TO_JH)) {
    assert.deepEqual(rows.get(command), [...targets], `mapping for ${command}`);
  }
});

check("every mapped jh command is declared", () => {
  const commands = parseSkillCommands(jhSkill);
  for (const targets of Object.values(LCCST_TO_JH)) {
    for (const target of targets) {
      assert.ok(commands.includes(target), `${target} is a jh command`);
    }
  }
});

check("audit-only arguments carry the one-hop marker", () => {
  assert.deepEqual(jhCallArguments("check", { path: "/tmp/project" }), {
    caller: "lccst",
    callDepth: 1,
    path: "/tmp/project",
    auditOnly: true,
  });
});

check("local commands declare no jh calls", () => {
  for (const command of ["/tooling", "/lint", "/format", "/test", "/build", "/version"]) {
    assert.deepEqual(LCCST_TO_JH[command], [], `${command} stays local`);
  }
});

check("swarm names the three delegated jh commands", () => {
  assert.deepEqual([...LCCST_TO_JH["/swarm"]], ["/jh:plan", "/jh:check", "/jh:clear"]);
});

await checkAsync("a missing jh server reports absence", async () => {
  const previous = process.env.LCCST_JH_PATH;
  process.env.LCCST_JH_PATH = "none";
  try {
    assert.equal(await invokeJh("check", { path: process.cwd() }), null);
  } finally {
    if (previous === undefined) delete process.env.LCCST_JH_PATH;
    else process.env.LCCST_JH_PATH = previous;
  }
});

const reply = await invokeJh("check", { path: process.cwd(), auditOnly: true });
if (reply === null) {
  console.log("Skip: jh is not available at LCCST_JH_PATH or ../jh/dist/index.js.");
} else {
  const envelope = jhEnvelope(reply);
  assert.ok(envelope, "jh returned an envelope");
  assert.equal(envelope.step, "/jh:check", "lccst reached the jh check tool");
  passed++;
  console.log("Pass: lccst invoked jh /check in audit-only mode.");
}

console.log(`Status: ${passed} cross-skill tests passed.`);
