#!/usr/bin/env bash
# Reproducible Phase 0B end-to-end verification harness (U -> T minimal natural-run protocol).
# Strictly non-destructive: refuses to overwrite any existing non-empty sandbox root.
# Strictly binds SHA-256 of Vanilla 26.2, unmodified baseline U (outer+inner), and built observer/executor JARs.
set -euo pipefail

DEFAULT_VANILLA_SHA256="cdacdfb25898de5e4b4b0e5ddcc2722f77067e46605709c2d886c000ebb63ec5"
DEFAULT_U_OUTER_SHA256="0b9026c1dabf8da468c660b7b86901d57699b2772b0bb3ebc84e3ff79a39bdb7"
DEFAULT_U_INNER_SHA256="aa2bb6aedee2ee756f51eb91252cb97e3011b904188996d74051da8e795c2f5d"

# --- Explicit fail-closed assertion helpers (zero `! grep` under set -e) ---

assert_file_nonempty() {
  local file="$1"
  if [ ! -f "$file" ]; then
    echo "FAIL: required file is missing: $file" >&2
    return 1
  fi
  if [ ! -r "$file" ]; then
    echo "FAIL: required file is not readable: $file" >&2
    return 2
  fi
  if [ ! -s "$file" ]; then
    echo "FAIL: required file is empty: $file" >&2
    return 1
  fi
}

assert_grep_fixed() {
  local needle="$1"
  local file="$2"
  assert_file_nonempty "$file" || return $?
  local rc=0
  grep -Fq -- "$needle" "$file" || rc=$?
  if [ "$rc" -ne 0 ]; then
    if [ "$rc" -gt 1 ]; then
      echo "FAIL: grep tool/read error (rc=$rc) scanning $file" >&2
      return "$rc"
    fi
    echo "FAIL: expected literal string not found in $file: $needle" >&2
    return 1
  fi
}

assert_no_error_logs() {
  local file="$1"
  assert_file_nonempty "$file" || return $?
  local err_count=0 fatal_count=0 rc=0
  err_count="$(grep -c 'ERROR]:' "$file")" || rc=$?
  if [ "$rc" -gt 1 ]; then
    echo "FAIL: grep tool/read error (rc=$rc) scanning ERROR entries in $file" >&2
    return "$rc"
  fi
  rc=0
  fatal_count="$(grep -c 'FATAL]:' "$file")" || rc=$?
  if [ "$rc" -gt 1 ]; then
    echo "FAIL: grep tool/read error (rc=$rc) scanning FATAL entries in $file" >&2
    return "$rc"
  fi
  if [ "$err_count" -ne 0 ] || [ "$fatal_count" -ne 0 ]; then
    echo "FAIL: found ERROR/FATAL entries in $file (ERROR=$err_count, FATAL=$fatal_count)" >&2
    grep -nE '(ERROR|FATAL)\]:' "$file" >&2 || true
    return 1
  fi
}

verify_file_sha256() {
  local path="$1"
  local expected="$2"
  local label="$3"
  assert_file_nonempty "$path" || return $?
  local actual
  actual="$(sha256sum "$path" | awk '{print $1}')"
  if [ "$actual" != "$expected" ]; then
    echo "FAIL [$label]: SHA-256 mismatch for $path" >&2
    echo "  expected: $expected" >&2
    echo "  actual:   $actual" >&2
    return 1
  fi
  echo "$actual"
}

if [ "${HOTCOCO_PHASE0B_LIB_ONLY:-0}" = "1" ]; then
  return 0
fi

if [ "$#" -lt 6 ]; then
  echo "FAIL: full Phase 0B acceptance requires <upstream-paper-dir> (arg 6); standalone Paper 5d4f9bd0 cannot be omitted." >&2
  echo "Usage: $0 <vanilla-26.2-jar> <baseline-U-jar> <upstream-folia-dir> <fresh-sandbox-root> <port> <upstream-paper-dir> [folia-l2-receipt] [paper-l2-receipt]" >&2
  exit 1
