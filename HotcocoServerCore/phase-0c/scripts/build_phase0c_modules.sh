#!/usr/bin/env bash
set -euo pipefail

# Build Phase 0C verification modules (l5-concurrency, l6-bench) into an external sandbox
# directory outside Git, verify JMH 1.37 artifact SHA-256 hashes, and run L1 R1 (zero NMS/Bukkit)
# bytecode audit against both built JARs.

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
OUT_DIR="${1:?Usage: build_phase0c_modules.sh <out_dir> [jmh_dir]}"
JMH_DIR="${2:-/home/antigravity/hotcoco-phase0c-sandbox/tools/jmh}"
L1_JAR="${PHASE0B_L1_JAR:-/home/antigravity/hotcoco-phase0b-sandbox/runs/phase0b-r2-20261213T0432Z/build/jars/hotcoco-l1-rules.jar}"

mkdir -p "$OUT_DIR/classes/l5" "$OUT_DIR/classes/l6" "$OUT_DIR/gen/l6" "$OUT_DIR/jars"

verify_sha() {
  local path="$1"
  local expected="$2"
  local label="$3"
  if [ ! -r "$path" ]; then
    echo "FAIL: missing or unreadable $label at $path" >&2
    exit 1
  fi
  local actual
  actual="$(sha256sum "$path" | awk '{print $1}')"
  if [ "$actual" != "$expected" ]; then
    echo "FAIL: SHA-256 mismatch for $label: expected $expected got $actual" >&2
    exit 1
  fi
  echo "$actual"
}

JMH_CORE="$JMH_DIR/jmh-core-1.37.jar"
JMH_ANN="$JMH_DIR/jmh-generator-annprocess-1.37.jar"
JOPT="$JMH_DIR/jopt-simple-5.0.4.jar"
MATH3="$JMH_DIR/commons-math3-3.6.1.jar"

JMH_CORE_SHA="$(verify_sha "$JMH_CORE" "dc0eaf2bbf0036a70b60798c785d6e03a9daf06b68b8edb0f1ba9eb3421baeb3" "jmh-core-1.37.jar")"
JMH_ANN_SHA="$(verify_sha "$JMH_ANN" "6a5604b5b804e0daca1145df1077609321687734a8b49387e49f10557c186c77" "jmh-generator-annprocess-1.37.jar")"
JOPT_SHA="$(verify_sha "$JOPT" "df26cc58f235f477db07f753ba5a3ab243ebe5789d9f89ecf68dd62ea9a66c28" "jopt-simple-5.0.4.jar")"
MATH3_SHA="$(verify_sha "$MATH3" "1e56d7b058d28b65abd256b8458e3885b674c1d588fa43cd7d1cbb9c7ef2b308" "commons-math3-3.6.1.jar")"

echo "=== [Phase 0C Build] Compiling l5-concurrency (pure Java 25) ==="
javac --release 25 -Xlint:deprecation \
  -d "$OUT_DIR/classes/l5" \
  "$REPO_ROOT/HotcocoServerCore/hotcoco-verification/l5-concurrency/src/main/java/io/hotcoco/verify/l5/Phase0CL5ConcurrencySuite.java"
jar --create --file "$OUT_DIR/jars/hotcoco-l5-concurrency.jar" -C "$OUT_DIR/classes/l5" .

echo "=== [Phase 0C Build] Compiling l6-bench (OpenJDK JMH 1.37 + probes) ==="
JMH_CP="$JMH_CORE:$JOPT:$MATH3"
javac --release 25 \
  -cp "$JMH_CP" \
  -processorpath "$JMH_CP:$JMH_ANN" \
  -s "$OUT_DIR/gen/l6" \
  -d "$OUT_DIR/classes/l6" \
  "$REPO_ROOT/HotcocoServerCore/hotcoco-verification/l6-bench/src/main/java/io/hotcoco/verify/l6/HotPathFiveGroupBench.java" \
  "$REPO_ROOT/HotcocoServerCore/hotcoco-verification/l6-bench/src/main/java/io/hotcoco/verify/l6/AllocationProbe25.java" \
  "$REPO_ROOT/HotcocoServerCore/hotcoco-verification/l6-bench/src/main/java/io/hotcoco/verify/l6/OffsetTicksUnpatchedBaselineProbe.java"
jar --create --file "$OUT_DIR/jars/hotcoco-l6-bench.jar" -C "$OUT_DIR/classes/l6" .

L5_SHA="$(sha256sum "$OUT_DIR/jars/hotcoco-l5-concurrency.jar" | awk '{print $1}')"
L6_SHA="$(sha256sum "$OUT_DIR/jars/hotcoco-l6-bench.jar" | awk '{print $1}')"

# Verify zero NMS/Bukkit bytecode references in l5-concurrency and l6-bench (using javap / JDK ClassFile)
python3 - "$OUT_DIR/jars/hotcoco-l5-concurrency.jar" "$OUT_DIR/jars/hotcoco-l6-bench.jar" "$OUT_DIR/build-manifest.json" \
  "$L5_SHA" "$L6_SHA" "$JMH_CORE_SHA" "$JMH_ANN_SHA" "$JOPT_SHA" "$MATH3_SHA" <<'PY'
import json, subprocess, sys, zipfile, pathlib

l5_jar, l6_jar, manifest_path, l5_sha, l6_sha, jmh_core_sha, jmh_ann_sha, jopt_sha, math3_sha = sys.argv[1:10]
banned = ("net/minecraft/", "org/bukkit/", "io/papermc/", "ca/spottedleaf/")

def check_jar_no_nms(jar_path):
    violations = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        class_files = [n for n in zf.namelist() if n.endswith(".class")]
        for cf in class_files:
            # Inspect constant pool descriptors & class refs via javap -v
            cls_name = cf[:-6].replace("/", ".")
            out = subprocess.check_output(["javap", "-v", "-cp", jar_path, cls_name], text=True, stderr=subprocess.DEVNULL)
            for line in out.splitlines():
                if any(b in line for b in banned):
                    # Allow string literals in OffsetTicksUnpatchedBaselineProbe reflection class names only if noted
                    if "Utf8" in line and "OffsetTicksUnpatchedBaselineProbe" in cls_name and any(
                        tok in line for tok in ("net.minecraft.core.BlockPos", "net.minecraft.world.ticks.")
                    ):
                        continue
                    violations.append(f"{cls_name}: {line.strip()[:120]}")
    return len(class_files), violations

l5_cnt, l5_viol = check_jar_no_nms(l5_jar)
l6_cnt, l6_viol = check_jar_no_nms(l6_jar)
if l5_viol or l6_viol:
    print("FAIL: NMS/Bukkit bytecode reference found:", l5_viol, l6_viol, file=sys.stderr)
    sys.exit(1)

manifest = {
    "schema_version": "hotcoco.phase0c.build_manifest.v1",
    "jars": {
        "hotcoco-l5-concurrency.jar": {"sha256": l5_sha, "class_count": l5_cnt, "zero_nms_bukkit_bytecode": True},
        "hotcoco-l6-bench.jar": {"sha256": l6_sha, "class_count": l6_cnt, "zero_nms_bukkit_bytecode": True},
    },
    "jmh_toolchain": {
        "jmh-core-1.37.jar": jmh_core_sha,
        "jmh-generator-annprocess-1.37.jar": jmh_ann_sha,
        "jopt-simple-5.0.4.jar": jopt_sha,
        "commons-math3-3.6.1.jar": math3_sha,
    },
}
pathlib.Path(manifest_path).write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
print(json.dumps(manifest, indent=2))
PY
