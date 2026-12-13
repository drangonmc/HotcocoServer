#!/usr/bin/env bash
# Compiles Phase 0B Layer 1 (hotcoco-spi, hotcoco-oracle) and physically separated
# verification modules (l1-rules, phase0b-observer, phase0b-executor) into an external
# build directory outside Git. Runs L1 JDK 25 bytecode audit immediately after compile.
set -euo pipefail

if [ "$#" -lt 3 ]; then
  echo "Usage: $0 <repo-hotcoco-core-dir> <upstream-folia-dir> <out-build-dir>" >&2
  exit 1
fi

CORE_DIR="$(realpath "$1")"
UPSTREAM_FOLIA="$(realpath "$2")"
OUT_DIR="$(realpath -m "$3")"

JAVAC_BIN="${JAVAC_BIN:-$(command -v javac)}"
JAVA_BIN="${JAVA_BIN:-$(command -v java)}"
JAR_BIN="${JAR_BIN:-$(command -v jar)}"

# Locate Folia 26.2 API + Server + runtime libraries from Phase 0A sandbox (read-only)
FOLIA_API_JAR="$UPSTREAM_FOLIA/folia-api/build/libs/folia-api-26.2.local-SNAPSHOT.jar"
FOLIA_SERVER_JAR="$UPSTREAM_FOLIA/folia-server/build/libs/folia-server-26.2.local-SNAPSHOT.jar"
# Runtime libraries unpacked by Paperclip in Phase 0A R1 sandbox (or fallback to bundler extraction)
LIBS_DIR="${PHASE0A_LIBS_DIR:-/home/antigravity/hotcoco-phase0a-sandbox/runs/phase0a-r1-20261212T1314Z/dir-restore/libraries}"

for req in "$FOLIA_API_JAR" "$FOLIA_SERVER_JAR"; do
  if [ ! -f "$req" ] || [ ! -r "$req" ]; then
    echo "FAIL: missing required baseline U jar: $req" >&2
    exit 1
  fi
done
if [ ! -d "$LIBS_DIR" ]; then
  echo "FAIL: missing unpacked baseline U libraries dir: $LIBS_DIR" >&2
  exit 1
fi

rm -rf "$OUT_DIR"
mkdir -p "$OUT_DIR"/{classes/spi,classes/oracle,classes/l1,classes/observer,classes/executor,jars}

echo "=== [1/5] Compiling Layer 1 hotcoco-spi (PURE JDK 25, EMPTY CLASSPATH) ==="
"$JAVAC_BIN" --release 25 -Xlint:all -Werror \
  -d "$OUT_DIR/classes/spi" \
  $(find "$CORE_DIR/hotcoco-spi/src/main/java" -name "*.java" | sort)
"$JAR_BIN" --create --file "$OUT_DIR/jars/hotcoco-spi.jar" -C "$OUT_DIR/classes/spi" .

echo "=== [2/5] Compiling Layer 1 hotcoco-oracle (PURE JDK 25, SPI ONLY) ==="
"$JAVAC_BIN" --release 25 -Xlint:all -Werror \
  -cp "$OUT_DIR/jars/hotcoco-spi.jar" \
  -d "$OUT_DIR/classes/oracle" \
  $(find "$CORE_DIR/hotcoco-oracle/src/main/java" -name "*.java" | sort)
"$JAR_BIN" --create --file "$OUT_DIR/jars/hotcoco-oracle.jar" -C "$OUT_DIR/classes/oracle" .

echo "=== [3/5] Compiling L1 Bytecode Architecture Auditor (PURE JDK 25 ClassFile API) ==="
"$JAVAC_BIN" --release 25 -Xlint:all -Werror \
  -d "$OUT_DIR/classes/l1" \
  $(find "$CORE_DIR/hotcoco-verification/l1-rules/src/main/java" -name "*.java" | sort)
"$JAR_BIN" --create --file "$OUT_DIR/jars/hotcoco-l1-rules.jar" -C "$OUT_DIR/classes/l1" .

# Build compile classpath for test-only Folia plugins (observer & executor remain strictly separated!)
SERVER_CP="$OUT_DIR/jars/hotcoco-spi.jar:$FOLIA_API_JAR:$FOLIA_SERVER_JAR:$(find "$LIBS_DIR" -name '*.jar' | sort | tr '\n' ':')"

echo "=== [4/5] Compiling Phase 0B Read-Only Observer Plugin ==="
"$JAVAC_BIN" --release 25 \
  -cp "$SERVER_CP" \
  -d "$OUT_DIR/classes/observer" \
  $(find "$CORE_DIR/hotcoco-verification/phase0b-observer/src/main/java" -name "*.java" | sort)
mkdir -p "$OUT_DIR/stage/observer"
cp -r "$OUT_DIR/classes/observer/." "$OUT_DIR/stage/observer/"
cp "$CORE_DIR/hotcoco-verification/phase0b-observer/src/main/resources/plugin.yml" "$OUT_DIR/stage/observer/plugin.yml"
# Package SPI classes with Observer plugin so Executor loads the exact same SPI classloader identity via plugin depend
cp -r "$OUT_DIR/classes/spi/io" "$OUT_DIR/stage/observer/"
"$JAR_BIN" --create --file "$OUT_DIR/jars/hotcoco-phase0b-observer.jar" -C "$OUT_DIR/stage/observer" .

echo "=== [5/5] Compiling Phase 0B Separate Executor Plugin (NO observer classes on classpath!) ==="
"$JAVAC_BIN" --release 25 \
  -cp "$SERVER_CP" \
  -d "$OUT_DIR/classes/executor" \
  $(find "$CORE_DIR/hotcoco-verification/phase0b-executor/src/main/java" -name "*.java" | sort)
mkdir -p "$OUT_DIR/stage/executor"
cp -r "$OUT_DIR/classes/executor/." "$OUT_DIR/stage/executor/"
cp "$CORE_DIR/hotcoco-verification/phase0b-executor/src/main/resources/plugin.yml" "$OUT_DIR/stage/executor/plugin.yml"
"$JAR_BIN" --create --file "$OUT_DIR/jars/hotcoco-phase0b-executor.jar" -C "$OUT_DIR/stage/executor" .

echo "=== [L1 Audit] Running JDK 25 Bytecode Architecture Rules (Full Packaged JAR Artifacts) ==="
"$JAVA_BIN" -cp "$OUT_DIR/jars/hotcoco-l1-rules.jar" io.hotcoco.verify.l1.L1ArchitectureAudit \
  --layer1-dir "$OUT_DIR/jars/hotcoco-spi.jar" \
  --layer1-dir "$OUT_DIR/jars/hotcoco-oracle.jar" \
  --observer-dir "$OUT_DIR/jars/hotcoco-phase0b-observer.jar" \
  --executor-dir "$OUT_DIR/jars/hotcoco-phase0b-executor.jar" \
  --craftplayer-src "$UPSTREAM_FOLIA/paper-server/src/main/java/org/bukkit/craftbukkit/entity/CraftPlayer.java" \
  --out-json "$OUT_DIR/l1-architecture-audit.json"

(cd "$OUT_DIR/jars" && sha256sum *.jar > "$OUT_DIR/built-jars.sha256")
cat "$OUT_DIR/built-jars.sha256"
echo "=== PHASE 0B MODULES BUILT & L1 AUDITED SUCCESSFULLY ==="
