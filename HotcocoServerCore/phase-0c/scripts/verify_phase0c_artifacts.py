#!/usr/bin/env python3
"""
Phase 0C Fail-Closed Artifact Verifier.

Independently recomputes every summary metric, checksum, classification count, and invariant
from raw Phase 0C evidence JSONs (L5 concurrency, L6 JMH 5-group, AllocationProbe25,
pre-0D offsetTicks baseline probe, paired local U vs T baseline, and 26.3/open-issues audit).

Uses strict type-aware validation (rejects Python bool-as-int coercion, NaN/Inf, tampered
summary fields, missing scenarios/items, and cross-artifact contradictions).
Exits non-zero on ANY violation.
"""

from __future__ import annotations

import argparse
import json
import math
import pathlib
import statistics
import sys
from typing import Any

EXPECTED_U_OUTER_SHA = "0b9026c1dabf8da468c660b7b86901d57699b2772b0bb3ebc84e3ff79a39bdb7"
EXPECTED_U_INNER_SHA = "aa2bb6aedee2ee756f51eb91252cb97e3011b904188996d74051da8e795c2f5d"
EXPECTED_FOLIA_HEAD = "acf6733ddebcb4b1cd07360d11370c530b8125a2"
EXPECTED_PAPER_HEAD = "5d4f9bd0e4f6b1ef70d07feb411580cef7d1a746"

REQUIRED_L5_IDS = [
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

REQUIRED_JMH_GROUPS = [
    "g1RawHost",
    "g2StaticDirect",
    "g3MonomorphicSpi",
    "g4MegamorphicSpi",
    "g5BoxingAntipattern",
]

REQUIRED_SESSION_ORDER = [
    ("U_idle_1", "U", "idle", 1),
    ("T_idle_1", "T", "idle", 2),
    ("T_idle_2", "T", "idle", 3),
    ("U_idle_2", "U", "idle", 4),
    ("U_load_1", "U", "load", 5),
    ("T_load_1", "T", "load", 6),
    ("T_load_2", "T", "load", 7),
    ("U_load_2", "U", "load", 8),
]

REQUIRED_AUDIT_IDS = [
    "FOLIA-372", "FOLIA-393",
    "FOLIA-497", "FOLIA-536", "FOLIA-495", "FOLIA-540",
    "FOLIA-454", "FOLIA-520", "FOLIA-470", "FOLIA-531", "FOLIA-554",
    "FOLIA-546", "FOLIA-490", "FOLIA-545", "FOLIA-453", "FOLIA-441",
    "FOLIA-353", "FOLIA-474", "FOLIA-469",
    "FOLIA-530", "FOLIA-291", "FOLIA-327",
    "HOTCOCO-F1-OFFSET-TICKS",
]

CLASSIFICATION_ZH = {
    "ALREADY_IN_26_2": "已含",
    "REPRODUCIBLE_IN_26_2": "可复现",
    "NOT_REPRODUCED_IN_26_2": "未复现",
    "INSUFFICIENT_EVIDENCE": "证据不足",
}


class VerificationError(Exception):
    pass


def _is_int(v: Any) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _is_num(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v))


def _is_bool(v: Any) -> bool:
    return isinstance(v, bool)


def _is_sha256(v: Any) -> bool:
    return isinstance(v, str) and len(v) == 64 and all(c in "0123456789abcdef" for c in v)


def _req(cond: bool, msg: str) -> None:
    if not cond:
        raise VerificationError(msg)


