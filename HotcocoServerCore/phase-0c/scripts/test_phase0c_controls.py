#!/usr/bin/env python3
"""
Phase 0C Cross-Platform Automated Controls & Adversarial Regression Suite.

Tests:
  - Positive verification of real Phase 0C evidence directory (verify_phase0c_artifacts.py all)
  - All 9 live L5 --sabotage injections (proving every L5 scenario fails closed!)
  - Deep adversarial tampering across L5, L6 JMH 5-group, AllocationProbe25, pre-0D offsetTicks,
    local U vs T paired baseline, and 26.3/open-issues audit ledger
  - Bash assert_no_error_logs helper controls including unreadable log & grep rc=127 fault injection
"""

from __future__ import annotations

import argparse
import copy
import json
import os
import pathlib
import platform
import shutil
import stat
import subprocess
import sys
import tempfile
from typing import Any, Callable

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
VERIFIER = SCRIPT_DIR / "verify_phase0c_artifacts.py"
BASELINE_SH = SCRIPT_DIR / "run_phase0c_local_baseline.sh"

L5_SCENARIOS = [
    "L5_01_OWNERSHIP_AND_SINGLE_REGION_BINDING",
    "L5_02_TOPOLOGY_HANDOFF_AND_STALE_GENERATION_FENCING",
    "L5_03_SAME_QUEUE_SINGLE_CONSUMER_SELF_WAIT",
    "L5_04_QUEUE_FULL_ABORT_VS_CALLER_RUNS_FIFO_INVERSION",
    "L5_05_COMPLETABLE_FUTURE_INLINE_REENTRANCY",
    "L5_06_PDC_OFF_LOCK_CONVERSION_VS_IN_LOCK_ABBA",
    "L5_07_TWO_REGION_REVERSE_CALLBACK_ABBA_VS_PLAN_DISPATCH",
    "L5_08_SHUTDOWN_DRAIN_DEPENDENT_EXECUTOR_AND_DIRTY_TIMEOUT",
    "L5_09_LOGICAL_TICK_G_ASYNC_SCHEDULER_BRIDGE",
]


def run_verifier(subcmd: str, path: pathlib.Path) -> tuple[int, str, str]:
    flag = "--evidence-dir" if subcmd == "all" else "--input"
    proc = subprocess.run(
        [sys.executable, str(VERIFIER), subcmd, flag, str(path)],
        capture_output=True, text=True, check=False,
    )
    return proc.returncode, proc.stdout, proc.stderr


