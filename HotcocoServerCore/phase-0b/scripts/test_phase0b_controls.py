#!/usr/bin/env python3
"""Automated 50-case positive & negative controls suite for Phase 0B-R1 verifiers & judges.

Cross-platform (Linux + Windows): uses os.pathsep for JVM classpaths and platform-aware
unreadable-file simulation. Enforces BOTH exact expected exit code (preventing rc=127
tool errors from masquerading as valid rejections!) AND exact expected diagnostic substring across:
  - L1 JDK 25 bytecode architecture rules (8 controls: R1-R4 incl. field-only, Future.get, World.setTime)
  - Vanilla 26.2 GameTest judge (10 controls: positive, broken, B1 no-input/missing-LOG/short-window/non-timeout)
  - Candidate T Natural-Run judge (22 controls: all original + all 7 Astra B2 tampering mutations + receipt gate)
  - L2 Inventory collector (5 controls: valid + all 4 Astra B4 mutations: failed/zero/inflated-777/contradictory-cmds)
  - Bash helper & non-destructive sandbox guards (4 controls)
  - Layer 1 OracleSelfCheckMain (1 control executing all 28 Domain A/B/C & natural-run Java self-checks)
"""

import argparse
import ctypes
import json
import os
import subprocess
import sys
import tempfile


SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
JUDGE_PY = os.path.join(SCRIPT_DIR, "judge_phase0b_run.py")
COLLECT_L2_PY = os.path.join(SCRIPT_DIR, "collect_l2_inventory.py")
GEN_DATAPACK_PY = os.path.join(SCRIPT_DIR, "generate_vanilla_datapack.py")
VERIFY_SH = os.path.join(SCRIPT_DIR, "run_phase0b_verify.sh")

EXPECTED_DISABLED_CMDS = (
    "test", "tick", "datapack", "debug", "function", "loot",
    "reload", "return", "schedule", "scoreboard", "spectate",
    "spreadplayers", "tag", "team", "teammsg", "trigger", "perf", "save-all",
)


def make_full_report_and_receipt(
    *,
    expected_outcome: str = "POSITIVE_SIGNAL_PASS",
    mode: str = "NATURAL_RUN_OBSERVED",
    readiness: bool = True,
    trigger: bool = True,
    input_sig: bool = True,
    summary_valid_ticks: int = 16,
    actual_tick_events: int = 16,
    topo_disc: bool = False,
    stall: bool = False,
    tick_lost: bool = False,
    dup_rej: bool = True,
    stale_rej: bool = True,
    output_det: bool = True,
    output_logical_delay: int = 1,
    output_redstone_delay: int = 2,
    summary_logical_delay: int | None = None,
    summary_redstone_delay: int | None = None,
    case_gen: int = 1,
    event_gen: int = 1,
    dup_seq: bool = False,
    fail_reason: str = "",
    last_event_region_id: int = 1,
    inject_accept15_last_neg: bool = False,
    keep_only_start: bool = False,
    real_trigger_invocations: int = 1,
    second_blocked: bool = True,
    stale_gen_blocked: bool = True,
) -> tuple[dict, dict]:
    events = []
    seq = 1
    if not keep_only_start:
        if input_sig:
            events.append(
                {
                    "run_id": "ctrl-run",
                    "case_id": "repeater_case",
                    "case_generation": event_gen,
                    "seq": seq,
                    "phase": "IN_TICK_REDSTONE_EDGE",
                    "local_logical_tick": 100,
                    "redstone_game_time": 100,
                    "region_id": 1,
                    "pos": [33, 100, 32],
                    "block_id": "minecraft:redstone_wire",
                    "old_signal": 0,
                    "new_signal": 15,
                    "note": "BlockRedstoneEvent",
                }
            )
            seq += 1
    if trigger:
        events.append(
            {
                "run_id": "ctrl-run",
                "case_id": "repeater_case",
                "case_generation": event_gen,
                "seq": seq,
                "phase": "EXECUTOR_TRIGGER_START",
                "local_logical_tick": 100,
                "redstone_game_time": 100,
                "region_id": 1,
                "pos": [32, 100, 32],
                "block_id": "minecraft:test_block[mode=start]",
                "old_signal": 0,
                "new_signal": 15,
                "note": "START",
            }
        )
        seq += 1

    if not keep_only_start:
        for t in range(1, actual_tick_events + 1):
            reg = last_event_region_id if t == actual_tick_events else 1
            lit_now = (output_det and t >= output_logical_delay) or (inject_accept15_last_neg and t == actual_tick_events)
            lit_prev = output_det and t > output_logical_delay
            ev_seq = 1 if (dup_seq and t == 1) else seq
            red_time = (100 + output_redstone_delay) if (output_det and t == output_logical_delay) else (101 + t)
            events.append(
                {
                    "run_id": "ctrl-run",
                    "case_id": "repeater_case",
                    "case_generation": event_gen,
                    "seq": ev_seq,
                    "phase": "REGION_TICK_END",
                    "local_logical_tick": 100 + t,
                    "redstone_game_time": red_time,
                    "region_id": reg,
                    "pos": [36, 100, 32],
                    "block_id": "minecraft:test_block[mode=accept]",
                    "old_signal": 15 if lit_prev else 0,
                    "new_signal": 15 if lit_now else 0,
                    "note": f"Tick {t}/{actual_tick_events}",
                }
            )
            seq += 1

    sum_log_d = output_logical_delay if summary_logical_delay is None else summary_logical_delay
    sum_red_d = output_redstone_delay if summary_redstone_delay is None else summary_redstone_delay

    rep = {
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
        "valid_logical_ticks_observed": summary_valid_ticks,
        "min_required_logical_ticks": 16,
        "topology_discontinuity_detected": topo_disc,
        "region_stall_detected": stall,
        "tick_readiness_lost_detected": tick_lost,
        "duplicate_trigger_rejected": dup_rej,
        "stale_ack_rejected": stale_rej,
        "output_detected": output_det,
        "output_logical_tick": (100 + output_logical_delay) if output_det else -1,
        "output_redstone_time": (100 + output_redstone_delay) if output_det else -1,
        "output_delay_logical_ticks": sum_log_d if output_det else -1,
        "output_delay_redstone_ticks": sum_red_d if output_det else -1,
        "observer_failure_reason": fail_reason,
        "events": events,
    }
    receipt = {
        "run_id": "ctrl-run",
        "case_id": "repeater_case",
        "case_generation": case_gen,
        "scenario": "POSITIVE_REPEATER" if expected_outcome == "POSITIVE_SIGNAL_PASS" else "NEGATIVE_BROKEN",
        "readiness_confirmed": readiness,
        "trigger_ack_accepted": trigger,
        "duplicate_trigger_rejected": dup_rej,
        "stale_ack_rejected": stale_rej,
        "real_trigger_invocations": real_trigger_invocations,
        "second_trigger_blocked_before_side_effect": second_blocked,
        "stale_gen_trigger_blocked_before_side_effect": stale_gen_blocked,
        "note": "control-receipt",
    }
    return rep, receipt


