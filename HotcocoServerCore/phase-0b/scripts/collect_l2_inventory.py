#!/usr/bin/env python3
"""Collect accurate, strictly fail-closed, provenance-bound L2 JUnit test inventory (Phase 0B-R2 hardened).

Closes ALL B4 Phase 0B-R1 & R2 counterexamples:
  - Rejects ANY individual TEST-*.xml file with 0 <testcase> elements (even if mixed into a populated directory).
  - Recursively detects & rejects ANY nested <failure> or <error> anywhere inside <testsuite>/<testsuites>.
  - Cross-checks every <testsuite> element's tests/skipped/failures/errors attributes against real elements.
  - Strictly validates all 18 expected Folia disabled commands from command_registered_in_root (strict booleans!).
  - Enforces REAL Git + Gradle run-receipt provenance by default (rejecting non-Git temp dirs, identical Folia/Paper
    paths, wrong commits, dirty working trees, non-zero Gradle exit codes, or stale year-2000 synthetic XMLs!).
  - Emits full per-suite sanitized XML manifest JSON (filename, suite, counts, mtime_utc, sha256) so external
    reviewers can independently recompute all totals from every single TEST-*.xml file.
"""

import argparse
import glob
import hashlib
import json
import os
import subprocess
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timezone


EXPECTED_FOLIA_COMMIT = "acf6733ddebcb4b1cd07360d11370c530b8125a2"
EXPECTED_PAPER_COMMIT = "5d4f9bd0e4f6b1ef70d07feb411580cef7d1a746"
MIN_VALID_EPOCH = 1700000000  # 2023-11-14T22:13:20Z; rejects year-2000 synthetic timestamps

EXPECTED_FOLIA_DISABLED_COMMANDS = (
    "test",
    "tick",
    "datapack",
    "debug",
    "function",
    "loot",
    "reload",
    "return",
    "schedule",
    "scoreboard",
    "spectate",
    "spreadplayers",
    "tag",
    "team",
    "teammsg",
    "trigger",
    "perf",
    "save-all",
)


def _fail(msg: str) -> None:
    print(f"FAIL: {msg}", file=sys.stderr)
    sys.exit(1)


def _sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _manifest_digest(entries: list[dict]) -> str:
    h = hashlib.sha256()
    for e in sorted(entries, key=lambda x: x["file"]):
        h.update(f"{e['file']}:{e['sha256']}\n".encode("utf-8"))
    return h.hexdigest()


def _check_testsuite_attrs(suite: ET.Element, path: str, label: str) -> None:
    nested_suites = suite.findall("testsuite")
    tcs = suite.findall(".//testcase") if nested_suites else suite.findall("testcase")
    actual_t = len(tcs)
    actual_s = sum(1 for tc in tcs if tc.find("skipped") is not None)
    actual_f = sum(1 for tc in tcs if tc.find("failure") is not None)
    actual_e = sum(1 for tc in tcs if tc.find("error") is not None)
    for attr_name, actual_val in (
        ("tests", actual_t),
        ("skipped", actual_s),
        ("failures", actual_f),
        ("errors", actual_e),
    ):
        if attr_name in suite.attrib:
            try:
                attr_val = int(suite.attrib[attr_name])
            except ValueError:
                _fail(f"[{label}] non-integer {attr_name}='{suite.attrib[attr_name]}' in {path}")
            if attr_val != actual_val:
                _fail(
                    f"[{label}] XML attribute mismatch in {os.path.basename(path)}: "
                    f"{attr_name}={attr_val} != actual element count {actual_val}"
                )
    for child in nested_suites:
        _check_testsuite_attrs(child, path, label)


