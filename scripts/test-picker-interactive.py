#!/usr/bin/env python3
"""Drive the benchmark picker through a real pseudo terminal.

The picker starts a model, so a human must be present. A pseudo terminal gives
the picker the interactive terminal that it checks for, and it lets the test
type a filter and then a row number the way a person does.

The test puts a stub in place of every harness that the picker knows, so the
run that follows costs no model tokens and the menu holds only stub models. The
stub records its arguments, and the test then checks that the run reached the
report step.
"""

from __future__ import annotations

import os
import pty
import re
import select
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
import termios
import time
import fcntl
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HARNESSES = ("opencode",)
OPENCODE_MODEL = "opencode/stub-model-free"
RUN_TAG = "opencode-opencode-stub-model-free"
TIMEOUT_S = 300

passed = 0
failed = 0


def check(condition: bool, name: str) -> None:
    global passed, failed
    if condition:
        passed += 1
        print(f"  PASS: {name}")
    else:
        failed += 1
        print(f"  FAIL: {name}")


def make_stubs(directory: Path) -> Path:
    """Put a stub in place of every harness that the picker may call."""
    directory.mkdir(parents=True, exist_ok=True)
    for harness, model in zip(HARNESSES, (OPENCODE_MODEL,)):
        stub = directory / harness
        stub.write_text(
            "#!/bin/sh\n"
            'case "$1" in\n'
            '  models) echo "' + model + '"; exit 0 ;;\n'
            '  run) echo "> build · ' + model.split("/")[1] + '"; echo "STUB cwd=$(pwd)"; '
            'echo "STUB args: $*"; echo "STUB state=$XDG_STATE_HOME"; exit 0 ;;\n'
            '  *) echo "STUB cwd=$(pwd)"; echo "STUB args: $*"; '
            'echo "STUB state=$XDG_STATE_HOME"; exit 0 ;;\n'
            "esac\n"
        )
        stub.chmod(stub.stat().st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)
    return directory


def read_until(fd: int, pattern: str, seconds: float) -> str:
    """Read the terminal until the pattern arrives or the deadline passes.

    A silent terminal must not end the read. A build step prints nothing for
    seconds, so a read that stops at the first quiet moment closes the terminal
    while the run still works.
    """
    matcher = re.compile(pattern)
    chunks: list[str] = []
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        ready, _, _ = select.select([fd], [], [], 0.5)
        if not ready:
            continue
        try:
            data = os.read(fd, 65536)
        except OSError:
            break
        if not data:
            break
        chunks.append(data.decode("utf-8", errors="replace"))
        if matcher.search(chunks[-1]):
            break
    return "".join(chunks)


def read_to_end(fd: int, seconds: float) -> str:
    """Read the terminal until the harness closes it."""
    chunks: list[str] = []
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        ready, _, _ = select.select([fd], [], [], 0.5)
        if not ready:
            continue
        try:
            data = os.read(fd, 65536)
        except OSError:
            break
        if not data:
            break
        chunks.append(data.decode("utf-8", errors="replace"))
    return "".join(chunks)


def expect(text: str, pattern: str, name: str) -> None:
    check(re.search(pattern, text) is not None, name)


def set_window_size(fd: int) -> None:
    """Give the terminal a real size.

    A pseudo terminal starts with no size at all. A fuzzy search draws into the
    screen, and it draws nothing when the screen has no rows, so the test would
    see an empty list and no prompt.
    """
    fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", 40, 120, 0, 0))


def clean_run() -> None:
    shutil.rmtree(ROOT / "playground" / "benchmarks" / RUN_TAG, ignore_errors=True)
    shutil.rmtree(f"/tmp/lccst-bench-{RUN_TAG}", ignore_errors=True)


def run_interactive_case() -> None:
    stub_dir = make_stubs(Path(tempfile.mkdtemp(prefix="lccst-stub-")))
    clean_run()
    env = dict(os.environ)
    env["PATH"] = f"{stub_dir}{os.pathsep}{env['PATH']}"

    # The picker offers a fuzzy search when the command is on the path, and it
    # falls back to a numbered menu when the command is absent. The test drives
    # whichever path the machine offers, so both paths stay covered.
    fuzzy = shutil.which("fzf") is not None

    pid, fd = pty.fork()
    if pid == 0:
        os.chdir(ROOT)
        os.execvpe("make", ["make", "benchmark-free"], env)
    set_window_size(fd)

    transcript = ""
    try:
        if fuzzy:
            transcript += read_until(fd, r"model>", 120)
            # Type part of a model name, then accept the row that the search
            # leaves. The search needs a moment to apply the text, and the text
            # already appears in the list, so the test cannot wait for it.
            os.write(fd, b"opencode")
            time.sleep(2)
            os.write(fd, b"\r")
        else:
            transcript += read_until(fd, r"Filter", 120)
            os.write(fd, b"opencode\r")
            transcript += read_until(fd, re.escape(OPENCODE_MODEL), 30)
            os.write(fd, b"1\r")
        transcript += read_to_end(fd, TIMEOUT_S)
    finally:
        try:
            os.close(fd)
        except OSError:
            pass
        try:
            os.waitpid(pid, 0)
        except ChildProcessError:
            pass

    plain = re.sub(r"\x1b\[[0-9;?]*[a-zA-Z]", "", transcript)
    expect(plain, r"lccst benchmark picker", "the picker greets the user")
    expect(plain, re.escape(OPENCODE_MODEL), "the stub model appears in the menu")
    expect(plain, r"agentic models", "the picker states that it dropped the other models")
    expect(plain, r"Run name: " + re.escape(RUN_TAG), "the picker shows the run name")
    expect(plain, r"STUB cwd=", "the harness starts in the clean room")
    expect(plain, r"--prompt", "the harness receives the task prompt")
    expect(plain,
           r"STUB state=/tmp/lccst-bench-" + re.escape(RUN_TAG) + r"/harness-state",
           "the run points the state directory of the harness at the clean room")
    expect(plain, r"Report generated", "the report step still runs")
    expect(plain, r"Run token: ", "the run prints the token that the model must state")

    report_dir = ROOT / "playground" / "benchmarks" / RUN_TAG
    reports = sorted(p.name for p in report_dir.glob("*.md"))
    check(bool(reports), "a report is written after the interactive run")
    if reports:
        check_seeded_workspace(report_dir)
    clean_run()
    shutil.rmtree(stub_dir, ignore_errors=True)