def write_t_artifacts(
    td: str,
    name: str,
    rep: dict,
    receipt: dict,
    *,
    drop_trace_line: bool = False,
    invalid_trace_lines: int = 0,
) -> tuple[str, str, str]:
    rpath = os.path.join(td, f"{name}.report.json")
    tpath = os.path.join(td, f"{name}.trace.jsonl")
    cpath = os.path.join(td, f"{name}.receipt.json")
    with open(rpath, "w", encoding="utf-8") as f:
        json.dump(rep, f, indent=2)
    with open(cpath, "w", encoding="utf-8") as f:
        json.dump(receipt, f, indent=2)
    if invalid_trace_lines > 0:
        with open(tpath, "w", encoding="utf-8") as f:
            for i in range(invalid_trace_lines):
                f.write(f"{{not-valid-json-line-{i}\n")
    else:
        ev_list = rep["events"][:-1] if drop_trace_line else rep["events"]
        with open(tpath, "w", encoding="utf-8") as f:
            for ev in ev_list:
                f.write(json.dumps(ev) + "\n")
    return rpath, tpath, cpath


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
    verify_posix = VERIFY_SH.replace("\\", "/")
    script = f'set -euo pipefail\nHOTCOCO_PHASE0B_LIB_ONLY=1 source "{verify_posix}"\n{snippet}\n'
    return subprocess.run(["bash", "-c", script], capture_output=True, text=True)


