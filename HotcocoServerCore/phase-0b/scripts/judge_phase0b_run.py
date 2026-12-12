#!/usr/bin/env python3
"""Strict fail-closed Phase 0B dual-end judge (Vanilla 26.2 GameTest XML + Candidate T JSON/JSONL).

Exit codes:
  0 - Evaluated artifact matched exact expected Phase 0B verdict.
  1 - Artifact failed assertions or verdict did not match expected outcome.
  2 - Input file missing, empty, unreadable, or malformed JSON/XML.
"""

import argparse
import json
import os
import sys
import xml.etree.ElementTree as ET


def require_readable_nonempty(path: str) -> None:
    if not os.path.isfile(path):
        print(f"FAIL: required file missing: {path}", file=sys.stderr)
        sys.exit(2)
    if not os.access(path, os.R_OK):
        print(f"FAIL: required file unreadable: {path}", file=sys.stderr)
        sys.exit(2)
    if os.path.getsize(path) == 0:
        print(f"FAIL: required file empty: {path}", file=sys.stderr)
        sys.exit(2)


def judge_vanilla_xml(args) -> int:
    require_readable_nonempty(args.xml)
    try:
        tree = ET.parse(args.xml)
        root = tree.getroot()
    except Exception as exc:
        print(f"FAIL: malformed XML {args.xml}: {exc}", file=sys.stderr)
        return 2

    if root.tag not in ("testsuite", "testsuites"):
        print(f"FAIL: unexpected XML root tag '{root.tag}' in {args.xml}", file=sys.stderr)
        return 2

    cases = root.findall(".//testcase")
    tests = len(cases)
    failures = sum(1 for tc in cases if tc.find("failure") is not None)
    errors = sum(1 for tc in cases if tc.find("error") is not None)
    skipped = sum(1 for tc in cases if tc.find("skipped") is not None)

    # If outer/inner testsuite explicitly sets numeric attributes, ensure they agree with testcase elements
    if "tests" in root.attrib and int(root.attrib["tests"]) != tests:
        print(f"FAIL: XML tests attribute ({root.attrib['tests']}) != testcase count ({tests})", file=sys.stderr)
        return 1
    if "failures" in root.attrib and int(root.attrib["failures"]) != failures:
        print(f"FAIL: XML failures attribute ({root.attrib['failures']}) != failure elements ({failures})", file=sys.stderr)
        return 1

    if tests != args.expected_tests:
        print(
            f"FAIL: expected {args.expected_tests} testcases in {args.xml}, got tests={tests}",
            file=sys.stderr,
        )
        return 1
    if failures != args.expected_failures or errors != 0 or skipped != 0:
        print(
            f"FAIL: unexpected Vanilla GameTest counts in {args.xml}: tests={tests} failures={failures} errors={errors} skipped={skipped} (expected failures={args.expected_failures})",
            file=sys.stderr,
        )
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

    verdict = "PASS" if args.expected_failures == 0 else "FAIL_BROKEN_CIRCUIT_REJECTED"
    out = {
        "engine": "VANILLA_26_2_GAMETEST",
        "xml_basename": os.path.basename(args.xml),
        "tests": tests,
        "failures": failures,
        "errors": errors,
        "skipped": skipped,
        "verdict": verdict,
    }
    print(json.dumps(out, indent=2, ensure_ascii=False))
    return 0