fi

VANILLA_JAR="$(realpath "$1")"
BASE_U_JAR="$(realpath "$2")"
UPSTREAM_FOLIA="$(realpath "$3")"
SANDBOX="$(realpath -m "$4")"
PORT="${5:-25576}"
if [ -z "${6:-}" ] || [ ! -d "${6:-}" ]; then
  echo "FAIL: required <upstream-paper-dir> is missing or not a directory: '${6:-}'" >&2
  exit 1
fi
UPSTREAM_PAPER="$(realpath "$6")"
FOLIA_L2_RECEIPT=""
if [ "$#" -ge 7 ] && [ -n "${7:-}" ]; then
  FOLIA_L2_RECEIPT="$(realpath "$7")"
fi
PAPER_L2_RECEIPT=""
if [ "$#" -ge 8 ] && [ -n "${8:-}" ]; then
  PAPER_L2_RECEIPT="$(realpath "$8")"
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CORE_DIR="$(realpath "$SCRIPT_DIR/../..")"
JAVA_BIN="${JAVA_BIN:-$(command -v java)}"
JVM_FLAGS=("-Xms1024m" "-Xmx2048m" "-XX:+UseG1GC")

if [ -e "$SANDBOX" ] && [ -n "$(ls -A "$SANDBOX" 2>/dev/null)" ]; then
  echo "FAIL: sandbox root already exists and is non-empty: $SANDBOX" >&2
  echo "Please pass a fresh unique directory so prior evidence is preserved." >&2
  exit 1
fi

mkdir -p "$SANDBOX"/{build,vanilla,candidate-t,evidence-out}
EV="$SANDBOX/evidence-out"

# 1. Verify immutable input identities (Vanilla 26.2 + unmodified baseline U)
VANILLA_SHA="$(verify_file_sha256 "$VANILLA_JAR" "${EXPECTED_VANILLA_SHA256:-$DEFAULT_VANILLA_SHA256}" "vanilla-26.2")"
U_OUTER_SHA="$(verify_file_sha256 "$BASE_U_JAR" "${EXPECTED_U_OUTER_SHA256:-$DEFAULT_U_OUTER_SHA256}" "baseline-U-outer")"
echo "=== [init] Verified Vanilla 26.2 ($VANILLA_SHA) & Baseline U ($U_OUTER_SHA) ==="

# 2. Build Phase 0B Layer 1 + Observer + Executor & run L1 bytecode audit (R2: all-package allowlist + InvokeDynamic + annotations)
bash "$SCRIPT_DIR/build_phase0b_modules.sh" "$CORE_DIR" "$UPSTREAM_FOLIA" "$SANDBOX/build"
cp "$SANDBOX/build/l1-architecture-audit.json" "$EV/l1-architecture-audit.json"
cp "$SANDBOX/build/built-jars.sha256" "$EV/built-jars.sha256"

OBSERVER_JAR="$SANDBOX/build/jars/hotcoco-phase0b-observer.jar"
EXECUTOR_JAR="$SANDBOX/build/jars/hotcoco-phase0b-executor.jar"
SPI_JAR="$SANDBOX/build/jars/hotcoco-spi.jar"
ORACLE_JAR="$SANDBOX/build/jars/hotcoco-oracle.jar"
OBSERVER_SHA="$(sha256sum "$OBSERVER_JAR" | awk '{print $1}')"
EXECUTOR_SHA="$(sha256sum "$EXECUTOR_JAR" | awk '{print $1}')"

# 3. Run Layer 1 Oracle 32-case self-checks (R1 + R2: reference out-of-range, ACCEPT air/pos, neg output wire)
echo "=== [L4 Self-Checks] Running Layer 1 OracleSelfCheckMain ==="
"$JAVA_BIN" -cp "$SPI_JAR:$ORACLE_JAR" io.hotcoco.oracle.OracleSelfCheckMain \
  --out-json "$EV/l4-oracle-selfchecks.json" >/dev/null

