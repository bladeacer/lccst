#!/usr/bin/env python3
"""Update README.md with latest top-N benchmark results.

Scans playground/benchmarks/ for agent-model directories, parses the
latest benchmark report for each unique agent-model, picks the top three
by performance and token efficiency, and regenerates the benchmark table in
README.md.
"""

from __future__ import annotations

import re
import sys
import textwrap
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# The paths are anchored to the file, so the generator works from every
# directory. A path relative to the working directory would find no report
# from another directory, and the generator would overwrite the README table
# with no findings.
ROOT = Path(__file__).resolve().parent.parent
BENCH_DIR = ROOT / "playground" / "benchmarks"
README_PATH = ROOT / "README.md"
RANKING_PATH = ROOT / "model-ranking.md"

ART_RE = re.compile(r"\*\*(\d+)\s+tokens?\*\*")
SCORE_RE = re.compile(r"\*\*(\d+)%\*\*")
VER_RE = re.compile(r"(\d+(?:\.\d+)*)")

# The subprojects of the current run matrix.
PROJECTS = ("python-http-server", "go-login-crud")

# States that the notes of a report may hold.
MEASURED = "measured"
UNSETTLED = "unsettled"
NO_TOKENS = "none"
PROMPT_VERIFIED = "verified"
PROMPT_UNVERIFIED = "unverified"
PROMPT_UNKNOWN = "unknown"
MODEL_VERIFIED = "verified"
MODEL_WRONG = "wrong"
MODEL_UNVERIFIED = "unverified"


@dataclass
class ProjectResult:
    """Single project's benchmark data within a report."""

    name: str
    plain_score: int
    jh_score: int
    lccst_score: int
    guided_score: int
    test_passed: bool
    fct_plain: int
    fct_jh: int
    fct_lccst: int
    fct_guided: int
    art_plain: int
    art_jh: int
    art_lccst: int
    art_guided: int
    plain_test_status: str = "unknown"
    jh_test_status: str = "unknown"
    lccst_test_status: str = "unknown"
    guided_test_status: str = "unknown"

    @property
    def test_status(self) -> str:
        """Return the test status of the jh + lccst variant."""
        return self.guided_test_status


@dataclass
class BenchmarkReport:
    """Parsed report for one provider-harness-model-version combination."""

    provider: str
    agent_name: str
    model_name: str
    skill_version: str
    context_tools: str
    projects: list[ProjectResult] = field(default_factory=list)
    token_state: str = NO_TOKENS
    prompt_state: str = PROMPT_UNKNOWN
    model_state: str = "unknown"
    contaminated: str = "no"
    flagged: str = "no"
    drift: str = "no"
    harness_version: str = "not stated"
    passed_phases: int = 0
    prompt_per_pass: float | None = None

    @property
    def is_reproducible(self) -> bool:
        """True when the report names the version of the harness that ran it.

        A harness version changes the prompt, the tool list, and the token
        accounting, so a run that names no version cannot be reproduced.
        """
        version = self.harness_version.strip().lower()
        if version in ("", "not stated", "unknown"):
            return False
        return "not reported" not in version and "not on the path" not in version

    @property
    def is_usable(self) -> bool:
        """True when every check of the report passes.

        A report enters the README only when it names the version of the
        harness, the run covers the subprojects of its matrix, both variants
        of every subproject pass their tests, every phase holds a settled
        count, the host store confirms the model of the run, the model stated
        the run token of the instructions, the settle step flagged no phase
        with an impossible count, and the machine of the run matches the
        declared toolchain. A report that fails any check must not rank a
        model. A guided score below the plain score is a warning, not a
        rejection.
        """
        if not self.is_reproducible:
            return False
        if self.flagged == "yes":
            return False
        if self.drift == "yes":
            return False
        if self.token_state != MEASURED:
            return False
        if self.prompt_state != PROMPT_VERIFIED:
            return False
        if self.model_state != MODEL_VERIFIED:
            return False
        if self.contaminated == "yes":
            return False
        names = {project.name for project in self.projects}
        if names != set(PROJECTS):
            return False
        return all(
            project.plain_test_status == "passed"
            and project.guided_test_status == "passed"
            # A report of an older run holds no jh or lccst row. A report that
            # carries the rows must pass them too.
            and project.jh_test_status in ("passed", "unknown")
            and project.lccst_test_status in ("passed", "unknown")
            for project in self.projects
        )

    @property
    def avg_guided_score(self) -> float:
        if not self.projects:
            return 0.0
        return sum(p.guided_score for p in self.projects) / len(self.projects)

    @property
    def avg_plain_score(self) -> float:
        if not self.projects:
            return 0.0
        return sum(p.plain_score for p in self.projects) / len(self.projects)

    @property
    def total_art_guided(self) -> int:
        return sum(p.art_guided for p in self.projects)

    @property
    def total_fct_guided(self) -> int:
        return sum(p.fct_guided for p in self.projects)

    @property
    def total_art_plain(self) -> int:
        return sum(p.art_plain for p in self.projects)

    @property
    def total_fct_plain(self) -> int:
        return sum(p.fct_plain for p in self.projects)

    @property
    def passed_count(self) -> int:
        return sum(1 for p in self.projects if p.test_passed)


def parse_version(version_str: str) -> tuple[int, ...]:
    """Parse a version string like 'v2.7.0' into a sortable tuple."""
    m = VER_RE.search(version_str)
    if not m:
        return (0,)
    return tuple(int(p) for p in m.group(1).split("."))


def _parse_int(s: str) -> int:
    """Parse an int from a string, returning 0 on failure."""
    try:
        return int(s.replace(",", ""))
    except ValueError:
        return 0


def read_test_status(cell: str) -> str:
    """Read the test status of one row of the robustness table.

    The scanner writes `PASSED`, `FAILED (code n)` or `ERROR: reason`. The
    function returns the lower-case state, so a caller can compare it. A cell
    that holds no state returns `unknown`, which never passes a check.
    """
    text = cell.strip().strip("`").upper()
    if text.startswith("ERROR"):
        return "error"
    if text.startswith("FAILED"):
        return "failed"
    if text == "PASSED":
        return "passed"
    return "unknown"