def make_fake_l2_workspace(td: str, name: str, api_xml: str, srv_xml: str, cmds_override: dict | None = None) -> tuple[str, str, str]:
    root = os.path.join(td, f"l2_{name}")
    api_dir = os.path.join(root, "folia-api", "build", "test-results", "test")
    srv_dir = os.path.join(root, "folia-server", "build", "test-results", "test")
    os.makedirs(api_dir, exist_ok=True)
    os.makedirs(srv_dir, exist_ok=True)
    with open(os.path.join(api_dir, "TEST-api.xml"), "w", encoding="utf-8") as f:
        f.write(api_xml)
    with open(os.path.join(srv_dir, "TEST-srv.xml"), "w", encoding="utf-8") as f:
        f.write(srv_xml)
    cmds = {c: False for c in EXPECTED_DISABLED_CMDS}
    cmd_json = {
        "checked_commands_count": len(EXPECTED_DISABLED_CMDS),
        "disabled_absent_count": len(EXPECTED_DISABLED_CMDS),
        "all_expected_folia_disabled_commands_absent": True,
        "command_registered_in_root": cmds,
    }
    if cmds_override:
        cmd_json["command_registered_in_root"].update(cmds_override)
    cpath = os.path.join(td, f"l2_{name}_cmds.json")
    with open(cpath, "w", encoding="utf-8") as f:
        json.dump(cmd_json, f, indent=2)
    opath = os.path.join(td, f"l2_{name}_out.json")
    return root, cpath, opath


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

    with tempfile.TemporaryDirectory(prefix="hotcoco-phase0b-r1-controls-") as td:
        # Build minimal portable stubs so L1 bytecode negative controls work with zero external JARs
        stub_src = os.path.join(td, "stub_src")
        stub_cls = os.path.join(td, "stub_cls")
        os.makedirs(os.path.join(stub_src, "org", "bukkit", "block"), exist_ok=True)
        os.makedirs(os.path.join(stub_src, "io", "hotcoco", "verify", "observer"), exist_ok=True)
        os.makedirs(stub_cls, exist_ok=True)
        stubs = {
            os.path.join(stub_src, "org", "bukkit", "Bukkit.java"): "package org.bukkit; public final class Bukkit { public static Object getServer() { return null; } }\n",
            os.path.join(stub_src, "org", "bukkit", "World.java"): "package org.bukkit; public interface World { void setTime(long time); }\n",
            os.path.join(stub_src, "org", "bukkit", "Material.java"): "package org.bukkit; public enum Material { AIR }\n",
            os.path.join(stub_src, "org", "bukkit", "block", "Block.java"): "package org.bukkit.block; public interface Block { void setType(org.bukkit.Material m); }\n",
            os.path.join(stub_src, "io", "hotcoco", "verify", "observer", "Phase0BObserverPlugin.java"): "package io.hotcoco.verify.observer; public final class Phase0BObserverPlugin {}\n",
        }
        for p, content in stubs.items():
            with open(p, "w", encoding="utf-8") as f:
                f.write(content)
        subprocess.run(["javac", "--release", "25", "-d", stub_cls, *stubs.keys()], check=True, capture_output=True, text=True)

        # === 01-08: L1 Bytecode Architecture Controls (original 4 + ALL 4 Astra B3 bypasses!) ===
        bad_l1_bukkit = compile_synthetic_java(
            td, "bad_bukkit", "io/hotcoco/spi", "BadBukkitLeak",
            "package io.hotcoco.spi;\npublic class BadBukkitLeak { public static Object leak() { return org.bukkit.Bukkit.getServer(); } }\n",
            extra_cp=stub_cls,
        )
        record(
            "01_neg_l1_layer1_calls_bukkit", 1,
            subprocess.run(["java", "-cp", l1_jar, "io.hotcoco.verify.l1.L1ArchitectureAudit", "--layer1-dir", bad_l1_bukkit], capture_output=True, text=True),
            "references forbidden class/type org/bukkit/Bukkit",
        )

        bad_l1_field = compile_synthetic_java(
            td, "bad_field_world", "io/hotcoco/spi", "BadFieldOnlyWorld",
            "package io.hotcoco.spi;\npublic class BadFieldOnlyWorld { private org.bukkit.World hiddenWorld; }\n",
            extra_cp=stub_cls,
        )
        record(
            "02_neg_l1_b3_layer1_field_only_world", 1,
            subprocess.run(["java", "-cp", l1_jar, "io.hotcoco.verify.l1.L1ArchitectureAudit", "--layer1-dir", bad_l1_field], capture_output=True, text=True),
            "references forbidden class/type org/bukkit/World",
        )

        bad_l1_sleep = compile_synthetic_java(
            td, "bad_sleep", "io/hotcoco/spi", "BadBlockingWait",
            "package io.hotcoco.spi;\npublic class BadBlockingWait { public static void block() throws Exception { Thread.sleep(1L); } }\n",
        )
        record(
            "03_neg_l1_layer1_calls_thread_sleep", 1,
            subprocess.run(["java", "-cp", l1_jar, "io.hotcoco.verify.l1.L1ArchitectureAudit", "--layer1-dir", bad_l1_sleep], capture_output=True, text=True),
            "calls forbidden blocking API java/lang/Thread#sleep",
        )

        bad_l1_future = compile_synthetic_java(
            td, "bad_future", "io/hotcoco/spi", "BadFutureGet",
            "package io.hotcoco.spi;\npublic class BadFutureGet { public static Object waitF(java.util.concurrent.Future<?> f) throws Exception { return f.get(); } }\n",
        )
        record(
            "04_neg_l1_b3_layer1_calls_future_get", 1,
            subprocess.run(["java", "-cp", l1_jar, "io.hotcoco.verify.l1.L1ArchitectureAudit", "--layer1-dir", bad_l1_future], capture_output=True, text=True),
            "calls forbidden blocking API java/util/concurrent/Future#get",
        )

        bad_obs_mut = compile_synthetic_java(
            td, "bad_obs", "io/hotcoco/verify/observer", "BadMutatingObserver",
            "package io.hotcoco.verify.observer;\npublic class BadMutatingObserver { public static void mutate(org.bukkit.block.Block b) { b.setType(org.bukkit.Material.AIR); } }\n",
            extra_cp=stub_cls,
        )
        record(
            "05_neg_l1_observer_calls_setType", 1,
            subprocess.run(["java", "-cp", l1_jar, "io.hotcoco.verify.l1.L1ArchitectureAudit", "--layer1-dir", spi_cls, "--observer-dir", bad_obs_mut], capture_output=True, text=True),
            "calls non-allowlisted host API org/bukkit/block/Block#setType",
        )

        bad_obs_time = compile_synthetic_java(
            td, "bad_obs_time", "io/hotcoco/verify/observer", "BadSetTimeObserver",
            "package io.hotcoco.verify.observer;\npublic class BadSetTimeObserver { public static void mutate(org.bukkit.World w) { w.setTime(100L); } }\n",
            extra_cp=stub_cls,
        )
        record(
            "06_neg_l1_b3_observer_calls_world_setTime", 1,
            subprocess.run(["java", "-cp", l1_jar, "io.hotcoco.verify.l1.L1ArchitectureAudit", "--layer1-dir", spi_cls, "--observer-dir", bad_obs_time], capture_output=True, text=True),
            "calls non-allowlisted host API org/bukkit/World#setTime",
        )

        bad_exec_cpl = compile_synthetic_java(
            td, "bad_exec", "io/hotcoco/verify/executor", "BadCoupledExecutor",
            "package io.hotcoco.verify.executor;\npublic class BadCoupledExecutor { public static Class<?> ref() { return io.hotcoco.verify.observer.Phase0BObserverPlugin.class; } }\n",
            extra_cp=stub_cls,
        )
        record(
            "07_neg_l1_executor_class_literal_observer", 1,
            subprocess.run(["java", "-cp", l1_jar, "io.hotcoco.verify.l1.L1ArchitectureAudit", "--layer1-dir", spi_cls, "--executor-dir", bad_exec_cpl], capture_output=True, text=True),
            "references forbidden class/type io/hotcoco/verify/observer/Phase0BObserverPlugin",
        )

        bad_exec_field = compile_synthetic_java(
            td, "bad_exec_field", "io/hotcoco/verify/executor", "BadFieldCoupledExecutor",
            "package io.hotcoco.verify.executor;\npublic class BadFieldCoupledExecutor { private io.hotcoco.verify.observer.Phase0BObserverPlugin obs; }\n",
            extra_cp=stub_cls,
        )
        record(
            "08_neg_l1_b3_executor_field_only_observer", 1,
            subprocess.run(["java", "-cp", l1_jar, "io.hotcoco.verify.l1.L1ArchitectureAudit", "--layer1-dir", spi_cls, "--executor-dir", bad_exec_field], capture_output=True, text=True),
            "references forbidden class/type io/hotcoco/verify/observer/Phase0BObserverPlugin",
        )

        # === 09-18: Vanilla 26.2 Judge Controls (generate real .nbt & .json via datapack generator!) ===
        packs_dir = os.path.join(td, "packs")
        subprocess.run([sys.executable, GEN_DATAPACK_PY, "--packs-root", packs_dir], check=True, capture_output=True, text=True)
        pack_base = os.path.join(packs_dir, "hotcoco-phase0b", "data", "hotcoco")
        sig_nbt = os.path.join(pack_base, "structure", "repeater_signal.nbt")
        sig_json = os.path.join(pack_base, "test_instance", "repeater_signal.json")
        brk_nbt = os.path.join(pack_base, "structure", "repeater_broken.nbt")
        brk_json = os.path.join(pack_base, "test_instance", "repeater_broken.json")
        noin_nbt = os.path.join(pack_base, "structure", "repeater_no_input.nbt")
        noin_json = os.path.join(pack_base, "test_instance", "repeater_no_input.json")

        good_log = os.path.join(td, "vanilla_good.log")
        with open(good_log, "w", encoding="utf-8") as f:
            f.write("[12:00:00 INFO]: Test start (at BlockPos{x=0, y=1, z=0}): HOTCOCO_START_TRIGGERED\n")
            f.write("[12:00:00 INFO]: Test log (at BlockPos{x=1, y=1, z=2}): HOTCOCO_INPUT_WIRE_ACTIVATED\n")
        empty_input_log = os.path.join(td, "vanilla_no_input.log")
        with open(empty_input_log, "w", encoding="utf-8") as f:
            f.write("[12:00:00 INFO]: Test start (at BlockPos{x=0, y=1, z=0}): HOTCOCO_START_TRIGGERED\n")

        good_xml = os.path.join(td, "good.xml")
        with open(good_xml, "w", encoding="utf-8") as f:
            f.write('<testsuite name="gametest" tests="1" failures="0" errors="0" skipped="0"><testcase name="hotcoco:repeater_signal"/></testsuite>\n')
        record(
            "09_pos_vanilla_valid_signal_with_log", 0,
            subprocess.run([sys.executable, JUDGE_PY, "vanilla", "--xml", good_xml, "--log", good_log, "--structure-nbt", sig_nbt, "--test-instance-json", sig_json, "--expected-tests", "1", "--expected-failures", "0", "--expected-verdict", "PASS", "--expected-test-substr", "repeater_signal"], capture_output=True, text=True),
            '"verdict": "PASS"',
        )

        broken_timeout_xml = os.path.join(td, "broken_timeout.xml")
        with open(broken_timeout_xml, "w", encoding="utf-8") as f:
            f.write('<testsuite name="gametest" tests="1" failures="1" errors="0" skipped="0"><testcase name="hotcoco:repeater_broken"><failure message="(0,0,0) Didn\'t succeed or fail within 16 ticks"/></testcase></testsuite>\n')
        record(
            "10_pos_vanilla_valid_broken_with_log", 0,
            subprocess.run([sys.executable, JUDGE_PY, "vanilla", "--xml", broken_timeout_xml, "--log", good_log, "--structure-nbt", brk_nbt, "--test-instance-json", brk_json, "--expected-tests", "1", "--expected-failures", "1", "--expected-verdict", "FAIL_BROKEN_CIRCUIT_REJECTED", "--expected-test-substr", "repeater_broken"], capture_output=True, text=True),
            '"verdict": "FAIL_BROKEN_CIRCUIT_REJECTED"',
        )

        record(
            "11_neg_vanilla_xml_missing_file", 2,
            subprocess.run([sys.executable, JUDGE_PY, "vanilla", "--xml", os.path.join(td, "nope.xml"), "--log", good_log, "--structure-nbt", sig_nbt, "--test-instance-json", sig_json, "--expected-tests", "1", "--expected-failures", "0", "--expected-verdict", "PASS"], capture_output=True, text=True),
            "required file missing",
        )

        zero_xml = os.path.join(td, "zero.xml")
        with open(zero_xml, "w", encoding="utf-8") as f:
            f.write('<testsuite name="gametest" tests="0" failures="0" errors="0" skipped="0"/>\n')
        record(
            "12_neg_vanilla_xml_zero_testcases", 1,
            subprocess.run([sys.executable, JUDGE_PY, "vanilla", "--xml", zero_xml, "--log", good_log, "--structure-nbt", sig_nbt, "--test-instance-json", sig_json, "--expected-tests", "1", "--expected-failures", "0", "--expected-verdict", "PASS"], capture_output=True, text=True),
            "expected 1 testcases",
        )

        wrong_name_xml = os.path.join(td, "wrong_name.xml")
        with open(wrong_name_xml, "w", encoding="utf-8") as f:
            f.write('<testsuite name="gametest" tests="1" failures="0" errors="0" skipped="0"><testcase name="other:wrong"/></testsuite>\n')
        record(
            "13_neg_vanilla_xml_wrong_test_name", 1,
            subprocess.run([sys.executable, JUDGE_PY, "vanilla", "--xml", wrong_name_xml, "--log", good_log, "--structure-nbt", sig_nbt, "--test-instance-json", sig_json, "--expected-tests", "1", "--expected-failures", "0", "--expected-verdict", "PASS", "--expected-test-substr", "repeater_signal"], capture_output=True, text=True),
            "missing expected substring",
        )

        fail_xml = os.path.join(td, "fail.xml")
        with open(fail_xml, "w", encoding="utf-8") as f:
            f.write('<testsuite name="gametest" tests="1" failures="1" errors="0" skipped="0"><testcase name="hotcoco:repeater_signal"><failure message="boom"/></testcase></testsuite>\n')
        record(
            "14_neg_vanilla_xml_unexpected_failure", 1,
            subprocess.run([sys.executable, JUDGE_PY, "vanilla", "--xml", fail_xml, "--log", good_log, "--structure-nbt", sig_nbt, "--test-instance-json", sig_json, "--expected-tests", "1", "--expected-failures", "0", "--expected-verdict", "PASS"], capture_output=True, text=True),
            "unexpected Vanilla GameTest failure count",
        )

        noin_xml = os.path.join(td, "noin.xml")
        with open(noin_xml, "w", encoding="utf-8") as f:
            f.write('<testsuite name="gametest" tests="1" failures="1" errors="0" skipped="0"><testcase name="hotcoco:repeater_no_input"><failure message="(0,0,0) Didn\'t succeed or fail within 16 ticks"/></testcase></testsuite>\n')
        record(
            "15_neg_vanilla_b1_no_input_structure_rejected_as_broken", 1,
            subprocess.run([sys.executable, JUDGE_PY, "vanilla", "--xml", noin_xml, "--log", empty_input_log, "--structure-nbt", noin_nbt, "--test-instance-json", noin_json, "--expected-tests", "1", "--expected-failures", "1", "--expected-verdict", "FAIL_BROKEN_CIRCUIT_REJECTED"], capture_output=True, text=True),
            "got INFRASTRUCTURE_FAILURE",
        )

        record(
            "16_neg_vanilla_b1_intact_nbt_but_zero_log_activations", 1,
            subprocess.run([sys.executable, JUDGE_PY, "vanilla", "--xml", broken_timeout_xml, "--log", empty_input_log, "--structure-nbt", brk_nbt, "--test-instance-json", brk_json, "--expected-tests", "1", "--expected-failures", "1", "--expected-verdict", "FAIL_BROKEN_CIRCUIT_REJECTED"], capture_output=True, text=True),
            "Input wire activation NOT proven",
        )

        non_timeout_xml = os.path.join(td, "non_timeout.xml")
        with open(non_timeout_xml, "w", encoding="utf-8") as f:
            f.write('<testsuite name="gametest" tests="1" failures="1" errors="0" skipped="0"><testcase name="hotcoco:repeater_broken"><failure message="Structure setup crash"/></testcase></testsuite>\n')
        record(
            "17_neg_vanilla_b1_non_timeout_failure_message", 1,
            subprocess.run([sys.executable, JUDGE_PY, "vanilla", "--xml", non_timeout_xml, "--log", good_log, "--structure-nbt", brk_nbt, "--test-instance-json", brk_json, "--expected-tests", "1", "--expected-failures", "1", "--expected-verdict", "FAIL_BROKEN_CIRCUIT_REJECTED"], capture_output=True, text=True),
            "not a verified 16-tick timeout",
        )

        short_inst_json = os.path.join(td, "short_inst.json")
        with open(short_inst_json, "w", encoding="utf-8") as f:
            json.dump({"type": "minecraft:block_based", "environment": "minecraft:default", "max_ticks": 15, "setup_ticks": 2, "structure": "hotcoco:repeater_broken", "required": True}, f)
        record(
            "18_neg_vanilla_b1_max_ticks_below_16", 1,
            subprocess.run([sys.executable, JUDGE_PY, "vanilla", "--xml", broken_timeout_xml, "--log", good_log, "--structure-nbt", brk_nbt, "--test-instance-json", short_inst_json, "--expected-tests", "1", "--expected-failures", "1", "--expected-verdict", "FAIL_BROKEN_CIRCUIT_REJECTED"], capture_output=True, text=True),
            "max_ticks=15 < 16",
        )

        # === 19-40: Candidate T Natural-Run Judge Controls (2 positive + 20 negative incl. ALL 7 Astra B2 mutations + receipt) ===
        rep19, rec19 = make_full_report_and_receipt()
        r19, t19, c19 = write_t_artifacts(td, "c19", rep19, rec19)
        record(
            "19_pos_candidate_t_valid_positive_delay2_log1", 0,
            subprocess.run([sys.executable, JUDGE_PY, "candidate-t", "--report", r19, "--trace", t19, "--receipt", c19, "--expected-verdict", "PASS", "--expected-redstone-delay-ticks", "2", "--expected-logical-delay-ticks", "1", "--require-guard-proofs"], capture_output=True, text=True),
            '"actual_verdict": "PASS"',
        )

        rep20, rec20 = make_full_report_and_receipt(expected_outcome="NEGATIVE_BROKEN_REJECT", output_det=False, output_logical_delay=-1, output_redstone_delay=-1)
        r20, t20, c20 = write_t_artifacts(td, "c20", rep20, rec20)
        record(
            "20_pos_candidate_t_valid_negative_16_consecutive_ticks", 0,
            subprocess.run([sys.executable, JUDGE_PY, "candidate-t", "--report", r20, "--trace", t20, "--receipt", c20, "--expected-verdict", "FAIL_BROKEN_CIRCUIT_REJECTED", "--require-guard-proofs"], capture_output=True, text=True),
            '"actual_verdict": "FAIL_BROKEN_CIRCUIT_REJECTED"',
        )

        cand_neg_specs = [
            ("21_neg_candidate_t_mislabeled_controlled_stepping", make_full_report_and_receipt(mode="CONTROLLED_STEPPING"), "PASS", -1, -1, False, "", False, 0, 1, "Invalid mode"),
            ("22_neg_candidate_t_unready_chunk_not_negative_pass", make_full_report_and_receipt(expected_outcome="NEGATIVE_BROKEN_REJECT", readiness=False, output_det=False), "FAIL_BROKEN_CIRCUIT_REJECTED", -1, -1, False, "", False, 0, 1, "got INFRASTRUCTURE_FAILURE"),
            ("23_neg_candidate_t_interrupted_15_ticks_not_negative_pass", make_full_report_and_receipt(expected_outcome="NEGATIVE_BROKEN_REJECT", summary_valid_ticks=15, actual_tick_events=15, output_det=False), "FAIL_BROKEN_CIRCUIT_REJECTED", -1, -1, False, "", False, 0, 1, "got INFRASTRUCTURE_FAILURE"),
            ("24_neg_candidate_t_unproven_input_not_negative_pass", make_full_report_and_receipt(expected_outcome="NEGATIVE_BROKEN_REJECT", input_sig=False, output_det=False), "FAIL_BROKEN_CIRCUIT_REJECTED", -1, -1, False, "", False, 0, 1, "got INFRASTRUCTURE_FAILURE"),
            ("25_neg_candidate_t_topology_discontinuity", make_full_report_and_receipt(expected_outcome="NEGATIVE_BROKEN_REJECT", topo_disc=True, output_det=False), "FAIL_BROKEN_CIRCUIT_REJECTED", -1, -1, False, "", False, 0, 1, "got INFRASTRUCTURE_FAILURE"),
            ("26_neg_candidate_t_region_stall", make_full_report_and_receipt(expected_outcome="NEGATIVE_BROKEN_REJECT", stall=True, output_det=False), "FAIL_BROKEN_CIRCUIT_REJECTED", -1, -1, False, "", False, 0, 1, "got INFRASTRUCTURE_FAILURE"),
            ("27_neg_candidate_t_tick_readiness_lost", make_full_report_and_receipt(expected_outcome="NEGATIVE_BROKEN_REJECT", tick_lost=True, output_det=False), "FAIL_BROKEN_CIRCUIT_REJECTED", -1, -1, False, "", False, 0, 1, "got INFRASTRUCTURE_FAILURE"),
            ("28_neg_candidate_t_stale_generation_event", make_full_report_and_receipt(case_gen=2, event_gen=1), "PASS", 2, 1, False, "", False, 0, 1, "got INFRASTRUCTURE_FAILURE"),
            ("29_neg_candidate_t_nonmonotonic_event_seq", make_full_report_and_receipt(dup_seq=True), "PASS", 2, 1, False, "", False, 0, 1, "got INFRASTRUCTURE_FAILURE"),
            ("30_neg_candidate_t_trace_jsonl_line_count_mismatch", make_full_report_and_receipt(), "PASS", 2, 1, False, "", True, 0, 1, "trace JSONL content does not exactly match"),
            ("31_neg_candidate_t_positive_redstone_delay_shift_3_ticks", make_full_report_and_receipt(output_redstone_delay=3), "PASS", 2, 1, False, "", False, 0, 1, "Positive redstone delay mismatch"),
            ("32_neg_candidate_t_missing_guard_proofs", make_full_report_and_receipt(dup_rej=False), "PASS", 2, 1, True, "", False, 0, 1, "report.duplicate_trigger_rejected!=true"),
            # ALL 7 Astra B2 tampering mutations + receipt gate violation!
            ("33_neg_candidate_t_b2_six_invalid_json_lines_in_trace", make_full_report_and_receipt(), "PASS", 2, 1, True, "", False, 6, 2, "malformed JSON in trace JSONL"),
            ("34_neg_candidate_t_b2_deleted_all_events_except_start", make_full_report_and_receipt(keep_only_start=True), "PASS", 2, 1, False, "", False, 0, 1, "got INFRASTRUCTURE_FAILURE"),
            ("35_neg_candidate_t_b2_neg_last_accept_changed_to_15", make_full_report_and_receipt(expected_outcome="NEGATIVE_BROKEN_REJECT", output_det=False, inject_accept15_last_neg=True), "FAIL_BROKEN_CIRCUIT_REJECTED", -1, -1, False, "", False, 0, 1, "contradicts ACCEPT events"),
            ("36_neg_candidate_t_b2_actual_window_1_tick_summary_says_16", make_full_report_and_receipt(expected_outcome="NEGATIVE_BROKEN_REJECT", summary_valid_ticks=16, actual_tick_events=1, output_det=False), "FAIL_BROKEN_CIRCUIT_REJECTED", -1, -1, False, "", False, 0, 1, "recomputed 1 consecutive"),
            ("37_neg_candidate_t_b2_pos_logical_delay_forged_81", make_full_report_and_receipt(summary_logical_delay=81), "PASS", 2, 1, False, "", False, 0, 1, "contradict recomputed ACCEPT"),
            ("38_neg_candidate_t_b2_last_event_region_id_changed", make_full_report_and_receipt(expected_outcome="NEGATIVE_BROKEN_REJECT", output_det=False, last_event_region_id=99), "FAIL_BROKEN_CIRCUIT_REJECTED", -1, -1, False, "", False, 0, 1, "Event region_id changed"),
            ("39_neg_candidate_t_b2_unready_reason_world_not_found_rejected", make_full_report_and_receipt(expected_outcome="NEGATIVE_BROKEN_REJECT", readiness=False, trigger=False, input_sig=False, summary_valid_ticks=0, actual_tick_events=0, output_det=False, fail_reason="Readiness handshake failed: World not found: world"), "INFRASTRUCTURE_FAILURE", -1, -1, False, "isPositionTickingWithEntitiesLoaded=false", False, 0, 1, "missing required diagnostic substring"),
            ("40_neg_candidate_t_b2_receipt_real_trigger_invocations_2", make_full_report_and_receipt(real_trigger_invocations=2), "PASS", 2, 1, True, "", False, 0, 1, "receipt.real_trigger_invocations=2!=1"),
        ]
        for cname, (rep, rec), exp_v, exp_rd, exp_ld, req_g, exp_fsub, drop_t, bad_jl, exp_rc, substr in cand_neg_specs:
            rp, tp, cp = write_t_artifacts(td, cname, rep, rec, drop_trace_line=drop_t, invalid_trace_lines=bad_jl)
            cmd = [sys.executable, JUDGE_PY, "candidate-t", "--report", rp, "--trace", tp, "--receipt", cp, "--expected-verdict", exp_v]
            if exp_rd >= 0:
                cmd += ["--expected-redstone-delay-ticks", str(exp_rd)]
            if exp_ld >= 0:
                cmd += ["--expected-logical-delay-ticks", str(exp_ld)]
            if req_g:
                cmd.append("--require-guard-proofs")
            if exp_fsub:
                cmd += ["--expected-failure-substr", exp_fsub]
            record(cname, exp_rc, subprocess.run(cmd, capture_output=True, text=True), substr)

        # === 41-45: L2 Collector Controls (1 positive + ALL 4 Astra B4 injections!) ===
        good_api_xml = '<testsuite name="ApiTest" tests="2" skipped="0" failures="0" errors="0"><testcase classname="A" name="t1"/><testcase classname="A" name="t2"/></testsuite>\n'
        good_srv_xml = '<testsuite name="SrvTest" tests="1" skipped="0" failures="0" errors="0"><testcase classname="S" name="t1"/></testsuite>\n'
        l2_root, l2_cmds, l2_out = make_fake_l2_workspace(td, "ok", good_api_xml, good_srv_xml)
        record(
            "41_pos_l2_collector_valid_junit_and_18_disabled_cmds", 0,
            subprocess.run([sys.executable, COLLECT_L2_PY, "--upstream-folia", l2_root, "--disabled-commands-json", l2_cmds, "--out-json", l2_out], capture_output=True, text=True),
            '"failed": 0',
        )

        failed_srv_xml = '<testsuite name="SrvTest" tests="2" skipped="0" failures="2" errors="0"><testcase classname="S" name="f1"><failure message="boom1"/></testcase><testcase classname="S" name="f2"><failure message="boom2"/></testcase></testsuite>\n'
        l2_root2, l2_cmds2, l2_out2 = make_fake_l2_workspace(td, "fail2", good_api_xml, failed_srv_xml)
        record(
            "42_neg_l2_b4_two_failed_junit_tests", 1,
            subprocess.run([sys.executable, COLLECT_L2_PY, "--upstream-folia", l2_root2, "--disabled-commands-json", l2_cmds2, "--out-json", l2_out2], capture_output=True, text=True),
            "test failures/errors",
        )

        zero_srv_xml = '<testsuite name="EmptyTest" tests="0" skipped="0" failures="0" errors="0"/>\n'
        l2_root3, l2_cmds3, l2_out3 = make_fake_l2_workspace(td, "zero", good_api_xml, zero_srv_xml)
        record(
            "43_neg_l2_b4_zero_testcases", 1,
            subprocess.run([sys.executable, COLLECT_L2_PY, "--upstream-folia", l2_root3, "--disabled-commands-json", l2_cmds3, "--out-json", l2_out3], capture_output=True, text=True),
            "zero discovered or executed",
        )

        inflated_srv_xml = '<testsuite name="InflatedTest" tests="777" skipped="0" failures="0" errors="0"><testcase classname="S" name="only1"/></testsuite>\n'
        l2_root4, l2_cmds4, l2_out4 = make_fake_l2_workspace(td, "inflated777", good_api_xml, inflated_srv_xml)
        record(
            "44_neg_l2_b4_xml_tests_777_with_1_testcase", 1,
            subprocess.run([sys.executable, COLLECT_L2_PY, "--upstream-folia", l2_root4, "--disabled-commands-json", l2_cmds4, "--out-json", l2_out4], capture_output=True, text=True),
            "XML attribute mismatch",
        )

        l2_root5, l2_cmds5, l2_out5 = make_fake_l2_workspace(td, "badcmd", good_api_xml, good_srv_xml, cmds_override={"tick": True})
        record(
            "45_neg_l2_b4_contradictory_tick_true_in_disabled_cmds", 1,
            subprocess.run([sys.executable, COLLECT_L2_PY, "--upstream-folia", l2_root5, "--disabled-commands-json", l2_cmds5, "--out-json", l2_out5], capture_output=True, text=True),
            "disabled-commands summary contradiction",
        )

        # === 46-49: Bash helper & sandbox non-destructive controls ===
        log_err = os.path.join(td, "err.console.log")
        with open(log_err, "w", encoding="utf-8") as f:
            f.write("[12:00:00 INFO]: ok\n[12:00:01 ERROR]: boom\n")
        record(
            "46_neg_bash_log_contains_ERROR", 1,
            run_bash_lib_case(f'assert_no_error_logs "{log_err.replace(chr(92), "/")}"'),
            "found ERROR/FATAL entries",
        )

        unreadable = os.path.join(td, "unreadable.console.log")
        with open(unreadable, "w", encoding="utf-8") as f:
            f.write("[12:00:00 INFO]: ok\n")
        if os.name == "nt":
            # Hold exclusive Windows handle (dwShareMode=0) so bash/grep read fails with rc=2
            GENERIC_READ = 0x80000000
            OPEN_EXISTING = 3
            handle = ctypes.windll.kernel32.CreateFileW(unreadable, GENERIC_READ, 0, None, OPEN_EXISTING, 0, None)
            try:
                record(
                    "47_neg_bash_log_unreadable_rc2", 2,
                    run_bash_lib_case(f'assert_no_error_logs "{unreadable.replace(chr(92), "/")}"'),
                    "FAIL:",
                )
            finally:
                if handle and handle != -1:
                    ctypes.windll.kernel32.CloseHandle(handle)
        else:
            os.chmod(unreadable, 0o000)
            try:
                record(
                    "47_neg_bash_log_unreadable_rc2", 2,
                    run_bash_lib_case(f'assert_no_error_logs "{unreadable}"'),
                    "required file is not readable",
                )
            finally:
                os.chmod(unreadable, 0o600)

        fake_jar = os.path.join(td, "fake.jar")
        with open(fake_jar, "wb") as f:
            f.write(b"fake")
        record(
            "48_neg_bash_jar_sha256_mismatch", 1,
            run_bash_lib_case(
                f'verify_file_sha256 "{fake_jar.replace(chr(92), "/")}" "0b9026c1dabf8da468c660b7b86901d57699b2772b0bb3ebc84e3ff79a39bdb7" "test-u"'
            ),
            "SHA-256 mismatch",
        )

        nonempty = os.path.join(td, "nonempty_sandbox")
        os.makedirs(nonempty, exist_ok=True)
        with open(os.path.join(nonempty, "keep.txt"), "w", encoding="utf-8") as f:
            f.write("keep")
        record(
            "49_neg_bash_refuse_overwrite_nonempty_sandbox", 1,
            subprocess.run(["bash", VERIFY_SH, fake_jar, fake_jar, td, nonempty, "25576"], capture_output=True, text=True),
            "already exists and is non-empty",
        )

        # === 50: Layer 1 Oracle 28-case self-check positive control (cross-platform os.pathsep!) ===
        oracle_cp = os.pathsep.join([spi_jar, oracle_jar])
        record(
            "50_pos_layer1_oracle_28_selfchecks", 0,
            subprocess.run(["java", "-cp", oracle_cp, "io.hotcoco.oracle.OracleSelfCheckMain"], capture_output=True, text=True),
            '"passed_self_checks": 28',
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
