#!/usr/bin/env python3
"""Automated 28-case positive & negative controls suite for Phase 0B verifiers & judges.

Enforces BOTH exact expected exit code (preventing rc=127 tool errors from masquerading
as valid rejections!) AND exact expected diagnostic substring across:
  - L1 JDK 25 bytecode architecture rules (live synthetic violating .class negative controls)
  - Vanilla 26.2 GameTest XML judge
  - Candidate T Natural-Run judge (16-tick gate, unready chunk, topology break, stale gen, trace mismatch, delay shift)
  - Bash log/hash/non-destructive sandbox helpers
  - Layer 1 OracleSelfCheckMain (22 Domain A/B/C & natural-run self-checks)
"""

import argparse
import json
import os
import subprocess
import sys
import tempfile


SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
JUDGE_PY = os.path.join(SCRIPT_DIR, "judge_phase0b_run.py")
VERIFY_SH = os.path.join(SCRIPT_DIR, "run_phase0b_verify.sh")


def make_valid_report(
    *,
    expected_outcome: str = "POSITIVE_SIGNAL_PASS",
    mode: str = "NATURAL_RUN_OBSERVED",
    readiness: bool = True,
    trigger: bool = True,
    input_sig: bool = True,
    valid_ticks: int = 16,
    topo_disc: bool = False,
    stall: bool = False,
    tick_lost: bool = False,
    dup_rej: bool = True,
    stale_rej: bool = True,
    output_det: bool = True,
    output_delay: int = 2,
    case_gen: int = 1,
    event_gen: int = 1,
    dup_seq: bool = False,
    fail_reason: str = "",
) -> dict:
    events = [
        {
            "run_id": "ctrl-run",
            "case_id": "repeater_case",
            "case_generation": event_gen,
            "seq": 1,
            "phase": "EXECUTOR_TRIGGER_START",
            "local_logical_tick": 100,
            "redstone_game_time": 100,
            "region_id": 1,
            "pos": [32, 100, 32],
            "block_id": "minecraft:test_block[mode=start]",
            "old_signal": 0,
            "new_signal": 15,
            "note": "START",
        },
        {
            "run_id": "ctrl-run",
            "case_id": "repeater_case",
            "case_generation": event_gen,
            "seq": 1 if dup_seq else 2,
            "phase": "REGION_TICK_END",
            "local_logical_tick": 100 + valid_ticks,
            "redstone_game_time": 100 + valid_ticks,
            "region_id": 1,
            "pos": [36, 100, 32],
            "block_id": "minecraft:test_block[mode=accept]",
            "old_signal": 15 if output_det else 0,
            "new_signal": 15 if output_det else 0,
            "note": "Window complete",
        },
    ]
    return {
        "schema_version": "hotcoco-phase0b-v1",
        "mode": mode,
        "run_id": "ctrl-run",
        "case_id": "repeater_case",
        "case_generation": case_gen,
        "expected_outcome": expected_outcome,
        "world_uid": "00000000-0000-0000-0000-000000000001",
        "initial_region_id": 1,
        "readiness_confirmed": readiness,
        "trigger_confirmed": trigger,
        "input_signal_observed": input_sig,
        "trigger_logical_tick_t0": 100,
        "trigger_redstone_time_t0": 100,
        "valid_logical_ticks_observed": valid_ticks,
        "min_required_logical_ticks": 16,
        "topology_discontinuity_detected": topo_disc,
        "region_stall_detected": stall,
        "tick_readiness_lost_detected": tick_lost,
        "duplicate_trigger_rejected": dup_rej,
        "stale_ack_rejected": stale_rej,
        "output_detected": output_det,
        "output_logical_tick": 100 + (1 if output_det else -1),
        "output_redstone_time": 100 + output_delay if output_det else -1,
        "output_delay_logical_ticks": 1 if output_det else -1,
        "output_delay_redstone_ticks": output_delay if output_det else -1,
        "observer_failure_reason": fail_reason,
        "events": events,
    }


def write_report_and_trace(td: str, name: str, rep: dict, drop_trace_line: bool = False) -> tuple[str, str]:
    rpath = os.path.join(td, f"{name}.report.json")
    tpath = os.path.join(td, f"{name}.trace.jsonl")
    with open(rpath, "w", encoding="utf-8") as f:
        json.dump(rep, f, indent=2)
    ev_list = rep["events"][:-1] if drop_trace_line else rep["events"]
    with open(tpath, "w", encoding="utf-8") as f:
        for ev in ev_list:
            f.write(json.dumps(ev) + "\n")
    return rpath, tpath


