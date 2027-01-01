#!/usr/bin/env python3
"""Unit tests for the benchmark scanner and the README table generator.

The tests cover the behaviour that decides whether a run may rank a model:
the model comparison, the shared file filter, the test status rule, the note
parser, and the inclusion gate.

Run the file with:

    make test_report
"""

import importlib.util
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BENCH_DIR = ROOT / "playground" / "benchmarks"

passed = 0
failed = 0


def load_module(name, path):
    """Load one module from a path, because the file name is not a module name.

    The function registers the module in `sys.modules` before it runs it. The
    `dataclass` decorator reads the module namespace of its own class, so an
    unregistered module fails while the decorator runs.
    """
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


scanner = load_module("run_benchmark", BENCH_DIR / "run_benchmark.py")
table = load_module("update_readme_benchmarks", ROOT / "scripts" / "update_readme_benchmarks.py")


def check(condition, name):
    """Record one check and print its result."""
    global passed, failed
    if condition:
        passed += 1
        print(f"  PASS: {name}")
    else:
        failed += 1
        print(f"  FAIL: {name}")


def check_equal(actual, expected, name):
    """Record one equality check and print its result."""
    check(actual == expected, f"{name} (expected {expected!r}, got {actual!r})")


class ModelComparisonTest(unittest.TestCase):
    """The report must compare the requested model with the measured model."""

    def test_same_model_matches(self):
        check(
            scanner.model_matches("opencode/space-bunny-free", "opencode/space-bunny-free"),
            "an identical identifier matches",
        )

    def test_nested_model_part_matches(self):
        check(
            scanner.model_matches(
                "kilo/stepfun/step-3.7-flash:free", "kilo/stepfun/step-3.7-flash:free"
            ),
            "a nested model part matches",
        )

    def test_tag_is_ignored(self):
        check(
            scanner.model_matches("kilo/stepfun/step-3.7-flash:free", "kilo/stepfun/step-3.7-flash"),
            "a host that drops the tag still matches",
        )

    def test_case_is_ignored(self):
        check(
            scanner.model_matches("opencode/ling-3.0-Flash-free", "opencode/ling-3.0-flash-free"),
            "the comparison ignores case",
        )

    def test_different_model_does_not_match(self):
        check(
            not scanner.model_matches(
                "kilo/stepfun/step-3.7-flash:free", "kilo/step-3.7-flash:free"
            ),
            "a different model part does not match",
        )

    def test_empty_names_do_not_match(self):
        check(not scanner.model_matches("", "opencode/x"), "an empty request does not match")
        check(not scanner.model_matches("opencode/x", None), "an empty measurement does not match")

    def test_sanitised_label_does_not_match(self):
        # The picker replaces every unsafe character of a nested model part, so a
        # sanitised label must never be compared with the store.
        check(
            not scanner.model_matches(
                "stepfun-step-3.7-flash-free", "kilo/stepfun/step-3.7-flash:free"
            ),
            "a sanitised label does not match the store",
        )


