#!/usr/bin/env python3
"""Strict fail-closed Phase 0B-R1 dual-end judge (Vanilla 26.2 GameTest + Candidate T JSON/JSONL/Receipt).

Closes B1 & B2 completely:
  - Vanilla: verifies XML, test_instance JSON (max_ticks >= 16, setup_ticks == 2), gzipped NBT structure
    (START, input wire, LOG tap branch, ACCEPT), Vanilla console log HOTCOCO_INPUT_WIRE_ACTIVATED count
    >= expected_tests, and exact full-window timeout message. Missing input wire is classified
    INFRASTRUCTURE_FAILURE, NEVER FAIL_BROKEN_CIRCUIT_REJECTED!
  - Candidate T: parses EVERY JSONL line strictly (malformed JSON -> rc=2), enforces exact deep equality
    with report["events"], cross-binds executor-receipt.json (including real_trigger_invocations == 1 and
    pre-side-effect duplicate/stale trigger blocking), recomputes T0/R0, input wire activation at
    [startX+1, startY, startZ], >= 16 consecutive REGION_TICK_END ticks, uniform region_id across ALL events,
    and ACCEPT delays directly from events, and optionally checks exact --expected-failure-substr.

Exit codes:
  0 - Evaluated artifact matched exact expected Phase 0B-R1 verdict & invariants.
  1 - Artifact failed assertions or verdict did not match expected outcome.
  2 - Input file missing, empty (when non-empty required), unreadable, or malformed JSON/XML/NBT.
"""

import argparse
import gzip
import json
import os
import re
import struct
import sys
import xml.etree.ElementTree as ET


INPUT_LOG_RE = re.compile(r"Test log \(at BlockPos\{[^}]+\}\): HOTCOCO_INPUT_WIRE_ACTIVATED")
START_LOG_RE = re.compile(r"Test start \(at BlockPos\{[^}]+\}\): HOTCOCO_START_TRIGGERED")


def require_readable(path: str, allow_empty: bool = False) -> None:
    if not os.path.isfile(path):
        print(f"FAIL: required file missing: {path}", file=sys.stderr)
        sys.exit(2)
    if not os.access(path, os.R_OK):
        print(f"FAIL: required file unreadable: {path}", file=sys.stderr)
        sys.exit(2)
    if not allow_empty and os.path.getsize(path) == 0:
        print(f"FAIL: required file empty: {path}", file=sys.stderr)
        sys.exit(2)


# --- Minimal zero-dependency gzipped NBT reader for Vanilla structure .nbt inspection ---

class _NbtReader:
    def __init__(self, data: bytes):
        self.data = data
        self.pos = 0

    def read(self, n: int) -> bytes:
        if self.pos + n > len(self.data):
            raise ValueError("Unexpected EOF in NBT stream")
        out = self.data[self.pos : self.pos + n]
        self.pos += n
        return out

    def read_str(self) -> str:
        (ln,) = struct.unpack(">H", self.read(2))
        return self.read(ln).decode("utf-8")

    def read_payload(self, tag_type: int):
        if tag_type == 1:
            return struct.unpack(">b", self.read(1))[0]
        if tag_type == 2:
            return struct.unpack(">h", self.read(2))[0]
        if tag_type == 3:
            return struct.unpack(">i", self.read(4))[0]
        if tag_type == 4:
            return struct.unpack(">q", self.read(8))[0]
        if tag_type == 5:
            return struct.unpack(">f", self.read(4))[0]
        if tag_type == 6:
            return struct.unpack(">d", self.read(8))[0]
        if tag_type == 7:
            (ln,) = struct.unpack(">i", self.read(4))
            return list(self.read(ln))
        if tag_type == 8:
            return self.read_str()
        if tag_type == 9:
            elem_type = struct.unpack(">B", self.read(1))[0]
            (ln,) = struct.unpack(">i", self.read(4))
            return [self.read_payload(elem_type) for _ in range(ln)]
        if tag_type == 10:
            out = {}
            while True:
                t = struct.unpack(">B", self.read(1))[0]
                if t == 0:
                    break
                name = self.read_str()
                out[name] = self.read_payload(t)
            return out
        if tag_type == 11:
            (ln,) = struct.unpack(">i", self.read(4))
            return [struct.unpack(">i", self.read(4))[0] for _ in range(ln)]
        if tag_type == 12:
            (ln,) = struct.unpack(">i", self.read(4))
            return [struct.unpack(">q", self.read(8))[0] for _ in range(ln)]
        raise ValueError(f"Unsupported NBT tag type: {tag_type}")