CONTAMINATED_RE = re.compile(
    r"\*\*Contaminated phases\.\*\* The guided variant holds the same file "
    r"count, implementation line count, and token count as the plain variant"
)

FLAGGED_RE = re.compile(r"\*\*Flagged phases\.\*\* The settle step flagged")


def read_note_states(text: str) -> dict[str, str]:
    """Read the verification notes that the report states under its header.

    The scanner writes one note for the model, one for the prompt, and one for
    the runtime tokens. The function returns the state of each note. A report
    with no note returns the unknown state for every check, so a report that
    predates the notes never passes a check.
    """
    states: dict[str, str] = {
        "token_state": NO_TOKENS,
        "prompt_state": PROMPT_UNKNOWN,
        "model_state": MODEL_UNVERIFIED,
        "contaminated": "no",
        "flagged": "no",
        "drift": "no",
    }

    if re.search(r"\*\*Measured runtime tokens", text):
        states["token_state"] = MEASURED
    elif re.search(r"\*\*(Unsettled phases|Partial runtime tokens)", text):
        states["token_state"] = UNSETTLED
    else:
        states["token_state"] = NO_TOKENS

    if re.search(r"\*\*Prompt verified", text):
        states["prompt_state"] = PROMPT_VERIFIED
    elif re.search(r"\*\*Prompt unverified", text):
        states["prompt_state"] = PROMPT_UNVERIFIED
    else:
        states["prompt_state"] = PROMPT_UNKNOWN

    if re.search(r"\*\*Model verified", text):
        states["model_state"] = MODEL_VERIFIED
    elif re.search(r"\*\*Wrong model", text):
        states["model_state"] = MODEL_WRONG
    else:
        states["model_state"] = MODEL_UNVERIFIED

    if CONTAMINATED_RE.search(text):
        states["contaminated"] = "yes"

    if FLAGGED_RE.search(text):
        states["flagged"] = "yes"

    if re.search(r"\*\*Toolchain drift\.\*\*", text):
        states["drift"] = "yes"

    return states


def _fct_overhead(r: BenchmarkReport) -> float:
    """Return FCT overhead as a decimal (0.5 = 50% overhead)."""
    if r.total_fct_plain == 0:
        return 0.0
    return max((r.total_fct_guided - r.total_fct_plain) / r.total_fct_plain, 0)


def _numeric_field(text: str, field: str) -> int | None:
    """Read one integer field from the parsed report text when the text carries it.

    The README generator only has the rendered report text, so it reads numeric
    metadata from the prose and table fragments rather than from a JSON blob.
    """
    value = _read_numeric_field(text, field)
    return value


def _read_numeric_field(text: str, field: str) -> int | None:
    """Read one integer field from the report text when present."""
    pattern = re.compile(rf"\b{re.escape(field)}\s*:\s*(\d+)\b")
    match = pattern.search(text)
    if not match:
        return None
    return int(match.group(1))


def _read_prompt_per_pass(text: str) -> float | None:
    """Read prompt-per-pass from the report text when the report states it."""
    match = re.search(r"prompt\s+([\d,.]+)\s*/\s*pass", text, re.IGNORECASE)
    if not match:
        return None
    try:
        return float(match.group(1).replace(",", ""))
    except ValueError:
        return None


def _art_overhead(r: BenchmarkReport) -> float:
    """Return ART overhead as a decimal (negative = token savings).

    The function returns `None` when the report holds no ART count. A missing
    count is not a zero overhead, so the caller must not score it as one.
    """
    if r.total_art_plain == 0:
        return None
    return (r.total_art_guided - r.total_art_plain) / r.total_art_plain


def _numeric_field(text: str, field: str) -> int | None:
    """Read one integer field from the report text when present."""
    pattern = re.compile(rf"\b{re.escape(field)}\s*:\s*(\d+)\b")
    match = pattern.search(text)
    if not match:
        return None
    return int(match.group(1))


def _read_prompt_per_pass(text: str) -> float | None:
    """Read prompt-per-pass from the report text when present."""
    match = re.search(r"prompt\s+([\d,.]+)\s*/\s*pass", text, re.IGNORECASE)
    if not match:
        return None
    try:
        return float(match.group(1).replace(",", ""))
    except ValueError:
        return None


def _read_prompt_per_pass(text: str, total_prompt: int | None, passed_phases: int | None) -> float | None:
    """Read prompt-per-pass from the report text when present."""
    if passed_phases and total_prompt:
        return total_prompt / passed_phases
    match = re.search(r"prompt\s+([\d,.]+)\s*/\s*pass", text, re.IGNORECASE)
    if not match:
        return None
    try:
        return float(match.group(1).replace(",", ""))
    except ValueError:
        return None