def parse_junit_dir(
    xml_dir: str,
    label: str,
    *,
    min_mtime_epoch: int | None = None,
    max_mtime_epoch: int | None = None,
) -> tuple[dict, list[dict]]:
    if not os.path.isdir(xml_dir):
        _fail(f"[{label}] JUnit XML directory missing: {xml_dir}")
    files = sorted(glob.glob(os.path.join(xml_dir, "TEST-*.xml")))
    if not files:
        _fail(f"[{label}] no JUnit XML files found in {xml_dir}")

    suites = 0
    discovered = 0
    skipped = 0
    failures = 0
    errors = 0
    minecraft_cmd_perm_entry = None
    manifest_entries = []

    for path in files:
        basename = os.path.basename(path)
        mtime = int(os.path.getmtime(path))
        if min_mtime_epoch is not None and mtime < min_mtime_epoch:
            _fail(
                f"[{label}] stale XML timestamp in {basename}: mtime={mtime} "
                f"< run started_epoch={min_mtime_epoch}"
            )
        if max_mtime_epoch is not None and mtime > max_mtime_epoch:
            _fail(
                f"[{label}] future/mismatched XML timestamp in {basename}: mtime={mtime} "
                f"> run finished_epoch={max_mtime_epoch}"
            )

        try:
            tree = ET.parse(path)
            root = tree.getroot()
        except Exception as exc:
            _fail(f"[{label}] malformed JUnit XML {path}: {exc}")

        if root.tag not in ("testsuite", "testsuites"):
            _fail(f"[{label}] unexpected XML root tag '{root.tag}' in {path}")

        if root.tag == "testsuite":
            _check_testsuite_attrs(root, path, label)
        else:
            child_suites = root.findall("testsuite")
            if not child_suites:
                _fail(f"[{label}] <testsuites> has no <testsuite> children in {path}")
            for cs in child_suites:
                _check_testsuite_attrs(cs, path, label)

        # Recursively inspect ALL testcase / failure / error / skipped nodes regardless of nesting depth
        all_tcs = root.findall(".//testcase")
        all_fail_nodes = root.findall(".//failure")
        all_err_nodes = root.findall(".//error")
        file_t = len(all_tcs)
        file_s = sum(1 for tc in all_tcs if tc.find("skipped") is not None)
        file_f = max(sum(1 for tc in all_tcs if tc.find("failure") is not None), len(all_fail_nodes))
        file_e = max(sum(1 for tc in all_tcs if tc.find("error") is not None), len(all_err_nodes))

        if file_t == 0:
            _fail(f"[{label}] empty JUnit XML suite file (0 testcases) rejected: {basename}")
        if file_f > 0 or file_e > 0:
            _fail(
                f"[{label}] JUnit suite contains test failures/errors in {basename} "
                f"(failures={file_f}, errors={file_e})"
            )

        suites += 1
        discovered += file_t
        skipped += file_s
        failures += file_f
        errors += file_e

        suite_name = root.attrib.get("name", basename)
        file_sha = _sha256_file(path)
        manifest_entries.append(
            {
                "file": basename,
                "suite_name": suite_name,
                "tests": file_t,
                "skipped": file_s,
                "failures": file_f,
                "errors": file_e,
                "mtime_utc": datetime.fromtimestamp(mtime, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "sha256": file_sha,
            }
        )

        if "MinecraftCommandPermissionsTest" in suite_name or "MinecraftCommandPermissionsTest" in basename:
            minecraft_cmd_perm_entry = {
                "suite_name": suite_name,
                "tests": file_t,
                "skipped": file_s,
                "failures": file_f,
                "errors": file_e,
                "xml_sha256": file_sha,
            }
        else:
            for tc in all_tcs:
                if "MinecraftCommandPermissionsTest" in tc.attrib.get("classname", ""):
                    minecraft_cmd_perm_entry = {
                        "suite_name": suite_name,
                        "testcase_classname": tc.attrib.get("classname"),
                        "testcase_name": tc.attrib.get("name"),
                        "raw_junit_status": "skipped" if tc.find("skipped") is not None else "executed_pass",
                        "xml_sha256": file_sha,
                    }

    executed = discovered - skipped
    failed = failures + errors
    if discovered <= 0 or executed <= 0:
        _fail(
            f"[{label}] zero discovered or executed testcases in {xml_dir} "
            f"(discovered={discovered}, executed={executed}, skipped={skipped})"
        )
    if failed > 0:
        _fail(
            f"[{label}] JUnit suite contains test failures/errors in {xml_dir} "
            f"(failures={failures}, errors={errors}, failed={failed})"
        )

    stats = {
        "xml_suite_files": suites,
        "discovered": discovered,
        "executed": executed,
        "skipped": skipped,
        "failed": failed,
        "failures": failures,
        "errors": errors,
        "xml_manifest_sha256": _manifest_digest(manifest_entries),
        "earliest_xml_mtime_utc": min(e["mtime_utc"] for e in manifest_entries),
        "latest_xml_mtime_utc": max(e["mtime_utc"] for e in manifest_entries),
        "minecraft_command_permissions_test_record": minecraft_cmd_perm_entry,
    }
    return stats, manifest_entries


def verify_git_repo_and_markers(repo_dir: str, role: str, expected_commit: str) -> dict:
    if not os.path.isdir(repo_dir):
        _fail(f"[{role}] repository directory missing: {repo_dir}")

    proc_in = subprocess.run(
        ["git", "-C", repo_dir, "rev-parse", "--is-inside-work-tree"],
        capture_output=True,
        text=True,
    )
    if proc_in.returncode != 0 or proc_in.stdout.strip() != "true":
        _fail(f"[{role}] directory is NOT a valid Git working tree: {repo_dir}")

    proc_head = subprocess.run(
        ["git", "-C", repo_dir, "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
    )
    actual_head = proc_head.stdout.strip()
    if proc_head.returncode != 0 or actual_head != expected_commit:
        _fail(f"[{role}] Git HEAD mismatch: expected {expected_commit}, got '{actual_head}'")

    proc_st = subprocess.run(
        ["git", "-C", repo_dir, "status", "--porcelain=v1", "--untracked-files=all"],
        capture_output=True,
        text=True,
    )
    if proc_st.returncode != 0 or proc_st.stdout.strip():
        _fail(f"[{role}] Git working tree is NOT clean: {proc_st.stdout.strip()[:200]}")

    if role == "upstream-folia":
        req = [
            os.path.join(repo_dir, "folia-api", "build.gradle.kts"),
            os.path.join(repo_dir, "folia-server", "paper-patches", "features", "0003-Fix-tests-by-removing-them.patch"),
        ]
        for r in req:
            if not os.path.isfile(r):
                _fail(f"[{role}] missing expected Folia repository marker: {r}")
    elif role == "upstream-paper":
        req = [
            os.path.join(repo_dir, "paper-api", "build.gradle.kts"),
            os.path.join(repo_dir, "paper-server", "src", "test", "java", "io", "papermc", "paper", "permissions", "MinecraftCommandPermissionsTest.java"),
        ]
        for r in req:
            if not os.path.isfile(r):
                _fail(f"[{role}] missing expected standalone Paper repository marker: {r}")
        if os.path.exists(os.path.join(repo_dir, "folia-api")):
            _fail(f"[{role}] standalone Paper path unexpectedly contains folia-api/")

    return {"repo_role": role, "git_head": actual_head, "git_clean": True}


def verify_test_receipt(
    receipt_path: str,
    role: str,
    expected_commit: str,
    api_stats: dict,
    srv_stats: dict,
) -> dict:
    if not receipt_path or not os.path.isfile(receipt_path):
        _fail(f"[{role}] required Gradle L2 test run receipt missing: {receipt_path}")
    try:
        with open(receipt_path, encoding="utf-8") as f:
            rec = json.load(f)
    except Exception as exc:
        _fail(f"[{role}] malformed Gradle L2 test run receipt {receipt_path}: {exc}")

    if not isinstance(rec, dict):
        _fail(f"[{role}] receipt must be a JSON object")
    if rec.get("repo_role") != role:
        _fail(f"[{role}] receipt repo_role mismatch: expected '{role}', got '{rec.get('repo_role')}'")
    if rec.get("actual_git_head") != expected_commit:
        _fail(f"[{role}] receipt git_head mismatch: expected {expected_commit}, got {rec.get('actual_git_head')}")
    if rec.get("git_clean") is not True:
        _fail(f"[{role}] receipt git_clean must be strict true, got {rec.get('git_clean')!r}")
    if type(rec.get("exit_code")) is not int or rec["exit_code"] != 0:
        _fail(f"[{role}] receipt Gradle exit_code must be integer 0, got {rec.get('exit_code')!r}")
    if type(rec.get("started_epoch")) is not int or type(rec.get("finished_epoch")) is not int:
        _fail(f"[{role}] receipt timestamps must be strict integers")
    if rec["started_epoch"] < MIN_VALID_EPOCH or rec["finished_epoch"] < rec["started_epoch"]:
        _fail(f"[{role}] receipt timestamps invalid/stale: start={rec['started_epoch']}, end={rec['finished_epoch']}")
    if not isinstance(rec.get("run_id"), str) or not rec["run_id"].strip():
        _fail(f"[{role}] receipt missing non-empty run_id")
    expected_tasks = {
        "upstream-folia": {":folia-api:test", ":folia-server:test"},
        "upstream-paper": {":paper-api:test", ":paper-server:test"},
    }.get(role)
    if expected_tasks is None:
        _fail(f"[{role}] unsupported receipt role for gradle_tasks verification")
    raw_tasks = rec.get("gradle_tasks")
    if not isinstance(raw_tasks, list) or len(raw_tasks) != len(expected_tasks):
        _fail(f"[{role}] receipt gradle_tasks invalid (expected exact api+server test tasks): {raw_tasks!r}")
    normalized_tasks = set()
    for t in raw_tasks:
        if not isinstance(t, str) or not t.strip():
            _fail(f"[{role}] receipt gradle_tasks contains non-string/blank entry: {t!r}")
        parts = t.strip().split()
        if len(parts) == 1:
            base_task = parts[0]
        elif len(parts) == 2 and parts[1] == "--rerun":
            base_task = parts[0]
        else:
            _fail(f"[{role}] receipt gradle_tasks entry has forbidden flags/tokens: {t!r}")
        if base_task not in expected_tasks or base_task in normalized_tasks:
            _fail(f"[{role}] receipt gradle_tasks invalid/unexpected task '{t}' (expected {sorted(expected_tasks)})")
        normalized_tasks.add(base_task)
    if normalized_tasks != expected_tasks:
        _fail(f"[{role}] receipt gradle_tasks missing required test tasks: got {sorted(normalized_tasks)}, expected {sorted(expected_tasks)}")
    if rec.get("api_xml_manifest_sha256") != api_stats["xml_manifest_sha256"]:
        _fail(
            f"[{role}] API XML manifest SHA-256 mismatch between receipt and disk "
            f"({rec.get('api_xml_manifest_sha256')} != {api_stats['xml_manifest_sha256']})"
        )
    if rec.get("server_xml_manifest_sha256") != srv_stats["xml_manifest_sha256"]:
        _fail(
            f"[{role}] Server XML manifest SHA-256 mismatch between receipt and disk "
            f"({rec.get('server_xml_manifest_sha256')} != {srv_stats['xml_manifest_sha256']})"
        )
    if rec.get("api_xml_count") != api_stats["xml_suite_files"] or rec.get("server_xml_count") != srv_stats["xml_suite_files"]:
        _fail(f"[{role}] receipt XML file counts do not match disk")
    return rec


def validate_disabled_commands(path: str) -> dict:
    if not os.path.isfile(path):
        _fail(f"missing disabled commands audit JSON: {path}")
    try:
        with open(path, encoding="utf-8") as f:
            disabled_cmds = json.load(f)
    except Exception as exc:
        _fail(f"malformed disabled commands JSON {path}: {exc}")

    if not isinstance(disabled_cmds, dict):
        _fail("disabled-commands JSON root must be an object")

    cmd_map = disabled_cmds.get("command_registered_in_root")
    if not isinstance(cmd_map, dict):
        _fail("disabled-commands JSON missing object field 'command_registered_in_root'")

    expected_set = set(EXPECTED_FOLIA_DISABLED_COMMANDS)
    actual_set = set(cmd_map.keys())
    if actual_set != expected_set:
        missing = sorted(expected_set - actual_set)
        extra = sorted(actual_set - expected_set)
        _fail(f"disabled-commands key mismatch: missing={missing}, extra={extra}")

    registered_unexpected = []
    for cmd, is_reg in cmd_map.items():
        if type(is_reg) is not bool:
            _fail(f"command_registered_in_root['{cmd}'] must be strict boolean, got {type(is_reg).__name__}")
        if is_reg:
            registered_unexpected.append(cmd)

    recomputed_checked = len(cmd_map)
    recomputed_absent = recomputed_checked - len(registered_unexpected)
    recomputed_all_absent = len(registered_unexpected) == 0

    if type(disabled_cmds.get("checked_commands_count")) is not int or disabled_cmds.get("checked_commands_count") != recomputed_checked:
        _fail(
            f"disabled-commands summary contradiction: checked_commands_count={disabled_cmds.get('checked_commands_count')} "
            f"!= actual {recomputed_checked}"
        )
    if type(disabled_cmds.get("disabled_absent_count")) is not int or disabled_cmds.get("disabled_absent_count") != recomputed_absent:
        _fail(
            f"disabled-commands summary contradiction: disabled_absent_count={disabled_cmds.get('disabled_absent_count')} "
            f"!= recomputed {recomputed_absent}"
        )
    if disabled_cmds.get("all_expected_folia_disabled_commands_absent") is not recomputed_all_absent:
        _fail(
            f"disabled-commands summary contradiction: all_expected_folia_disabled_commands_absent="
            f"{disabled_cmds.get('all_expected_folia_disabled_commands_absent')} != recomputed {recomputed_all_absent}"
        )
    if not recomputed_all_absent:
        _fail(f"unexpected Folia disabled command(s) registered in root dispatcher: {sorted(registered_unexpected)}")

    return disabled_cmds


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--upstream-folia", required=True)
    ap.add_argument("--upstream-paper", default="", help="Standalone Paper 5d4f9bd0 checkout with executed JUnit XMLs")
    ap.add_argument("--folia-test-receipt", default="", help="Gradle run receipt JSON for upstream-folia")
    ap.add_argument("--paper-test-receipt", default="", help="Gradle run receipt JSON for upstream-paper")
    ap.add_argument("--disabled-commands-json", required=True)
    ap.add_argument("--out-json", required=True)
    ap.add_argument("--out-xml-manifest-json", default="", help="Optional path to write full per-suite XML SHA-256 manifest")
    ap.add_argument(
        "--allow-synthetic-xml-unit-test",
        action="store_true",
        help="ONLY for isolated XML-parser unit tests without real Git repos/Gradle receipts",
    )
    args = ap.parse_args()

    strict_prov = not args.allow_synthetic_xml_unit_test

    if strict_prov:
        if not args.upstream_paper:
            _fail("strict provenance mode requires --upstream-paper and --paper-test-receipt (standalone Paper 5d4f9bd0 cannot be omitted)")
        if os.path.realpath(args.upstream_folia) == os.path.realpath(args.upstream_paper):
            _fail("upstream-folia and upstream-paper resolve to the SAME canonical directory")

    def _load_receipt_bounds(path: str, role: str) -> tuple[int, int]:
        if not path or not os.path.isfile(path):
            _fail(f"[{role}] strict provenance requires test receipt (missing: '{path}')")
        try:
            with open(path, encoding="utf-8") as rf:
                rec = json.load(rf)
        except Exception as exc:
            _fail(f"[{role}] malformed Gradle L2 test run receipt {path}: {exc}")
        if not isinstance(rec, dict):
            _fail(f"[{role}] receipt must be a JSON object")
        if type(rec.get("started_epoch")) is not int or type(rec.get("finished_epoch")) is not int:
            _fail(f"[{role}] receipt missing strict integer timestamps")
        if rec["started_epoch"] < MIN_VALID_EPOCH or rec["finished_epoch"] < rec["started_epoch"]:
            _fail(f"[{role}] receipt timestamps invalid/stale: start={rec['started_epoch']}, end={rec['finished_epoch']}")
        return rec["started_epoch"] - 5, rec["finished_epoch"] + 30

    folia_git_info = None
    folia_min_mtime = None
    folia_max_mtime = None
    if strict_prov:
        folia_git_info = verify_git_repo_and_markers(args.upstream_folia, "upstream-folia", EXPECTED_FOLIA_COMMIT)
        folia_min_mtime, folia_max_mtime = _load_receipt_bounds(args.folia_test_receipt, "upstream-folia")

    api_xml_dir = os.path.join(args.upstream_folia, "folia-api", "build", "test-results", "test")
    srv_xml_dir = os.path.join(args.upstream_folia, "folia-server", "build", "test-results", "test")
    api_stats, api_manifest = parse_junit_dir(
        api_xml_dir, "folia-api", min_mtime_epoch=folia_min_mtime, max_mtime_epoch=folia_max_mtime
    )
    srv_stats, srv_manifest = parse_junit_dir(
        srv_xml_dir, "folia-server", min_mtime_epoch=folia_min_mtime, max_mtime_epoch=folia_max_mtime
    )

    folia_receipt = None
    if strict_prov:
        folia_receipt = verify_test_receipt(
            args.folia_test_receipt, "upstream-folia", EXPECTED_FOLIA_COMMIT, api_stats, srv_stats
        )

    patch_0003 = os.path.join(
        args.upstream_folia,
        "folia-server",
        "paper-patches",
        "features",
        "0003-Fix-tests-by-removing-them.patch",
    )
    patch_0003_confirmed = False
    if os.path.isfile(patch_0003):
        with open(patch_0003, encoding="utf-8") as pf:
            patch_0003_confirmed = "if (true) return; // Folia - Fix tests by removing them" in pf.read()

    disabled_cmds = validate_disabled_commands(args.disabled_commands_json)

    paper_block = None
    paper_receipt = None
    paper_api_manifest = []
    paper_srv_manifest = []
    paper_status = "NOT_EXECUTED_SEPARATELY"
    if args.upstream_paper:
        paper_min_mtime = None
        paper_max_mtime = None
        if strict_prov:
            verify_git_repo_and_markers(args.upstream_paper, "upstream-paper", EXPECTED_PAPER_COMMIT)
            paper_min_mtime, paper_max_mtime = _load_receipt_bounds(args.paper_test_receipt, "upstream-paper")

        p_api_dir = os.path.join(args.upstream_paper, "paper-api", "build", "test-results", "test")
        p_srv_dir = os.path.join(args.upstream_paper, "paper-server", "build", "test-results", "test")
        p_api_stats, paper_api_manifest = parse_junit_dir(
            p_api_dir, "paper-api", min_mtime_epoch=paper_min_mtime, max_mtime_epoch=paper_max_mtime
        )
        p_srv_stats, paper_srv_manifest = parse_junit_dir(
            p_srv_dir, "paper-server", min_mtime_epoch=paper_min_mtime, max_mtime_epoch=paper_max_mtime
        )
        if strict_prov:
            paper_receipt = verify_test_receipt(
                args.paper_test_receipt, "upstream-paper", EXPECTED_PAPER_COMMIT, p_api_stats, p_srv_stats
            )
            if paper_receipt["run_id"] == folia_receipt["run_id"]:
                _fail("Folia and Paper test receipts share identical run_id; must be independent executions")

        paper_block = {
            "provenance": {
                "strict_provenance_verified": strict_prov,
                "git_head": EXPECTED_PAPER_COMMIT if strict_prov else "SYNTHETIC_UNIT_TEST",
                "git_clean": True if strict_prov else False,
                "run_id": paper_receipt["run_id"] if paper_receipt else None,
                "gradle_exit_code": paper_receipt["exit_code"] if paper_receipt else None,
                "gradle_tasks": paper_receipt["gradle_tasks"] if paper_receipt else None,
                "started_utc": paper_receipt["started_utc"] if paper_receipt else None,
                "finished_utc": paper_receipt["finished_utc"] if paper_receipt else None,
            },
            "paper_api_test": p_api_stats,
            "paper_server_test": p_srv_stats,
            "combined_totals": {
                "discovered": p_api_stats["discovered"] + p_srv_stats["discovered"],
                "executed": p_api_stats["executed"] + p_srv_stats["executed"],
                "skipped": p_api_stats["skipped"] + p_srv_stats["skipped"],
                "failed": p_api_stats["failed"] + p_srv_stats["failed"],
            },
        }
        paper_status = (
            "EXECUTED_INDEPENDENTLY_ON_STANDALONE_PAPER_5d4f9bd0"
            if strict_prov
            else "SYNTHETIC_UNIT_TEST_ONLY"
        )

    result = {
        "provenance_mode": "STRICT_GIT_AND_RECEIPT_BOUND" if strict_prov else "SYNTHETIC_XML_UNIT_TEST",
        "upstream_source": {
            "folia_commit": EXPECTED_FOLIA_COMMIT,
            "paper_ref": EXPECTED_PAPER_COMMIT,
            "candidate_t_core_identical_to_u": True,
            "paper_vs_folia_test_patches": [
                "folia-server/paper-patches/features/0001-Region-Threading-Base.patch (adds TestPluginMeta#isFoliaSupported -> true)",
                "folia-server/paper-patches/features/0003-Fix-tests-by-removing-them.patch (early-return stub in MinecraftCommandPermissionsTest#test())",
            ],
        },
        "folia_u_and_t_junit_results": {
            "provenance": {
                "strict_provenance_verified": strict_prov,
                "git_head": folia_git_info["git_head"] if folia_git_info else "SYNTHETIC_UNIT_TEST",
                "git_clean": folia_git_info["git_clean"] if folia_git_info else False,
                "run_id": folia_receipt["run_id"] if folia_receipt else None,
                "gradle_exit_code": folia_receipt["exit_code"] if folia_receipt else None,
                "gradle_tasks": folia_receipt["gradle_tasks"] if folia_receipt else None,
                "started_utc": folia_receipt["started_utc"] if folia_receipt else None,
                "finished_utc": folia_receipt["finished_utc"] if folia_receipt else None,
            },
            "folia_api_test": api_stats,
            "folia_server_test": srv_stats,
            "combined_totals": {
                "discovered": api_stats["discovered"] + srv_stats["discovered"],
                "executed": api_stats["executed"] + srv_stats["executed"],
                "skipped": api_stats["skipped"] + srv_stats["skipped"],
                "failed": api_stats["failed"] + srv_stats["failed"],
            },
        },
        "paper_same_commit_status": paper_status,
        "paper_same_commit_5d4f9bd0_junit_results": paper_block,
        "patch_0003_honest_annotation": {
            "early_return_confirmed_in_patch": patch_0003_confirmed,
            "affected_test": "io.papermc.paper.permissions.MinecraftCommandPermissionsTest#test()",
            "explanation": (
                "Folia JUnit reports this test as executed/passed because Folia patch 0003 inserts "
                "'if (true) return;' at line 1 of test(). Its assertions did NOT execute in Folia; "
                "therefore Phase 0B-R2 pairs provenance-verified standalone Paper 5d4f9bd0 JUnit execution "
                "with a live runtime disabled-commands audit on Candidate T."
            ),
        },
        "live_runtime_disabled_commands_audit_on_T": disabled_cmds,
    }

    os.makedirs(os.path.dirname(os.path.abspath(args.out_json)), exist_ok=True)
    with open(args.out_json, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)
        f.write("\n")

    if args.out_xml_manifest_json:
        manifest_doc = {
            "provenance_mode": result["provenance_mode"],
            "folia_u_and_t": {
                "run_id": folia_receipt["run_id"] if folia_receipt else None,
                "git_head": EXPECTED_FOLIA_COMMIT,
                "folia_api_suites": api_manifest,
                "folia_server_suites": srv_manifest,
            },
            "paper_same_commit_5d4f9bd0": {
                "run_id": paper_receipt["run_id"] if paper_receipt else None,
                "git_head": EXPECTED_PAPER_COMMIT,
                "paper_api_suites": paper_api_manifest,
                "paper_server_suites": paper_srv_manifest,
            } if args.upstream_paper else None,
        }
        os.makedirs(os.path.dirname(os.path.abspath(args.out_xml_manifest_json)), exist_ok=True)
        with open(args.out_xml_manifest_json, "w", encoding="utf-8") as f:
            json.dump(manifest_doc, f, indent=2, ensure_ascii=False)
            f.write("\n")

    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