# 4. Run Official Vanilla 26.2 GameTest Controls (or reuse verified unchanged R1 Vanilla artifacts if REUSE_VANILLA_DIR is set)
PACKS_DIR="$SANDBOX/vanilla/packs"
PACK_BASE="$PACKS_DIR/hotcoco-phase0b/data/hotcoco"
python3 "$SCRIPT_DIR/generate_vanilla_datapack.py" --packs-root "$PACKS_DIR"

if [ -n "${REUSE_VANILLA_EVIDENCE_DIR:-}" ]; then
  echo "=== [Vanilla 26.2] Re-judging unchanged Vanilla 26.2 raw XML/logs from $REUSE_VANILLA_EVIDENCE_DIR ==="
  for label in signal verify400 broken no_input; do
    cp "$REUSE_VANILLA_EVIDENCE_DIR/vanilla-${label}.xml" "$EV/vanilla-${label}.xml"
    cp "$REUSE_VANILLA_EVIDENCE_DIR/vanilla-${label}.log" "$EV/vanilla-${label}.log"
  done
  cp "$REUSE_VANILLA_EVIDENCE_DIR/vanilla-verify-no-tests.log" "$EV/vanilla-verify-no-tests.log"
else
  echo "=== [Vanilla 26.2] Unpacking Vanilla server & running GameTestServer ==="
  VANILLA_WORK="$SANDBOX/vanilla/work"
  mkdir -p "$VANILLA_WORK"
  (cd "$VANILLA_WORK" && "$JAVA_BIN" -DbundlerMainClass=net.minecraft.gametest.Main -jar "$VANILLA_JAR" --help >/dev/null 2>&1 || true)
  VANILLA_INNER_JAR="$VANILLA_WORK/versions/26.2/server-26.2.jar"
  verify_file_sha256 "$VANILLA_INNER_JAR" "183c0499c5f855570ee487dd38e141a53f0121f83a0b07a3bac2d8b6698823e8" "vanilla-26.2-inner" >/dev/null
  VANILLA_CP="$VANILLA_INNER_JAR:$(find "$VANILLA_WORK/libraries" -name '*.jar' | sort | tr '\n' ':')"

  run_vanilla_gametest() {
    local label="$1"
    local expected_rc="$2"
    shift 2
    local udir="$SANDBOX/vanilla/universe-$label"
    local xml="$EV/vanilla-${label}.xml"
    local log="$EV/vanilla-${label}.log"
    rm -rf "$udir" "$xml"
    echo "=== [Vanilla:$label] Running GameTestServer ==="
    local rc=0
    (
      cd "$VANILLA_WORK"
      timeout 180 "$JAVA_BIN" -Xmx1536m -cp "$VANILLA_CP" net.minecraft.gametest.Main \
        --universe "$udir" --packs "$PACKS_DIR" --report "$xml" "$@"
    ) >"$log" 2>&1 || rc=$?
    if [ "$rc" -ne "$expected_rc" ]; then
      echo "FAIL [Vanilla:$label]: expected exit code $expected_rc, got $rc" >&2
      tail -n 40 "$log" >&2 || true
      exit 1
    fi
    echo "=== [Vanilla:$label] Exited with expected code $rc ==="
  }

  run_vanilla_gametest "signal" 0 --tests "hotcoco:repeater_signal"
  run_vanilla_gametest "verify400" 0 --verify=true --tests "hotcoco:repeater_signal"
  run_vanilla_gametest "broken" 1 --tests "hotcoco:repeater_broken"
  run_vanilla_gametest "no_input" 1 --tests "hotcoco:repeater_no_input"

  MISS_RC=0
  (cd "$VANILLA_WORK" && "$JAVA_BIN" -Xmx512m -cp "$VANILLA_CP" net.minecraft.gametest.Main --universe "$SANDBOX/vanilla/universe-notests" --verify=true) >"$EV/vanilla-verify-no-tests.log" 2>&1 || MISS_RC=$?
  if [ "$MISS_RC" -eq 0 ]; then
    echo "FAIL [Vanilla:verify-no-tests]: expected non-zero exit when --verify=true lacks --tests" >&2
    exit 1
  fi
  echo "=== [Vanilla:verify-no-tests] Properly rejected missing --tests with rc=$MISS_RC ==="
