#!/usr/bin/env bash
set -euo pipefail

# Phase 0C L6 Local Paired Baseline Runner (U vs T: idle & fixed deterministic load).
# Runs 8 alternating sessions (U_idle_1, T_idle_1, T_idle_2, U_idle_2,
# U_load_1, T_load_1, T_load_2, U_load_2) inside a fresh unique sandbox directory,
# captures pure steady-state JFR via `jcmd JFR.start/dump`, Folia `/tps` reports,
# and `/proc/<pid>/status` RSS/thread samples, and verifies exact U/T SHA-256 & 0 ERROR/FATAL.

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../../.." && pwd)"

RUN_ID="${PHASE0C_RUN_ID:-phase0c-local-$(date -u +%Y%m%dT%H%M%SZ)}"
SANDBOX="${PHASE0C_SANDBOX:-/home/antigravity/hotcoco-phase0c-sandbox/runs/$RUN_ID/local-baseline}"
BASE_U_JAR="${BASE_U_JAR:-/home/antigravity/hotcoco-phase0a-sandbox/upstream-folia/folia-server/build/libs/folia-paperclip-26.2.local-SNAPSHOT.jar}"
OBSERVER_JAR="${PHASE0B_OBSERVER_JAR:-/home/antigravity/hotcoco-phase0b-sandbox/runs/phase0b-r2-20261213T0432Z/build/jars/hotcoco-phase0b-observer.jar}"
EXECUTOR_JAR="${PHASE0B_EXECUTOR_JAR:-/home/antigravity/hotcoco-phase0b-sandbox/runs/phase0b-r2-20261213T0432Z/build/jars/hotcoco-phase0b-executor.jar}"

EXPECTED_U_OUTER_SHA="${EXPECTED_U_OUTER_SHA:-0b9026c1dabf8da468c660b7b86901d57699b2772b0bb3ebc84e3ff79a39bdb7}"
EXPECTED_U_INNER_SHA="${EXPECTED_U_INNER_SHA:-aa2bb6aedee2ee756f51eb91252cb97e3011b904188996d74051da8e795c2f5d}"

JAVA_BIN="${JAVA_BIN:-java}"
JCMD_BIN="${JCMD_BIN:-jcmd}"
JVM_FLAGS_STR="-Xms1024m -Xmx1024m -XX:+UseG1GC"
SETTLE_SECONDS="${PHASE0C_SETTLE_SECONDS:-6}"
MEASURE_SECONDS="${PHASE0C_MEASURE_SECONDS:-18}"

# Fail-closed helpers (never use `! grep` under `set -e`!)
verify_file_sha256() {
  local path="$1"
  local expected="$2"
  local label="$3"
  if [ ! -r "$path" ]; then
    echo "FAIL: unreadable file for $label: $path" >&2
    return 1
  fi
  local actual
  actual="$(sha256sum "$path" | awk '{print $1}')"
  if [ "$actual" != "$expected" ]; then
    echo "FAIL: SHA-256 mismatch for $label: expected $expected got $actual" >&2
    return 1
  fi
  echo "$actual"
}

assert_no_error_logs() {
  local log="$1"
  if [ ! -r "$log" ]; then
    echo "FAIL: console log missing or unreadable: $log" >&2
    return 2
  fi
  local rc=0
  grep -qE 'ERROR\]:|FATAL\]:' "$log" || rc=$?
  if [ "$rc" -eq 0 ]; then
    echo "FAIL: ERROR or FATAL found in $log" >&2
    grep -nE 'ERROR\]:|FATAL\]:' "$log" | head -n 10 >&2 || true
    return 1
  elif [ "$rc" -ne 1 ]; then
    echo "FAIL: grep tool/read failure (rc=$rc) inspecting $log" >&2
    return 2
  fi
  return 0
}

assert_grep_fixed() {
  local needle="$1"
  local log="$2"
  if [ ! -r "$log" ]; then
    echo "FAIL: log unreadable for fixed match: $log" >&2
    return 2
  fi
  local rc=0
  grep -qF "$needle" "$log" || rc=$?
  if [ "$rc" -ne 0 ]; then
    echo "FAIL: expected substring '$needle' missing in $log (grep rc=$rc)" >&2
    return 1
  fi
  return 0
}

