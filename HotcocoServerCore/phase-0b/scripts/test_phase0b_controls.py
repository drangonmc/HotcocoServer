#!/usr/bin/env python3
"""Automated 83-case positive & negative controls suite for Phase 0B-R2 (pre-merge final) verifiers & judges.

Cross-platform (Linux + Windows): uses os.pathsep for JVM classpaths and platform-aware
unreadable-file simulation. Enforces BOTH exact expected exit code (preventing rc=127
tool errors from masquerading as valid rejections!) AND exact expected diagnostic substring across:
  - L1 JDK 25 bytecode architecture rules (13 controls: R1-R4 incl. cross-package observer helper,
    World::setTime InvokeDynamic, FutureTask.get, LinkedBlockingQueue.take, @Ann(World.class))
  - Vanilla 26.2 GameTest judge (16 controls: incl. reversed repeater, missing START on no_input,
    wrong namespace copy, inner nested testsuite tests=777, no_input+LOG contradiction, half-paired verify400)
  - Candidate T Natural-Run judge (34 controls: incl. ACCEPT->air, deleted signals, shifted coords,
    receipt string "false", swapped old run_id, valid missing-ACCEPT recomputing 1 tick, deleted events,
    real_trigger_invocations mismatches on missing-ACCEPT & unready, abort tick 134, pre-START output wire lit)
  - L2 Inventory & Provenance collector (14 controls: incl. nested failure, mixed empty XML, non-Git temp dir,
    same Folia/Paper dir, wrong Git commit, year-2000 stale XML mtime, receipt manifest tamper, gradle_tasks=["help"],
    omitting standalone Paper in strict provenance mode)
  - Bash helper & non-destructive sandbox guards (5 controls: incl. omitting Paper in run_phase0b_verify.sh)
  - Layer 1 OracleSelfCheckMain (1 control executing all 33 Domain A/B/C & natural-run Java self-checks)
"""

import argparse
import ctypes
import gzip
import importlib.util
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


def _load_module(name: str, path: str):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def write_custom_vanilla_nbt(path: str, *, include_start: bool = True, include_input_wire: bool = True, repeater_mode: str = "air") -> None:
    """Build real gzipped Vanilla 26.2 structure NBT variants (e.g., reversed east repeater or missing START)."""
    gen = _load_module("gen_dp", GEN_DATAPACK_PY)
    palette = [
        {"Name": ("str", "minecraft:stone")},  # 0
        {"Name": ("str", "minecraft:air")},  # 1
        {"Name": ("str", "minecraft:test_block"), "Properties": ("compound", {"mode": ("str", "start")})},  # 2
        {"Name": ("str", "minecraft:redstone_wire")},  # 3
        {
            "Name": ("str", "minecraft:repeater"),
            "Properties": ("compound", {"delay": ("str", "1"), "facing": ("str", "west"), "locked": ("str", "false"), "powered": ("str", "false")}),
        },  # 4
        {"Name": ("str", "minecraft:test_block"), "Properties": ("compound", {"mode": ("str", "accept")})},  # 5
        {"Name": ("str", "minecraft:test_block"), "Properties": ("compound", {"mode": ("str", "log")})},  # 6
        {
            "Name": ("str", "minecraft:repeater"),
            "Properties": ("compound", {"delay": ("str", "1"), "facing": ("str", "east"), "locked": ("str", "false"), "powered": ("str", "false")}),
        },  # 7 (REVERSED!)
    ]
    blocks = []
    for x in range(5):
        for z in range(3):
            blocks.append({"pos": ("list", ("int", [x, 0, z])), "state": ("int", 0)})
    if include_start:
        blocks.append({
            "pos": ("list", ("int", [0, 1, 0])), "state": ("int", 2),
            "nbt": ("compound", {"id": ("str", "minecraft:test_block"), "mode": ("str", "start"), "message": ("str", "HOTCOCO_START_TRIGGERED"), "powered": ("byte", 0)}),
        })
    else:
        blocks.append({"pos": ("list", ("int", [0, 1, 0])), "state": ("int", 1)})
    blocks.append({"pos": ("list", ("int", [1, 1, 0])), "state": ("int", 3 if include_input_wire else 1)})
    blocks.append({"pos": ("list", ("int", [1, 1, 1])), "state": ("int", 3)})
    blocks.append({
        "pos": ("list", ("int", [1, 1, 2])), "state": ("int", 6),
        "nbt": ("compound", {"id": ("str", "minecraft:test_block"), "mode": ("str", "log"), "message": ("str", "HOTCOCO_INPUT_WIRE_ACTIVATED"), "powered": ("byte", 0)}),
    })
    rep_state_idx = {"west": 4, "east": 7, "air": 1}[repeater_mode]
    blocks.append({"pos": ("list", ("int", [2, 1, 0])), "state": ("int", rep_state_idx)})
    blocks.append({"pos": ("list", ("int", [3, 1, 0])), "state": ("int", 3)})
    blocks.append({
        "pos": ("list", ("int", [4, 1, 0])), "state": ("int", 5),
        "nbt": ("compound", {"id": ("str", "minecraft:test_block"), "mode": ("str", "accept"), "message": ("str", ""), "powered": ("byte", 0)}),
    })
    root = {
        "DataVersion": ("int", 4903),
        "size": ("list", ("int", [5, 2, 3])),
        "palette": ("list", ("compound", palette)),
        "blocks": ("list", ("compound", blocks)),
        "entities": ("list", ("compound", [])),
    }
    with gzip.GzipFile(path, "wb", mtime=0) as f:
        f.write(gen.encode_root(root))


def make_full_report_and_receipt(
    *,
    run_id: str = "ctrl-run",
    case_id: str = "repeater_case",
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
    real_trigger_invocations: int | None = None,
    second_blocked=True,
    stale_gen_blocked: bool = True,
    accept_block_id: str = "minecraft:test_block[mode=accept]",
    accept_x_pos: int = 36,
    delete_signal_fields: bool = False,
    scenario: str | None = None,
    inject_output_wire_before_start: bool = False,
    drop_all_events: bool = False,
) -> tuple[dict, dict]:
    if real_trigger_invocations is None:
        real_trigger_invocations = 1 if trigger else 0
    events = []
    seq = 1
    if not drop_all_events:
        if not keep_only_start and input_sig:
            events.append({
                "run_id": run_id, "case_id": case_id, "case_generation": event_gen, "seq": seq,
                "phase": "IN_TICK_REDSTONE_EDGE", "local_logical_tick": 100, "redstone_game_time": 100,
                "region_id": 1, "pos": [33, 100, 32], "block_id": "minecraft:redstone_wire",
                "old_signal": 0, "new_signal": 15, "note": "BlockRedstoneEvent",
            })
            seq += 1
        if inject_output_wire_before_start:
            events.append({
                "run_id": run_id, "case_id": case_id, "case_generation": event_gen, "seq": seq,
                "phase": "IN_TICK_REDSTONE_EDGE", "local_logical_tick": 100, "redstone_game_time": 100,
                "region_id": 1, "pos": [35, 100, 32], "block_id": "minecraft:redstone_wire",
                "old_signal": 0, "new_signal": 15, "note": "Synchronous output wire lit BEFORE START ACK",
            })
            seq += 1
        if trigger:
            events.append({
                "run_id": run_id, "case_id": case_id, "case_generation": event_gen, "seq": seq,
                "phase": "EXECUTOR_TRIGGER_START", "local_logical_tick": 100, "redstone_game_time": 100,
                "region_id": 1, "pos": [32, 100, 32], "block_id": "minecraft:test_block[mode=start]",
                "old_signal": 0, "new_signal": 15, "note": "START",
            })
            seq += 1
        if not keep_only_start:
            for t in range(1, actual_tick_events + 1):
                reg = last_event_region_id if t == actual_tick_events else 1
                lit_now = (output_det and t >= output_logical_delay) or (inject_accept15_last_neg and t == actual_tick_events)
                lit_prev = output_det and t > output_logical_delay
                ev_seq = 1 if (dup_seq and t == 1) else seq
                red_time = (100 + output_redstone_delay) if (output_det and t == output_logical_delay) else (101 + t)
                ev = {
                    "run_id": run_id, "case_id": case_id, "case_generation": event_gen, "seq": ev_seq,
                    "phase": "REGION_TICK_END", "local_logical_tick": 100 + t, "redstone_game_time": red_time,
                    "region_id": reg, "pos": [accept_x_pos, 100, 32], "block_id": accept_block_id,
                    "old_signal": 15 if lit_prev else 0, "new_signal": 15 if lit_now else 0,
                    "note": f"Tick {t}/{actual_tick_events}",
                }
                if delete_signal_fields:
                    del ev["old_signal"]
                    del ev["new_signal"]
                events.append(ev)
                seq += 1

    sum_log_d = output_logical_delay if summary_logical_delay is None else summary_logical_delay
    sum_red_d = output_redstone_delay if summary_redstone_delay is None else summary_redstone_delay

    rep = {
        "schema_version": "hotcoco-phase0b-v1", "mode": mode, "run_id": run_id, "case_id": case_id,
        "case_generation": case_gen, "expected_outcome": expected_outcome,
        "world_uid": "00000000-0000-0000-0000-000000000001", "initial_region_id": 1,
        "readiness_confirmed": readiness, "trigger_confirmed": trigger, "input_signal_observed": input_sig,
        "trigger_logical_tick_t0": 100 if trigger else -1, "trigger_redstone_time_t0": 100 if trigger else -1,
        "valid_logical_ticks_observed": summary_valid_ticks, "min_required_logical_ticks": 16,
        "topology_discontinuity_detected": topo_disc, "region_stall_detected": stall,
        "tick_readiness_lost_detected": tick_lost, "duplicate_trigger_rejected": dup_rej,
        "stale_ack_rejected": stale_rej, "output_detected": output_det,
        "output_logical_tick": (100 + output_logical_delay) if output_det else -1,
        "output_redstone_time": (100 + output_redstone_delay) if output_det else -1,
        "output_delay_logical_ticks": sum_log_d if output_det else -1,
        "output_delay_redstone_ticks": sum_red_d if output_det else -1,
        "observer_failure_reason": fail_reason, "events": events,
    }
    receipt = {
        "run_id": run_id, "case_id": case_id, "case_generation": case_gen,
        "scenario": scenario if scenario is not None else ("POSITIVE_REPEATER" if expected_outcome == "POSITIVE_SIGNAL_PASS" else "NEGATIVE_BROKEN"),
        "readiness_confirmed": readiness, "trigger_ack_accepted": trigger,
        "duplicate_trigger_rejected": dup_rej, "stale_ack_rejected": stale_rej,
        "real_trigger_invocations": real_trigger_invocations,
        "second_trigger_blocked_before_side_effect": second_blocked,
        "stale_gen_trigger_blocked_before_side_effect": stale_gen_blocked,
        "note": "control-receipt",
    }
    return rep, receipt


