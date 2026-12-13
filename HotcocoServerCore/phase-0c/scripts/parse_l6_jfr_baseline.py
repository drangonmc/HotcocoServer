#!/usr/bin/env python3
"""
Phase 0C L6 Local Baseline Parser & Aggregator.

Parses sanitized runtime evidence from a single local U or T session
(console.log, rss-samples.csv, session.jfr via OpenJDK `jfr print --json`),
or aggregates paired alternating sessions into l6-local-u-vs-t-baseline.json.

Never reads or emits player PII, IPs, tokens, or raw binary JFR dumps.
"""

from __future__ import annotations

import argparse
import collections
import csv
import json
import math
import pathlib
import re
import statistics
import subprocess
import sys
from typing import Any

ISO_DUR_RE = re.compile(r"^PT(?:(\d+)H)?(?:(\d+)M)?([0-9]+(?:\.[0-9]+)?)S$")
DONE_RE = re.compile(r"Done \(([0-9]+(?:\.[0-9]+)?)s\)!")
SCHED_THREADS_RE = re.compile(r"Initialised EDF Folia scheduler with initial (\d+) target thread")
TOTAL_REGIONS_RE = re.compile(r"-\s*Total regions:\s*(\d+)")
UTIL_RE = re.compile(r"-\s*Utilisation:\s*([0-9.]+)%\s*/\s*([0-9.]+)%")
LOWEST_TPS_RE = re.compile(r"-\s*Lowest Region TPS:\s*([0-9.]+)")
MEDIAN_TPS_RE = re.compile(r"-\s*Median Region TPS:\s*([0-9.]+)")
HIGHEST_TPS_RE = re.compile(r"-\s*Highest Region TPS:\s*([0-9.]+)")
REGION_STAT_RE = re.compile(r"([0-9.]+)%\s+util at\s+([0-9.]+)\s+MSPT at\s+([0-9.]+)\s+TPS")
REGION_COUNTS_RE = re.compile(r"Chunks:\s*(\d+)\s+Players:\s*(\d+)\s+Entities:\s*(\d+)")


def parse_iso_duration_ms(raw: Any) -> float:
    if raw is None:
        return 0.0
    if isinstance(raw, (int, float)):
        return float(raw) / 1_000_000.0
    s = str(raw).strip()
    m = ISO_DUR_RE.match(s)
    if not m:
        return 0.0
    h = int(m.group(1) or 0)
    mins = int(m.group(2) or 0)
    secs = float(m.group(3))
    return (h * 3600.0 + mins * 60.0 + secs) * 1000.0


def load_jfr_events(jfr_path: pathlib.Path, event_name: str) -> list[dict[str, Any]]:
    cmd = ["jfr", "print", "--json", "--events", event_name, str(jfr_path)]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"jfr print failed (rc={proc.returncode}) for {event_name}: {proc.stderr.strip()}")
    parsed = json.loads(proc.stdout)
    return parsed.get("recording", {}).get("events", [])