if [ -e "$SANDBOX" ]; then
  echo "FAIL: sandbox directory already exists (refusing to overwrite): $SANDBOX" >&2
  exit 1
fi
mkdir -p "$SANDBOX/parsed"

# Record verified input hashes upfront
U_OUTER_SHA="$(verify_file_sha256 "$BASE_U_JAR" "$EXPECTED_U_OUTER_SHA" "baseline-U-outer")"
OBSERVER_SHA="$(sha256sum "$OBSERVER_JAR" | awk '{print $1}')"
EXECUTOR_SHA="$(sha256sum "$EXECUTOR_JAR" | awk '{print $1}')"
JDK_VER="$("$JAVA_BIN" -version 2>&1 | head -n 1)"
VCPU_COUNT="$(nproc)"
RAM_GIB="$(awk '/MemTotal:/ {printf "%.1f", $2/1024/1024}' /proc/meminfo)"

echo "=== Phase 0C Local Baseline: run_id=$RUN_ID sandbox=$SANDBOX ==="
echo "  U_outer=$U_OUTER_SHA"
echo "  T_observer=$OBSERVER_SHA"
echo "  T_executor=$EXECUTOR_SHA"
echo "  host=${VCPU_COUNT}vCPU / ${RAM_GIB}GiB | $JDK_VER"

emit_clock_commands() {
  local fd="$1"
  local bx="$2"
  local bz="$3"
  # 3x3 4-repeater ring at y=-60 (standing on flat grass surface y=-61)
  echo "setblock $bx -60 $bz minecraft:redstone_wire" >&"$fd"
  echo "setblock $((bx+1)) -60 $bz minecraft:repeater[facing=west,delay=1]" >&"$fd"
  echo "setblock $((bx+2)) -60 $bz minecraft:redstone_wire" >&"$fd"
  echo "setblock $((bx+2)) -60 $((bz+1)) minecraft:repeater[facing=north,delay=1]" >&"$fd"
  echo "setblock $((bx+2)) -60 $((bz+2)) minecraft:redstone_wire" >&"$fd"
  echo "setblock $((bx+1)) -60 $((bz+2)) minecraft:repeater[facing=east,delay=1]" >&"$fd"
  echo "setblock $bx -60 $((bz+2)) minecraft:redstone_wire" >&"$fd"
  echo "setblock $bx -60 $((bz+1)) minecraft:repeater[facing=south,delay=1]" >&"$fd"
}

pulse_clock_on() {
  local fd="$1"
  local bx="$2"
  local bz="$3"
  echo "setblock $bx -60 $((bz-1)) minecraft:redstone_torch" >&"$fd"
}

pulse_clock_off() {
  local fd="$1"
  local bx="$2"
  local bz="$3"
  echo "setblock $bx -60 $((bz-1)) minecraft:air" >&"$fd"
}