fi

# 4a-4d. Strictly judge ALL 4 Vanilla outputs with Phase 0B-R2 exact test-ID, fixture-kind, structure-ID, START<->LOG geometric pairing, timeout & failure-reason locks
python3 "$SCRIPT_DIR/judge_phase0b_run.py" vanilla \
  --xml "$EV/vanilla-signal.xml" \
  --log "$EV/vanilla-signal.log" \
  --structure-nbt "$PACK_BASE/structure/repeater_signal.nbt" \
  --test-instance-json "$PACK_BASE/test_instance/repeater_signal.json" \
  --expected-tests 1 --expected-failures 0 --expected-verdict "PASS" \
  --expected-test-id "hotcoco:repeater_signal" --expected-test-substr "repeater_signal" \
  --expected-fixture-kind "signal" --expected-structure-id "hotcoco:repeater_signal" \
  --expected-min-start-logs 1 \
  | tee "$EV/vanilla-signal-judge.json"

python3 "$SCRIPT_DIR/judge_phase0b_run.py" vanilla \
  --xml "$EV/vanilla-verify400.xml" \
  --log "$EV/vanilla-verify400.log" \
  --structure-nbt "$PACK_BASE/structure/repeater_signal.nbt" \
  --test-instance-json "$PACK_BASE/test_instance/repeater_signal.json" \
  --expected-tests 400 --expected-failures 0 --expected-verdict "PASS" \
  --expected-test-id "hotcoco:repeater_signal" --expected-test-substr "repeater_signal" \
  --expected-fixture-kind "signal" --expected-structure-id "hotcoco:repeater_signal" \
  --expected-min-start-logs 400 \
  | tee "$EV/vanilla-verify400-judge.json"

python3 "$SCRIPT_DIR/judge_phase0b_run.py" vanilla \
  --xml "$EV/vanilla-broken.xml" \
  --log "$EV/vanilla-broken.log" \
  --structure-nbt "$PACK_BASE/structure/repeater_broken.nbt" \
  --test-instance-json "$PACK_BASE/test_instance/repeater_broken.json" \
  --expected-tests 1 --expected-failures 1 --expected-verdict "FAIL_BROKEN_CIRCUIT_REJECTED" \
  --expected-test-id "hotcoco:repeater_broken" --expected-test-substr "repeater_broken" \
  --expected-fixture-kind "broken" --expected-structure-id "hotcoco:repeater_broken" \
  --expected-min-start-logs 1 --require-timeout-window \
  | tee "$EV/vanilla-broken-judge.json"

python3 "$SCRIPT_DIR/judge_phase0b_run.py" vanilla \
  --xml "$EV/vanilla-no_input.xml" \
  --log "$EV/vanilla-no_input.log" \
  --structure-nbt "$PACK_BASE/structure/repeater_no_input.nbt" \
  --test-instance-json "$PACK_BASE/test_instance/repeater_no_input.json" \
  --expected-tests 1 --expected-failures 1 --expected-verdict "INFRASTRUCTURE_FAILURE" \
  --expected-test-id "hotcoco:repeater_no_input" --expected-test-substr "repeater_no_input" \
  --expected-fixture-kind "no_input" --expected-structure-id "hotcoco:repeater_no_input" \
  --expected-min-start-logs 1 --require-timeout-window \
  --expected-failure-substr "Structure missing input redstone_wire at (1,1,0)" \
  | tee "$EV/vanilla-no_input-judge.json"