def write_t_artifacts(td: str, name: str, rep: dict, receipt: dict, *, drop_trace_line: bool = False, invalid_trace_lines: int = 0) -> tuple[str, str, str]:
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


def compile_synthetic_java(td: str, sub: str, files: dict[str, str], extra_cp: str = "") -> str:
    src_root = os.path.join(td, f"src_{sub}")
    cls_dir = os.path.join(td, f"cls_{sub}")
    os.makedirs(cls_dir, exist_ok=True)
    jfiles = []
    for rel, content in files.items():
        jfile = os.path.join(src_root, rel)
        os.makedirs(os.path.dirname(jfile), exist_ok=True)
        with open(jfile, "w", encoding="utf-8") as f:
            f.write(content)
        jfiles.append(jfile)
    cmd = ["javac", "--release", "25", "-d", cls_dir]
    if extra_cp:
        cmd += ["-cp", extra_cp]
    cmd.extend(jfiles)
    subprocess.run(cmd, check=True, capture_output=True, text=True)
    return cls_dir


def run_bash_lib_case(snippet: str) -> subprocess.CompletedProcess:
    verify_posix = VERIFY_SH.replace("\\", "/")
    script = f'set -euo pipefail\nHOTCOCO_PHASE0B_LIB_ONLY=1 source "{verify_posix}"\n{snippet}\n'
    return subprocess.run(["bash", "-c", script], capture_output=True, text=True)