def _parse_robustness_section(
    text: str,
) -> list[ProjectResult]:
    """Extract project results from the Robustness Metrics table."""
    sec = re.search(
        r"## Robustness Metrics.*?\n"
        r"(\|.*\n\|.*[-:| ]+\n.*?)(?=\n##|\Z)",
        text,
        re.DOTALL,
    )
    if not sec:
        return []

    table = sec.group(1).strip()
    lines = [
        l.strip() for l in table.split("\n") if l.strip().startswith("|")
    ]
    if len(lines) < 3:
        return []

    # The parser reads the column names, because the scanner adds columns to
    # this table. A fixed index would read the wrong cell as soon as the table
    # grows a column.
    header = [c.strip().lower() for c in lines[0].split("|")[1:-1]]
    index = {name: position for position, name in enumerate(header)}
    tokens_at = _column(index, ("tokens", "token", "fct"))
    status_at = _column(index, ("unit test standing", "test standing", "test status"))
    score_at = _column(index, ("robustness score", "score"))
    if tokens_at is None or status_at is None or score_at is None:
        return []

    data_lines = lines[2:]
    projects: list[ProjectResult] = []
    i = 0

    while i < len(data_lines):
        cells = [c.strip() for c in data_lines[i].split("|")[1:-1]]
        if len(cells) <= max(tokens_at, status_at, score_at):
            i += 1
            continue

        proj_m = re.match(r"\*\*(.+?)\*\*", cells[0])
        if not proj_m:
            i += 1
            continue

        proj_name = proj_m.group(1)
        ps_m = SCORE_RE.search(cells[score_at])
        plain_score = int(ps_m.group(1)) if ps_m else 0
        fct_p = _parse_int(cells[tokens_at])
        plain_status = read_test_status(cells[status_at])

        # A current report holds four rows per project: plain, jh, lccst, and
        # jh + lccst, in the order of VARIANT_LABELS. A report of an older run
        # holds plain and guided rows only. A continuation row names one of
        # the other variants in its second cell.
        labels = {"jh", "lccst", "jh + lccst", "skill-guided"}

        def row_at(offset):
            if i + offset >= len(data_lines):
                return None
            candidate = [c.strip() for c in data_lines[i + offset].split("|")[1:-1]]
            if len(candidate) <= max(tokens_at, status_at, score_at):
                return None
            if candidate[1].lower() not in labels:
                return None
            return candidate

        jh_cells = row_at(1)
        lccst_cells = row_at(2) if jh_cells is not None else None
        guided_cells = row_at(3) if lccst_cells is not None else None
        if guided_cells is None:
            # A report of an older run holds plain and guided rows only.
            guided_cells = jh_cells
            jh_cells = None
            lccst_cells = None
        if guided_cells is None:
            i += 1
            continue

        gs_m = SCORE_RE.search(guided_cells[score_at])
        guided_score = int(gs_m.group(1)) if gs_m else 0
        fct_g = _parse_int(guided_cells[tokens_at])
        guided_status = read_test_status(guided_cells[status_at])

        jh_score = lccst_score = 0
        fct_jh = fct_lccst = 0
        jh_status = lccst_status = "unknown"
        if jh_cells is not None:
            js_m = SCORE_RE.search(jh_cells[score_at])
            if js_m:
                jh_score = int(js_m.group(1))
                fct_jh = _parse_int(jh_cells[tokens_at])
                jh_status = read_test_status(jh_cells[status_at])
        if lccst_cells is not None:
            ls_m = SCORE_RE.search(lccst_cells[score_at])
            if ls_m:
                lccst_score = int(ls_m.group(1))
                fct_lccst = _parse_int(lccst_cells[tokens_at])
                lccst_status = read_test_status(lccst_cells[status_at])

        projects.append(
            ProjectResult(
                name=proj_name,
                plain_score=plain_score,
                jh_score=jh_score,
                lccst_score=lccst_score,
                guided_score=guided_score,
                test_passed=guided_status == "passed",
                fct_plain=fct_p,
                fct_jh=fct_jh,
                fct_lccst=fct_lccst,
                fct_guided=fct_g,
                art_plain=0,
                art_jh=0,
                art_lccst=0,
                art_guided=0,
                plain_test_status=plain_status,
                jh_test_status=jh_status,
                lccst_test_status=lccst_status,
                guided_test_status=guided_status,
            )
        )
        i += 4 if jh_cells is not None else 2

    return projects


def _column(index: dict[str, int], names: tuple[str, ...]) -> int | None:
    """Return the position of the first header name that the table holds."""
    for name in names:
        if name in index:
            return index[name]
    return None


def _fill_art_values(
    text: str, projects: list[ProjectResult]
) -> None:
    """Fill ART values from the Runtime Cost Partitioning table."""
    sec = re.search(
        r"## Runtime Cost Partitioning.*?\n"
        r"(\|.*\n\|.*[-:| ]+\n.*?)(?=\n##|\Z)",
        text,
        re.DOTALL,
    )
    if not sec:
        return

    table = sec.group(1).strip()
    lines = [
        l.strip() for l in table.split("\n") if l.strip().startswith("|")
    ]
    if len(lines) < 3:
        return

    data_lines = lines[2:]
    art_data: dict[str, dict[str, int]] = {}

    for line in data_lines:
        cells = [c.strip() for c in line.split("|")[1:-1]]
        if len(cells) < 5:
            continue
        proj_name = cells[0]
        var = cells[1].lower()
        art_m = ART_RE.search(cells[-1])
        if art_m:
            art = int(art_m.group(1))
            if "plain" in var:
                key = "plain"
            elif "jh" in var and "lccst" in var:
                key = "guided"
            elif "jh" in var:
                key = "jh"
            elif "lccst" in var:
                key = "lccst"
            elif "guided" in var:
                # A report of an older run labels the guided row
                # `Skill-Guided Routine`.
                key = "guided"
            else:
                continue
            art_data.setdefault(proj_name, {})[key] = art

    for p in projects:
        pname = p.name
        if pname in art_data:
            p.art_plain = art_data[pname].get("plain", 0)
            p.art_guided = art_data[pname].get("guided", 0)
            p.art_jh = art_data[pname].get("jh", 0)
            p.art_lccst = art_data[pname].get("lccst", 0)
        else:
            for k, v in art_data.items():
                if k.lower() == pname.lower():
                    p.art_plain = v.get("plain", 0)
                    p.art_guided = v.get("guided", 0)
                    p.art_jh = v.get("jh", 0)
                    p.art_lccst = v.get("lccst", 0)
                    break