# 5. Run Candidate T (Unmodified U + Separated Read-Only Observer + Executor) across 4 isolated sessions
run_candidate_t_session() {
  local label="$1"
  local case_id="$2"
  local scenario="$3"
  local expected_verdict="$4"
  local expected_redstone_delay="$5"
  local expected_logical_delay="$6"
  local audit_cmds="$7"
  local require_guards="$8"
  local expected_failure_substr="${9:-}"

  # Re-verify outer U + observer + executor hashes right before EVERY launch
  verify_file_sha256 "$BASE_U_JAR" "$U_OUTER_SHA" "${label}-U-outer" >/dev/null
  verify_file_sha256 "$OBSERVER_JAR" "$OBSERVER_SHA" "${label}-observer" >/dev/null
  verify_file_sha256 "$EXECUTOR_JAR" "$EXECUTOR_SHA" "${label}-executor" >/dev/null

  local sdir="$SANDBOX/candidate-t/$label"
  local outdir="$EV/candidate-t-$label"
  mkdir -p "$sdir/plugins" "$outdir"
  cp "$OBSERVER_JAR" "$sdir/plugins/hotcoco-phase0b-observer.jar"
  cp "$EXECUTOR_JAR" "$sdir/plugins/hotcoco-phase0b-executor.jar"

  cat > "$sdir/eula.txt" <<'EOF'
eula=true
EOF
  cat > "$sdir/server.properties" <<EOF
server-ip=127.0.0.1
server-port=$PORT
online-mode=false
level-type=minecraft\:flat
generator-settings={"biome":"minecraft:plains","layers":[{"block":"minecraft:bedrock","height":1},{"block":"minecraft:dirt","height":2},{"block":"minecraft:grass_block","height":1}]}
level-seed=26200002
spawn-protection=0
allow-flight=true
max-players=2
view-distance=6
simulation-distance=6
motd=HotcocoServerCore Phase 0B-R2 Candidate T ($label)
enable-rcon=false
enable-query=false
EOF

  local run_id="phase0b-r2-${label}-$(date -u +%Y%m%dT%H%M%SZ)"
  cat > "$sdir/phase0b-run.properties" <<EOF
run_id=$run_id
case_id=$case_id
case_generation=1
scenario=$scenario
min_logical_ticks=16
output_dir=$outdir
audit_disabled_commands=$audit_cmds
EOF

  local log="$outdir/console.log"
  echo "=== [Candidate-T:$label] Booting U ($U_OUTER_SHA) + Observer + Executor (run_id=$run_id) ==="
  local rc=0
  (
    cd "$sdir"
    timeout 180 "$JAVA_BIN" "${JVM_FLAGS[@]}" \
      "-Dhotcoco.phase0b.config=$sdir/phase0b-run.properties" \
      -jar "$BASE_U_JAR" --nogui </dev/null
  ) >"$log" 2>&1 || rc=$?
  if [ "$rc" -ne 0 ]; then
    echo "FAIL [Candidate-T:$label]: server exited with code $rc" >&2
    tail -n 60 "$log" >&2 || true
    exit 1
  fi

  # Verify inner extracted folia-26.2.jar matches exact unmodified baseline U
  verify_file_sha256 "$sdir/versions/26.2/folia-26.2.jar" "${EXPECTED_U_INNER_SHA256:-$DEFAULT_U_INNER_SHA256}" "${label}-U-inner" >/dev/null

  # Strictly verify zero ERROR/FATAL and exact Folia version + 2 test plugins loaded
  assert_no_error_logs "$log"
  assert_grep_fixed "Loading Folia 26.2-DEV-HEAD@acf6733" "$log"
  assert_grep_fixed "Initialized 2 plugins" "$log"
  assert_grep_fixed "[Phase0B-Observer] Enabled read-only observer" "$log"
  assert_grep_fixed "[Phase0B-Executor] Enabled separate fixture executor" "$log"

  local extra_flags=()
  if [ "$expected_redstone_delay" != "-1" ]; then
    extra_flags+=(--expected-redstone-delay-ticks "$expected_redstone_delay")
  fi
  if [ "$expected_logical_delay" != "-1" ]; then
    extra_flags+=(--expected-logical-delay-ticks "$expected_logical_delay")
  fi
  if [ "$require_guards" = "true" ]; then
    extra_flags+=(--require-guard-proofs)
  fi
  if [ -n "$expected_failure_substr" ]; then
    extra_flags+=(--expected-failure-substr "$expected_failure_substr")
  fi

  python3 "$SCRIPT_DIR/judge_phase0b_run.py" candidate-t \
    --report "$outdir/observer-report.json" \
    --trace "$outdir/observer-trace.jsonl" \
    --receipt "$outdir/executor-receipt.json" \
    --expected-run-id "$run_id" \
    --expected-case-id "$case_id" \
    --expected-verdict "$expected_verdict" \
    "${extra_flags[@]}" | tee "$outdir/judge-decision.json"
  echo "=== [Candidate-T:$label] VERIFIED: $expected_verdict ==="
}

