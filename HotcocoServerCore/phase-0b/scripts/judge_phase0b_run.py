#!/usr/bin/env python3
"""Strict fail-closed Phase 0B-R2 dual-end judge (Vanilla 26.2 GameTest + Candidate T JSON/JSONL/Receipt).

Closes ALL B1 & B2 Phase 0B-R1 & R2 counterexamples:
  - Vanilla: verifies XML, test_instance JSON (structure ID, max_ticks >= 16, setup_ticks == 2, required=true),
    gzipped NBT structure (solid floor, exact START/ACCEPT/LOG-tap blocks, exact repeater slot state per
    --expected-fixture-kind: repeater[facing=west,delay=1,locked=false] for signal vs minecraft:air for broken/no_input,
    rejecting reversed repeaters!), Vanilla console log START count (--expected-min-start-logs), LOG count,
    exact full-window timeout message (--require-timeout-window), and --expected-failure-substr.
  - Candidate T: enforces strict JSON types (type(v) is bool / type(v) is int — rejects string "false"!),
    strict per-event schema (no default 0 for missing signal fields!), exact ACCEPT block_id and
    [startX+4, startY, startZ] coords on EVERY REGION_TICK_END event, strict JSONL parse + deep equality,
    expected --expected-run-id / --expected-case-id binding (rejects old-run replay substitution!),
    executor receipt cross-binding (real_trigger_invocations == 1 + pre-side-effect blocks), and exact
    recomputation of delays, ticks, uniform region_id, and output-wire silence on negative controls.

Exit codes:
  0 - Evaluated artifact matched exact expected Phase 0B-R2 verdict & invariants.
  1 - Artifact failed assertions, schema/type checks, or verdict did not match expected outcome.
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


from collections import Counter

INPUT_LOG_RE = re.compile(r"Test log \(at BlockPos\{x=(-?\d+), y=(-?\d+), z=(-?\d+)\}\): HOTCOCO_INPUT_WIRE_ACTIVATED")
START_LOG_RE = re.compile(r"Test start \(at BlockPos\{x=(-?\d+), y=(-?\d+), z=(-?\d+)\}\): HOTCOCO_START_TRIGGERED")
ABORT_TICK_RE = re.compile(r"\b(?:on|at) tick (-?\d+)\b")
MISSING_ACCEPT_POS_RE = re.compile(r"ACCEPT TestBlockEntity missing or wrong mode at \[(-?\d+),(-?\d+),(-?\d+)\]")

# Exact 4 horizontal 90-degree Y-axis rotations of (LOG(1,1,2) - START(0,1,0)) = (+1, 0, +2)
VALID_START_TO_LOG_OFFSETS = (
    (1, 0, 2),
    (-2, 0, 1),
    (-1, 0, -2),
    (2, 0, -1),
)

VALID_PHASES = {"EXECUTOR_TRIGGER_START", "IN_TICK_REDSTONE_EDGE", "REGION_TICK_END", "REGION_TICK_START"}


def _is_strict_bool(v) -> bool:
    return type(v) is bool


def _is_strict_int(v) -> bool:
    return type(v) is int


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

    has_solid_floor = all(blk_at((x, 0, z))["name"] == "minecraft:stone" for x in range(5) for z in range(3))

    start_b = blk_at((0, 1, 0))
    in_wire_b = blk_at((1, 1, 0))
    tap_wire_b = blk_at((1, 1, 1))
    log_b = blk_at((1, 1, 2))
    rep_b = blk_at((2, 1, 0))
    out_wire_b = blk_at((3, 1, 0))
    acc_b = blk_at((4, 1, 0))

    has_start = (
        start_b["name"] == "minecraft:test_block"
        and start_b["props"].get("mode") == "start"
        and start_b["nbt"].get("message") == "HOTCOCO_START_TRIGGERED"
    )
    has_accept = acc_b["name"] == "minecraft:test_block" and acc_b["props"].get("mode") == "accept"
    has_tap_wire = tap_wire_b["name"] == "minecraft:redstone_wire"
    has_log_block = (
        log_b["name"] == "minecraft:test_block"
        and log_b["props"].get("mode") == "log"
        and log_b["nbt"].get("message") == "HOTCOCO_INPUT_WIRE_ACTIVATED"
    )
    has_input_wire = in_wire_b["name"] == "minecraft:redstone_wire"
    is_air_at_input_slot = in_wire_b["name"] == "minecraft:air"
    has_output_wire = out_wire_b["name"] == "minecraft:redstone_wire"
    is_valid_repeater_west_delay1 = (
        rep_b["name"] == "minecraft:repeater"
        and rep_b["props"].get("facing") == "west"
        and rep_b["props"].get("delay") == "1"
        and rep_b["props"].get("locked") == "false"
    )
    is_air_at_repeater_slot = rep_b["name"] == "minecraft:air"

    return {
        "data_version": root.get("DataVersion"),
        "size": root.get("size"),
        "has_solid_floor": has_solid_floor,
        "has_start": has_start,
        "has_accept": has_accept,
        "has_tap_wire": has_tap_wire,
        "has_log_block": has_log_block,
        "has_input_wire": has_input_wire,
        "is_air_at_input_slot": is_air_at_input_slot,
        "input_slot_block": in_wire_b["name"],
        "has_output_wire": has_output_wire,
        "repeater_slot_block": rep_b["name"],
        "repeater_slot_props": rep_b["props"],
        "is_valid_repeater_west_delay1": is_valid_repeater_west_delay1,
        "is_air_at_repeater_slot": is_air_at_repeater_slot,
        "fixture_core_valid": (
            root.get("DataVersion") == 4903
            and root.get("size") == [5, 2, 3]
            and has_solid_floor
            and has_start
            and has_accept
            and has_tap_wire
            and has_log_block
            and has_output_wire
        ),
    }


def _check_vanilla_xml_suites(elem: ET.Element, xml_path: str) -> str | None:
    """Recursively validate tests/failures/errors/skipped attributes on root AND every nested <testsuite>."""
    nested_suites = elem.findall("testsuite")
    tcs = elem.findall(".//testcase") if (elem.tag == "testsuites" or nested_suites) else elem.findall("testcase")
    actual = {
        "tests": len(tcs),
        "failures": sum(1 for tc in tcs if tc.find("failure") is not None),
        "errors": sum(1 for tc in tcs if tc.find("error") is not None),
        "skipped": sum(1 for tc in tcs if tc.find("skipped") is not None),
    }
    for attr_name, actual_val in actual.items():
        if attr_name in elem.attrib:
            try:
                attr_val = int(elem.attrib[attr_name])
            except ValueError:
                return f"non-integer XML {attr_name}='{elem.attrib[attr_name]}' on <{elem.tag}> in {xml_path}"
            if attr_val != actual_val:
                return (
                    f"XML {attr_name} attribute ({attr_val}) != actual {attr_name} count ({actual_val}) "
                    f"on <{elem.tag} name='{elem.attrib.get('name', '')}'>"
                )
    for child in nested_suites:
        err = _check_vanilla_xml_suites(child, xml_path)
        if err:
            return err
    return None


def _count_paired_start_log_instances(
    start_coords: list[tuple[int, int, int]],
    log_coords: list[tuple[int, int, int]],
) -> int:
    """Pair each START BlockPos with a geometrically valid rotated LOG BlockPos (dy=0, 90-deg rotations of (+1,0,+2))."""
    log_counts = Counter(log_coords)
    paired = 0
    for sx, sy, sz in start_coords:
        matched_pos = None
        for dx, dy, dz in VALID_START_TO_LOG_OFFSETS:
            cand = (sx + dx, sy + dy, sz + dz)
            if log_counts.get(cand, 0) > 0:
                matched_pos = cand
                break
        if matched_pos is not None:
            paired += 1
            # Consume 1 LOG proof credit from this rotated structure's LOG block (Vanilla logs 2x per run, so 1 credit per START)
            log_counts[matched_pos] -= 1
    return paired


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

    suite_attr_err = _check_vanilla_xml_suites(root, args.xml)
    if suite_attr_err:
        print(f"FAIL: {suite_attr_err}", file=sys.stderr)
        return 1

    try:
        with open(args.test_instance_json, encoding="utf-8") as f:
            test_inst = json.load(f)
    except Exception as exc:
        print(f"FAIL: malformed test_instance JSON {args.test_instance_json}: {exc}", file=sys.stderr)
        return 2

    if not isinstance(test_inst, dict):
        print(f"FAIL: test_instance JSON must be an object: {args.test_instance_json}", file=sys.stderr)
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

    if tests != args.expected_tests:
        print(f"FAIL: expected {args.expected_tests} testcases in {args.xml}, got tests={tests}", file=sys.stderr)
        return 1
    if errors != 0 or skipped != 0:
        print(f"FAIL: unexpected Vanilla GameTest errors/skipped in {args.xml}: errors={errors} skipped={skipped}", file=sys.stderr)
        return 1

    inst_struct = test_inst.get("structure", "")
    expected_exact_id = args.expected_test_id or args.expected_structure_id or (inst_struct if isinstance(inst_struct, str) else "")

    for tc in cases:
        name = tc.attrib.get("name", "")
        if args.expected_test_substr and args.expected_test_substr not in name:
            print(
                f"FAIL: testcase name '{name}' missing expected substring '{args.expected_test_substr}'",
                file=sys.stderr,
            )
            return 1
        if expected_exact_id and name != expected_exact_id:
            print(
                f"FAIL: testcase name '{name}' does not match expected exact test ID '{expected_exact_id}'",
                file=sys.stderr,
            )
            return 1

    raw_max = test_inst.get("max_ticks")
    raw_setup = test_inst.get("setup_ticks")
    max_ticks = raw_max if _is_strict_int(raw_max) else 0
    setup_ticks = raw_setup if _is_strict_int(raw_setup) else -1
    inst_required = test_inst.get("required") is True
    inst_type_ok = test_inst.get("type") == "minecraft:block_based"

    start_coords = [(int(x), int(y), int(z)) for x, y, z in START_LOG_RE.findall(log_text)]
    log_coords = [(int(x), int(y), int(z)) for x, y, z in INPUT_LOG_RE.findall(log_text)]
    start_log_count = len(start_coords)
    input_log_count = len(log_coords)
    paired_start_log_instances = _count_paired_start_log_instances(start_coords, log_coords)

    # Hard fail-closed check: a structure missing input wire (or expected_fixture_kind=no_input) MUST NOT be paired
    # with a log claiming input wire LOG activations!
    if (args.expected_fixture_kind == "no_input" or not struct_info["has_input_wire"]) and (
        input_log_count > 0 or "HOTCOCO_INPUT_WIRE_ACTIVATED" in log_text
    ):
        print(
            f"FAIL: log/fixture contradiction: structure lacks input redstone_wire at (1,1,0) "
            f"(fixture_kind='{args.expected_fixture_kind}'), yet log contains "
            f"HOTCOCO_INPUT_WIRE_ACTIVATED entry(s) (parsed={input_log_count})",
            file=sys.stderr,
        )
        return 1

    # Inspect XML failure messages for verified full-window timeouts
    expected_timeout_phrase = f"within {max_ticks} ticks"
    failure_msgs = [tc.find("failure").attrib.get("message", "") for tc in cases if tc.find("failure") is not None]
    all_failures_are_timeout = (len(failure_msgs) > 0) and all(expected_timeout_phrase in m for m in failure_msgs)

    # Strictly recompute Vanilla verdict (never blindly trust exit code or timeout XML!)
    verdict = None
    reason = ""
    if not inst_type_ok or not inst_required or setup_ticks != 2:
        verdict = "INFRASTRUCTURE_FAILURE"
        reason = f"Invalid test_instance definition: type={test_inst.get('type')}, required={test_inst.get('required')}, setup_ticks={setup_ticks}"
    elif args.expected_structure_id and inst_struct != args.expected_structure_id:
        verdict = "INFRASTRUCTURE_FAILURE"
        reason = f"test_instance structure mismatch: expected '{args.expected_structure_id}', got '{inst_struct}'"
    elif max_ticks < 16:
        verdict = "INFRASTRUCTURE_FAILURE"
        reason = f"Observation window too short: test_instance max_ticks={max_ticks} < 16"
    elif not struct_info["fixture_core_valid"]:
        verdict = "INFRASTRUCTURE_FAILURE"
        reason = (
            f"Structure fixture core invalid (START={struct_info['has_start']}, ACCEPT={struct_info['has_accept']}, "
            f"LOG={struct_info['has_log_block']}, tap={struct_info['has_tap_wire']}, floor={struct_info['has_solid_floor']}, "
            f"DV={struct_info['data_version']}, size={struct_info['size']})"
        )
    elif args.expected_fixture_kind == "signal" and not struct_info["is_valid_repeater_west_delay1"]:
        verdict = "INFRASTRUCTURE_FAILURE"
        reason = (
            f"Signal fixture invalid: repeater slot (2,1,0) is '{struct_info['repeater_slot_block']}' "
            f"props={struct_info['repeater_slot_props']}, expected repeater[facing=west,delay=1,locked=false]"
        )
    elif args.expected_fixture_kind in ("broken", "no_input") and not struct_info["is_air_at_repeater_slot"]:
        verdict = "INFRASTRUCTURE_FAILURE"
        reason = (
            f"Broken/no-input fixture invalid: repeater slot (2,1,0) is '{struct_info['repeater_slot_block']}' "
            f"props={struct_info['repeater_slot_props']}, expected minecraft:air"
        )
    elif start_log_count < tests:
        verdict = "INFRASTRUCTURE_FAILURE"
        reason = f"START trigger NOT proven in Vanilla log: observed {start_log_count} < {tests} HOTCOCO_START_TRIGGERED entries"
    elif not struct_info["has_input_wire"]:
        verdict = "INFRASTRUCTURE_FAILURE"
        reason = (
            f"Structure missing input redstone_wire at (1,1,0) "
            f"(START activations={start_log_count}, LOG activations={input_log_count})"
        )
    elif input_log_count < tests or paired_start_log_instances < tests or paired_start_log_instances < start_log_count:
        verdict = "INFRASTRUCTURE_FAILURE"
        reason = (
            f"Input wire activation NOT proven for every START instance: "
            f"paired {paired_start_log_instances}/{start_log_count} START<->LOG BlockPos pairs "
            f"(raw LOG={input_log_count}, required tests={tests})"
        )
    elif failures == 0:
        verdict = "PASS"
        reason = (
            f"Vanilla GameTest passed ({tests}/{tests}) with {start_log_count} START, "
            f"{paired_start_log_instances}/{start_log_count} paired BlockPos LOG proofs, and "
            f"{input_log_count} total LOG entries (max_ticks={max_ticks})"
        )
    elif failures == tests:
        if not all_failures_are_timeout:
            verdict = "INFRASTRUCTURE_FAILURE"
            reason = f"Failure is not a verified {max_ticks}-tick timeout (missing '{expected_timeout_phrase}'): {failure_msgs[0]}"
        else:
            verdict = "FAIL_BROKEN_CIRCUIT_REJECTED"
            reason = (
                f"Broken circuit properly rejected across full {max_ticks}-tick timeout with "
                f"{start_log_count} START, {paired_start_log_instances}/{start_log_count} paired BlockPos LOG proofs, "
                f"and {input_log_count} total LOG entry(s)"
            )
    else:
        verdict = "FAIL_MISMATCH"
        reason = f"Partial failures in Vanilla GameTest: failures={failures}/{tests}"

    out = {
        "engine": "VANILLA_26_2_GAMETEST",
        "xml_basename": os.path.basename(args.xml),
        "expected_fixture_kind": args.expected_fixture_kind or None,
        "structure_id": inst_struct,
        "tests": tests,
        "failures": failures,
        "errors": errors,
        "skipped": skipped,
        "max_ticks": max_ticks,
        "setup_ticks": setup_ticks,
        "structure_has_start": struct_info["has_start"],
        "structure_has_input_wire": struct_info["has_input_wire"],
        "structure_repeater_slot_block": struct_info["repeater_slot_block"],
        "structure_is_valid_repeater": struct_info["is_valid_repeater_west_delay1"],
        "structure_is_air_at_repeater_slot": struct_info["is_air_at_repeater_slot"],
        "structure_has_log_proof_block": struct_info["has_log_block"],
        "start_log_count": start_log_count,
        "input_wire_activated_log_count": input_log_count,
        "paired_start_log_instances": paired_start_log_instances,
        "all_failures_are_timeout": all_failures_are_timeout,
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
    if args.expected_min_start_logs >= 0 and start_log_count < args.expected_min_start_logs:
        print(
            f"FAIL: START log activation count ({start_log_count}) < required minimum ({args.expected_min_start_logs})",
            file=sys.stderr,
        )
        return 1
    if args.require_timeout_window and not all_failures_are_timeout:
        print(
            f"FAIL: full {max_ticks}-tick timeout window NOT proven in XML failure messages: {failure_msgs}",
            file=sys.stderr,
        )
        return 1
    if verdict != args.expected_verdict:
        print(
            f"FAIL: Vanilla verdict mismatch: expected {args.expected_verdict}, got {verdict} ({reason})",
            file=sys.stderr,
        )
        return 1
    if args.expected_failure_substr and args.expected_failure_substr not in reason:
        print(
            f"FAIL: Vanilla verdict reason '{reason}' missing required substring '{args.expected_failure_substr}'",
            file=sys.stderr,
        )
        return 1
    return 0


def _validate_report_types(rep: dict) -> str | None:
    bool_fields = (
        "readiness_confirmed",
        "trigger_confirmed",
        "input_signal_observed",
        "topology_discontinuity_detected",
        "region_stall_detected",
        "tick_readiness_lost_detected",
        "duplicate_trigger_rejected",
        "stale_ack_rejected",
        "output_detected",
    )
    int_fields = (
        "case_generation",
        "initial_region_id",
        "trigger_logical_tick_t0",
        "trigger_redstone_time_t0",
        "valid_logical_ticks_observed",
        "min_required_logical_ticks",
        "output_logical_tick",
        "output_redstone_time",
        "output_delay_logical_ticks",
        "output_delay_redstone_ticks",
    )
    str_fields = ("schema_version", "mode", "run_id", "case_id", "expected_outcome", "world_uid", "observer_failure_reason")
    for k in bool_fields:
        if k not in rep or not _is_strict_bool(rep[k]):
            return f"Report field '{k}' missing or non-boolean (got {type(rep.get(k)).__name__})"
    for k in int_fields:
        if k not in rep or not _is_strict_int(rep[k]):
            return f"Report field '{k}' missing or non-integer (got {type(rep.get(k)).__name__})"
    for k in str_fields:
        if k not in rep or not isinstance(rep[k], str):
            return f"Report field '{k}' missing or non-string (got {type(rep.get(k)).__name__})"
    return None


def _validate_receipt_types(receipt: dict) -> str | None:
    bool_fields = (
        "readiness_confirmed",
        "trigger_ack_accepted",
        "duplicate_trigger_rejected",
        "stale_ack_rejected",
        "second_trigger_blocked_before_side_effect",
        "stale_gen_trigger_blocked_before_side_effect",
    )
    int_fields = ("case_generation", "real_trigger_invocations")
    str_fields = ("run_id", "case_id", "scenario", "note")
    for k in bool_fields:
        if k not in receipt or not _is_strict_bool(receipt[k]):
            return f"Receipt field '{k}' missing or non-boolean (got {type(receipt.get(k)).__name__}: {receipt.get(k)!r})"
    for k in int_fields:
        if k not in receipt or not _is_strict_int(receipt[k]):
            return f"Receipt field '{k}' missing or non-integer (got {type(receipt.get(k)).__name__}: {receipt.get(k)!r})"
    for k in str_fields:
        if k not in receipt or not isinstance(receipt[k], str):
            return f"Receipt field '{k}' missing or non-string (got {type(receipt.get(k)).__name__})"
    return None


def _validate_event_schema(ev: dict, idx: int) -> str | None:
    if not isinstance(ev, dict):
        return f"Event index {idx} is not a JSON object"
    for k in ("run_id", "case_id", "phase", "block_id", "note"):
        if k not in ev or not isinstance(ev[k], str):
            return f"Event index {idx} missing or non-string field '{k}'"
    if ev["phase"] not in VALID_PHASES:
        return f"Event index {idx} has unknown phase '{ev['phase']}'"
    if not ev["block_id"].strip():
        return f"Event index {idx} has blank block_id"
    for k in ("case_generation", "seq", "local_logical_tick", "redstone_game_time", "region_id", "old_signal", "new_signal"):
        if k not in ev or not _is_strict_int(ev[k]):
            return f"Event index {idx} missing or non-integer field '{k}'"
    if not (0 <= ev["old_signal"] <= 15) or not (0 <= ev["new_signal"] <= 15):
        return f"Event index {idx} out-of-range signal old={ev['old_signal']}, new={ev['new_signal']}"
    pos = ev.get("pos")
    if not isinstance(pos, list) or len(pos) != 3 or not all(_is_strict_int(c) for c in pos):
        return f"Event index {idx} invalid pos field: {pos!r}"
    return None


VALID_SCENARIOS = {
    "POSITIVE_REPEATER",
    "NEGATIVE_BROKEN",
    "INFRA_UNREADY_CHUNK",
    "INFRA_MISSING_ACCEPT",
}

CANONICAL_CASE_SCENARIOS = {
    "repeater_signal": "POSITIVE_REPEATER",
    "repeater_broken": "NEGATIVE_BROKEN",
    "unready_chunk_control": "INFRA_UNREADY_CHUNK",
    "missing_accept_control": "INFRA_MISSING_ACCEPT",
}

COMPLETED_TICKS_NOTE_RE = re.compile(r"^COMPLETED validTicks=(\d+)$")


def _strict_json_equal(a, b) -> bool:
    """Type-aware deep equality for decoded JSON (rejects Python's True == 1 / False == 0 coercion)."""
    if type(a) is not type(b):
        return False
    if isinstance(a, dict):
        if a.keys() != b.keys():
            return False
        return all(_strict_json_equal(a[k], b[k]) for k in a)
    if isinstance(a, list):
        if len(a) != len(b):
            return False
        return all(_strict_json_equal(x, y) for x, y in zip(a, b))
    return a == b


def _parse_expected_pos(raw: str) -> list[int]:
    parts = [p.strip() for p in raw.split(",")]
    if len(parts) != 3:
        raise ValueError(f"Expected 'x,y,z' coordinates, got {raw!r}")
    return [int(p) for p in parts]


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

    rep_type_err = _validate_report_types(rep)
    if rep_type_err:
        print(f"FAIL: report schema/type violation: {rep_type_err}", file=sys.stderr)
        return 1

    expected_start_pos = None
    if args.expected_start_pos:
        try:
            expected_start_pos = _parse_expected_pos(args.expected_start_pos)
        except Exception as exc:
            print(f"FAIL: invalid --expected-start-pos '{args.expected_start_pos}': {exc}", file=sys.stderr)
            return 2

    events = rep["events"]

    # Strictly parse EVERY line of trace JSONL and enforce TYPE-AWARE deep equality with report["events"]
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
        if not _strict_json_equal(parsed_trace, events):
            print(
                f"FAIL: trace JSONL content does not exactly match report events (strict JSON value/type check) "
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
        rec_type_err = _validate_receipt_types(receipt)
        if rec_type_err:
            print(f"FAIL: executor receipt schema/type violation: {rec_type_err}", file=sys.stderr)
            return 1

    # Enforce caller-expected run_id and case_id binding (prevents swapping in an old valid run!)
    if args.expected_run_id and rep["run_id"] != args.expected_run_id:
        print(
            f"FAIL: run_id mismatch against current session: expected '{args.expected_run_id}', got '{rep['run_id']}'",
            file=sys.stderr,
        )
        return 1
    if args.expected_case_id and rep["case_id"] != args.expected_case_id:
        print(
            f"FAIL: case_id mismatch against current session: expected '{args.expected_case_id}', got '{rep['case_id']}'",
            file=sys.stderr,
        )
        return 1

    # Stage 1: ALWAYS parse & recompute events + cross-check report <-> events <-> receipt <-> abort timeline
    # (NEVER bypass event verification on INFRASTRUCTURE_FAILURE!)
    verdict = None
    reason = ""
    consistency_errors: list[str] = []
    recomputed_valid_ticks = 0
    recomputed_output_detected = False
    recomputed_logical_delay = -1
    recomputed_redstone_delay = -1

    expected_seq = 1
    start_events = 0
    recomputed_t0 = -1
    recomputed_r0 = -1
    start_pos = None
    all_redstone_wire_edges: list[tuple[int, list[int]]] = []
    last_tick_end = None
    prev_ev_tick = None
    prev_ev_red = None
    prev_tick_end_red = None
    first_accept_tick = None
    first_accept_redstone = None

    for idx, ev in enumerate(events):
        ev_err = _validate_event_schema(ev, idx)
        if ev_err:
            consistency_errors.append(f"Event schema violation: {ev_err}")
            break
        if ev["run_id"] != rep["run_id"] or ev["case_id"] != rep["case_id"]:
            consistency_errors.append(f"Event run_id/case_id mismatch at seq={ev['seq']}")
            break
        if ev["case_generation"] != rep["case_generation"]:
            consistency_errors.append(f"Stale/cross-generation event at seq={ev['seq']}")
            break
        if not rep["topology_discontinuity_detected"] and ev["region_id"] != rep["initial_region_id"]:
            consistency_errors.append(
                f"Event region_id changed at seq={ev['seq']}: {ev['region_id']} != {rep['initial_region_id']}"
            )
            break
        if ev["seq"] != expected_seq:
            consistency_errors.append(f"Non-monotonic seq: expected {expected_seq}, got {ev['seq']}")
            break
        expected_seq += 1

        phase = ev["phase"]
        ev_tick = ev["local_logical_tick"]
        ev_red = ev["redstone_game_time"]
        ev_pos = ev["pos"]
        if ev_tick < 0 or ev_red < 0:
            consistency_errors.append(
                f"Negative logical tick or redstone clock at seq={ev['seq']}: tick={ev_tick}, redstone={ev_red}"
            )
            break
        if prev_ev_tick is not None and ev_tick < prev_ev_tick:
            consistency_errors.append(
                f"Logical tick regressed at seq={ev['seq']}: {ev_tick} < {prev_ev_tick}"
            )
            break
        if prev_ev_red is not None and ev_red < prev_ev_red:
            consistency_errors.append(
                f"Redstone clock regressed at seq={ev['seq']}: {ev_red} < {prev_ev_red}"
            )
            break
        prev_ev_tick = ev_tick
        prev_ev_red = ev_red

        if phase == "EXECUTOR_TRIGGER_START":
            if ev["block_id"] != "minecraft:test_block[mode=start]":
                consistency_errors.append(
                    f"EXECUTOR_TRIGGER_START at seq={ev['seq']} has unexpected block_id='{ev['block_id']}' "
                    f"(expected 'minecraft:test_block[mode=start]')"
                )
                break
            if ev["old_signal"] != 0 or ev["new_signal"] != 15:
                consistency_errors.append(
                    f"EXECUTOR_TRIGGER_START at seq={ev['seq']} invalid signal transition "
                    f"{ev['old_signal']}->{ev['new_signal']} (expected 0->15)"
                )
                break
            if expected_start_pos is not None and ev_pos != expected_start_pos:
                consistency_errors.append(
                    f"EXECUTOR_TRIGGER_START at seq={ev['seq']} pos={ev_pos} does not match expected fixture origin {expected_start_pos}"
                )
                break
            start_events += 1
            recomputed_t0 = ev_tick
            recomputed_r0 = ev_red
            start_pos = ev_pos
        elif phase == "IN_TICK_REDSTONE_EDGE":
            if ev["block_id"] == "minecraft:redstone_wire" and ev["new_signal"] > 0:
                all_redstone_wire_edges.append((ev_tick, ev_pos))
        elif phase == "REGION_TICK_END":
            if start_events != 1 or start_pos is None:
                consistency_errors.append(f"REGION_TICK_END before single START at seq={ev['seq']}")
                break
            expected_accept_pos = [start_pos[0] + 4, start_pos[1], start_pos[2]]
            if ev["block_id"] != "minecraft:test_block[mode=accept]":
                consistency_errors.append(
                    f"REGION_TICK_END at seq={ev['seq']} observed unexpected block_id='{ev['block_id']}' "
                    f"(expected 'minecraft:test_block[mode=accept]')"
                )
                break
            if ev_pos != expected_accept_pos:
                consistency_errors.append(
                    f"REGION_TICK_END at seq={ev['seq']} observed wrong ACCEPT pos={ev_pos} "
                    f"(expected {expected_accept_pos})"
                )
                break
            if ev_tick > recomputed_t0:
                expected_tick = (recomputed_t0 + 1) if last_tick_end is None else (last_tick_end + 1)
                if ev_tick != expected_tick and not rep["region_stall_detected"]:
                    consistency_errors.append(
                        f"Non-consecutive REGION_TICK_END tick: expected {expected_tick}, got {ev_tick}"
                    )
                    break
                if ev_red <= recomputed_r0 or (prev_tick_end_red is not None and ev_red < prev_tick_end_red):
                    consistency_errors.append(
                        f"REGION_TICK_END redstone clock did not advance cleanly at seq={ev['seq']}: "
                        f"redstone={ev_red}, R0={recomputed_r0}, prev={prev_tick_end_red}"
                    )
                    break
                last_tick_end = ev_tick
                prev_tick_end_red = ev_red
                recomputed_valid_ticks += 1
            if ev["new_signal"] > 0 or ev["old_signal"] > 0:
                if not recomputed_output_detected:
                    recomputed_output_detected = True
                    first_accept_tick = ev_tick
                    first_accept_redstone = ev_red

    # Cross-check header <-> receipt <-> scenario <-> recomputed events consistency
    # (applies to ALL verdicts including INFRASTRUCTURE_FAILURE!)
    if rep["schema_version"] != "hotcoco-phase0b-v1":
        consistency_errors.append(f"Unexpected schema_version: {rep['schema_version']}")
    if rep["mode"] != "NATURAL_RUN_OBSERVED":
        consistency_errors.append(f"Invalid mode (must be NATURAL_RUN_OBSERVED): {rep['mode']}")
    if not rep["run_id"].strip() or not rep["case_id"].strip():
        consistency_errors.append("Blank run_id or case_id")
    if args.expected_case_generation > 0 and rep["case_generation"] != args.expected_case_generation:
        consistency_errors.append(
            f"case_generation={rep['case_generation']} != expected {args.expected_case_generation}"
        )

    obs_fail = rep["observer_failure_reason"]
    required_ticks = max(16, rep["min_required_logical_ticks"])

    if receipt is not None:
        if (
            receipt["run_id"] != rep["run_id"]
            or receipt["case_id"] != rep["case_id"]
            or receipt["case_generation"] != rep["case_generation"]
            or receipt["readiness_confirmed"] is not rep["readiness_confirmed"]
            or receipt["trigger_ack_accepted"] is not rep["trigger_confirmed"]
            or receipt["duplicate_trigger_rejected"] is not rep["duplicate_trigger_rejected"]
            or receipt["stale_ack_rejected"] is not rep["stale_ack_rejected"]
        ):
            consistency_errors.append("Executor receipt identity/readiness/trigger/guard mismatch against observer report")
        if rep["trigger_confirmed"] and receipt["real_trigger_invocations"] != 1:
            consistency_errors.append(
                f"receipt.real_trigger_invocations={receipt['real_trigger_invocations']}!=1 (trigger_confirmed=true)"
            )
        if not rep["trigger_confirmed"] and receipt["real_trigger_invocations"] != 0:
            consistency_errors.append(
                f"receipt.real_trigger_invocations={receipt['real_trigger_invocations']}!=0 (trigger_confirmed=false)"
            )

        scen = receipt["scenario"]
        if scen not in VALID_SCENARIOS:
            consistency_errors.append(f"Unknown executor receipt scenario: '{scen}'")
        else:
            expected_outcome_for_scen = "POSITIVE_SIGNAL_PASS" if scen == "POSITIVE_REPEATER" else "NEGATIVE_BROKEN_REJECT"
            if rep["expected_outcome"] != expected_outcome_for_scen:
                consistency_errors.append(
                    f"Scenario/outcome mismatch: receipt.scenario='{scen}' requires "
                    f"report.expected_outcome='{expected_outcome_for_scen}', got '{rep['expected_outcome']}'"
                )
            canonical_scen = CANONICAL_CASE_SCENARIOS.get(rep["case_id"])
            if canonical_scen is not None and scen != canonical_scen:
                consistency_errors.append(
                    f"Scenario/case_id mismatch: case_id='{rep['case_id']}' requires scenario='{canonical_scen}', got '{scen}'"
                )
            if args.expected_verdict == "PASS" and scen != "POSITIVE_REPEATER":
                consistency_errors.append(f"Expected PASS requires receipt.scenario='POSITIVE_REPEATER', got '{scen}'")
            if args.expected_verdict == "FAIL_BROKEN_CIRCUIT_REJECTED" and scen != "NEGATIVE_BROKEN":
                consistency_errors.append(
                    f"Expected FAIL_BROKEN_CIRCUIT_REJECTED requires receipt.scenario='NEGATIVE_BROKEN', got '{scen}'"
                )

        m_note = COMPLETED_TICKS_NOTE_RE.match(receipt["note"].strip())
        if m_note and int(m_note.group(1)) != recomputed_valid_ticks:
            consistency_errors.append(
                f"receipt.note '{receipt['note']}' contradicts recomputed_valid_logical_ticks={recomputed_valid_ticks}"
            )

        if scen == "INFRA_MISSING_ACCEPT":
            if (
                not rep["readiness_confirmed"]
                or not rep["trigger_confirmed"]
                or not rep["input_signal_observed"]
                or receipt["real_trigger_invocations"] != 1
                or start_events != 1
                or recomputed_valid_ticks < 1
                or recomputed_valid_ticks >= required_ticks
                or rep["output_detected"]
            ):
                consistency_errors.append(
                    "INFRA_MISSING_ACCEPT scenario requires readiness=true, trigger=true, input=true, "
                    "real_trigger_invocations=1, 1<=recomputed_valid_ticks<required_ticks, and output_detected=false"
                )
            if (
                not rep["duplicate_trigger_rejected"]
                or not rep["stale_ack_rejected"]
                or not receipt["second_trigger_blocked_before_side_effect"]
                or not receipt["stale_gen_trigger_blocked_before_side_effect"]
            ):
                consistency_errors.append(
                    "INFRA_MISSING_ACCEPT scenario requires full single-shot/ACK guard proofs"
                )
            if not MISSING_ACCEPT_POS_RE.search(obs_fail) or not ABORT_TICK_RE.search(obs_fail):
                consistency_errors.append(
                    "INFRA_MISSING_ACCEPT requires observer_failure_reason citing missing ACCEPT coords AND abort tick"
                )
        elif scen == "INFRA_UNREADY_CHUNK":
            if (
                rep["readiness_confirmed"]
                or rep["trigger_confirmed"]
                or rep["input_signal_observed"]
                or receipt["real_trigger_invocations"] != 0
                or len(events) != 0
                or rep["valid_logical_ticks_observed"] != 0
            ):
                consistency_errors.append(
                    "INFRA_UNREADY_CHUNK scenario requires readiness_confirmed=false, trigger_confirmed=false, "
                    "real_trigger_invocations=0, and 0 events"
                )
            if "Primary chunk (64,64)" not in obs_fail or "isPositionTickingWithEntitiesLoaded=false" not in obs_fail:
                consistency_errors.append(
                    f"INFRA_UNREADY_CHUNK requires observer_failure_reason targeting Primary chunk (64,64) with "
                    f"isPositionTickingWithEntitiesLoaded=false (got: '{obs_fail[:120]}')"
                )
            if "Primary chunk (" in receipt["note"] and "Primary chunk (64,64)" not in receipt["note"]:
                consistency_errors.append(
                    f"INFRA_UNREADY_CHUNK receipt.note cites wrong unready chunk target: '{receipt['note'][:120]}'"
                )
            if (
                rep["duplicate_trigger_rejected"]
                or rep["stale_ack_rejected"]
                or receipt["second_trigger_blocked_before_side_effect"]
                or receipt["stale_gen_trigger_blocked_before_side_effect"]
            ):
                consistency_errors.append(
                    "INFRA_UNREADY_CHUNK must not claim post-trigger guard proofs (trigger never fired)"
                )

    if rep["case_id"] == "unready_chunk_control":
        if "Primary chunk (64,64)" not in obs_fail or "isPositionTickingWithEntitiesLoaded=false" not in obs_fail:
            consistency_errors.append(
                f"unready_chunk_control requires observer_failure_reason targeting Primary chunk (64,64) with "
                f"isPositionTickingWithEntitiesLoaded=false (got: '{obs_fail[:120]}')"
            )
    elif rep["case_id"] == "missing_accept_control":
        if not MISSING_ACCEPT_POS_RE.search(obs_fail) or not ABORT_TICK_RE.search(obs_fail):
            consistency_errors.append(
                "missing_accept_control requires observer_failure_reason citing missing ACCEPT coords AND abort tick"
            )

    if not rep["readiness_confirmed"]:
        if (
            rep["trigger_confirmed"]
            or rep["input_signal_observed"]
            or len(events) != 0
            or rep["valid_logical_ticks_observed"] != 0
            or rep["trigger_logical_tick_t0"] != -1
            or rep["trigger_redstone_time_t0"] != -1
        ):
            consistency_errors.append(
                "Unready session (readiness_confirmed=false) contradicts trigger/input/events/T0/valid_logical_ticks_observed"
            )
    else:
        if rep["trigger_confirmed"]:
            if start_events != 1:
                consistency_errors.append(f"Expected exactly 1 EXECUTOR_TRIGGER_START event, got {start_events}")
            elif (
                recomputed_t0 < 0
                or recomputed_r0 < 0
                or recomputed_t0 != rep["trigger_logical_tick_t0"]
                or recomputed_r0 != rep["trigger_redstone_time_t0"]
                or start_pos is None
            ):
                consistency_errors.append("Summary T0/R0 or START pos contradicts EXECUTOR_TRIGGER_START event")
            else:
                expected_in_pos = [start_pos[0] + 1, start_pos[1], start_pos[2]]
                input_edge_present = any(t == recomputed_t0 and p == expected_in_pos for t, p in all_redstone_wire_edges)
                if rep["input_signal_observed"] and not input_edge_present:
                    consistency_errors.append(
                        f"No IN_TICK_REDSTONE_EDGE event proving input wire activation at {expected_in_pos} on T0={recomputed_t0}"
                    )
        else:
            if start_events != 0:
                consistency_errors.append(f"trigger_confirmed=false contradicts {start_events} EXECUTOR_TRIGGER_START event(s)")

    if recomputed_valid_ticks != rep["valid_logical_ticks_observed"]:
        consistency_errors.append(
            f"Inconsistent observation window: recomputed {recomputed_valid_ticks} consecutive "
            f"REGION_TICK_END events vs summary={rep['valid_logical_ticks_observed']}"
        )
    if recomputed_output_detected is not rep["output_detected"]:
        consistency_errors.append(
            f"Summary output_detected={rep['output_detected']} contradicts ACCEPT events={recomputed_output_detected}"
        )
    if not rep["output_detected"]:
        if (
            rep["output_logical_tick"] != -1
            or rep["output_redstone_time"] != -1
            or rep["output_delay_logical_ticks"] != -1
            or rep["output_delay_redstone_ticks"] != -1
        ):
            consistency_errors.append(
                "output_detected=false contradicts non-sentinel output_logical_tick/output_redstone_time/delay summary fields"
            )
    elif first_accept_tick is not None and first_accept_redstone is not None:
        if rep["output_logical_tick"] != first_accept_tick or rep["output_redstone_time"] != first_accept_redstone:
            consistency_errors.append(
                f"Summary output timestamps (tick={rep['output_logical_tick']}, redstone={rep['output_redstone_time']}) "
                f"contradict first ACCEPT event (tick={first_accept_tick}, redstone={first_accept_redstone})"
            )

    # Validate observer_failure_reason abort tick & missing ACCEPT coordinates against recomputed event timeline
    if obs_fail:
        m_pos = MISSING_ACCEPT_POS_RE.search(obs_fail)
        if m_pos:
            if not rep["trigger_confirmed"] or start_events != 1 or start_pos is None:
                consistency_errors.append("Missing-ACCEPT observer failure requires verified trigger_confirmed=true and START event")
            else:
                cited_pos = [int(m_pos.group(1)), int(m_pos.group(2)), int(m_pos.group(3))]
                expected_acc = [start_pos[0] + 4, start_pos[1], start_pos[2]]
                if cited_pos != expected_acc:
                    consistency_errors.append(
                        f"observer_failure_reason missing ACCEPT pos {cited_pos} contradicts expected {expected_acc}"
                    )
        m_tick = ABORT_TICK_RE.search(obs_fail)
        if m_tick and not rep["region_stall_detected"]:
            abort_tick = int(m_tick.group(1))
            if not rep["trigger_confirmed"] or start_events != 1:
                consistency_errors.append(f"observer_failure_reason cites abort tick {abort_tick} without confirmed START event")
            else:
                if last_tick_end is not None:
                    expected_abort_ticks = (last_tick_end + 1,)
                else:
                    expected_abort_ticks = (recomputed_t0, recomputed_t0 + 1)
                if abort_tick not in expected_abort_ticks:
                    consistency_errors.append(
                        f"observer_failure_reason abort tick {abort_tick} contradicts event timeline "
                        f"(T0={recomputed_t0}, last_tick_end={last_tick_end}, expected={list(expected_abort_ticks)})"
                    )

    # Stage 2: Determine verdict cleanly from verified events & status flags
    if consistency_errors:
        verdict = "INFRASTRUCTURE_FAILURE"
        reason = consistency_errors[0]
    elif obs_fail:
        verdict, reason = "INFRASTRUCTURE_FAILURE", f"Observer failure: {obs_fail}"
    elif not rep["readiness_confirmed"]:
        verdict, reason = "INFRASTRUCTURE_FAILURE", "Deterministic readiness handshake NOT confirmed"
    elif rep["topology_discontinuity_detected"]:
        verdict, reason = "INFRASTRUCTURE_FAILURE", "Region topology discontinuity detected"
    elif rep["region_stall_detected"]:
        verdict, reason = "INFRASTRUCTURE_FAILURE", "Region stall detected"
    elif rep["tick_readiness_lost_detected"]:
        verdict, reason = "INFRASTRUCTURE_FAILURE", "Chunk tick readiness lost during window"
    elif not rep["trigger_confirmed"] or not rep["input_signal_observed"]:
        verdict, reason = "INFRASTRUCTURE_FAILURE", "START trigger or input wire activation NOT proven"
    else:
        if recomputed_valid_ticks < required_ticks:
            verdict, reason = (
                "INFRASTRUCTURE_FAILURE",
                f"Incomplete observation window: recomputed {recomputed_valid_ticks} consecutive "
                f"REGION_TICK_END events (required>={required_ticks})",
            )
        else:
            exp = rep["expected_outcome"]
            expected_out_wire_pos = [start_pos[0] + 3, start_pos[1], start_pos[2]]
            # Inspect ALL IN_TICK_REDSTONE_EDGE events (including synchronous edges BEFORE START ACK!)
            out_wire_lit = any(p == expected_out_wire_pos for _, p in all_redstone_wire_edges)
            if exp == "POSITIVE_SIGNAL_PASS":
                if not recomputed_output_detected:
                    verdict, reason = "FAIL_MISMATCH", "Positive control failed: no ACCEPT output observed in events"
                else:
                    recomputed_logical_delay = first_accept_tick - recomputed_t0
                    recomputed_redstone_delay = first_accept_redstone - recomputed_r0
                    if (
                        recomputed_logical_delay != rep["output_delay_logical_ticks"]
                        or recomputed_redstone_delay != rep["output_delay_redstone_ticks"]
                    ):
                        consistency_errors.append(
                            f"Summary output delays (logical={rep['output_delay_logical_ticks']}, "
                            f"redstone={rep['output_delay_redstone_ticks']}) contradict recomputed ACCEPT "
                            f"(logical={recomputed_logical_delay}, redstone={recomputed_redstone_delay})"
                        )
                        verdict, reason = "INFRASTRUCTURE_FAILURE", consistency_errors[-1]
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
        if rep["duplicate_trigger_rejected"] is not True:
            guard_failures.append("report.duplicate_trigger_rejected!=true")
        if rep["stale_ack_rejected"] is not True:
            guard_failures.append("report.stale_ack_rejected!=true")
        if receipt["trigger_ack_accepted"] is not True:
            guard_failures.append("receipt.trigger_ack_accepted!=true")
        if receipt["duplicate_trigger_rejected"] is not True:
            guard_failures.append("receipt.duplicate_trigger_rejected!=true")
        if receipt["stale_ack_rejected"] is not True:
            guard_failures.append("receipt.stale_ack_rejected!=true")
        if receipt["real_trigger_invocations"] != 1:
            guard_failures.append(f"receipt.real_trigger_invocations={receipt['real_trigger_invocations']}!=1")
        if receipt["second_trigger_blocked_before_side_effect"] is not True:
            guard_failures.append("receipt.second_trigger_blocked_before_side_effect!=true")
        if receipt["stale_gen_trigger_blocked_before_side_effect"] is not True:
            guard_failures.append("receipt.stale_gen_trigger_blocked_before_side_effect!=true")
        if guard_failures:
            print(f"FAIL: live single-shot/ACK guard proofs missing: {', '.join(guard_failures)}", file=sys.stderr)
            return 1

    out = {
        "engine": "CANDIDATE_T_NATURAL_RUN",
        "mode": rep["mode"],
        "run_id": rep["run_id"],
        "case_id": rep["case_id"],
        "expected_verdict": args.expected_verdict,
        "actual_verdict": verdict,
        "recomputed_valid_logical_ticks": recomputed_valid_ticks,
        "recomputed_output_detected": recomputed_output_detected,
        "recomputed_output_delay_logical_ticks": recomputed_logical_delay,
        "recomputed_output_delay_redstone_ticks": recomputed_redstone_delay,
        "receipt_bound": receipt is not None,
        "real_trigger_invocations": receipt["real_trigger_invocations"] if receipt else None,
        "consistency_errors": consistency_errors,
        "reason": reason,
    }
    print(json.dumps(out, indent=2, ensure_ascii=False))

    if verdict != args.expected_verdict:
        print(
            f"FAIL: verdict mismatch for {rep['case_id']}: expected {args.expected_verdict}, got {verdict} ({reason})",
            file=sys.stderr,
        )
        return 1
    if consistency_errors:
        print(
            f"FAIL: artifact consistency violation for {rep['case_id']}: {'; '.join(consistency_errors)}",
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
    pv.add_argument("--expected-test-id", default="")
    pv.add_argument("--expected-test-substr", default="")
    pv.add_argument("--expected-fixture-kind", choices=("", "signal", "broken", "no_input"), default="")
    pv.add_argument("--expected-structure-id", default="")
    pv.add_argument("--expected-min-start-logs", type=int, default=-1)
    pv.add_argument("--require-timeout-window", action="store_true")
    pv.add_argument("--expected-failure-substr", default="")

    pt = sub.add_parser("candidate-t")
    pt.add_argument("--report", required=True)
    pt.add_argument("--trace", default="")
    pt.add_argument("--receipt", default="")
    pt.add_argument("--expected-run-id", default="")
    pt.add_argument("--expected-case-id", default="")
    pt.add_argument("--expected-case-generation", type=int, default=1)
    pt.add_argument("--expected-start-pos", default="32,100,32")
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