def judge_candidate_t(args) -> int:
    require_readable_nonempty(args.report)
    try:
        with open(args.report, encoding="utf-8") as f:
            rep = json.load(f)
    except Exception as exc:
        print(f"FAIL: malformed report JSON {args.report}: {exc}", file=sys.stderr)
        return 2

    if args.trace:
        if not os.path.isfile(args.trace) or not os.access(args.trace, os.R_OK):
            print(f"FAIL: trace JSONL missing or unreadable: {args.trace}", file=sys.stderr)
            return 2
        with open(args.trace, encoding="utf-8") as f:
            trace_lines = [ln for ln in f.read().splitlines() if ln.strip()]
        if len(trace_lines) != len(rep.get("events", [])):
            print(
                f"FAIL: trace JSONL line count ({len(trace_lines)}) != report events length ({len(rep.get('events', []))})",
                file=sys.stderr,
            )
            return 1

    # Classify strictly following NaturalRunPhase0BJudge rules
    verdict = None
    reason = ""
    if rep.get("schema_version") != "hotcoco-phase0b-v1":
        verdict, reason = "INFRASTRUCTURE_FAILURE", f"Unexpected schema_version: {rep.get('schema_version')}"
    elif rep.get("mode") != "NATURAL_RUN_OBSERVED":
        verdict, reason = "INFRASTRUCTURE_FAILURE", f"Invalid mode (must be NATURAL_RUN_OBSERVED): {rep.get('mode')}"
    elif not rep.get("run_id") or not rep.get("case_id"):
        verdict, reason = "INFRASTRUCTURE_FAILURE", "Blank run_id or case_id"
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
    elif int(rep.get("valid_logical_ticks_observed", 0)) < max(16, int(rep.get("min_required_logical_ticks", 16))):
        verdict, reason = (
            "INFRASTRUCTURE_FAILURE",
            f"Incomplete window: observed {rep.get('valid_logical_ticks_observed')} < 16 valid logical ticks",
        )
    else:
        # Validate event monotonic sequence, matching generation, and exactly 1 START event
        events = rep.get("events", [])
        expected_seq = 1
        start_events = 0
        for ev in events:
            if ev.get("run_id") != rep.get("run_id") or ev.get("case_id") != rep.get("case_id"):
                verdict, reason = "INFRASTRUCTURE_FAILURE", f"Event run_id/case_id mismatch at seq={ev.get('seq')}"
                break
            if ev.get("case_generation") != rep.get("case_generation"):
                verdict, reason = "INFRASTRUCTURE_FAILURE", f"Stale/cross-generation event at seq={ev.get('seq')}"
                break
            if ev.get("seq") != expected_seq:
                verdict, reason = "INFRASTRUCTURE_FAILURE", f"Non-monotonic seq: expected {expected_seq}, got {ev.get('seq')}"
                break
            expected_seq += 1
            if ev.get("phase") == "EXECUTOR_TRIGGER_START":
                start_events += 1
        if verdict is None and start_events != 1:
            verdict, reason = "INFRASTRUCTURE_FAILURE", f"Expected exactly 1 EXECUTOR_TRIGGER_START event, got {start_events}"

    if verdict is None:
        exp = rep.get("expected_outcome")
        if exp == "POSITIVE_SIGNAL_PASS":
            if not rep.get("output_detected"):
                verdict, reason = "FAIL_MISMATCH", "Positive control failed: no ACCEPT output observed"
            elif args.expected_redstone_delay_ticks >= 0 and int(rep.get("output_delay_redstone_ticks", -1)) != args.expected_redstone_delay_ticks:
                verdict, reason = (
                    "FAIL_MISMATCH",
                    f"Positive redstone delay mismatch: expected {args.expected_redstone_delay_ticks}, got {rep.get('output_delay_redstone_ticks')}",
                )
            else:
                verdict = "PASS"
                reason = (
                    f"Positive control passed at +{rep.get('output_delay_redstone_ticks')} redstone ticks "
                    f"(+{rep.get('output_delay_logical_ticks')} region logical ticks) across {rep.get('valid_logical_ticks_observed')} valid continuous ticks"
                )
        elif exp == "NEGATIVE_BROKEN_REJECT":
            if rep.get("output_detected"):
                verdict, reason = "FAIL_MISMATCH", "Negative control unexpectedly detected ACCEPT output"
            else:
                verdict = "FAIL_BROKEN_CIRCUIT_REJECTED"
                reason = (
                    f"Negative control properly rejected broken circuit: input confirmed at T0="
                    f"{rep.get('trigger_logical_tick_t0')}, full {rep.get('valid_logical_ticks_observed')} valid ticks observed with zero output"
                )
        else:
            verdict, reason = "INFRASTRUCTURE_FAILURE", f"Unknown expected_outcome: {exp}"

    if args.require_guard_proofs and verdict in ("PASS", "FAIL_BROKEN_CIRCUIT_REJECTED"):
        if not rep.get("duplicate_trigger_rejected") or not rep.get("stale_ack_rejected"):
            print(
                f"FAIL: live duplicate_trigger_rejected ({rep.get('duplicate_trigger_rejected')}) "
                f"or stale_ack_rejected ({rep.get('stale_ack_rejected')}) not confirmed",
                file=sys.stderr,
            )
            return 1

    out = {
        "engine": "CANDIDATE_T_NATURAL_RUN",
        "mode": rep.get("mode"),
        "run_id": rep.get("run_id"),
        "case_id": rep.get("case_id"),
        "expected_verdict": args.expected_verdict,
        "actual_verdict": verdict,
        "valid_logical_ticks_observed": rep.get("valid_logical_ticks_observed"),
        "output_detected": rep.get("output_detected"),
        "output_delay_logical_ticks": rep.get("output_delay_logical_ticks"),
        "output_delay_redstone_ticks": rep.get("output_delay_redstone_ticks"),
        "reason": reason,
    }
    print(json.dumps(out, indent=2, ensure_ascii=False))
    if verdict != args.expected_verdict:
        print(
            f"FAIL: verdict mismatch for {rep.get('case_id')}: expected {args.expected_verdict}, got {verdict} ({reason})",
            file=sys.stderr,
        )
        return 1
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)

    pv = sub.add_parser("vanilla")
    pv.add_argument("--xml", required=True)
    pv.add_argument("--expected-tests", type=int, required=True)
    pv.add_argument("--expected-failures", type=int, required=True)
    pv.add_argument("--expected-test-substr", default="")

    pt = sub.add_parser("candidate-t")
    pt.add_argument("--report", required=True)
    pt.add_argument("--trace", default="")
    pt.add_argument("--expected-verdict", required=True)
    pt.add_argument("--expected-redstone-delay-ticks", type=int, default=-1)
    pt.add_argument("--require-guard-proofs", action="store_true")

    args = ap.parse_args()
    if args.cmd == "vanilla":
        return judge_vanilla_xml(args)
    return judge_candidate_t(args)


if __name__ == "__main__":
    sys.exit(main())