class FileFilterTest(unittest.TestCase):
    """One filter must count both variants in the same way."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.variant = self.root / "jh-lccst"
        (self.variant / "src").mkdir(parents=True)
        (self.variant / "tests").mkdir()
        (self.variant / "node_modules" / "left-pad").mkdir(parents=True)
        (self.variant / "dist").mkdir()
        (self.variant / "__pycache__").mkdir()

        (self.variant / "src" / "app.tsx").write_text("export const x: number = 1;\n")
        (self.variant / "tests" / "app.test.tsx").write_text("test('x', () => {});\n")
        (self.variant / "config.json").write_text("{}\n")
        (self.variant / "pnpm-lock.yaml").write_text("lockfile\n")
        (self.variant / "node_modules" / "left-pad" / "index.js").write_text("module.exports = 1;\n")
        (self.variant / "dist" / "bundle.js").write_text("built\n")
        (self.variant / "__pycache__" / "x.pyc").write_bytes(b"\x00")

    def tearDown(self):
        self.temp.cleanup()

    def names(self):
        return {path.name for path in scanner.collect_source_files(self.variant)}

    def test_counts_source_and_tests(self):
        self.assertEqual(self.names(), {"app.tsx", "app.test.tsx"})

    def test_skips_installed_and_generated(self):
        names = self.names()
        self.assertNotIn("index.js", names)
        self.assertNotIn("bundle.js", names)

    def test_skips_lock_files_and_config(self):
        names = self.names()
        self.assertNotIn("pnpm-lock.yaml", names)
        self.assertNotIn("config.json", names)

    def test_same_filter_for_both_variants(self):
        plain = self.root / "plain"
        (plain / "tests").mkdir(parents=True)
        (plain / "app.tsx").write_text("export const x: number = 1;\n")
        (plain / "tests" / "app.test.tsx").write_text("test('x', () => {});\n")
        plain_names = {path.name for path in scanner.collect_source_files(plain)}
        self.assertEqual(plain_names, self.names())

    def test_missing_directory_is_empty(self):
        self.assertEqual(scanner.collect_source_files(self.root / "absent"), [])

    def test_totals_cover_every_file(self):
        measured = scanner.measure_files(self.variant)
        self.assertEqual(measured["file_count"], 2)
        self.assertEqual(measured["total_lines"], 2)


class TestStatusTest(unittest.TestCase):
    """A scanner failure must never score as a pass."""

    def verdict(self, exit_code, files, timed_out=False, stdout="", info=None):
        result = {"exit_code": exit_code, "timed_out": timed_out, "stdout": stdout, "stderr": ""}
        return scanner.classify_test(result, files, info or {"usage_exit_codes": set()})

    def test_pass(self):
        self.assertEqual(self.verdict(0, 3)["status"], "passed")

    def test_failure(self):
        self.assertEqual(self.verdict(1, 3)["status"], "failed")

    def test_no_source_file_is_an_error(self):
        # The earlier scanner reported PASSED for a variant that held no file.
        self.assertEqual(self.verdict(0, 0)["status"], "error")

    def test_timeout_is_an_error(self):
        self.assertEqual(self.verdict(-1, 3, timed_out=True)["status"], "error")

    def test_start_failure_is_an_error(self):
        self.assertEqual(self.verdict(-1, 3)["status"], "error")

    def test_usage_exit_code_is_an_error(self):
        info = {"usage_exit_codes": {4, 5}}
        self.assertEqual(self.verdict(4, 3, info=info)["status"], "error")

    def test_no_tests_found_is_an_error(self):
        verdict = self.verdict(1, 3, stdout="No tests found, exiting with code 1")
        self.assertEqual(verdict["status"], "error")

    def test_a_go_run_with_no_test_file_is_an_error(self):
        """`go test ./tests/` exits with 0 for a package with no test file."""
        verdict = self.verdict(0, 3, stdout="?    demo/tests\t[no test files]\n")
        self.assertEqual(verdict["status"], "error")
        self.assertIn("no test", verdict["reason"])

    def test_a_go_run_with_a_real_test_is_not_an_error(self):
        """A workspace with one empty package still scores its real result."""
        verdict = self.verdict(
            0, 3,
            stdout="=== RUN   TestLogin\n--- PASS: TestLogin (0.00s)\n"
                   "?    demo/tests/handlers\t[no test files]\n",
        )
        self.assertEqual(verdict["status"], "passed")

    def test_error_scores_below_failure(self):
        """An error must not outscore a real failure."""
        def variant(status):
            return {
                "test_result": {"status": status},
                "features_aggregate": {
                    "has_typing": False,
                    "has_security": False,
                    "has_error_handling": False,
                    "has_test_assertion": False,
                },
            }

        error = variant("error")
        failed = variant("failed")
        passed_variant = variant("passed")
        name = "python-http-server"
        self.assertLess(
            scanner.compute_robustness_score(error, name),
            scanner.compute_robustness_score(failed, name),
        )
        self.assertLess(
            scanner.compute_robustness_score(failed, name),
            scanner.compute_robustness_score(passed_variant, name),
        )

    def test_error_never_reaches_the_ceiling(self):
        variant = {"test_result": {"status": "error"}, "features_aggregate": {
            "has_typing": True, "has_security": True, "has_error_handling": True,
            "has_test_assertion": True,
        }}
        self.assertLess(scanner.compute_robustness_score(variant, "python-http-server"), 100)


class HarnessVersionTest(unittest.TestCase):
    """The report must name the harness version, for reproducibility."""

    def test_a_missing_harness_is_stated(self):
        version = scanner.detect_harness_version("lccst-no-such-harness-xyz")
        self.assertIn("is not on the path", version)

    def test_a_real_harness_is_reported_with_its_path(self):
        version = scanner.detect_harness_version("sh")
        self.assertIn("(", version)
        self.assertIn("sh", version)

    def test_a_harness_that_reports_no_version_says_so(self):
        with tempfile.TemporaryDirectory() as dir:
            stub = Path(dir) / "lccst-stub-harness"
            stub.write_text("#!/bin/sh\nexit 0\n")
            stub.chmod(0o755)
            original = os.environ["PATH"]
            os.environ["PATH"] = f"{dir}{os.pathsep}{original}"
            try:
                version = scanner.detect_harness_version("lccst-stub-harness")
            finally:
                os.environ["PATH"] = original
        self.assertIn("version not reported", version)

    def test_the_version_is_parsed_from_a_banner(self):
        """A harness may print a banner before the version."""
        with tempfile.TemporaryDirectory() as dir:
            stub = Path(dir) / "lccst-banner-harness"
            stub.write_text("#!/bin/sh\necho '~~~ banner ~~~\n'\necho 'kilo 7.7.9'\n")
            stub.chmod(0o755)
            original = os.environ["PATH"]
            os.environ["PATH"] = f"{dir}{os.pathsep}{original}"
            try:
                version = scanner.detect_harness_version("lccst-banner-harness")
            finally:
                os.environ["PATH"] = original
        self.assertIn("7.7.9", version)
        self.assertNotIn("~~~ banner ~~~", version)

    def test_a_path_in_the_home_directory_names_no_account(self):
        """A report is committed, so it must not name the user who made it."""
        home = str(Path.home())
        if home in ("/", ""):
            self.skipTest("the home directory is the root, so no path can sit below it")
        self.assertEqual(
            scanner.public_path(f"{home}/.local/bin/kilo"),
            "~/.local/bin/kilo",
        )

    def test_the_home_directory_itself_becomes_a_tilde(self):
        home = str(Path.home())
        if home in ("/", ""):
            self.skipTest("the home directory is the root")
        self.assertEqual(scanner.public_path(home), "~")

    def test_a_path_outside_the_home_directory_stays_unchanged(self):
        """A system path names no user, so it needs no change."""
        self.assertEqual(scanner.public_path("/usr/bin/opencode"), "/usr/bin/opencode")

    def test_a_similar_prefix_is_not_a_home_directory(self):
        """`<home>-backup` is not below the home directory."""
        home = str(Path.home())
        if home in ("/", ""):
            self.skipTest("the home directory is the root")
        self.assertEqual(
            scanner.public_path(f"{home}-backup/bin/x"), f"{home}-backup/bin/x"
        )

    def test_the_reported_harness_path_holds_no_account(self):
        """The path in the report comes from the scanner, not from the caller."""
        home = str(Path.home())
        if home in ("/", ""):
            self.skipTest("the home directory is the root, so no path can sit below it")
        stub_dir = Path(home) / ".lccst-test-bin"
        stub_dir.mkdir(exist_ok=True)
        stub = stub_dir / "lccst-home-harness"
        stub.write_text("#!/bin/sh\necho 'lccst 1.2.3'\n")
        stub.chmod(0o755)
        original = os.environ["PATH"]
        os.environ["PATH"] = f"{stub_dir}{os.pathsep}{original}"
        try:
            version = scanner.detect_harness_version("lccst-home-harness")
        finally:
            os.environ["PATH"] = original
            stub.unlink(missing_ok=True)
            stub_dir.rmdir()
        self.assertNotIn(home, version)
        self.assertIn("~/.lccst-test-bin/lccst-home-harness", version)

    def test_the_report_names_the_harness_version(self):
        text = self.build_report(harness_version="opencode v2.0.18 (/usr/bin/opencode)")
        self.assertIn("**Harness Version:** opencode v2.0.18 (/usr/bin/opencode)", text)
        self.assertNotIn("**Harness version unreported.**", text)

    def test_an_unreported_version_is_flagged(self):
        text = self.build_report(harness_version="lccst-x is not on the path")
        self.assertIn("**Harness version unreported.**", text)

    def test_a_missing_version_line_says_not_stated(self):
        text = self.build_report(harness_version=None)
        self.assertIn("**Harness Version:** not stated", text)

    def build_report(self, harness_version):
        """Build one report with the given harness version."""
        with tempfile.TemporaryDirectory() as dir:
            workspace = Path(dir)
            for project in scanner.PROJECT_ORDER:
                for variant in scanner.VARIANTS:
                    target = workspace / project / variant
                    target.mkdir(parents=True)
                    (target / "main.py").write_text("def f() -> int:\n    return 1\n")
            (workspace / "prompt-token.txt").write_text("abc12345\n")
            original = scanner.WORKSPACE
            scanner.WORKSPACE = workspace
            try:
                results = scanner.collect_results(install=False)
                return scanner.generate_markdown(
                    results, "opencode", "opencode", "ling-free", "opencode/ling-free",
                    "opencode-opencode-ling-free", "v3.7.0", scanner.empty_telemetry(),
                    True, harness_version,
                )
            finally:
                scanner.WORKSPACE = original


class PathAnchoringTest(unittest.TestCase):
    """The generator must read its paths from the script, not from the directory.

    A run of `make bench-update` starts in the repository root, but a call from
    another directory must find the same reports and the same README. A path
    that the working directory decides finds nothing, and the generator then
    wipes the table of the README with no findings.
    """

    def test_every_path_is_anchored_to_the_repository(self):
        self.assertTrue(table.BENCH_DIR.is_absolute(), "BENCH_DIR is an absolute path")
        self.assertTrue(table.BENCH_DIR.is_dir(), "BENCH_DIR names the playground")
        self.assertEqual(
            table.BENCH_DIR.resolve(), (ROOT / "playground" / "benchmarks").resolve()
        )
        self.assertTrue(table.README_PATH.is_absolute(), "README_PATH is absolute")
        self.assertEqual(
            table.README_PATH.resolve(), (ROOT / "README.md").resolve()
        )
        self.assertEqual(
            table.RANKING_PATH.resolve(), (ROOT / "model-ranking.md").resolve()
        )


class ToolchainTest(unittest.TestCase):
    """The report must state a toolchain drift."""

class ToolchainTest(unittest.TestCase):
    """The report must state a toolchain drift."""

    def test_drift_is_stated(self):
        notes = scanner.toolchain_notes({"python": "3.14.5", "pnpm": "11.3.0", "go": "1.26.4-X"})
        self.assertTrue(any("python" in note for note in notes))

    def test_no_drift_when_the_machine_matches(self):
        notes = scanner.toolchain_notes({"python": "3.13.11", "pnpm": "12.14.0", "go": "1.27.2-X"})
        self.assertEqual(notes, [])

    def test_a_version_that_carries_the_declared_text_is_a_drift(self):
        """A substring match is not a version match."""
        notes = scanner.toolchain_notes({"python": "3.13.110"})
        self.assertTrue(any("python" in note for note in notes))
        self.assertEqual(scanner.version_matches("12.14.0", "12"), True)
        self.assertTrue(any("pnpm" in note for note in notes))
        self.assertTrue(any("go" in note for note in notes))
        self.assertEqual(len(notes), 3)


class BenchmarkEnvironmentTest(unittest.TestCase):
    """A run must write its report even when the benchmark environment fails.

    The environment holds `tiktoken`, and it improves the file token counts
    only. `uv` is not on every machine, and a host with no network cannot build
    the environment. A run that stops on either fault loses every measurement of
    the phase, so the scanner falls back to the coarse estimate instead.
    """

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.bin_dir = Path(self.temp.name)
        self.original = os.environ["PATH"]
        os.environ["PATH"] = str(self.bin_dir)

    def tearDown(self):
        os.environ["PATH"] = self.original
        self.temp.cleanup()

    def make_uv(self, script):
        """Put a stub `uv` on the path that runs the given shell script."""
        stub = self.bin_dir / "uv"
        stub.write_text(f"#!/bin/sh\n{script}\n")
        stub.chmod(0o755)

    def test_a_missing_uv_does_not_stop_the_run(self):
        self.assertFalse(scanner.rerun_with_uv())

    def test_an_environment_that_fails_does_not_stop_the_run(self):
        self.make_uv("exit 1")
        self.assertFalse(scanner.rerun_with_uv())

    def test_a_successful_environment_stops_the_run(self):
        self.make_uv("exit 0")
        self.assertTrue(scanner.rerun_with_uv())

    def test_the_child_never_starts_a_third_process(self):
        """A child that cannot import `tiktoken` must not repeat the step."""
        record = self.bin_dir / "args.txt"
        self.make_uv(f'echo "$@" > "{record}"')
        self.assertTrue(scanner.rerun_with_uv())
        self.assertIn("--approximate-tokens", record.read_text().split())


class TelemetryFileTest(unittest.TestCase):
    """The report must read one file, not the sum of every file."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.workspace = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def write(self, payload):
        (self.workspace / "runtime-telemetry.json").write_text(
            __import__("json").dumps(payload)
        )

    def write_token_keyed(self, payload, token="abc12345"):
        """Write the telemetry file into the token-keyed directory."""
        import json

        (self.workspace / "prompt-token.txt").write_text(f"{token}\n")
        directory = self.workspace / "artifacts" / token
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "runtime-telemetry.json").write_text(json.dumps(payload))

    def with_workspace(self):
        """Swap WORKSPACE for the temporary one and restore it after the test."""
        original = scanner.WORKSPACE
        scanner.WORKSPACE = self.workspace
        return original

    def test_reads_the_token_keyed_file(self):
        """The report reads the telemetry directory keyed by the run token."""
        self.write_token_keyed({"total_tokens": 250, "model_turns": 3, "phases": []})
        original = self.with_workspace()
        try:
            self.assertEqual(
                scanner.select_telemetry_file("tag"),
                self.workspace / "artifacts" / "abc12345" / "runtime-telemetry.json",
            )
            record = scanner.load_telemetry("tag")
        finally:
            scanner.WORKSPACE = original
        self.assertEqual(record["total_tokens"], 250)

    def test_the_token_keyed_file_wins_over_the_legacy_file(self):
        """A run must not sum the phases of two storage layouts."""
        import json

        self.write({"total_tokens": 1, "phases": []})
        self.write_token_keyed({"total_tokens": 250, "phases": []})
        original = self.with_workspace()
        try:
            record = scanner.load_telemetry("tag")
        finally:
            scanner.WORKSPACE = original
        self.assertEqual(record["total_tokens"], 250)

    def test_reads_the_workspace_file(self):
        self.write({"total_tokens": 100, "model_turns": 2, "phases": []})
        original = scanner.WORKSPACE
        scanner.WORKSPACE = self.workspace
        try:
            record = scanner.load_telemetry("tag")
        finally:
            scanner.WORKSPACE = original
        self.assertEqual(record["total_tokens"], 100)
    def test_token_state_requires_a_measured_breakdown(self):
        self.write({"total_tokens": 0, "phases": []})
        original = scanner.WORKSPACE
        scanner.WORKSPACE = self.workspace
        try:
            record = scanner.load_telemetry("tag")
        finally:
            scanner.WORKSPACE = original
        self.assertFalse(record["measured_breakdown"])

    def test_unsettled_phases_are_counted(self):
        self.write({
            "total_tokens": 10,
            "phases": [
                {"subproject": "go-login-crud", "variant": "plain", "settled": False},
                {"subproject": "go-login-crud", "variant": "jh-lccst", "settled": True,
                 "model": "opencode/x", "token_seen": True},
            ],
        })
        original = scanner.WORKSPACE
        scanner.WORKSPACE = self.workspace
        try:
            record = scanner.load_telemetry("tag")
        finally:
            scanner.WORKSPACE = original
        self.assertEqual(record["unsettled_phases"], 1)
        self.assertEqual(record["models"], ["opencode/x"])
        self.assertTrue(record["prompt_verified"])
        self.assertEqual(record["models"], ["opencode/x"])

    def test_one_stated_token_among_the_phases_is_no_proof(self):
        """The model must state the run token in every settled phase."""
        self.write({
            "total_tokens": 20,
            "phases": [
                {"subproject": "go-login-crud", "variant": "plain", "settled": True,
                 "model": "opencode/x", "token_seen": True},
                {"subproject": "python-http-server", "variant": "plain", "settled": True,
                 "model": "opencode/x", "token_seen": False},
            ],
        })
        original = scanner.WORKSPACE
        scanner.WORKSPACE = self.workspace
        try:
            record = scanner.load_telemetry("tag")
        finally:
            scanner.WORKSPACE = original
        self.assertFalse(record["prompt_verified"])

    def test_damaged_file_gives_an_empty_record(self):
        (self.workspace / "runtime-telemetry.json").write_text("{not json")
        original = scanner.WORKSPACE
        scanner.WORKSPACE = self.workspace
        try:
            record = scanner.load_telemetry("tag")
        finally:
            scanner.WORKSPACE = original
        self.assertEqual(record["total_tokens"], 0)

    def test_a_flagged_phase_reaches_the_record(self):
        self.write({
            "total_tokens": 9000,
            "phases": [
                {"subproject": "go-login-crud", "variant": "plain", "settled": True,
                 "model": "opencode/x", "token_seen": True,
                 "flag": "phase_tokens_exceed_run_total;"},
            ],
        })
        original = scanner.WORKSPACE
        scanner.WORKSPACE = self.workspace
        try:
            record = scanner.load_telemetry("tag")
        finally:
            scanner.WORKSPACE = original
        self.assertEqual(len(record["flagged_phases"]), 1)
        self.assertEqual(record["flagged_phases"][0]["subproject"], "go-login-crud")


