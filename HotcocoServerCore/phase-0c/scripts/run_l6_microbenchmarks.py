#!/usr/bin/env python3
"""
Phase 0C L6 Microbenchmark & Probe Runner.

Executes sequentially (zero competing CPU load):
  1. HotPathFiveGroupBench deterministic checksum preflight (all 5 groups equal)
  2. OpenJDK JMH 1.37 5-group benchmark (-prof gc, 3 forks x 5 measurement iterations)
  3. C2 JIT -XX:+PrintInlining proof comparing G3 (monomorphic inline) vs G4 (megamorphic virtual call)
  4. AllocationProbe25 under -XX:-UseCompactObjectHeaders vs -XX:+UseCompactObjectHeaders (-XX:+UseZGC -Xmx256m)
  5. OffsetTicksUnpatchedBaselineProbe against verified Baseline U (expecting exit code 2: unpatched pre-0D)

Emits sanitized JSON evidence files ready for verify_phase0c_artifacts.py.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import subprocess
import sys
from datetime import datetime, timezone
from typing import Any

EXPECTED_U_OUTER_SHA = "0b9026c1dabf8da468c660b7b86901d57699b2772b0bb3ebc84e3ff79a39bdb7"
EXPECTED_U_INNER_SHA = "aa2bb6aedee2ee756f51eb91252cb97e3011b904188996d74051da8e795c2f5d"


def sha256_file(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run_checked(cmd: list[str], cwd: pathlib.Path | None = None) -> str:
    proc = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(
            f"Command failed (rc={proc.returncode}): {' '.join(cmd)}\nSTDOUT:\n{proc.stdout[-1200:]}\nSTDERR:\n{proc.stderr[-1200:]}"
        )
    return proc.stdout


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--l6-jar", required=True)
    p.add_argument("--jmh-dir", default="/home/antigravity/hotcoco-phase0c-sandbox/tools/jmh")
    p.add_argument("--u-outer-jar", default="/home/antigravity/hotcoco-phase0a-sandbox/upstream-folia/folia-server/build/libs/folia-paperclip-26.2.local-SNAPSHOT.jar")
    p.add_argument("--u-unpacked-dir", default="/home/antigravity/hotcoco-phase0c-sandbox/tools/u-unpacked")
    p.add_argument("--work-dir", required=True)
    p.add_argument("--out-dir", required=True)
    args = p.parse_args()

    l6_jar = pathlib.Path(args.l6_jar)
    jmh_dir = pathlib.Path(args.jmh_dir)
    work_dir = pathlib.Path(args.work_dir)
    out_dir = pathlib.Path(args.out_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    jmh_jars = {
        "jmh-core-1.37.jar": jmh_dir / "jmh-core-1.37.jar",
        "jmh-generator-annprocess-1.37.jar": jmh_dir / "jmh-generator-annprocess-1.37.jar",
        "jopt-simple-5.0.4.jar": jmh_dir / "jopt-simple-5.0.4.jar",
        "commons-math3-3.6.1.jar": jmh_dir / "commons-math3-3.6.1.jar",
    }
    jmh_hashes = {k: sha256_file(v) for k, v in jmh_jars.items()}
    jmh_cp = ":".join(str(x) for x in [
        l6_jar,
        jmh_jars["jmh-core-1.37.jar"],
        jmh_jars["jopt-simple-5.0.4.jar"],
        jmh_jars["commons-math3-3.6.1.jar"],
    ])
    jdk_ver = subprocess.run(["java", "-version"], capture_output=True, text=True).stderr.splitlines()[0]

    # 1. Deterministic checksum preflight
    print("=== [L6 1/5] Checksum equality preflight ===")
    chk_out = run_checked(["java", "-cp", jmh_cp, "io.hotcoco.verify.l6.HotPathFiveGroupBench"])
    checksum_preflight = json.loads(chk_out.strip().splitlines()[-1])
    if not checksum_preflight.get("all_equal"):
        raise RuntimeError(f"Checksum preflight failed: {checksum_preflight}")
    print("  Checksums equal:", checksum_preflight)

    # 2. Full OpenJDK JMH 1.37 5-group benchmark with -prof gc
    print("=== [L6 2/5] Running OpenJDK JMH 1.37 5-group benchmark (-prof gc, 3 forks x 5 iters) ===")
    raw_jmh_json = work_dir / "jmh-raw-5group.json"
    jmh_stdout = run_checked([
        "java", "-cp", jmh_cp, "org.openjdk.jmh.Main",
        r"io\.hotcoco\.verify\.l6\.HotPathFiveGroupBench\..*",
        "-prof", "gc",
        "-f", "3", "-wi", "3", "-w", "400ms", "-i", "5", "-r", "500ms",
        "-jvmArgs", "-Xms256m -Xmx256m -XX:+UseG1GC",
        "-rf", "json", "-rff", str(raw_jmh_json),
    ])
    (work_dir / "jmh-stdout.txt").write_text(jmh_stdout, encoding="utf-8")
    raw_entries = json.loads(raw_jmh_json.read_text(encoding="utf-8"))

    groups: dict[str, Any] = {}
    for entry in raw_entries:
        bname = entry["benchmark"].split(".")[-1]
        pm = entry["primaryMetric"]
        sm = entry.get("secondaryMetrics", {})
        alloc_norm = (sm.get("gc.alloc.rate.norm") or {}).get("score", 0.0)
        alloc_rate = (sm.get("gc.alloc.rate") or {}).get("score", 0.0)
        gc_count = (sm.get("gc.count") or {}).get("score", 0.0)
        gc_time = (sm.get("gc.time") or {}).get("score", 0.0)
        err = pm.get("scoreError", 0.0)
        if err == "NaN" or err is None:
            err = 0.0
        groups[bname] = {
            "benchmark": entry["benchmark"],
            "mode": entry["mode"],
            "forks": entry["forks"],
            "warmup_iterations": entry["warmupIterations"],
            "measurement_iterations": entry["measurementIterations"],
            "score_ns_per_op": round(float(pm["score"]), 3),
            "score_error_999": round(float(err), 3),
            "score_unit": pm["scoreUnit"],
            "raw_fork_scores_ns_per_op": [[round(float(x), 3) for x in fork] for fork in pm["rawData"]],
            "gc_alloc_rate_mb_per_sec": round(float(alloc_rate), 3),
            "gc_alloc_rate_norm_bytes_per_op": round(float(alloc_norm), 3),
            "gc_count": round(float(gc_count), 3),
            "gc_time_ms": round(float(gc_time), 3),
        }

    # 3. C2 JIT -XX:+PrintInlining proof (G3 vs G4)
    print("=== [L6 3/5] Capturing C2 -XX:+PrintInlining proof for G3 vs G4 ===")
    inl_stdout = run_checked([
        "java", "-cp", jmh_cp, "org.openjdk.jmh.Main",
        r"io\.hotcoco\.verify\.l6\.HotPathFiveGroupBench\.(g3MonomorphicSpi|g4MegamorphicSpi)",
        "-f", "1", "-wi", "2", "-w", "300ms", "-i", "1", "-r", "300ms",
        "-jvmArgs", "-Xms256m -Xmx256m -XX:+UnlockDiagnosticVMOptions -XX:+PrintInlining",
    ])
    (work_dir / "jmh-inlining-raw.txt").write_text(inl_stdout, encoding="utf-8")

    g3_lines: list[str] = []
    g4_lines: list[str] = []
    section = ""
    for line in inl_stdout.splitlines():
        if "# Benchmark: io.hotcoco.verify.l6.HotPathFiveGroupBench.g3MonomorphicSpi" in line:
            section = "g3"
        elif "# Benchmark: io.hotcoco.verify.l6.HotPathFiveGroupBench.g4MegamorphicSpi" in line:
            section = "g4"
        elif section == "g3" and (
            "VanillaDecayRule::computeNeighborSignal" in line or "staticComputeNeighborSignal" in line
        ) and "inline (hot)" in line:
            if len(g3_lines) < 6:
                g3_lines.append(line.strip())
        elif section == "g4" and "RedstoneDecayRule::computeNeighborSignal" in line and "virtual call" in line:
            if len(g4_lines) < 6:
                g4_lines.append(line.strip())

    g1_score = groups["g1RawHost"]["score_ns_per_op"]
    g2_score = groups["g2StaticDirect"]["score_ns_per_op"]
    g3_score = groups["g3MonomorphicSpi"]["score_ns_per_op"]
    g4_score = groups["g4MegamorphicSpi"]["score_ns_per_op"]
    g5_score = groups["g5BoxingAntipattern"]["score_ns_per_op"]

    jmh_report = {
        "schema_version": "hotcoco.phase0c.l6_jmh_5group.v1",
        "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "jdk_version": jdk_ver,
        "jvm_args": "-Xms256m -Xmx256m -XX:+UseG1GC",
        "l6_bench_jar_sha256": sha256_file(l6_jar),
        "jmh_toolchain": {
            "jmh_version": "1.37",
            "artifact_sha256": jmh_hashes,
        },
        "workload_spec": {
            "grid_size": 1024,
            "seed_hex": "0x2620C0C0CAFEBABEL",
            "description": "1024-cell packed-BlockPos redstone neighbor decay & XOR checksum across 5 groups (G1 raw host, G2 static direct, G3 monomorphic SPI, G4 4-way megamorphic SPI, G5 boxing+lambda+snapshot negative control).",
        },
        "checksum_preflight": checksum_preflight,
        "groups": groups,
        "relative_ratios_vs_g1": {
            "g2_vs_g1_time_ratio": round(g2_score / g1_score, 3),
            "g3_vs_g1_time_ratio": round(g3_score / g1_score, 3),
            "g3_vs_g2_time_ratio": round(g3_score / g2_score, 3),
            "g4_vs_g3_megamorphic_penalty_ratio": round(g4_score / g3_score, 3),
            "g5_vs_g1_boxing_penalty_ratio": round(g5_score / g1_score, 3),
        },
        "jit_inlining_proof": {
            "flags": "-XX:+UnlockDiagnosticVMOptions -XX:+PrintInlining",
            "g3_monomorphic_inlined_hot": len(g3_lines) > 0,
            "g4_megamorphic_virtual_call_failed_inline": len(g4_lines) > 0,
            "g3_evidence_lines": g3_lines,
            "g4_evidence_lines": g4_lines,
        },
    }
    (out_dir / "l6-jmh-5group-results.json").write_text(json.dumps(jmh_report, indent=2) + "\n", encoding="utf-8")
    print("  Wrote l6-jmh-5group-results.json")

    # 4. AllocationProbe25 (-XX:-UseCompactObjectHeaders vs -XX:+UseCompactObjectHeaders)
    print("=== [L6 4/5] Running AllocationProbe25 ===")
    off_out = run_checked(["java", "-XX:+UseZGC", "-Xmx256m", "-XX:-UseCompactObjectHeaders", "-cp", str(l6_jar), "io.hotcoco.verify.l6.AllocationProbe25"])
    on_out = run_checked(["java", "-XX:+UseZGC", "-Xmx256m", "-XX:+UseCompactObjectHeaders", "-cp", str(l6_jar), "io.hotcoco.verify.l6.AllocationProbe25"])
    alloc_report = {
        "schema_version": "hotcoco.phase0c.l6_allocation_probe.v1",
        "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "l6_bench_jar_sha256": sha256_file(l6_jar),
        "single_object_scope_disclaimer": (
            "Measures single-object allocation bytes on local OpenJDK 25 ONLY (BlockPos 24B->24B, "
            "Vec3 40B->32B under JEP 519). MUST NOT be extrapolated directly to whole-server heap, "
            "GC pause, or TPS percentages."
        ),
        "coh_disabled": json.loads(off_out.strip().splitlines()[-1]),
        "coh_enabled": json.loads(on_out.strip().splitlines()[-1]),
    }
    (out_dir / "l6-allocation-probe.json").write_text(json.dumps(alloc_report, indent=2) + "\n", encoding="utf-8")
    print("  Wrote l6-allocation-probe.json")

    # 5. OffsetTicksUnpatchedBaselineProbe against verified unmodified Baseline U
    print("=== [L6 5/5] Running OffsetTicksUnpatchedBaselineProbe on unmodified Baseline U ===")
    u_outer = pathlib.Path(args.u_outer_jar)
    outer_sha = sha256_file(u_outer)
    if outer_sha != EXPECTED_U_OUTER_SHA:
        raise RuntimeError(f"Baseline U outer SHA mismatch: {outer_sha}")
    unpack_dir = pathlib.Path(args.u_unpacked_dir)
    unpack_dir.mkdir(parents=True, exist_ok=True)
    inner_jar = unpack_dir / "versions/26.2/folia-26.2.jar"
    if not inner_jar.exists():
        run_checked(["java", "-Dpaperclip.patchonly=true", "-jar", str(u_outer)], cwd=unpack_dir)
    inner_sha = sha256_file(inner_jar)
    if inner_sha != EXPECTED_U_INNER_SHA:
        raise RuntimeError(f"Baseline U inner SHA mismatch: {inner_sha}")

    libs = sorted(str(p) for p in (unpack_dir / "libraries").rglob("*.jar"))
    probe_cp = ":".join([str(l6_jar), str(inner_jar)] + libs)
    proc = subprocess.run(
        ["java", "-cp", probe_cp, "io.hotcoco.verify.l6.OffsetTicksUnpatchedBaselineProbe"],
        capture_output=True, text=True, check=False,
    )
    if proc.returncode != 2:
        raise RuntimeError(f"Expected exit code 2 from OffsetTicksUnpatchedBaselineProbe on unpatched U, got {proc.returncode}: {proc.stderr}")
    probe_json = json.loads(proc.stdout.strip().splitlines()[-1])
    probe_json["u_outer_sha256"] = outer_sha
    probe_json["u_inner_sha256"] = inner_sha
    probe_json["observed_exit_code"] = proc.returncode
    probe_json["l6_bench_jar_sha256"] = sha256_file(l6_jar)
    probe_json["phase_0c_boundary_note"] = (
        "Confirms Baseline U (acf6733) remains UNPATCHED in Phase 0C (exit code 2, 12 priority "
        "changes, 2 budget=1 HIGH/NORMAL inversions). Reserved solely for Phase 0D Candidate F1."
    )
    (out_dir / "offset-ticks-baseline-probe.json").write_text(json.dumps(probe_json, indent=2) + "\n", encoding="utf-8")
    print("  Wrote offset-ticks-baseline-probe.json (exit_code=2 confirmed)")


if __name__ == "__main__":
    main()