def parse_console(console_path: pathlib.Path) -> dict[str, Any]:
    lines = console_path.read_text(encoding="utf-8", errors="replace").splitlines()
    boot_seconds: float | None = None
    scheduler_threads: int | None = None
    error_count = 0
    fatal_count = 0
    unloaded_pos_count = 0
    folia_version_seen = False
    plugins_initialized: int | None = None
    observer_enabled = False
    executor_enabled = False

    tps_reports: list[dict[str, Any]] = []
    cur: dict[str, Any] | None = None

    for line in lines:
        if "ERROR]:" in line:
            error_count += 1
        if "FATAL]:" in line:
            fatal_count += 1
        if "That position is not loaded" in line:
            unloaded_pos_count += 1
        if "Loading Folia 26.2-DEV-HEAD@acf6733" in line:
            folia_version_seen = True
        m_plug = re.search(r"Initialized (\d+) plugins?", line)
        if m_plug:
            plugins_initialized = int(m_plug.group(1))
        if "[Phase0B-Observer] Enabled read-only observer" in line:
            observer_enabled = True
        if "[Phase0B-Executor] Enabled separate fixture executor" in line:
            executor_enabled = True

        m_done = DONE_RE.search(line)
        if m_done and boot_seconds is None:
            boot_seconds = float(m_done.group(1))

        m_sched = SCHED_THREADS_RE.search(line)
        if m_sched:
            scheduler_threads = int(m_sched.group(1))

        if "Server Health Report" in line:
            if cur is not None:
                tps_reports.append(cur)
            cur = {"regions_sampled": []}
            continue

        if cur is not None:
            m = TOTAL_REGIONS_RE.search(line)
            if m:
                cur["total_regions"] = int(m.group(1))
                continue
            m = UTIL_RE.search(line)
            if m:
                cur["utilisation_pct"] = float(m.group(1))
                cur["utilisation_cap_pct"] = float(m.group(2))
                continue
            m = LOWEST_TPS_RE.search(line)
            if m:
                cur["lowest_tps"] = float(m.group(1))
                continue
            m = MEDIAN_TPS_RE.search(line)
            if m:
                cur["median_tps"] = float(m.group(1))
                continue
            m = HIGHEST_TPS_RE.search(line)
            if m:
                cur["highest_tps"] = float(m.group(1))
                continue
            m = REGION_STAT_RE.search(line)
            if m:
                cur["regions_sampled"].append({
                    "util_pct": float(m.group(1)),
                    "mspt": float(m.group(2)),
                    "tps": float(m.group(3)),
                })
                continue
            m = REGION_COUNTS_RE.search(line)
            if m and cur["regions_sampled"]:
                cur["regions_sampled"][-1]["chunks"] = int(m.group(1))
                cur["regions_sampled"][-1]["players"] = int(m.group(2))
                cur["regions_sampled"][-1]["entities"] = int(m.group(3))
                continue
            if "INFO]:" in line and "Server Health Report" not in line:
                tps_reports.append(cur)
                cur = None

    if cur is not None:
        tps_reports.append(cur)

    # Extract steady-state per-report max-region MSPT and lowest TPS
    mspt_values: list[float] = []
    tps_values: list[float] = []
    util_values: list[float] = []
    region_counts: list[int] = []
    for rep in tps_reports:
        if "lowest_tps" in rep:
            tps_values.append(rep["lowest_tps"])
        if "utilisation_pct" in rep:
            util_values.append(rep["utilisation_pct"])
        if "total_regions" in rep:
            region_counts.append(rep["total_regions"])
        if rep.get("regions_sampled"):
            mspt_values.append(max(r["mspt"] for r in rep["regions_sampled"]))

    return {
        "boot_seconds": boot_seconds,
        "scheduler_threads": scheduler_threads,
        "folia_acf6733_banner_seen": folia_version_seen,
        "plugins_initialized": plugins_initialized if plugins_initialized is not None else 0,
        "observer_enabled": observer_enabled,
        "executor_enabled": executor_enabled,
        "error_lines": error_count,
        "fatal_lines": fatal_count,
        "unloaded_position_warnings": unloaded_pos_count,
        "tps_report_count": len(tps_reports),
        "tps_reports": tps_reports,
        "steady_state_mspt_samples": mspt_values,
        "steady_state_mspt_mean": round(statistics.mean(mspt_values), 3) if mspt_values else None,
        "steady_state_mspt_max": round(max(mspt_values), 3) if mspt_values else None,
        "steady_state_lowest_tps_mean": round(statistics.mean(tps_values), 3) if tps_values else None,
        "steady_state_lowest_tps_min": round(min(tps_values), 3) if tps_values else None,
        "steady_state_util_pct_mean": round(statistics.mean(util_values), 3) if util_values else None,
        "max_regions_observed": max(region_counts) if region_counts else 0,
    }