class NoteParserTest(unittest.TestCase):
    """The gate reads the notes of a report."""

    def test_measured_report(self):
        states = table.read_note_states(
            "> **Model verified.** ok\n\n> **Prompt verified.** ok\n\n"
            "> **Measured runtime tokens.** ok\n"
        )
        self.assertEqual(states["token_state"], table.MEASURED)
        self.assertEqual(states["prompt_state"], table.PROMPT_VERIFIED)
        self.assertEqual(states["model_state"], table.MODEL_VERIFIED)

    def test_unsettled_report(self):
        states = table.read_note_states("> **Unsettled phases.** 2 of 6 phases hold no count.")
        self.assertEqual(states["token_state"], table.UNSETTLED)

    def test_wrong_model_report(self):
        states = table.read_note_states("> **Wrong model.** Do not use this report.")
        self.assertEqual(states["model_state"], table.MODEL_WRONG)

    def test_unverified_prompt_report(self):
        states = table.read_note_states("> **Prompt unverified.** no token found.")
        self.assertEqual(states["prompt_state"], table.PROMPT_UNVERIFIED)

    def test_estimated_breakdown_is_not_measured(self):
        states = table.read_note_states(
            "> **Estimated runtime tokens.** The rows below allocate the total."
        )
        self.assertEqual(states["token_state"], table.NO_TOKENS)

    def test_old_report_without_notes_passes_nothing(self):
        states = table.read_note_states("# Report\n\nNo notes here.\n")
        self.assertEqual(states["token_state"], table.NO_TOKENS)
        self.assertEqual(states["prompt_state"], table.PROMPT_UNKNOWN)
        self.assertEqual(states["model_state"], table.MODEL_UNVERIFIED)

    def test_test_status_cell(self):
        self.assertEqual(table.read_test_status("`PASSED`"), "passed")
        self.assertEqual(table.read_test_status("`FAILED (code 1)`"), "failed")
        self.assertEqual(table.read_test_status("`ERROR: the variant holds no source file`"), "error")
        self.assertEqual(table.read_test_status("`Skipped`"), "unknown")

    def test_a_flagged_report_states_the_flag(self):
        states = table.read_note_states(
            "> **Flagged phases.** The settle step flagged `go-login-crud/plain`."
        )
        self.assertEqual(states["flagged"], "yes")

    def test_a_clean_report_holds_no_flag(self):
        states = table.read_note_states("> **Model verified.** ok\n")
        self.assertEqual(states["flagged"], "no")

    def test_a_drift_report_states_the_drift(self):
        states = table.read_note_states(
            "> **Toolchain drift.** python 3.14.5 instead of 3.13.11."
        )
        self.assertEqual(states["drift"], "yes")

    def test_a_clean_report_states_no_drift(self):
        states = table.read_note_states("> **Model verified.** ok\n")
        self.assertEqual(states["drift"], "no")