# 5a. Candidate T Positive Control (repeater intact, redstone +2, logical +1, 16 consecutive ACCEPT ticks)
run_candidate_t_session "positive" "repeater_signal" "POSITIVE_REPEATER" "PASS" "2" "1" "true" "true" ""

# 5b. Candidate T Negative Control (repeater removed -> air, input proven + 16 consecutive ACCEPT ticks -> FAIL_BROKEN_CIRCUIT_REJECTED)
run_candidate_t_session "negative" "repeater_broken" "NEGATIVE_BROKEN" "FAIL_BROKEN_CIRCUIT_REJECTED" "-1" "-1" "false" "true" ""

# 5c. Candidate T Live Infrastructure Failure Control #1 (un-ticketed faraway chunk -> isPositionTickingWithEntitiesLoaded=false)
run_candidate_t_session "infra-unready" "unready_chunk_control" "INFRA_UNREADY_CHUNK" "INFRASTRUCTURE_FAILURE" "-1" "-1" "false" "false" "isPositionTickingWithEntitiesLoaded=false"

# 5d. Candidate T Live Infrastructure Failure Control #2 (observed ACCEPT target removed mid-window at T0+2 -> immediate abort!)
run_candidate_t_session "infra-missing-accept" "missing_accept_control" "INFRA_MISSING_ACCEPT" "INFRASTRUCTURE_FAILURE" "-1" "-1" "false" "false" "Observed ACCEPT TestBlockEntity missing or wrong mode"

# 6. Collect Provenance-Bound L2 JUnit Inventory + Full Per-Suite XML Manifest + Live Disabled-Commands Audit (BOTH Folia & standalone Paper REQUIRED)
echo "=== [L2 Inventory] Collecting provenance-bound Folia + Paper JUnit counts & XML manifest ==="
if [ -z "$FOLIA_L2_RECEIPT" ]; then
  FOLIA_L2_RECEIPT="$EV/folia-l2-receipt.json"
  bash "$SCRIPT_DIR/run_l2_gradle_suite.sh" "upstream-folia" "$UPSTREAM_FOLIA" "$FOLIA_L2_RECEIPT"
fi
if [ -z "$PAPER_L2_RECEIPT" ]; then
  PAPER_L2_RECEIPT="$EV/paper-l2-receipt.json"
  bash "$SCRIPT_DIR/run_l2_gradle_suite.sh" "upstream-paper" "$UPSTREAM_PAPER" "$PAPER_L2_RECEIPT"
fi
python3 "$SCRIPT_DIR/collect_l2_inventory.py" \
  --upstream-folia "$UPSTREAM_FOLIA" \
  --folia-test-receipt "$FOLIA_L2_RECEIPT" \
  --upstream-paper "$UPSTREAM_PAPER" \
  --paper-test-receipt "$PAPER_L2_RECEIPT" \
  --disabled-commands-json "$EV/candidate-t-positive/disabled-commands-audit.json" \
  --out-json "$EV/l2-test-inventory.json" \
  --out-xml-manifest-json "$EV/l2-xml-manifests.json" >/dev/null

echo "=== PHASE 0B-R2 FULL DUAL-END VERIFICATION PASSED ==="