def parse_rss_csv(rss_path: pathlib.Path) -> dict[str, Any]:
    rss_kb: list[int] = []
    threads: list[int] = []
    with rss_path.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            if row.get("vm_rss_kb"):
                rss_kb.append(int(row["vm_rss_kb"]))
            if row.get("threads"):
                threads.append(int(row["threads"]))
    if not rss_kb:
        return {"sample_count": 0, "rss_mib_mean": None, "rss_mib_peak": None, "threads_peak": None}
    return {
        "sample_count": len(rss_kb),
        "rss_mib_min": round(min(rss_kb) / 1024.0, 2),
        "rss_mib_mean": round(statistics.mean(rss_kb) / 1024.0, 2),
        "rss_mib_peak": round(max(rss_kb) / 1024.0, 2),
        "threads_min": min(threads) if threads else None,
        "threads_mean": round(statistics.mean(threads), 2) if threads else None,
        "threads_peak": max(threads) if threads else None,
    }


def parse_jfr(jfr_path: pathlib.Path) -> dict[str, Any]:
    exec_events = load_jfr_events(jfr_path, "jdk.ExecutionSample")
    alloc_events = load_jfr_events(jfr_path, "jdk.ObjectAllocationSample")
    mon_events = load_jfr_events(jfr_path, "jdk.JavaMonitorEnter")
    park_events = load_jfr_events(jfr_path, "jdk.ThreadPark")
    gc_events = load_jfr_events(jfr_path, "jdk.GarbageCollection")
    gc_pause_events = load_jfr_events(jfr_path, "jdk.GCPhasePause")

    # CPU ExecutionSample analysis
    top_methods: collections.Counter[str] = collections.Counter()
    region_thread_methods: collections.Counter[str] = collections.Counter()
    hotcoco_observer_samples = 0
    region_thread_samples = 0

    for ev in exec_events:
        vals = ev.get("values", {})
        tname = (vals.get("sampledThread") or {}).get("javaName", "")
        is_region_thread = "Region Scheduler Thread" in tname
        if is_region_thread:
            region_thread_samples += 1
        st = vals.get("stackTrace") or {}
        frames = st.get("frames") or []
        if frames:
            top = frames[0].get("method") or {}
            cls = (top.get("type") or {}).get("name", "unknown").replace("/", ".")
            mname = top.get("name", "unknown")
            fq = f"{cls}.{mname}"
            top_methods[fq] += 1
            if is_region_thread:
                region_thread_methods[fq] += 1
        for fr in frames:
            cls = ((fr.get("method") or {}).get("type") or {}).get("name", "")
            if "io/hotcoco/verify/" in cls:
                hotcoco_observer_samples += 1
                break

    total_exec = len(exec_events)
    top_cpu_list = [
        {"method": m, "samples": c, "pct": round((c * 100.0 / total_exec), 2) if total_exec else 0.0}
        for m, c in top_methods.most_common(10)
    ]
    top_region_cpu_list = [
        {
            "method": m,
            "samples": c,
            "pct_of_region_samples": round((c * 100.0 / region_thread_samples), 2) if region_thread_samples else 0.0,
        }
        for m, c in region_thread_methods.most_common(10)
    ]

    # ObjectAllocationSample analysis (sampled thread-cumulative weight; may include pre-recording allocation in first sample)
    alloc_by_class: collections.Counter[str] = collections.Counter()
    total_alloc_weight = 0
    for ev in alloc_events:
        vals = ev.get("values", {})
        cls = (vals.get("objectClass") or {}).get("name", "unknown").replace("/", ".")
        weight = int(vals.get("weight") or 0)
        alloc_by_class[cls] += weight
        total_alloc_weight += weight

    top_alloc_list = [
        {
            "class": c,
            "sampled_bytes": b,
            "sampled_mib": round(b / (1024.0 * 1024.0), 3),
            "pct": round((b * 100.0 / total_alloc_weight), 2) if total_alloc_weight else 0.0,
        }
        for c, b in alloc_by_class.most_common(10)
    ]

    # JavaMonitorEnter contention analysis (synchronized monitors: #530 PoiManager, RegionFileStorage)
    mon_by_class: collections.Counter[str] = collections.Counter()
    mon_ms_by_class: dict[str, float] = collections.defaultdict(float)
    total_mon_ms = 0.0
    tracked_hotspots = {
        "PoiManager_villageDistanceTracker_530": {"events": 0, "total_ms": 0.0},
        "ThreadedRegionizer_291": {"events": 0, "total_ms": 0.0},
        "RegionFileStorage": {"events": 0, "total_ms": 0.0},
    }

    for ev in mon_events:
        vals = ev.get("values", {})
        mcls = (vals.get("monitorClass") or {}).get("name", "unknown").replace("/", ".")
        dur_ms = parse_iso_duration_ms(vals.get("duration"))
        mon_by_class[mcls] += 1
        mon_ms_by_class[mcls] += dur_ms
        total_mon_ms += dur_ms
        stack_text = " ".join(
            ((fr.get("method") or {}).get("type") or {}).get("name", "")
            for fr in ((vals.get("stackTrace") or {}).get("frames") or [])
        )
        combined = mcls + " " + stack_text
        if "PoiManager" in combined or "DistanceTracker" in combined:
            tracked_hotspots["PoiManager_villageDistanceTracker_530"]["events"] += 1
            tracked_hotspots["PoiManager_villageDistanceTracker_530"]["total_ms"] += dur_ms
        if "ThreadedRegionizer" in combined:
            tracked_hotspots["ThreadedRegionizer_291"]["events"] += 1
            tracked_hotspots["ThreadedRegionizer_291"]["total_ms"] += dur_ms
        if "RegionFileStorage" in combined:
            tracked_hotspots["RegionFileStorage"]["events"] += 1
            tracked_hotspots["RegionFileStorage"]["total_ms"] += dur_ms

    for v in tracked_hotspots.values():
        v["total_ms"] = round(v["total_ms"], 3)

    top_mon_list = [
        {"monitor_class": c, "events": n, "total_ms": round(mon_ms_by_class[c], 3)}
        for c, n in mon_by_class.most_common(10)
    ]

    # ThreadPark analysis (AQS / StampedLock parks such as ThreadedRegionizer #291 — NOT captured by JavaMonitorEnter!)
    park_by_class: collections.Counter[str] = collections.Counter()
    park_ms_by_class: dict[str, float] = collections.defaultdict(float)
    total_park_ms = 0.0
    tracked_park_hotspots = {
        "ThreadedRegionizer_StampedLock_291": {"events": 0, "total_ms": 0.0},
    }
    for ev in park_events:
        vals = ev.get("values", {})
        pcls = (vals.get("parkedClass") or {}).get("name", "unknown").replace("/", ".")
        dur_ms = parse_iso_duration_ms(vals.get("duration"))
        park_by_class[pcls] += 1
        park_ms_by_class[pcls] += dur_ms
        total_park_ms += dur_ms
        stack_text = " ".join(
            ((fr.get("method") or {}).get("type") or {}).get("name", "")
            for fr in ((vals.get("stackTrace") or {}).get("frames") or [])
        )
        if "ThreadedRegionizer" in (pcls + " " + stack_text):
            tracked_park_hotspots["ThreadedRegionizer_StampedLock_291"]["events"] += 1
            tracked_park_hotspots["ThreadedRegionizer_StampedLock_291"]["total_ms"] += dur_ms

    for v in tracked_park_hotspots.values():
        v["total_ms"] = round(v["total_ms"], 3)

    top_park_list = [
        {"parked_class": c, "events": n, "total_ms": round(park_ms_by_class[c], 3)}
        for c, n in park_by_class.most_common(10)
    ]

    # GC summary
    gc_pause_sum_ms = 0.0
    gc_longest_ms = 0.0
    for ev in gc_events:
        vals = ev.get("values", {})
        s_ms = parse_iso_duration_ms(vals.get("sumOfPauses"))
        l_ms = parse_iso_duration_ms(vals.get("longestPause"))
        gc_pause_sum_ms += s_ms
        if l_ms > gc_longest_ms:
            gc_longest_ms = l_ms

    phase_pause_sum_ms = sum(parse_iso_duration_ms(ev.get("values", {}).get("duration")) for ev in gc_pause_events)

    return {
        "execution_samples_total": total_exec,
        "region_scheduler_thread_samples": region_thread_samples,
        "hotcoco_verify_frame_samples": hotcoco_observer_samples,
        "hotcoco_verify_frame_pct": round((hotcoco_observer_samples * 100.0 / total_exec), 3) if total_exec else 0.0,
        "top_cpu_methods": top_cpu_list,
        "top_region_thread_methods": top_region_cpu_list,
        "allocation_samples_total": len(alloc_events),
        "allocation_sampled_mib_total": round(total_alloc_weight / (1024.0 * 1024.0), 3),
        "allocation_weight_semantics_note": "Sum of jdk.ObjectAllocationSample weight (OpenJDK thread-cumulative delta; pre-recording allocation can enter first sample weight).",
        "top_allocated_classes": top_alloc_list,
        "monitor_enter_events_total": len(mon_events),
        "monitor_enter_total_ms": round(total_mon_ms, 3),
        "top_contended_monitors": top_mon_list,
        "tracked_upstream_monitor_hotspots": tracked_hotspots,
        "thread_park_events_total": len(park_events),
        "thread_park_total_ms": round(total_park_ms, 3),
        "top_parked_classes": top_park_list,
        "tracked_upstream_park_hotspots": tracked_park_hotspots,
        "gc_events_count": len(gc_events),
        "gc_sum_of_pauses_ms": round(gc_pause_sum_ms, 3),
        "gc_longest_pause_ms": round(gc_longest_ms, 3),
        "gc_phase_pause_count": len(gc_pause_events),
        "gc_phase_pause_sum_ms": round(phase_pause_sum_ms, 3),
    }


