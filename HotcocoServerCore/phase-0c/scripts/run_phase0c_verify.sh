#!/usr/bin/env bash
set -euo pipefail

# Phase 0C End-to-End Verification Orchestrator.
# Builds l5-concurrency & l6-bench into a fresh unique sandbox outside Git, runs:
#   1. L5 9-scenario paired concurrency suite
#   2. L6 OpenJDK JMH 1.37 5-group benchmark (-prof gc) + C2 -XX:+PrintInlining + AllocationProbe25 + pre-0D offsetTicks probe
#   3. Local alternating U vs T idle & fixed-load short-window baseline with JFR (incl. ThreadPark) (or reuses --reuse-local-baseline JSON if supplied)
#   4. Programmatic 26.3 & open-issues applicability audit against clean acf6733 & 5d4f9bd0 using frozen upstream metadata snapshot
#   5. Fail-closed verify_phase0c_artifacts.py all + 73-case strict test_phase0c_controls.py (with live 9x L5 sabotage & grep/verifier rc=127 guards)

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../../.." && pwd)"

RUN_ID="${PHASE0C_RUN_ID:-phase0c-full-$(date -u +%Y%m%dT%H%M%SZ)}"
SANDBOX="${PHASE0C_SANDBOX:-/home/antigravity/hotcoco-phase0c-sandbox/runs/$RUN_ID}"
REUSE_LOCAL_BASELINE=""

while [ $# -gt 0 ]; do
  case "$1" in
    --run-id) RUN_ID="$2"; SANDBOX="/home/antigravity/hotcoco-phase0c-sandbox/runs/$RUN_ID"; shift 2 ;;
    --sandbox) SANDBOX="$2"; shift 2 ;;
    --reuse-local-baseline) REUSE_LOCAL_BASELINE="$2"; shift 2 ;;
    *) echo "Unknown arg: $1" >&2; exit 2 ;;
  esac
done

if [ -e "$SANDBOX" ]; then
  echo "FAIL: refusing to overwrite existing sandbox: $SANDBOX" >&2
  exit 1
fi

BUILD_DIR="$SANDBOX/build"
EV_DIR="$SANDBOX/evidence"
WORK_DIR="$SANDBOX/work"
mkdir -p "$BUILD_DIR" "$EV_DIR" "$WORK_DIR"

echo "=== [Phase 0C 1/6] Building L5 & L6 verification modules ==="
"$SCRIPT_DIR/build_phase0c_modules.sh" "$BUILD_DIR"

echo "=== [Phase 0C 2/6] Running L5 9-scenario paired concurrency suite ==="
java -cp "$BUILD_DIR/jars/hotcoco-l5-concurrency.jar" \
  io.hotcoco.verify.l5.Phase0CL5ConcurrencySuite \
  --out "$EV_DIR/l5-concurrency-results.json" > /dev/null

echo "=== [Phase 0C 3/6] Running L6 JMH 1.37 5-group, AllocationProbe25, and pre-0D offsetTicks probe ==="
python3 "$SCRIPT_DIR/run_l6_microbenchmarks.py" \
  --l6-jar "$BUILD_DIR/jars/hotcoco-l6-bench.jar" \
  --work-dir "$WORK_DIR/l6" \
  --out-dir "$EV_DIR"

echo "=== [Phase 0C 4/6] Local U vs T paired idle/load/JFR baseline ==="
if [ -n "$REUSE_LOCAL_BASELINE" ]; then
  echo "  Copying verified local baseline from $REUSE_LOCAL_BASELINE"
  cp "$REUSE_LOCAL_BASELINE" "$EV_DIR/l6-local-u-vs-t-baseline.json"
else
  PHASE0C_RUN_ID="${RUN_ID}-local" \
  PHASE0C_SANDBOX="$SANDBOX/local-baseline" \
  PHASE0C_BASELINE_OUT="$EV_DIR/l6-local-u-vs-t-baseline.json" \
    "$SCRIPT_DIR/run_phase0c_local_baseline.sh"
fi

echo "=== [Phase 0C 5/6] Copying frozen upstream metadata snapshot and generating 26.3 & open-issues audit ledger ==="
cp "$REPO_ROOT/HotcocoServerCore/phase-0c/evidence/folia-upstream-metadata-snapshot.json" "$EV_DIR/folia-upstream-metadata-snapshot.json"
python3 "$SCRIPT_DIR/audit_26_2_applicability.py" \
  --live-github-json "$EV_DIR/folia-upstream-metadata-snapshot.json" \
  --offset-ticks-probe-json "$EV_DIR/offset-ticks-baseline-probe.json" \
  --out "$EV_DIR/26.3-and-open-issues-audit.json"

echo "=== [Phase 0C 6/6] Running fail-closed verifier and 73-case controls suite ==="
python3 "$SCRIPT_DIR/verify_phase0c_artifacts.py" all --evidence-dir "$EV_DIR"
python3 "$SCRIPT_DIR/test_phase0c_controls.py" \
  --evidence-dir "$EV_DIR" \
  --l5-jar "$BUILD_DIR/jars/hotcoco-l5-concurrency.jar" \
  --out "$EV_DIR/controls-verification.json"

echo "=== Phase 0C Full Verification PASSED! Evidence in: $EV_DIR ==="