def _load_json(path: pathlib.Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise VerificationError(f"Failed to parse JSON {path}: {exc}") from exc
    _req(isinstance(data, dict), f"Top-level JSON must be object in {path}")
    return data


def verify_l5(path: pathlib.Path) -> dict[str, Any]:
    d = _load_json(path)
    _req(d.get("schema_version") == "hotcoco.phase0c.l5.v1", "L5 schema_version mismatch")
    _req(d.get("sabotage_target") is None, f"L5 sabotage_target must be null, got {d.get('sabotage_target')!r}")
    _req(d.get("verdict") == "PASS", f"L5 verdict must be PASS, got {d.get('verdict')!r}")
    disc = d.get("finite_model_disclaimer")
    _req(isinstance(disc, str) and "NOT" in disc and "zero-deadlock" in disc, "L5 finite_model_disclaimer missing or weakened")

    scenarios = d.get("scenarios")
    _req(isinstance(scenarios, list) and len(scenarios) == len(REQUIRED_L5_IDS), "L5 scenarios count mismatch")
    ids = [s.get("id") for s in scenarios if isinstance(s, dict)]
    _req(ids == REQUIRED_L5_IDS, f"L5 scenario IDs mismatch: {ids}")

    recomputed_passed = 0
    recomputed_failed = 0
    by_id: dict[str, dict[str, Any]] = {}
    for s in scenarios:
        _req(isinstance(s, dict), "L5 scenario entry not object")
        sid = s["id"]
        by_id[sid] = s
        _req(_is_bool(s.get("sabotage_injected")) and s["sabotage_injected"] is False, f"{sid}: sabotage_injected must be false")
        _req(_is_bool(s.get("passed")) and s["passed"] is True, f"{sid}: passed must be true")
        b = s.get("broken_negative_control")
        sf = s.get("safe_positive_contract")
        _req(isinstance(b, dict) and _is_bool(b.get("caught")) and b["caught"] is True, f"{sid}: broken_negative_control.caught must be true")
        _req(isinstance(sf, dict) and _is_bool(sf.get("passed")) and sf["passed"] is True, f"{sid}: safe_positive_contract.passed must be true")
        recomputed_passed += 1

    _req(_is_int(d.get("total_scenarios")) and d["total_scenarios"] == 9, "L5 total_scenarios must be int 9")
    _req(_is_int(d.get("passed_scenarios")) and d["passed_scenarios"] == recomputed_passed == 9, "L5 passed_scenarios mismatch")
    _req(_is_int(d.get("failed_scenarios")) and d["failed_scenarios"] == recomputed_failed == 0, "L5 failed_scenarios mismatch")

    # Deep per-scenario raw metric checks
    s1b, s1s = by_id["L5_01_OWNERSHIP_AND_SINGLE_REGION_BINDING"]["broken_negative_control"], by_id["L5_01_OWNERSHIP_AND_SINGLE_REGION_BINDING"]["safe_positive_contract"]
    _req(s1b.get("unchecked_cross_region_write_observed") is True and s1b.get("single_region_rebind_rejected") is True, "L5_01 broken flags invalid")
    _req(_is_int(s1s.get("ops_dispatched")) and s1s["ops_dispatched"] >= 100 and s1s.get("r1_final_state") == s1s["ops_dispatched"] and s1s.get("r2_final_state") == s1s["ops_dispatched"] // 2 and s1s.get("cross_region_direct_mutation_blocked") is True, "L5_01 safe metrics invalid")

    s2b, s2s = by_id["L5_02_TOPOLOGY_HANDOFF_AND_STALE_GENERATION_FENCING"]["broken_negative_control"], by_id["L5_02_TOPOLOGY_HANDOFF_AND_STALE_GENERATION_FENCING"]["safe_positive_contract"]
    _req(_is_int(s2b.get("stale_or_transient_writes_observed")) and s2b["stale_or_transient_writes_observed"] >= 2, "L5_02 broken stale writes invalid")
    _req(_is_int(s2s.get("handoff_cycles")) and s2s["handoff_cycles"] >= 10 and s2s.get("fresh_commits") == s2s["handoff_cycles"] and s2s.get("stale_writes") == 0 and s2s.get("transient_rejections") == s2s["handoff_cycles"] and s2s.get("stale_generation_rejections") == s2s["handoff_cycles"], "L5_02 safe metrics invalid")

    s3b, s3s = by_id["L5_03_SAME_QUEUE_SINGLE_CONSUMER_SELF_WAIT"]["broken_negative_control"], by_id["L5_03_SAME_QUEUE_SINGLE_CONSUMER_SELF_WAIT"]["safe_positive_contract"]
    _req(s3b.get("self_wait_timeout_reproduced") is True and s3b.get("b_blocked_behind_a_until_timeout") is True, "L5_03 broken flags invalid")
    _req(_is_int(s3s.get("trials")) and s3s["trials"] >= 50 and s3s.get("same_domain_self_wait_rejected_immediately") == s3s["trials"] and s3s.get("async_continuations_completed") == s3s["trials"], "L5_03 safe metrics invalid")

    s4b, s4s = by_id["L5_04_QUEUE_FULL_ABORT_VS_CALLER_RUNS_FIFO_INVERSION"]["broken_negative_control"], by_id["L5_04_QUEUE_FULL_ABORT_VS_CALLER_RUNS_FIFO_INVERSION"]["safe_positive_contract"]
    ord4 = s4b.get("observed_order")
    _req(isinstance(ord4, list) and len(ord4) == 3 and isinstance(ord4[0], str) and ord4[0].startswith("third@") and not ord4[0].endswith("@lane") and ord4[1] == "first@lane" and ord4[2] == "second@lane", "L5_04 broken FIFO inversion invalid")
    _req(_is_int(s4s.get("trials")) and s4s["trials"] >= 20 and s4s.get("strict_fifo_trials") == s4s["trials"] and s4s.get("explicit_abort_rejections_caught") == s4s["trials"] and s4s.get("region_thread_execution_leaks") == 0 and s4s.get("unhandled_exception_leaks") == 0, "L5_04 safe metrics invalid")

    s5b, s5s = by_id["L5_05_COMPLETABLE_FUTURE_INLINE_REENTRANCY"]["broken_negative_control"], by_id["L5_05_COMPLETABLE_FUTURE_INLINE_REENTRANCY"]["safe_positive_contract"]
    paths5 = s5b.get("paths")
    _req(isinstance(paths5, dict), "L5_05 broken paths missing")
    for pkey in ("complete", "completeExceptionally", "cancel"):
        pd = paths5.get(pkey)
        _req(isinstance(pd, dict) and pd.get("inline_on_caller_thread") is True and pd.get("commit_lock_held_during_callback") is True and pd.get("ran_before_trigger_returned") is True, f"L5_05 broken path {pkey} invalid")
    _req(_is_int(s5s.get("trials_per_path")) and s5s["trials_per_path"] >= 20 and s5s.get("total_callbacks_completed") == s5s["trials_per_path"] * 3 and s5s.get("lock_held_violations") == 0 and s5s.get("inline_during_commit_violations") == 0, "L5_05 safe metrics invalid")

    s6b, s6s = by_id["L5_06_PDC_OFF_LOCK_CONVERSION_VS_IN_LOCK_ABBA"]["broken_negative_control"], by_id["L5_06_PDC_OFF_LOCK_CONVERSION_VS_IN_LOCK_ABBA"]["safe_positive_contract"]
    _req(s6b.get("jvm_deadlock_detected") is True and _is_int(s6b.get("deadlocked_thread_count")) and s6b["deadlocked_thread_count"] >= 2 and s6b.get("cleanly_interrupted_and_joined") is True, "L5_06 broken deadlock evidence invalid")
    _req(_is_int(s6s.get("iterations_per_thread")) and s6s["iterations_per_thread"] >= 100 and s6s.get("completed_ops") == s6s["iterations_per_thread"] * 2 and s6s.get("lock_held_during_converter_callbacks") == 0 and s6s.get("deadlock_occurred") is False, "L5_06 safe metrics invalid")

    s7b, s7s = by_id["L5_07_TWO_REGION_REVERSE_CALLBACK_ABBA_VS_PLAN_DISPATCH"]["broken_negative_control"], by_id["L5_07_TWO_REGION_REVERSE_CALLBACK_ABBA_VS_PLAN_DISPATCH"]["safe_positive_contract"]
    _req(s7b.get("jvm_deadlock_detected") is True and _is_int(s7b.get("deadlocked_thread_count")) and s7b["deadlocked_thread_count"] >= 2 and s7b.get("cleanly_interrupted_and_joined") is True, "L5_07 broken deadlock evidence invalid")
    _req(_is_int(s7s.get("bidirectional_plans")) and s7s["bidirectional_plans"] >= 50 and s7s.get("net_conservation_sum") == 0 and _is_int(s7s.get("compensated_cancels")) and s7s["compensated_cancels"] > 0 and s7s.get("claims_cross_region_atomicity") is False, "L5_07 safe metrics invalid")

    s8b, s8s = by_id["L5_08_SHUTDOWN_DRAIN_DEPENDENT_EXECUTOR_AND_DIRTY_TIMEOUT"]["broken_negative_control"], by_id["L5_08_SHUTDOWN_DRAIN_DEPENDENT_EXECUTOR_AND_DIRTY_TIMEOUT"]["safe_positive_contract"]
    _req(_is_int(s8b.get("premature_executor_stop_lost_cleanup_writes")) and s8b["premature_executor_stop_lost_cleanup_writes"] >= 1 and s8b.get("drain_timed_out_but_masked_as_clean") is True, "L5_08 broken flags invalid")
    _req(s8s.get("clean_drain_flushed_writes") == 1 and s8s.get("post_seal_admissions_rejected") == 1 and s8s.get("plugin_generation_revoked") is True and s8s.get("timeout_status") == "DIRTY_SHUTDOWN_ISOLATED" and _is_int(s8s.get("post_timeout_fenced_writes_blocked")) and s8s["post_timeout_fenced_writes_blocked"] >= 1, "L5_08 safe metrics invalid")

    s9b, s9s = by_id["L5_09_LOGICAL_TICK_G_ASYNC_SCHEDULER_BRIDGE"]["broken_negative_control"], by_id["L5_09_LOGICAL_TICK_G_ASYNC_SCHEDULER_BRIDGE"]["safe_positive_contract"]
    for k in ("naive_negative_delay_clamped_to_1", "naive_period_zero_rejected_instead_of_1", "wall_clock_fired_during_global_pause", "stale_generation_callback_leaked_after_disable"):
        _req(s9b.get(k) is True, f"L5_09 broken.{k} must be true")
    for k in ("paper_boundary_normalization_ok", "zero_delay_cutoff_and_one_shot_ok", "global_heartbeat_pause_stopped_G", "world_clock_pause_preserved_G_and_10tps_logical_ticks", "cancel_after_due_before_start_ok", "cancel_while_running_ok", "slow_repeat_overlap_tracked_ok", "plugin_disable_generation_fence_ok"):
        _req(s9s.get(k) is True, f"L5_09 safe.{k} must be true")
    _req(_is_int(s9s.get("stale_callbacks_dropped")) and s9s["stale_callbacks_dropped"] >= 1, "L5_09 stale_callbacks_dropped must be >= 1")

    return {"component": "l5_concurrency", "verdict": "PASS", "recomputed_passed": 9}


def verify_l6_jmh(path: pathlib.Path) -> dict[str, Any]:
    d = _load_json(path)
    _req(d.get("schema_version") == "hotcoco.phase0c.l6_jmh_5group.v1", "L6 JMH schema_version mismatch")
    tc = d.get("jmh_toolchain")
    _req(isinstance(tc, dict) and tc.get("jmh_version") == "1.37", "JMH version must be 1.37")
    for k in ("jmh-core-1.37.jar", "jmh-generator-annprocess-1.37.jar", "jopt-simple-5.0.4.jar", "commons-math3-3.6.1.jar"):
        _req(_is_sha256((tc.get("artifact_sha256") or {}).get(k)), f"Invalid JMH artifact sha256 for {k}")

    chk = d.get("checksum_preflight")
    _req(isinstance(chk, dict) and chk.get("all_equal") is True, "JMH checksum_preflight.all_equal must be true")
    vals = []
    for g in REQUIRED_JMH_GROUPS:
        _req(_is_int(chk.get(g)), f"JMH checksum for {g} must be strict int")
        vals.append(chk[g])
    _req(len(set(vals)) == 1, f"JMH checksums are not equal across 5 groups: {vals}")

    groups = d.get("groups")
    _req(isinstance(groups, dict), "JMH groups must be object")
    for g in REQUIRED_JMH_GROUPS:
        gd = groups.get(g)
        _req(isinstance(gd, dict), f"Missing JMH group {g}")
        _req(_is_int(gd.get("forks")) and gd["forks"] >= 3, f"{g}: forks must be >= 3")
        _req(_is_int(gd.get("measurement_iterations")) and gd["measurement_iterations"] >= 5, f"{g}: measurement_iterations must be >= 5")
        raw_forks = gd.get("raw_fork_scores_ns_per_op")
        _req(isinstance(raw_forks, list) and len(raw_forks) == gd["forks"], f"{g}: raw_fork_scores length mismatch")
        flat: list[float] = []
        for fork_vals in raw_forks:
            _req(isinstance(fork_vals, list) and len(fork_vals) == gd["measurement_iterations"], f"{g}: fork iteration count mismatch")
            for v in fork_vals:
                _req(_is_num(v) and float(v) > 0.0, f"{g}: non-positive or non-finite sample {v!r}")
                flat.append(float(v))
        recomp_mean = statistics.mean(flat)
        _req(_is_num(gd.get("score_ns_per_op")) and abs(float(gd["score_ns_per_op"]) - recomp_mean) <= max(1.0, recomp_mean * 0.01),
             f"{g}: reported score_ns_per_op {gd.get('score_ns_per_op')} diverges from raw mean {recomp_mean}")
        _req(_is_num(gd.get("score_error_999")) and float(gd["score_error_999"]) >= 0.0, f"{g}: invalid score_error_999")
        _req(_is_num(gd.get("gc_alloc_rate_norm_bytes_per_op")) and float(gd["gc_alloc_rate_norm_bytes_per_op"]) >= 0.0, f"{g}: invalid gc.alloc.rate.norm")

    # Enforce negative control G5 boxing allocation & slowdown + G1/G2/G3 near-zero steady-state alloc
    g1 = groups["g1RawHost"]
    g2 = groups["g2StaticDirect"]
    g3 = groups["g3MonomorphicSpi"]
    g4 = groups["g4MegamorphicSpi"]
    g5 = groups["g5BoxingAntipattern"]
    for name, gd in (("g1RawHost", g1), ("g2StaticDirect", g2), ("g3MonomorphicSpi", g3), ("g4MegamorphicSpi", g4)):
        _req(float(gd["gc_alloc_rate_norm_bytes_per_op"]) < 16.0, f"{name}: unexpected hot-path allocation {gd['gc_alloc_rate_norm_bytes_per_op']} B/op")
    _req(float(g5["gc_alloc_rate_norm_bytes_per_op"]) >= 1000.0, f"G5 negative control must allocate >= 1000 B/op, got {g5['gc_alloc_rate_norm_bytes_per_op']}")
    _req(float(g5["score_ns_per_op"]) > float(g1["score_ns_per_op"]) * 1.5, "G5 negative control must be >1.5x slower than G1")
    _req(float(g4["score_ns_per_op"]) > float(g3["score_ns_per_op"]) * 1.1, "G4 megamorphic SPI should be measurably slower than G3 monomorphic SPI")

    # Enforce JIT PrintInlining proof
    jit = d.get("jit_inlining_proof")
    _req(isinstance(jit, dict), "Missing jit_inlining_proof")
    _req(jit.get("g3_monomorphic_inlined_hot") is True, "jit_inlining_proof.g3_monomorphic_inlined_hot must be true")
    _req(jit.get("g4_megamorphic_virtual_call_failed_inline") is True, "jit_inlining_proof.g4_megamorphic_virtual_call_failed_inline must be true")
    _req(isinstance(jit.get("g3_evidence_lines"), list) and len(jit["g3_evidence_lines"]) >= 1, "Missing G3 inlining lines")
    _req(isinstance(jit.get("g4_evidence_lines"), list) and len(jit["g4_evidence_lines"]) >= 1, "Missing G4 virtual call lines")

    return {"component": "l6_jmh_5group", "verdict": "PASS", "checksum": vals[0]}


def verify_allocation_probe(path: pathlib.Path) -> dict[str, Any]:
    d = _load_json(path)
    _req(d.get("schema_version") == "hotcoco.phase0c.l6_allocation_probe.v1", "Allocation probe schema_version mismatch")
    disc = d.get("single_object_scope_disclaimer")
    _req(isinstance(disc, str) and "MUST NOT" in disc, "Allocation probe disclaimer missing")

    off = d.get("coh_disabled")
    on = d.get("coh_enabled")
    _req(isinstance(off, dict) and off.get("compact_object_headers_enabled") is False, "coh_disabled invalid")
    _req(isinstance(on, dict) and on.get("compact_object_headers_enabled") is True, "coh_enabled invalid")

    for tag, rec, exp_bp, exp_v3 in (("coh_disabled", off, 24.0, 40.0), ("coh_enabled", on, 24.0, 32.0)):
        bp_arr = rec.get("block_pos_bytes_per_obj")
        v3_arr = rec.get("vec3_bytes_per_obj")
        _req(isinstance(bp_arr, list) and len(bp_arr) == 3 and all(_is_num(x) for x in bp_arr), f"{tag}: block_pos array invalid")
        _req(isinstance(v3_arr, list) and len(v3_arr) == 3 and all(_is_num(x) for x in v3_arr), f"{tag}: vec3 array invalid")
        bp_mean = statistics.mean(float(x) for x in bp_arr)
        v3_mean = statistics.mean(float(x) for x in v3_arr)
        _req(abs(bp_mean - exp_bp) <= 0.05 and abs(float(rec.get("block_pos_mean_bytes", -1)) - bp_mean) <= 0.01, f"{tag}: BlockPos mean {bp_mean} != {exp_bp}")
        _req(abs(v3_mean - exp_v3) <= 0.05 and abs(float(rec.get("vec3_mean_bytes", -1)) - v3_mean) <= 0.01, f"{tag}: Vec3 mean {v3_mean} != {exp_v3}")

    return {"component": "l6_allocation_probe", "verdict": "PASS"}


def verify_offset_ticks_baseline(path: pathlib.Path) -> dict[str, Any]:
    d = _load_json(path)
    _req(d.get("schema_version") == "hotcoco.phase0c.offset_ticks_baseline.v1", "offsetTicks schema_version mismatch")
    _req(d.get("u_outer_sha256") == EXPECTED_U_OUTER_SHA, "offsetTicks u_outer_sha256 mismatch")
    _req(d.get("u_inner_sha256") == EXPECTED_U_INNER_SHA, "offsetTicks u_inner_sha256 mismatch")
    _req(_is_int(d.get("observed_exit_code")) and d["observed_exit_code"] == 2, "offsetTicks observed_exit_code must be 2 on unpatched U")
    _req(d.get("defect_reproduced") is True, "offsetTicks defect_reproduced must be true")

    cases = d.get("cases")
    _req(isinstance(cases, list) and len(cases) == 3, "offsetTicks must have 3 cases (0, +7, -7)")
    by_off = {}
    recomp_changes = 0
    recomp_inv = 0
    for c in cases:
        _req(isinstance(c, dict) and _is_int(c.get("offset")), "Invalid offsetTicks case")
        off = c["offset"]
        by_off[off] = c
        _req(_is_int(c.get("priority_levels_tested")) and c["priority_levels_tested"] == 7, f"offset {off}: priority_levels_tested != 7")
        _req(_is_int(c.get("priority_changes")), f"offset {off}: priority_changes not int")
        _req(_is_bool(c.get("high_before_normal_inverted")), f"offset {off}: high_before_normal_inverted not bool")
        recomp_changes += c["priority_changes"]
        if c["high_before_normal_inverted"]:
            recomp_inv += 1

    _req(set(by_off.keys()) == {0, 7, -7}, f"offsetTicks offsets must be {{0,7,-7}}, got {set(by_off.keys())}")
    _req(by_off[0]["priority_changes"] == 0 and by_off[0]["high_before_normal_inverted"] is False, "offset 0 must preserve all 7 priorities and order")
    _req(by_off[7]["priority_changes"] == 6 and by_off[7]["high_before_normal_inverted"] is True, "offset +7 must show 6 changes and inversion on unpatched U")
    _req(by_off[-7]["priority_changes"] == 6 and by_off[-7]["high_before_normal_inverted"] is True, "offset -7 must show 6 changes and inversion on unpatched U")
    _req(_is_int(d.get("total_priority_changes")) and d["total_priority_changes"] == recomp_changes == 12, "total_priority_changes != 12")
    _req(_is_int(d.get("total_order_inversions")) and d["total_order_inversions"] == recomp_inv == 2, "total_order_inversions != 2")

    return {"component": "offset_ticks_baseline", "verdict": "PASS", "priority_changes": 12, "inversions": 2}


def verify_local_baseline(path: pathlib.Path) -> dict[str, Any]:
    d = _load_json(path)
    _req(d.get("schema_version") == "hotcoco.phase0c.l6_local_baseline.v1", "local baseline schema_version mismatch")
    _req(d.get("u_outer_sha256_unique") == [EXPECTED_U_OUTER_SHA], "local baseline u_outer_sha256_unique mismatch")
    _req(d.get("u_inner_sha256_unique") == [EXPECTED_U_INNER_SHA], "local baseline u_inner_sha256_unique mismatch")
    disc = d.get("capacity_disclaimer")
    _req(isinstance(disc, str) and "MUST NOT" in disc and "100/200/300" in disc, "local baseline capacity_disclaimer missing or weakened")

    sessions = d.get("sessions")
    _req(isinstance(sessions, list) and len(sessions) == 8, f"Expected 8 alternating sessions, got {len(sessions) if isinstance(sessions, list) else type(sessions)}")
    _req(_is_int(d.get("session_count")) and d["session_count"] == 8, "session_count != 8")

    order = d.get("alternating_execution_order")
    _req(order == [x[0] for x in REQUIRED_SESSION_ORDER], f"alternating_execution_order mismatch: {order}")

    by_bucket: dict[str, list[dict[str, Any]]] = {"U_idle": [], "T_idle": [], "U_load": [], "T_load": []}
    for s, (exp_id, exp_var, exp_wl, exp_idx) in zip(sessions, REQUIRED_SESSION_ORDER):
        _req(isinstance(s, dict), f"Session {exp_id} not object")
        _req(s.get("session_id") == exp_id and s.get("variant") == exp_var and s.get("workload") == exp_wl and s.get("order_index") == exp_idx,
             f"Session ordering/identity mismatch: expected {(exp_id, exp_var, exp_wl, exp_idx)}")
        _req(s.get("u_outer_sha256") == EXPECTED_U_OUTER_SHA and s.get("u_inner_sha256") == EXPECTED_U_INNER_SHA, f"{exp_id}: U SHA-256 mismatch")

        con = s.get("console")
        mem = s.get("process_memory_and_threads")
        jfr = s.get("jfr_steady_state")
        _req(isinstance(con, dict) and isinstance(mem, dict) and isinstance(jfr, dict), f"{exp_id}: missing sub-blocks")
        _req(con.get("error_lines") == 0 and con.get("fatal_lines") == 0, f"{exp_id}: non-zero ERROR/FATAL lines")
        _req(con.get("unloaded_position_warnings") == 0, f"{exp_id}: unloaded_position_warnings != 0")
        _req(con.get("folia_acf6733_banner_seen") is True, f"{exp_id}: missing Folia acf6733 banner")
        _req(_is_num(con.get("boot_seconds")) and float(con["boot_seconds"]) > 0.0, f"{exp_id}: invalid boot_seconds")
        _req(_is_int(con.get("tps_report_count")) and con["tps_report_count"] >= 3, f"{exp_id}: tps_report_count < 3")
        _req(_is_num(con.get("steady_state_util_pct_mean")) and float(con["steady_state_util_pct_mean"]) >= 0.0, f"{exp_id}: invalid util_pct_mean")
        _req(_is_num(con.get("steady_state_lowest_tps_mean")) and float(con["steady_state_lowest_tps_mean"]) > 0.0, f"{exp_id}: invalid tps_mean")
        if exp_wl == "load":
            _req(_is_int(con.get("max_regions_observed")) and con["max_regions_observed"] >= 1, f"{exp_id}: load workload must observe >= 1 active Folia region")
            _req(_is_num(con.get("steady_state_mspt_mean")) and float(con["steady_state_mspt_mean"]) > 0.0, f"{exp_id}: load mspt_mean must be > 0")
            # Also confirm loaded chunks & live entities in steady-state /tps reports
            reps = con.get("tps_reports") or []
            max_chunks = max((r.get("chunks", 0) for rep in reps for r in rep.get("regions_sampled") or []), default=0)
            max_entities = max((r.get("entities", 0) for rep in reps for r in rep.get("regions_sampled") or []), default=0)
            _req(max_chunks >= 25 and max_entities >= 8, f"{exp_id}: load workload expected >=25 chunks & >=8 entities, got chunks={max_chunks} entities={max_entities}")
        else:
            if con.get("max_regions_observed") == 0:
                _req(con.get("steady_state_mspt_mean") is None, f"{exp_id}: 0-region idle must have null mspt_mean")
            else:
                _req(_is_num(con.get("steady_state_mspt_mean")) and float(con["steady_state_mspt_mean"]) >= 0.0, f"{exp_id}: invalid idle mspt_mean")
        if exp_var == "U":
            _req(con.get("plugins_initialized") == 0 and con.get("observer_enabled") is False and con.get("executor_enabled") is False, f"{exp_id}: U must have 0 plugins")
            _req(s.get("observer_jar_sha256") is None and s.get("executor_jar_sha256") is None, f"{exp_id}: U must not carry observer/executor JAR hashes")
            _req(jfr.get("hotcoco_verify_frame_samples") == 0, f"{exp_id}: U must have 0 hotcoco verify JFR frames")
        else:
            _req(con.get("plugins_initialized") == 2 and con.get("observer_enabled") is True and con.get("executor_enabled") is True, f"{exp_id}: T must load 2 plugins")
            _req(_is_sha256(s.get("observer_jar_sha256")) and _is_sha256(s.get("executor_jar_sha256")), f"{exp_id}: T missing observer/executor JAR SHA-256")
        _req(_is_int(mem.get("sample_count")) and mem["sample_count"] >= 10 and _is_num(mem.get("rss_mib_peak")) and float(mem["rss_mib_peak"]) > 0.0, f"{exp_id}: invalid RSS samples")
        _req(_is_int(jfr.get("execution_samples_total")) and jfr["execution_samples_total"] > 0, f"{exp_id}: JFR execution_samples_total must be > 0")
        by_bucket[f"{exp_var}_{exp_wl}"].append(s)

    # Recompute comparisons from raw sessions
    comps = d.get("comparisons")
    _req(isinstance(comps, dict), "Missing comparisons block")
    for wl in ("idle", "load"):
        c = comps.get(wl)
        _req(isinstance(c, dict), f"Missing comparison for {wl}")
        u_util = round(statistics.mean(float(x["console"]["steady_state_util_pct_mean"]) for x in by_bucket[f"U_{wl}"]), 3)
        t_util = round(statistics.mean(float(x["console"]["steady_state_util_pct_mean"]) for x in by_bucket[f"T_{wl}"]), 3)
        _req(abs(float(c["u_summary"]["steady_state_util_pct_mean"]) - u_util) <= 0.005, f"{wl} U util_pct summary mismatch")
        _req(abs(float(c["t_summary"]["steady_state_util_pct_mean"]) - t_util) <= 0.005, f"{wl} T util_pct summary mismatch")
        _req(abs(float(c["t_minus_u_util_pct_mean"]) - round(t_util - u_util, 3)) <= 0.005, f"{wl} T-U util_pct delta mismatch")

        u_mspts = [float(x["console"]["steady_state_mspt_mean"]) for x in by_bucket[f"U_{wl}"] if x["console"]["steady_state_mspt_mean"] is not None]
        t_mspts = [float(x["console"]["steady_state_mspt_mean"]) for x in by_bucket[f"T_{wl}"] if x["console"]["steady_state_mspt_mean"] is not None]
        if wl == "load":
            _req(len(u_mspts) == 2 and len(t_mspts) == 2, "load sessions must all report non-null mspt_mean")
            u_mspt = round(statistics.mean(u_mspts), 3)
            t_mspt = round(statistics.mean(t_mspts), 3)
            _req(abs(float(c["u_summary"]["steady_state_mspt_mean"]) - u_mspt) <= 0.005, f"{wl} U mspt summary mismatch")
            _req(abs(float(c["t_summary"]["steady_state_mspt_mean"]) - t_mspt) <= 0.005, f"{wl} T mspt summary mismatch")
            _req(abs(float(c["t_minus_u_mspt_mean"]) - round(t_mspt - u_mspt, 3)) <= 0.005, f"{wl} T-U mspt delta mismatch")
        elif not u_mspts and not t_mspts:
            _req(c["u_summary"]["steady_state_mspt_mean"] is None and c["t_summary"]["steady_state_mspt_mean"] is None and c["t_minus_u_mspt_mean"] is None,
                 "idle 0-region mspt summary must be null")

    return {"component": "l6_local_baseline", "verdict": "PASS", "sessions_verified": 8}


def verify_26_3_audit(path: pathlib.Path) -> dict[str, Any]:
    d = _load_json(path)
    _req(d.get("schema_version") == "hotcoco.phase0c.26_3_audit_ledger.v1", "audit ledger schema_version mismatch")
    _req(d.get("phase_0c_policy") == "AUDIT_ONLY_ZERO_UPSTREAM_PATCHES_APPLIED", "audit phase_0c_policy mismatch")
    repos = d.get("inspected_repositories")
    _req(isinstance(repos, dict), "Missing inspected_repositories")
    _req((repos.get("upstream_folia") or {}).get("head") == EXPECTED_FOLIA_HEAD and (repos.get("upstream_folia") or {}).get("clean") is True, "upstream_folia repo verification invalid")
    _req((repos.get("upstream_paper") or {}).get("head") == EXPECTED_PAPER_HEAD and (repos.get("upstream_paper") or {}).get("clean") is True, "upstream_paper repo verification invalid")

    items = d.get("items")
    _req(isinstance(items, list) and len(items) == len(REQUIRED_AUDIT_IDS), f"audit item count mismatch: expected {len(REQUIRED_AUDIT_IDS)}")
    _req(_is_int(d.get("total_items")) and d["total_items"] == len(REQUIRED_AUDIT_IDS), "audit total_items mismatch")

    seen_ids: list[str] = []
    by_id: dict[str, dict[str, Any]] = {}
    recomp_counts = {k: 0 for k in CLASSIFICATION_ZH}
    recomp_blockers: list[str] = []

    for it in items:
        _req(isinstance(it, dict), "audit item not object")
        iid = it.get("id")
        _req(isinstance(iid, str), "audit item missing id")
        seen_ids.append(iid)
        by_id[iid] = it
        cls = it.get("classification")
        _req(cls in CLASSIFICATION_ZH, f"{iid}: invalid classification {cls!r}")
        _req(it.get("classification_zh") == CLASSIFICATION_ZH[cls], f"{iid}: classification_zh mismatch")
        _req(_is_bool(it.get("public_release_blocker")), f"{iid}: public_release_blocker not bool")
        # Honesty guard: an upstream OPEN issue MUST NEVER be classified ALREADY_IN_26_2!
        if it.get("upstream_state") == "open":
            _req(cls != "ALREADY_IN_26_2", f"{iid}: upstream OPEN issue cannot be classified ALREADY_IN_26_2")
        recomp_counts[cls] += 1
        if it["public_release_blocker"]:
            recomp_blockers.append(iid)

    _req(seen_ids == REQUIRED_AUDIT_IDS, f"audit IDs mismatch: {seen_ids}")
    _req(d.get("counts_by_classification") == recomp_counts, f"counts_by_classification mismatch: {d.get('counts_by_classification')} != {recomp_counts}")
    _req(d.get("public_release_blocker_ids") == recomp_blockers, "public_release_blocker_ids mismatch")

    # Domain invariants
    for dedup_id in ("FOLIA-372", "FOLIA-393"):
        _req(by_id[dedup_id]["classification"] == "ALREADY_IN_26_2", f"{dedup_id} must be ALREADY_IN_26_2")
        _req(isinstance(by_id[dedup_id].get("source_evidence"), list) and len(by_id[dedup_id]["source_evidence"]) >= 1, f"{dedup_id} missing source_evidence")
    for req_blocker in ("FOLIA-454", "FOLIA-520", "FOLIA-554", "FOLIA-497", "FOLIA-536"):
        _req(by_id[req_blocker]["public_release_blocker"] is True, f"{req_blocker} must retain public_release_blocker=true")
    f1 = by_id["HOTCOCO-F1-OFFSET-TICKS"]
    _req(f1["classification"] == "REPRODUCIBLE_IN_26_2", "HOTCOCO-F1-OFFSET-TICKS must be REPRODUCIBLE_IN_26_2")
    rpe = f1.get("runtime_probe_evidence") or {}
    _req(rpe.get("exit_code") == 2 and rpe.get("total_priority_changes") == 12 and rpe.get("total_order_inversions") == 2, "HOTCOCO-F1-OFFSET-TICKS runtime probe evidence mismatch")

    return {"component": "audit_26_3_ledger", "verdict": "PASS", "counts": recomp_counts}


def main() -> None:
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)

    for name in ("l5", "l6-jmh", "l6-alloc", "offset-ticks", "l6-local", "audit-26-3"):
        sp = sub.add_parser(name)
        sp.add_argument("--input", required=True)

    sp_all = sub.add_parser("all")
    sp_all.add_argument("--evidence-dir", required=True)

    args = p.parse_args()
    try:
        if args.cmd == "l5":
            res = verify_l5(pathlib.Path(args.input))
        elif args.cmd == "l6-jmh":
            res = verify_l6_jmh(pathlib.Path(args.input))
        elif args.cmd == "l6-alloc":
            res = verify_allocation_probe(pathlib.Path(args.input))
        elif args.cmd == "offset-ticks":
            res = verify_offset_ticks_baseline(pathlib.Path(args.input))
        elif args.cmd == "l6-local":
            res = verify_local_baseline(pathlib.Path(args.input))
        elif args.cmd == "audit-26-3":
            res = verify_26_3_audit(pathlib.Path(args.input))
        elif args.cmd == "all":
            ev = pathlib.Path(args.evidence_dir)
            results = [
                verify_l5(ev / "l5-concurrency-results.json"),
                verify_l6_jmh(ev / "l6-jmh-5group-results.json"),
                verify_allocation_probe(ev / "l6-allocation-probe.json"),
                verify_offset_ticks_baseline(ev / "offset-ticks-baseline-probe.json"),
                verify_local_baseline(ev / "l6-local-u-vs-t-baseline.json"),
                verify_26_3_audit(ev / "26.3-and-open-issues-audit.json"),
            ]
            res = {"schema_version": "hotcoco.phase0c.verify_all.v1", "verdict": "PASS", "components": results}
        else:
            raise VerificationError(f"Unknown command: {args.cmd}")
        print(json.dumps(res, indent=2, ensure_ascii=False))
    except VerificationError as exc:
        print(json.dumps({"verdict": "FAIL", "error": str(exc)}, indent=2, ensure_ascii=False), file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