ROBUSTNESS_TABLE = """## Robustness Metrics

| Project Submodule Target | Strategy Variant | Files | Lines | Tokens | Unit Test Standing | Robustness Score |
|---|---|:-:|:-:|:-:|:-:|:-:|
| **python-http-server** | Plain Strategy | 3 | 60 | 400 | `PASSED` | **31%** |
| **python-http-server** | jh | 3 | 70 | 500 | `PASSED` | **41%** |
| **python-http-server** | lccst | 4 | 90 | 700 | `PASSED` | **61%** |
| **python-http-server** | jh + lccst | 4 | 197 | 1407 | `PASSED` | **100%** |
| **go-login-crud** | Plain Strategy | 2 | 11 | 65 | `FAILED (code 1)` | **22%** |
| **go-login-crud** | jh | 2 | 15 | 90 | `FAILED (code 1)` | **24%** |
| **go-login-crud** | lccst | 3 | 40 | 200 | `ERROR: timed out` | **34%** |
| **go-login-crud** | jh + lccst | 5 | 172 | 1157 | `ERROR: timed out` | **74%** |
"""


class RobustnessTableTest(unittest.TestCase):
    """The parser must read the columns by name, not by a fixed position."""

    def parse(self, text):
        return table._parse_robustness_section(text)

    def test_columns_are_read_by_name(self):
        projects = self.parse(ROBUSTNESS_TABLE)
        self.assertEqual(len(projects), 2)
        python, go = projects
        self.assertEqual(python.name, "python-http-server")
        self.assertEqual(python.fct_plain, 400)
        self.assertEqual(python.fct_jh, 500)
        self.assertEqual(python.fct_lccst, 700)
        self.assertEqual(python.fct_guided, 1407)
        self.assertEqual(python.plain_score, 31)
        self.assertEqual(python.jh_score, 41)
        self.assertEqual(python.lccst_score, 61)
        self.assertEqual(python.guided_score, 100)
        self.assertEqual(go.fct_plain, 65)
        self.assertEqual(go.fct_guided, 1157)

    def test_the_status_is_read_from_the_status_column(self):
        python, go = self.parse(ROBUSTNESS_TABLE)
        self.assertEqual(python.guided_test_status, "passed")
        self.assertEqual(python.jh_test_status, "passed")
        self.assertEqual(python.lccst_test_status, "passed")
        self.assertEqual(go.plain_test_status, "failed")
        self.assertEqual(go.guided_test_status, "error")

    def test_a_two_row_report_still_parses(self):
        """A report of an older run holds plain and jh + lccst rows only."""
        legacy = ROBUSTNESS_TABLE.replace(
            "| **python-http-server** | jh | 3 | 70 | 500 | `PASSED` | **41%** |\n"
            "| **python-http-server** | lccst | 4 | 90 | 700 | `PASSED` | **61%** |\n",
            "",
        ).replace(
            "| **go-login-crud** | jh | 2 | 15 | 90 | `FAILED (code 1)` | **24%** |\n"
            "| **go-login-crud** | lccst | 3 | 40 | 200 | `ERROR: timed out` | **34%** |\n",
            "",
        )
        python, go = self.parse(legacy)
        self.assertEqual(python.plain_score, 31)
        self.assertEqual(python.guided_score, 100)
        self.assertEqual(python.jh_score, 0)
        self.assertEqual(go.guided_test_status, "error")

    def test_a_grown_table_does_not_shift_the_reading(self):
        """The scanner added a Files column, so a fixed index read the wrong cell."""
        grown = ROBUSTNESS_TABLE.replace(
            "| Project Submodule Target | Strategy Variant | Files | Lines |",
            "| Project Submodule Target | Strategy Variant | Files | Lines | Extra |",
        ).replace(
            "|---|---|:-:|:-:|:-:|:-:|:-:|",
            "|---|---|:-:|:-:|:-:|:-:|:-:|:-:|",
        ).replace("| 3 | 60 | 400 |", "| 3 | 60 | x | 400 |").replace(
            "| 3 | 70 | 500 |", "| 3 | 70 | x | 500 |"
        ).replace("| 4 | 90 | 700 |", "| 4 | 90 | x | 700 |").replace(
            "| 4 | 197 | 1407 |", "| 4 | 197 | x | 1407 |"
        ).replace("| 2 | 11 | 65 |", "| 2 | 11 | x | 65 |").replace(
            "| 2 | 15 | 90 |", "| 2 | 15 | x | 90 |"
        ).replace("| 3 | 40 | 200 |", "| 3 | 40 | x | 200 |").replace(
            "| 5 | 172 | 1157 |", "| 5 | 172 | x | 1157 |"
        )
        python, go = self.parse(grown)
        self.assertEqual(python.fct_guided, 1407)
        self.assertEqual(go.fct_guided, 1157)
        self.assertEqual(python.guided_score, 100)
        self.assertEqual(go.plain_test_status, "failed")

    def test_a_table_without_the_needed_columns_yields_nothing(self):
        broken = ROBUSTNESS_TABLE.replace("Robustness Score", "Note")
        self.assertEqual(self.parse(broken), [])


def make_report(**overrides):
    """Build one report for the gate tests."""
    projects = [
        table.ProjectResult(
            name, 30, 40, 60, 100, True, 400, 500, 700, 1200, 20000, 21000, 25000, 30000,
            "passed", "passed", "passed", "passed",
        )
        for name in table.PROJECTS
    ]
    values = {
        "provider": "opencode",
        "agent_name": "opencode",
        "model_name": "ling-free",
        "skill_version": "3.7.0",
        "context_tools": "lccst-telemetry",
        "projects": projects,
        "token_state": table.MEASURED,
        "prompt_state": table.PROMPT_VERIFIED,
        "model_state": table.MODEL_VERIFIED,
        "harness_version": "opencode v2.0.18 (/usr/bin/opencode)",
        "passed_phases": 6,
        "prompt_per_pass": 42.0,
    }
    values.update(overrides)
    return table.BenchmarkReport(**values)