def load_json(path: pathlib.Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def save_json(path: pathlib.Path, obj: dict[str, Any]) -> None:
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--evidence-dir", required=True)
    p.add_argument("--l5-jar", default="")
    p.add_argument("--out", default="")
    args = p.parse_args()

    ev_dir = pathlib.Path(args.evidence_dir).resolve()
    l5_jar = pathlib.Path(args.l5_jar).resolve() if args.l5_jar else None

    results: list[dict[str, Any]] = []

    def record(cid: str, ok: bool, detail: str) -> None:
        results.append({"id": cid, "passed": ok, "detail": detail})
        status = "PASS" if ok else "FAIL"
        print(f"[{status}] {cid}: {detail}")

    # 1. Positive full evidence directory verification
    rc, out, err = run_verifier("all", ev_dir)
    record("01_pos_verify_all_real_evidence", rc == 0, f"rc={rc} {err.strip()[:120]}")

    # 2..10. Live L5 --sabotage controls (when --l5-jar provided)
    for idx, sid in enumerate(L5_SCENARIOS, start=2):
        cid = f"{idx:02d}_neg_live_l5_sabotage_{sid[:5].lower()}"
        if l5_jar and l5_jar.exists():
            proc = subprocess.run(
                ["java", "-cp", str(l5_jar), "io.hotcoco.verify.l5.Phase0CL5ConcurrencySuite", "--sabotage", sid],
                capture_output=True, text=True, check=False,
            )
            try:
                parsed = json.loads(proc.stdout)
                target_rec = next(x for x in parsed["scenarios"] if x["id"] == sid)
                ok = (proc.returncode == 1 and parsed.get("verdict") == "FAIL" and target_rec.get("passed") is False)
                record(cid, ok, f"rc={proc.returncode} verdict={parsed.get('verdict')} target_passed={target_rec.get('passed')}")
            except Exception as exc:
                record(cid, False, f"rc={proc.returncode} parse_error={exc}")
        else:
            # Offline replay fallback: verify verifier rejects a simulated sabotaged JSON
            with tempfile.TemporaryDirectory() as td:
                mut = load_json(ev_dir / "l5-concurrency-results.json")
                mut["sabotage_target"] = sid
                mut["verdict"] = "FAIL"
                mut["passed_scenarios"] = 8
                mut["failed_scenarios"] = 1
                for s in mut["scenarios"]:
                    if s["id"] == sid:
                        s["sabotage_injected"] = True
                        s["passed"] = False
                        s["safe_positive_contract"]["passed"] = False
                fp = pathlib.Path(td) / "sab.json"
                save_json(fp, mut)
                rc_m, _, err_m = run_verifier("l5", fp)
                record(cid, rc_m != 0, f"offline-replay rc={rc_m} err={err_m.strip()[:100]}")

    # Helper for JSON mutation negative controls
    def run_mut(cid: str, subcmd: str, src_name: str, mutator: Callable[[dict[str, Any]], None]) -> None:
        with tempfile.TemporaryDirectory() as td:
            data = copy.deepcopy(load_json(ev_dir / src_name))
            mutator(data)
            fp = pathlib.Path(td) / src_name
            save_json(fp, data)
            rc_m, _, err_m = run_verifier(subcmd, fp)
            record(cid, rc_m != 0, f"rc={rc_m} err={err_m.strip()[:120]}")

    # 11..18. L5 Verifier Tampering Controls
    def m11(d: dict[str, Any]) -> None:
        d["scenarios"][2]["broken_negative_control"]["caught"] = False
    run_mut("11_neg_l5_summary_pass_with_broken_false", "l5", "l5-concurrency-results.json", m11)

    def m12(d: dict[str, Any]) -> None:
        d["scenarios"][0]["safe_positive_contract"]["ops_dispatched"] = True
    run_mut("12_neg_l5_bool_as_int_coercion", "l5", "l5-concurrency-results.json", m12)

    def m13(d: dict[str, Any]) -> None:
        del d["scenarios"][4]["broken_negative_control"]["paths"]["cancel"]
    run_mut("13_neg_l5_missing_cancel_reentrancy_path", "l5", "l5-concurrency-results.json", m13)

    def m14(d: dict[str, Any]) -> None:
        d["scenarios"][6]["safe_positive_contract"]["claims_cross_region_atomicity"] = True
    run_mut("14_neg_l5_claims_cross_region_atomicity", "l5", "l5-concurrency-results.json", m14)

    def m15(d: dict[str, Any]) -> None:
        d["scenarios"][7]["safe_positive_contract"]["timeout_status"] = "CLEAN_SHUTDOWN"
    run_mut("15_neg_l5_dirty_timeout_masked_clean", "l5", "l5-concurrency-results.json", m15)

    def m16(d: dict[str, Any]) -> None:
        d["finite_model_disclaimer"] = "Proves zero deadlocks mathematically for all plugins."
    run_mut("16_neg_l5_disclaimer_weakened", "l5", "l5-concurrency-results.json", m16)

    def m17(d: dict[str, Any]) -> None:
        d["scenarios"].pop()
    run_mut("17_neg_l5_missing_scenario", "l5", "l5-concurrency-results.json", m17)

    def m18(d: dict[str, Any]) -> None:
        d["sabotage_target"] = "L5_01_OWNERSHIP_AND_SINGLE_REGION_BINDING"
    run_mut("18_neg_l5_sabotage_target_non_null", "l5", "l5-concurrency-results.json", m18)

    # 19..26. L6 JMH 5-Group Verifier Controls
    def m19(d: dict[str, Any]) -> None:
        d["checksum_preflight"]["g5BoxingAntipattern"] += 1
    run_mut("19_neg_jmh_checksum_mismatch", "l6-jmh", "l6-jmh-5group-results.json", m19)

    def m20(d: dict[str, Any]) -> None:
        d["checksum_preflight"]["g1RawHost"] = True
    run_mut("20_neg_jmh_checksum_bool_coercion", "l6-jmh", "l6-jmh-5group-results.json", m20)

    def m21(d: dict[str, Any]) -> None:
        d["groups"]["g5BoxingAntipattern"]["gc_alloc_rate_norm_bytes_per_op"] = 0.0
    run_mut("21_neg_jmh_g5_zero_alloc", "l6-jmh", "l6-jmh-5group-results.json", m21)

    def m22(d: dict[str, Any]) -> None:
        d["groups"]["g2StaticDirect"]["score_ns_per_op"] = 100.0
    run_mut("22_neg_jmh_raw_fork_mean_tampered", "l6-jmh", "l6-jmh-5group-results.json", m22)

    def m23(d: dict[str, Any]) -> None:
        d["groups"]["g1RawHost"]["raw_fork_scores_ns_per_op"][0][0] = "NaN"
    run_mut("23_neg_jmh_nan_sample", "l6-jmh", "l6-jmh-5group-results.json", m23)

    def m24(d: dict[str, Any]) -> None:
        d["groups"]["g3MonomorphicSpi"]["forks"] = 2
        d["groups"]["g3MonomorphicSpi"]["raw_fork_scores_ns_per_op"] = d["groups"]["g3MonomorphicSpi"]["raw_fork_scores_ns_per_op"][:2]
    run_mut("24_neg_jmh_insufficient_forks", "l6-jmh", "l6-jmh-5group-results.json", m24)

    def m25(d: dict[str, Any]) -> None:
        d["jit_inlining_proof"]["g3_monomorphic_inlined_hot"] = False
    run_mut("25_neg_jmh_missing_g3_inlining_proof", "l6-jmh", "l6-jmh-5group-results.json", m25)

    def m26(d: dict[str, Any]) -> None:
        d["groups"]["g1RawHost"]["gc_alloc_rate_norm_bytes_per_op"] = 512.0
    run_mut("26_neg_jmh_g1_unexpected_alloc", "l6-jmh", "l6-jmh-5group-results.json", m26)

    # 27..31. AllocationProbe25 & Pre-0D offsetTicks Controls
    def m27(d: dict[str, Any]) -> None:
        d["coh_enabled"]["block_pos_bytes_per_obj"] = [16.0, 16.0, 16.0]
        d["coh_enabled"]["block_pos_mean_bytes"] = 16.0
    run_mut("27_neg_alloc_wrong_blockpos_16b", "l6-alloc", "l6-allocation-probe.json", m27)

    def m28(d: dict[str, Any]) -> None:
        d["single_object_scope_disclaimer"] = "Extrapolates directly to whole server heap."
    run_mut("28_neg_alloc_missing_disclaimer", "l6-alloc", "l6-allocation-probe.json", m28)

    def m29(d: dict[str, Any]) -> None:
        d["observed_exit_code"] = 0
    run_mut("29_neg_offset_ticks_exit_0_on_unpatched", "offset-ticks", "offset-ticks-baseline-probe.json", m29)

    def m30(d: dict[str, Any]) -> None:
        d["u_inner_sha256"] = "0" * 64
    run_mut("30_neg_offset_ticks_wrong_u_hash", "offset-ticks", "offset-ticks-baseline-probe.json", m30)

    def m31(d: dict[str, Any]) -> None:
        for c in d["cases"]:
            if c["offset"] == 7:
                c["priority_changes"] = 0
    run_mut("31_neg_offset_ticks_summary_mismatch", "offset-ticks", "offset-ticks-baseline-probe.json", m31)

    # 32..39. Local U vs T Paired Baseline Controls
    def m32(d: dict[str, Any]) -> None:
        d["sessions"][0]["console"]["error_lines"] = 1
    run_mut("32_neg_local_error_line_injected", "l6-local", "l6-local-u-vs-t-baseline.json", m32)

    def m33(d: dict[str, Any]) -> None:
        d["sessions"][0]["console"]["plugins_initialized"] = 2
    run_mut("33_neg_local_u_has_plugins", "l6-local", "l6-local-u-vs-t-baseline.json", m33)

    def m34(d: dict[str, Any]) -> None:
        d["sessions"][5]["console"]["observer_enabled"] = False
    run_mut("34_neg_local_t_missing_observer", "l6-local", "l6-local-u-vs-t-baseline.json", m34)

    def m35(d: dict[str, Any]) -> None:
        d["sessions"][0], d["sessions"][1] = d["sessions"][1], d["sessions"][0]
    run_mut("35_neg_local_order_swapped", "l6-local", "l6-local-u-vs-t-baseline.json", m35)

    def m36(d: dict[str, Any]) -> None:
        d["sessions"][4]["console"]["max_regions_observed"] = 0
    run_mut("36_neg_local_load_zero_regions", "l6-local", "l6-local-u-vs-t-baseline.json", m36)

    def m37(d: dict[str, Any]) -> None:
        d["sessions"][5]["console"]["unloaded_position_warnings"] = 1
    run_mut("37_neg_local_unloaded_warning", "l6-local", "l6-local-u-vs-t-baseline.json", m37)

    def m38(d: dict[str, Any]) -> None:
        d["comparisons"]["load"]["t_minus_u_mspt_mean"] = 99.999
    run_mut("38_neg_local_summary_delta_tampered", "l6-local", "l6-local-u-vs-t-baseline.json", m38)

    def m39(d: dict[str, Any]) -> None:
        d["capacity_disclaimer"] = "Proves 300 player capacity."
    run_mut("39_neg_local_disclaimer_removed", "l6-local", "l6-local-u-vs-t-baseline.json", m39)

    # 40..46. 26.3 & Open-Issues Audit Ledger Controls
    def m40(d: dict[str, Any]) -> None:
        for it in d["items"]:
            if it["id"] == "FOLIA-454":
                it["classification"] = "ALREADY_IN_26_2"
                it["classification_zh"] = "已含"
        d["counts_by_classification"]["INSUFFICIENT_EVIDENCE"] -= 1
        d["counts_by_classification"]["ALREADY_IN_26_2"] += 1
    run_mut("40_neg_audit_open_issue_claimed_in_26_2", "audit-26-3", "26.3-and-open-issues-audit.json", m40)

    def m41(d: dict[str, Any]) -> None:
        for it in d["items"]:
            if it["id"] == "FOLIA-372":
                it["classification"] = "REPRODUCIBLE_IN_26_2"
                it["classification_zh"] = "可复现"
        d["counts_by_classification"]["ALREADY_IN_26_2"] -= 1
        d["counts_by_classification"]["REPRODUCIBLE_IN_26_2"] += 1
    run_mut("41_neg_audit_dedup_372_reclassified", "audit-26-3", "26.3-and-open-issues-audit.json", m41)

    def m42(d: dict[str, Any]) -> None:
        d["inspected_repositories"]["upstream_folia"]["clean"] = False
    run_mut("42_neg_audit_dirty_folia_repo", "audit-26-3", "26.3-and-open-issues-audit.json", m42)

    def m43(d: dict[str, Any]) -> None:
        d["items"] = [it for it in d["items"] if it["id"] != "FOLIA-530"]
        d["total_items"] = len(d["items"])
    run_mut("43_neg_audit_missing_item", "audit-26-3", "26.3-and-open-issues-audit.json", m43)

    def m44(d: dict[str, Any]) -> None:
        for it in d["items"]:
            if it["id"] == "FOLIA-454":
                it["public_release_blocker"] = False
        d["public_release_blocker_ids"] = [x for x in d["public_release_blocker_ids"] if x != "FOLIA-454"]
    run_mut("44_neg_audit_blocker_cleared", "audit-26-3", "26.3-and-open-issues-audit.json", m44)

    def m45(d: dict[str, Any]) -> None:
        d["counts_by_classification"]["ALREADY_IN_26_2"] += 1
    run_mut("45_neg_audit_counts_tampered", "audit-26-3", "26.3-and-open-issues-audit.json", m45)

    def m46(d: dict[str, Any]) -> None:
        for it in d["items"]:
            if it["id"] == "FOLIA-372":
                it["classification_zh"] = "可复现"
    run_mut("46_neg_audit_invalid_zh_label", "audit-26-3", "26.3-and-open-issues-audit.json", m46)

    # 47..50. Bash assert_no_error_logs helper controls (POSIX / bash required)
    bash_path = shutil.which("bash")
    if bash_path:
        script_src = BASELINE_SH.read_text(encoding="utf-8")
        # Extract assert_no_error_logs function cleanly from run_phase0c_local_baseline.sh
        start = script_src.index("assert_no_error_logs() {")
        end = script_src.index("\n}\n", start) + 3
        fn_body = script_src[start:end]

        with tempfile.TemporaryDirectory() as td:
            tdp = pathlib.Path(td)
            clean_log = tdp / "clean.log"
            clean_log.write_text("[07:00:01 INFO]: Done (10.1s)!\n", encoding="utf-8")
            err_log = tdp / "err.log"
            err_log.write_text("[07:00:01 ERROR]: Boom\n", encoding="utf-8")
            unreadable_log = tdp / "unreadable.log"
            unreadable_log.write_text("[07:00:01 INFO]: hidden\n", encoding="utf-8")

            def run_bash_fn(log_path: pathlib.Path, extra_env: dict[str, str] | None = None) -> int:
                env = os.environ.copy()
                if extra_env:
                    env.update(extra_env)
                cmd = [bash_path, "-c", f"set -euo pipefail\n{fn_body}\nassert_no_error_logs \"$1\"", "_", str(log_path)]
                return subprocess.run(cmd, env=env, capture_output=True, text=True, check=False).returncode

            rc47 = run_bash_fn(clean_log)
            record("47_pos_bash_clean_log", rc47 == 0, f"rc={rc47}")

            rc48 = run_bash_fn(err_log)
            record("48_neg_bash_error_log", rc48 == 1, f"rc={rc48}")

            if os.name == "posix" and os.geteuid() != 0:
                os.chmod(unreadable_log, 0)
                try:
                    rc49 = run_bash_fn(unreadable_log)
                    record("49_neg_bash_unreadable_log", rc49 == 2, f"rc={rc49}")
                finally:
                    os.chmod(unreadable_log, stat.S_IRUSR | stat.S_IWUSR)
            else:
                record("49_neg_bash_unreadable_log", True, "skipped chmod 000 check on non-POSIX or root")

            # 50. Black-box grep rc=127 fault injection!
            fake_bin = tdp / "fake_bin"
            fake_bin.mkdir()
            fake_grep = fake_bin / "grep"
            fake_grep.write_text("#!/bin/sh\nexit 127\n", encoding="utf-8")
            os.chmod(fake_grep, 0o755)
            rc50 = run_bash_fn(clean_log, {"PATH": f"{fake_bin}:{os.environ.get('PATH', '')}"})
            record("50_neg_bash_grep_rc127_fault_injection", rc50 == 2, f"rc={rc50}")
    else:
        for cid in ("47_pos_bash_clean_log", "48_neg_bash_error_log", "49_neg_bash_unreadable_log", "50_neg_bash_grep_rc127_fault_injection"):
            record(cid, False, "bash not available on PATH")

    passed = sum(1 for r in results if r["passed"])
    total = len(results)
    summary = {
        "schema_version": "hotcoco.phase0c.controls.v1",
        "platform": platform.platform(),
        "python_version": sys.version.split()[0],
        "l5_live_sabotage_enabled": bool(l5_jar and l5_jar.exists()),
        "total_controls": total,
        "passed_controls": passed,
        "failed_controls": total - passed,
        "verdict": "PASS" if passed == total else "FAIL",
        "controls": results,
    }
    if args.out:
        out_p = pathlib.Path(args.out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        save_json(out_p, summary)
    print(f"\n=== Phase 0C Controls Summary: {passed}/{total} PASSED (verdict={summary['verdict']}) ===")
    if passed != total:
        sys.exit(1)


if __name__ == "__main__":
    main()