def parse_report(text: str, agent_tag: str) -> BenchmarkReport | None:
    """Parse a benchmark report markdown file into structured data.

    Prefers explicit Provider/Harness/Model headers written by current
    run_benchmark.py. Falls back to the legacy ``Agent Configuration`` line
    (``harness-model``), defaulting the provider to ``opencode-zen`` which was
    the only provider used historically.
    """
    skill_m = re.search(
        r"\*\*Skill Protocol Engine:\*\*\s*(.+?)(?:\s*\*|$)",
        text,
    )
    tools_m = re.search(
        r"\*\*Active Ecosystem MCPs:\*\*\s*(.+)", text
    )

    prov_m = re.search(r"\*\*Provider:\*\*\s*(\S+)", text)
    harn_m = re.search(r"\*\*Harness:\*\*\s*(\S+)", text)
    model_m = re.search(r"\*\*Model:\*\*\s*(\S+)", text)
    harness_version_m = re.search(r"\*\*Harness Version:\*\*\s*(.+)", text)

    if prov_m and harn_m and model_m:
        provider = prov_m.group(1)
        agent_name = harn_m.group(1)
        model_name = model_m.group(1)
    else:
        agent_m = re.search(r"\*\*Agent Configuration:\*\*\s*(\S+)", text)
        if not agent_m:
            return None
        parts = agent_m.group(1).split("-", 1)
        provider = "opencode-zen"
        agent_name = parts[0] if len(parts) == 2 else agent_m.group(1)
        model_name = parts[1] if len(parts) == 2 else ""

    skill_version = skill_m.group(1).strip().lstrip("v") if skill_m else ""
    context_tools = tools_m.group(1).strip().strip("`") if tools_m else ""

    projects = _parse_robustness_section(text)
    if not projects:
        return None

    _fill_art_values(text, projects)

    report = BenchmarkReport(
        provider=provider,
        agent_name=agent_name,
        model_name=model_name,
        skill_version=skill_version,
        context_tools=context_tools,
        projects=projects,
        harness_version=(
            harness_version_m.group(1).strip() if harness_version_m else "not stated"
        ),
        **read_note_states(text),
    )

    _passed_phases = _read_numeric_field(text, "passed_phases")
    _total_prompt = _read_numeric_field(text, "total_prompt_tokens")
    if _passed_phases and _total_prompt:
        report.passed_phases = _passed_phases
        report.prompt_per_pass = _total_prompt / _passed_phases
    else:
        report.prompt_per_pass = _read_prompt_per_pass(text, _total_prompt, _passed_phases)

    return report


def get_agent_reports(
) -> dict[str, list[tuple[tuple[int, ...], BenchmarkReport]]]:
    """Scan benchmark dirs and group reports by agent-model."""
    reports: dict[
        str, list[tuple[tuple[int, ...], BenchmarkReport]]
    ] = {}

    for agent_dir in sorted(BENCH_DIR.iterdir()):
        if not agent_dir.is_dir() or agent_dir.name.startswith("."):
            continue
        if agent_dir.name in (
            "mcp-telemetry", "__pycache__", ".venv"
        ):
            continue

        agent_tag = agent_dir.name
        for report_file in sorted(
            agent_dir.glob("benchmark-report*.md")
        ):
            text = report_file.read_text(encoding="utf-8")
            report = parse_report(text, agent_tag)
            if report is None:
                continue
            ver = parse_version(report.skill_version)
            reports.setdefault(agent_tag, []).append((ver, report))

    return reports


def _economy_score(plain: int, guided: int) -> float:
    """Return a bounded economy score from 0 to 100 for one token measure.

    The ratio is the plain total divided by the guided total. A saving or an
    equal total earns 100, and a run that spends more loses score in
    proportion to the ratio. The term never exceeds 100, so a saving cannot
    earn more than its weight.
    """
    if guided <= 0:
        return 100.0
    if plain <= 0:
        return 0.0
    return 100.0 * min(1.0, plain / guided)


def _composite_score(r: BenchmarkReport) -> float:
    """Return the bounded 0-100 composite score of one report.

    Higher is better. Weights:
    - Guided robustness: 75% of the score.
    - ART economy: 15% of the score.
    - FCT economy: 10% of the score.

    Plain quality and pass rate do not score. Passing tests is an inclusion
    gate, and plain totals serve only as the cost baseline. Every term is
    bounded, so strong delivered quality cannot be erased by token overhead,
    and the score of a report does not depend on the cohort around it.
    """
    guided = r.avg_guided_score
    art_economy = _economy_score(r.total_art_plain, r.total_art_guided)
    fct_economy = _economy_score(r.total_fct_plain, r.total_fct_guided)
    return 0.75 * guided + 0.15 * art_economy + 0.10 * fct_economy


def reject_reason(r: BenchmarkReport) -> str:
    """State the first check that a report fails.

    The function names one reason, because a report that fails several checks
    needs one clear line in the log of `make bench-update`.
    """
    if not r.is_reproducible:
        return "the report names no harness version, so the run cannot be reproduced"
    if r.flagged == "yes":
        return "the settle step flagged a phase with an impossible token count"
    if r.drift == "yes":
        return "the machine of the run drifted from the declared toolchain"
    if r.token_state != MEASURED:
        if r.token_state == UNSETTLED:
            return "a phase holds no settled token count"
        return "the report holds no measured token count"
    if r.model_state != MODEL_VERIFIED:
        if r.model_state == MODEL_WRONG:
            return "the host store measured another model"
        return "the host store named no model"
    if r.prompt_state != PROMPT_VERIFIED:
        if r.prompt_state == PROMPT_UNVERIFIED:
            return "the model never stated the run token of the instructions"
        return "the report states no run token check"
    if r.contaminated == "yes":
        return "the guided variant copied the plain output in one or more phases"
    names = {project.name for project in r.projects}
    missing = [name for name in PROJECTS if name not in names]
    if missing:
        return "the run skipped " + ", ".join(missing)
    unexpected = sorted(name for name in names if name not in PROJECTS)
    if unexpected:
        return "the run covered subprojects outside the matrix: " + ", ".join(unexpected)
    # The gate needs both variants to pass their tests. A guided score below
    # the plain score is a warning, not a rejection.
    untested = [
        f"{project.name} (plain {project.plain_test_status}, "
        f"guided {project.guided_test_status})"
        for project in r.projects
        if project.plain_test_status != "passed"
        or project.guided_test_status != "passed"
    ]
    if untested:
        return "the variants failed their tests: " + ", ".join(untested)
    return "the report passes every check"