def compile_synthetic_java(td: str, sub: str, pkg_rel: str, cls_name: str, source: str, extra_cp: str = "") -> str:
    src_dir = os.path.join(td, f"src_{sub}", pkg_rel)
    cls_dir = os.path.join(td, f"cls_{sub}")
    os.makedirs(src_dir, exist_ok=True)
    os.makedirs(cls_dir, exist_ok=True)
    jfile = os.path.join(src_dir, f"{cls_name}.java")
    with open(jfile, "w", encoding="utf-8") as f:
        f.write(source)
    cmd = ["javac", "--release", "25", "-d", cls_dir]
    if extra_cp:
        cmd += ["-cp", extra_cp]
    cmd.append(jfile)
    subprocess.run(cmd, check=True, capture_output=True, text=True)
    return cls_dir


def run_bash_lib_case(snippet: str) -> subprocess.CompletedProcess:
    script = f'set -euo pipefail\nHOTCOCO_PHASE0B_LIB_ONLY=1 source "{VERIFY_SH}"\n{snippet}\n'
    return subprocess.run(["bash", "-c", script], capture_output=True, text=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--build-dir", required=True, help="Directory produced by build_phase0b_modules.sh")
    ap.add_argument("--out-json", default="")
    args = ap.parse_args()

    l1_jar = os.path.join(args.build_dir, "jars", "hotcoco-l1-rules.jar")
    spi_jar = os.path.join(args.build_dir, "jars", "hotcoco-spi.jar")
    oracle_jar = os.path.join(args.build_dir, "jars", "hotcoco-oracle.jar")
    spi_cls = os.path.join(args.build_dir, "classes", "spi")

    results = []
    all_ok = True

    def record(name: str, expected_rc: int, proc: subprocess.CompletedProcess, expected_substr: str = "") -> None:
        nonlocal all_ok
        combined = ((proc.stderr or "") + "\n" + (proc.stdout or "")).strip()
        rc_ok = proc.returncode == expected_rc
        substr_ok = (not expected_substr) or (expected_substr in combined)
        ok = rc_ok and substr_ok
        if not ok:
            all_ok = False
        lines = [ln for ln in (proc.stderr.strip() or proc.stdout.strip()).splitlines() if ln.strip()]
        msg = lines[-1] if lines else ""
        results.append(
            {
                "case": name,
                "expected_rc": expected_rc,
                "actual_rc": proc.returncode,
                "expected_diagnostic_substr": expected_substr,
                "control_ok": ok,
                "diagnostic": msg[:220],
            }
        )

    with tempfile.TemporaryDirectory(prefix="hotcoco-phase0b-controls-") as td:
        # Build minimal portable stubs so L1 bytecode negative controls work with zero external JARs
        stub_src = os.path.join(td, "stub_src")
        stub_cls = os.path.join(td, "stub_cls")
        os.makedirs(os.path.join(stub_src, "org", "bukkit", "block"), exist_ok=True)
        os.makedirs(os.path.join(stub_src, "io", "hotcoco", "verify", "observer"), exist_ok=True)
        os.makedirs(stub_cls, exist_ok=True)
        stubs = {
            os.path.join(stub_src, "org", "bukkit", "Bukkit.java"): "package org.bukkit; public final class Bukkit { public static Object getServer() { return null; } }\n",
            os.path.join(stub_src, "org", "bukkit", "Material.java"): "package org.bukkit; public enum Material { AIR }\n",
            os.path.join(stub_src, "org", "bukkit", "block", "Block.java"): "package org.bukkit.block; public interface Block { void setType(org.bukkit.Material m); }\n",
            os.path.join(stub_src, "io", "hotcoco", "verify", "observer", "Phase0BObserverPlugin.java"): "package io.hotcoco.verify.observer; public final class Phase0BObserverPlugin {}\n",
        }
        for p, content in stubs.items():
            with open(p, "w", encoding="utf-8") as f:
                f.write(content)
        subprocess.run(["javac", "--release", "25", "-d", stub_cls, *stubs.keys()], check=True, capture_output=True, text=True)

        # 01-04: Live compiled bytecode negative controls for L1ArchitectureAudit
        bad_l1_bukkit = compile_synthetic_java(
            td,
            "bad_bukkit",
            "io/hotcoco/spi",
            "BadBukkitLeak",
            "package io.hotcoco.spi;\npublic class BadBukkitLeak { public static Object leak() { return org.bukkit.Bukkit.getServer(); } }\n",
            extra_cp=stub_cls,
        )
        record(
            "01_neg_l1_layer1_references_bukkit",
            1,
            subprocess.run(
                ["java", "-cp", l1_jar, "io.hotcoco.verify.l1.L1ArchitectureAudit", "--layer1-dir", bad_l1_bukkit],
                capture_output=True,
                text=True,
            ),
            "references forbidden class org/bukkit/Bukkit",
        )

        bad_l1_sleep = compile_synthetic_java(
            td,
            "bad_sleep",
            "io/hotcoco/spi",
            "BadBlockingWait",
            "package io.hotcoco.spi;\npublic class BadBlockingWait { public static void block() throws Exception { Thread.sleep(1L); } }\n",
        )
        record(
            "02_neg_l1_layer1_calls_thread_sleep",
            1,
            subprocess.run(
                ["java", "-cp", l1_jar, "io.hotcoco.verify.l1.L1ArchitectureAudit", "--layer1-dir", bad_l1_sleep],
                capture_output=True,
                text=True,
            ),
            "calls forbidden blocking API java/lang/Thread#sleep",
        )

        bad_obs_mut = compile_synthetic_java(
            td,
            "bad_obs",
            "io/hotcoco/verify/observer",
            "BadMutatingObserver",
            "package io.hotcoco.verify.observer;\npublic class BadMutatingObserver { public static void mutate(org.bukkit.block.Block b) { b.setType(org.bukkit.Material.AIR); } }\n",
            extra_cp=stub_cls,
        )
        record(
            "03_neg_l1_observer_calls_setType",
            1,
            subprocess.run(
                [
                    "java",
                    "-cp",
                    l1_jar,
                    "io.hotcoco.verify.l1.L1ArchitectureAudit",
                    "--layer1-dir",
                    spi_cls,
                    "--observer-dir",
                    bad_obs_mut,
                ],
                capture_output=True,
                text=True,
            ),
            "calls forbidden world-mutating API org/bukkit/block/Block#setType",
        )

        bad_exec_cpl = compile_synthetic_java(
            td,
            "bad_exec",
            "io/hotcoco/verify/executor",
            "BadCoupledExecutor",
            "package io.hotcoco.verify.executor;\npublic class BadCoupledExecutor { public static Class<?> ref() { return io.hotcoco.verify.observer.Phase0BObserverPlugin.class; } }\n",
            extra_cp=stub_cls,
        )
        record(
            "04_neg_l1_executor_couples_to_observer_impl",
            1,
            subprocess.run(
                [
                    "java",
                    "-cp",
                    l1_jar,
                    "io.hotcoco.verify.l1.L1ArchitectureAudit",
                    "--layer1-dir",
                    spi_cls,
                    "--executor-dir",
                    bad_exec_cpl,
                ],
                capture_output=True,
                text=True,
            ),
            "directly couples to observer implementation",
        )

        # 05-09: Vanilla XML judge controls
        good_xml = os.path.join(td, "good.xml")
        with open(good_xml, "w", encoding="utf-8") as f:
            f.write('<testsuite name="gametest" tests="1" failures="0" errors="0" skipped="0"><testcase name="hotcoco:repeater_signal"/></testsuite>\n')
        record(
            "05_pos_vanilla_xml_valid_signal",
            0,
            subprocess.run(
                [sys.executable, JUDGE_PY, "vanilla", "--xml", good_xml, "--expected-tests", "1", "--expected-failures", "0", "--expected-test-substr", "repeater_signal"],
                capture_output=True,
                text=True,
            ),
            '"verdict": "PASS"',
        )
        record(
            "06_neg_vanilla_xml_missing_file",
            2,
            subprocess.run(
                [sys.executable, JUDGE_PY, "vanilla", "--xml", os.path.join(td, "nope.xml"), "--expected-tests", "1", "--expected-failures", "0"],
                capture_output=True,
                text=True,
            ),
            "required file missing",
        )
        zero_xml = os.path.join(td, "zero.xml")
        with open(zero_xml, "w", encoding="utf-8") as f:
            f.write('<testsuite name="gametest" tests="0" failures="0" errors="0" skipped="0"/>\n')
        record(
            "07_neg_vanilla_xml_zero_testcases",
            1,
            subprocess.run(
                [sys.executable, JUDGE_PY, "vanilla", "--xml", zero_xml, "--expected-tests", "1", "--expected-failures", "0"],
                capture_output=True,
                text=True,
            ),
            "expected 1 testcases",
        )
        wrong_name_xml = os.path.join(td, "wrong_name.xml")
        with open(wrong_name_xml, "w", encoding="utf-8") as f:
            f.write('<testsuite name="gametest" tests="1" failures="0" errors="0" skipped="0"><testcase name="other:wrong"/></testsuite>\n')
        record(
            "08_neg_vanilla_xml_wrong_test_name",
            1,
            subprocess.run(
                [sys.executable, JUDGE_PY, "vanilla", "--xml", wrong_name_xml, "--expected-tests", "1", "--expected-failures", "0", "--expected-test-substr", "repeater_signal"],
                capture_output=True,
                text=True,
            ),
            "missing expected substring",
        )
        fail_xml = os.path.join(td, "fail.xml")
        with open(fail_xml, "w", encoding="utf-8") as f:
            f.write('<testsuite name="gametest" tests="1" failures="1" errors="0" skipped="0"><testcase name="hotcoco:repeater_signal"><failure message="boom"/></testcase></testsuite>\n')
        record(
            "09_neg_vanilla_xml_unexpected_failure",
            1,
            subprocess.run(
                [sys.executable, JUDGE_PY, "vanilla", "--xml", fail_xml, "--expected-tests", "1", "--expected-failures", "0"],
                capture_output=True,
                text=True,
            ),
            "unexpected Vanilla GameTest counts",
        )

        # 10-23: Candidate T Natural-Run Judge Controls
        r10, t10 = write_report_and_trace(td, "c10", make_valid_report())
        record(
            "10_pos_candidate_t_valid_positive_delay2",
            0,
            subprocess.run(
                [sys.executable, JUDGE_PY, "candidate-t", "--report", r10, "--trace", t10, "--expected-verdict", "PASS", "--expected-redstone-delay-ticks", "2", "--require-guard-proofs"],
                capture_output=True,
                text=True,
            ),
            '"actual_verdict": "PASS"',
        )
        r11, t11 = write_report_and_trace(
            td, "c11", make_valid_report(expected_outcome="NEGATIVE_BROKEN_REJECT", output_det=False, output_delay=-1)
        )
        record(
            "11_pos_candidate_t_valid_negative_16ticks",
            0,
            subprocess.run(
                [sys.executable, JUDGE_PY, "candidate-t", "--report", r11, "--trace", t11, "--expected-verdict", "FAIL_BROKEN_CIRCUIT_REJECTED", "--require-guard-proofs"],
                capture_output=True,
                text=True,
            ),
            '"actual_verdict": "FAIL_BROKEN_CIRCUIT_REJECTED"',
        )

        cand_neg_cases = [
            ("12_neg_candidate_t_mislabeled_controlled_stepping", make_valid_report(mode="CONTROLLED_STEPPING"), "PASS", -1, False, False, "Invalid mode"),
            ("13_neg_candidate_t_unready_chunk_not_negative_pass", make_valid_report(expected_outcome="NEGATIVE_BROKEN_REJECT", readiness=False, output_det=False), "FAIL_BROKEN_CIRCUIT_REJECTED", -1, False, False, "got INFRASTRUCTURE_FAILURE"),
            ("14_neg_candidate_t_interrupted_15_ticks_not_negative_pass", make_valid_report(expected_outcome="NEGATIVE_BROKEN_REJECT", valid_ticks=15, output_det=False), "FAIL_BROKEN_CIRCUIT_REJECTED", -1, False, False, "got INFRASTRUCTURE_FAILURE"),
            ("15_neg_candidate_t_unproven_input_not_negative_pass", make_valid_report(expected_outcome="NEGATIVE_BROKEN_REJECT", input_sig=False, output_det=False), "FAIL_BROKEN_CIRCUIT_REJECTED", -1, False, False, "got INFRASTRUCTURE_FAILURE"),
            ("16_neg_candidate_t_topology_discontinuity", make_valid_report(expected_outcome="NEGATIVE_BROKEN_REJECT", topo_disc=True, output_det=False), "FAIL_BROKEN_CIRCUIT_REJECTED", -1, False, False, "got INFRASTRUCTURE_FAILURE"),
            ("17_neg_candidate_t_region_stall", make_valid_report(expected_outcome="NEGATIVE_BROKEN_REJECT", stall=True, output_det=False), "FAIL_BROKEN_CIRCUIT_REJECTED", -1, False, False, "got INFRASTRUCTURE_FAILURE"),
            ("18_neg_candidate_t_tick_readiness_lost", make_valid_report(expected_outcome="NEGATIVE_BROKEN_REJECT", tick_lost=True, output_det=False), "FAIL_BROKEN_CIRCUIT_REJECTED", -1, False, False, "got INFRASTRUCTURE_FAILURE"),
            ("19_neg_candidate_t_stale_generation_event", make_valid_report(case_gen=2, event_gen=1), "PASS", 2, False, False, "got INFRASTRUCTURE_FAILURE"),
            ("20_neg_candidate_t_nonmonotonic_event_seq", make_valid_report(dup_seq=True), "PASS", 2, False, False, "got INFRASTRUCTURE_FAILURE"),
            ("21_neg_candidate_t_trace_jsonl_line_count_mismatch", make_valid_report(), "PASS", 2, False, True, "trace JSONL line count"),
            ("22_neg_candidate_t_positive_delay_shift_3_ticks", make_valid_report(output_delay=3), "PASS", 2, False, False, "Positive redstone delay mismatch"),
            ("23_neg_candidate_t_missing_guard_proofs", make_valid_report(dup_rej=False), "PASS", 2, True, False, "duplicate_trigger_rejected"),
        ]
        for cname, rep, exp_v, exp_d, req_g, drop_t, substr in cand_neg_cases:
            rp, tp = write_report_and_trace(td, cname, rep, drop_trace_line=drop_t)
            cmd = [sys.executable, JUDGE_PY, "candidate-t", "--report", rp, "--trace", tp, "--expected-verdict", exp_v]
            if exp_d >= 0:
                cmd += ["--expected-redstone-delay-ticks", str(exp_d)]
            if req_g:
                cmd.append("--require-guard-proofs")
            record(cname, 1, subprocess.run(cmd, capture_output=True, text=True), substr)

        # 24-27: Bash helper & sandbox non-destructive controls
        log_err = os.path.join(td, "err.console.log")
        with open(log_err, "w", encoding="utf-8") as f:
            f.write("[12:00:00 INFO]: ok\n[12:00:01 ERROR]: boom\n")
        record(
            "24_neg_bash_log_contains_ERROR",
            1,
            run_bash_lib_case(f'assert_no_error_logs "{log_err}"'),
            "found ERROR/FATAL entries",
        )

        unreadable = os.path.join(td, "unreadable.console.log")
        with open(unreadable, "w", encoding="utf-8") as f:
            f.write("[12:00:00 INFO]: ok\n")
        os.chmod(unreadable, 0o000)
        try:
            record(
                "25_neg_bash_log_unreadable_rc2",
                2,
                run_bash_lib_case(f'assert_no_error_logs "{unreadable}"'),
                "required file is not readable",
            )
        finally:
            os.chmod(unreadable, 0o600)

        fake_jar = os.path.join(td, "fake.jar")
        with open(fake_jar, "wb") as f:
            f.write(b"fake")
        record(
            "26_neg_bash_jar_sha256_mismatch",
            1,
            run_bash_lib_case(
                f'verify_file_sha256 "{fake_jar}" "0b9026c1dabf8da468c660b7b86901d57699b2772b0bb3ebc84e3ff79a39bdb7" "test-u"'
            ),
            "SHA-256 mismatch",
        )

        nonempty = os.path.join(td, "nonempty_sandbox")
        os.makedirs(nonempty, exist_ok=True)
        with open(os.path.join(nonempty, "keep.txt"), "w", encoding="utf-8") as f:
            f.write("keep")
        record(
            "27_neg_bash_refuse_overwrite_nonempty_sandbox",
            1,
            subprocess.run(["bash", VERIFY_SH, fake_jar, fake_jar, td, nonempty, "25576"], capture_output=True, text=True),
            "already exists and is non-empty",
        )

        # 28: Layer 1 Oracle 22-case self-check positive control
        record(
            "28_pos_layer1_oracle_22_selfchecks",
            0,
            subprocess.run(["java", "-cp", f"{spi_jar}:{oracle_jar}", "io.hotcoco.oracle.OracleSelfCheckMain"], capture_output=True, text=True),
            '"all_passed": true',
        )

    summary = {
        "total_controls": len(results),
        "passed_controls": sum(1 for r in results if r["control_ok"]),
        "all_controls_passed": all_ok,
        "cases": results,
    }
    text = json.dumps(summary, indent=2, ensure_ascii=False)
    print(text)
    if args.out_json:
        os.makedirs(os.path.dirname(os.path.abspath(args.out_json)), exist_ok=True)
        with open(args.out_json, "w", encoding="utf-8") as f:
            f.write(text + "\n")
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