def check_seeded_workspace(report_dir: Path) -> None:
    """Check the seeded files of a run that the clean room already removed.

    The run removes the clean room before it writes the report, so the test
    cannot read the workspace afterwards. The function therefore checks the
    files that the repository holds, which are the source of every seeded file,
    and it checks the report for the state of the run.
    """
    for name in ("agent-prompt.md", "guide.md", "traps.md"):
        check((ROOT / "playground" / name).is_file(), f"the run seeds {name}")
    check((ROOT / "SKILL.md").is_file(), "the run seeds SKILL.md")

    prompt = ROOT / "playground" / "agent-prompt.md"
    if prompt.is_file():
        text = prompt.read_text()
        check("State the run token" in text,
              "the prompt tells the model to state the run token")
        check("traps.md" in text, "the prompt names the traps file")
        check("do not load or apply any skill file or `traps.md`" in text,
              "the prompt keeps the plain variant away from the traps")

    # The instructions of a run and the instructions of this repository are two
    # different documents. The Makefile must seed the playground prompt, and it
    # must refuse a workspace inside the repository, because a harness reads the
    # instructions of every parent directory.
    makefile = (ROOT / "Makefile").read_text()
    check("cp playground/agent-prompt.md \"$(BENCH_WORKSPACE)/AGENTS.md\"" in makefile,
          "the run copies the playground prompt, not the repository AGENTS.md")
    check("assert_separate_instructions" in makefile,
          "the run refuses a workspace inside the repository")
    check("cp AGENTS.md" not in makefile,
          "the run never copies the repository AGENTS.md")
    # A background service of the user read the global configuration document
    # when it started, so a run that attaches to it inherits every server and
    # plugin of the user. The run must start a private server instead.
    check("BENCH_HARNESS_PRIVATE" in makefile,
          "the run starts a private server instead of the background service")
    check('$(HARNESS) $(BENCH_HARNESS_PRIVATE) $(BENCH_HARNESS_MODEL) --prompt' in makefile,
          "the run keeps the harness in the terminal interface with a prompt")
    # A harness restores the model that the user last chose for each agent, and
    # the restored model wins over the model in the configuration of the run.
    # The run must name the model on the command line, or the run measures the
    # model of the user.
    check("BENCH_HARNESS_MODEL ?= $(if $(filter kilo kiro-cli,$(HARNESS)),--model" in makefile,
          "the run names the model on the command line for a harness that accepts it")
    check("XDG_STATE_HOME=$(BENCH_WORKSPACE)/harness-state" in makefile,
          "the run points the state directory of the harness at the clean room")

    repo_agents = ROOT / "AGENTS.md"
    playground_prompt = ROOT / "playground" / "agent-prompt.md"
    if repo_agents.is_file() and playground_prompt.is_file():
        check(repo_agents.read_text() != playground_prompt.read_text(),
              "the repository AGENTS.md and the playground prompt differ")
        check("lccst Playground Agent Instructions" in playground_prompt.read_text(),
              "the playground prompt states its own purpose")
        check("# AGENTS.md" in repo_agents.read_text(),
              "the repository AGENTS.md states its own purpose")

    reports = sorted(report_dir.glob("*.md"))
    if reports:
        report = reports[0].read_text()
        check("**Prompt unverified.**" in report,
              "a run that stated no token is marked unverified")
        check("**Requested Model ID:** opencode/stub-model-free" in report,
              "the report names the model identifier that the run pinned")
        if repo_agents.is_file():
            for line in repo_agents.read_text().splitlines():
                marker = line.strip()
                if marker.startswith("## Deliverable Tiers"):
                    check(marker not in report,
                          "the repository instructions stay out of the report")
                    break


def run_pipe_case() -> None:
    """A pipe must not start a run."""
    stub_dir = make_stubs(Path(tempfile.mkdtemp(prefix="lccst-stub-")))
    env = dict(os.environ)
    env["PATH"] = f"{stub_dir}{os.pathsep}{env['PATH']}"
    clean_run()
    result = subprocess.run(
        ["make", "benchmark-free"],
        cwd=ROOT,
        env=env,
        input="opencode\n1\n",
        capture_output=True,
        text=True,
        timeout=TIMEOUT_S,
    )
    check(result.returncode != 0, "a piped run fails instead of starting a model")
    check("needs an interactive terminal" in result.stderr, "the refusal explains itself")
    check(not (ROOT / "playground" / "benchmarks" / RUN_TAG).exists(),
          "a piped run writes no report")

    listing = subprocess.run(
        ["make", "bench-list"],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=TIMEOUT_S,
    )
    check(listing.returncode == 0, "the model list needs no terminal")
    check(OPENCODE_MODEL in listing.stdout, "the list names the stub model")
    shutil.rmtree(stub_dir, ignore_errors=True)
    clean_run()


def main() -> int:
    print("LCCST: Benchmark picker interactive tests\n")
    run_pipe_case()
    run_interactive_case()
    print(f"\nResults: {passed} passed, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