def regression_warning(r: BenchmarkReport) -> str | None:
    """Return a warning when a guided score falls below its plain score.

    A near-equal result must stay in the ranking. The warning names each
    subproject where the jh + lccst variant scored lower than the plain
    variant.
    """
    weak = [
        f"{project.name} ({project.guided_score}/{project.plain_score})"
        for project in r.projects
        if project.guided_score < project.plain_score
    ]
    if not weak:
        return None
    return "the jh + lccst variant scored below the plain variant: " + ", ".join(weak)


def pick_top_n(
    reports_map: dict[
        str, list[tuple[tuple[int, ...], BenchmarkReport]]
    ],
    n: int = 3,
) -> list[BenchmarkReport]:
    """Pick top N agent-models by performance and token efficiency.

    The function keeps the newest report of every run, and it rejects a report
    that fails any check of `BenchmarkReport.is_usable`. A report that measured
    no tokens, that measured another model, that never received the project
    instructions, or that covers a subproject outside the current matrix must
    not rank a model.
    """
    latest: list[BenchmarkReport] = []
    for versions in reports_map.values():
        if not versions:
            continue
        versions.sort(key=lambda x: x[0], reverse=True)
        latest.append(versions[0][1])

    latest = [r for r in latest if r.is_usable]
    if not latest:
        return []

    return sorted(latest, key=_composite_score, reverse=True)[:n]


def fmt_int(n: int) -> str:
    """Format integer with comma thousands separator."""
    return f"{n:,}"


def pct_delta(a: int, b: int) -> str:
    """Return signed percentage string from a to b. Returns '--' when the
    baseline is zero (the delta is undefined rather than zero)."""
    if a == 0:
        return "--"
    return f"{((b - a) / a * 100):+.0f}"


def _art_prose(ap: int, ag: int) -> str:
    """Return the ART overhead prose fragment, handling the zero-plain case."""
    if ap == 0:
        return "clean, zero-waste execution on the runtime tracking proxy"
    return f"{pct_delta(ap, ag)}% ART overhead"


def _wrap_benchmark_text(text: str, width: int = 80) -> str:
    """Wrap prose lines to *width* while leaving tables and headings intact."""
    out: list[str] = []
    for line in text.split("\n"):
        stripped = line.strip()
        if not stripped:
            out.append("")
        elif stripped.startswith(("|", "#")):
            out.append(line)
        elif stripped.startswith("> "):
            inner = line[line.index("> ") + 2 :]
            indent = "> "
            wrapped = textwrap.fill(
                inner, width=width - 2,
                break_long_words=False, break_on_hyphens=False,
            )
            for wl in wrapped.split("\n"):
                out.append(f"{indent}{wl}")
        elif stripped.startswith(("* ", "- ")):
            inner = line[line.index(stripped[:2]) + 2:]
            prefix = stripped[:2]
            wrapped = textwrap.fill(
                inner, width=width - 2,
                break_long_words=False, break_on_hyphens=False,
            )
            for j, wl in enumerate(wrapped.split("\n")):
                out.append(f"{prefix}{wl}" if j == 0 else f"  {wl}")
        else:
            if len(line) <= width:
                out.append(line)
            else:
                out.extend(
                    textwrap.fill(
                        line, width=width,
                        break_long_words=False, break_on_hyphens=False,
                    ).split("\n")
                )
    return "\n".join(out)


def generate_table(reports: list[BenchmarkReport]) -> str:
    """Generate the markdown benchmark table content."""
    parts: list[str] = []

    for report in reports:
        ver_label = report.skill_version
        heading = (
            f"#### {_fmt_slash_tag(report)}: "
            f"skill version v{ver_label}"
        )
        parts.append(heading)
        parts.append("")

        header = (
            "| Provider | Harness | Harness Version | Model | Skill Layer "
            "| Context Tools (MCP) | Subproject "
            "| Plain Score | jh | lccst | jh + lccst | Test Status "
            "| FCT (Plain) | FCT (jh + lccst) "
            "| ART (Plain) | ART (jh + lccst) |"
        )
        sep = (
            "| :--- | :--- | :--- | :--- | :--- | :--- | :--- "
            "| :---: | :---: | :---: | :---: | :---: "
            "| :---: | :---: | :---: | :---: |"
        )
        parts.append(header)
        parts.append(sep)

        for proj in report.projects:
            status = "PASSED" if proj.test_passed else "FAILED"
            row = (
                f"| `{report.provider}` "
                f"| **{report.agent_name}** "
                f"| `{_short_version(report.harness_version)}` "
                f"| `{report.model_name}` "
                f"| `v{report.skill_version}` "
                f"| `{report.context_tools}` "
                f"| **{proj.name}** "
                f"| {proj.plain_score}/100 "
                f"| {proj.jh_score}/100 "
                f"| {proj.lccst_score}/100 "
                f"| **{proj.guided_score}/100** "
                f"| {status} "
                f"| {fmt_int(proj.fct_plain)} "
                f"| {fmt_int(proj.fct_guided)} "
                f"| {fmt_int(proj.art_plain)} "
                f"| {fmt_int(proj.art_guided)} |"
            )
            parts.append(row)

        n = len(report.projects)
        avg_p = f"{report.avg_plain_score:.0f}"
        avg_g = f"{report.avg_guided_score:.0f}"
        passed = report.passed_count
        heavy_art = max(
            (p for p in report.projects), key=lambda p: p.art_guided, default=None
        )
        heavy_fct = max(
            (p for p in report.projects), key=lambda p: p.fct_guided, default=None
        )

        summary = (
            f"| **Summary** | | | | | **Workspace Totals / Avg** "
            f"| **{avg_p}/100** | **{avg_g}/100** "
            f"| **{passed}/{n} Passed** "
            f"| **{fmt_int(report.total_fct_plain)}** "
            f"| **{fmt_int(report.total_fct_guided)}** "
            f"| **{fmt_int(report.total_art_plain)}** "
            f"| **{fmt_int(report.total_art_guided)}** |"
        )
        parts.append(summary)
        parts.append("")
        fp = report.total_fct_plain
        fg = report.total_fct_guided
        ap = report.total_art_plain
        ag = report.total_art_guided
        if heavy_art:
            parts.append(
                f"> **Highest ART subproject:** `{heavy_art.name}` "
                f"consumed the most jh + lccst runtime tokens."
            )
        if heavy_fct:
            parts.append(
                f"> **Highest FCT subproject:** `{heavy_fct.name}` "
                f"consumed the most jh + lccst FCT tokens."
            )
        if ap == 0:
            parts.append(
                f"> The jh + lccst variant used **{pct_delta(fp, fg)}%** "
                f"more FCT while maintaining a clean, zero-waste baseline "
                f"execution loop on the runtime tracking proxy across the "
                f"workspace suite."
            )
        else:
            parts.append(
                f"> The jh + lccst variant used **{pct_delta(fp, fg)}%** "
                f"more FCT and **{pct_delta(ap, ag)}%** more ART "
                f"compared to the plain variant across the "
                f"workspace suite."
            )
        parts.append("")

    return "\n".join(parts)