def cmd_parse_session(args: argparse.Namespace) -> None:
    session_dir = pathlib.Path(args.session_dir)
    console_data = parse_console(session_dir / "console.log")
    rss_data = parse_rss_csv(session_dir / "rss-samples.csv")
    jfr_data = parse_jfr(session_dir / "steady-state.jfr")

    out = {
        "session_id": args.session_id,
        "variant": args.variant,
        "workload": args.workload,
        "order_index": args.order_index,
        "u_outer_sha256": args.u_outer_sha256,
        "u_inner_sha256": args.u_inner_sha256,
        "observer_jar_sha256": args.observer_sha256 or None,
        "executor_jar_sha256": args.executor_sha256 or None,
        "console": console_data,
        "process_memory_and_threads": rss_data,
        "jfr_steady_state": jfr_data,
    }
    out_path = pathlib.Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(f"Parsed session {args.session_id}: boot={console_data['boot_seconds']}s "
          f"mspt_mean={console_data['steady_state_mspt_mean']} "
          f"tps_mean={console_data['steady_state_lowest_tps_mean']} "
          f"jfr_exec={jfr_data['execution_samples_total']} "
          f"hotcoco_samples={jfr_data['hotcoco_verify_frame_samples']} "
          f"parks={jfr_data['thread_park_events_total']} "
          f"rss_peak_mib={rss_data['rss_mib_peak']}")