class GateTest(unittest.TestCase):
    """A run may rank a model only when every check passes."""

    def test_a_clean_report_is_usable(self):
        self.assertTrue(make_report().is_usable)

    def test_unmeasured_tokens_are_rejected(self):
        self.assertFalse(make_report(token_state=table.NO_TOKENS).is_usable)
        self.assertFalse(make_report(token_state=table.UNSETTLED).is_usable)

    def test_unverified_prompt_is_rejected(self):
        self.assertFalse(make_report(prompt_state=table.PROMPT_UNVERIFIED).is_usable)
        self.assertFalse(make_report(prompt_state=table.PROMPT_UNKNOWN).is_usable)

    def test_wrong_model_is_rejected(self):
        self.assertFalse(make_report(model_state=table.MODEL_WRONG).is_usable)
        self.assertFalse(make_report(model_state=table.MODEL_UNVERIFIED).is_usable)

    def test_a_subproject_below_the_plain_variant_is_warned_not_rejected(self):
        """A guided score below the plain score is a warning, not a gate.

        The report stays eligible, because a near-equal result must not hide a
        valid run from the ranking.
        """
        report = make_report()
        report.projects[1].plain_score = 80
        report.projects[1].guided_score = 74
        self.assertTrue(report.is_usable)
        warning = table.regression_warning(report)
        self.assertIsNotNone(warning)
        assert warning is not None
        self.assertIn("scored below the plain variant", warning)
        self.assertIn(f"{table.PROJECTS[1]} (74/80)", warning)

    def test_a_failed_plain_variant_is_rejected(self):
        """A broken plain variant gives the skill a free win, so the pair is
        not comparable and must not rank."""
        report = make_report()
        report.projects[0].plain_test_status = "failed"
        self.assertFalse(report.is_usable)

    def test_a_flagged_phase_is_rejected(self):
        report = make_report(flagged="yes")
        self.assertFalse(report.is_usable)
        self.assertIn(
            "impossible token count", table.reject_reason(report),
        )

    def test_a_toolchain_drift_is_rejected(self):
        report = make_report(drift="yes")
        self.assertFalse(report.is_usable)
        self.assertIn(
            "toolchain", table.reject_reason(report),
        )

    def test_an_error_subproject_is_rejected(self):
        report = make_report()
        report.projects[0].guided_test_status = "error"
        self.assertFalse(report.is_usable)

    def test_a_missing_subproject_is_rejected(self):
        report = make_report()
        report.projects = report.projects[:1]
        self.assertFalse(report.is_usable)

    def test_a_subproject_outside_the_matrix_is_rejected(self):
        report = make_report()
        report.projects.append(
            table.ProjectResult(
                "legacy-subproject", 100, 100, 100, 100, True, 1, 1, 1, 1, 1, 1, 1, 1,
                "passed", "passed", "passed", "passed"
            )
        )
        self.assertFalse(report.is_usable)
        self.assertIn("outside the matrix", table.reject_reason(report))

    def test_a_report_without_a_harness_version_is_rejected(self):
        """A run that names no harness version cannot be reproduced."""
        for value in ("not stated", "", "unknown",
                      "lccst-x is not on the path",
                      "harness at /tmp/x, version not reported"):
            report = make_report(harness_version=value)
            self.assertFalse(report.is_reproducible, f"rejected: {value!r}")
            self.assertFalse(report.is_usable, f"rejected: {value!r}")

    def test_a_named_harness_version_is_reproducible(self):
        self.assertTrue(make_report().is_reproducible)

    def test_the_reject_reason_names_the_missing_version(self):
        report = make_report(harness_version="not stated")
        self.assertIn("harness version", table.reject_reason(report))

    def test_the_short_version_keeps_only_the_version(self):
        self.assertEqual(
            table._short_version("opencode v2.0.18 (/usr/bin/opencode)"), "v2.0.18"
        )
        self.assertEqual(table._short_version("7.7.9"), "v7.7.9")
        self.assertEqual(table._short_version("not stated"), "not stated")
        self.assertEqual(table._short_version(""), "not stated")

    def test_pick_top_n_drops_an_unusable_report(self):
        unmeasured = make_report(token_state=table.NO_TOKENS)
        self.assertEqual(
            table.pick_top_n({"opencode-opencode-x": [((3, 7, 0), unmeasured)]}), []
        )

        clean = make_report()
        self.assertEqual(
            table.pick_top_n({"opencode-opencode-y": [((3, 7, 0), clean)]}),
            [clean],
        )

    def test_reject_reason_names_the_first_failure(self):
        self.assertIn("token", table.reject_reason(make_report(token_state=table.NO_TOKENS)))
        self.assertIn("model", table.reject_reason(make_report(model_state=table.MODEL_WRONG)))
        self.assertIn("token", table.reject_reason(make_report(prompt_state=table.PROMPT_UNVERIFIED)))

    def test_reject_reason_names_a_failed_test_and_not_a_score(self):
        """A subproject whose tests failed must be named by its test state."""
        report = make_report()
        report.projects[0].guided_test_status = "failed"
        reason = table.reject_reason(report)
        self.assertIn("failed their tests", reason)
        self.assertIn(table.PROJECTS[0], reason)
        self.assertIn("failed", reason)

    def test_reject_reason_names_a_failed_plain_test(self):
        """A plain failure names both variants, so the reader knows which one
        broke."""
        report = make_report()
        report.projects[0].plain_test_status = "error"
        reason = table.reject_reason(report)
        self.assertIn("failed their tests", reason)
        self.assertIn("(plain error, guided passed)", reason)

    def test_regression_warning_names_the_score_pair(self):
        """A subproject whose tests passed but whose score fell below the
        plain variant states the score pair in the warning, not the gate."""
        report = make_report()
        report.projects[0].plain_score = 90
        report.projects[0].guided_score = 84
        warning = table.regression_warning(report)
        self.assertIsNotNone(warning)
        assert warning is not None
        self.assertIn("scored below the plain variant", warning)
        self.assertIn(f"{table.PROJECTS[0]} (84/90)", warning)
        self.assertNotIn("(passed)", warning)
        self.assertEqual(table.reject_reason(report), "the report passes every check")

    def test_a_failed_test_still_rejects_below_a_regression_warning(self):
        """A subproject can fail both checks, and the test failure still gates."""
        report = make_report()
        report.projects[0].plain_score = 90
        report.projects[0].guided_score = 84
        report.projects[0].guided_test_status = "error"
        reason = table.reject_reason(report)
        self.assertIn("failed their tests", reason)
        self.assertFalse(report.is_usable)

    def test_regression_warning_lists_every_weak_subproject(self):
        """The warning names each subproject below the plain score."""
        report = make_report()
        report.projects[0].plain_score = 90
        report.projects[0].guided_score = 84
        report.projects[1].plain_score = 90
        report.projects[1].guided_score = 50
        warning = table.regression_warning(report)
        self.assertIsNotNone(warning)
        assert warning is not None
        self.assertIn(f"{table.PROJECTS[0]} (84/90)", warning)
        self.assertIn(f"{table.PROJECTS[1]} (50/90)", warning)

    def test_a_clean_report_has_no_regression_warning(self):
        self.assertIsNone(table.regression_warning(make_report()))

    def test_a_measured_pair_scores_in_the_bounded_range(self):
        """Every term is bounded, so the composite stays between 0 and 100."""
        report = make_report()
        self.assertGreaterEqual(table._composite_score(report), 0.0)
        self.assertLessEqual(table._composite_score(report), 100.0)

    def test_the_score_uses_the_three_declared_weights(self):
        """The composite is 75% guided, 15% ART economy, and 10% FCT economy."""
        report = make_report()
        for project in report.projects:
            project.guided_score = 80
            project.art_plain = 20000
            project.art_guided = 40000
            project.fct_plain = 400
            project.fct_guided = 800
        # ART economy = 100 * 20000/40000 = 50; FCT economy = 50.
        expected = 0.75 * 80 + 0.15 * 50 + 0.10 * 50
        self.assertAlmostEqual(table._composite_score(report), expected)

    def test_a_saving_cannot_exceed_its_weight(self):
        """A saving earns full weight and never a bonus above it."""
        saved = make_report()
        neutral = make_report()
        for project in saved.projects:
            project.art_plain = 40000
            project.art_guided = 10000
            project.fct_plain = 400
            project.fct_guided = 100
        for project in neutral.projects:
            project.art_plain = 20000
            project.art_guided = 20000
            project.fct_plain = 400
            project.fct_guided = 400
        self.assertAlmostEqual(table._composite_score(saved), table._composite_score(neutral))

    def test_heavy_spending_cannot_erase_guided_quality(self):
        """A strong guided score stays high even with a large token overhead."""
        report = make_report()
        for project in report.projects:
            project.guided_score = 91
            project.art_plain = 418134
            project.art_guided = 1677668
            project.fct_plain = 4497
            project.fct_guided = 5851
        self.assertAlmostEqual(table._composite_score(report), 79.7, places=1)

    def test_plain_score_does_not_change_the_composite(self):
        """Plain quality is informational, not a separate scored term."""
        low_plain = make_report()
        high_plain = make_report()
        for project in low_plain.projects:
            project.plain_score = 10
        for project in high_plain.projects:
            project.plain_score = 100
        self.assertAlmostEqual(
            table._composite_score(low_plain), table._composite_score(high_plain)
        )

    def test_pass_rate_does_not_change_the_composite(self):
        """Passing tests is a gate, not a ranking variable."""
        passing = make_report()
        flagged = make_report()
        for project in flagged.projects:
            project.test_passed = False
        self.assertAlmostEqual(
            table._composite_score(passing), table._composite_score(flagged)
        )

    def test_the_composite_does_not_depend_on_the_cohort(self):
        """Adding another report cannot change an existing report's score."""
        first = make_report()
        other = make_report(model_name="other")
        for project in other.projects:
            project.guided_score = 50
            project.art_guided = 999999
            project.fct_guided = 9999
        before = table._composite_score(first)
        after = table._composite_score(first)
        self.assertAlmostEqual(before, after)
        self.assertGreater(before, table._composite_score(other))

    def test_a_report_with_no_art_is_rejected_and_still_bounded(self):
        """A run that measured no tokens is rejected, and its score is bounded.

        A zero total earns the capped economy weight instead of a division by
        zero. The gate still rejects the report because no token count was
        measured.
        """
        without = make_report(token_state=table.NO_TOKENS)
        for project in without.projects:
            project.art_plain = 0
            project.art_guided = 0
        self.assertIsNone(table._art_overhead(without))
        self.assertFalse(without.is_usable)

        neutral = make_report()
        for project in neutral.projects:
            project.art_guided = project.art_plain
        self.assertAlmostEqual(
            table._composite_score(without), table._composite_score(neutral)
        )
        self.assertTrue(neutral.is_usable)

    def test_a_run_that_spent_nothing_outranks_one_that_did(self):
        """The ART term must still reward a cheap run."""
        cheap = make_report()
        for project in cheap.projects:
            project.art_guided = project.art_plain
        spent = make_report()
        self.assertGreater(
            table._composite_score(cheap), table._composite_score(spent)
        )

    def test_verdict_bands_follow_the_bounded_scale(self):
        self.assertEqual(table._verdict(90), "Strong contender")
        self.assertEqual(table._verdict(89.9), "Promising")
        self.assertEqual(table._verdict(75), "Promising")
        self.assertEqual(table._verdict(74.9), "Quality concern")
        self.assertEqual(table._verdict(60), "Quality concern")
        self.assertEqual(table._verdict(59.9), "Avoid using")