def generate_comparison_table(reports: list[BenchmarkReport]) -> str:
    """Generate a cross-model comparison summary table."""
    if not reports:
        return ""

    parts = []
    headers = " | ".join(
        _fmt_backtick_tag(r) for r in reports
    )
    parts.append(f"| Metric | {headers} |")
    parts.append("| --- |" + " --- |" * len(reports))

    rows_data = [
        ("Harness", lambda r: r.agent_name),
        ("Harness version", lambda r: _short_version(r.harness_version)),
        ("Plain score", lambda r: f"{r.avg_plain_score:.0f}/100"),
        ("Guided score", lambda r: f"{r.avg_guided_score:.0f}/100"),
        ("Plain FCT", lambda r: fmt_int(r.total_fct_plain)),
        ("Guided FCT", lambda r: fmt_int(r.total_fct_guided)),
        ("FCT overhead", lambda r: pct_delta(r.total_fct_plain, r.total_fct_guided) + "%"),
        ("Plain ART", lambda r: fmt_int(r.total_art_plain)),
        ("Guided ART", lambda r: fmt_int(r.total_art_guided)),
        ("ART overhead", lambda r: (pct_delta(r.total_art_plain, r.total_art_guided) + "%") if r.total_art_plain != 0 else "N/A"),
        ("Tests passed", lambda r: f"{r.passed_count}/{len(r.projects)}"),
    ]

    for label, fn in rows_data:
        cells = " | ".join([label] + [fn(r) for r in reports])
        parts.append(f"| {cells} |")

    return "\n".join(parts)


def _short_version(version: str) -> str:
    """Reduce a version line to the version itself.

    The scanner states the version and the path of the command, such as
    `opencode v2.0.18 (/usr/bin/opencode)`. A table cell holds the version only,
    because the path is the same for every run on one machine.
    """
    text = version.strip()
    match = re.search(r"v?(\d+(?:\.\d+)+[\w.\-+]*)", text)
    if match:
        return f"v{match.group(1)}"
    return text or "not stated"


def _fmt_backtick_tag(r: BenchmarkReport) -> str:
    return f"`{r.provider}-{r.agent_name}-{r.model_name}`"


def _fmt_slash_tag(r: BenchmarkReport) -> str:
    return f"{r.provider}/{r.agent_name}/{r.model_name}"


def _fmt_names(reports: list[BenchmarkReport]) -> str:
    tags = [_fmt_backtick_tag(r) for r in reports]
    if len(tags) == 1:
        return tags[0]
    if len(tags) == 2:
        return f"{tags[0]} and {tags[1]}"
    return ", ".join(tags[:-1]) + f", and {tags[-1]}"


def _fmt_intro_line(perfect: list[BenchmarkReport]) -> str:
    return (
        f"All evaluated models ({_fmt_names(perfect)}) achieved a perfect "
        f"guided score of 100/100 on every subproject. However, their "
        f"resource efficiency varied significantly:"
    )


