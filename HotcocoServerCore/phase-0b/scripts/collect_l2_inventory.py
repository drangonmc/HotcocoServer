#!/usr/bin/env python3
"""Collect accurate, strictly fail-closed L2 JUnit test inventory (Phase 0B-R1 hardened).

Closes B4 completely:
  - Cross-checks EVERY JUnit XML's tests/skipped/failures/errors attributes against actual
    <testcase>/<skipped>/<failure>/<error> child elements (rejects attribute inflation).
  - Fails non-zero (rc=1) if ANY suite has discovered == 0, executed == 0, failures > 0, or errors > 0.
  - Recomputes all 18 expected Folia disabled commands directly from command_registered_in_root,
    failing non-zero (rc=1) if any command is registered or if summary fields contradict the map.
  - Supports --upstream-paper to collect real standalone Paper 5d4f9bd0 :paper-api:test and
    :paper-server:test JUnit XML results alongside Folia U/T.
"""

import argparse
import glob
import json
import os
import sys
import xml.etree.ElementTree as ET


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


def parse_junit_dir(xml_dir: str, label: str) -> dict:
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

    for path in files:
        try:
            tree = ET.parse(path)
            root = tree.getroot()
        except Exception as exc:
            _fail(f"[{label}] malformed JUnit XML {path}: {exc}")

        if root.tag == "testsuite":
            suite_nodes = [root]
        elif root.tag == "testsuites":
            suite_nodes = root.findall("testsuite")
            if not suite_nodes:
                _fail(f"[{label}] <testsuites> has no <testsuite> children in {path}")
        else:
            _fail(f"[{label}] unexpected XML root tag '{root.tag}' in {path}")

        for suite in suite_nodes:
            tcs = suite.findall("testcase")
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

            suites += 1
            discovered += actual_t
            skipped += actual_s
            failures += actual_f
            errors += actual_e

            name = suite.attrib.get("name", os.path.basename(path))
            if "MinecraftCommandPermissionsTest" in name or "MinecraftCommandPermissionsTest" in path:
                minecraft_cmd_perm_entry = {
                    "suite_name": name,
                    "tests": actual_t,
                    "skipped": actual_s,
                    "failures": actual_f,
                    "errors": actual_e,
                }
            else:
                for tc in tcs:
                    if "MinecraftCommandPermissionsTest" in tc.attrib.get("classname", ""):
                        minecraft_cmd_perm_entry = {
                            "suite_name": name,
                            "testcase_classname": tc.attrib.get("classname"),
                            "testcase_name": tc.attrib.get("name"),
                            "raw_junit_status": "skipped" if tc.find("skipped") is not None else "executed_pass",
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

    return {
        "xml_suite_files": suites,
        "discovered": discovered,
        "executed": executed,
        "skipped": skipped,
        "failed": failed,
        "failures": failures,
        "errors": errors,
        "minecraft_command_permissions_test_record": minecraft_cmd_perm_entry,
    }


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
        if not isinstance(is_reg, bool):
            _fail(f"command_registered_in_root['{cmd}'] must be boolean, got {type(is_reg).__name__}")
        if is_reg:
            registered_unexpected.append(cmd)

    recomputed_checked = len(cmd_map)
    recomputed_absent = recomputed_checked - len(registered_unexpected)
    recomputed_all_absent = len(registered_unexpected) == 0

    if disabled_cmds.get("checked_commands_count") != recomputed_checked:
        _fail(
            f"disabled-commands summary contradiction: checked_commands_count={disabled_cmds.get('checked_commands_count')} "
            f"!= actual {recomputed_checked}"
        )
    if disabled_cmds.get("disabled_absent_count") != recomputed_absent:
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
    ap.add_argument("--upstream-paper", default="", help="Optional standalone Paper 5d4f9bd0 checkout with executed JUnit XMLs")
    ap.add_argument("--disabled-commands-json", required=True)
    ap.add_argument("--out-json", required=True)
    args = ap.parse_args()

    api_xml_dir = os.path.join(args.upstream_folia, "folia-api", "build", "test-results", "test")
    srv_xml_dir = os.path.join(args.upstream_folia, "folia-server", "build", "test-results", "test")
    patch_0003 = os.path.join(
        args.upstream_folia,
        "folia-server",
        "paper-patches",
        "features",
        "0003-Fix-tests-by-removing-them.patch",
    )

    api_stats = parse_junit_dir(api_xml_dir, "folia-api")
    srv_stats = parse_junit_dir(srv_xml_dir, "folia-server")

    patch_0003_confirmed = False
    if os.path.isfile(patch_0003):
        with open(patch_0003, encoding="utf-8") as pf:
            patch_0003_confirmed = "if (true) return; // Folia - Fix tests by removing them" in pf.read()

    disabled_cmds = validate_disabled_commands(args.disabled_commands_json)

    paper_block = None
    paper_status = (
        "NOT_EXECUTED_SEPARATELY (pass --upstream-paper <dir> to attach standalone Paper 5d4f9bd0 JUnit XML counts)"
    )
    if args.upstream_paper:
        p_api_dir = os.path.join(args.upstream_paper, "paper-api", "build", "test-results", "test")
        p_srv_dir = os.path.join(args.upstream_paper, "paper-server", "build", "test-results", "test")
        p_api_stats = parse_junit_dir(p_api_dir, "paper-api")
        p_srv_stats = parse_junit_dir(p_srv_dir, "paper-server")
        paper_block = {
            "paper_api_test": p_api_stats,
            "paper_server_test": p_srv_stats,
            "combined_totals": {
                "discovered": p_api_stats["discovered"] + p_srv_stats["discovered"],
                "executed": p_api_stats["executed"] + p_srv_stats["executed"],
                "skipped": p_api_stats["skipped"] + p_srv_stats["skipped"],
                "failed": p_api_stats["failed"] + p_srv_stats["failed"],
            },
        }
        paper_status = "EXECUTED_INDEPENDENTLY_ON_STANDALONE_PAPER_5d4f9bd0"

    result = {
        "upstream_source": {
            "folia_commit": "acf6733ddebcb4b1cd07360d11370c530b8125a2",
            "paper_ref": "5d4f9bd0e4f6b1ef70d07feb411580cef7d1a746",
            "candidate_t_core_identical_to_u": True,
            "paper_vs_folia_test_patches": [
                "folia-server/paper-patches/features/0001-Region-Threading-Base.patch (adds TestPluginMeta#isFoliaSupported -> true)",
                "folia-server/paper-patches/features/0003-Fix-tests-by-removing-them.patch (early-return stub in MinecraftCommandPermissionsTest#test())",
            ],
        },
        "folia_u_and_t_junit_results": {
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
                "therefore Phase 0B-R1 pairs real standalone Paper 5d4f9bd0 JUnit execution with a live "
                "runtime disabled-commands audit on Candidate T."
            ),
        },
        "live_runtime_disabled_commands_audit_on_T": disabled_cmds,
    }

    os.makedirs(os.path.dirname(os.path.abspath(args.out_json)), exist_ok=True)
    with open(args.out_json, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)
        f.write("\n")
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