def parse_gzip_nbt(path: str) -> dict:
    require_readable(path)
    try:
        with gzip.open(path, "rb") as f:
            raw = f.read()
        rdr = _NbtReader(raw)
        root_type = struct.unpack(">B", rdr.read(1))[0]
        if root_type != 10:
            raise ValueError(f"Root tag must be compound (10), got {root_type}")
        _ = rdr.read_str()
        return rdr.read_payload(10)
    except Exception as exc:
        print(f"FAIL: malformed structure NBT {path}: {exc}", file=sys.stderr)
        sys.exit(2)


def inspect_vanilla_structure(nbt_path: str) -> dict:
    root = parse_gzip_nbt(nbt_path)
    palette = root.get("palette", [])
    blocks = root.get("blocks", [])
    by_pos = {}
    for blk in blocks:
        pos = tuple(blk.get("pos", []))
        st_idx = blk.get("state", -1)
        pal = palette[st_idx] if 0 <= st_idx < len(palette) else {}
        by_pos[pos] = {
            "name": pal.get("Name", ""),
            "props": pal.get("Properties", {}) or {},
            "nbt": blk.get("nbt", {}) or {},
        }

    def blk_at(p):
        return by_pos.get(p, {"name": "", "props": {}, "nbt": {}})

    start_b = blk_at((0, 1, 0))
    in_wire_b = blk_at((1, 1, 0))
    tap_wire_b = blk_at((1, 1, 1))
    log_b = blk_at((1, 1, 2))
    rep_b = blk_at((2, 1, 0))
    out_wire_b = blk_at((3, 1, 0))
    acc_b = blk_at((4, 1, 0))

    has_start = start_b["name"] == "minecraft:test_block" and start_b["props"].get("mode") == "start"
    has_accept = acc_b["name"] == "minecraft:test_block" and acc_b["props"].get("mode") == "accept"
    has_tap_wire = tap_wire_b["name"] == "minecraft:redstone_wire"
    has_log_block = (
        log_b["name"] == "minecraft:test_block"
        and log_b["props"].get("mode") == "log"
        and log_b["nbt"].get("message") == "HOTCOCO_INPUT_WIRE_ACTIVATED"
    )
    has_input_wire = in_wire_b["name"] == "minecraft:redstone_wire"
    has_output_wire = out_wire_b["name"] == "minecraft:redstone_wire"
    has_repeater = rep_b["name"] == "minecraft:repeater"

    return {
        "data_version": root.get("DataVersion"),
        "size": root.get("size"),
        "has_start": has_start,
        "has_accept": has_accept,
        "has_tap_wire": has_tap_wire,
        "has_log_block": has_log_block,
        "has_input_wire": has_input_wire,
        "has_output_wire": has_output_wire,
        "has_repeater": has_repeater,
        "fixture_core_valid": has_start and has_accept and has_tap_wire and has_log_block and has_output_wire,
    }