run_session() {
  local order_idx="$1"
  local session_id="$2"
  local variant="$3"
  local workload="$4"
  local port="$5"

  # Re-verify outer U hash before EVERY session
  verify_file_sha256 "$BASE_U_JAR" "$EXPECTED_U_OUTER_SHA" "${session_id}-U-outer" >/dev/null

  local sdir="$SANDBOX/sessions/$session_id"
  mkdir -p "$sdir"
  if [ "$variant" = "T" ]; then
    verify_file_sha256 "$OBSERVER_JAR" "$OBSERVER_SHA" "${session_id}-observer" >/dev/null
    verify_file_sha256 "$EXECUTOR_JAR" "$EXECUTOR_SHA" "${session_id}-executor" >/dev/null
    mkdir -p "$sdir/plugins"
    cp "$OBSERVER_JAR" "$sdir/plugins/hotcoco-phase0b-observer.jar"
    cp "$EXECUTOR_JAR" "$sdir/plugins/hotcoco-phase0b-executor.jar"
  fi

  cat > "$sdir/eula.txt" <<'EOF'
eula=true
EOF
  cat > "$sdir/server.properties" <<EOF
server-ip=127.0.0.1
server-port=$port
online-mode=false
level-type=minecraft\:flat
generator-settings={"biome":"minecraft:plains","layers":[{"block":"minecraft:bedrock","height":1},{"block":"minecraft:dirt","height":2},{"block":"minecraft:grass_block","height":1}]}
level-seed=26200002
spawn-protection=0
allow-flight=true
max-players=2
view-distance=6
simulation-distance=6
motd=HotcocoServerCore Phase 0C ($session_id)
enable-rcon=false
enable-query=false
EOF

  local fifo="$sdir/stdin.fifo"
  mkfifo "$fifo"
  local log="$sdir/console.log"
  local rss_csv="$sdir/rss-samples.csv"
  local jfr_file="$sdir/steady-state.jfr"

  echo "=== [Order $order_idx/8] Starting $session_id (variant=$variant workload=$workload port=$port) ==="
  (
    cd "$sdir"
    # shellcheck disable=SC2086
    exec "$JAVA_BIN" $JVM_FLAGS_STR \
      -Xlog:gc*:file="$sdir/gc.log":time,uptime,level,tags \
      -jar "$BASE_U_JAR" --nogui < "$fifo" > "$log" 2>&1
  ) &
  local srv_pid=$!
  exec 3>"$fifo"

  # Wait for Done (
  local booted=0
  for _ in $(seq 1 180); do
    if ! kill -0 "$srv_pid" 2>/dev/null; then
      echo "FAIL [$session_id]: server exited prematurely during boot" >&2
      tail -n 40 "$log" >&2 || true
      exit 1
    fi
    if grep -qF "Done (" "$log" 2>/dev/null; then
      booted=1
      break
    fi
    sleep 0.5
  done
  if [ "$booted" -ne 1 ]; then
    echo "FAIL [$session_id]: boot timeout waiting for Done (" >&2
    kill -9 "$srv_pid" 2>/dev/null || true
    exit 1
  fi

  if [ "$workload" = "load" ]; then
    # Force-load 2 separate Folia regions (around 0,0 and 1024,1024)
    echo "forceload add -16 -16 32 32" >&3
    echo "forceload add 1008 1008 1040 1040" >&3
    sleep 3

    # Build 4 clocks in Region 1 and 4 clocks in Region 2
    for bx in 0 6 12 18; do
      emit_clock_commands 3 "$bx" 0
    done
    for bx in 1012 1018 1024 1030; do
      emit_clock_commands 3 "$bx" 1012
    done
    sleep 1
    for bx in 0 6 12 18; do
      pulse_clock_on 3 "$bx" 0
    done
    for bx in 1012 1018 1024 1030; do
      pulse_clock_on 3 "$bx" 1012
    done
    sleep 0.2
    for bx in 0 6 12 18; do
      pulse_clock_off 3 "$bx" 0
    done
    for bx in 1012 1018 1024 1030; do
      pulse_clock_off 3 "$bx" 1012
    done

    # Add deterministic villagers + POI composters in BOTH regions at surface y=-60
    for i in 0 1 2 3; do
      local vx=$((i * 3))
      echo "setblock $vx -60 8 minecraft:composter" >&3
      echo "summon minecraft:villager $vx -60 9" >&3
      local vx2=$((1012 + i * 3))
      echo "setblock $vx2 -60 1020 minecraft:composter" >&3
      echo "summon minecraft:villager $vx2 -60 1021" >&3
    done
  fi

  # Settle before starting steady-state JFR measurement window
  sleep "$SETTLE_SECONDS"

  # Start pure steady-state JFR recording (zero startup/shutdown noise!)
  "$JCMD_BIN" "$srv_pid" JFR.start name=phase0c settings=profile filename="$jfr_file" >/dev/null

  echo "sec,vm_rss_kb,threads" > "$rss_csv"
  for sec in $(seq 1 "$MEASURE_SECONDS"); do
    if [ -r "/proc/$srv_pid/status" ]; then
      local rss_kb thr
      rss_kb="$(awk '/^VmRSS:/ {print $2}' "/proc/$srv_pid/status")"
      thr="$(awk '/^Threads:/ {print $2}' "/proc/$srv_pid/status")"
      echo "${sec},${rss_kb:-0},${thr:-0}" >> "$rss_csv"
    fi
    if [ "$sec" -eq 6 ] || [ "$sec" -eq 12 ] || [ "$sec" -eq "$MEASURE_SECONDS" ]; then
      echo "tps" >&3
    fi
    sleep 1
  done

  # Dump and stop steady-state JFR BEFORE shutdown
  "$JCMD_BIN" "$srv_pid" JFR.dump name=phase0c >/dev/null
  "$JCMD_BIN" "$srv_pid" JFR.stop name=phase0c >/dev/null

  sleep 1
  echo "stop" >&3
  exec 3>&-

  local srv_rc=0
  wait "$srv_pid" || srv_rc=$?
  if [ "$srv_rc" -ne 0 ]; then
    echo "FAIL [$session_id]: server exited with code $srv_rc" >&2
    tail -n 40 "$log" >&2 || true
    exit 1
  fi

  # Verify inner extracted folia-26.2.jar matches exact unmodified baseline U
  local inner_sha
  inner_sha="$(verify_file_sha256 "$sdir/versions/26.2/folia-26.2.jar" "$EXPECTED_U_INNER_SHA" "${session_id}-U-inner")"

  # Fail-closed log assertions
  assert_no_error_logs "$log"
  assert_grep_fixed "Loading Folia 26.2-DEV-HEAD@acf6733" "$log"
  assert_grep_fixed "Server Health Report" "$log"
  if [ "$variant" = "T" ]; then
    assert_grep_fixed "Initialized 2 plugins" "$log"
    assert_grep_fixed "[Phase0B-Observer] Enabled read-only observer" "$log"
    assert_grep_fixed "[Phase0B-Executor] Enabled separate fixture executor" "$log"
  else
    assert_grep_fixed "Initialized 0 plugins" "$log"
  fi
  if [ "$workload" = "load" ]; then
    local unloaded_rc=0
    grep -qF "That position is not loaded" "$log" || unloaded_rc=$?
    if [ "$unloaded_rc" -eq 0 ]; then
      echo "FAIL [$session_id]: 'That position is not loaded' found during load setup!" >&2
      exit 1
    elif [ "$unloaded_rc" -ne 1 ]; then
      echo "FAIL [$session_id]: grep error rc=$unloaded_rc checking unloaded positions" >&2
      exit 2
    fi
  fi

  local parsed_json="$SANDBOX/parsed/${order_idx}_${session_id}.json"
  local extra_args=()
  if [ "$variant" = "T" ]; then
    extra_args+=(--observer-sha256 "$OBSERVER_SHA" --executor-sha256 "$EXECUTOR_SHA")
  fi
  python3 "$SCRIPT_DIR/parse_l6_jfr_baseline.py" parse-session \
    --session-dir "$sdir" \
    --session-id "$session_id" \
    --variant "$variant" \
    --workload "$workload" \
    --order-index "$order_idx" \
    --u-outer-sha256 "$U_OUTER_SHA" \
    --u-inner-sha256 "$inner_sha" \
    "${extra_args[@]}" \
    --out "$parsed_json"
}

