#!/usr/bin/env python3
"""
Phase 0C-R1 Cross-Platform Strict Controls & Adversarial Regression Suite (73 controls).

Strictness guarantees:
  - EVERY negative verifier control requires EXACT exit code rc==1, valid JSON stderr with
    verdict=="FAIL", AND exact diagnostic substring match in parsed["error"] (zero rc=127 false greens!).
  - Covers all 9 live L5 --sabotage JVM runs, all 21 adversarial contradictions raised in PR #4 review,
    strict bool-vs-int type checks, raw TPS/JFR recomputation, JMH hashes/ratios/inlining,
    offsetTicks labels, audit ancestry/anchors/unknown states, and cross-platform POSIX + Windows
    Git Bash helpers including unreadable log & grep rc=127 fault injection.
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
DEFAULT_VERIFIER = SCRIPT_DIR / "verify_phase0c_artifacts.py"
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


def run_verifier(verifier: pathlib.Path, subcmd: str, path: pathlib.Path) -> tuple[int, str, str]:
    flag = "--evidence-dir" if subcmd == "all" else "--input"
    proc = subprocess.run(
        [sys.executable, str(verifier), subcmd, flag, str(path)],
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
    p.add_argument("--verifier", default=os.environ.get("HOTCOCO_PHASE0C_VERIFIER", str(DEFAULT_VERIFIER)))
    p.add_argument("--out", default="")
    args = p.parse_args()

    ev_dir = pathlib.Path(args.evidence_dir).resolve()
    l5_jar = pathlib.Path(args.l5_jar).resolve() if args.l5_jar else None
    verifier = pathlib.Path(args.verifier).resolve()

    results: list[dict[str, Any]] = []

    def record(cid: str, ok: bool, detail: str) -> None:
        results.append({"id": cid, "passed": ok, "detail": detail})
        status = "PASS" if ok else "FAIL"
        print(f"[{status}] {cid}: {detail}")

    def check_strict_reject(rc_m: int, err_m: str, expected_substr: str) -> tuple[bool, str]:
        if rc_m != 1:
            return False, f"expected exact rc=1, got rc={rc_m} stderr={err_m.strip()[:120]}"
        try:
            parsed = json.loads(err_m)
        except Exception as exc:
            return False, f"rc=1 but stderr is not valid JSON ({exc}): {err_m.strip()[:120]}"
        if not isinstance(parsed, dict) or parsed.get("verdict") != "FAIL":
            return False, f"rc=1 but JSON verdict != FAIL: {parsed!r}"
        err_text = str(parsed.get("error", ""))
        if expected_substr not in err_text:
            return False, f"rc=1 FAIL but error {err_text!r} missing expected {expected_substr!r}"
        return True, f"rc=1 verdict=FAIL matched={expected_substr!r}"

    # 01. Positive full evidence directory verification
    rc, out, err = run_verifier(verifier, "all", ev_dir)
    pos_ok = False
    if rc == 0:
        try:
            pos_json = json.loads(out)
            pos_ok = pos_json.get("verdict") == "PASS" and len(pos_json.get("components", [])) == 6
        except Exception:
            pos_ok = False
    record("01_pos_verify_all_real_evidence", pos_ok, f"rc={rc} {err.strip()[:120]}")

    # 02..10. Live L5 --sabotage controls (all 9 scenarios fail with exact rc=1 & only target fails!)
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
                others_ok = all(x.get("passed") is True for x in parsed["scenarios"] if x["id"] != sid)
                ok = (
                    proc.returncode == 1
                    and parsed.get("verdict") == "FAIL"
                    and parsed.get("passed_scenarios") == 8
                    and parsed.get("failed_scenarios") == 1
                    and target_rec.get("passed") is False
                    and others_ok
                )
                record(cid, ok, f"rc={proc.returncode} verdict={parsed.get('verdict')} passed={parsed.get('passed_scenarios')}/9 target_passed={target_rec.get('passed')}")
            except Exception as exc:
                record(cid, False, f"rc={proc.returncode} parse_error={exc}")
        else:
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
                rc_m, _, err_m = run_verifier(verifier, "l5", fp)
                ok, det = check_strict_reject(rc_m, err_m, "sabotage_target must be null")
                record(cid, ok, f"offline-replay {det}")

    # Strict JSON mutation negative control helper (EXACT rc==1 + JSON verdict=="FAIL" + expected_substr!)
    def run_mut(
        cid: str, subcmd: str, src_name: str, expected_substr: str, mutator: Callable[[dict[str, Any]], None]
    ) -> None:
        with tempfile.TemporaryDirectory() as td:
            data = copy.deepcopy(load_json(ev_dir / src_name))
            mutator(data)
            fp = pathlib.Path(td) / src_name
            save_json(fp, data)
            rc_m, _, err_m = run_verifier(verifier, subcmd, fp)
            ok, det = check_strict_reject(rc_m, err_m, expected_substr)
            record(cid, ok, det)

    # 11..22. L5 Verifier Controls (12 controls incl. Astra's 4 new final-val / compensation / bool-as-int cases)
    run_mut("11_neg_l5_summary_pass_with_broken_false", "l5", "l5-concurrency-results.json",
            "broken_negative_control.caught must be true",
            lambda d: d["scenarios"][2]["broken_negative_control"].__setitem__("caught", False))

    run_mut("12_neg_l5_bool_as_int_ops_dispatched", "l5", "l5-concurrency-results.json",
            "L5_01 ops_dispatched",
            lambda d: d["scenarios"][0]["safe_positive_contract"].__setitem__("ops_dispatched", True))

    run_mut("13_neg_l5_missing_cancel_reentrancy_path", "l5", "l5-concurrency-results.json",
            "L5_05 broken path cancel missing",
            lambda d: d["scenarios"][4]["broken_negative_control"]["paths"].pop("cancel"))

    run_mut("14_neg_l5_claims_cross_region_atomicity", "l5", "l5-concurrency-results.json",
            "L5_07 claims_cross_region_atomicity",
            lambda d: d["scenarios"][6]["safe_positive_contract"].__setitem__("claims_cross_region_atomicity", True))

    run_mut("15_neg_l5_dirty_timeout_masked_clean", "l5", "l5-concurrency-results.json",
            "DIRTY_SHUTDOWN_ISOLATED",
            lambda d: d["scenarios"][7]["safe_positive_contract"].__setitem__("timeout_status", "CLEAN_SHUTDOWN"))

    run_mut("16_neg_l5_disclaimer_weakened", "l5", "l5-concurrency-results.json",
            "finite_model_disclaimer",
            lambda d: d.__setitem__("finite_model_disclaimer", "Proves zero deadlocks mathematically."))

    run_mut("17_neg_l5_missing_scenario", "l5", "l5-concurrency-results.json",
            "L5 scenarios count mismatch",
            lambda d: d["scenarios"].pop())

    run_mut("18_neg_l5_sabotage_target_non_null", "l5", "l5-concurrency-results.json",
            "sabotage_target must be null",
            lambda d: d.__setitem__("sabotage_target", "L5_01_OWNERSHIP_AND_SINGLE_REGION_BINDING"))

    run_mut("19_neg_l5_02_final_value_tampered", "l5", "l5-concurrency-results.json",
            "L5_02 final_value",
            lambda d: d["scenarios"][1]["safe_positive_contract"].__setitem__("final_value", 999))

    run_mut("20_neg_l5_02_stale_writes_false_bool_coercion", "l5", "l5-concurrency-results.json",
            "L5_02 stale_writes",
            lambda d: d["scenarios"][1]["safe_positive_contract"].__setitem__("stale_writes", False))

    run_mut("21_neg_l5_07_r1_net_balance_wrong_zero", "l5", "l5-concurrency-results.json",
            "L5_07 r1_final_net",
            lambda d: (d["scenarios"][6]["safe_positive_contract"].__setitem__("r1_final_net", 0),
                       d["scenarios"][6]["safe_positive_contract"].__setitem__("r2_final_net", 0)))

    run_mut("22_neg_l5_08_flushed_writes_true_bool_coercion", "l5", "l5-concurrency-results.json",
            "L5_08 clean_drain_flushed_writes",
            lambda d: d["scenarios"][7]["safe_positive_contract"].__setitem__("clean_drain_flushed_writes", True))

    # 23..34. L6 JMH 5-Group Verifier Controls (12 controls incl. Astra's 4 new toolchain/checksum/ratio/inlining cases)
    run_mut("23_neg_jmh_checksum_mismatch", "l6-jmh", "l6-jmh-5group-results.json",
            "JMH checksums are not equal",
            lambda d: d["checksum_preflight"].__setitem__("g5BoxingAntipattern", d["checksum_preflight"]["g5BoxingAntipattern"] + 1))

    run_mut("24_neg_jmh_checksum_bool_coercion", "l6-jmh", "l6-jmh-5group-results.json",
            "JMH checksum for g1RawHost must be strict int",
            lambda d: d["checksum_preflight"].__setitem__("g1RawHost", True))

    run_mut("25_neg_jmh_g5_zero_alloc", "l6-jmh", "l6-jmh-5group-results.json",
            "G5 negative control must allocate >= 1000 B/op",
            lambda d: d["groups"]["g5BoxingAntipattern"].__setitem__("gc_alloc_rate_norm_bytes_per_op", 0.0))

    run_mut("26_neg_jmh_raw_fork_mean_tampered", "l6-jmh", "l6-jmh-5group-results.json",
            "diverges from raw mean",
            lambda d: d["groups"]["g2StaticDirect"].__setitem__("score_ns_per_op", 100.0))

    run_mut("27_neg_jmh_nan_sample", "l6-jmh", "l6-jmh-5group-results.json",
            "non-positive or non-finite sample",
            lambda d: d["groups"]["g1RawHost"]["raw_fork_scores_ns_per_op"][0].__setitem__(0, "NaN"))

    run_mut("28_neg_jmh_insufficient_forks", "l6-jmh", "l6-jmh-5group-results.json",
            "g3MonomorphicSpi: forks",
            lambda d: (d["groups"]["g3MonomorphicSpi"].__setitem__("forks", 2),
                       d["groups"]["g3MonomorphicSpi"].__setitem__("raw_fork_scores_ns_per_op", d["groups"]["g3MonomorphicSpi"]["raw_fork_scores_ns_per_op"][:2])))

    run_mut("29_neg_jmh_missing_g3_inlining_proof", "l6-jmh", "l6-jmh-5group-results.json",
            "jit_inlining_proof.g3_monomorphic_inlined_hot",
            lambda d: d["jit_inlining_proof"].__setitem__("g3_monomorphic_inlined_hot", False))

    run_mut("30_neg_jmh_g1_unexpected_alloc", "l6-jmh", "l6-jmh-5group-results.json",
            "g1RawHost: unexpected hot-path allocation",
            lambda d: d["groups"]["g1RawHost"].__setitem__("gc_alloc_rate_norm_bytes_per_op", 512.0))

    run_mut("31_neg_jmh_toolchain_sha_tampered", "l6-jmh", "l6-jmh-5group-results.json",
            "JMH toolchain SHA-256 mismatch",
            lambda d: d["jmh_toolchain"]["artifact_sha256"].__setitem__("jmh-core-1.37.jar", "a" * 64))

    def m32(d: dict[str, Any]) -> None:
        for g in ("g1RawHost", "g2StaticDirect", "g3MonomorphicSpi", "g4MegamorphicSpi", "g5BoxingAntipattern"):
            d["checksum_preflight"][g] = 42
    run_mut("32_neg_jmh_wrong_fixed_checksum_all_42", "l6-jmh", "l6-jmh-5group-results.json",
            "expected deterministic checksum", m32)

    run_mut("33_neg_jmh_relative_ratio_tampered", "l6-jmh", "l6-jmh-5group-results.json",
            "g4_vs_g3_megamorphic_penalty_ratio mismatch",
            lambda d: d["relative_ratios_vs_g1"].__setitem__("g4_vs_g3_megamorphic_penalty_ratio", 9.999))

    run_mut("34_neg_jmh_junk_inlining_lines", "l6-jmh", "l6-jmh-5group-results.json",
            "VanillaDecayRule::computeNeighborSignal inline (hot)",
            lambda d: d["jit_inlining_proof"].__setitem__("g3_evidence_lines", ["fake line without inline proof"]))

    # 35..41. AllocationProbe25 & Pre-0D offsetTicks Controls (7 controls incl. Astra's 2 new dequeue/probe cases)
    run_mut("35_neg_alloc_wrong_blockpos_16b", "l6-alloc", "l6-allocation-probe.json",
            "coh_enabled: BlockPos mean",
            lambda d: (d["coh_enabled"].__setitem__("block_pos_bytes_per_obj", [16.0, 16.0, 16.0]),
                       d["coh_enabled"].__setitem__("block_pos_mean_bytes", 16.0)))

    run_mut("36_neg_alloc_missing_disclaimer", "l6-alloc", "l6-allocation-probe.json",
            "Allocation probe disclaimer missing",
            lambda d: d.__setitem__("single_object_scope_disclaimer", "Extrapolates directly to whole server heap."))

    run_mut("37_neg_offset_ticks_exit_0_on_unpatched", "offset-ticks", "offset-ticks-baseline-probe.json",
            "observed_exit_code must be 2",
            lambda d: d.__setitem__("observed_exit_code", 0))

    run_mut("38_neg_offset_ticks_wrong_u_hash", "offset-ticks", "offset-ticks-baseline-probe.json",
            "u_inner_sha256 mismatch",
            lambda d: d.__setitem__("u_inner_sha256", "0" * 64))

    def m39(d: dict[str, Any]) -> None:
        for c in d["cases"]:
            if c["offset"] == 7:
                c["priority_changes"] = 0
    run_mut("39_neg_offset_ticks_summary_mismatch", "offset-ticks", "offset-ticks-baseline-probe.json",
            "offset 7 priority_changes", m39)

    def m40(d: dict[str, Any]) -> None:
        for c in d["cases"]:
            if c["offset"] == 0:
                c["budget1_first_out"] = "NORMAL_FIRST_INSERTED"
    run_mut("40_neg_offset_ticks_dequeue_label_tampered", "offset-ticks", "offset-ticks-baseline-probe.json",
            "offset 0 dequeue labels mismatch", m40)

    run_mut("41_neg_offset_ticks_invalid_probe_jar_sha", "offset-ticks", "offset-ticks-baseline-probe.json",
            "l6_bench_jar_sha256 invalid",
            lambda d: d.__setitem__("l6_bench_jar_sha256", "not-a-sha256"))

    # 42..58. Local U vs T Paired Baseline Controls (17 controls incl. ALL 9 of Astra's raw TPS/JFR/T-identity cases!)
    run_mut("42_neg_local_error_line_injected", "l6-local", "l6-local-u-vs-t-baseline.json",
            "U_idle_1: error_lines",
            lambda d: d["sessions"][0]["console"].__setitem__("error_lines", 1))

    run_mut("43_neg_local_u_has_plugins", "l6-local", "l6-local-u-vs-t-baseline.json",
            "U_idle_1: U must have 0 plugins",
            lambda d: d["sessions"][0]["console"].__setitem__("plugins_initialized", 2))

    run_mut("44_neg_local_t_missing_observer", "l6-local", "l6-local-u-vs-t-baseline.json",
            "T_load_1: T observer_enabled",
            lambda d: d["sessions"][5]["console"].__setitem__("observer_enabled", False))

    def m45(d: dict[str, Any]) -> None:
        d["sessions"][0], d["sessions"][1] = d["sessions"][1], d["sessions"][0]
    run_mut("45_neg_local_order_swapped", "l6-local", "l6-local-u-vs-t-baseline.json",
            "Session ordering/identity mismatch", m45)

    def m46(d: dict[str, Any]) -> None:
        d["sessions"][4]["console"]["max_regions_observed"] = 0
        for rep in d["sessions"][4]["console"]["tps_reports"]:
            rep["total_regions"] = 0
    run_mut("46_neg_local_load_zero_regions", "l6-local", "l6-local-u-vs-t-baseline.json",
            "load workload must observe >= 1 active Folia region", m46)

    run_mut("47_neg_local_unloaded_warning", "l6-local", "l6-local-u-vs-t-baseline.json",
            "T_load_1: unloaded_position_warnings",
            lambda d: d["sessions"][5]["console"].__setitem__("unloaded_position_warnings", 1))

    run_mut("48_neg_local_summary_delta_tampered", "l6-local", "l6-local-u-vs-t-baseline.json",
            "comparisons.load.t_minus_u_mspt_mean mismatch",
            lambda d: d["comparisons"]["load"].__setitem__("t_minus_u_mspt_mean", 99.999))

    run_mut("49_neg_local_disclaimer_removed", "l6-local", "l6-local-u-vs-t-baseline.json",
            "capacity_disclaimer missing or weakened",
            lambda d: d.__setitem__("capacity_disclaimer", "Proves 300 player capacity."))

    # Astra's exact headline case: change T_load_1 raw tps_reports[0].regions_sampled[0].mspt = 800 while keeping summary!
    run_mut("50_neg_local_raw_tps_mspt_800_tampered", "l6-local", "l6-local-u-vs-t-baseline.json",
            "T_load_1: steady_state_mspt_samples diverges from raw tps_reports",
            lambda d: d["sessions"][5]["console"]["tps_reports"][0]["regions_sampled"][0].__setitem__("mspt", 800.0))

    run_mut("51_neg_local_t_observer_sha_tampered", "l6-local", "l6-local-u-vs-t-baseline.json",
            "T_idle_1: T observer_jar_sha256 mismatch",
            lambda d: d["sessions"][1].__setitem__("observer_jar_sha256", "b" * 64))

    run_mut("52_neg_local_t_executor_sha_tampered", "l6-local", "l6-local-u-vs-t-baseline.json",
            "T_load_2: T executor_jar_sha256 mismatch",
            lambda d: d["sessions"][6].__setitem__("executor_jar_sha256", "c" * 64))

    run_mut("53_neg_local_tps_lowest_gt_highest", "l6-local", "l6-local-u-vs-t-baseline.json",
            "tps ordering invalid",
            lambda d: d["sessions"][0]["console"]["tps_reports"][0].__setitem__("lowest_tps", 25.0))

    run_mut("54_neg_local_jfr_top_cpu_exceeds_total", "l6-local", "l6-local-u-vs-t-baseline.json",
            "top_cpu_methods samples exceed execution_samples_total",
            lambda d: d["sessions"][4]["jfr_steady_state"]["top_cpu_methods"][0].__setitem__("samples", 99999))

    run_mut("55_neg_local_jfr_hotcoco_pct_tampered", "l6-local", "l6-local-u-vs-t-baseline.json",
            "hotcoco_verify_frame_pct mismatch",
            lambda d: d["sessions"][6]["jfr_steady_state"].__setitem__("hotcoco_verify_frame_pct", 99.0))

    run_mut("56_neg_local_jfr_park_agg_tampered", "l6-local", "l6-local-u-vs-t-baseline.json",
            "tracked_upstream_park_hotspots_total.ThreadedRegionizer_StampedLock_291.events",
            lambda d: d["tracked_upstream_park_hotspots_total"]["ThreadedRegionizer_StampedLock_291"].__setitem__("events", 7))

    run_mut("57_neg_local_load_trend_tampered", "l6-local", "l6-local-u-vs-t-baseline.json",
            "load short_window u_per_poll_mean_ms mismatch",
            lambda d: d["comparisons"]["load"]["short_window_per_poll_mspt_trend"].__setitem__("u_per_poll_mean_ms", [1.0, 1.0, 1.0]))

    run_mut("58_neg_local_methodology_notes_missing", "l6-local", "l6-local-u-vs-t-baseline.json",
            "measurement_methodology_notes.jfr_allocation_sample_weight_caveat",
            lambda d: d["measurement_methodology_notes"].__setitem__("jfr_allocation_sample_weight_caveat", ""))

    # 59..69. 26.3 & Open-Issues Audit Ledger Controls (11 controls incl. Astra's ancestry, source_evidence, unknown, #531/#441!)
    def m59(d: dict[str, Any]) -> None:
        for it in d["items"]:
            if it["id"] == "FOLIA-454":
                it["classification"] = "ALREADY_IN_26_2"
                it["classification_zh"] = "已含"
        d["counts_by_classification"]["INSUFFICIENT_EVIDENCE"] -= 1
        d["counts_by_classification"]["ALREADY_IN_26_2"] += 1
    run_mut("59_neg_audit_open_issue_claimed_in_26_2", "audit-26-3", "26.3-and-open-issues-audit.json",
            "upstream OPEN issue cannot be classified ALREADY_IN_26_2", m59)

    def m60(d: dict[str, Any]) -> None:
        for it in d["items"]:
            if it["id"] == "FOLIA-372":
                it["classification"] = "REPRODUCIBLE_IN_26_2"
                it["classification_zh"] = "可复现"
        d["counts_by_classification"]["ALREADY_IN_26_2"] -= 1
        d["counts_by_classification"]["REPRODUCIBLE_IN_26_2"] += 1
    run_mut("60_neg_audit_dedup_372_reclassified", "audit-26-3", "26.3-and-open-issues-audit.json",
            "FOLIA-372 must be ALREADY_IN_26_2", m60)

    run_mut("61_neg_audit_dirty_folia_repo", "audit-26-3", "26.3-and-open-issues-audit.json",
            "upstream_folia repo verification invalid",
            lambda d: d["inspected_repositories"]["upstream_folia"].__setitem__("clean", False))

    def m62(d: dict[str, Any]) -> None:
        d["items"] = [it for it in d["items"] if it["id"] != "FOLIA-530"]
        d["total_items"] = len(d["items"])
    run_mut("62_neg_audit_missing_item", "audit-26-3", "26.3-and-open-issues-audit.json",
            "audit item count mismatch: expected 23", m62)

    def m63(d: dict[str, Any]) -> None:
        for it in d["items"]:
            if it["id"] == "FOLIA-454":
                it["public_release_blocker"] = False
        d["public_release_blocker_ids"] = [x for x in d["public_release_blocker_ids"] if x != "FOLIA-454"]
    run_mut("63_neg_audit_blocker_cleared", "audit-26-3", "26.3-and-open-issues-audit.json",
            "FOLIA-454 must retain public_release_blocker=true", m63)

    run_mut("64_neg_audit_counts_tampered", "audit-26-3", "26.3-and-open-issues-audit.json",
            "counts_by_classification mismatch",
            lambda d: d["counts_by_classification"].__setitem__("ALREADY_IN_26_2", d["counts_by_classification"]["ALREADY_IN_26_2"] + 1))

    def m65(d: dict[str, Any]) -> None:
        for it in d["items"]:
            if it["id"] == "FOLIA-372":
                it["classification_zh"] = "可复现"
    run_mut("65_neg_audit_invalid_zh_label", "audit-26-3", "26.3-and-open-issues-audit.json",
            "FOLIA-372: classification_zh mismatch", m65)

    def m66(d: dict[str, Any]) -> None:
        for it in d["items"]:
            if it["id"] == "FOLIA-327":
                it["source_evidence"][0]["is_ancestor_of_5d4f9bd0"] = False
    run_mut("66_neg_audit_327_ancestry_false", "audit-26-3", "26.3-and-open-issues-audit.json",
            "is_ancestor_of_5d4f9bd0 must be true", m66)

    def m67(d: dict[str, Any]) -> None:
        for it in d["items"]:
            if it["id"] == "FOLIA-497":
                it["source_evidence"] = []
    run_mut("67_neg_audit_missing_source_evidence", "audit-26-3", "26.3-and-open-issues-audit.json",
            "FOLIA-497: source_evidence must be a non-empty list", m67)

    def m68(d: dict[str, Any]) -> None:
        for it in d["items"]:
            if it["id"] == "FOLIA-454":
                it["upstream_state"] = "unknown"
    run_mut("68_neg_audit_unknown_upstream_state", "audit-26-3", "26.3-and-open-issues-audit.json",
            "FOLIA-454: invalid upstream_state 'unknown'", m68)

    def m69(d: dict[str, Any]) -> None:
        for it in d["items"]:
            if it["id"] == "FOLIA-531":
                it["source_evidence"][0]["pattern"] = "CopyOnWriteArrayList<Connection> connections"
    run_mut("69_neg_audit_531_wrong_anchor", "audit-26-3", "26.3-and-open-issues-audit.json",
            "FOLIA-531 must anchor to drainOnePacket()", m69)

    # 70..73. Cross-platform Bash assert_no_error_logs controls (works on Linux, macOS, and Windows Git Bash!)
    bash_path = shutil.which("bash")
    if bash_path:
        script_src = BASELINE_SH.read_text(encoding="utf-8")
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

            def run_bash_fn(log_path: pathlib.Path, prepend_dir: pathlib.Path | None = None) -> int:
                if prepend_dir is not None:
                    # Portable POSIX path conversion inside bash (works on Linux AND Windows Git Bash!)
                    prefix = 'FAKE_BIN_POSIX="$(cd "$2" && pwd)"\nexport PATH="$FAKE_BIN_POSIX:$PATH"\n'
                    cmd = [bash_path, "-c", f"set -euo pipefail\n{prefix}{fn_body}\nassert_no_error_logs \"$1\"", "_", str(log_path), str(prepend_dir)]
                else:
                    cmd = [bash_path, "-c", f"set -euo pipefail\n{fn_body}\nassert_no_error_logs \"$1\"", "_", str(log_path)]
                return subprocess.run(cmd, capture_output=True, text=True, check=False).returncode

            rc70 = run_bash_fn(clean_log)
            record("70_pos_bash_clean_log", rc70 == 0, f"rc={rc70}")

            rc71 = run_bash_fn(err_log)
            record("71_neg_bash_error_log", rc71 == 1, f"rc={rc71}")

            if os.name == "posix" and os.geteuid() != 0:
                os.chmod(unreadable_log, 0)
                try:
                    rc72 = run_bash_fn(unreadable_log)
                    record("72_neg_bash_unreadable_log", rc72 == 2, f"chmod000 rc={rc72}")
                finally:
                    os.chmod(unreadable_log, stat.S_IRUSR | stat.S_IWUSR)
            else:
                # Windows/root portable unreadable/missing file check (never silently skipped!)
                missing_log = tdp / "nonexistent_unreadable.log"
                rc72 = run_bash_fn(missing_log)
                record("72_neg_bash_unreadable_log", rc72 == 2, f"missing/unreadable rc={rc72}")

            # 73. Portable grep rc=127 fault injection (POSIX-converted PATH inside bash -> works on Windows & Linux!)
            fake_bin = tdp / "fake_bin"
            fake_bin.mkdir()
            fake_grep = fake_bin / "grep"
            fake_grep.write_text("#!/bin/sh\nexit 127\n", encoding="utf-8")
            os.chmod(fake_grep, 0o755)
            rc73 = run_bash_fn(clean_log, prepend_dir=fake_bin)
            record("73_neg_bash_grep_rc127_fault_injection", rc73 == 2, f"rc={rc73}")
    else:
        for cid in ("70_pos_bash_clean_log", "71_neg_bash_error_log", "72_neg_bash_unreadable_log", "73_neg_bash_grep_rc127_fault_injection"):
            record(cid, False, "bash not available on PATH")

    passed = sum(1 for r in results if r["passed"])
    total = len(results)
    summary = {
        "schema_version": "hotcoco.phase0c.controls.v2",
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
    print(f"\n=== Phase 0C-R1 Controls Summary: {passed}/{total} PASSED (verdict={summary['verdict']}) ===")
    if passed != total:
        sys.exit(1)


if __name__ == "__main__":
    main()
