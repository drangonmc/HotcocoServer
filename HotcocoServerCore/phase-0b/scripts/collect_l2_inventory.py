#!/usr/bin/env python3
"""Collect accurate L2 JUnit test inventory (discovered/executed/skipped/failed)
from real upstream-folia :folia-api:test and :folia-server:test XML reports,
and pair it with the honest patch-0003 early-return annotation and live Folia
disabled-commands runtime assertion audit.
"""

import argparse
import glob
import json
import os
import sys
import xml.etree.ElementTree as ET


def parse_junit_dir(xml_dir: str) -> dict:
    files = sorted(glob.glob(os.path.join(xml_dir, "TEST-*.xml")))
    if not files:
        raise SystemExit(f"FAIL: no JUnit XML files found in {xml_dir}")
    suites = 0
    discovered = 0
    skipped = 0
    failures = 0
    errors = 0
    minecraft_cmd_perm_entry = None

    for path in files:
        tree = ET.parse(path)
        root = tree.getroot()
        t = int(root.attrib.get("tests", "0"))
        s = int(root.attrib.get("skipped", "0"))
        f = int(root.attrib.get("failures", "0"))
        e = int(root.attrib.get("errors", "0"))
        suites += 1
        discovered += t
        skipped += s
        failures += f
        errors += e
        name = root.attrib.get("name", os.path.basename(path))
        if "MinecraftCommandPermissionsTest" in name or "MinecraftCommandPermissionsTest" in path:
            minecraft_cmd_perm_entry = {
                "suite_name": name,
                "tests": t,
                "skipped": s,
                "failures": f,
                "errors": e,
            }
        else:
            for tc in root.findall("testcase"):
                if "MinecraftCommandPermissionsTest" in tc.attrib.get("classname", ""):
                    minecraft_cmd_perm_entry = {
                        "suite_name": name,
                        "testcase_classname": tc.attrib.get("classname"),
                        "testcase_name": tc.attrib.get("name"),
                        "raw_junit_status": "skipped" if tc.find("skipped") is not None else "executed_pass",
                    }

    executed = discovered - skipped
    failed = failures + errors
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


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--upstream-folia", required=True)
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

    api_stats = parse_junit_dir(api_xml_dir)
    srv_stats = parse_junit_dir(srv_xml_dir)

    patch_0003_confirmed = False
    if os.path.isfile(patch_0003):
        txt = open(patch_0003, encoding="utf-8").read()
        patch_0003_confirmed = "if (true) return; // Folia - Fix tests by removing them" in txt

    if not os.path.isfile(args.disabled_commands_json):
        raise SystemExit(f"FAIL: missing disabled commands audit JSON: {args.disabled_commands_json}")
    with open(args.disabled_commands_json, encoding="utf-8") as f:
        disabled_cmds = json.load(f)

    if not disabled_cmds.get("all_expected_folia_disabled_commands_absent", False):
        raise SystemExit(f"FAIL: unexpected Folia command registration delta: {disabled_cmds}")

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
        "patch_0003_honest_annotation": {
            "early_return_confirmed_in_patch": patch_0003_confirmed,
            "affected_test": "io.papermc.paper.permissions.MinecraftCommandPermissionsTest#test()",
            "explanation": (
                "JUnit reports this test as executed/passed because Folia patch 0003 inserts "
                "'if (true) return;' at line 1 of test(). Its assertions did NOT actually execute; "
                "therefore Phase 0B adds an explicit live runtime disabled-commands audit on T."
            ),
        },
        "paper_same_commit_status": (
            "NOT_EXECUTED_SEPARATELY_IN_0B (Paper 5d4f9bd0 shares the exact same src/test tree inside "
            "upstream-folia minus the 2 listed Folia patches; raw JUnit execution on standalone Paper "
            "5d4f9bd0 is transparently marked UNEXECUTED rather than fabricated)."
        ),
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