# Alternating order: U_idle_1, T_idle_1, T_idle_2, U_idle_2, U_load_1, T_load_1, T_load_2, U_load_2
run_session 1 "U_idle_1" "U" "idle" 25711
run_session 2 "T_idle_1" "T" "idle" 25712
run_session 3 "T_idle_2" "T" "idle" 25713
run_session 4 "U_idle_2" "U" "idle" 25714
run_session 5 "U_load_1" "U" "load" 25715
run_session 6 "T_load_1" "T" "load" 25716
run_session 7 "T_load_2" "T" "load" 25717
run_session 8 "U_load_2" "U" "load" 25718

OUT_AGG="${PHASE0C_BASELINE_OUT:-$SANDBOX/l6-local-u-vs-t-baseline.json}"
python3 "$SCRIPT_DIR/parse_l6_jfr_baseline.py" aggregate \
  --run-id "$RUN_ID" \
  --vcpu-count "$VCPU_COUNT" \
  --ram-gib "$RAM_GIB" \
  --jdk-version "$JDK_VER" \
  --jvm-flags "$JVM_FLAGS_STR" \
  --out "$OUT_AGG" \
  "$SANDBOX"/parsed/*.json

echo "=== Phase 0C Local Paired Baseline COMPLETE: $OUT_AGG ==="