def mean_or_none(vals: list[float | None]) -> float | None:
    clean = [v for v in vals if v is not None]
    return round(statistics.mean(clean), 3) if clean else None


def summarize_group(sessions: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "session_ids": [s["session_id"] for s in sessions],
        "session_count": len(sessions),
        "boot_seconds_mean": mean_or_none([s["console"]["boot_seconds"] for s in sessions]),
        "steady_state_mspt_mean": mean_or_none([s["console"]["steady_state_mspt_mean"] for s in sessions]),
        "steady_state_mspt_max": max(
            (s["console"]["steady_state_mspt_max"] for s in sessions if s["console"]["steady_state_mspt_max"] is not None),
            default=None,
        ),
        "steady_state_lowest_tps_mean": mean_or_none([s["console"]["steady_state_lowest_tps_mean"] for s in sessions]),
        "steady_state_util_pct_mean": mean_or_none([s["console"]["steady_state_util_pct_mean"] for s in sessions]),
        "max_regions_observed": max(s["console"]["max_regions_observed"] for s in sessions),
        "rss_mib_peak_mean": mean_or_none([s["process_memory_and_threads"]["rss_mib_peak"] for s in sessions]),
        "threads_peak_max": max(
            (s["process_memory_and_threads"]["threads_peak"] for s in sessions if s["process_memory_and_threads"]["threads_peak"] is not None),
            default=None,
        ),
        "jfr_exec_samples_mean": mean_or_none([float(s["jfr_steady_state"]["execution_samples_total"]) for s in sessions]),
        "jfr_region_samples_mean": mean_or_none([float(s["jfr_steady_state"]["region_scheduler_thread_samples"]) for s in sessions]),
        "jfr_hotcoco_frame_samples_total": sum(s["jfr_steady_state"]["hotcoco_verify_frame_samples"] for s in sessions),
        "jfr_alloc_sampled_mib_mean": mean_or_none([s["jfr_steady_state"]["allocation_sampled_mib_total"] for s in sessions]),
        "jfr_monitor_enter_events_total": sum(s["jfr_steady_state"]["monitor_enter_events_total"] for s in sessions),
        "jfr_thread_park_events_total": sum(s["jfr_steady_state"]["thread_park_events_total"] for s in sessions),
        "jfr_gc_sum_of_pauses_ms_mean": mean_or_none([s["jfr_steady_state"]["gc_sum_of_pauses_ms"] for s in sessions]),
        "jfr_gc_longest_pause_ms_max": max(s["jfr_steady_state"]["gc_longest_pause_ms"] for s in sessions),
        "error_lines_total": sum(s["console"]["error_lines"] for s in sessions),
        "fatal_lines_total": sum(s["console"]["fatal_lines"] for s in sessions),
        "unloaded_position_warnings_total": sum(s["console"]["unloaded_position_warnings"] for s in sessions),
    }


