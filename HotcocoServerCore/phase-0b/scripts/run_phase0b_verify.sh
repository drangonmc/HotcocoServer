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

if [ "$#" -lt 4 ]; then
  echo "Usage: $0 <vanilla-26.2-jar> <baseline-U-jar> <upstream-folia-dir> <fresh-sandbox-root> [port] [upstream-paper-dir]" >&2
  exit 1
fi

VANILLA_JAR="$(realpath "$1")"
BASE_U_JAR="$(realpath "$2")"
UPSTREAM_FOLIA="$(realpath "$3")"
SANDBOX="$(realpath -m "$4")"
PORT="${5:-25576}"
UPSTREAM_PAPER=""
if [ "$#" -ge 6 ] && [ -n "${6:-}" ]; then
  UPSTREAM_PAPER="$(realpath "$6")"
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

# 2. Build Phase 0B Layer 1 + Observer + Executor & run L1 bytecode audit (strict allowlist + full descriptors)
bash "$SCRIPT_DIR/build_phase0b_modules.sh" "$CORE_DIR" "$UPSTREAM_FOLIA" "$SANDBOX/build"
cp "$SANDBOX/build/l1-architecture-audit.json" "$EV/l1-architecture-audit.json"
cp "$SANDBOX/build/built-jars.sha256" "$EV/built-jars.sha256"

OBSERVER_JAR="$SANDBOX/build/jars/hotcoco-phase0b-observer.jar"
EXECUTOR_JAR="$SANDBOX/build/jars/hotcoco-phase0b-executor.jar"
SPI_JAR="$SANDBOX/build/jars/hotcoco-spi.jar"
ORACLE_JAR="$SANDBOX/build/jars/hotcoco-oracle.jar"
OBSERVER_SHA="$(sha256sum "$OBSERVER_JAR" | awk '{print $1}')"
EXECUTOR_SHA="$(sha256sum "$EXECUTOR_JAR" | awk '{print $1}')"

# 3. Run Layer 1 Oracle 28-case self-checks (including R1 subTickOrder, BigInteger, NIST df=1 t=12.7062)
echo "=== [L4 Self-Checks] Running Layer 1 OracleSelfCheckMain ==="
"$JAVA_BIN" -cp "$SPI_JAR:$ORACLE_JAR" io.hotcoco.oracle.OracleSelfCheckMain \
  --out-json "$EV/l4-oracle-selfchecks.json" >/dev/null

# 4. Run Official Vanilla 26.2 GameTest Controls (positive, verify400, broken, AND live no_input infra failure!)
echo "=== [Vanilla 26.2] Preparing GameTest datapack (with LOG input-wire proof) & unpacking Vanilla server ==="
PACKS_DIR="$SANDBOX/vanilla/packs"
PACK_BASE="$PACKS_DIR/hotcoco-phase0b/data/hotcoco"
python3 "$SCRIPT_DIR/generate_vanilla_datapack.py" --packs-root "$PACKS_DIR"

VANILLA_WORK="$SANDBOX/vanilla/work"
mkdir -p "$VANILLA_WORK"
# Unpack Vanilla bundler strictly inside sandbox (never in repo!)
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

# 4a. Vanilla positive single run (1/1 PASS, rc=0, >=1 LOG input-wire proof)
run_vanilla_gametest "signal" 0 --tests "hotcoco:repeater_signal"
python3 "$SCRIPT_DIR/judge_phase0b_run.py" vanilla \
  --xml "$EV/vanilla-signal.xml" \
  --log "$EV/vanilla-signal.log" \
  --structure-nbt "$PACK_BASE/structure/repeater_signal.nbt" \
  --test-instance-json "$PACK_BASE/test_instance/repeater_signal.json" \
  --expected-tests 1 --expected-failures 0 --expected-verdict "PASS" --expected-test-substr "repeater_signal" \
  | tee "$EV/vanilla-signal-judge.json"

# 4b. Vanilla positive 400x rotation verify run (400/400 PASS, rc=0, >=400 LOG input-wire proofs)
run_vanilla_gametest "verify400" 0 --verify=true --tests "hotcoco:repeater_signal"
python3 "$SCRIPT_DIR/judge_phase0b_run.py" vanilla \
  --xml "$EV/vanilla-verify400.xml" \
  --log "$EV/vanilla-verify400.log" \
  --structure-nbt "$PACK_BASE/structure/repeater_signal.nbt" \
  --test-instance-json "$PACK_BASE/test_instance/repeater_signal.json" \
  --expected-tests 400 --expected-failures 0 --expected-verdict "PASS" --expected-test-substr "repeater_signal" \
  | tee "$EV/vanilla-verify400-judge.json"

