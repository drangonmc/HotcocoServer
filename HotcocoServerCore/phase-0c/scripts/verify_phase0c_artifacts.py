#!/usr/bin/env python3
"""
Phase 0C-R1 Fail-Closed Artifact Verifier.

Independently recomputes every summary metric, checksum, classification count, ratio,
raw TPS report aggregation, JFR consistency bound, Git ancestry proof, and cross-artifact
identity binding from raw Phase 0C evidence JSONs.

Uses strict type-aware validation everywhere (rejects Python bool-as-int coercion, NaN/Inf,
tampered summary fields, missing source evidence, unknown GitHub states, wrong dequeue labels,
and cross-file hash drift). Exits with code 1 and structured JSON error on ANY violation.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import pathlib
import statistics
import sys
from typing import Any

EXPECTED_U_OUTER_SHA = "0b9026c1dabf8da468c660b7b86901d57699b2772b0bb3ebc84e3ff79a39bdb7"
EXPECTED_U_INNER_SHA = "aa2bb6aedee2ee756f51eb91252cb97e3011b904188996d74051da8e795c2f5d"
EXPECTED_OBSERVER_SHA = "7f1f79f596e2b5ec4df76684e03c3a3db5fd06b58479db0c2abc363abb742151"
EXPECTED_EXECUTOR_SHA = "8984f424ab62e3ff7c432a70df12836037f72a7cb23ba71996e5c640be722dfb"
EXPECTED_FOLIA_HEAD = "acf6733ddebcb4b1cd07360d11370c530b8125a2"
EXPECTED_PAPER_HEAD = "5d4f9bd0e4f6b1ef70d07feb411580cef7d1a746"
EXPECTED_PAPER_13616_SHA = "8021488ef48a4aae5246cd3d2f97b8573bffdad9"
EXPECTED_JMH_CHECKSUM = -2910256911866312127

EXPECTED_JMH_TOOLCHAIN_SHAS = {
    "jmh-core-1.37.jar": "dc0eaf2bbf0036a70b60798c785d6e03a9daf06b68b8edb0f1ba9eb3421baeb3",
    "jmh-generator-annprocess-1.37.jar": "6a5604b5b804e0daca1145df1077609321687734a8b49387e49f10557c186c77",
    "jopt-simple-5.0.4.jar": "df26cc58f235f477db07f753ba5a3ab243ebe5789d9f89ecf68dd62ea9a66c28",
    "commons-math3-3.6.1.jar": "1e56d7b058d28b65abd256b8458e3885b674c1d588fa43cd7d1cbb9c7ef2b308",
}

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


def _is_hex(v: Any, length: int) -> bool:
    return isinstance(v, str) and len(v) == length and all(c in "0123456789abcdef" for c in v)


def _is_sha256(v: Any) -> bool:
    return _is_hex(v, 64)


def _req(cond: bool, msg: str) -> None:
    if not cond:
        raise VerificationError(msg)


def _req_int_eq(v: Any, expected: int, msg: str) -> None:
    _req(_is_int(v) and v == expected, f"{msg} (expected strict int {expected}, got {v!r})")


def _req_int_ge(v: Any, low: int, msg: str) -> int:
    _req(_is_int(v) and v >= low, f"{msg} (expected strict int >= {low}, got {v!r})")
    return int(v)


def _req_bool(v: Any, expected: bool, msg: str) -> None:
    _req(_is_bool(v) and v is expected, f"{msg} (expected strict bool {expected}, got {v!r})")


def _req_num_close(v: Any, expected: float, tol: float, msg: str) -> None:
    _req(_is_num(v) and abs(float(v) - expected) <= tol, f"{msg} (expected {expected}±{tol}, got {v!r})")


def _load_json(path: pathlib.Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise VerificationError(f"Failed to parse JSON {path}: {exc}") from exc
    _req(isinstance(data, dict), f"Top-level JSON must be object in {path}")
    return data


def _mean_or_none(vals: list[float | None]) -> float | None:
    clean = [v for v in vals if v is not None]
    return round(statistics.mean(clean), 3) if clean else None


def verify_l5(path: pathlib.Path) -> dict[str, Any]:
    d = _load_json(path)
    _req(d.get("schema_version") == "hotcoco.phase0c.l5.v1", "L5 schema_version mismatch")
    _req(d.get("sabotage_target") is None, f"L5 sabotage_target must be null, got {d.get('sabotage_target')!r}")
    _req(d.get("verdict") == "PASS", f"L5 verdict must be PASS, got {d.get('verdict')!r}")
    _req_int_ge(d.get("elapsed_ms"), 0, "L5 elapsed_ms invalid")
    disc = d.get("finite_model_disclaimer")
    _req(isinstance(disc, str) and "NOT" in disc and "zero-deadlock" in disc, "L5 finite_model_disclaimer missing or weakened")

    scenarios = d.get("scenarios")
    _req(isinstance(scenarios, list) and len(scenarios) == len(REQUIRED_L5_IDS), "L5 scenarios count mismatch")
    ids = [s.get("id") for s in scenarios if isinstance(s, dict)]
    _req(ids == REQUIRED_L5_IDS, f"L5 scenario IDs mismatch: {ids}")

    recomputed_passed = 0
    by_id: dict[str, dict[str, Any]] = {}
    for s in scenarios:
        _req(isinstance(s, dict), "L5 scenario entry not object")
        sid = s["id"]
        by_id[sid] = s
        _req_bool(s.get("sabotage_injected"), False, f"{sid}: sabotage_injected must be false")
        _req_bool(s.get("passed"), True, f"{sid}: passed must be true")
        _req_int_ge(s.get("elapsed_ms"), 0, f"{sid}: elapsed_ms invalid")
        b = s.get("broken_negative_control")
        sf = s.get("safe_positive_contract")
        _req(isinstance(b, dict), f"{sid}: broken_negative_control missing")
        _req(isinstance(sf, dict), f"{sid}: safe_positive_contract missing")
        _req_bool(b.get("caught"), True, f"{sid}: broken_negative_control.caught must be true")
        _req_bool(sf.get("passed"), True, f"{sid}: safe_positive_contract.passed must be true")
        recomputed_passed += 1

    _req_int_eq(d.get("total_scenarios"), 9, "L5 total_scenarios mismatch")
    _req_int_eq(d.get("passed_scenarios"), recomputed_passed, "L5 passed_scenarios mismatch")
    _req_int_eq(d.get("failed_scenarios"), 0, "L5 failed_scenarios mismatch")

    # L5_01
    s1b, s1s = by_id["L5_01_OWNERSHIP_AND_SINGLE_REGION_BINDING"]["broken_negative_control"], by_id["L5_01_OWNERSHIP_AND_SINGLE_REGION_BINDING"]["safe_positive_contract"]
    _req_bool(s1b.get("unchecked_cross_region_write_observed"), True, "L5_01 broken unchecked write")
    _req_bool(s1b.get("single_region_rebind_rejected"), True, "L5_01 broken single-region rebind")
    ops1 = _req_int_ge(s1s.get("ops_dispatched"), 100, "L5_01 ops_dispatched")
    _req_int_eq(s1s.get("r1_final_state"), ops1, "L5_01 r1_final_state")
    _req_int_eq(s1s.get("r2_final_state"), ops1 // 2, "L5_01 r2_final_state")
    _req_bool(s1s.get("cross_region_direct_mutation_blocked"), True, "L5_01 direct mutation guard")
    _req_bool(s1s.get("conservation_exact"), True, "L5_01 conservation_exact")

    # L5_02 (hardened atomic TOCTOU + orthogonal transient/wrong-owner/R1->R2->R1 ABA checks)
    s2b, s2s = by_id["L5_02_TOPOLOGY_HANDOFF_AND_STALE_GENERATION_FENCING"]["broken_negative_control"], by_id["L5_02_TOPOLOGY_HANDOFF_AND_STALE_GENERATION_FENCING"]["safe_positive_contract"]
    _req_int_ge(s2b.get("stale_or_transient_writes_observed"), 2, "L5_02 broken stale writes")
    _req_int_eq(s2b.get("corrupted_committed_value"), 30, "L5_02 broken corrupted value")
    _req_bool(s2b.get("toctou_cross_gen_commit_reproduced"), True, "L5_02 broken TOCTOU reproduction")
    _req_int_eq(s2b.get("toctou_corrupted_value"), 7, "L5_02 broken TOCTOU value")
    cyc2 = _req_int_ge(s2s.get("aba_handoff_cycles"), 10, "L5_02 aba_handoff_cycles")
    _req_int_eq(s2s.get("fresh_commits"), cyc2 * 2, "L5_02 fresh_commits")
    _req_int_eq(s2s.get("final_value"), cyc2 * 2, "L5_02 final_value")
    _req_int_eq(s2s.get("transient_rejections"), cyc2, "L5_02 transient_rejections")
    _req_int_eq(s2s.get("wrong_owner_only_rejections"), cyc2, "L5_02 wrong_owner_only_rejections")
    _req_int_eq(s2s.get("aba_same_owner_stale_generation_rejections"), cyc2, "L5_02 aba stale-gen rejections")
    _req_int_eq(s2s.get("concurrent_race_cross_gen_commits"), 0, "L5_02 concurrent_race_cross_gen_commits")
    _req_int_eq(s2s.get("stale_writes"), 0, "L5_02 stale_writes")

    # L5_03
    s3b, s3s = by_id["L5_03_SAME_QUEUE_SINGLE_CONSUMER_SELF_WAIT"]["broken_negative_control"], by_id["L5_03_SAME_QUEUE_SINGLE_CONSUMER_SELF_WAIT"]["safe_positive_contract"]
    _req_bool(s3b.get("self_wait_timeout_reproduced"), True, "L5_03 broken self-wait timeout")
    _req_bool(s3b.get("b_blocked_behind_a_until_timeout"), True, "L5_03 broken B blocked")
    tr3 = _req_int_ge(s3s.get("trials"), 50, "L5_03 trials")
    _req_int_eq(s3s.get("same_domain_self_wait_rejected_immediately"), tr3, "L5_03 immediate rejections")
    _req_int_eq(s3s.get("async_continuations_completed"), tr3, "L5_03 continuations")

    # L5_04
    s4b, s4s = by_id["L5_04_QUEUE_FULL_ABORT_VS_CALLER_RUNS_FIFO_INVERSION"]["broken_negative_control"], by_id["L5_04_QUEUE_FULL_ABORT_VS_CALLER_RUNS_FIFO_INVERSION"]["safe_positive_contract"]
    ord4 = s4b.get("observed_order")
    _req(isinstance(ord4, list) and len(ord4) == 3 and isinstance(ord4[0], str) and ord4[0].startswith("third@") and not ord4[0].endswith("@lane") and ord4[1] == "first@lane" and ord4[2] == "second@lane", "L5_04 broken FIFO inversion invalid")
    _req_bool(s4b.get("fifo_inversion_and_region_thread_leak_reproduced"), True, "L5_04 broken inversion flag")
    tr4 = _req_int_ge(s4s.get("trials"), 20, "L5_04 trials")
    _req_int_eq(s4s.get("strict_fifo_trials"), tr4, "L5_04 strict_fifo_trials")
    _req_int_eq(s4s.get("explicit_abort_rejections_caught"), tr4, "L5_04 explicit_abort_rejections_caught")
    _req_int_eq(s4s.get("region_thread_execution_leaks"), 0, "L5_04 region_thread_execution_leaks")
    _req_int_eq(s4s.get("unhandled_exception_leaks"), 0, "L5_04 unhandled_exception_leaks")

    # L5_05
    s5b, s5s = by_id["L5_05_COMPLETABLE_FUTURE_INLINE_REENTRANCY"]["broken_negative_control"], by_id["L5_05_COMPLETABLE_FUTURE_INLINE_REENTRANCY"]["safe_positive_contract"]
    paths5 = s5b.get("paths")
    _req(isinstance(paths5, dict), "L5_05 broken paths missing")
    for pkey in ("complete", "completeExceptionally", "cancel"):
        pd = paths5.get(pkey)
        _req(isinstance(pd, dict), f"L5_05 broken path {pkey} missing")
        _req_bool(pd.get("inline_on_caller_thread"), True, f"L5_05 {pkey} inline_on_caller_thread")
        _req_bool(pd.get("commit_lock_held_during_callback"), True, f"L5_05 {pkey} commit_lock_held")
        _req_bool(pd.get("ran_before_trigger_returned"), True, f"L5_05 {pkey} ran_before_trigger_returned")
    tr5 = _req_int_ge(s5s.get("trials_per_path"), 20, "L5_05 trials_per_path")
    _req_int_eq(s5s.get("total_callbacks_completed"), tr5 * 3, "L5_05 total_callbacks_completed")
    _req_int_eq(s5s.get("lock_held_violations"), 0, "L5_05 lock_held_violations")
    _req_int_eq(s5s.get("inline_during_commit_violations"), 0, "L5_05 inline_during_commit_violations")

    # L5_06
    s6b, s6s = by_id["L5_06_PDC_OFF_LOCK_CONVERSION_VS_IN_LOCK_ABBA"]["broken_negative_control"], by_id["L5_06_PDC_OFF_LOCK_CONVERSION_VS_IN_LOCK_ABBA"]["safe_positive_contract"]
    _req_bool(s6b.get("jvm_deadlock_detected"), True, "L5_06 broken jvm_deadlock_detected")
    _req_int_ge(s6b.get("deadlocked_thread_count"), 2, "L5_06 broken deadlocked_thread_count")
    _req_bool(s6b.get("cleanly_interrupted_and_joined"), True, "L5_06 broken cleanup")
    it6 = _req_int_ge(s6s.get("iterations_per_thread"), 100, "L5_06 iterations_per_thread")
    _req_int_eq(s6s.get("completed_ops"), it6 * 2, "L5_06 completed_ops")
    _req_int_eq(s6s.get("lock_held_during_converter_callbacks"), 0, "L5_06 lock_held_during_converter_callbacks")
    _req_bool(s6s.get("deadlock_occurred"), False, "L5_06 deadlock_occurred")

    # L5_07 (hardened per-region +10/-10 net balance & per-token final state audit)
    s7b, s7s = by_id["L5_07_TWO_REGION_REVERSE_CALLBACK_ABBA_VS_PLAN_DISPATCH"]["broken_negative_control"], by_id["L5_07_TWO_REGION_REVERSE_CALLBACK_ABBA_VS_PLAN_DISPATCH"]["safe_positive_contract"]
    _req_bool(s7b.get("jvm_deadlock_detected"), True, "L5_07 broken jvm_deadlock_detected")
    _req_int_ge(s7b.get("deadlocked_thread_count"), 2, "L5_07 broken deadlocked_thread_count")
    _req_bool(s7b.get("cleanly_interrupted_and_joined"), True, "L5_07 broken cleanup")
    plans7 = _req_int_eq(s7s.get("bidirectional_plans"), 200, "L5_07 bidirectional_plans") or 200
    exp_cancels7 = plans7 // 20
    exp_committed7 = plans7 - exp_cancels7
    _req_int_eq(s7s.get("compensated_cancels"), exp_cancels7, "L5_07 compensated_cancels")
    _req_int_eq(s7s.get("committed_tokens"), exp_committed7, "L5_07 committed_tokens")
    _req_int_eq(s7s.get("invalid_token_states"), 0, "L5_07 invalid_token_states")
    _req_int_eq(s7s.get("expected_r1_net"), 10, "L5_07 expected_r1_net")
    _req_int_eq(s7s.get("expected_r2_net"), -10, "L5_07 expected_r2_net")
    _req_int_eq(s7s.get("r1_final_net"), 10, "L5_07 r1_final_net")
    _req_int_eq(s7s.get("r2_final_net"), -10, "L5_07 r2_final_net")
    _req_int_eq(s7s.get("net_conservation_sum"), 0, "L5_07 net_conservation_sum")
    _req_bool(s7s.get("claims_cross_region_atomicity"), False, "L5_07 claims_cross_region_atomicity")

    # L5_08 (hardened real ShutdownAdmissionController + fenced disk commit store)
    s8b, s8s = by_id["L5_08_SHUTDOWN_DRAIN_DEPENDENT_EXECUTOR_AND_DIRTY_TIMEOUT"]["broken_negative_control"], by_id["L5_08_SHUTDOWN_DRAIN_DEPENDENT_EXECUTOR_AND_DIRTY_TIMEOUT"]["safe_positive_contract"]
    _req_int_ge(s8b.get("premature_executor_stop_lost_cleanup_writes"), 1, "L5_08 broken lost cleanup writes")
    _req_bool(s8b.get("drain_timed_out_but_masked_as_clean"), True, "L5_08 broken timeout masked clean")
    _req_int_eq(s8s.get("clean_drain_flushed_writes"), 1, "L5_08 clean_drain_flushed_writes")
    _req_int_eq(s8s.get("post_seal_admissions_rejected"), 1, "L5_08 post_seal_admissions_rejected")
    _req_int_eq(s8s.get("post_seal_executed"), 0, "L5_08 post_seal_executed")
    _req_bool(s8s.get("plugin_generation_revoked"), True, "L5_08 plugin_generation_revoked")
    _req(s8s.get("timeout_status") == "DIRTY_SHUTDOWN_ISOLATED", "L5_08 timeout_status must be DIRTY_SHUTDOWN_ISOLATED")
    _req_int_eq(s8s.get("dirty_disk_store_after_timeout"), 0, "L5_08 dirty_disk_store_after_timeout")
    _req_int_eq(s8s.get("post_timeout_fenced_writes_blocked"), 1, "L5_08 post_timeout_fenced_writes_blocked")

    # L5_09
    s9b, s9s = by_id["L5_09_LOGICAL_TICK_G_ASYNC_SCHEDULER_BRIDGE"]["broken_negative_control"], by_id["L5_09_LOGICAL_TICK_G_ASYNC_SCHEDULER_BRIDGE"]["safe_positive_contract"]
    for k in ("naive_negative_delay_clamped_to_1", "naive_period_zero_rejected_instead_of_1", "wall_clock_fired_during_global_pause", "stale_generation_callback_leaked_after_disable"):
        _req_bool(s9b.get(k), True, f"L5_09 broken.{k}")
    for k in ("paper_boundary_normalization_ok", "zero_delay_cutoff_and_one_shot_ok", "global_heartbeat_pause_stopped_G", "world_clock_pause_preserved_G_and_10tps_logical_ticks", "cancel_after_due_before_start_ok", "cancel_while_running_ok", "slow_repeat_overlap_tracked_ok", "plugin_disable_generation_fence_ok"):
        _req_bool(s9s.get(k), True, f"L5_09 safe.{k}")
    _req_int_ge(s9s.get("stale_callbacks_dropped"), 1, "L5_09 stale_callbacks_dropped")

    return {"component": "l5_concurrency", "verdict": "PASS", "recomputed_passed": 9}


def verify_l6_jmh(path: pathlib.Path) -> dict[str, Any]:
    d = _load_json(path)
    _req(d.get("schema_version") == "hotcoco.phase0c.l6_jmh_5group.v1", "L6 JMH schema_version mismatch")
    _req(_is_sha256(d.get("l6_bench_jar_sha256")), "L6 JMH l6_bench_jar_sha256 invalid")

    tc = d.get("jmh_toolchain")
    _req(isinstance(tc, dict) and tc.get("jmh_version") == "1.37", "JMH version must be 1.37")
    art_shas = tc.get("artifact_sha256")
    _req(isinstance(art_shas, dict), "JMH artifact_sha256 missing")
    for k, exp_sha in EXPECTED_JMH_TOOLCHAIN_SHAS.items():
        _req(art_shas.get(k) == exp_sha, f"JMH toolchain SHA-256 mismatch for {k}: got {art_shas.get(k)!r}")

    ws = d.get("workload_spec")
    _req(isinstance(ws, dict), "JMH workload_spec missing")
    _req_int_eq(ws.get("grid_size"), 1024, "JMH workload_spec.grid_size")
    _req(ws.get("seed_hex") == "0x2620C0C0CAFEBABEL", "JMH workload_spec.seed_hex mismatch")

    chk = d.get("checksum_preflight")
    _req(isinstance(chk, dict), "JMH checksum_preflight missing")
    _req_bool(chk.get("all_equal"), True, "JMH checksum_preflight.all_equal")
    vals = []
    for g in REQUIRED_JMH_GROUPS:
        _req(_is_int(chk.get(g)), f"JMH checksum for {g} must be strict int")
        vals.append(chk[g])
    _req(len(set(vals)) == 1, f"JMH checksums are not equal across 5 groups: {vals}")
    _req(vals[0] == EXPECTED_JMH_CHECKSUM, f"JMH checksum {vals[0]} != expected deterministic checksum {EXPECTED_JMH_CHECKSUM}")

    groups = d.get("groups")
    _req(isinstance(groups, dict), "JMH groups must be object")
    for g in REQUIRED_JMH_GROUPS:
        gd = groups.get(g)
        _req(isinstance(gd, dict), f"Missing JMH group {g}")
        forks = _req_int_ge(gd.get("forks"), 3, f"{g}: forks")
        iters = _req_int_ge(gd.get("measurement_iterations"), 5, f"{g}: measurement_iterations")
        raw_forks = gd.get("raw_fork_scores_ns_per_op")
        _req(isinstance(raw_forks, list) and len(raw_forks) == forks, f"{g}: raw_fork_scores length mismatch")
        flat: list[float] = []
        for fork_vals in raw_forks:
            _req(isinstance(fork_vals, list) and len(fork_vals) == iters, f"{g}: fork iteration count mismatch")
            for v in fork_vals:
                _req(_is_num(v) and float(v) > 0.0, f"{g}: non-positive or non-finite sample {v!r}")
                flat.append(float(v))
        recomp_mean = statistics.mean(flat)
        _req(_is_num(gd.get("score_ns_per_op")) and abs(float(gd["score_ns_per_op"]) - recomp_mean) <= max(1.0, recomp_mean * 0.01),
             f"{g}: reported score_ns_per_op {gd.get('score_ns_per_op')} diverges from raw mean {recomp_mean}")
        _req(_is_num(gd.get("score_error_999")) and float(gd["score_error_999"]) >= 0.0, f"{g}: invalid score_error_999")
        _req(_is_num(gd.get("gc_alloc_rate_norm_bytes_per_op")) and float(gd["gc_alloc_rate_norm_bytes_per_op"]) >= 0.0, f"{g}: invalid gc.alloc.rate.norm")
        _req(_is_num(gd.get("gc_alloc_rate_mb_per_sec")) and float(gd["gc_alloc_rate_mb_per_sec"]) >= 0.0, f"{g}: invalid gc.alloc.rate")
        _req(_is_num(gd.get("gc_count")) and float(gd["gc_count"]) >= 0.0, f"{g}: invalid gc_count")
        _req(_is_num(gd.get("gc_time_ms")) and float(gd["gc_time_ms"]) >= 0.0, f"{g}: invalid gc_time_ms")

    g1 = groups["g1RawHost"]
    g2 = groups["g2StaticDirect"]
    g3 = groups["g3MonomorphicSpi"]
    g4 = groups["g4MegamorphicSpi"]
    g5 = groups["g5BoxingAntipattern"]
    for name, gd in (("g1RawHost", g1), ("g2StaticDirect", g2), ("g3MonomorphicSpi", g3), ("g4MegamorphicSpi", g4)):
        _req(float(gd["gc_alloc_rate_norm_bytes_per_op"]) < 16.0, f"{name}: unexpected hot-path allocation {gd['gc_alloc_rate_norm_bytes_per_op']} B/op")
    _req(float(g5["gc_alloc_rate_norm_bytes_per_op"]) >= 1000.0, f"G5 negative control must allocate >= 1000 B/op, got {g5['gc_alloc_rate_norm_bytes_per_op']}")
    _req(float(g5["gc_count"]) > 0.0, "G5 negative control expected gc_count > 0")
    _req(float(g5["score_ns_per_op"]) > float(g1["score_ns_per_op"]) * 1.5, "G5 negative control must be >1.5x slower than G1")
    _req(float(g4["score_ns_per_op"]) > float(g3["score_ns_per_op"]) * 1.1, "G4 megamorphic SPI must be >1.1x slower than G3 monomorphic SPI")

    # Recompute ALL relative ratios from actual scores
    ratios = d.get("relative_ratios_vs_g1")
    _req(isinstance(ratios, dict), "Missing relative_ratios_vs_g1")
    _req_num_close(ratios.get("g2_vs_g1_time_ratio"), round(float(g2["score_ns_per_op"]) / float(g1["score_ns_per_op"]), 3), 0.002, "g2_vs_g1_time_ratio mismatch")
    _req_num_close(ratios.get("g3_vs_g1_time_ratio"), round(float(g3["score_ns_per_op"]) / float(g1["score_ns_per_op"]), 3), 0.002, "g3_vs_g1_time_ratio mismatch")
    _req_num_close(ratios.get("g3_vs_g2_time_ratio"), round(float(g3["score_ns_per_op"]) / float(g2["score_ns_per_op"]), 3), 0.002, "g3_vs_g2_time_ratio mismatch")
    _req_num_close(ratios.get("g4_vs_g3_megamorphic_penalty_ratio"), round(float(g4["score_ns_per_op"]) / float(g3["score_ns_per_op"]), 3), 0.002, "g4_vs_g3_megamorphic_penalty_ratio mismatch")
    _req_num_close(ratios.get("g5_vs_g1_boxing_penalty_ratio"), round(float(g5["score_ns_per_op"]) / float(g1["score_ns_per_op"]), 3), 0.002, "g5_vs_g1_boxing_penalty_ratio mismatch")

    # Verify real JIT PrintInlining content (not just non-empty list of junk strings!)
    jit = d.get("jit_inlining_proof")
    _req(isinstance(jit, dict), "Missing jit_inlining_proof")
    _req_bool(jit.get("g3_monomorphic_inlined_hot"), True, "jit_inlining_proof.g3_monomorphic_inlined_hot")
    _req_bool(jit.get("g4_megamorphic_virtual_call_failed_inline"), True, "jit_inlining_proof.g4_megamorphic_virtual_call_failed_inline")
    g3_lines = jit.get("g3_evidence_lines")
    g4_lines = jit.get("g4_evidence_lines")
    _req(isinstance(g3_lines, list) and len(g3_lines) >= 1 and all(isinstance(x, str) and x.strip() for x in g3_lines), "Missing G3 inlining lines")
    _req(isinstance(g4_lines, list) and len(g4_lines) >= 1 and all(isinstance(x, str) and x.strip() for x in g4_lines), "Missing G4 virtual call lines")
    _req(any("VanillaDecayRule::computeNeighborSignal" in ln and "inline (hot)" in ln for ln in g3_lines),
         "G3 PrintInlining lines lack VanillaDecayRule::computeNeighborSignal inline (hot) evidence")
    _req(any("RedstoneDecayRule::computeNeighborSignal" in ln and "failed to inline: virtual call" in ln for ln in g4_lines),
         "G4 PrintInlining lines lack RedstoneDecayRule::computeNeighborSignal failed to inline: virtual call evidence")

    return {"component": "l6_jmh_5group", "verdict": "PASS", "checksum": vals[0], "l6_bench_jar_sha256": d["l6_bench_jar_sha256"]}


def verify_allocation_probe(path: pathlib.Path) -> dict[str, Any]:
    d = _load_json(path)
    _req(d.get("schema_version") == "hotcoco.phase0c.l6_allocation_probe.v1", "Allocation probe schema_version mismatch")
    _req(_is_sha256(d.get("l6_bench_jar_sha256")), "Allocation probe l6_bench_jar_sha256 invalid")
    disc = d.get("single_object_scope_disclaimer")
    _req(isinstance(disc, str) and "MUST NOT" in disc, "Allocation probe disclaimer missing")

    off = d.get("coh_disabled")
    on = d.get("coh_enabled")
    _req(isinstance(off, dict), "coh_disabled missing")
    _req(isinstance(on, dict), "coh_enabled missing")
    _req_bool(off.get("compact_object_headers_enabled"), False, "coh_disabled flag")
    _req_bool(on.get("compact_object_headers_enabled"), True, "coh_enabled flag")

    for tag, rec, exp_bp, exp_v3 in (("coh_disabled", off, 24.0, 40.0), ("coh_enabled", on, 24.0, 32.0)):
        bp_arr = rec.get("block_pos_bytes_per_obj")
        v3_arr = rec.get("vec3_bytes_per_obj")
        _req(isinstance(bp_arr, list) and len(bp_arr) == 3 and all(_is_num(x) for x in bp_arr), f"{tag}: block_pos array invalid")
        _req(isinstance(v3_arr, list) and len(v3_arr) == 3 and all(_is_num(x) for x in v3_arr), f"{tag}: vec3 array invalid")
        bp_mean = statistics.mean(float(x) for x in bp_arr)
        v3_mean = statistics.mean(float(x) for x in v3_arr)
        _req_num_close(bp_mean, exp_bp, 0.05, f"{tag}: BlockPos mean")
        _req_num_close(rec.get("block_pos_mean_bytes"), bp_mean, 0.01, f"{tag}: BlockPos summary")
        _req_num_close(v3_mean, exp_v3, 0.05, f"{tag}: Vec3 mean")
        _req_num_close(rec.get("vec3_mean_bytes"), v3_mean, 0.01, f"{tag}: Vec3 summary")

    return {"component": "l6_allocation_probe", "verdict": "PASS", "l6_bench_jar_sha256": d["l6_bench_jar_sha256"]}


def verify_offset_ticks_baseline(path: pathlib.Path) -> dict[str, Any]:
    d = _load_json(path)
    _req(d.get("schema_version") == "hotcoco.phase0c.offset_ticks_baseline.v1", "offsetTicks schema_version mismatch")
    _req(d.get("u_outer_sha256") == EXPECTED_U_OUTER_SHA, "offsetTicks u_outer_sha256 mismatch")
    _req(d.get("u_inner_sha256") == EXPECTED_U_INNER_SHA, "offsetTicks u_inner_sha256 mismatch")
    _req(_is_sha256(d.get("l6_bench_jar_sha256")), "offsetTicks l6_bench_jar_sha256 invalid")
    _req_int_eq(d.get("expected_exit_code_on_unpatched_U"), 2, "offsetTicks expected_exit_code_on_unpatched_U")
    _req_int_eq(d.get("observed_exit_code"), 2, "offsetTicks observed_exit_code must be 2 on unpatched U")
    _req_bool(d.get("defect_reproduced"), True, "offsetTicks defect_reproduced")

    cases = d.get("cases")
    _req(isinstance(cases, list) and len(cases) == 3, "offsetTicks must have 3 cases (0, +7, -7)")
    by_off: dict[int, dict[str, Any]] = {}
    recomp_changes = 0
    recomp_inv = 0
    for c in cases:
        _req(isinstance(c, dict) and _is_int(c.get("offset")), "Invalid offsetTicks case")
        off = c["offset"]
        by_off[off] = c
        _req_int_eq(c.get("priority_levels_tested"), 7, f"offset {off}: priority_levels_tested")
        pc = _req_int_ge(c.get("priority_changes"), 0, f"offset {off}: priority_changes")
        _req(_is_bool(c.get("high_before_normal_inverted")), f"offset {off}: high_before_normal_inverted not bool")
        recomp_changes += pc
        if c["high_before_normal_inverted"]:
            recomp_inv += 1

    _req(set(by_off.keys()) == {0, 7, -7}, f"offsetTicks offsets must be {{0,7,-7}}, got {set(by_off.keys())}")
    # Verify exact dequeue labels & subTickOrder on every offset!
    c0 = by_off[0]
    _req_int_eq(c0.get("priority_changes"), 0, "offset 0 priority_changes")
    _req_bool(c0.get("high_before_normal_inverted"), False, "offset 0 inversion flag")
    _req(c0.get("budget1_first_out") == "HIGH_SECOND_INSERTED" and c0.get("budget1_second_out") == "NORMAL_FIRST_INSERTED",
         "offset 0 dequeue labels mismatch")
    _req_int_eq(c0.get("budget1_first_sub_tick_order"), 2, "offset 0 first sub_tick_order")
    _req_int_eq(c0.get("budget1_second_sub_tick_order"), 1, "offset 0 second sub_tick_order")

    for off in (7, -7):
        co = by_off[off]
        _req_int_eq(co.get("priority_changes"), 6, f"offset {off} priority_changes")
        _req_bool(co.get("high_before_normal_inverted"), True, f"offset {off} inversion flag")
        _req(co.get("budget1_first_out") == "NORMAL_FIRST_INSERTED" and co.get("budget1_second_out") == "HIGH_SECOND_INSERTED",
             f"offset {off} inverted dequeue labels mismatch")
        _req_int_eq(co.get("budget1_first_sub_tick_order"), 1, f"offset {off} first sub_tick_order")
        _req_int_eq(co.get("budget1_second_sub_tick_order"), 2, f"offset {off} second sub_tick_order")

    _req_int_eq(d.get("total_priority_changes"), recomp_changes, "total_priority_changes mismatch")
    _req_int_eq(d.get("total_priority_changes"), 12, "total_priority_changes != 12")
    _req_int_eq(d.get("total_order_inversions"), recomp_inv, "total_order_inversions mismatch")
    _req_int_eq(d.get("total_order_inversions"), 2, "total_order_inversions != 2")

    return {"component": "offset_ticks_baseline", "verdict": "PASS", "priority_changes": 12, "inversions": 2, "l6_bench_jar_sha256": d["l6_bench_jar_sha256"]}


def _recompute_group_summary(sessions: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "session_ids": [s["session_id"] for s in sessions],
        "session_count": len(sessions),
        "boot_seconds_mean": _mean_or_none([float(s["console"]["boot_seconds"]) for s in sessions]),
        "steady_state_mspt_mean": _mean_or_none([
            float(s["console"]["steady_state_mspt_mean"]) if s["console"]["steady_state_mspt_mean"] is not None else None
            for s in sessions
        ]),
        "steady_state_mspt_max": max(
            (float(s["console"]["steady_state_mspt_max"]) for s in sessions if s["console"]["steady_state_mspt_max"] is not None),
            default=None,
        ),
        "steady_state_lowest_tps_mean": _mean_or_none([float(s["console"]["steady_state_lowest_tps_mean"]) for s in sessions]),
        "steady_state_util_pct_mean": _mean_or_none([float(s["console"]["steady_state_util_pct_mean"]) for s in sessions]),
        "max_regions_observed": max(int(s["console"]["max_regions_observed"]) for s in sessions),
        "rss_mib_peak_mean": _mean_or_none([float(s["process_memory_and_threads"]["rss_mib_peak"]) for s in sessions]),
        "threads_peak_max": max(int(s["process_memory_and_threads"]["threads_peak"]) for s in sessions),
        "jfr_exec_samples_mean": _mean_or_none([float(s["jfr_steady_state"]["execution_samples_total"]) for s in sessions]),
        "jfr_region_samples_mean": _mean_or_none([float(s["jfr_steady_state"]["region_scheduler_thread_samples"]) for s in sessions]),
        "jfr_hotcoco_frame_samples_total": sum(int(s["jfr_steady_state"]["hotcoco_verify_frame_samples"]) for s in sessions),
        "jfr_alloc_sampled_mib_mean": _mean_or_none([float(s["jfr_steady_state"]["allocation_sampled_mib_total"]) for s in sessions]),
        "jfr_monitor_enter_events_total": sum(int(s["jfr_steady_state"]["monitor_enter_events_total"]) for s in sessions),
        "jfr_thread_park_events_total": sum(int(s["jfr_steady_state"]["thread_park_events_total"]) for s in sessions),
        "jfr_gc_sum_of_pauses_ms_mean": _mean_or_none([float(s["jfr_steady_state"]["gc_sum_of_pauses_ms"]) for s in sessions]),
        "jfr_gc_longest_pause_ms_max": max(float(s["jfr_steady_state"]["gc_longest_pause_ms"]) for s in sessions),
        "error_lines_total": sum(int(s["console"]["error_lines"]) for s in sessions),
        "fatal_lines_total": sum(int(s["console"]["fatal_lines"]) for s in sessions),
        "unloaded_position_warnings_total": sum(int(s["console"]["unloaded_position_warnings"]) for s in sessions),
    }


def _check_summary_match(actual: Any, expected: dict[str, Any], label: str) -> None:
    _req(isinstance(actual, dict), f"{label}: summary not object")
    for k, exp_v in expected.items():
        act_v = actual.get(k)
        if exp_v is None:
            _req(act_v is None, f"{label}.{k}: expected null, got {act_v!r}")
        elif isinstance(exp_v, list):
            _req(act_v == exp_v, f"{label}.{k}: mismatch {act_v!r} != {exp_v!r}")
        elif isinstance(exp_v, int) and not isinstance(exp_v, bool):
            _req_int_eq(act_v, exp_v, f"{label}.{k}")
        elif isinstance(exp_v, float):
            _req_num_close(act_v, exp_v, 0.005, f"{label}.{k}")


def verify_local_baseline(path: pathlib.Path) -> dict[str, Any]:
    d = _load_json(path)
    _req(d.get("schema_version") == "hotcoco.phase0c.l6_local_baseline.v1", "local baseline schema_version mismatch")
    _req(d.get("u_outer_sha256_unique") == [EXPECTED_U_OUTER_SHA], "local baseline u_outer_sha256_unique mismatch")
    _req(d.get("u_inner_sha256_unique") == [EXPECTED_U_INNER_SHA], "local baseline u_inner_sha256_unique mismatch")
    disc = d.get("capacity_disclaimer")
    _req(isinstance(disc, str) and "MUST NOT" in disc and "100/200/300" in disc, "local baseline capacity_disclaimer missing or weakened")

    notes = d.get("measurement_methodology_notes")
    _req(isinstance(notes, dict), "Missing measurement_methodology_notes")
    for nk in ("short_window_tps_overlap", "jfr_allocation_sample_weight_caveat", "monitor_vs_stampedlock_park_caveat"):
        _req(isinstance(notes.get(nk), str) and len(notes[nk].strip()) >= 40, f"measurement_methodology_notes.{nk} missing or too short")

    sessions = d.get("sessions")
    _req(isinstance(sessions, list) and len(sessions) == 8, "Expected 8 alternating sessions")
    _req_int_eq(d.get("session_count"), 8, "session_count != 8")

    order = d.get("alternating_execution_order")
    _req(order == [x[0] for x in REQUIRED_SESSION_ORDER], f"alternating_execution_order mismatch: {order}")

    by_bucket: dict[str, list[dict[str, Any]]] = {"U_idle": [], "T_idle": [], "U_load": [], "T_load": []}
    t_obs_shas: set[str] = set()
    t_exe_shas: set[str] = set()

    for s, (exp_id, exp_var, exp_wl, exp_idx) in zip(sessions, REQUIRED_SESSION_ORDER):
        _req(isinstance(s, dict), f"Session {exp_id} not object")
        _req(s.get("session_id") == exp_id and s.get("variant") == exp_var and s.get("workload") == exp_wl and _is_int(s.get("order_index")) and s["order_index"] == exp_idx,
             f"Session ordering/identity mismatch: expected {(exp_id, exp_var, exp_wl, exp_idx)}")
        _req(s.get("u_outer_sha256") == EXPECTED_U_OUTER_SHA and s.get("u_inner_sha256") == EXPECTED_U_INNER_SHA, f"{exp_id}: U SHA-256 mismatch")

        con = s.get("console")
        mem = s.get("process_memory_and_threads")
        jfr = s.get("jfr_steady_state")
        _req(isinstance(con, dict) and isinstance(mem, dict) and isinstance(jfr, dict), f"{exp_id}: missing sub-blocks")

        _req_int_eq(con.get("error_lines"), 0, f"{exp_id}: error_lines")
        _req_int_eq(con.get("fatal_lines"), 0, f"{exp_id}: fatal_lines")
        _req_int_eq(con.get("unloaded_position_warnings"), 0, f"{exp_id}: unloaded_position_warnings")
        _req_bool(con.get("folia_acf6733_banner_seen"), True, f"{exp_id}: folia banner")
        _req(_is_num(con.get("boot_seconds")) and float(con["boot_seconds"]) > 0.0, f"{exp_id}: boot_seconds")
        _req_int_ge(con.get("scheduler_threads"), 1, f"{exp_id}: scheduler_threads")

        # Recompute EVERY console TPS/MSPT/util/region aggregate directly from raw tps_reports[]!
        reps = con.get("tps_reports")
        _req(isinstance(reps, list) and len(reps) >= 3, f"{exp_id}: tps_reports must have >= 3 reports")
        _req_int_eq(con.get("tps_report_count"), len(reps), f"{exp_id}: tps_report_count mismatch")

        recomp_mspts: list[float] = []
        recomp_tps: list[float] = []
        recomp_utils: list[float] = []
        recomp_regs: list[int] = []
        max_chunks = 0
        max_entities = 0
        for r_i, rep in enumerate(reps):
            _req(isinstance(rep, dict), f"{exp_id}: tps_reports[{r_i}] not object")
            tr = _req_int_ge(rep.get("total_regions"), 0, f"{exp_id}: tps_reports[{r_i}].total_regions")
            recomp_regs.append(tr)
            _req(_is_num(rep.get("utilisation_pct")) and float(rep["utilisation_pct"]) >= 0.0, f"{exp_id}: tps_reports[{r_i}].utilisation_pct")
            recomp_utils.append(float(rep["utilisation_pct"]))
            _req(_is_num(rep.get("lowest_tps")) and _is_num(rep.get("median_tps")) and _is_num(rep.get("highest_tps")), f"{exp_id}: tps_reports[{r_i}] tps values")
            lt, mt, ht = float(rep["lowest_tps"]), float(rep["median_tps"]), float(rep["highest_tps"])
            _req(0.0 < lt <= mt + 1e-6 and mt <= ht + 1e-6 and ht <= 20.05, f"{exp_id}: tps_reports[{r_i}] tps ordering invalid ({lt}, {mt}, {ht})")
            recomp_tps.append(lt)
            rs = rep.get("regions_sampled")
            _req(isinstance(rs, list), f"{exp_id}: tps_reports[{r_i}].regions_sampled not list")
            if rs:
                r_mspts = []
                for rr in rs:
                    _req(isinstance(rr, dict) and _is_num(rr.get("mspt")) and float(rr["mspt"]) >= 0.0 and _is_num(rr.get("tps")) and float(rr["tps"]) > 0.0,
                         f"{exp_id}: tps_reports[{r_i}] invalid region sample")
                    r_mspts.append(float(rr["mspt"]))
                    if "chunks" in rr:
                        max_chunks = max(max_chunks, _req_int_ge(rr["chunks"], 0, f"{exp_id}: chunks"))
                    if "entities" in rr:
                        max_entities = max(max_entities, _req_int_ge(rr["entities"], 0, f"{exp_id}: entities"))
                recomp_mspts.append(max(r_mspts))

        _req(con.get("steady_state_mspt_samples") == recomp_mspts, f"{exp_id}: steady_state_mspt_samples diverges from raw tps_reports")
        _req_int_eq(con.get("max_regions_observed"), max(recomp_regs), f"{exp_id}: max_regions_observed diverges from raw tps_reports")
        _req_num_close(con.get("steady_state_util_pct_mean"), round(statistics.mean(recomp_utils), 3), 0.002, f"{exp_id}: util_pct_mean diverges from raw tps_reports")
        _req_num_close(con.get("steady_state_lowest_tps_mean"), round(statistics.mean(recomp_tps), 3), 0.002, f"{exp_id}: lowest_tps_mean diverges from raw tps_reports")
        _req_num_close(con.get("steady_state_lowest_tps_min"), round(min(recomp_tps), 3), 0.002, f"{exp_id}: lowest_tps_min diverges from raw tps_reports")
        if recomp_mspts:
            _req_num_close(con.get("steady_state_mspt_mean"), round(statistics.mean(recomp_mspts), 3), 0.002, f"{exp_id}: mspt_mean diverges from raw tps_reports")
            _req_num_close(con.get("steady_state_mspt_max"), round(max(recomp_mspts), 3), 0.002, f"{exp_id}: mspt_max diverges from raw tps_reports")
        else:
            _req(con.get("steady_state_mspt_mean") is None and con.get("steady_state_mspt_max") is None, f"{exp_id}: empty mspt_samples must have null mean/max")

        if exp_wl == "load":
            _req_int_ge(con.get("max_regions_observed"), 1, f"{exp_id}: load workload must observe >= 1 active Folia region")
            _req(_is_num(con.get("steady_state_mspt_mean")) and float(con["steady_state_mspt_mean"]) > 0.0, f"{exp_id}: load mspt_mean must be > 0")
            _req(max_chunks >= 25 and max_entities >= 8, f"{exp_id}: load workload expected >=25 chunks & >=8 entities")
        else:
            if con.get("max_regions_observed") == 0:
                _req(con.get("steady_state_mspt_mean") is None, f"{exp_id}: 0-region idle must have null mspt_mean")

        if exp_var == "U":
            _req_int_eq(con.get("plugins_initialized"), 0, f"{exp_id}: U must have 0 plugins")
            _req_bool(con.get("observer_enabled"), False, f"{exp_id}: U observer_enabled")
            _req_bool(con.get("executor_enabled"), False, f"{exp_id}: U executor_enabled")
            _req(s.get("observer_jar_sha256") is None and s.get("executor_jar_sha256") is None, f"{exp_id}: U must not carry plugin hashes")
            _req_int_eq(jfr.get("hotcoco_verify_frame_samples"), 0, f"{exp_id}: U must have 0 hotcoco JFR frames")
        else:
            _req_int_eq(con.get("plugins_initialized"), 2, f"{exp_id}: T must load 2 plugins")
            _req_bool(con.get("observer_enabled"), True, f"{exp_id}: T observer_enabled")
            _req_bool(con.get("executor_enabled"), True, f"{exp_id}: T executor_enabled")
            _req(s.get("observer_jar_sha256") == EXPECTED_OBSERVER_SHA, f"{exp_id}: T observer_jar_sha256 mismatch")
            _req(s.get("executor_jar_sha256") == EXPECTED_EXECUTOR_SHA, f"{exp_id}: T executor_jar_sha256 mismatch")
            t_obs_shas.add(s["observer_jar_sha256"])
            t_exe_shas.add(s["executor_jar_sha256"])

        # Process memory & threads consistency
        _req_int_ge(mem.get("sample_count"), 10, f"{exp_id}: rss sample_count")
        _req(_is_num(mem.get("rss_mib_min")) and _is_num(mem.get("rss_mib_mean")) and _is_num(mem.get("rss_mib_peak")), f"{exp_id}: rss metrics")
        _req(0.0 < float(mem["rss_mib_min"]) <= float(mem["rss_mib_mean"]) + 0.01 and float(mem["rss_mib_mean"]) <= float(mem["rss_mib_peak"]) + 0.01,
             f"{exp_id}: rss min/mean/peak ordering invalid")
        tmin = _req_int_ge(mem.get("threads_min"), 1, f"{exp_id}: threads_min")
        tpeak = _req_int_ge(mem.get("threads_peak"), tmin, f"{exp_id}: threads_peak")
        _req(_is_num(mem.get("threads_mean")) and tmin <= float(mem["threads_mean"]) <= tpeak + 0.01, f"{exp_id}: threads_mean out of bounds")

        # JFR internal consistency checks
        exec_tot = _req_int_ge(jfr.get("execution_samples_total"), 1, f"{exp_id}: execution_samples_total")
        reg_tot = _req_int_ge(jfr.get("region_scheduler_thread_samples"), 0, f"{exp_id}: region_scheduler_thread_samples")
        hc_tot = _req_int_ge(jfr.get("hotcoco_verify_frame_samples"), 0, f"{exp_id}: hotcoco_verify_frame_samples")
        _req(reg_tot <= exec_tot, f"{exp_id}: region_scheduler_thread_samples > execution_samples_total")
        _req(hc_tot <= exec_tot, f"{exp_id}: hotcoco_verify_frame_samples > execution_samples_total")
        _req_num_close(jfr.get("hotcoco_verify_frame_pct"), round(hc_tot * 100.0 / exec_tot, 3), 0.005, f"{exp_id}: hotcoco_verify_frame_pct mismatch")

        top_cpu = jfr.get("top_cpu_methods")
        _req(isinstance(top_cpu, list) and all(isinstance(m, dict) for m in top_cpu), f"{exp_id}: top_cpu_methods not list of objects")
        _req(sum(_req_int_ge(m.get("samples"), 1, f"{exp_id}: top_cpu samples") for m in top_cpu) <= exec_tot,
             f"{exp_id}: top_cpu_methods samples exceed execution_samples_total")
        for m in top_cpu:
            _req_num_close(m.get("pct"), round(m["samples"] * 100.0 / exec_tot, 2), 0.02, f"{exp_id}: top_cpu pct mismatch")

        top_reg = jfr.get("top_region_thread_methods")
        _req(isinstance(top_reg, list) and all(isinstance(m, dict) for m in top_reg), f"{exp_id}: top_region_thread_methods not list of objects")
        _req(sum(_req_int_ge(m.get("samples"), 1, f"{exp_id}: top_region samples") for m in top_reg) <= reg_tot,
             f"{exp_id}: top_region_thread_methods samples exceed region_scheduler_thread_samples")

        _req_int_ge(jfr.get("allocation_samples_total"), 0, f"{exp_id}: allocation_samples_total")
        _req(_is_num(jfr.get("allocation_sampled_mib_total")) and float(jfr["allocation_sampled_mib_total"]) >= 0.0, f"{exp_id}: allocation_sampled_mib_total")
        top_alloc = jfr.get("top_allocated_classes")
        _req(isinstance(top_alloc, list) and all(isinstance(a, dict) for a in top_alloc), f"{exp_id}: top_allocated_classes not list of objects")
        alloc_top_bytes = sum(_req_int_ge(a.get("sampled_bytes"), 0, f"{exp_id}: top_alloc bytes") for a in top_alloc)
        _req(alloc_top_bytes <= round(float(jfr["allocation_sampled_mib_total"]) * 1024 * 1024) + 2048,
             f"{exp_id}: top_allocated_classes bytes exceed allocation_sampled_mib_total")

        mon_tot = _req_int_ge(jfr.get("monitor_enter_events_total"), 0, f"{exp_id}: monitor_enter_events_total")
        _req(_is_num(jfr.get("monitor_enter_total_ms")) and float(jfr["monitor_enter_total_ms"]) >= 0.0, f"{exp_id}: monitor_enter_total_ms")
        top_mon = jfr.get("top_contended_monitors")
        _req(isinstance(top_mon, list) and all(isinstance(m, dict) for m in top_mon), f"{exp_id}: top_contended_monitors not list of objects")
        _req(sum(_req_int_ge(m.get("events"), 1, f"{exp_id}: mon events") for m in top_mon) <= mon_tot,
             f"{exp_id}: top_contended_monitors events exceed monitor_enter_events_total")
        mon_hs = jfr.get("tracked_upstream_monitor_hotspots")
        _req(isinstance(mon_hs, dict), f"{exp_id}: missing tracked_upstream_monitor_hotspots")
        for hn in ("PoiManager_villageDistanceTracker_530", "ThreadedRegionizer_291", "RegionFileStorage"):
            hd = mon_hs.get(hn)
            _req(isinstance(hd, dict), f"{exp_id}: missing monitor hotspot {hn}")
            hev = _req_int_ge(hd.get("events"), 0, f"{exp_id}: {hn}.events")
            _req(hev <= mon_tot, f"{exp_id}: {hn}.events > monitor_enter_events_total")
            _req(_is_num(hd.get("total_ms")) and 0.0 <= float(hd["total_ms"]) <= float(jfr["monitor_enter_total_ms"]) + 0.01,
                 f"{exp_id}: {hn}.total_ms out of bounds")

        park_tot = _req_int_ge(jfr.get("thread_park_events_total"), 0, f"{exp_id}: thread_park_events_total")
        _req(_is_num(jfr.get("thread_park_total_ms")) and float(jfr["thread_park_total_ms"]) >= 0.0, f"{exp_id}: thread_park_total_ms")
        top_park = jfr.get("top_parked_classes")
        _req(isinstance(top_park, list) and all(isinstance(p, dict) for p in top_park), f"{exp_id}: top_parked_classes not list of objects")
        _req(sum(_req_int_ge(p.get("events"), 1, f"{exp_id}: park events") for p in top_park) <= park_tot,
             f"{exp_id}: top_parked_classes events exceed thread_park_events_total")
        tp_hs = jfr.get("tracked_upstream_park_hotspots")
        _req(isinstance(tp_hs, dict) and isinstance(tp_hs.get("ThreadedRegionizer_StampedLock_291"), dict),
             f"{exp_id}: missing tracked_upstream_park_hotspots.ThreadedRegionizer_StampedLock_291")
        phd = tp_hs["ThreadedRegionizer_StampedLock_291"]
        pev = _req_int_ge(phd.get("events"), 0, f"{exp_id}: ThreadedRegionizer_StampedLock_291.events")
        _req(pev <= park_tot, f"{exp_id}: ThreadedRegionizer_StampedLock_291.events > thread_park_events_total")
        _req(_is_num(phd.get("total_ms")) and 0.0 <= float(phd["total_ms"]) <= float(jfr["thread_park_total_ms"]) + 0.01,
             f"{exp_id}: ThreadedRegionizer_StampedLock_291.total_ms out of bounds")

        _req_int_ge(jfr.get("gc_events_count"), 0, f"{exp_id}: gc_events_count")
        _req(_is_num(jfr.get("gc_sum_of_pauses_ms")) and float(jfr["gc_sum_of_pauses_ms"]) >= 0.0, f"{exp_id}: gc_sum_of_pauses_ms")
        _req(_is_num(jfr.get("gc_longest_pause_ms")) and 0.0 <= float(jfr["gc_longest_pause_ms"]) <= float(jfr["gc_sum_of_pauses_ms"]) + 0.01,
             f"{exp_id}: gc_longest_pause_ms > gc_sum_of_pauses_ms")

        by_bucket[f"{exp_var}_{exp_wl}"].append(s)

    _req(t_obs_shas == {EXPECTED_OBSERVER_SHA} and t_exe_shas == {EXPECTED_EXECUTOR_SHA}, "T plugin JAR hashes inconsistent across sessions")

    # Recompute ALL comparisons and deltas directly from raw sessions
    comps = d.get("comparisons")
    _req(isinstance(comps, dict), "Missing comparisons block")
    for wl in ("idle", "load"):
        c = comps.get(wl)
        _req(isinstance(c, dict), f"Missing comparison for {wl}")
        exp_u = _recompute_group_summary(by_bucket[f"U_{wl}"])
        exp_t = _recompute_group_summary(by_bucket[f"T_{wl}"])
        _check_summary_match(c.get("u_summary"), exp_u, f"comparisons.{wl}.u_summary")
        _check_summary_match(c.get("t_summary"), exp_t, f"comparisons.{wl}.t_summary")

        def chk_delta(field: str, tv: float | None, uv: float | None) -> None:
            if tv is None or uv is None:
                _req(c.get(field) is None, f"comparisons.{wl}.{field} must be null")
            else:
                _req_num_close(c.get(field), round(tv - uv, 3), 0.005, f"comparisons.{wl}.{field} mismatch")

        chk_delta("t_minus_u_boot_seconds", exp_t["boot_seconds_mean"], exp_u["boot_seconds_mean"])
        chk_delta("t_minus_u_util_pct_mean", exp_t["steady_state_util_pct_mean"], exp_u["steady_state_util_pct_mean"])
        chk_delta("t_minus_u_mspt_mean", exp_t["steady_state_mspt_mean"], exp_u["steady_state_mspt_mean"])
        chk_delta("t_minus_u_lowest_tps_mean", exp_t["steady_state_lowest_tps_mean"], exp_u["steady_state_lowest_tps_mean"])
        chk_delta("t_minus_u_rss_peak_mib", exp_t["rss_mib_peak_mean"], exp_u["rss_mib_peak_mean"])
        chk_delta("t_minus_u_alloc_sampled_weight_mib", exp_t["jfr_alloc_sampled_mib_mean"], exp_u["jfr_alloc_sampled_mib_mean"])
        chk_delta("t_minus_u_gc_pause_ms", exp_t["jfr_gc_sum_of_pauses_ms_mean"], exp_u["jfr_gc_sum_of_pauses_ms_mean"])
        _req_int_eq(c.get("t_hotcoco_verify_frame_samples_total"), exp_t["jfr_hotcoco_frame_samples_total"], f"comparisons.{wl}.t_hotcoco")
        _req_int_eq(c.get("u_hotcoco_verify_frame_samples_total"), exp_u["jfr_hotcoco_frame_samples_total"], f"comparisons.{wl}.u_hotcoco")

        if wl == "load":
            trend = c.get("short_window_per_poll_mspt_trend")
            _req(isinstance(trend, dict), "Missing load short_window_per_poll_mspt_trend")
            u_polls = [s["console"]["steady_state_mspt_samples"] for s in by_bucket["U_load"]]
            t_polls = [s["console"]["steady_state_mspt_samples"] for s in by_bucket["T_load"]]
            n_p = len(u_polls[0])
            _req(n_p >= 3 and all(len(p) == n_p for p in u_polls + t_polls), "load sessions must share equal poll length >= 3")
            exp_ut = [round(statistics.mean(p[i] for p in u_polls), 3) for i in range(n_p)]
            exp_tt = [round(statistics.mean(p[i] for p in t_polls), 3) for i in range(n_p)]
            exp_dt = [round(exp_tt[i] - exp_ut[i], 3) for i in range(n_p)]
            _req(trend.get("u_per_poll_mean_ms") == exp_ut, "load short_window u_per_poll_mean_ms mismatch")
            _req(trend.get("t_per_poll_mean_ms") == exp_tt, "load short_window t_per_poll_mean_ms mismatch")
            _req(trend.get("t_minus_u_per_poll_ms") == exp_dt, "load short_window t_minus_u_per_poll_ms mismatch")

    # Recompute tracked upstream monitor & park totals across all 8 sessions
    for agg_key, ses_key, hotspot_names in (
        ("tracked_upstream_monitor_hotspots_total", "tracked_upstream_monitor_hotspots",
         ("PoiManager_villageDistanceTracker_530", "ThreadedRegionizer_291", "RegionFileStorage")),
        ("tracked_upstream_park_hotspots_total", "tracked_upstream_park_hotspots",
         ("ThreadedRegionizer_StampedLock_291",)),
    ):
        agg = d.get(agg_key)
        _req(isinstance(agg, dict), f"Missing {agg_key}")
        for hn in hotspot_names:
            exp_ev = sum(int(s["jfr_steady_state"][ses_key][hn]["events"]) for s in sessions)
            exp_ms = round(sum(float(s["jfr_steady_state"][ses_key][hn]["total_ms"]) for s in sessions), 3)
            _req(isinstance(agg.get(hn), dict), f"{agg_key}.{hn} missing")
            _req_int_eq(agg[hn].get("events"), exp_ev, f"{agg_key}.{hn}.events")
            _req_num_close(agg[hn].get("total_ms"), exp_ms, 0.005, f"{agg_key}.{hn}.total_ms")

    return {"component": "l6_local_baseline", "verdict": "PASS", "sessions_verified": 8}


def _validate_source_evidence_list(iid: str, ev_list: Any) -> None:
    _req(isinstance(ev_list, list) and len(ev_list) >= 1, f"{iid}: source_evidence must be a non-empty list")
    for idx, entry in enumerate(ev_list):
        _req(isinstance(entry, dict), f"{iid}: source_evidence[{idx}] not object")
        if "repo" in entry and "commit_sha" in entry:
            _req(_is_hex(entry["commit_sha"], 40), f"{iid}: source_evidence[{idx}].commit_sha invalid")
            _req_bool(entry.get("is_ancestor_of_5d4f9bd0"), True, f"{iid}: source_evidence[{idx}].is_ancestor_of_5d4f9bd0 must be true")
        elif entry.get("absent_verified") is True:
            _req(isinstance(entry.get("file"), str) and entry["file"].strip() != "", f"{iid}: source_evidence[{idx}].file missing")
            _req(isinstance(entry.get("pattern"), str) and entry["pattern"].strip() != "", f"{iid}: source_evidence[{idx}].pattern missing")
            _req(entry.get("matches") == [], f"{iid}: absent_verified entry must have empty matches")
        else:
            _req(isinstance(entry.get("file"), str) and entry["file"].strip() != "", f"{iid}: source_evidence[{idx}].file missing")
            matches = entry.get("matches")
            _req(isinstance(matches, list) and len(matches) >= 1, f"{iid}: source_evidence[{idx}].matches must be non-empty")
            for m in matches:
                _req(isinstance(m, dict), f"{iid}: match entry not object")
                _req_int_ge(m.get("line"), 1, f"{iid}: match.line")
                _req(_is_hex(m.get("snippet_sha256"), 16), f"{iid}: match.snippet_sha256 invalid")
                _req(isinstance(m.get("excerpt"), str) and len(m["excerpt"].strip()) > 0, f"{iid}: match.excerpt empty")


def verify_26_3_audit(path: pathlib.Path, snapshot_path: pathlib.Path | None = None) -> dict[str, Any]:
    d = _load_json(path)
    _req(d.get("schema_version") == "hotcoco.phase0c.26_3_audit_ledger.v1", "audit ledger schema_version mismatch")
    _req(d.get("phase_0c_policy") == "AUDIT_ONLY_ZERO_UPSTREAM_PATCHES_APPLIED", "audit phase_0c_policy mismatch")
    repos = d.get("inspected_repositories")
    _req(isinstance(repos, dict), "Missing inspected_repositories")
    _req((repos.get("upstream_folia") or {}).get("head") == EXPECTED_FOLIA_HEAD and (repos.get("upstream_folia") or {}).get("clean") is True, "upstream_folia repo verification invalid")
    _req((repos.get("upstream_paper") or {}).get("head") == EXPECTED_PAPER_HEAD and (repos.get("upstream_paper") or {}).get("clean") is True, "upstream_paper repo verification invalid")

    snap_meta = d.get("github_metadata_snapshot")
    _req(isinstance(snap_meta, dict), "Missing github_metadata_snapshot provenance block")
    _req(_is_sha256(snap_meta.get("sha256")), "github_metadata_snapshot.sha256 invalid")
    _req_int_eq(snap_meta.get("issue_count"), 22, "github_metadata_snapshot.issue_count")
    _req_int_eq(snap_meta.get("commit_count"), 4, "github_metadata_snapshot.commit_count")
    _req(isinstance(snap_meta.get("captured_utc"), str) and len(snap_meta["captured_utc"].strip()) >= 10, "github_metadata_snapshot.captured_utc missing")
    if snapshot_path is not None and snapshot_path.exists():
        actual_snap_sha = hashlib.sha256(snapshot_path.read_bytes()).hexdigest()
        _req(snap_meta["sha256"] == actual_snap_sha, f"github_metadata_snapshot.sha256 {snap_meta['sha256']} != file hash {actual_snap_sha}")

    items = d.get("items")
    _req(isinstance(items, list) and len(items) == len(REQUIRED_AUDIT_IDS), f"audit item count mismatch: expected {len(REQUIRED_AUDIT_IDS)}")
    _req_int_eq(d.get("total_items"), len(REQUIRED_AUDIT_IDS), "audit total_items mismatch")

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

        # Strict upstream metadata check: reject 'unknown' or blank titles on all 22 GitHub items!
        if iid != "HOTCOCO-F1-OFFSET-TICKS":
            _req(it.get("upstream_state") in ("open", "closed"), f"{iid}: invalid upstream_state {it.get('upstream_state')!r} (unknown forbidden)")
            _req(isinstance(it.get("upstream_title"), str) and len(it["upstream_title"].strip()) > 0, f"{iid}: upstream_title empty")
            _req(isinstance(it.get("upstream_url"), str) and it["upstream_url"].startswith("https://github.com/PaperMC/Folia/"), f"{iid}: invalid upstream_url")
            if it["upstream_state"] == "open":
                _req(cls != "ALREADY_IN_26_2", f"{iid}: upstream OPEN issue cannot be classified ALREADY_IN_26_2")

        # Every defect/dedup item (all except feature proposal FOLIA-469) MUST carry verified source_evidence!
        if iid != "FOLIA-469":
            _validate_source_evidence_list(iid, it.get("source_evidence"))

        recomp_counts[cls] += 1
        if it["public_release_blocker"]:
            recomp_blockers.append(iid)

    _req(seen_ids == REQUIRED_AUDIT_IDS, f"audit IDs mismatch: {seen_ids}")
    _req(d.get("counts_by_classification") == recomp_counts, f"counts_by_classification mismatch: {d.get('counts_by_classification')} != {recomp_counts}")
    _req(d.get("public_release_blocker_ids") == recomp_blockers, "public_release_blocker_ids mismatch")

    # Domain-specific anchor & ancestry invariants
    for dedup_id in ("FOLIA-372", "FOLIA-393", "FOLIA-327"):
        _req(by_id[dedup_id]["classification"] == "ALREADY_IN_26_2", f"{dedup_id} must be ALREADY_IN_26_2")

    ev327 = by_id["FOLIA-327"]["source_evidence"]
    _req(any(e.get("commit_sha") == EXPECTED_PAPER_13616_SHA and e.get("is_ancestor_of_5d4f9bd0") is True for e in ev327),
         "FOLIA-327 missing verified Paper #13616 (8021488ef) Git ancestry proof")

    ev531 = by_id["FOLIA-531"]["source_evidence"]
    _req(any("drainOnePacket" in str(e.get("pattern", "")) for e in ev531) and
         any("executeSinglePacket" in str(e.get("pattern", "")) for e in ev531),
         "FOLIA-531 must anchor to drainOnePacket() + executeSinglePacket() (L5949-5968), not global connections list")

    ev441 = by_id["FOLIA-441"]["source_evidence"]
    _req(any(e.get("file") == "folia-server/paper-patches/features/0001-Region-Threading-Base.patch" and "Vec3" in str(e.get("pattern", "")) for e in ev441),
         "FOLIA-441 must anchor to CraftEntity.teleportAsync() Vec3.ZERO in paper-patches 0001")

    for req_blocker in ("FOLIA-454", "FOLIA-520", "FOLIA-554", "FOLIA-497", "FOLIA-536"):
        _req_bool(by_id[req_blocker].get("public_release_blocker"), True, f"{req_blocker} must retain public_release_blocker=true")

    f1 = by_id["HOTCOCO-F1-OFFSET-TICKS"]
    _req(f1["classification"] == "REPRODUCIBLE_IN_26_2", "HOTCOCO-F1-OFFSET-TICKS must be REPRODUCIBLE_IN_26_2")
    rpe = f1.get("runtime_probe_evidence") or {}
    _req_int_eq(rpe.get("exit_code"), 2, "HOTCOCO-F1-OFFSET-TICKS exit_code")
    _req_int_eq(rpe.get("total_priority_changes"), 12, "HOTCOCO-F1-OFFSET-TICKS total_priority_changes")
    _req_int_eq(rpe.get("total_order_inversions"), 2, "HOTCOCO-F1-OFFSET-TICKS total_order_inversions")

    return {"component": "audit_26_3_ledger", "verdict": "PASS", "counts": recomp_counts, "snapshot_sha256": snap_meta["sha256"]}


def main() -> None:
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)

    for name in ("l5", "l6-jmh", "l6-alloc", "offset-ticks", "l6-local", "audit-26-3"):
        sp = sub.add_parser(name)
        sp.add_argument("--input", required=True)
        if name == "audit-26-3":
            sp.add_argument("--snapshot", default="")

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
            snap_p = pathlib.Path(args.snapshot) if args.snapshot else None
            res = verify_26_3_audit(pathlib.Path(args.input), snapshot_path=snap_p)
        elif args.cmd == "all":
            ev = pathlib.Path(args.evidence_dir)
            r_l5 = verify_l5(ev / "l5-concurrency-results.json")
            r_jmh = verify_l6_jmh(ev / "l6-jmh-5group-results.json")
            r_alloc = verify_allocation_probe(ev / "l6-allocation-probe.json")
            r_off = verify_offset_ticks_baseline(ev / "offset-ticks-baseline-probe.json")
            r_loc = verify_local_baseline(ev / "l6-local-u-vs-t-baseline.json")
            snap_p = ev / "folia-upstream-metadata-snapshot.json"
            _req(snap_p.exists(), f"Missing frozen snapshot {snap_p}")
            r_aud = verify_26_3_audit(ev / "26.3-and-open-issues-audit.json", snapshot_path=snap_p)

            # Cross-artifact identity binding across all 3 L6 artifacts (and INPUT-MANIFEST.json if present)
            _req(r_jmh["l6_bench_jar_sha256"] == r_alloc["l6_bench_jar_sha256"] == r_off["l6_bench_jar_sha256"],
                 "l6_bench_jar_sha256 drift across JMH, AllocationProbe, and offsetTicks artifacts")
            manifest_p = ev / "INPUT-MANIFEST.json"
            if manifest_p.exists():
                mf = _load_json(manifest_p)
                anc = mf.get("immutable_upstream_anchors") or {}
                _req(anc.get("upstream_folia_commit") == EXPECTED_FOLIA_HEAD, "INPUT-MANIFEST upstream_folia_commit mismatch")
                _req(anc.get("upstream_paper_commit") == EXPECTED_PAPER_HEAD, "INPUT-MANIFEST upstream_paper_commit mismatch")
                _req(anc.get("baseline_U_outer_paperclip_sha256") == EXPECTED_U_OUTER_SHA, "INPUT-MANIFEST U outer SHA mismatch")
                _req(anc.get("baseline_U_inner_folia_26_2_sha256") == EXPECTED_U_INNER_SHA, "INPUT-MANIFEST U inner SHA mismatch")
                built = mf.get("phase0c_built_verification_artifacts_outside_git") or {}
                mf_l6_sha = (built.get("hotcoco-l6-bench.jar") or {}).get("sha256")
                _req(mf_l6_sha == r_jmh["l6_bench_jar_sha256"], "INPUT-MANIFEST hotcoco-l6-bench.jar SHA mismatch")
                t_plugs = mf.get("reused_phase0b_test_plugins_for_T_baseline") or {}
                _req(t_plugs.get("hotcoco-phase0b-observer.jar") == EXPECTED_OBSERVER_SHA, "INPUT-MANIFEST observer SHA mismatch")
                _req(t_plugs.get("hotcoco-phase0b-executor.jar") == EXPECTED_EXECUTOR_SHA, "INPUT-MANIFEST executor SHA mismatch")
                snap_mf = mf.get("frozen_github_metadata_snapshot") or {}
                if snap_mf:
                    _req(snap_mf.get("sha256") == r_aud["snapshot_sha256"], "INPUT-MANIFEST frozen snapshot SHA mismatch")

            res = {
                "schema_version": "hotcoco.phase0c.verify_all.v1",
                "verdict": "PASS",
                "components": [r_l5, r_jmh, r_alloc, r_off, r_loc, r_aud],
            }
        else:
            raise VerificationError(f"Unknown command: {args.cmd}")
        print(json.dumps(res, indent=2, ensure_ascii=False))
    except VerificationError as exc:
        print(json.dumps({"verdict": "FAIL", "error": str(exc)}, indent=2, ensure_ascii=False), file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