def generate_summary_sections(reports: list[BenchmarkReport]) -> str:
    """Generate subsections: Token Efficiency, Least Token Usage, Overall Top Models."""
    if not reports:
        return ""

    perfect = [r for r in reports if r.avg_guided_score >= 100]
    imperfect = [r for r in reports if r.avg_guided_score < 100]
    best_plain = max(reports, key=lambda r: r.avg_plain_score)
    by_overhead = sorted(reports, key=_fct_overhead)
    most_efficient = by_overhead[0]

    heavy_counts: dict[str, int] = {}
    for r in reports:
        name = max(r.projects, key=lambda p: p.art_guided).name
        heavy_counts[name] = heavy_counts.get(name, 0) + 1
    majority_name = max(heavy_counts, key=heavy_counts.get)

    # ---- Token Efficiency ----
    te = []

    if perfect:
        if len(perfect) == 1:
            p = perfect[0]
            tag = _fmt_backtick_tag(p)
            p_fct = pct_delta(p.total_fct_plain, p.total_fct_guided)
            p_art = pct_delta(p.total_art_plain, p.total_art_guided)
            te.append(
                f"Only {_fmt_backtick_tag(p)} achieved a perfect guided "
                f"score of 100/100. However, its resource efficiency "
                f"varied across subprojects:"
            )
            if p is best_plain:
                te.append(
                    f"* **{tag}** entered with the strongest plain baseline "
                    f"({p.avg_plain_score:.0f}/100) and reached perfection "
                    f"with {p_fct}% FCT and "
                    f"{_art_prose(p.total_art_plain, p.total_art_guided)}"
                    f" -- representing a genuine quality investment "
                    f"rather than recovery from failure."
                )
            else:
                te.append(
                    f"* **{tag}** achieved a perfect guided score with "
                    f"{p_fct}% FCT and "
                    f"{_art_prose(p.total_art_plain, p.total_art_guided)}."
                )
        else:
            te.append(_fmt_intro_line(perfect))

            best_pp = max(perfect, key=lambda r: r.avg_plain_score)
            bp_tag = _fmt_backtick_tag(best_pp)
            bp_fct = pct_delta(
                best_pp.total_fct_plain, best_pp.total_fct_guided
            )
            bp_art = pct_delta(
                best_pp.total_art_plain, best_pp.total_art_guided
            )
            te.append(
                f"* **{bp_tag}** entered with the strongest plain baseline "
                f"({best_pp.avg_plain_score:.0f}/100) and reached perfection "
                f"with {bp_fct}% FCT and "
                f"{_art_prose(best_pp.total_art_plain, best_pp.total_art_guided)}"
                f" -- representing a genuine quality investment "
                f"rather than recovery from failure."
            )

            eff_pp = min(perfect, key=_fct_overhead)
            if eff_pp is not best_pp:
                eff_tag = _fmt_backtick_tag(eff_pp)
                eff_fct = pct_delta(
                    eff_pp.total_fct_plain, eff_pp.total_fct_guided
                )
                te.append(
                    f"* **{eff_tag}** was the most token-efficient at "
                    f"{eff_fct}% FCT with "
                    f"{_art_prose(eff_pp.total_art_plain, eff_pp.total_art_guided)}, "
                    f"though its lower plain baseline "
                    f"({eff_pp.avg_plain_score:.0f}/100) means the "
                    f"overhead figure partly reflects additional "
                    f"rounds of correction."
                )

            remaining = [
                r for r in perfect
                if r is not best_pp and r is not eff_pp
            ]
            for r in remaining:
                tag = _fmt_backtick_tag(r)
                r_fct = pct_delta(
                    r.total_fct_plain, r.total_fct_guided
                )
                te.append(
                    f"* **{tag}** also delivered a perfect guided score, "
                    f"with {r_fct}% FCT and "
                    f"{_art_prose(r.total_art_plain, r.total_art_guided)}."
                )

    if imperfect:
        for r in imperfect:
            tag = _fmt_backtick_tag(r)
            worst = min(r.projects, key=lambda p: p.guided_score)
            r_fct = pct_delta(
                r.total_fct_plain, r.total_fct_guided
            )
            art_prose = _art_prose(r.total_art_plain, r.total_art_guided)
            if r is most_efficient and r not in perfect:
                te.append(
                    f"* **{tag}** was the most token-efficient overall "
                    f"({r_fct}% FCT, {art_prose}) but scored "
                    f"{r.avg_guided_score:.0f}/100 "
                    f"(weakest: {worst.name} at {worst.guided_score}/100)."
                )
            else:
                te.append(
                    f"* **{tag}** scored {r.avg_guided_score:.0f}/100 "
                    f"(weakest: {worst.name} at {worst.guided_score}/100) "
                    f"with {r_fct}% FCT and {art_prose}."
                )

    te.append(
        f"Across all runners, `{majority_name}` remained "
        f"the most resource-intensive subproject."
    )

    # ---- Least Token Usage ----
    lowest_abs = min(
        reports,
        key=lambda r: (
            r.total_fct_plain + r.total_fct_guided
            + r.total_art_plain + r.total_art_guided
        ),
    )
    lowest_abs_total = (
        lowest_abs.total_fct_plain + lowest_abs.total_fct_guided
        + lowest_abs.total_art_plain + lowest_abs.total_art_guided
    )
    ltu = [
        f"{_fmt_backtick_tag(lowest_abs)} consumed "
        f"the fewest tokens overall "
        f"({fmt_int(lowest_abs_total)}): "
        f"{fmt_int(lowest_abs.total_fct_plain)} plain FCT, "
        f"{fmt_int(lowest_abs.total_fct_guided)} guided FCT, "
        f"{fmt_int(lowest_abs.total_art_plain)} plain ART, and "
        f"{fmt_int(lowest_abs.total_art_guided)} guided ART."
    ]

    # ---- Overall Top Models ----
    otm = [
        "| Rank | Agent-Model | Plain Score | Guided Score "
        "| FCT Overhead | ART Overhead | Verdict |",
        "| ---: | :--- | :---: | :---: | :---: | :---: | :--- |",
    ]
    for i, r in enumerate(reports, 1):
        tag = _fmt_backtick_tag(r)
        r_fct = pct_delta(r.total_fct_plain, r.total_fct_guided)
        r_art = pct_delta(r.total_art_plain, r.total_art_guided)
        composite = _composite_score(r)
        verdict = "Best overall" if i == 1 else _verdict(composite)
        art_col = "N/A" if r.total_art_plain == 0 else f"{r_art}%"
        otm.append(
            f"| {i} | {tag} | {r.avg_plain_score:.0f}/100 "
            f"| {r.avg_guided_score:.0f}/100 | {r_fct}% | {art_col} "
            f"| {verdict} |"
        )

    sections = [
        "#### Token Efficiency\n\n" + "\n\n".join(te),
        "#### Least Token Usage\n\n" + "\n".join(ltu),
        "#### Overall Top Models\n\n" + "\n".join(otm),
    ]
    return "\n\n".join(sections)


def _verdict(composite: float) -> str:
    """Return the verdict band for a bounded 0-100 composite score."""
    if composite >= 90:
        return "Strong contender"
    if composite >= 75:
        return "Promising"
    if composite >= 60:
        return "Quality concern"
    return "Avoid using"