def make_fake_l2_workspace(
    td: str,
    name: str,
    api_xml: str,
    srv_xml: str,
    *,
    extra_srv_xmls: dict[str, str] | None = None,
    cmds_override: dict | None = None,
) -> tuple[str, str, str]:
    root = os.path.join(td, f"l2_{name}")
    api_dir = os.path.join(root, "folia-api", "build", "test-results", "test")
    srv_dir = os.path.join(root, "folia-server", "build", "test-results", "test")
    os.makedirs(api_dir, exist_ok=True)
    os.makedirs(srv_dir, exist_ok=True)
    with open(os.path.join(api_dir, "TEST-api.xml"), "w", encoding="utf-8") as f:
        f.write(api_xml)
    with open(os.path.join(srv_dir, "TEST-srv.xml"), "w", encoding="utf-8") as f:
        f.write(srv_xml)
    if extra_srv_xmls:
        for fn, body in extra_srv_xmls.items():
            with open(os.path.join(srv_dir, fn), "w", encoding="utf-8") as f:
                f.write(body)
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
        results.append({
            "case": name,
            "expected_rc": expected_rc,
            "actual_rc": proc.returncode,
            "expected_diagnostic_substr": expected_substr,
            "control_ok": ok,
            "diagnostic": msg[:220],
        })

    with tempfile.TemporaryDirectory(prefix="hotcoco-phase0b-r2-controls-") as td:
        stub_cls = compile_synthetic_java(td, "stubs", {
            "org/bukkit/Bukkit.java": "package org.bukkit; public final class Bukkit { public static Object getServer() { return null; } }\n",
            "org/bukkit/World.java": "package org.bukkit; public interface World { void setTime(long time); }\n",
            "org/bukkit/Material.java": "package org.bukkit; public enum Material { AIR }\n",
            "org/bukkit/block/Block.java": "package org.bukkit.block; public interface Block { void setType(org.bukkit.Material m); }\n",
            "io/hotcoco/verify/observer/Phase0BObserverPlugin.java": "package io.hotcoco.verify.observer; public final class Phase0BObserverPlugin {}\n",
        })

        # === 01-13: L1 Bytecode Architecture Controls (all R1 + ALL 5 R2 Astra B3 bypasses!) ===
        l1_specs = [
            ("01_neg_l1_layer1_calls_bukkit", "layer1", {"io/hotcoco/spi/BadBukkitLeak.java": "package io.hotcoco.spi;\npublic class BadBukkitLeak { public static Object leak() { return org.bukkit.Bukkit.getServer(); } }\n"}, "references forbidden class/type org/bukkit/Bukkit"),
            ("02_neg_l1_b3_layer1_field_only_world", "layer1", {"io/hotcoco/spi/BadFieldOnlyWorld.java": "package io.hotcoco.spi;\npublic class BadFieldOnlyWorld { private org.bukkit.World hiddenWorld; }\n"}, "references forbidden class/type org/bukkit/World"),
            ("03_neg_l1_layer1_calls_thread_sleep", "layer1", {"io/hotcoco/spi/BadBlockingWait.java": "package io.hotcoco.spi;\npublic class BadBlockingWait { public static void block() throws Exception { Thread.sleep(1L); } }\n"}, "calls forbidden blocking API java/lang/Thread#sleep"),
            ("04_neg_l1_b3_layer1_calls_future_get", "layer1", {"io/hotcoco/spi/BadFutureGet.java": "package io.hotcoco.spi;\npublic class BadFutureGet { public static Object waitF(java.util.concurrent.Future<?> f) throws Exception { return f.get(); } }\n"}, "calls forbidden blocking API java/util/concurrent/Future#get"),
            ("05_neg_l1_observer_calls_setType", "observer", {"io/hotcoco/verify/observer/BadMutatingObserver.java": "package io.hotcoco.verify.observer;\npublic class BadMutatingObserver { public static void mutate(org.bukkit.block.Block b) { b.setType(org.bukkit.Material.AIR); } }\n"}, "non-allowlisted host API org/bukkit/block/Block#setType"),
            ("06_neg_l1_b3_observer_calls_world_setTime", "observer", {"io/hotcoco/verify/observer/BadSetTimeObserver.java": "package io.hotcoco.verify.observer;\npublic class BadSetTimeObserver { public static void mutate(org.bukkit.World w) { w.setTime(100L); } }\n"}, "non-allowlisted host API org/bukkit/World#setTime"),
            ("07_neg_l1_executor_class_literal_observer", "executor", {"io/hotcoco/verify/executor/BadCoupledExecutor.java": "package io.hotcoco.verify.executor;\npublic class BadCoupledExecutor { public static Class<?> ref() { return io.hotcoco.verify.observer.Phase0BObserverPlugin.class; } }\n"}, "references forbidden class/type io/hotcoco/verify/observer/Phase0BObserverPlugin"),
            ("08_neg_l1_b3_executor_field_only_observer", "executor", {"io/hotcoco/verify/executor/BadFieldCoupledExecutor.java": "package io.hotcoco.verify.executor;\npublic class BadFieldCoupledExecutor { private io.hotcoco.verify.observer.Phase0BObserverPlugin obs; }\n"}, "references forbidden class/type io/hotcoco/verify/observer/Phase0BObserverPlugin"),
            # Phase 0B-R2 Astra B3 probes!
            ("09_neg_l1_r2_observer_other_pkg_helper_calls_setTime", "observer", {"com/evil/SneakyHelper.java": "package com.evil;\npublic class SneakyHelper { public static void mutate(org.bukkit.World w) { w.setTime(100L); } }\n"}, "non-allowlisted host API org/bukkit/World#setTime"),
            ("10_neg_l1_r2_observer_method_ref_world_setTime", "observer", {"io/hotcoco/verify/observer/BadMethodRefObserver.java": "package io.hotcoco.verify.observer;\npublic class BadMethodRefObserver { public static java.util.function.ObjLongConsumer<org.bukkit.World> ref() { return org.bukkit.World::setTime; } }\n"}, "org/bukkit/World#setTime"),
            ("11_neg_l1_r2_layer1_futureTask_get", "layer1", {"io/hotcoco/spi/BadFutureTaskGet.java": "package io.hotcoco.spi;\npublic class BadFutureTaskGet { public static Object waitFt(java.util.concurrent.FutureTask<?> f) throws Exception { return f.get(); } }\n"}, "calls forbidden blocking API java/util/concurrent/FutureTask#get"),
            ("12_neg_l1_r2_layer1_linkedBlockingQueue_take", "layer1", {"io/hotcoco/spi/BadLbqTake.java": "package io.hotcoco.spi;\npublic class BadLbqTake { public static Object take(java.util.concurrent.LinkedBlockingQueue<?> q) throws Exception { return q.take(); } }\n"}, "calls forbidden blocking API java/util/concurrent/LinkedBlockingQueue#take"),
            ("13_neg_l1_r2_layer1_annotation_world_class_param", "layer1", {
                "io/hotcoco/spi/MetaRef.java": "package io.hotcoco.spi;\nimport java.lang.annotation.*;\n@Retention(RetentionPolicy.RUNTIME)\npublic @interface MetaRef { Class<?> value(); }\n",
                "io/hotcoco/spi/BadAnnotatedLayer1.java": "package io.hotcoco.spi;\n@MetaRef(org.bukkit.World.class)\npublic class BadAnnotatedLayer1 {}\n",
            }, "references forbidden class/type org/bukkit/World"),
        ]
        for cname, mode_kind, src_map, substr in l1_specs:
            cdir = compile_synthetic_java(td, cname, src_map, extra_cp=stub_cls)
            if mode_kind == "layer1":
                cmd = ["java", "-cp", l1_jar, "io.hotcoco.verify.l1.L1ArchitectureAudit", "--layer1-dir", cdir]
            elif mode_kind == "observer":
                cmd = ["java", "-cp", l1_jar, "io.hotcoco.verify.l1.L1ArchitectureAudit", "--layer1-dir", spi_cls, "--observer-dir", cdir]
            else:
                cmd = ["java", "-cp", l1_jar, "io.hotcoco.verify.l1.L1ArchitectureAudit", "--layer1-dir", spi_cls, "--executor-dir", cdir]
            record(cname, 1, subprocess.run(cmd, capture_output=True, text=True), substr)

        # === 14-25: Vanilla 26.2 Judge Controls (10 R1 + 2 R2 Astra live variants!) ===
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
        no_start_log = os.path.join(td, "vanilla_no_start.log")
        with open(no_start_log, "w", encoding="utf-8") as f:
            f.write("[12:00:00 INFO]: Missing start test block in structure\n")

        good_xml = os.path.join(td, "good.xml")
        with open(good_xml, "w", encoding="utf-8") as f:
            f.write('<testsuite name="gametest" tests="1" failures="0" errors="0" skipped="0"><testcase name="hotcoco:repeater_signal"/></testsuite>\n')
        record(
            "14_pos_vanilla_valid_signal_with_log", 0,
            subprocess.run([sys.executable, JUDGE_PY, "vanilla", "--xml", good_xml, "--log", good_log, "--structure-nbt", sig_nbt, "--test-instance-json", sig_json, "--expected-tests", "1", "--expected-failures", "0", "--expected-verdict", "PASS", "--expected-test-substr", "repeater_signal", "--expected-fixture-kind", "signal", "--expected-structure-id", "hotcoco:repeater_signal", "--expected-min-start-logs", "1"], capture_output=True, text=True),
            '"verdict": "PASS"',
        )

        broken_timeout_xml = os.path.join(td, "broken_timeout.xml")
        with open(broken_timeout_xml, "w", encoding="utf-8") as f:
            f.write('<testsuite name="gametest" tests="1" failures="1" errors="0" skipped="0"><testcase name="hotcoco:repeater_broken"><failure message="(0,0,0) Didn\'t succeed or fail within 16 ticks"/></testcase></testsuite>\n')
        record(
            "15_pos_vanilla_valid_broken_with_log", 0,
            subprocess.run([sys.executable, JUDGE_PY, "vanilla", "--xml", broken_timeout_xml, "--log", good_log, "--structure-nbt", brk_nbt, "--test-instance-json", brk_json, "--expected-tests", "1", "--expected-failures", "1", "--expected-verdict", "FAIL_BROKEN_CIRCUIT_REJECTED", "--expected-test-substr", "repeater_broken", "--expected-fixture-kind", "broken", "--expected-structure-id", "hotcoco:repeater_broken", "--expected-min-start-logs", "1", "--require-timeout-window"], capture_output=True, text=True),
            '"verdict": "FAIL_BROKEN_CIRCUIT_REJECTED"',
        )

        record(
            "16_neg_vanilla_xml_missing_file", 2,
            subprocess.run([sys.executable, JUDGE_PY, "vanilla", "--xml", os.path.join(td, "nope.xml"), "--log", good_log, "--structure-nbt", sig_nbt, "--test-instance-json", sig_json, "--expected-tests", "1", "--expected-failures", "0", "--expected-verdict", "PASS"], capture_output=True, text=True),
            "required file missing",
        )

        zero_xml = os.path.join(td, "zero.xml")
        with open(zero_xml, "w", encoding="utf-8") as f:
            f.write('<testsuite name="gametest" tests="0" failures="0" errors="0" skipped="0"/>\n')
        record(
            "17_neg_vanilla_xml_zero_testcases", 1,
            subprocess.run([sys.executable, JUDGE_PY, "vanilla", "--xml", zero_xml, "--log", good_log, "--structure-nbt", sig_nbt, "--test-instance-json", sig_json, "--expected-tests", "1", "--expected-failures", "0", "--expected-verdict", "PASS"], capture_output=True, text=True),
            "expected 1 testcases",
        )

        wrong_name_xml = os.path.join(td, "wrong_name.xml")
        with open(wrong_name_xml, "w", encoding="utf-8") as f:
            f.write('<testsuite name="gametest" tests="1" failures="0" errors="0" skipped="0"><testcase name="other:wrong"/></testsuite>\n')
        record(
            "18_neg_vanilla_xml_wrong_test_name", 1,
            subprocess.run([sys.executable, JUDGE_PY, "vanilla", "--xml", wrong_name_xml, "--log", good_log, "--structure-nbt", sig_nbt, "--test-instance-json", sig_json, "--expected-tests", "1", "--expected-failures", "0", "--expected-verdict", "PASS", "--expected-test-substr", "repeater_signal"], capture_output=True, text=True),
            "missing expected substring",
        )

        fail_xml = os.path.join(td, "fail.xml")
        with open(fail_xml, "w", encoding="utf-8") as f:
            f.write('<testsuite name="gametest" tests="1" failures="1" errors="0" skipped="0"><testcase name="hotcoco:repeater_signal"><failure message="boom"/></testcase></testsuite>\n')
        record(
            "19_neg_vanilla_xml_unexpected_failure", 1,
            subprocess.run([sys.executable, JUDGE_PY, "vanilla", "--xml", fail_xml, "--log", good_log, "--structure-nbt", sig_nbt, "--test-instance-json", sig_json, "--expected-tests", "1", "--expected-failures", "0", "--expected-verdict", "PASS"], capture_output=True, text=True),
            "unexpected Vanilla GameTest failure count",
        )

        noin_xml = os.path.join(td, "noin.xml")
        with open(noin_xml, "w", encoding="utf-8") as f:
            f.write('<testsuite name="gametest" tests="1" failures="1" errors="0" skipped="0"><testcase name="hotcoco:repeater_no_input"><failure message="(0,0,0) Didn\'t succeed or fail within 16 ticks"/></testcase></testsuite>\n')
        record(
            "20_neg_vanilla_b1_no_input_structure_rejected_as_broken", 1,
            subprocess.run([sys.executable, JUDGE_PY, "vanilla", "--xml", noin_xml, "--log", empty_input_log, "--structure-nbt", noin_nbt, "--test-instance-json", noin_json, "--expected-tests", "1", "--expected-failures", "1", "--expected-verdict", "FAIL_BROKEN_CIRCUIT_REJECTED"], capture_output=True, text=True),
            "got INFRASTRUCTURE_FAILURE",
        )

        record(
            "21_neg_vanilla_b1_intact_nbt_but_zero_log_activations", 1,
            subprocess.run([sys.executable, JUDGE_PY, "vanilla", "--xml", broken_timeout_xml, "--log", empty_input_log, "--structure-nbt", brk_nbt, "--test-instance-json", brk_json, "--expected-tests", "1", "--expected-failures", "1", "--expected-verdict", "FAIL_BROKEN_CIRCUIT_REJECTED"], capture_output=True, text=True),
            "Input wire activation NOT proven",
        )

        non_timeout_xml = os.path.join(td, "non_timeout.xml")
        with open(non_timeout_xml, "w", encoding="utf-8") as f:
            f.write('<testsuite name="gametest" tests="1" failures="1" errors="0" skipped="0"><testcase name="hotcoco:repeater_broken"><failure message="Structure setup crash"/></testcase></testsuite>\n')
        record(
            "22_neg_vanilla_b1_non_timeout_failure_message", 1,
            subprocess.run([sys.executable, JUDGE_PY, "vanilla", "--xml", non_timeout_xml, "--log", good_log, "--structure-nbt", brk_nbt, "--test-instance-json", brk_json, "--expected-tests", "1", "--expected-failures", "1", "--expected-verdict", "FAIL_BROKEN_CIRCUIT_REJECTED"], capture_output=True, text=True),
            "not a verified 16-tick timeout",
        )

        short_inst_json = os.path.join(td, "short_inst.json")
        with open(short_inst_json, "w", encoding="utf-8") as f:
            json.dump({"type": "minecraft:block_based", "environment": "minecraft:default", "max_ticks": 15, "setup_ticks": 2, "structure": "hotcoco:repeater_broken", "required": True}, f)
        record(
            "23_neg_vanilla_b1_max_ticks_below_16", 1,
            subprocess.run([sys.executable, JUDGE_PY, "vanilla", "--xml", broken_timeout_xml, "--log", good_log, "--structure-nbt", brk_nbt, "--test-instance-json", short_inst_json, "--expected-tests", "1", "--expected-failures", "1", "--expected-verdict", "FAIL_BROKEN_CIRCUIT_REJECTED"], capture_output=True, text=True),
            "max_ticks=15 < 16",
        )

        # Phase 0B-R2 Astra B1 live counterexamples!
        rev_rep_nbt = os.path.join(td, "broken_reversed_repeater.nbt")
        write_custom_vanilla_nbt(rev_rep_nbt, include_start=True, include_input_wire=True, repeater_mode="east")
        record(
            "24_neg_vanilla_r2_broken_reversed_repeater_rejected", 1,
            subprocess.run([sys.executable, JUDGE_PY, "vanilla", "--xml", broken_timeout_xml, "--log", good_log, "--structure-nbt", rev_rep_nbt, "--test-instance-json", brk_json, "--expected-tests", "1", "--expected-failures", "1", "--expected-verdict", "FAIL_BROKEN_CIRCUIT_REJECTED", "--expected-fixture-kind", "broken", "--expected-structure-id", "hotcoco:repeater_broken", "--expected-min-start-logs", "1", "--require-timeout-window"], capture_output=True, text=True),
            "Broken/no-input fixture invalid",
        )

        no_start_nbt = os.path.join(td, "no_input_no_start.nbt")
        write_custom_vanilla_nbt(no_start_nbt, include_start=False, include_input_wire=False, repeater_mode="air")
        no_start_xml = os.path.join(td, "no_start.xml")
        with open(no_start_xml, "w", encoding="utf-8") as f:
            f.write('<testsuite name="gametest" tests="1" failures="1" errors="0" skipped="0"><testcase name="hotcoco:repeater_no_input"><failure message="No start test block found"/></testcase></testsuite>\n')
        record(
            "25_neg_vanilla_r2_no_input_missing_start_rejected", 1,
            subprocess.run([sys.executable, JUDGE_PY, "vanilla", "--xml", no_start_xml, "--log", no_start_log, "--structure-nbt", no_start_nbt, "--test-instance-json", noin_json, "--expected-tests", "1", "--expected-failures", "1", "--expected-verdict", "INFRASTRUCTURE_FAILURE", "--expected-fixture-kind", "no_input", "--expected-structure-id", "hotcoco:repeater_no_input", "--expected-min-start-logs", "1", "--require-timeout-window", "--expected-failure-substr", "Structure missing input redstone_wire at (1,1,0)"], capture_output=True, text=True),
            "START log activation count (0) < required minimum (1)",
        )

        # === 26-53: Candidate T Natural-Run Judge Controls (2 pos + 26 neg incl. ALL R1 & R2 Astra B2 counterexamples!) ===
        rep26, rec26 = make_full_report_and_receipt()
        r26, t26, c26 = write_t_artifacts(td, "c26", rep26, rec26)
        record(
            "26_pos_candidate_t_valid_positive_delay2_log1", 0,
            subprocess.run([sys.executable, JUDGE_PY, "candidate-t", "--report", r26, "--trace", t26, "--receipt", c26, "--expected-run-id", "ctrl-run", "--expected-case-id", "repeater_case", "--expected-verdict", "PASS", "--expected-redstone-delay-ticks", "2", "--expected-logical-delay-ticks", "1", "--require-guard-proofs"], capture_output=True, text=True),
            '"actual_verdict": "PASS"',
        )

        rep27, rec27 = make_full_report_and_receipt(expected_outcome="NEGATIVE_BROKEN_REJECT", output_det=False, output_logical_delay=-1, output_redstone_delay=-1)
        r27, t27, c27 = write_t_artifacts(td, "c27", rep27, rec27)
        record(
            "27_pos_candidate_t_valid_negative_16_consecutive_ticks", 0,
            subprocess.run([sys.executable, JUDGE_PY, "candidate-t", "--report", r27, "--trace", t27, "--receipt", c27, "--expected-run-id", "ctrl-run", "--expected-case-id", "repeater_case", "--expected-verdict", "FAIL_BROKEN_CIRCUIT_REJECTED", "--require-guard-proofs"], capture_output=True, text=True),
            '"actual_verdict": "FAIL_BROKEN_CIRCUIT_REJECTED"',
        )

        cand_neg_specs = [
            ("28_neg_candidate_t_mislabeled_controlled_stepping", make_full_report_and_receipt(mode="CONTROLLED_STEPPING"), "ctrl-run", "PASS", -1, -1, False, "", False, 0, 1, "Invalid mode"),
            ("29_neg_candidate_t_unready_chunk_not_negative_pass", make_full_report_and_receipt(expected_outcome="NEGATIVE_BROKEN_REJECT", readiness=False, trigger=False, input_sig=False, summary_valid_ticks=0, actual_tick_events=0, output_det=False), "ctrl-run", "FAIL_BROKEN_CIRCUIT_REJECTED", -1, -1, False, "", False, 0, 1, "got INFRASTRUCTURE_FAILURE"),
            ("30_neg_candidate_t_interrupted_15_ticks_not_negative_pass", make_full_report_and_receipt(expected_outcome="NEGATIVE_BROKEN_REJECT", summary_valid_ticks=15, actual_tick_events=15, output_det=False), "ctrl-run", "FAIL_BROKEN_CIRCUIT_REJECTED", -1, -1, False, "", False, 0, 1, "got INFRASTRUCTURE_FAILURE"),
            ("31_neg_candidate_t_unproven_input_not_negative_pass", make_full_report_and_receipt(expected_outcome="NEGATIVE_BROKEN_REJECT", input_sig=False, output_det=False), "ctrl-run", "FAIL_BROKEN_CIRCUIT_REJECTED", -1, -1, False, "", False, 0, 1, "got INFRASTRUCTURE_FAILURE"),
            ("32_neg_candidate_t_topology_discontinuity", make_full_report_and_receipt(expected_outcome="NEGATIVE_BROKEN_REJECT", topo_disc=True, output_det=False), "ctrl-run", "FAIL_BROKEN_CIRCUIT_REJECTED", -1, -1, False, "", False, 0, 1, "got INFRASTRUCTURE_FAILURE"),
            ("33_neg_candidate_t_region_stall", make_full_report_and_receipt(expected_outcome="NEGATIVE_BROKEN_REJECT", stall=True, output_det=False), "ctrl-run", "FAIL_BROKEN_CIRCUIT_REJECTED", -1, -1, False, "", False, 0, 1, "got INFRASTRUCTURE_FAILURE"),
            ("34_neg_candidate_t_tick_readiness_lost", make_full_report_and_receipt(expected_outcome="NEGATIVE_BROKEN_REJECT", tick_lost=True, output_det=False), "ctrl-run", "FAIL_BROKEN_CIRCUIT_REJECTED", -1, -1, False, "", False, 0, 1, "got INFRASTRUCTURE_FAILURE"),
            ("35_neg_candidate_t_stale_generation_event", make_full_report_and_receipt(case_gen=2, event_gen=1), "ctrl-run", "PASS", 2, 1, False, "", False, 0, 1, "got INFRASTRUCTURE_FAILURE"),
            ("36_neg_candidate_t_nonmonotonic_event_seq", make_full_report_and_receipt(dup_seq=True), "ctrl-run", "PASS", 2, 1, False, "", False, 0, 1, "got INFRASTRUCTURE_FAILURE"),
            ("37_neg_candidate_t_trace_jsonl_line_count_mismatch", make_full_report_and_receipt(), "ctrl-run", "PASS", 2, 1, False, "", True, 0, 1, "trace JSONL content does not exactly match"),
            ("38_neg_candidate_t_positive_redstone_delay_shift_3_ticks", make_full_report_and_receipt(output_redstone_delay=3), "ctrl-run", "PASS", 2, 1, False, "", False, 0, 1, "Positive redstone delay mismatch"),
            ("39_neg_candidate_t_missing_guard_proofs", make_full_report_and_receipt(dup_rej=False), "ctrl-run", "PASS", 2, 1, True, "", False, 0, 1, "report.duplicate_trigger_rejected!=true"),
            ("40_neg_candidate_t_b2_six_invalid_json_lines_in_trace", make_full_report_and_receipt(), "ctrl-run", "PASS", 2, 1, True, "", False, 6, 2, "malformed JSON in trace JSONL"),
            ("41_neg_candidate_t_b2_deleted_all_events_except_start", make_full_report_and_receipt(keep_only_start=True), "ctrl-run", "PASS", 2, 1, False, "", False, 0, 1, "got INFRASTRUCTURE_FAILURE"),
            ("42_neg_candidate_t_b2_neg_last_accept_changed_to_15", make_full_report_and_receipt(expected_outcome="NEGATIVE_BROKEN_REJECT", output_det=False, inject_accept15_last_neg=True), "ctrl-run", "FAIL_BROKEN_CIRCUIT_REJECTED", -1, -1, False, "", False, 0, 1, "contradicts ACCEPT events"),
            ("43_neg_candidate_t_b2_actual_window_1_tick_summary_says_16", make_full_report_and_receipt(expected_outcome="NEGATIVE_BROKEN_REJECT", summary_valid_ticks=16, actual_tick_events=1, output_det=False), "ctrl-run", "FAIL_BROKEN_CIRCUIT_REJECTED", -1, -1, False, "", False, 0, 1, "recomputed 1 consecutive"),
            ("44_neg_candidate_t_b2_pos_logical_delay_forged_81", make_full_report_and_receipt(summary_logical_delay=81), "ctrl-run", "PASS", 2, 1, False, "", False, 0, 1, "contradict recomputed ACCEPT"),
            ("45_neg_candidate_t_b2_last_event_region_id_changed", make_full_report_and_receipt(expected_outcome="NEGATIVE_BROKEN_REJECT", output_det=False, last_event_region_id=99), "ctrl-run", "FAIL_BROKEN_CIRCUIT_REJECTED", -1, -1, False, "", False, 0, 1, "Event region_id changed"),
            ("46_neg_candidate_t_b2_unready_reason_world_not_found_rejected", make_full_report_and_receipt(expected_outcome="NEGATIVE_BROKEN_REJECT", readiness=False, trigger=False, input_sig=False, summary_valid_ticks=0, actual_tick_events=0, output_det=False, fail_reason="Readiness handshake failed: World not found: world"), "ctrl-run", "INFRASTRUCTURE_FAILURE", -1, -1, False, "isPositionTickingWithEntitiesLoaded=false", False, 0, 1, "missing required diagnostic substring"),
            ("47_neg_candidate_t_b2_receipt_real_trigger_invocations_2", make_full_report_and_receipt(real_trigger_invocations=2), "ctrl-run", "PASS", 2, 1, True, "", False, 0, 1, "receipt.real_trigger_invocations=2!=1"),
            # Phase 0B-R2 Astra B2 replay counterexamples!
            ("48_neg_candidate_t_r2_neg_16_accept_replaced_with_air", make_full_report_and_receipt(expected_outcome="NEGATIVE_BROKEN_REJECT", output_det=False, accept_block_id="minecraft:air"), "ctrl-run", "FAIL_BROKEN_CIRCUIT_REJECTED", -1, -1, False, "", False, 0, 1, "observed unexpected block_id='minecraft:air'"),
            ("49_neg_candidate_t_r2_neg_deleted_signal_fields", make_full_report_and_receipt(expected_outcome="NEGATIVE_BROKEN_REJECT", output_det=False, delete_signal_fields=True), "ctrl-run", "FAIL_BROKEN_CIRCUIT_REJECTED", -1, -1, False, "", False, 0, 1, "Event schema violation"),
            ("50_neg_candidate_t_r2_pos_accept_coords_shifted_80", make_full_report_and_receipt(accept_x_pos=80), "ctrl-run", "PASS", 2, 1, False, "", False, 0, 1, "observed wrong ACCEPT pos=[80, 100, 32]"),
            ("51_neg_candidate_t_r2_receipt_string_false_rejected", make_full_report_and_receipt(second_blocked="false"), "ctrl-run", "PASS", 2, 1, True, "", False, 0, 1, "executor receipt schema/type violation"),
            ("52_neg_candidate_t_r2_swapped_old_run_id_rejected", make_full_report_and_receipt(run_id="old-run-2026"), "current-run-2026", "PASS", 2, 1, True, "", False, 0, 1, "run_id mismatch against current session"),
            ("53_neg_candidate_t_r2_missing_accept_mid_window_not_negative_pass", make_full_report_and_receipt(expected_outcome="NEGATIVE_BROKEN_REJECT", output_det=False, summary_valid_ticks=1, actual_tick_events=1, fail_reason="Observed ACCEPT TestBlockEntity missing or wrong mode at [36,100,32] on tick 102"), "ctrl-run", "FAIL_BROKEN_CIRCUIT_REJECTED", -1, -1, False, "", False, 0, 1, "got INFRASTRUCTURE_FAILURE"),
        ]
        for cname, (rep, rec), exp_run_id, exp_v, exp_rd, exp_ld, req_g, exp_fsub, drop_t, bad_jl, exp_rc, substr in cand_neg_specs:
            rp, tp, cp = write_t_artifacts(td, cname, rep, rec, drop_trace_line=drop_t, invalid_trace_lines=bad_jl)
            cmd = [sys.executable, JUDGE_PY, "candidate-t", "--report", rp, "--trace", tp, "--receipt", cp, "--expected-run-id", exp_run_id, "--expected-case-id", "repeater_case", "--expected-verdict", exp_v]
            if exp_rd >= 0:
                cmd += ["--expected-redstone-delay-ticks", str(exp_rd)]
            if exp_ld >= 0:
                cmd += ["--expected-logical-delay-ticks", str(exp_ld)]
            if req_g:
                cmd.append("--require-guard-proofs")
            if exp_fsub:
                cmd += ["--expected-failure-substr", exp_fsub]
            record(cname, exp_rc, subprocess.run(cmd, capture_output=True, text=True), substr)

        # === 54-65: L2 Collector & Provenance Controls (5 R1 + 7 R2 Astra B4 probes!) ===
        good_api_xml = '<testsuite name="ApiTest" tests="2" skipped="0" failures="0" errors="0"><testcase classname="A" name="t1"/><testcase classname="A" name="t2"/></testsuite>\n'
        good_srv_xml = '<testsuite name="SrvTest" tests="1" skipped="0" failures="0" errors="0"><testcase classname="S" name="t1"/></testsuite>\n'
        l2_root, l2_cmds, l2_out = make_fake_l2_workspace(td, "ok", good_api_xml, good_srv_xml)
        record(
            "54_pos_l2_collector_valid_junit_and_18_disabled_cmds", 0,
            subprocess.run([sys.executable, COLLECT_L2_PY, "--allow-synthetic-xml-unit-test", "--upstream-folia", l2_root, "--disabled-commands-json", l2_cmds, "--out-json", l2_out], capture_output=True, text=True),
            '"failed": 0',
        )

        failed_srv_xml = '<testsuite name="SrvTest" tests="2" skipped="0" failures="2" errors="0"><testcase classname="S" name="f1"><failure message="boom1"/></testcase><testcase classname="S" name="f2"><failure message="boom2"/></testcase></testsuite>\n'
        l2_root2, l2_cmds2, l2_out2 = make_fake_l2_workspace(td, "fail2", good_api_xml, failed_srv_xml)
        record(
            "55_neg_l2_b4_two_failed_junit_tests", 1,
            subprocess.run([sys.executable, COLLECT_L2_PY, "--allow-synthetic-xml-unit-test", "--upstream-folia", l2_root2, "--disabled-commands-json", l2_cmds2, "--out-json", l2_out2], capture_output=True, text=True),
            "test failures/errors",
        )

        zero_srv_xml = '<testsuite name="EmptyTest" tests="0" skipped="0" failures="0" errors="0"/>\n'
        l2_root3, l2_cmds3, l2_out3 = make_fake_l2_workspace(td, "zero", good_api_xml, zero_srv_xml)
        record(
            "56_neg_l2_b4_zero_testcases", 1,
            subprocess.run([sys.executable, COLLECT_L2_PY, "--allow-synthetic-xml-unit-test", "--upstream-folia", l2_root3, "--disabled-commands-json", l2_cmds3, "--out-json", l2_out3], capture_output=True, text=True),
            "empty JUnit XML suite file",
        )

        inflated_srv_xml = '<testsuite name="InflatedTest" tests="777" skipped="0" failures="0" errors="0"><testcase classname="S" name="only1"/></testsuite>\n'
        l2_root4, l2_cmds4, l2_out4 = make_fake_l2_workspace(td, "inflated777", good_api_xml, inflated_srv_xml)
        record(
            "57_neg_l2_b4_xml_tests_777_with_1_testcase", 1,
            subprocess.run([sys.executable, COLLECT_L2_PY, "--allow-synthetic-xml-unit-test", "--upstream-folia", l2_root4, "--disabled-commands-json", l2_cmds4, "--out-json", l2_out4], capture_output=True, text=True),
            "XML attribute mismatch",
        )

        l2_root5, l2_cmds5, l2_out5 = make_fake_l2_workspace(td, "badcmd", good_api_xml, good_srv_xml, cmds_override={"tick": True})
        record(
            "58_neg_l2_b4_contradictory_tick_true_in_disabled_cmds", 1,
            subprocess.run([sys.executable, COLLECT_L2_PY, "--allow-synthetic-xml-unit-test", "--upstream-folia", l2_root5, "--disabled-commands-json", l2_cmds5, "--out-json", l2_out5], capture_output=True, text=True),
            "disabled-commands summary contradiction",
        )

        # Phase 0B-R2 Astra B4 probes!
        nested_fail_xml = '<testsuite name="Outer"><testsuite name="Inner" tests="1" failures="1"><testcase classname="N" name="bad"><failure message="nested boom"/></testcase></testsuite></testsuite>\n'
        l2_root6, l2_cmds6, l2_out6 = make_fake_l2_workspace(td, "nestedfail", good_api_xml, nested_fail_xml)
        record(
            "59_neg_l2_r2_nested_failure_in_testsuite_rejected", 1,
            subprocess.run([sys.executable, COLLECT_L2_PY, "--allow-synthetic-xml-unit-test", "--upstream-folia", l2_root6, "--disabled-commands-json", l2_cmds6, "--out-json", l2_out6], capture_output=True, text=True),
            "test failures/errors",
        )

        l2_root7, l2_cmds7, l2_out7 = make_fake_l2_workspace(td, "mixedempty", good_api_xml, good_srv_xml, extra_srv_xmls={"TEST-empty.xml": zero_srv_xml})
        record(
            "60_neg_l2_r2_empty_xml_mixed_into_valid_dir_rejected", 1,
            subprocess.run([sys.executable, COLLECT_L2_PY, "--allow-synthetic-xml-unit-test", "--upstream-folia", l2_root7, "--disabled-commands-json", l2_cmds7, "--out-json", l2_out7], capture_output=True, text=True),
            "empty JUnit XML suite file",
        )

        # Strict provenance mode (DEFAULT ON - NO --allow-synthetic-xml-unit-test!)
        distinct_dummy_paper = os.path.join(td, "distinct_dummy_paper")
        os.makedirs(distinct_dummy_paper, exist_ok=True)
        record(
            "61_neg_l2_r2_strict_provenance_rejects_non_git_temp_dir", 1,
            subprocess.run([sys.executable, COLLECT_L2_PY, "--upstream-folia", l2_root, "--upstream-paper", distinct_dummy_paper, "--disabled-commands-json", l2_cmds, "--out-json", l2_out], capture_output=True, text=True),
            "NOT a valid Git working tree",
        )

        record(
            "62_neg_l2_r2_strict_provenance_rejects_same_dir_folia_and_paper", 1,
            subprocess.run([sys.executable, COLLECT_L2_PY, "--upstream-folia", l2_root, "--upstream-paper", l2_root, "--disabled-commands-json", l2_cmds, "--out-json", l2_out], capture_output=True, text=True),
            "SAME canonical directory",
        )

        # Fake git repo with wrong commit HEAD
        fake_git_dir = os.path.join(td, "fake_git_repo")
        os.makedirs(fake_git_dir, exist_ok=True)
        subprocess.run(["git", "init", "-q", fake_git_dir], check=True)
        with open(os.path.join(fake_git_dir, "README.txt"), "w", encoding="utf-8") as f:
            f.write("fake\n")
        subprocess.run(["git", "-C", fake_git_dir, "config", "user.email", "test@example.com"], check=True)
        subprocess.run(["git", "-C", fake_git_dir, "config", "user.name", "Test"], check=True)
        subprocess.run(["git", "-C", fake_git_dir, "add", "README.txt"], check=True)
        subprocess.run(["git", "-C", fake_git_dir, "commit", "-q", "-m", "fake"], check=True)
        record(
            "63_neg_l2_r2_strict_provenance_rejects_wrong_git_commit", 1,
            subprocess.run([sys.executable, COLLECT_L2_PY, "--upstream-folia", fake_git_dir, "--upstream-paper", distinct_dummy_paper, "--disabled-commands-json", l2_cmds, "--out-json", l2_out], capture_output=True, text=True),
            "Git HEAD mismatch",
        )

        # Year-2000 stale XML timestamp check
        stale_dir = os.path.join(td, "stale_xml_dir")
        os.makedirs(stale_dir, exist_ok=True)
        stale_xml = os.path.join(stale_dir, "TEST-y2k.xml")
        with open(stale_xml, "w", encoding="utf-8") as f:
            f.write(good_srv_xml)
        os.utime(stale_xml, (946684800, 946684800))  # 2000-01-01T00:00:00Z
        record(
            "64_neg_l2_r2_strict_provenance_rejects_year2000_xml_mtime", 1,
            subprocess.run([sys.executable, "-c", f"import sys; sys.path.insert(0, {SCRIPT_DIR!r}); import collect_l2_inventory as m; m.parse_junit_dir({stale_dir!r}, 'y2k', min_mtime_epoch=1700000000)"], capture_output=True, text=True),
            "stale XML timestamp",
        )

        # Tampered receipt XML manifest SHA-256 check
        bad_rec_path = os.path.join(td, "bad_l2_receipt.json")
        with open(bad_rec_path, "w", encoding="utf-8") as f:
            json.dump({
                "run_id": "tampered-run", "repo_role": "upstream-folia",
                "actual_git_head": "acf6733ddebcb4b1cd07360d11370c530b8125a2",
                "git_clean": True, "exit_code": 0, "started_epoch": 1760000000, "finished_epoch": 1760000100,
                "gradle_tasks": [":folia-api:test --rerun", ":folia-server:test --rerun"],
                "api_xml_count": 1, "server_xml_count": 1,
                "api_xml_manifest_sha256": "0" * 64, "server_xml_manifest_sha256": "0" * 64,
            }, f)
        record(
            "65_neg_l2_r2_strict_provenance_rejects_receipt_manifest_tamper", 1,
            subprocess.run([sys.executable, "-c", f"import sys; sys.path.insert(0, {SCRIPT_DIR!r}); import collect_l2_inventory as m; m.verify_test_receipt({bad_rec_path!r}, 'upstream-folia', 'acf6733ddebcb4b1cd07360d11370c530b8125a2', {{'xml_manifest_sha256':'1'*64,'xml_suite_files':1}}, {{'xml_manifest_sha256':'1'*64,'xml_suite_files':1}})"], capture_output=True, text=True),
            "API XML manifest SHA-256 mismatch",
        )

        # === 66-69: Bash helper & sandbox non-destructive controls ===
        log_err = os.path.join(td, "err.console.log")
        with open(log_err, "w", encoding="utf-8") as f:
            f.write("[12:00:00 INFO]: ok\n[12:00:01 ERROR]: boom\n")
        record(
            "66_neg_bash_log_contains_ERROR", 1,
            run_bash_lib_case(f'assert_no_error_logs "{log_err.replace(chr(92), "/")}"'),
            "found ERROR/FATAL entries",
        )

        unreadable = os.path.join(td, "unreadable.console.log")
        with open(unreadable, "w", encoding="utf-8") as f:
            f.write("[12:00:00 INFO]: ok\n")
        if os.name == "nt":
            GENERIC_READ = 0x80000000
            OPEN_EXISTING = 3
            handle = ctypes.windll.kernel32.CreateFileW(unreadable, GENERIC_READ, 0, None, OPEN_EXISTING, 0, None)
            try:
                record("67_neg_bash_log_unreadable_rc2", 2, run_bash_lib_case(f'assert_no_error_logs "{unreadable.replace(chr(92), "/")}"'), "FAIL:")
            finally:
                if handle and handle != -1:
                    ctypes.windll.kernel32.CloseHandle(handle)
        else:
            os.chmod(unreadable, 0o000)
            try:
                record("67_neg_bash_log_unreadable_rc2", 2, run_bash_lib_case(f'assert_no_error_logs "{unreadable}"'), "required file is not readable")
            finally:
                os.chmod(unreadable, 0o600)

        fake_jar = os.path.join(td, "fake.jar")
        with open(fake_jar, "wb") as f:
            f.write(b"fake")
        record(
            "68_neg_bash_jar_sha256_mismatch", 1,
            run_bash_lib_case(f'verify_file_sha256 "{fake_jar.replace(chr(92), "/")}" "0b9026c1dabf8da468c660b7b86901d57699b2772b0bb3ebc84e3ff79a39bdb7" "test-u"'),
            "SHA-256 mismatch",
        )

        nonempty = os.path.join(td, "nonempty_sandbox")
        os.makedirs(nonempty, exist_ok=True)
        with open(os.path.join(nonempty, "keep.txt"), "w", encoding="utf-8") as f:
            f.write("keep")
        record(
            "69_neg_bash_refuse_overwrite_nonempty_sandbox", 1,
            subprocess.run(["bash", VERIFY_SH, fake_jar, fake_jar, td, nonempty, "25576", distinct_dummy_paper], capture_output=True, text=True),
            "already exists and is non-empty",
        )

        # === 70: Layer 1 Oracle 33-case self-check positive control (cross-platform os.pathsep!) ===
        oracle_cp = os.pathsep.join([spi_jar, oracle_jar])
        record(
            "70_pos_layer1_oracle_33_selfchecks", 0,
            subprocess.run(["java", "-cp", oracle_cp, "io.hotcoco.oracle.OracleSelfCheckMain"], capture_output=True, text=True),
            '"passed_self_checks": 33',
        )

        # === 71-83: Phase 0B-R2 Final Pre-Merge Regression Controls (ALL Astra B1, B2, B4 findings!) ===
        wrong_ns_copy_xml = os.path.join(td, "wrong_ns_copy.xml")
        with open(wrong_ns_copy_xml, "w", encoding="utf-8") as f:
            f.write('<testsuite name="gametest" tests="1" failures="1" errors="0" skipped="0"><testcase name="other:repeater_broken_copy"><failure message="(0,0,0) Didn\'t succeed or fail within 16 ticks"/></testcase></testsuite>\n')
        record(
            "71_neg_vanilla_r3_wrong_namespace_substring_copy_rejected", 1,
            subprocess.run([sys.executable, JUDGE_PY, "vanilla", "--xml", wrong_ns_copy_xml, "--log", good_log, "--structure-nbt", brk_nbt, "--test-instance-json", brk_json, "--expected-tests", "1", "--expected-failures", "1", "--expected-verdict", "FAIL_BROKEN_CIRCUIT_REJECTED", "--expected-test-substr", "repeater_broken", "--expected-fixture-kind", "broken", "--expected-structure-id", "hotcoco:repeater_broken", "--expected-min-start-logs", "1", "--require-timeout-window"], capture_output=True, text=True),
            "does not match expected exact test ID",
        )

        nested_777_xml = os.path.join(td, "nested_777.xml")
        with open(nested_777_xml, "w", encoding="utf-8") as f:
            f.write('<testsuites><testsuite name="inner" tests="777" failures="0" errors="0" skipped="0"><testcase name="hotcoco:repeater_signal"/></testsuite></testsuites>\n')
        record(
            "72_neg_vanilla_r3_inner_nested_testsuite_tests_777_rejected", 1,
            subprocess.run([sys.executable, JUDGE_PY, "vanilla", "--xml", nested_777_xml, "--log", good_log, "--structure-nbt", sig_nbt, "--test-instance-json", sig_json, "--expected-tests", "1", "--expected-failures", "0", "--expected-verdict", "PASS", "--expected-fixture-kind", "signal", "--expected-structure-id", "hotcoco:repeater_signal"], capture_output=True, text=True),
            "XML tests attribute (777) != actual tests count (1)",
        )

        record(
            "73_neg_vanilla_r3_no_input_contradictory_log_activations_rejected", 1,
            subprocess.run([sys.executable, JUDGE_PY, "vanilla", "--xml", noin_xml, "--log", good_log, "--structure-nbt", noin_nbt, "--test-instance-json", noin_json, "--expected-tests", "1", "--expected-failures", "1", "--expected-verdict", "INFRASTRUCTURE_FAILURE", "--expected-fixture-kind", "no_input", "--expected-structure-id", "hotcoco:repeater_no_input", "--expected-min-start-logs", "1", "--require-timeout-window", "--expected-failure-substr", "Structure missing input redstone_wire at (1,1,0)"], capture_output=True, text=True),
            "log/fixture contradiction",
        )

        half_paired_400_xml = os.path.join(td, "verify400_synth.xml")
        with open(half_paired_400_xml, "w", encoding="utf-8") as f:
            tcs_xml = "".join('<testcase name="hotcoco:repeater_signal"/>' for _ in range(400))
            f.write(f'<testsuite name="gametest" tests="400" failures="0" errors="0" skipped="0">{tcs_xml}</testsuite>\n')
        half_paired_400_log = os.path.join(td, "verify400_half_paired.log")
        with open(half_paired_400_log, "w", encoding="utf-8") as f:
            for i in range(400):
                sx = i * 10
                f.write(f"[12:00:00 INFO]: Test start (at BlockPos{{x={sx}, y=1, z=0}}): HOTCOCO_START_TRIGGERED\n")
                if i < 200:
                    # Emit 2 LOG proofs for only the first 200 instances (400 raw LOGs total, but 200..399 have 0!)
                    f.write(f"[12:00:00 INFO]: Test log (at BlockPos{{x={sx + 1}, y=1, z=2}}): HOTCOCO_INPUT_WIRE_ACTIVATED\n")
                    f.write(f"[12:00:00 INFO]: Test log (at BlockPos{{x={sx + 1}, y=1, z=2}}): HOTCOCO_INPUT_WIRE_ACTIVATED\n")
        record(
            "74_neg_vanilla_r3_verify400_half_paired_logs_rejected", 1,
            subprocess.run([sys.executable, JUDGE_PY, "vanilla", "--xml", half_paired_400_xml, "--log", half_paired_400_log, "--structure-nbt", sig_nbt, "--test-instance-json", sig_json, "--expected-tests", "400", "--expected-failures", "0", "--expected-verdict", "PASS", "--expected-test-id", "hotcoco:repeater_signal", "--expected-fixture-kind", "signal", "--expected-structure-id", "hotcoco:repeater_signal", "--expected-min-start-logs", "400"], capture_output=True, text=True),
            "paired 200/400 START<->LOG BlockPos pairs",
        )

        # Candidate T B2 pre-merge controls (valid missing-accept + 5 Astra tampering variants!)
        rep75, rec75 = make_full_report_and_receipt(
            expected_outcome="NEGATIVE_BROKEN_REJECT", scenario="INFRA_MISSING_ACCEPT",
            output_det=False, summary_valid_ticks=1, actual_tick_events=1,
            fail_reason="Observed ACCEPT TestBlockEntity missing or wrong mode at [36,100,32] on tick 102",
        )
        r75, t75, c75 = write_t_artifacts(td, "c75_valid_ma", rep75, rec75)
        record(
            "75_pos_candidate_t_r3_valid_missing_accept_recomputes_1_tick", 0,
            subprocess.run([sys.executable, JUDGE_PY, "candidate-t", "--report", r75, "--trace", t75, "--receipt", c75, "--expected-run-id", "ctrl-run", "--expected-case-id", "repeater_case", "--expected-verdict", "INFRASTRUCTURE_FAILURE", "--expected-failure-substr", "Observed ACCEPT TestBlockEntity missing or wrong mode"], capture_output=True, text=True),
            '"recomputed_valid_logical_ticks": 1',
        )

        rep76, rec76 = make_full_report_and_receipt(
            expected_outcome="NEGATIVE_BROKEN_REJECT", scenario="INFRA_MISSING_ACCEPT",
            output_det=False, summary_valid_ticks=1, actual_tick_events=1, drop_all_events=True,
            fail_reason="Observed ACCEPT TestBlockEntity missing or wrong mode at [36,100,32] on tick 102",
        )
        r76, t76, c76 = write_t_artifacts(td, "c76_ma_no_events", rep76, rec76)
        record(
            "76_neg_candidate_t_r3_missing_accept_deleted_events_rejected", 1,
            subprocess.run([sys.executable, JUDGE_PY, "candidate-t", "--report", r76, "--trace", t76, "--receipt", c76, "--expected-run-id", "ctrl-run", "--expected-case-id", "repeater_case", "--expected-verdict", "INFRASTRUCTURE_FAILURE"], capture_output=True, text=True),
            "artifact consistency violation",
        )

        rep77, rec77 = make_full_report_and_receipt(
            expected_outcome="NEGATIVE_BROKEN_REJECT", scenario="INFRA_MISSING_ACCEPT",
            output_det=False, summary_valid_ticks=1, actual_tick_events=1, real_trigger_invocations=0,
            fail_reason="Observed ACCEPT TestBlockEntity missing or wrong mode at [36,100,32] on tick 102",
        )
        r77, t77, c77 = write_t_artifacts(td, "c77_ma_trig0", rep77, rec77)
        record(
            "77_neg_candidate_t_r3_missing_accept_real_triggers_0_rejected", 1,
            subprocess.run([sys.executable, JUDGE_PY, "candidate-t", "--report", r77, "--trace", t77, "--receipt", c77, "--expected-run-id", "ctrl-run", "--expected-case-id", "repeater_case", "--expected-verdict", "INFRASTRUCTURE_FAILURE"], capture_output=True, text=True),
            "receipt.real_trigger_invocations=0!=1",
        )

        rep78, rec78 = make_full_report_and_receipt(
            expected_outcome="NEGATIVE_BROKEN_REJECT", scenario="INFRA_MISSING_ACCEPT",
            output_det=False, summary_valid_ticks=1, actual_tick_events=1,
            fail_reason="Observed ACCEPT TestBlockEntity missing or wrong mode at [36,100,32] on tick 134",
        )
        r78, t78, c78 = write_t_artifacts(td, "c78_ma_tick134", rep78, rec78)
        record(
            "78_neg_candidate_t_r3_missing_accept_abort_tick_134_rejected", 1,
            subprocess.run([sys.executable, JUDGE_PY, "candidate-t", "--report", r78, "--trace", t78, "--receipt", c78, "--expected-run-id", "ctrl-run", "--expected-case-id", "repeater_case", "--expected-verdict", "INFRASTRUCTURE_FAILURE"], capture_output=True, text=True),
            "abort tick 134 contradicts event timeline",
        )

        rep79, rec79 = make_full_report_and_receipt(
            expected_outcome="NEGATIVE_BROKEN_REJECT", scenario="INFRA_UNREADY_CHUNK",
            readiness=False, trigger=False, input_sig=False, summary_valid_ticks=0, actual_tick_events=0,
            output_det=False, real_trigger_invocations=1,
            fail_reason="Readiness handshake failed: Primary chunk (64,64) not tick-ready (isPositionTickingWithEntitiesLoaded=false)",
        )
        r79, t79, c79 = write_t_artifacts(td, "c79_unready_trig1", rep79, rec79)
        record(
            "79_neg_candidate_t_r3_unready_chunk_real_triggers_1_rejected", 1,
            subprocess.run([sys.executable, JUDGE_PY, "candidate-t", "--report", r79, "--trace", t79, "--receipt", c79, "--expected-run-id", "ctrl-run", "--expected-case-id", "repeater_case", "--expected-verdict", "INFRASTRUCTURE_FAILURE", "--expected-failure-substr", "isPositionTickingWithEntitiesLoaded=false"], capture_output=True, text=True),
            "receipt.real_trigger_invocations=1!=0",
        )

        rep80, rec80 = make_full_report_and_receipt(
            expected_outcome="NEGATIVE_BROKEN_REJECT", output_det=False,
            inject_output_wire_before_start=True,
        )
        r80, t80, c80 = write_t_artifacts(td, "c80_prestart_outwire", rep80, rec80)
        record(
            "80_neg_candidate_t_r3_neg_output_wire_lit_before_start_rejected", 1,
            subprocess.run([sys.executable, JUDGE_PY, "candidate-t", "--report", r80, "--trace", t80, "--receipt", c80, "--expected-run-id", "ctrl-run", "--expected-case-id", "repeater_case", "--expected-verdict", "FAIL_BROKEN_CIRCUIT_REJECTED", "--require-guard-proofs"], capture_output=True, text=True),
            "got FAIL_MISMATCH",
        )

        # B4 L2 receipt gradle_tasks=["help"] & omitting standalone Paper rejections!
        help_rec_path = os.path.join(td, "help_l2_receipt.json")
        with open(help_rec_path, "w", encoding="utf-8") as f:
            json.dump({
                "run_id": "help-run", "repo_role": "upstream-folia",
                "actual_git_head": "acf6733ddebcb4b1cd07360d11370c530b8125a2",
                "git_clean": True, "exit_code": 0, "started_epoch": 1760000000, "finished_epoch": 1760000100,
                "gradle_tasks": ["help"],
                "api_xml_count": 1, "server_xml_count": 1,
                "api_xml_manifest_sha256": "1" * 64, "server_xml_manifest_sha256": "1" * 64,
            }, f)
        record(
            "81_neg_l2_r3_receipt_gradle_tasks_help_rejected", 1,
            subprocess.run([sys.executable, "-c", f"import sys; sys.path.insert(0, {SCRIPT_DIR!r}); import collect_l2_inventory as m; m.verify_test_receipt({help_rec_path!r}, 'upstream-folia', 'acf6733ddebcb4b1cd07360d11370c530b8125a2', {{'xml_manifest_sha256':'1'*64,'xml_suite_files':1}}, {{'xml_manifest_sha256':'1'*64,'xml_suite_files':1}})"], capture_output=True, text=True),
            "receipt gradle_tasks invalid",
        )

        record(
            "82_neg_l2_r3_strict_provenance_omitting_paper_rejected", 1,
            subprocess.run([sys.executable, COLLECT_L2_PY, "--upstream-folia", l2_root, "--disabled-commands-json", l2_cmds, "--out-json", l2_out], capture_output=True, text=True),
            "requires --upstream-paper",
        )

        record(
            "83_neg_bash_r3_verify_sh_omitting_paper_rejected", 1,
            subprocess.run(["bash", VERIFY_SH, fake_jar, fake_jar, td, os.path.join(td, "fresh_sb"), "25576"], capture_output=True, text=True),
            "standalone Paper 5d4f9bd0 cannot be omitted",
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