def judge_vanilla(args) -> int:
    require_readable(args.xml)
    require_readable(args.log)
    require_readable(args.structure_nbt)
    require_readable(args.test_instance_json)

    try:
        tree = ET.parse(args.xml)
        root = tree.getroot()
    except Exception as exc:
        print(f"FAIL: malformed XML {args.xml}: {exc}", file=sys.stderr)
        return 2

    if root.tag not in ("testsuite", "testsuites"):
        print(f"FAIL: unexpected XML root tag '{root.tag}' in {args.xml}", file=sys.stderr)
        return 2

    try:
        with open(args.test_instance_json, encoding="utf-8") as f:
            test_inst = json.load(f)
    except Exception as exc:
        print(f"FAIL: malformed test_instance JSON {args.test_instance_json}: {exc}", file=sys.stderr)
        return 2

    struct_info = inspect_vanilla_structure(args.structure_nbt)

    try:
        with open(args.log, encoding="utf-8", errors="replace") as f:
            log_text = f.read()
    except Exception as exc:
        print(f"FAIL: cannot read Vanilla log {args.log}: {exc}", file=sys.stderr)
        return 2

    cases = root.findall(".//testcase")
    tests = len(cases)
    failures = sum(1 for tc in cases if tc.find("failure") is not None)
    errors = sum(1 for tc in cases if tc.find("error") is not None)
    skipped = sum(1 for tc in cases if tc.find("skipped") is not None)

    if "tests" in root.attrib and int(root.attrib["tests"]) != tests:
        print(f"FAIL: XML tests attribute ({root.attrib['tests']}) != testcase count ({tests})", file=sys.stderr)
        return 1
    if "failures" in root.attrib and int(root.attrib["failures"]) != failures:
        print(f"FAIL: XML failures attribute ({root.attrib['failures']}) != failure elements ({failures})", file=sys.stderr)
        return 1
    if tests != args.expected_tests:
        print(f"FAIL: expected {args.expected_tests} testcases in {args.xml}, got tests={tests}", file=sys.stderr)
        return 1
    if errors != 0 or skipped != 0:
        print(f"FAIL: unexpected Vanilla GameTest errors/skipped in {args.xml}: errors={errors} skipped={skipped}", file=sys.stderr)
        return 1
    if args.expected_test_substr:
        for tc in cases:
            name = tc.attrib.get("name", "")
            if args.expected_test_substr not in name:
                print(
                    f"FAIL: testcase name '{name}' missing expected substring '{args.expected_test_substr}'",
                    file=sys.stderr,
                )
                return 1

    max_ticks = int(test_inst.get("max_ticks", 0))
    setup_ticks = int(test_inst.get("setup_ticks", -1))
    inst_required = test_inst.get("required") is True
    inst_type_ok = test_inst.get("type") == "minecraft:block_based"

    input_log_count = len(INPUT_LOG_RE.findall(log_text))
    start_log_count = len(START_LOG_RE.findall(log_text))

    # Strictly recompute Vanilla verdict (never blindly trust exit code or timeout XML!)
    verdict = None
    reason = ""
    if not inst_type_ok or not inst_required or setup_ticks != 2:
        verdict = "INFRASTRUCTURE_FAILURE"
        reason = f"Invalid test_instance definition: type={test_inst.get('type')}, required={test_inst.get('required')}, setup_ticks={setup_ticks}"
    elif max_ticks < 16:
        verdict = "INFRASTRUCTURE_FAILURE"
        reason = f"Observation window too short: test_instance max_ticks={max_ticks} < 16"
    elif struct_info["data_version"] != 4903 or not struct_info["fixture_core_valid"]:
        verdict = "INFRASTRUCTURE_FAILURE"
        reason = f"Structure fixture missing required START/ACCEPT/LOG-tap blocks or wrong DataVersion: {struct_info}"
    elif not struct_info["has_input_wire"]:
        verdict = "INFRASTRUCTURE_FAILURE"
        reason = f"Structure missing input redstone_wire at (1,1,0) (LOG activations={input_log_count})"
    elif input_log_count < tests:
        verdict = "INFRASTRUCTURE_FAILURE"
        reason = (
            f"Input wire activation NOT proven in Vanilla log: observed {input_log_count} < {tests} "
            f"HOTCOCO_INPUT_WIRE_ACTIVATED entries"
        )
    elif failures == 0:
        verdict = "PASS"
        reason = (
            f"Vanilla GameTest passed ({tests}/{tests}) with {input_log_count} LOG input-wire proofs "
            f"and max_ticks={max_ticks}"
        )
    elif failures == tests:
        expected_timeout_phrase = f"within {max_ticks} ticks"
        bad_msgs = []
        for tc in cases:
            fl = tc.find("failure")
            msg = fl.attrib.get("message", "") if fl is not None else ""
            if expected_timeout_phrase not in msg:
                bad_msgs.append(msg)
        if bad_msgs:
            verdict = "INFRASTRUCTURE_FAILURE"
            reason = f"Failure is not a verified {max_ticks}-tick timeout (missing '{expected_timeout_phrase}'): {bad_msgs[0]}"
        else:
            verdict = "FAIL_BROKEN_CIRCUIT_REJECTED"
            reason = (
                f"Broken circuit properly rejected across full {max_ticks}-tick timeout with "
                f"{input_log_count} LOG input-wire activation proof(s)"
            )
    else:
        verdict = "FAIL_MISMATCH"
        reason = f"Partial failures in Vanilla GameTest: failures={failures}/{tests}"

    out = {
        "engine": "VANILLA_26_2_GAMETEST",
        "xml_basename": os.path.basename(args.xml),
        "tests": tests,
        "failures": failures,
        "errors": errors,
        "skipped": skipped,
        "max_ticks": max_ticks,
        "setup_ticks": setup_ticks,
        "structure_has_input_wire": struct_info["has_input_wire"],
        "structure_has_repeater": struct_info["has_repeater"],
        "structure_has_log_proof_block": struct_info["has_log_block"],
        "start_log_count": start_log_count,
        "input_wire_activated_log_count": input_log_count,
        "expected_verdict": args.expected_verdict,
        "verdict": verdict,
        "reason": reason,
    }
    print(json.dumps(out, indent=2, ensure_ascii=False))

    if failures != args.expected_failures:
        print(
            f"FAIL: unexpected Vanilla GameTest failure count in {args.xml}: failures={failures} (expected {args.expected_failures})",
            file=sys.stderr,
        )
        return 1
    if verdict != args.expected_verdict:
        print(
            f"FAIL: Vanilla verdict mismatch: expected {args.expected_verdict}, got {verdict} ({reason})",
            file=sys.stderr,
        )
        return 1
    return 0