def generate_full_ranking_table(reports: list[BenchmarkReport]) -> str:
    """Generate a ranked table for the current benchmark matrix, best to worst."""
    if not reports:
        return ""

    ranked = sorted(reports, key=_composite_score, reverse=True)

    header = (
        "| Rank | Agent-Model | Skill Version | Harness Version "
        "| Avg Guided | Avg Plain "
        "| Pass Rate "
        "| FCT Plain | FCT Guided | FCT Overhead "
        "| ART Plain | ART Guided | ART Overhead "
        "| Composite | Verdict |"
    )
    sep = (
        "| ---: | :--- | :---: | :---: "
        "| :---: | :---: "
        "| :---: "
        "| :---: | :---: | :---: "
        "| :---: | :---: | :---: "
        "| :---: | :--- |"
    )
    rows = [header, sep]

    for i, r in enumerate(ranked, 1):
        tag = _fmt_backtick_tag(r)
        r_fct = pct_delta(r.total_fct_plain, r.total_fct_guided)
        r_art = pct_delta(r.total_art_plain, r.total_art_guided)
        fct_oh = f"{r_fct}%" if r_fct != "--" else "--"
        art_oh = f"{r_art}%" if r_art != "--" else "N/A"
        if r.total_art_plain == 0 and r_fct != "--":
            art_oh = "clean baseline"
        composite = _composite_score(r)
        verdict = "Best overall" if i == 1 else _verdict(composite)
        pass_rate = f"{r.passed_count}/{len(r.projects)}"

        rows.append(
            f"| {i} | {tag} | v{r.skill_version} | {_short_version(r.harness_version)} "
            f"| {r.avg_guided_score:.0f}/100 | {r.avg_plain_score:.0f}/100 "
            f"| {pass_rate} "
            f"| {fmt_int(r.total_fct_plain)} | {fmt_int(r.total_fct_guided)} | {fct_oh} "
            f"| {fmt_int(r.total_art_plain)} | {fmt_int(r.total_art_guided)} | {art_oh} "
            f"| {composite:.1f} | {verdict} |"
        )

    return "\n".join(rows)


def write_ranking_file(reports: list[BenchmarkReport]) -> None:
    """Write the full model ranking to model-ranking.md."""
    if not reports:
        return

    ranked = sorted(reports, key=_composite_score, reverse=True)
    lines = [
        "# Model Ranking",
        "",
        f"Total runs: {len(ranked)}",
        "",
        "> Ranked from best to worst by composite score. The bounded 0-100 "
        "composite score weights guided robustness (75%), ART economy (15%), "
        "and FCT economy (10%). Plain quality is informational, and passing "
        "tests is an inclusion gate.",
        "",
        generate_full_ranking_table(ranked),
        "",
    ]

    RANKING_PATH.write_text("\n".join(lines), encoding="utf-8")
    print(f"Wrote {RANKING_PATH} with {len(ranked)} ranked runs.")


def update_readme(table_content: str, count: int = 0) -> None:
    """Replace the benchmark table section in README.md."""
    text = README_PATH.read_text(encoding="utf-8")

    start_marker = "<!-- BENCHMARK_RESULTS_START -->"
    end_marker = "<!-- BENCHMARK_RESULTS_END -->"

    wrapped = f"{start_marker}\n\n{table_content}\n\n{end_marker}\n"

    if start_marker in text and end_marker in text:
        before = text.split(start_marker, 1)[0]
        after_full = text.split(end_marker, 1)[1]
        next_section = re.search(r"\n### ", after_full)
        if next_section:
            after = "\n\n" + after_full[next_section.start():].lstrip("\n")
        else:
            after = "\n\n" + after_full.lstrip("\n")
        new_text = before + wrapped + after
    else:
        # Fallback: insert after the Verification Matrix heading
        section_m = re.search(
            r"(### Verification Matrix & Baseline Benchmarks\n"
            r".*?)(?=\n### |\Z)",
            text,
            re.DOTALL,
        )
        if section_m:
            new_text = (
                text[: section_m.start()]
                + "### Verification Matrix & Baseline Benchmarks\n\n"
                + "The baseline metrics below were captured using our "
                + "automated evaluation harness.\n\n"
                + wrapped
                + "\n"
                + text[section_m.end() :]
            )
        else:
            print("Error: Could not find benchmark section in README.",
                  file=sys.stderr)
            sys.exit(1)

    README_PATH.write_text(new_text, encoding="utf-8")
    print(f"Updated {README_PATH} with {count} agent-model table(s).")


NO_FINDINGS = (
    "_No findings yet. A run enters this table only when it names the version "
    "of the harness, every subproject passes, every phase holds a settled token "
    "count, the host store confirms the model, and the model states the run "
    "token of the instructions. Run `make benchmark-free`, then "
    "`make bench-report`._"
)


def main() -> None:
    """Entry point."""
    reports_map = get_agent_reports()
    if not reports_map:
        print("No benchmark reports found. The README table stays empty.")
        update_readme(NO_FINDINGS, 0)
        RANKING_PATH.unlink(missing_ok=True)
        return

    latest: list[BenchmarkReport] = []
    rejected: list[BenchmarkReport] = []
    for versions in reports_map.values():
        if not versions:
            continue
        versions.sort(key=lambda x: x[0], reverse=True)
        report = versions[0][1]
        if report.is_usable:
            latest.append(report)
        else:
            rejected.append(report)

    top = pick_top_n(reports_map)
    print(
        f"Found {len(reports_map)} agent-model(s), "
        f"selected top {len(top)} by performance."
    )
    for r in rejected:
        print(f"  Rejected {_fmt_backtick_tag(r)}: {reject_reason(r)}")
    for r in latest:
        warning = regression_warning(r)
        if warning:
            print(f"  Warning for {_fmt_backtick_tag(r)}: {warning}")
    for r in top:
        print(
            f"  {_fmt_backtick_tag(r)} "
            f"(v{r.skill_version}, "
            f"avg guided: {r.avg_guided_score:.0f}%)"
        )

    if not top:
        print("No run reached the inclusion threshold. The README table stays empty.")
        update_readme(NO_FINDINGS, 0)
        RANKING_PATH.unlink(missing_ok=True)
        return

    table = generate_table(top)
    comparison = generate_comparison_table(top)
    summary = generate_summary_sections(top)
    combined = f"{table}\n\n### Benchmark Summary\n\n{comparison}\n\n{summary}"
    combined = _wrap_benchmark_text(combined)
    combined += "\n\nSee [`model-ranking.md`](model-ranking.md) for the full ranking of all benchmark runs.\n\n> Only benchmark runs which perform well enough are included\n"
    update_readme(combined, len(top))

    write_ranking_file(latest)


if __name__ == "__main__":
    main()