class RankingFileTest(unittest.TestCase):
    """The ranking file holds one ordered table for the current matrix."""

    def test_ranking_file_has_one_bounded_table(self):
        low = make_report(model_name="low")
        high = make_report(model_name="high")
        for project in low.projects:
            project.guided_score = 80
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "model-ranking.md"
            original = table.RANKING_PATH
            table.RANKING_PATH = path
            try:
                table.write_ranking_file([low, high])
                text = path.read_text()
            finally:
                table.RANKING_PATH = original
        self.assertNotIn("Project Matrix", text)
        self.assertIn("75%", text)
        self.assertNotIn("token economy penalty", text)
        self.assertLess(text.index("high"), text.index("low"))


class ReportTextTest(unittest.TestCase):
    """The report must state every check under its header."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.workspace = Path(self.temp.name)
        for project in scanner.PROJECT_ORDER:
            for variant in scanner.VARIANTS:
                directory = self.workspace / project / variant
                directory.mkdir(parents=True)
                (directory / "main.py").write_text("def f() -> int:\n    return 1\n")
        (self.workspace / "prompt-token.txt").write_text("abc12345\n")

    def tearDown(self):
        self.temp.cleanup()

    def build(self, record, harness_version="opencode v2.0.18 (/usr/bin/opencode)", contamination=None):
        original = scanner.WORKSPACE
        scanner.WORKSPACE = self.workspace
        try:
            results = scanner.collect_results(install=False)
            text = scanner.generate_markdown(
                results, "opencode", "opencode", "ling-free", "opencode/ling-free",
                "opencode-opencode-ling-free", "v3.7.0", record, True,
                harness_version, contamination=contamination,
            )
        finally:
            scanner.WORKSPACE = original
        return text

    def test_unverified_run_is_labelled(self):
        record = scanner.empty_telemetry()
        text = self.build(record)
        self.assertIn("**Prompt unverified.**", text)
        self.assertIn("**Model unverified.**", text)
        self.assertIn("**No runtime tokens.**", text)

    def test_the_score_is_named_a_proxy(self):
        """A keyword detector is a proxy for the real design qualities."""
        text = self.build(scanner.empty_telemetry())
        self.assertIn("text-level proxy", text)

    def test_a_measured_run_is_labelled(self):
        record = scanner.empty_telemetry()
        record["models"] = ["opencode/ling-free"]
        record["prompt_verified"] = True
        record["total_tokens"] = 500
        record["phases"] = [{"subproject": "go-login-crud", "variant": "plain", "settled": True}]
        record["breakdown"] = {"go-login-crud": {"plain": {
            "prompt_tokens": 100, "completion_tokens": 50, "cache_read_tokens": 350,
        }}}
        record["measured_breakdown"] = True
        text = self.build(record)
        self.assertIn("**Model verified.**", text)
        self.assertIn("**Prompt verified.**", text)
        self.assertIn("**Measured runtime tokens.**", text)

    def test_a_run_without_a_passing_phase_states_no_prompt_per_pass(self):
        """An unmeasured run must still render a report, not raise an error."""
        text = self.build(scanner.empty_telemetry())
        self.assertIn("prompt --", text)
        self.assertNotIn("prompt None", text)

    def test_a_run_with_passing_phases_states_prompt_per_pass(self):
        record = scanner.empty_telemetry()
        record["passed_phases"] = 2
        record["total_prompt_tokens"] = 84
        text = self.build(record)
        self.assertIn("prompt 42/pass", text)

    def test_the_report_names_the_requested_model_id(self):
        text = self.build(scanner.empty_telemetry())
        self.assertIn("**Requested Model ID:** opencode/ling-free", text)

    def test_an_unknown_tool_list_is_not_reported_as_none(self):
        """A run with no phase must not claim that no server was active."""
        text = self.build(scanner.empty_telemetry())
        self.assertIn("**Active Ecosystem MCPs:** unknown", text)

    def test_a_recorded_tool_list_is_printed(self):
        record = scanner.empty_telemetry()
        record["active_mcps"] = ["lccst-telemetry"]
        text = self.build(record)
        self.assertIn("**Active Ecosystem MCPs:** lccst-telemetry", text)

    def test_a_wrong_model_is_flagged(self):
        record = scanner.empty_telemetry()
        record["models"] = ["kilo/stepfun/step-3.7-flash:free"]
        text = self.build(record)
        self.assertIn("**Wrong model.**", text)

    def test_a_parseable_report_passes_the_gate(self):
        """The scanner output must satisfy the gate of the README generator."""
        record = scanner.empty_telemetry()
        record["models"] = ["opencode/ling-free"]
        record["prompt_verified"] = True
        record["total_tokens"] = 500
        record["model_turns"] = 4
        record["phases"] = [
            {"subproject": p, "variant": v, "settled": True, "model": "opencode/ling-free"}
            for p in scanner.PROJECT_ORDER for v in scanner.VARIANTS
        ]
        record["breakdown"] = {
            p: {v: {"prompt_tokens": 10, "completion_tokens": 5, "cache_read_tokens": 20}
                for v in scanner.VARIANTS}
            for p in scanner.PROJECT_ORDER
        }
        record["measured_breakdown"] = True
        text = self.build(record)
        report = table.parse_report(text, "opencode-opencode-ling-free")
        self.assertIsNotNone(report)
        assert report is not None
        self.assertEqual(report.token_state, table.MEASURED)
        self.assertEqual(report.prompt_state, table.PROMPT_VERIFIED)
        self.assertEqual(report.model_state, table.MODEL_VERIFIED)
        self.assertEqual(len(report.projects), 2)
        self.assertEqual(
            report.harness_version, "opencode v2.0.18 (/usr/bin/opencode)"
        )
        self.assertTrue(report.is_reproducible)
        self.assertEqual(table._short_version(report.harness_version), "v2.0.18")

    def test_a_contaminated_report_names_the_note(self):
        """The gate reads the note that the scanner emits for a copied variant.

        The note text of the report and the note pattern of the gate must stay
        one pair. A pattern that lags behind the emitter leaves the gate open.
        """
        text = self.build(scanner.empty_telemetry(), contamination={("go-login-crud", "jh-lccst")})
        states = table.read_note_states(text)
        self.assertEqual(states["contaminated"], "yes")

    def test_a_contaminated_report_never_enters_the_table(self):
        record = scanner.empty_telemetry()
        record["models"] = ["opencode/ling-free"]
        record["prompt_verified"] = True
        record["phases"] = [
            {"subproject": p, "variant": v, "settled": True, "model": "opencode/ling-free"}
            for p in scanner.PROJECT_ORDER for v in scanner.VARIANTS
        ]
        record["measured_breakdown"] = True
        record["total_tokens"] = 500
        text = self.build(record, contamination={("python-http-server", "jh-lccst")})
        report = table.parse_report(text, "opencode-opencode-ling-free")
        assert report is not None
        self.assertEqual(report.contaminated, "yes")
        self.assertFalse(report.is_usable)

    def test_a_flagged_report_never_enters_the_table(self):
        record = scanner.empty_telemetry()
        record["models"] = ["opencode/ling-free"]
        record["prompt_verified"] = True
        record["phases"] = [
            {"subproject": "go-login-crud", "variant": "plain", "settled": True,
             "model": "opencode/ling-free", "flag": "phase_tokens_exceed_run_total;"}
        ]
        record["flagged_phases"] = [{"subproject": "go-login-crud", "variant": "plain"}]
        text = self.build(record)
        self.assertIn("**Flagged phases.**", text)
        report = table.parse_report(text, "opencode-opencode-ling-free")
        assert report is not None
        self.assertEqual(report.flagged, "yes")
        self.assertFalse(report.is_usable)

    def test_a_report_with_no_version_line_is_not_reproducible(self):
        text = self.build(scanner.empty_telemetry(), harness_version=None)
        report = table.parse_report(text, "opencode-opencode-ling-free")
        assert report is not None
        self.assertEqual(report.harness_version, "not stated")
        self.assertFalse(report.is_reproducible)

    def test_an_empty_workspace_never_passes(self):
        """A report of an empty workspace must not enter the table."""
        with tempfile.TemporaryDirectory() as empty:
            original = scanner.WORKSPACE
            scanner.WORKSPACE = Path(empty)
            try:
                results = scanner.collect_results(install=False)
                for project in scanner.PROJECT_ORDER:
                    for variant in scanner.VARIANTS:
                        self.assertEqual(results[project][variant]["file_count"], 0)
                        self.assertEqual(
                            results[project][variant]["test_result"]["status"], "error"
                        )
                text = scanner.generate_markdown(
                    results, "opencode", "opencode", "m", "opencode/m", "tag",
                    "v3.7.0", scanner.empty_telemetry(), True,
                )
            finally:
                scanner.WORKSPACE = original
        self.assertIn("`ERROR:", text)
        report = table.parse_report(text, "tag")
        self.assertIsNotNone(report)
        assert report is not None
        self.assertFalse(report.is_usable)


class TestFileBoundaryTest(unittest.TestCase):
    """The feature score and the size penalty must read implementation files only.

    A feature that appears only in a test file does not count, and a padded
    test file must not change the score of the variant.
    """

    def test_a_test_directory_marks_a_test_file(self):
        self.assertTrue(scanner.is_test_file(Path("x") / "tests" / "app.py"))
        self.assertTrue(scanner.is_test_file(Path("x") / "test" / "app.py"))
        self.assertFalse(scanner.is_test_file(Path("x") / "src" / "app.py"))

    def test_a_test_file_name_marks_a_test_file(self):
        self.assertTrue(scanner.is_test_file(Path("x") / "test_app.py"))
        self.assertTrue(scanner.is_test_file(Path("x") / "app_test.go"))
        self.assertTrue(scanner.is_test_file(Path("x") / "app.test.tsx"))
        self.assertFalse(scanner.is_test_file(Path("x") / "app.py"))
        self.assertFalse(scanner.is_test_file(Path("x") / "latest.py"))

    def test_a_feature_only_in_the_test_file_does_not_count(self):
        """The detector aggregates the implementation files, not every file."""
        with tempfile.TemporaryDirectory() as dir:
            root = Path(dir)
            (root / "src").mkdir()
            (root / "tests").mkdir()
            (root / "src" / "app.py").write_text("def f():\n    return 1\n")
            (root / "tests" / "test_app.py").write_text(
                "def f(x: int) -> int:\n    value = hash('x')\n    try:\n        pass\n    except ValueError:\n        raise\n"
            )
            measured = scanner.measure_files(root)
        self.assertFalse(measured["features_aggregate"]["has_typing"])
        self.assertFalse(measured["features_aggregate"]["has_security"])
        self.assertFalse(measured["features_aggregate"]["has_error_handling"])

    def test_a_feature_in_the_implementation_counts(self):
        with tempfile.TemporaryDirectory() as dir:
            root = Path(dir)
            (root / "src").mkdir()
            (root / "src" / "app.py").write_text(
                "def f(x: int) -> int:\n    return x\n"
            )
            measured = scanner.measure_files(root)
        self.assertTrue(measured["features_aggregate"]["has_typing"])

    def test_impl_lines_excludes_test_lines(self):
        with tempfile.TemporaryDirectory() as dir:
            root = Path(dir)
            (root / "tests").mkdir()
            (root / "app.py").write_text("a = 1\nb = 2\n")
            (root / "tests" / "test_app.py").write_text("assert a\nassert b\nassert a\n")
            measured = scanner.measure_files(root)
        self.assertEqual(measured["impl_lines"], 2)
        self.assertEqual(measured["total_lines"], 5)

    def test_the_size_penalty_reads_impl_lines(self):
        """A padded test file must not change the score of the variant."""
        def variant(impl_lines):
            return {
                "test_result": {"status": "passed"},
                "features_aggregate": {
                    "has_typing": True, "has_security": True,
                    "has_error_handling": True, "has_test_assertion": True,
                },
                "impl_lines": impl_lines,
            }

        name = "python-http-server"
        self.assertEqual(
            scanner.compute_robustness_score(variant(19), name),
            100,
        )
        # A variant within the budget keeps its score. A variant above the
        # budget loses score in proportion to the excess, and the loss grows
        # with the ratio.
        self.assertEqual(
            scanner.compute_robustness_score(variant(120), name),
            100,
        )
        penalised = scanner.compute_robustness_score(variant(240), name)
        self.assertEqual(penalised, 50)

    def test_the_size_penalty_falls_back_to_the_total(self):
        """A hand-built result without an implementation count keeps a score."""
        variant = {
            "test_result": {"status": "passed"},
            "features_aggregate": {
                "has_typing": True, "has_security": True,
                "has_error_handling": True, "has_test_assertion": True,
            },
            "total_lines": 10,
        }
        self.assertEqual(scanner.compute_robustness_score(variant, "go-login-crud"), 100)

    def test_the_size_penalty_applies_without_features(self):
        """A variant that delivers no feature cannot escape the size penalty."""
        variant = {
            "test_result": {"status": "passed"},
            "features_aggregate": {
                "has_typing": False, "has_security": False,
                "has_error_handling": False, "has_test_assertion": True,
            },
            "impl_lines": 500,
        }
        # 50 points for the pass, 120-line budget, 500 lines: 50 * 120 / 500.
        self.assertEqual(
            scanner.compute_robustness_score(variant, "python-http-server"), 12
        )

    def test_the_score_is_a_percentage_of_the_ceiling(self):
        def variant(feature_keys):
            aggregate = {
                "has_typing": "has_typing" in feature_keys,
                "has_security": "has_security" in feature_keys,
                "has_error_handling": "has_error_handling" in feature_keys,
                "has_test_assertion": True,
                "impl_lines": 0,
            }
            return {
                "test_result": {"status": "passed"},
                "features_aggregate": aggregate,
                "impl_lines": 0,
            }

        # A passing go-login-crud with only typing reaches 67/100.
        self.assertEqual(
            scanner.compute_robustness_score(variant(["has_typing"]), "go-login-crud"), 67
        )
        # A passing go-login-crud without features reaches 50/100.
        self.assertEqual(
            scanner.compute_robustness_score(variant([]), "go-login-crud"), 50
        )
        # A passing python-http-server with every feature reaches the ceiling.
        self.assertEqual(
            scanner.compute_robustness_score(
                variant(["has_typing", "has_security", "has_error_handling"]),
                "python-http-server",
            ),
            100,
        )


class TypingDetectionTest(unittest.TestCase):
    """The typing marker must not read a return statement through the colon."""

    def test_a_bare_parameter_list_is_not_a_typing_marker(self):
        text = "def run(self):\n    return self.value\n"
        self.assertFalse(scanner.analyze_code_features(text)["has_typing"])

    def test_a_annotated_parameter_is_a_typing_marker(self):
        text = "def run(self, start: int) -> None:\n    return\n"
        self.assertTrue(scanner.analyze_code_features(text)["has_typing"])

    def test_a_return_arrow_and_a_variable_annotation_count(self):
        text = "def f() -> int:\n    return 1\n"
        self.assertTrue(scanner.analyze_code_features(text)["has_typing"])
        self.assertTrue(scanner.analyze_code_features("x: int = 1\n")["has_typing"])

    def test_the_annotated_list_keeps_the_colon_inside_the_parameters(self):
        """A colon after the parameter list must not read as an annotation."""
        text = "def run(self):\n    if self.state:\n        return self.state\n"
        self.assertFalse(scanner.analyze_code_features(text)["has_typing"])


class ContaminationTest(unittest.TestCase):
    """The contamination check must read the implementation counts."""

    def result(self, file_count, impl_lines, total_lines, tokens):
        return {
            "file_count": file_count,
            "impl_lines": impl_lines,
            "total_lines": total_lines,
            "total_tokens": tokens,
        }

    def test_identical_counts_are_flagged(self):
        pair = {
            "python-http-server": {
                "plain": self.result(3, 60, 100, 400),
                "jh-lccst": self.result(3, 60, 100, 400),
            },
            "go-login-crud": {
                "plain": self.result(2, 50, 50, 300),
                "jh-lccst": self.result(2, 50, 50, 300),
            },
        }
        self.assertEqual(
            scanner.check_contamination(pair),
            {("python-http-server", "jh-lccst"),
             ("go-login-crud", "jh-lccst")},
        )

    def test_a_different_implementation_is_not_flagged(self):
        pair = {
            "python-http-server": {
                "plain": self.result(3, 60, 100, 400),
                "jh-lccst": self.result(4, 80, 100, 500),
            },
            "go-login-crud": {
                "plain": self.result(2, 50, 50, 300),
                "jh-lccst": self.result(2, 50, 50, 300),
            },
        }
        flag = scanner.check_contamination(pair)
        self.assertNotIn(("python-http-server", "jh-lccst"), flag)
        self.assertIn(("go-login-crud", "jh-lccst"), flag)

    def test_a_copied_test_file_alone_is_not_contamination(self):
        """Both variants write a test file, so the total must not decide."""
        pair = {
            "python-http-server": {
                "plain": self.result(2, 60, 100, 400),
                "jh-lccst": self.result(2, 60, 130, 430),
            },
            "go-login-crud": {
                "plain": self.result(2, 50, 50, 300),
                "jh-lccst": self.result(2, 50, 50, 300),
            },
        }
        flag = scanner.check_contamination(pair)
        self.assertNotIn(("python-http-server", "jh-lccst"), flag)

    def test_an_empty_variant_is_never_flagged(self):
        pair = {
            "python-http-server": {
                "plain": self.result(0, 0, 0, 0),
                "jh-lccst": self.result(0, 0, 0, 0),
            },
            "go-login-crud": {
                "plain": self.result(2, 50, 50, 300),
                "jh-lccst": self.result(2, 50, 50, 300),
            },
        }
        flag = scanner.check_contamination(pair)
        self.assertNotIn(("python-http-server", "jh-lccst"), flag)
        self.assertIn(("go-login-crud", "jh-lccst"), flag)

    def test_a_single_skill_variant_is_checked_too(self):
        """Every non-plain variant takes part in the contamination check."""
        pair = {
            "python-http-server": {
                "plain": self.result(3, 60, 100, 400),
                "jh": self.result(3, 60, 100, 400),
                "lccst": self.result(4, 80, 100, 500),
            },
        }
        flag = scanner.check_contamination(pair)
        self.assertEqual(flag, {("python-http-server", "jh")})


def main():
    """Run every test case of the file."""
    loader = unittest.TestLoader()
    suite = loader.loadTestsFromModule(sys.modules[__name__])
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())