def judge_candidate_t(args) -> int:
    require_readable(args.report)
    try:
        with open(args.report, encoding="utf-8") as f:
            rep = json.load(f)
    except Exception as exc:
        print(f"FAIL: malformed report JSON {args.report}: {exc}", file=sys.stderr)
        return 2

    if not isinstance(rep, dict) or not isinstance(rep.get("events"), list):
        print(f"FAIL: report JSON missing valid object/events list: {args.report}", file=sys.stderr)
        return 2

    events = rep["events"]

    # Strictly parse EVERY line of trace JSONL and enforce deep equality with report["events"]
    if args.trace:
        require_readable(args.trace, allow_empty=(len(events) == 0))
        parsed_trace = []
        try:
            with open(args.trace, encoding="utf-8") as f:
                for line_no, raw in enumerate(f, start=1):
                    stripped = raw.strip()
                    if not stripped:
                        continue
                    parsed_trace.append(json.loads(stripped))
        except Exception as exc:
            print(f"FAIL: malformed JSON in trace JSONL {args.trace}: {exc}", file=sys.stderr)
            return 2
        if parsed_trace != events:
            print(
                f"FAIL: trace JSONL content does not exactly match report events "
                f"(trace_len={len(parsed_trace)}, report_len={len(events)})",
                file=sys.stderr,
            )
            return 1

    # Cross-bind executor receipt whenever provided (or required by --require-guard-proofs)
    receipt = None
    if args.require_guard_proofs and not args.receipt:
        print("FAIL: --receipt is required when --require-guard-proofs is set", file=sys.stderr)
        return 1
    if args.receipt:
        require_readable(args.receipt)
        try:
            with open(args.receipt, encoding="utf-8") as f:
                receipt = json.load(f)
        except Exception as exc:
            print(f"FAIL: malformed executor receipt JSON {args.receipt}: {exc}", file=sys.stderr)
            return 2
        if not isinstance(receipt, dict):
            print(f"FAIL: executor receipt must be JSON object: {args.receipt}", file=sys.stderr)
            return 2

    # Recompute verdict strictly from events + header + receipt (NEVER blindly trust summary fields!)
    verdict = None
    reason = ""
    recomputed_valid_ticks = 0
    recomputed_output_detected = False
    recomputed_logical_delay = -1
    recomputed_redstone_delay = -1

    if rep.get("schema_version") != "hotcoco-phase0b-v1":
        verdict, reason = "INFRASTRUCTURE_FAILURE", f"Unexpected schema_version: {rep.get('schema_version')}"
    elif rep.get("mode") != "NATURAL_RUN_OBSERVED":
        verdict, reason = "INFRASTRUCTURE_FAILURE", f"Invalid mode (must be NATURAL_RUN_OBSERVED): {rep.get('mode')}"
    elif not rep.get("run_id") or not rep.get("case_id"):
        verdict, reason = "INFRASTRUCTURE_FAILURE", "Blank run_id or case_id"
    elif receipt is not None and (
        receipt.get("run_id") != rep.get("run_id")
        or receipt.get("case_id") != rep.get("case_id")
        or receipt.get("case_generation") != rep.get("case_generation")
        or receipt.get("readiness_confirmed") is not rep.get("readiness_confirmed")
    ):
        verdict, reason = (
            "INFRASTRUCTURE_FAILURE",
            f"Executor receipt identity/readiness mismatch against observer report",
        )
    elif rep.get("observer_failure_reason"):
        verdict, reason = "INFRASTRUCTURE_FAILURE", f"Observer failure: {rep.get('observer_failure_reason')}"
    elif not rep.get("readiness_confirmed"):
        verdict, reason = "INFRASTRUCTURE_FAILURE", "Deterministic readiness handshake NOT confirmed"
    elif rep.get("topology_discontinuity_detected"):
        verdict, reason = "INFRASTRUCTURE_FAILURE", "Region topology discontinuity detected"
    elif rep.get("region_stall_detected"):
        verdict, reason = "INFRASTRUCTURE_FAILURE", "Region stall detected"
    elif rep.get("tick_readiness_lost_detected"):
        verdict, reason = "INFRASTRUCTURE_FAILURE", "Chunk tick readiness lost during window"
    elif not rep.get("trigger_confirmed") or not rep.get("input_signal_observed"):
        verdict, reason = "INFRASTRUCTURE_FAILURE", "START trigger or input wire activation NOT proven"
    else:
        expected_seq = 1
        start_events = 0
        recomputed_t0 = -1
        recomputed_r0 = -1
        start_pos = None
        input_wire_edges = []
        output_wire_lit_positions = []
        last_tick_end = None
        first_accept_tick = None
        first_accept_redstone = None

        for ev in events:
            if not isinstance(ev, dict):
                verdict, reason = "INFRASTRUCTURE_FAILURE", "Non-object event entry in events"
                break
            if ev.get("run_id") != rep.get("run_id") or ev.get("case_id") != rep.get("case_id"):
                verdict, reason = "INFRASTRUCTURE_FAILURE", f"Event run_id/case_id mismatch at seq={ev.get('seq')}"
                break
            if ev.get("case_generation") != rep.get("case_generation"):
                verdict, reason = "INFRASTRUCTURE_FAILURE", f"Stale/cross-generation event at seq={ev.get('seq')}"
                break
            if ev.get("region_id") != rep.get("initial_region_id"):
                verdict, reason = (
                    "INFRASTRUCTURE_FAILURE",
                    f"Event region_id changed at seq={ev.get('seq')}: {ev.get('region_id')} != {rep.get('initial_region_id')}",
                )
                break
            if ev.get("seq") != expected_seq:
                verdict, reason = "INFRASTRUCTURE_FAILURE", f"Non-monotonic seq: expected {expected_seq}, got {ev.get('seq')}"
                break
            expected_seq += 1

            phase = ev.get("phase")
            ev_tick = ev.get("local_logical_tick")
            ev_red = ev.get("redstone_game_time")
            ev_pos = ev.get("pos")
            if phase == "EXECUTOR_TRIGGER_START":
                start_events += 1
                recomputed_t0 = ev_tick
                recomputed_r0 = ev_red
                start_pos = ev_pos
            elif phase == "IN_TICK_REDSTONE_EDGE":
                if ev.get("block_id") == "minecraft:redstone_wire" and int(ev.get("new_signal", 0)) > 0:
                    if start_events == 0:
                        input_wire_edges.append((ev_tick, ev_pos))
                    else:
                        output_wire_lit_positions.append((ev_tick, ev_pos))
            elif phase == "REGION_TICK_END":
                if start_events == 1 and ev_tick > recomputed_t0:
                    expected_tick = (recomputed_t0 + 1) if last_tick_end is None else (last_tick_end + 1)
                    if ev_tick != expected_tick:
                        verdict, reason = (
                            "INFRASTRUCTURE_FAILURE",
                            f"Non-consecutive REGION_TICK_END tick: expected {expected_tick}, got {ev_tick}",
                        )
                        break
                    last_tick_end = ev_tick
                    recomputed_valid_ticks += 1
                if ev.get("block_id") == "minecraft:test_block[mode=accept]" and (
                    int(ev.get("new_signal", 0)) > 0 or int(ev.get("old_signal", 0)) > 0
                ):
                    if not recomputed_output_detected:
                        recomputed_output_detected = True
                        first_accept_tick = ev_tick
                        first_accept_redstone = ev_red

        required_ticks = max(16, int(rep.get("min_required_logical_ticks", 16)))
        if verdict is None and start_events != 1:
            verdict, reason = "INFRASTRUCTURE_FAILURE", f"Expected exactly 1 EXECUTOR_TRIGGER_START event, got {start_events}"
        elif verdict is None and (
            recomputed_t0 != rep.get("trigger_logical_tick_t0")
            or recomputed_r0 != rep.get("trigger_redstone_time_t0")
            or not isinstance(start_pos, list)
            or len(start_pos) != 3
        ):
            verdict, reason = "INFRASTRUCTURE_FAILURE", "Summary T0/R0 or START pos contradicts EXECUTOR_TRIGGER_START event"
        elif verdict is None:
            expected_in_pos = [start_pos[0] + 1, start_pos[1], start_pos[2]]
            input_proven = any(t == recomputed_t0 and p == expected_in_pos for t, p in input_wire_edges)
            if not input_proven:
                verdict, reason = (
                    "INFRASTRUCTURE_FAILURE",
                    f"No IN_TICK_REDSTONE_EDGE event proving input wire activation at {expected_in_pos} on T0={recomputed_t0}",
                )
            elif recomputed_valid_ticks < required_ticks or recomputed_valid_ticks != int(rep.get("valid_logical_ticks_observed", -1)):
                verdict, reason = (
                    "INFRASTRUCTURE_FAILURE",
                    f"Incomplete or inconsistent observation window: recomputed {recomputed_valid_ticks} consecutive "
                    f"REGION_TICK_END events vs summary={rep.get('valid_logical_ticks_observed')} (required>={required_ticks})",
                )
            elif recomputed_output_detected is not bool(rep.get("output_detected")):
                verdict, reason = (
                    "INFRASTRUCTURE_FAILURE",
                    f"Summary output_detected={rep.get('output_detected')} contradicts ACCEPT events={recomputed_output_detected}",
                )
            else:
                exp = rep.get("expected_outcome")
                expected_out_wire_pos = [start_pos[0] + 3, start_pos[1], start_pos[2]]
                out_wire_lit = any(p == expected_out_wire_pos for _, p in output_wire_lit_positions)
                if exp == "POSITIVE_SIGNAL_PASS":
                    if not recomputed_output_detected:
                        verdict, reason = "FAIL_MISMATCH", "Positive control failed: no ACCEPT output observed in events"
                    else:
                        recomputed_logical_delay = int(first_accept_tick - recomputed_t0)
                        recomputed_redstone_delay = int(first_accept_redstone - recomputed_r0)
                        if (
                            recomputed_logical_delay != int(rep.get("output_delay_logical_ticks", -999))
                            or recomputed_redstone_delay != int(rep.get("output_delay_redstone_ticks", -999))
                        ):
                            verdict, reason = (
                                "INFRASTRUCTURE_FAILURE",
                                f"Summary output delays (logical={rep.get('output_delay_logical_ticks')}, "
                                f"redstone={rep.get('output_delay_redstone_ticks')}) contradict recomputed ACCEPT "
                                f"(logical={recomputed_logical_delay}, redstone={recomputed_redstone_delay})",
                            )
                        elif not (0 <= recomputed_logical_delay <= required_ticks and 0 <= recomputed_redstone_delay <= required_ticks):
                            verdict, reason = (
                                "FAIL_MISMATCH",
                                f"Recomputed positive delays out of window: logical={recomputed_logical_delay}, redstone={recomputed_redstone_delay}",
                            )
                        elif args.expected_redstone_delay_ticks >= 0 and recomputed_redstone_delay != args.expected_redstone_delay_ticks:
                            verdict, reason = (
                                "FAIL_MISMATCH",
                                f"Positive redstone delay mismatch: expected {args.expected_redstone_delay_ticks}, got {recomputed_redstone_delay}",
                            )
                        elif args.expected_logical_delay_ticks >= 0 and recomputed_logical_delay != args.expected_logical_delay_ticks:
                            verdict, reason = (
                                "FAIL_MISMATCH",
                                f"Positive logical delay mismatch: expected {args.expected_logical_delay_ticks}, got {recomputed_logical_delay}",
                            )
                        else:
                            verdict = "PASS"
                            reason = (
                                f"Positive control passed: recomputed +{recomputed_redstone_delay} redstone ticks "
                                f"(+{recomputed_logical_delay} region logical ticks) across {recomputed_valid_ticks} consecutive verified ticks"
                            )
                elif exp == "NEGATIVE_BROKEN_REJECT":
                    if recomputed_output_detected or out_wire_lit:
                        verdict, reason = "FAIL_MISMATCH", "Negative control unexpectedly detected ACCEPT or output wire signal in events"
                    else:
                        verdict = "FAIL_BROKEN_CIRCUIT_REJECTED"
                        reason = (
                            f"Negative control properly rejected broken circuit: input wire edge confirmed at T0={recomputed_t0}, "
                            f"full {recomputed_valid_ticks} consecutive REGION_TICK_END events verified with zero output"
                        )
                else:
                    verdict, reason = "INFRASTRUCTURE_FAILURE", f"Unknown expected_outcome: {exp}"

    if args.require_guard_proofs and verdict in ("PASS", "FAIL_BROKEN_CIRCUIT_REJECTED"):
        guard_failures = []
        if not rep.get("duplicate_trigger_rejected"):
            guard_failures.append("report.duplicate_trigger_rejected!=true")
        if not rep.get("stale_ack_rejected"):
            guard_failures.append("report.stale_ack_rejected!=true")
        if not receipt.get("trigger_ack_accepted"):
            guard_failures.append("receipt.trigger_ack_accepted!=true")
        if not receipt.get("duplicate_trigger_rejected"):
            guard_failures.append("receipt.duplicate_trigger_rejected!=true")
        if not receipt.get("stale_ack_rejected"):
            guard_failures.append("receipt.stale_ack_rejected!=true")
        if receipt.get("real_trigger_invocations") != 1:
            guard_failures.append(f"receipt.real_trigger_invocations={receipt.get('real_trigger_invocations')}!=1")
        if not receipt.get("second_trigger_blocked_before_side_effect"):
            guard_failures.append("receipt.second_trigger_blocked_before_side_effect!=true")
        if not receipt.get("stale_gen_trigger_blocked_before_side_effect"):
            guard_failures.append("receipt.stale_gen_trigger_blocked_before_side_effect!=true")
        if guard_failures:
            print(f"FAIL: live single-shot/ACK guard proofs missing: {', '.join(guard_failures)}", file=sys.stderr)
            return 1

    out = {
        "engine": "CANDIDATE_T_NATURAL_RUN",
        "mode": rep.get("mode"),
        "run_id": rep.get("run_id"),
        "case_id": rep.get("case_id"),
        "expected_verdict": args.expected_verdict,
        "actual_verdict": verdict,
        "recomputed_valid_logical_ticks": recomputed_valid_ticks,
        "recomputed_output_detected": recomputed_output_detected,
        "recomputed_output_delay_logical_ticks": recomputed_logical_delay,
        "recomputed_output_delay_redstone_ticks": recomputed_redstone_delay,
        "receipt_bound": receipt is not None,
        "real_trigger_invocations": receipt.get("real_trigger_invocations") if receipt else None,
        "reason": reason,
    }
    print(json.dumps(out, indent=2, ensure_ascii=False))

    if verdict != args.expected_verdict:
        print(
            f"FAIL: verdict mismatch for {rep.get('case_id')}: expected {args.expected_verdict}, got {verdict} ({reason})",
            file=sys.stderr,
        )
        return 1
    if args.expected_failure_substr and args.expected_failure_substr not in reason:
        print(
            f"FAIL: failure reason '{reason}' missing required diagnostic substring '{args.expected_failure_substr}'",
            file=sys.stderr,
        )
        return 1
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)

    pv = sub.add_parser("vanilla")
    pv.add_argument("--xml", required=True)
    pv.add_argument("--log", required=True)
    pv.add_argument("--structure-nbt", required=True)
    pv.add_argument("--test-instance-json", required=True)
    pv.add_argument("--expected-tests", type=int, required=True)
    pv.add_argument("--expected-failures", type=int, required=True)
    pv.add_argument("--expected-verdict", required=True)
    pv.add_argument("--expected-test-substr", default="")

    pt = sub.add_parser("candidate-t")
    pt.add_argument("--report", required=True)
    pt.add_argument("--trace", default="")
    pt.add_argument("--receipt", default="")
    pt.add_argument("--expected-verdict", required=True)
    pt.add_argument("--expected-redstone-delay-ticks", type=int, default=-1)
    pt.add_argument("--expected-logical-delay-ticks", type=int, default=-1)
    pt.add_argument("--expected-failure-substr", default="")
    pt.add_argument("--require-guard-proofs", action="store_true")

    args = ap.parse_args()
    if args.cmd == "vanilla":
        return judge_vanilla(args)
    return judge_candidate_t(args)


if __name__ == "__main__":
    sys.exit(main())