def cmd_aggregate(args: argparse.Namespace) -> None:
    sessions = [json.loads(pathlib.Path(p).read_text(encoding="utf-8")) for p in args.session_jsons]
    sessions.sort(key=lambda s: s["order_index"])

    by_bucket: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    for s in sessions:
        key = f"{s['variant']}_{s['workload']}"
        by_bucket[key].append(s)

    required_buckets = ["U_idle", "T_idle", "U_load", "T_load"]
    missing = [b for b in required_buckets if not by_bucket.get(b)]
    if missing:
        raise RuntimeError(f"Missing required baseline buckets: {missing}")

    summaries = {b: summarize_group(by_bucket[b]) for b in required_buckets}

    def delta(t_val: float | None, u_val: float | None) -> float | None:
        if t_val is None or u_val is None:
            return None
        return round(t_val - u_val, 3)

    comparisons = {}
    for wl in ("idle", "load"):
        u = summaries[f"U_{wl}"]
        t = summaries[f"T_{wl}"]
        entry: dict[str, Any] = {
            "u_summary": u,
            "t_summary": t,
            "t_minus_u_boot_seconds": delta(t["boot_seconds_mean"], u["boot_seconds_mean"]),
            "t_minus_u_util_pct_mean": delta(t["steady_state_util_pct_mean"], u["steady_state_util_pct_mean"]),
            "t_minus_u_mspt_mean": delta(t["steady_state_mspt_mean"], u["steady_state_mspt_mean"]),
            "t_minus_u_lowest_tps_mean": delta(t["steady_state_lowest_tps_mean"], u["steady_state_lowest_tps_mean"]),
            "t_minus_u_rss_peak_mib": delta(t["rss_mib_peak_mean"], u["rss_mib_peak_mean"]),
            "t_minus_u_alloc_sampled_weight_mib": delta(t["jfr_alloc_sampled_mib_mean"], u["jfr_alloc_sampled_mib_mean"]),
            "t_minus_u_gc_pause_ms": delta(t["jfr_gc_sum_of_pauses_ms_mean"], u["jfr_gc_sum_of_pauses_ms_mean"]),
            "t_hotcoco_verify_frame_samples_total": t["jfr_hotcoco_frame_samples_total"],
            "u_hotcoco_verify_frame_samples_total": u["jfr_hotcoco_frame_samples_total"],
        }
        if wl == "load":
            u_polls = [s["console"]["steady_state_mspt_samples"] for s in by_bucket["U_load"]]
            t_polls = [s["console"]["steady_state_mspt_samples"] for s in by_bucket["T_load"]]
            if u_polls and t_polls and len(u_polls[0]) == len(t_polls[0]):
                n_polls = len(u_polls[0])
                u_trend = [round(statistics.mean(p[i] for p in u_polls), 3) for i in range(n_polls)]
                t_trend = [round(statistics.mean(p[i] for p in t_polls), 3) for i in range(n_polls)]
                d_trend = [round(t_trend[i] - u_trend[i], 3) for i in range(n_polls)]
                entry["short_window_per_poll_mspt_trend"] = {
                    "poll_offsets_seconds": [6, 12, 18][:n_polls],
                    "u_per_poll_mean_ms": u_trend,
                    "t_per_poll_mean_ms": t_trend,
                    "t_minus_u_per_poll_ms": d_trend,
                    "overlapping_15s_tps_window_note": (
                        "Folia /tps reports a 15-second rolling window polled at 6s/12s/18s after a 6s settle; "
                        "the downward MSPT curve reflects post-setup decay across overlapping windows with both "
                        "test plugins loaded (hotcoco.phase0b.config unset). Treat as short-window observation "
                        "delta rather than converged steady-state or active fixture overhead."
                    ),
                }
        comparisons[wl] = entry

    # Aggregate tracked upstream monitor & park hotspots across all sessions
    upstream_hotspots_total = {
        "PoiManager_villageDistanceTracker_530": {"events": 0, "total_ms": 0.0},
        "ThreadedRegionizer_291": {"events": 0, "total_ms": 0.0},
        "RegionFileStorage": {"events": 0, "total_ms": 0.0},
    }
    upstream_park_hotspots_total = {
        "ThreadedRegionizer_StampedLock_291": {"events": 0, "total_ms": 0.0},
    }
    for s in sessions:
        th = s["jfr_steady_state"]["tracked_upstream_monitor_hotspots"]
        for k in upstream_hotspots_total:
            upstream_hotspots_total[k]["events"] += th[k]["events"]
            upstream_hotspots_total[k]["total_ms"] = round(
                upstream_hotspots_total[k]["total_ms"] + th[k]["total_ms"], 3
            )
        tp = s["jfr_steady_state"]["tracked_upstream_park_hotspots"]
        for k in upstream_park_hotspots_total:
            upstream_park_hotspots_total[k]["events"] += tp[k]["events"]
            upstream_park_hotspots_total[k]["total_ms"] = round(
                upstream_park_hotspots_total[k]["total_ms"] + tp[k]["total_ms"], 3
            )

    u_outer_set = sorted({s["u_outer_sha256"] for s in sessions})
    u_inner_set = sorted({s["u_inner_sha256"] for s in sessions})

    report = {
        "schema_version": "hotcoco.phase0c.l6_local_baseline.v1",
        "run_id": args.run_id,
        "host_environment": {
            "vcpu_count": args.vcpu_count,
            "ram_gib": args.ram_gib,
            "jdk_version": args.jdk_version,
            "jvm_flags": args.jvm_flags,
            "folia_default_tick_threads_on_host": 1,
        },
        "capacity_disclaimer": (
            "Measured on a 2-vCPU / 7.8 GiB single-sandbox Linux VM where Folia's default "
            "TickRegions.getTickThreads() selects 1 tick thread. Reports short-window U vs T "
            "observation deltas (with both test plugins loaded and hotcoco.phase0b.config unset) "
            "and single-sandbox hotspots ONLY; MUST NOT be used as a substitute for 100/200/300-player "
            "multi-region capacity or 44-thread PoiManager/StampedLock contention claims."
        ),
        "measurement_methodology_notes": {
            "short_window_tps_overlap": (
                "Folia /tps computes a 15-second rolling window (0001-Region-Threading-Base.patch L6394-6403) "
                "polled every 6 seconds (t=6s, 12s, 18s after 6s settle), causing overlapping windows and "
                "downward post-setup decay; T sessions load both test plugins with hotcoco.phase0b.config unset."
            ),
            "jfr_allocation_sample_weight_caveat": (
                "OpenJDK 25u jdk.ObjectAllocationSample weight uses per-thread cumulative allocation delta "
                "(jfrObjectAllocationSample.cpp), so pre-recording allocations can enter the first sample weight. "
                "Recorded deltas reflect JFR sampled allocation weight only, NOT exact steady-state allocation growth."
            ),
            "monitor_vs_stampedlock_park_caveat": (
                "jdk.JavaMonitorEnter only captures synchronized monitors (e.g. PoiManager #530), whereas "
                "StampedLock (ThreadedRegionizer #291) parks via Unsafe.park (jdk.ThreadPark). Both events are "
                "parsed, and 0 JavaMonitorEnter events NEVER proves StampedLock contention is zero; furthermore, "
                "a 1-tick-thread 2-vCPU host cannot reproduce multi-thread contention."
            ),
        },
        "alternating_execution_order": [s["session_id"] for s in sessions],
        "session_count": len(sessions),
        "u_outer_sha256_unique": u_outer_set,
        "u_inner_sha256_unique": u_inner_set,
        "comparisons": comparisons,
        "tracked_upstream_monitor_hotspots_total": upstream_hotspots_total,
        "tracked_upstream_park_hotspots_total": upstream_park_hotspots_total,
        "sessions": sessions,
    }

    out_path = pathlib.Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"Aggregated {len(sessions)} sessions -> {out_path}")


def main() -> None:
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)

    ps = sub.add_parser("parse-session")
    ps.add_argument("--session-dir", required=True)
    ps.add_argument("--session-id", required=True)
    ps.add_argument("--variant", choices=["U", "T"], required=True)
    ps.add_argument("--workload", choices=["idle", "load"], required=True)
    ps.add_argument("--order-index", type=int, required=True)
    ps.add_argument("--u-outer-sha256", required=True)
    ps.add_argument("--u-inner-sha256", required=True)
    ps.add_argument("--observer-sha256", default="")
    ps.add_argument("--executor-sha256", default="")
    ps.add_argument("--out", required=True)
    ps.set_defaults(func=cmd_parse_session)

    pa = sub.add_parser("aggregate")
    pa.add_argument("--run-id", required=True)
    pa.add_argument("--vcpu-count", type=int, required=True)
    pa.add_argument("--ram-gib", type=float, required=True)
    pa.add_argument("--jdk-version", required=True)
    pa.add_argument("--jvm-flags", required=True)
    pa.add_argument("--out", required=True)
    pa.add_argument("session_jsons", nargs="+")
    pa.set_defaults(func=cmd_aggregate)

    args = p.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