# 4c. Vanilla negative control: repeater removed, input wire INTACT (1/1 FAIL, rc=1, >=1 LOG proof -> FAIL_BROKEN_CIRCUIT_REJECTED)
run_vanilla_gametest "broken" 1 --tests "hotcoco:repeater_broken"
python3 "$SCRIPT_DIR/judge_phase0b_run.py" vanilla \
  --xml "$EV/vanilla-broken.xml" \
  --log "$EV/vanilla-broken.log" \
  --structure-nbt "$PACK_BASE/structure/repeater_broken.nbt" \
  --test-instance-json "$PACK_BASE/test_instance/repeater_broken.json" \
  --expected-tests 1 --expected-failures 1 --expected-verdict "FAIL_BROKEN_CIRCUIT_REJECTED" --expected-test-substr "repeater_broken" \
  | tee "$EV/vanilla-broken-judge.json"

# 4d. Vanilla live B1 adversarial control: repeater AND input wire removed (0 LOG proofs -> INFRASTRUCTURE_FAILURE, NEVER FAIL_BROKEN_CIRCUIT_REJECTED!)
run_vanilla_gametest "no_input" 1 --tests "hotcoco:repeater_no_input"
python3 "$SCRIPT_DIR/judge_phase0b_run.py" vanilla \
  --xml "$EV/vanilla-no_input.xml" \
  --log "$EV/vanilla-no_input.log" \
  --structure-nbt "$PACK_BASE/structure/repeater_no_input.nbt" \
  --test-instance-json "$PACK_BASE/test_instance/repeater_no_input.json" \
  --expected-tests 1 --expected-failures 1 --expected-verdict "INFRASTRUCTURE_FAILURE" --expected-test-substr "repeater_no_input" \
  | tee "$EV/vanilla-no_input-judge.json"

# 4e. Vanilla guard: --verify=true WITHOUT --tests must fail non-zero
MISS_RC=0
(cd "$VANILLA_WORK" && "$JAVA_BIN" -Xmx512m -cp "$VANILLA_CP" net.minecraft.gametest.Main --universe "$SANDBOX/vanilla/universe-notests" --verify=true) >"$EV/vanilla-verify-no-tests.log" 2>&1 || MISS_RC=$?
if [ "$MISS_RC" -eq 0 ]; then
  echo "FAIL [Vanilla:verify-no-tests]: expected non-zero exit when --verify=true lacks --tests" >&2
  exit 1
fi
echo "=== [Vanilla:verify-no-tests] Properly rejected missing --tests with rc=$MISS_RC ==="

# 5. Run Candidate T (Unmodified U + Separated Read-Only Observer + Executor) across 3 isolated sessions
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
motd=HotcocoServerCore Phase 0B-R1 Candidate T ($label)
enable-rcon=false
enable-query=false
EOF

  local run_id="phase0b-r1-${label}-$(date -u +%Y%m%dT%H%M%SZ)"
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
  echo "=== [Candidate-T:$label] Booting U ($U_OUTER_SHA) + Observer + Executor ==="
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
    --expected-verdict "$expected_verdict" \
    "${extra_flags[@]}" | tee "$outdir/judge-decision.json"
  echo "=== [Candidate-T:$label] VERIFIED: $expected_verdict ==="
}

# 5a. Candidate T Positive Control (repeater intact, expected redstone delay=2, logical delay=1, full 16 consecutive ticks)
run_candidate_t_session "positive" "repeater_signal" "POSITIVE_REPEATER" "PASS" "2" "1" "true" "true" ""

# 5b. Candidate T Negative Control (repeater removed -> air, input proven + full 16 consecutive ticks -> FAIL_BROKEN_CIRCUIT_REJECTED)
run_candidate_t_session "negative" "repeater_broken" "NEGATIVE_BROKEN" "FAIL_BROKEN_CIRCUIT_REJECTED" "-1" "-1" "false" "true" ""

# 5c. Candidate T Live Infrastructure Failure Control (un-ticketed faraway chunk -> exact isPositionTickingWithEntitiesLoaded=false!)
run_candidate_t_session "infra-unready" "unready_chunk_control" "INFRA_UNREADY_CHUNK" "INFRASTRUCTURE_FAILURE" "-1" "-1" "false" "false" "isPositionTickingWithEntitiesLoaded=false"

# 6. Collect L2 JUnit XML Inventory (Folia + optional standalone Paper 5d4f9bd0) + Live Disabled-Commands Audit
echo "=== [L2 Inventory] Collecting fail-closed JUnit counts & live disabled-commands audit ==="
L2_ARGS=(
  --upstream-folia "$UPSTREAM_FOLIA"
  --disabled-commands-json "$EV/candidate-t-positive/disabled-commands-audit.json"
  --out-json "$EV/l2-test-inventory.json"
)
if [ -n "$UPSTREAM_PAPER" ]; then
  L2_ARGS+=(--upstream-paper "$UPSTREAM_PAPER")
fi
python3 "$SCRIPT_DIR/collect_l2_inventory.py" "${L2_ARGS[@]}" >/dev/null

echo "=== PHASE 0B-R1 FULL DUAL-END VERIFICATION PASSED ==="
