#!/usr/bin/env bash
# Reproducible Phase 0A isolated verification harness for HotcocoServerCore.
# Runs strictly on 127.0.0.1 inside an isolated sandbox directory, NEVER touching
# production worlds, plugins, or default Folia scheduler/loader behavior.
set -euo pipefail

if [ "$#" -lt 2 ]; then
  echo "Usage: $0 <baseline-U-jar> <sandbox-root> [port]" >&2
  exit 1
fi

BASE_JAR="$(realpath "$1")"
SANDBOX="$(realpath -m "$2")"
PORT="${3:-25575}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
JAVA_BIN="${JAVA_BIN:-$(command -v java)}"
TEST_USER="HotcocoTest0A"
JVM_FLAGS=("-Xms1024m" "-Xmx2048m" "-XX:+UseG1GC")

RUN1="$SANDBOX/dir-run1"
QUARANTINE="$SANDBOX/dir-run1-quarantined-unavailable"
RESTORE="$SANDBOX/dir-restore"
BACKUP_DIR="$SANDBOX/checkpoint-backup"
EVIDENCE_DIR="$SANDBOX/evidence-out"

if [ -e "$QUARANTINE" ]; then
  chmod -R u+rwx "$QUARANTINE" 2>/dev/null || true
fi
rm -rf "$RUN1" "$QUARANTINE" "$RESTORE" "$BACKUP_DIR" "$EVIDENCE_DIR"
mkdir -p "$RUN1" "$BACKUP_DIR" "$EVIDENCE_DIR"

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
level-seed=26200001
spawn-protection=0
allow-flight=true
max-players=5
view-distance=6
simulation-distance=6
motd=HotcocoServerCore Phase 0A Isolated Baseline U
enable-rcon=false
enable-query=false
EOF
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

  rm -f "$fifo" "$ready" "$stopflag"
  mkfifo "$fifo"

  echo "=== [$label] Starting baseline U in $dir (inode=$(stat -c %i "$dir")) ==="
  (
    cd "$dir"
    # Keep fifo open with exec fd 3
    exec 3<>"$fifo"
    "$JAVA_BIN" "${JVM_FLAGS[@]}" -jar "$BASE_JAR" --nogui <&3 >"$log" 2>&1 &
    local spid=$!
    echo "$spid" > "$dir/server.pid"

    # Wait for "Done ("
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

    # Connect real MC 26.2 protocol 776 offline test client on 127.0.0.1
    python3 "$SCRIPT_DIR/mc26_2_test_client.py" \
      --host 127.0.0.1 --port "$PORT" --username "$TEST_USER" \
      --ready-file "$ready" --stop-file "$stopflag" --max-hold-sec 60 >"$client_log" 2>&1 &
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
      # Ensure player is at (10, 101, 10), place world marker block, chest with items, and give player inventory items
      echo "tp $TEST_USER 10 101 10" >&3
      sleep 1
      echo "setblock 10 100 10 minecraft:diamond_block" >&3
      echo "setblock 11 100 10 minecraft:chest[facing=north]{Items:[{Slot:0b,id:\"minecraft:emerald\",count:13}]}" >&3
      echo "clear $TEST_USER" >&3
      sleep 1
      echo "give $TEST_USER minecraft:golden_apple 7" >&3
      sleep 2
    else
      # Live readback queries using Folia region-safe commands
      echo "clear $TEST_USER minecraft:golden_apple 0" >&3
      echo "setblock 10 100 10 minecraft:diamond_block keep" >&3
      echo "setblock 11 100 10 minecraft:chest keep" >&3
      sleep 2
    fi

    # Disconnect test player cleanly before stop
    touch "$stopflag"
    wait "$cpid"
    local cexit=$?
    echo "=== [$label] Test client exited cleanly with code $cexit ==="
    sleep 2

    # Clean server stop
    echo "stop" >&3
    wait "$spid"
    local sexit=$?
    exec 3>&-
    rm -f "$fifo" "$ready" "$stopflag" "$dir/server.pid"
    echo "=== [$label] Server stopped cleanly with code $sexit ==="
  )
}

# Step 1: Boot dir-run1, join test player, write markers + inventory + chest, clean stop
write_server_props "$RUN1"
run_server_session "$RUN1" "run1-write" "write"
! grep -q "ERROR]:" "$EVIDENCE_DIR/run1-write.console.log"

echo "=== [offline-check-after-run1] Verifying NBT & Anvil on dir-run1 ==="
python3 "$SCRIPT_DIR/verify_nbt_and_anvil.py" --server-dir "$RUN1" --username "$TEST_USER" | tee "$EVIDENCE_DIR/verify-run1-write.json"

