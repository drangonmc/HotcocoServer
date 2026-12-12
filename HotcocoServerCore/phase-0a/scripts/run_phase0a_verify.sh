#!/usr/bin/env bash
# Reproducible Phase 0A-R1 isolated verification harness for HotcocoServerCore.
# Runs strictly on 127.0.0.1 inside a fresh unique sandbox directory, NEVER
# overwriting existing evidence, and NEVER touching production worlds, plugins,
# or default Folia scheduler/loader behavior.
set -euo pipefail

# Expected baseline U hashes from evidence/INPUT-MANIFEST.json (overridable via args/env)
DEFAULT_OUTER_JAR_SHA256="0b9026c1dabf8da468c660b7b86901d57699b2772b0bb3ebc84e3ff79a39bdb7"
DEFAULT_INNER_JAR_SHA256="aa2bb6aedee2ee756f51eb91252cb97e3011b904188996d74051da8e795c2f5d"
DEFAULT_GOLDEN_APPLE_REG_ID="1014"

# --- Explicit fail-closed assertion helpers (NEVER rely on `! cmd` under set -e) ---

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

assert_grep_ere() {
  local pattern="$1"
  local file="$2"
  assert_file_nonempty "$file" || return $?
  local rc=0
  grep -Eq -- "$pattern" "$file" || rc=$?
  if [ "$rc" -ne 0 ]; then
    if [ "$rc" -gt 1 ]; then
      echo "FAIL: grep tool/read error (rc=$rc) scanning $file" >&2
      return "$rc"
    fi
    echo "FAIL: expected regex pattern not found in $file: $pattern" >&2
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

assert_verify_session_logs() {
  local console_log="$1"
  local client_log="$2"
  local test_user="$3"
  local expected_item_reg_id="${4:-$DEFAULT_GOLDEN_APPLE_REG_ID}"

  if [[ ! "$expected_item_reg_id" =~ ^[0-9]+$ ]]; then
    echo "FAIL: expected_item_reg_id must be numeric, got: $expected_item_reg_id" >&2
    return 1
  fi

  assert_no_error_logs "$console_log" || return $?
  assert_file_nonempty "$client_log" || return $?
  assert_grep_fixed "Loading Folia 26.2-DEV-HEAD@acf6733" "$console_log" || return $?
  assert_grep_fixed "Initialized 0 plugins" "$console_log" || return $?
  assert_grep_ere "logged in with entity id [0-9]+ at \(\[minecraft:overworld\]10\.5, 101\.0, 10\.5\)" "$console_log" || return $?
  assert_grep_ere "hotbar0\(slot36\): count=7 item_registry_id=${expected_item_reg_id}[[:space:]]*$" "$client_log" || return $?
  # Note: Folia's ClearInventoryCommands schedules asynchronously per player and reports scheduled player count (1)
  assert_grep_fixed "Found 1 matching item(s) on player ${test_user}" "$console_log" || return $?
  local keep_count=0 rc=0
  keep_count="$(grep -Fc "Could not set the block" "$console_log")" || rc=$?
  if [ "$rc" -gt 1 ]; then
    echo "FAIL: grep tool/read error (rc=$rc) counting 'Could not set the block' in $console_log" >&2
    return "$rc"
  fi
  if [ "$keep_count" -lt 2 ]; then
    echo "FAIL: expected >=2 'Could not set the block' lines in $console_log, got $keep_count" >&2
    return 1
  fi
}

# Allow sourcing this file as a helper library in automated negative-control tests
if [ "${HOTCOCO_VERIFY_LIB_ONLY:-0}" = "1" ]; then
  return 0
fi

if [ "$#" -lt 2 ]; then
  echo "Usage: $0 <baseline-U-jar> <fresh-sandbox-root> [port] [expected-outer-sha256] [expected-inner-sha256]" >&2
  exit 1
fi

BASE_JAR="$(realpath "$1")"
SANDBOX="$(realpath -m "$2")"
PORT="${3:-25575}"
EXPECTED_OUTER_SHA256="${4:-${EXPECTED_JAR_SHA256:-$DEFAULT_OUTER_JAR_SHA256}}"
EXPECTED_INNER_SHA256="${5:-${EXPECTED_INNER_JAR_SHA256:-$DEFAULT_INNER_JAR_SHA256}}"
EXPECTED_GOLDEN_APPLE_REG_ID="${EXPECTED_GOLDEN_APPLE_REG_ID:-$DEFAULT_GOLDEN_APPLE_REG_ID}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
JAVA_BIN="${JAVA_BIN:-$(command -v java)}"
TEST_USER="HotcocoTest0A"
TEST_UUID="7ad4f014-6f18-3dfa-9e42-bcb8bd3e1ac8"
JVM_FLAGS=("-Xms1024m" "-Xmx2048m" "-XX:+UseG1GC")

# Never destroy an existing non-empty sandbox directory (preserves prior run evidence!)
if [ -e "$SANDBOX" ] && [ -n "$(ls -A "$SANDBOX" 2>/dev/null)" ]; then
  echo "FAIL: sandbox root already exists and is non-empty: $SANDBOX" >&2
  echo "Please pass a fresh unique directory so prior evidence is preserved." >&2
  exit 1
fi

RUN1="$SANDBOX/dir-run1"
QUARANTINE="$SANDBOX/dir-run1-quarantined-unavailable"
RESTORE="$SANDBOX/dir-restore"
BACKUP_DIR="$SANDBOX/checkpoint-backup"
EVIDENCE_DIR="$SANDBOX/evidence-out"

mkdir -p "$RUN1" "$BACKUP_DIR" "$EVIDENCE_DIR"

# Verify outer baseline U JAR before starting anything
OUTER_INIT_SHA="$(verify_file_sha256 "$BASE_JAR" "$EXPECTED_OUTER_SHA256" "pre-run-outer-jar")"
echo "=== [init] Verified baseline U outer JAR SHA-256: $OUTER_INIT_SHA ==="

write_server_props() {
  local dir="$1"
  cat > "$dir/eula.txt" <<'EOF'
eula=true
EOF
  cat > "$dir/server.properties" <<EOF
server-ip=127.0.0.1
server-port=$PORT
online-mode=false
level-type=minecraft\:flat
generator-settings={"biome":"minecraft:plains","layers":[{"block":"minecraft:bedrock","height":1},{"block":"minecraft:dirt","height":2},{"block":"minecraft:grass_block","height":1}]}
level-seed=26200001
spawn-protection=0
allow-flight=true
max-players=5
view-distance=6
simulation-distance=6
motd=HotcocoServerCore Phase 0A-R1 Isolated Baseline U
enable-rcon=false
enable-query=false
EOF
}

record_keyfile_hashes() {
  local dir="$1"
  local out_file="$2"
  (
    cd "$dir"
    sha256sum \
      "eula.txt" \
      "server.properties" \
      "bukkit.yml" \
      "spigot.yml" \
      "config/paper-global.yml" \
      "config/paper-world-defaults.yml" \
      "world/players/data/${TEST_UUID}.dat" \
      "world/dimensions/minecraft/overworld/region/r.0.0.mca"
  ) > "$out_file"
}

run_server_session() {
  local dir="$1"
  local label="$2"
  local mode="$3" # write | verify
  local fifo="$dir/console.fifo"
  local log="$EVIDENCE_DIR/${label}.console.log"
  local ready="$dir/client.ready"
  local stopflag="$dir/client.stop"
  local client_log="$EVIDENCE_DIR/${label}.client.log"
  local identity_json="$EVIDENCE_DIR/${label}.runtime-identity.json"

  # Re-verify outer baseline U JAR SHA-256 right before THIS session launches
  local pre_launch_outer_sha
  pre_launch_outer_sha="$(verify_file_sha256 "$BASE_JAR" "$EXPECTED_OUTER_SHA256" "${label}-outer-jar")"

  rm -f "$fifo" "$ready" "$stopflag"
  mkfifo "$fifo"

  local dir_inode
  dir_inode="$(stat -c %i "$dir")"
  echo "=== [$label] Starting baseline U (outer_sha256=$pre_launch_outer_sha) in $dir (inode=$dir_inode) ==="

  local cexit=0
  local sexit=0
  (
    cd "$dir"
    exec 3<>"$fifo"
    "$JAVA_BIN" "${JVM_FLAGS[@]}" -jar "$BASE_JAR" --nogui <&3 >"$log" 2>&1 &
    local spid=$!
    echo "$spid" > "$dir/server.pid"

    local waited=0
    while ! grep -q "Done (" "$log" 2>/dev/null; do
      if ! kill -0 "$spid" 2>/dev/null; then
        echo "FAIL [$label]: server exited prematurely" >&2
        tail -n 60 "$log" >&2 || true
        exit 1
      fi
      sleep 1
      waited=$((waited + 1))
      if [ "$waited" -ge 180 ]; then
        echo "FAIL [$label]: server boot timeout" >&2
        kill -9 "$spid" 2>/dev/null || true
        exit 1
      fi
    done
    echo "=== [$label] Server booted in ~${waited}s ==="

    local client_extra_args=()
    if [ "$mode" = "verify" ]; then
      client_extra_args=(--expect-hotbar0-count 7 --expect-hotbar0-item-id "$EXPECTED_GOLDEN_APPLE_REG_ID")
    fi

    python3 "$SCRIPT_DIR/mc26_2_test_client.py" \
      --host 127.0.0.1 --port "$PORT" --username "$TEST_USER" \
      --ready-file "$ready" --stop-file "$stopflag" --max-hold-sec 60 \
      "${client_extra_args[@]}" >"$client_log" 2>&1 &
    local cpid=$!

    local cwait=0
    while [ ! -f "$ready" ]; do
      if ! kill -0 "$cpid" 2>/dev/null; then
        echo "FAIL [$label]: test client exited before READY" >&2
        cat "$client_log" >&2 || true
        echo "stop" >&3
        wait "$spid" || true
        exit 1
      fi
      sleep 1
      cwait=$((cwait + 1))
      if [ "$cwait" -ge 30 ]; then
        echo "FAIL [$label]: test client login timeout" >&2
        cat "$client_log" >&2 || true
        kill "$cpid" 2>/dev/null || true
        echo "stop" >&3
        wait "$spid" || true
        exit 1
      fi
    done
    echo "=== [$label] Test player $TEST_USER joined & confirmed position ==="

    if [ "$mode" = "write" ]; then
      echo "tp $TEST_USER 10 101 10" >&3
      sleep 1
      echo "setblock 10 100 10 minecraft:diamond_block" >&3
      echo "setblock 11 100 10 minecraft:chest[facing=north]{Items:[{Slot:0b,id:\"minecraft:emerald\",count:13}]}" >&3
      echo "clear $TEST_USER" >&3
      sleep 1
      echo "give $TEST_USER minecraft:golden_apple 7" >&3
      sleep 2
    else
      echo "clear $TEST_USER minecraft:golden_apple 0" >&3
      echo "setblock 10 100 10 minecraft:diamond_block keep" >&3
      echo "setblock 11 100 10 minecraft:chest keep" >&3
      sleep 2
    fi

    touch "$stopflag"
    wait "$cpid"
    echo "=== [$label] Test client exited cleanly with code 0 ==="
    sleep 2

    echo "stop" >&3
    wait "$spid"
    exec 3>&-
    rm -f "$fifo" "$ready" "$stopflag" "$dir/server.pid"
    echo "=== [$label] Server stopped cleanly with code 0 ==="
  )

  # Verify inner extracted server JAR inside THIS session's working dir matches INPUT-MANIFEST.json
  local inner_jar="$dir/versions/26.2/folia-26.2.jar"
  local actual_inner_sha
  actual_inner_sha="$(verify_file_sha256 "$inner_jar" "$EXPECTED_INNER_SHA256" "${label}-inner-jar")"
  echo "=== [$label] Verified inner folia-26.2.jar SHA-256: $actual_inner_sha ==="

  # Record per-session bound runtime identity + sanitized log summary JSON
  python3 - "$label" "$dir" "$dir_inode" "$BASE_JAR" "$pre_launch_outer_sha" "$inner_jar" "$actual_inner_sha" "$JAVA_BIN" "$log" "$identity_json" <<'PY'
import json, os, re, subprocess, sys

label, sdir, inode, ojar, osha, ijar, isha, jbin, logpath, outpath = sys.argv[1:11]
lines = [ln.rstrip("\n") for ln in open(logpath, encoding="utf-8")]

def first_match(pat):
    for ln in lines:
        if re.search(pat, ln):
            return ln
    return None

def all_matches(pat):
    return [ln for ln in lines if re.search(pat, ln)]

def sanitize(s):
    if s is None:
        return None
    s = re.sub(r"127\.0\.0\.1:\d+", "127.0.0.1:<ephemeral-port>", s)
    s = re.sub(r"/home/antigravity/[^\s)\"]+", "<sandbox-path>", s)
    return s

java_ver = subprocess.check_output([jbin, "-version"], stderr=subprocess.STDOUT, text=True).strip().splitlines()
cap_eff = None
for ln in open("/proc/self/status", encoding="utf-8"):
    if ln.startswith("CapEff:"):
        cap_eff = ln.split(":", 1)[1].strip()

rec = {
    "session": label,
    "server_dir_basename": os.path.basename(sdir),
    "server_dir_inode": int(inode),
    "outer_jar_basename": os.path.basename(ojar),
    "outer_jar_sha256": osha,
    "inner_jar_relpath": "versions/26.2/folia-26.2.jar",
    "inner_jar_sha256": isha,
    "java_version_lines": java_ver,
    "uid": os.getuid(),
    "gid": os.getgid(),
    "cap_eff": cap_eff,
    "error_log_count": sum(1 for ln in lines if "ERROR]:" in ln),
    "fatal_log_count": sum(1 for ln in lines if "FATAL]:" in ln),
    "sanitized_key_log_lines": {
        "bootstrap_java": sanitize(first_match(r"\[bootstrap\] Running Java")),
        "bootstrap_folia": sanitize(first_match(r"\[bootstrap\] Loading Folia")),
        "plugins_initialized": sanitize(first_match(r"\[PluginInitializerManager\] Initialized")),
        "server_version": sanitize(first_match(r"This server is running Folia version")),
        "scheduler_init": sanitize(first_match(r"Initialised EDF Folia scheduler")),
        "listen_address": sanitize(first_match(r"Starting Minecraft server on")),
        "done_line": sanitize(first_match(r"Done \([^)]+\)!")),
        "player_login": sanitize(first_match(r"logged in with entity id")),
        "command_outputs": [sanitize(x) for x in all_matches(r"(Found 1 matching item|Could not set the block|Teleported |Changed the block|Gave 7)")],
        "shutdown_lines": [sanitize(x) for x in all_matches(r"(Stopping the server|Saved all worlds|Saved all player data|All RegionFile I/O tasks to complete)")],
    },
}
with open(outpath, "w", encoding="utf-8") as f:
    json.dump(rec, f, indent=2, ensure_ascii=False)
    f.write("\n")
PY
}

# Step 1: Boot dir-run1, join test player, write markers + inventory + chest, clean stop
write_server_props "$RUN1"
run_server_session "$RUN1" "run1-write" "write"
assert_no_error_logs "$EVIDENCE_DIR/run1-write.console.log"
assert_grep_fixed "Loading Folia 26.2-DEV-HEAD@acf6733" "$EVIDENCE_DIR/run1-write.console.log"
assert_grep_fixed "Initialized 0 plugins" "$EVIDENCE_DIR/run1-write.console.log"

echo "=== [offline-check-after-run1] Verifying NBT & Anvil on dir-run1 ==="
python3 "$SCRIPT_DIR/verify_nbt_and_anvil.py" --server-dir "$RUN1" --username "$TEST_USER" | tee "$EVIDENCE_DIR/verify-run1-write.json"

# Step 2: Restart in SAME dir-run1, reconnect test player, verify live readback & clean stop
run_server_session "$RUN1" "run1-restart-readback" "verify"
assert_verify_session_logs \
  "$EVIDENCE_DIR/run1-restart-readback.console.log" \
  "$EVIDENCE_DIR/run1-restart-readback.client.log" \
  "$TEST_USER" \
  "$EXPECTED_GOLDEN_APPLE_REG_ID"

echo "=== [offline-check-after-restart] Verifying NBT & Anvil on dir-run1 ==="
python3 "$SCRIPT_DIR/verify_nbt_and_anvil.py" --server-dir "$RUN1" --username "$TEST_USER" | tee "$EVIDENCE_DIR/verify-run1-restart.json"

# Record pre-backup key file hashes from consistent stopped dir-run1
record_keyfile_hashes "$RUN1" "$EVIDENCE_DIR/pre-backup-keyfiles.sha256"

# Step 3: Create consistent stopped checkpoint backup + SHA256SUMS + manifest
echo "=== [backup] Creating consistent stopped checkpoint archive ==="
BACKUP_TAR="$BACKUP_DIR/phase0a-checkpoint.tar.gz"
tar -C "$RUN1" -czf "$BACKUP_TAR" eula.txt server.properties bukkit.yml spigot.yml config world
(cd "$BACKUP_DIR" && sha256sum phase0a-checkpoint.tar.gz > SHA256SUMS.txt)
tar -tzf "$BACKUP_TAR" | sort > "$EVIDENCE_DIR/checkpoint-archive-manifest.txt"
cat "$BACKUP_DIR/SHA256SUMS.txt"

# Step 4: Quarantine original dir-run1, prove same-JVM read denial + CapEff=0, then permanently delete it
RUN1_INODE="$(stat -c %i "$RUN1")"
mv "$RUN1" "$QUARANTINE"
chmod 000 "$QUARANTINE"
if [ -e "$RUN1" ]; then
  echo "FAIL: original dir-run1 still exists!" >&2
  exit 1
fi

echo "=== [quarantine-jvm-probe] Proving exact JVM binary & UID cannot read original or quarantined player .dat ==="
PROBE_JAVA="$EVIDENCE_DIR/QuarantineReadProbe.java"
cat > "$PROBE_JAVA" <<'EOF'
import java.nio.file.*;
public class QuarantineReadProbe {
    public static void main(String[] args) throws Exception {
        Path orig = Path.of(args[0]);
        Path quar = Path.of(args[1]);
        boolean origExists = Files.exists(orig);
        if (origExists) {
            throw new AssertionError("Original path unexpectedly exists: " + orig);
        }
        String origErr = "NONE";
        try {
            Files.readAllBytes(orig);
            throw new AssertionError("Unexpectedly read original path!");
        } catch (NoSuchFileException e) {
            origErr = e.getClass().getName();
        }
        String quarErr = "NONE";
        try {
            Files.readAllBytes(quar);
            throw new AssertionError("Unexpectedly read quarantined chmod-000 path!");
        } catch (AccessDeniedException e) {
            quarErr = e.getClass().getName();
        }
        System.out.println("{\"status\":\"PASS\",\"original_exists\":false,\"original_read_exception\":\""
            + origErr + "\",\"quarantined_read_exception\":\"" + quarErr + "\"}");
    }
}
EOF
"$JAVA_BIN" "$PROBE_JAVA" \
  "$RUN1/world/players/data/${TEST_UUID}.dat" \
  "$QUARANTINE/world/players/data/${TEST_UUID}.dat" | tee "$EVIDENCE_DIR/quarantine-jvm-denial-probe.json"
rm -f "$PROBE_JAVA"

# Allocate brand-new empty dir-restore BEFORE removing quarantined dir-run1 so the filesystem
# cannot reuse RUN1_INODE, then permanently delete quarantined dir-run1 prior to extraction/boot.
mkdir -p "$RESTORE"
RESTORE_INODE="$(stat -c %i "$RESTORE")"
if [ "$RUN1_INODE" = "$RESTORE_INODE" ]; then
  echo "FAIL: restore directory inode unexpectedly matched original!" >&2
  exit 1
fi

chmod -R u+rwx "$QUARANTINE"
rm -rf "$QUARANTINE"
if [ -e "$RUN1" ] || [ -e "$QUARANTINE" ]; then
  echo "FAIL: original/quarantined directory still exists prior to restore!" >&2
  exit 1
fi
echo "=== [quarantine] Verified JVM AccessDeniedException AND permanently removed original dir-run1 (inode=$RUN1_INODE) ==="

# Step 5: Prove dir-restore is empty, verify tar SHA-256, extract
RESTORE_PRE_ENTRIES="$(ls -A "$RESTORE" | wc -l)"
if [ "$RESTORE_PRE_ENTRIES" -ne 0 ]; then
  echo "FAIL: dir-restore is not empty before extraction (entries=$RESTORE_PRE_ENTRIES)" >&2
  exit 1
fi
echo "{\"restore_dir_inode\":$RESTORE_INODE,\"original_run1_inode\":$RUN1_INODE,\"pre_extract_entry_count\":$RESTORE_PRE_ENTRIES,\"original_exists\":false,\"quarantine_exists\":false}" > "$EVIDENCE_DIR/restore-preextract-check.json"

(cd "$BACKUP_DIR" && sha256sum -c SHA256SUMS.txt) | tee "$EVIDENCE_DIR/checkpoint-sha256-check.txt"
assert_grep_fixed "phase0a-checkpoint.tar.gz: OK" "$EVIDENCE_DIR/checkpoint-sha256-check.txt"

tar -C "$RESTORE" -xzf "$BACKUP_TAR"

# Verify every single key file matches pre-backup stopped checkpoint byte-for-byte
record_keyfile_hashes "$RESTORE" "$EVIDENCE_DIR/post-restore-preboot-keyfiles.sha256"
diff -u "$EVIDENCE_DIR/pre-backup-keyfiles.sha256" "$EVIDENCE_DIR/post-restore-preboot-keyfiles.sha256"
echo "=== [restore-preboot-keyfiles] 8/8 key files match stopped checkpoint byte-for-byte ==="

echo "=== [offline-check-before-restore-boot] Verifying restored NBT & Anvil in dir-restore ==="
python3 "$SCRIPT_DIR/verify_nbt_and_anvil.py" --server-dir "$RESTORE" --username "$TEST_USER" | tee "$EVIDENCE_DIR/verify-restore-preboot.json"

# Step 6: Boot baseline U in brand-new dir-restore (while original dir does not exist on disk), reconnect, verify
run_server_session "$RESTORE" "restore-boot-readback" "verify"
assert_verify_session_logs \
  "$EVIDENCE_DIR/restore-boot-readback.console.log" \
  "$EVIDENCE_DIR/restore-boot-readback.client.log" \
  "$TEST_USER" \
  "$EXPECTED_GOLDEN_APPLE_REG_ID"

record_keyfile_hashes "$RESTORE" "$EVIDENCE_DIR/post-restore-postboot-keyfiles.sha256"
echo "=== [offline-check-after-restore-boot] Verifying post-boot NBT & Anvil in dir-restore ==="
python3 "$SCRIPT_DIR/verify_nbt_and_anvil.py" --server-dir "$RESTORE" --username "$TEST_USER" | tee "$EVIDENCE_DIR/verify-restore-postboot.json"

echo "=== PHASE 0A-R1 ISOLATED VERIFICATION PASSED ==="
