#!/usr/bin/env bash
# Execute Gradle L2 test suites for upstream-folia or upstream-paper and emit a tamper-evident
# provenance receipt JSON binding git HEAD, clean working tree, exact tasks, exit code,
# start/end epochs, and SHA-256 manifests of all produced TEST-*.xml files.
set -euo pipefail

if [ "$#" -ne 3 ]; then
  echo "Usage: $0 <upstream-folia|upstream-paper> <repo-dir> <out-receipt-json>" >&2
  exit 1
fi

ROLE="$1"
REPO_DIR="$(realpath "$2")"
OUT_RECEIPT="$(realpath -m "$3")"

case "$ROLE" in
  upstream-folia)
    PREFIX="folia"
    EXPECTED_COMMIT="acf6733ddebcb4b1cd07360d11370c530b8125a2"
    ;;
  upstream-paper)
    PREFIX="paper"
    EXPECTED_COMMIT="5d4f9bd0e4f6b1ef70d07feb411580cef7d1a746"
    ;;
  *)
    echo "FAIL: unknown role '$ROLE' (expected upstream-folia or upstream-paper)" >&2
    exit 1
    ;;
esac

ACTUAL_HEAD="$(git -C "$REPO_DIR" rev-parse HEAD)"
if [ "$ACTUAL_HEAD" != "$EXPECTED_COMMIT" ]; then
  echo "FAIL [$ROLE]: Git HEAD mismatch: expected $EXPECTED_COMMIT, got $ACTUAL_HEAD" >&2
  exit 1
fi
DIRTY="$(git -C "$REPO_DIR" status --porcelain=v1 --untracked-files=all)"
if [ -n "$DIRTY" ]; then
  echo "FAIL [$ROLE]: Git working tree is not clean!" >&2
  exit 1
fi

RUN_ID="l2-${ROLE}-$(date -u +%Y%m%dT%H%M%SZ)-$$"
STARTED_EPOCH="$(date -u +%s)"
STARTED_UTC="$(date -u +%Y-%m-%dT%H:%M:%SZ)"

RC=0
(
  cd "$REPO_DIR"
  ./gradlew --no-daemon --no-configuration-cache --max-workers=2 \
    -Dorg.gradle.jvmargs="-Xmx4g -XX:MaxMetaspaceSize=768m" \
    ":${PREFIX}-api:test" --rerun ":${PREFIX}-server:test" --rerun
) || RC=$?

FINISHED_EPOCH="$(date -u +%s)"
FINISHED_UTC="$(date -u +%Y-%m-%dT%H:%M:%SZ)"

DIRTY_AFTER="$(git -C "$REPO_DIR" status --porcelain=v1 --untracked-files=all)"
GIT_CLEAN="true"
if [ -n "$DIRTY_AFTER" ]; then
  GIT_CLEAN="false"
fi

python3 - "$ROLE" "$PREFIX" "$REPO_DIR" "$OUT_RECEIPT" "$RUN_ID" "$ACTUAL_HEAD" "$GIT_CLEAN" "$RC" "$STARTED_EPOCH" "$FINISHED_EPOCH" "$STARTED_UTC" "$FINISHED_UTC" <<'PY'
import glob, hashlib, json, os, sys

role, prefix, repo, out_path, run_id, head, clean_s, rc_s, st_ep, en_ep, st_utc, en_utc = sys.argv[1:]

def dir_manifest(d):
    files = sorted(glob.glob(os.path.join(d, "TEST-*.xml")))
    h = hashlib.sha256()
    for p in files:
        fh = hashlib.sha256()
        with open(p, "rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                fh.update(chunk)
        h.update(f"{os.path.basename(p)}:{fh.hexdigest()}\n".encode("utf-8"))
    return len(files), h.hexdigest()

api_cnt, api_sha = dir_manifest(os.path.join(repo, f"{prefix}-api", "build", "test-results", "test"))
srv_cnt, srv_sha = dir_manifest(os.path.join(repo, f"{prefix}-server", "build", "test-results", "test"))

rec = {
    "run_id": run_id,
    "repo_role": role,
    "actual_git_head": head,
    "git_clean": (clean_s == "true"),
    "gradle_tasks": [f":{prefix}-api:test --rerun", f":{prefix}-server:test --rerun"],
    "exit_code": int(rc_s),
    "started_epoch": int(st_ep),
    "finished_epoch": int(en_ep),
    "started_utc": st_utc,
    "finished_utc": en_utc,
    "api_xml_count": api_cnt,
    "server_xml_count": srv_cnt,
    "api_xml_manifest_sha256": api_sha,
    "server_xml_manifest_sha256": srv_sha,
}
os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
with open(out_path, "w", encoding="utf-8") as f:
    json.dump(rec, f, indent=2, ensure_ascii=False)
    f.write("\n")
print(json.dumps(rec, indent=2, ensure_ascii=False))
PY

exit "$RC"