# Step 2: Restart in SAME dir-run1, reconnect test player, verify live readback & clean stop
run_server_session "$RUN1" "run1-restart-readback" "verify"
grep -qE "logged in with entity id [0-9]+ at \(\[minecraft:overworld\]10\.5, 101\.0, 10\.5\)" "$EVIDENCE_DIR/run1-restart-readback.console.log"
grep -q "hotbar0(slot36): count=7 item_registry_id=" "$EVIDENCE_DIR/run1-restart-readback.client.log"
# Note: Folia's ClearInventoryCommands schedules asynchronously per player and reports scheduled player count (1)
grep -q "Found 1 matching item(s) on player $TEST_USER" "$EVIDENCE_DIR/run1-restart-readback.console.log"
# setblock ... keep must NOT overwrite existing marker block or chest (2x "Could not set the block")
[ "$(grep -c "Could not set the block" "$EVIDENCE_DIR/run1-restart-readback.console.log")" -ge 2 ]
! grep -q "ERROR]:" "$EVIDENCE_DIR/run1-restart-readback.console.log"

echo "=== [offline-check-after-restart] Verifying NBT & Anvil on dir-run1 ==="
python3 "$SCRIPT_DIR/verify_nbt_and_anvil.py" --server-dir "$RUN1" --username "$TEST_USER" | tee "$EVIDENCE_DIR/verify-run1-restart.json"

# Step 3: Create consistent stopped checkpoint backup + SHA256SUMS
echo "=== [backup] Creating consistent stopped checkpoint archive ==="
BACKUP_TAR="$BACKUP_DIR/phase0a-checkpoint.tar.gz"
tar -C "$RUN1" -czf "$BACKUP_TAR" eula.txt server.properties bukkit.yml spigot.yml config world
(cd "$BACKUP_DIR" && sha256sum phase0a-checkpoint.tar.gz > SHA256SUMS.txt)
cat "$BACKUP_DIR/SHA256SUMS.txt"

# Step 4: Quarantine original dir-run1 so it is genuinely unavailable (move + chmod 000)
RUN1_INODE="$(stat -c %i "$RUN1")"
mv "$RUN1" "$QUARANTINE"
chmod 000 "$QUARANTINE"
if [ -e "$RUN1" ]; then
  echo "FAIL: original dir-run1 still exists!" >&2
  exit 1
fi
echo "=== [quarantine] Original dir-run1 (inode=$RUN1_INODE) moved & locked out (chmod 000) ==="

# Step 5: Restore backup into brand-new empty directory dir-restore
mkdir -p "$RESTORE"
RESTORE_INODE="$(stat -c %i "$RESTORE")"
if [ "$RUN1_INODE" = "$RESTORE_INODE" ]; then
  echo "FAIL: restore directory inode unexpectedly matched original!" >&2
  exit 1
fi
(cd "$BACKUP_DIR" && sha256sum -c SHA256SUMS.txt)
tar -C "$RESTORE" -xzf "$BACKUP_TAR"

echo "=== [offline-check-before-restore-boot] Verifying restored NBT & Anvil in dir-restore ==="
python3 "$SCRIPT_DIR/verify_nbt_and_anvil.py" --server-dir "$RESTORE" --username "$TEST_USER" | tee "$EVIDENCE_DIR/verify-restore-preboot.json"

# Step 6: Boot baseline U in brand-new dir-restore, reconnect test player, verify live readback
run_server_session "$RESTORE" "restore-boot-readback" "verify"
grep -qE "logged in with entity id [0-9]+ at \(\[minecraft:overworld\]10\.5, 101\.0, 10\.5\)" "$EVIDENCE_DIR/restore-boot-readback.console.log"
grep -q "hotbar0(slot36): count=7 item_registry_id=" "$EVIDENCE_DIR/restore-boot-readback.client.log"
grep -q "Found 1 matching item(s) on player $TEST_USER" "$EVIDENCE_DIR/restore-boot-readback.console.log"
[ "$(grep -c "Could not set the block" "$EVIDENCE_DIR/restore-boot-readback.console.log")" -ge 2 ]
! grep -q "ERROR]:" "$EVIDENCE_DIR/restore-boot-readback.console.log"

echo "=== [offline-check-after-restore-boot] Verifying post-boot NBT & Anvil in dir-restore ==="
python3 "$SCRIPT_DIR/verify_nbt_and_anvil.py" --server-dir "$RESTORE" --username "$TEST_USER" | tee "$EVIDENCE_DIR/verify-restore-postboot.json"

# Restore permissions on quarantined dir only for cleanup inspection metadata (still moved away)
chmod 700 "$QUARANTINE"
echo "=== PHASE 0A ISOLATED VERIFICATION PASSED ==="
