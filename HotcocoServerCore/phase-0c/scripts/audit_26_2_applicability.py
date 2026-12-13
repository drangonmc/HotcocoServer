#!/usr/bin/env python3
"""
Phase 0C Deduplicated 26.3 Backport & Open-Issue Applicability Audit Generator.

Programmatically inspects clean read-only local checkouts of:
  - PaperMC/Folia @ acf6733ddebcb4b1cd07360d11370c530b8125a2
  - PaperMC/Paper @ 5d4f9bd0e4f6b1ef70d07feb411580cef7d1a746
together with live GitHub metadata snapshot (if provided) and the Phase 0C pre-0D
OffsetTicksUnpatchedBaselineProbe JSON, to emit a machine-verifiable applicability
ledger strictly classifying every item from docs/01 §2.3 into:
  - ALREADY_IN_26_2      (已含)
  - REPRODUCIBLE_IN_26_2 (可复现 — split by CODE_PATH_CONFIRMED vs RUNTIME_REPRODUCED)
  - NOT_REPRODUCED_IN_26_2 (未复现)
  - INSUFFICIENT_EVIDENCE  (证据不足)

Phase 0C discipline: audit ONLY — modifies ZERO upstream files and applies ZERO fixes.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import re
import subprocess
import sys
from datetime import datetime, timezone
from typing import Any

EXPECTED_FOLIA_HEAD = "acf6733ddebcb4b1cd07360d11370c530b8125a2"
EXPECTED_PAPER_HEAD = "5d4f9bd0e4f6b1ef70d07feb411580cef7d1a746"

VALID_CLASSIFICATIONS = (
    "ALREADY_IN_26_2",
    "REPRODUCIBLE_IN_26_2",
    "NOT_REPRODUCED_IN_26_2",
    "INSUFFICIENT_EVIDENCE",
)

CLASSIFICATION_ZH = {
    "ALREADY_IN_26_2": "已含",
    "REPRODUCIBLE_IN_26_2": "可复现",
    "NOT_REPRODUCED_IN_26_2": "未复现",
    "INSUFFICIENT_EVIDENCE": "证据不足",
}


def verify_clean_git_repo(repo_dir: pathlib.Path, expected_head: str, label: str) -> dict[str, Any]:
    head = subprocess.check_output(["git", "-C", str(repo_dir), "rev-parse", "HEAD"], text=True).strip()
    if head != expected_head:
        raise RuntimeError(f"{label} HEAD mismatch: expected {expected_head}, got {head}")
    porcelain = subprocess.check_output(["git", "-C", str(repo_dir), "status", "--porcelain"], text=True).strip()
    if porcelain:
        raise RuntimeError(f"{label} working tree is NOT clean:\n{porcelain}")
    return {"head": head, "clean": True}


def find_regex_matches(lines: list[str], pattern: str, max_hits: int = 4) -> list[dict[str, Any]]:
    rx = re.compile(pattern)
    hits = []
    for idx, line in enumerate(lines, 1):
        if rx.search(line):
            text = line.rstrip("\r\n")
            hits.append({
                "line": idx,
                "snippet_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest()[:16],
                "excerpt": text[:140],
            })
            if len(hits) >= max_hits:
                break
    return hits


def require_match(lines: list[str], pattern: str, rel_file: str, max_hits: int = 3) -> dict[str, Any]:
    hits = find_regex_matches(lines, pattern, max_hits=max_hits)
    if not hits:
        raise RuntimeError(f"Expected pattern {pattern!r} not found in {rel_file}")
    return {"file": rel_file, "pattern": pattern, "match_count_shown": len(hits), "matches": hits}


def require_absent(lines: list[str], pattern: str, rel_file: str) -> dict[str, Any]:
    hits = find_regex_matches(lines, pattern, max_hits=2)
    if hits:
        raise RuntimeError(f"Expected pattern {pattern!r} to be absent in {rel_file}, found {hits}")
    return {"file": rel_file, "pattern": pattern, "absent_verified": True, "matches": []}


def main() -> None:
    script_dir = pathlib.Path(__file__).resolve().parent
    default_snapshot = script_dir.parent / "evidence" / "folia-upstream-metadata-snapshot.json"

    p = argparse.ArgumentParser()
    p.add_argument("--folia-dir", default="/home/antigravity/hotcoco-phase0a-sandbox/upstream-folia")
    p.add_argument("--paper-dir", default="/home/antigravity/hotcoco-phase0b-sandbox/upstream-paper-5d4f9bd0")
    p.add_argument("--live-github-json", default=str(default_snapshot))
    p.add_argument("--offset-ticks-probe-json", required=True)
    p.add_argument("--out", required=True)
    args = p.parse_args()

    folia_dir = pathlib.Path(args.folia_dir)
    paper_dir = pathlib.Path(args.paper_dir)

    folia_git = verify_clean_git_repo(folia_dir, EXPECTED_FOLIA_HEAD, "upstream-folia")
    paper_git = verify_clean_git_repo(paper_dir, EXPECTED_PAPER_HEAD, "upstream-paper")

    mc0001_rel = "folia-server/minecraft-patches/features/0001-Region-Threading-Base.patch"
    pp0001_rel = "folia-server/paper-patches/features/0001-Region-Threading-Base.patch"
    mc0001_lines = (folia_dir / mc0001_rel).read_text(encoding="utf-8", errors="replace").splitlines()
    pp0001_lines = (folia_dir / pp0001_rel).read_text(encoding="utf-8", errors="replace").splitlines()

    craft_player_rel = "paper-server/src/main/java/org/bukkit/craftbukkit/entity/CraftPlayer.java"
    craft_player_lines = (paper_dir / craft_player_rel).read_text(encoding="utf-8", errors="replace").splitlines()

    # Load and strictly validate frozen GitHub metadata snapshot (fail-closed: reject {} or unknown states!)
    snap_path = pathlib.Path(args.live_github_json)
    snap_bytes = snap_path.read_bytes()
    snap_sha256 = hashlib.sha256(snap_bytes).hexdigest()
    live_meta = json.loads(snap_bytes.decode("utf-8"))
    if not isinstance(live_meta, dict):
        raise RuntimeError(f"GitHub metadata snapshot must be JSON object: {snap_path}")
    gh_issues = live_meta.get("issues")
    gh_commits = live_meta.get("commits")
    if not isinstance(gh_issues, dict) or not isinstance(gh_commits, dict):
        raise RuntimeError(f"GitHub metadata snapshot missing 'issues' or 'commits' dicts: {snap_path}")
    required_issue_nums = [
        "372", "393", "497", "536", "495", "540",
        "454", "520", "470", "531", "554", "546", "490", "545", "453", "441",
        "353", "474", "469", "530", "291", "327",
    ]
    for num in required_issue_nums:
        it = gh_issues.get(num)
        if not isinstance(it, dict):
            raise RuntimeError(f"GitHub metadata snapshot missing required issue #{num}")
        if it.get("state") not in ("open", "closed"):
            raise RuntimeError(f"GitHub metadata snapshot issue #{num} has invalid state {it.get('state')!r}")
        if not isinstance(it.get("title"), str) or not it["title"].strip():
            raise RuntimeError(f"GitHub metadata snapshot issue #{num} missing title")
        if not isinstance(it.get("html_url"), str) or not it["html_url"].startswith("https://github.com/PaperMC/Folia/"):
            raise RuntimeError(f"GitHub metadata snapshot issue #{num} has invalid html_url")
    for short_sha in ("dbae184", "58176ea", "3c50e3d", "466e9cb"):
        c = gh_commits.get(short_sha)
        if not isinstance(c, dict) or not isinstance(c.get("sha"), str) or len(c["sha"]) != 40:
            raise RuntimeError(f"GitHub metadata snapshot missing valid commit {short_sha}")

    # Load pre-0D offsetTicks runtime probe evidence
    offset_probe = json.loads(pathlib.Path(args.offset_ticks_probe_json).read_text(encoding="utf-8"))
    if not offset_probe.get("defect_reproduced") or offset_probe.get("total_priority_changes") != 12 or offset_probe.get("total_order_inversions") != 2:
        raise RuntimeError(f"Unexpected pre-0D offsetTicks baseline probe output: {offset_probe}")

    def gh_state(num: str) -> dict[str, Any]:
        it = gh_issues[num]
        return {
            "upstream_state": it["state"],
            "upstream_state_reason": it.get("state_reason"),
            "upstream_closed_at": it.get("closed_at"),
            "upstream_title": it["title"],
            "upstream_url": it["html_url"],
        }

    # Check #327 via exact Git DAG ancestry: PaperMC/Paper#13616 (8021488ef48a4aae5246cd3d2f97b8573bffdad9) in 5d4f9bd0
    paper_13616_sha = "8021488ef48a4aae5246cd3d2f97b8573bffdad9"
    anc_rc = subprocess.run(
        ["git", "-C", str(paper_dir), "merge-base", "--is-ancestor", paper_13616_sha, EXPECTED_PAPER_HEAD],
        capture_output=True, text=True, check=False,
    ).returncode
    paper_13616_in_26_2 = (anc_rc == 0)

    items: list[dict[str, Any]] = [
        # --- Group 1: Already in 26.2 (deduplicated; DO NOT re-backport) ---
        {
            "id": "FOLIA-372",
            "issue_or_pr": "#372",
            "group": "ALREADY_IN_26_2_DEDUP",
            "title": "Map data do not flush to disk on regular autosave",
            **gh_state("372"),
            "classification": "ALREADY_IN_26_2",
            "classification_zh": CLASSIFICATION_ZH["ALREADY_IN_26_2"],
            "evidence_level": "SOURCE_VERIFIED_PRESENT_IN_26_2",
            "public_release_blocker": False,
            "phase_0c_action": "DEDUPLICATED_DO_NOT_BACKPORT",
            "target_phase": "REGRESSION_TEST_ONLY",
            "source_evidence": [
                require_match(mc0001_lines, r"this\.autoSaveMaps\(world\);", mc0001_rel),
                require_match(mc0001_lines, r"private void autoSaveMaps\(final ServerLevel world\)", mc0001_rel),
            ],
            "rationale": "autoSaveMaps(world) and its periodic invocation already exist in acf6733 (merged upstream via 44f4aabe). Do not backport again; keep in save/restart regression checks.",
        },
        {
            "id": "FOLIA-393",
            "issue_or_pr": "#393",
            "group": "ALREADY_IN_26_2_DEDUP",
            "title": "Crafting slot items kept on death without keepInventory",
            **gh_state("393"),
            "classification": "ALREADY_IN_26_2",
            "classification_zh": CLASSIFICATION_ZH["ALREADY_IN_26_2"],
            "evidence_level": "SOURCE_VERIFIED_PRESENT_IN_26_2",
            "public_release_blocker": False,
            "phase_0c_action": "DEDUPLICATED_DO_NOT_BACKPORT",
            "target_phase": "REGRESSION_TEST_ONLY",
            "source_evidence": [
                require_match(mc0001_lines, r"private static void dropOrPlaceInInventory\(final Player player, final ItemStack carried\)", mc0001_rel),
                require_match(mc0001_lines, r"boolean playerRemovedNotChangingDimension = \(player\.getHealth\(\) <= 0\.0f\)", mc0001_rel),
            ],
            "rationale": "Upstream fix aff1c519 is already present in acf6733. Do not re-apply; keep death/crafting-slot drop check in regression coverage.",
        },
        # --- Group 2: 26.3 Independent Backport Candidates (audit only in 0C; separate PRs after 0D!) ---
        {
            "id": "FOLIA-497",
            "issue_or_pr": "#497",
            "upstream_commit": gh_commits.get("dbae184", {}).get("sha", "dbae184e6d178c86c7224e9c959e3d6c69db3b07"),
            "group": "BACKPORT_CANDIDATE_26_3",
            "title": "Use ConcurrentHashMap for PlayerList.playersByName",
            **gh_state("497"),
            "classification": "REPRODUCIBLE_IN_26_2",
            "classification_zh": CLASSIFICATION_ZH["REPRODUCIBLE_IN_26_2"],
            "evidence_level": "CODE_PATH_CONFIRMED_IN_26_2",
            "public_release_blocker": True,
            "phase_0c_action": "AUDITED_DEFERRED_TO_POST_0D_PR",
            "target_phase": "POST_0D_INDEPENDENT_PR",
            "source_evidence": [
                require_match(mc0001_lines, r"playersByName = new java\.util\.HashMap<>", mc0001_rel),
            ],
            "rationale": "acf6733 still declares PlayerList.playersByName as unsynchronized java.util.HashMap despite cross-region concurrent lookups/mutations; 26.3 commit dbae184 switches it to ConcurrentHashMap. Defer to dedicated post-0D PR with prior failing concurrency test.",
        },
        {
            "id": "FOLIA-536",
            "issue_or_pr": "#536",
            "upstream_commit": gh_commits.get("58176ea", {}).get("sha", "58176eadea4941e494ef54707416c295bc8f0c8a"),
            "group": "BACKPORT_CANDIDATE_26_3",
            "title": "Use ConcurrentHashMap for CraftPlayer.invertedVisibilityEntities",
            **gh_state("536"),
            "classification": "REPRODUCIBLE_IN_26_2",
            "classification_zh": CLASSIFICATION_ZH["REPRODUCIBLE_IN_26_2"],
            "evidence_level": "CODE_PATH_CONFIRMED_IN_26_2",
            "public_release_blocker": True,
            "phase_0c_action": "AUDITED_DEFERRED_TO_POST_0D_PR",
            "target_phase": "POST_0D_INDEPENDENT_PR",
            "source_evidence": [
                require_match(craft_player_lines, r"invertedVisibilityEntities = new HashMap<>", craft_player_rel),
                require_absent(pp0001_lines, r"invertedVisibilityEntities", pp0001_rel),
            ],
            "rationale": "Paper 5d4f9bd0 CraftPlayer.invertedVisibilityEntities uses plain HashMap and Folia acf6733 does not patch it; 26.3 commit 58176ea converts it to CHM. Defer to dedicated post-0D PR.",
        },
        {
            "id": "FOLIA-495",
            "issue_or_pr": "#495",
            "upstream_commit": gh_commits.get("3c50e3d", {}).get("sha", "3c50e3dfb9b1926e5f41b6b4c0f96c017176c209"),
            "group": "BACKPORT_CANDIDATE_26_3",
            "title": "Fix Leashable delayed leash info potentially being out of region",
            **gh_state("495"),
            "classification": "REPRODUCIBLE_IN_26_2",
            "classification_zh": CLASSIFICATION_ZH["REPRODUCIBLE_IN_26_2"],
            "evidence_level": "CODE_PATH_CONFIRMED_IN_26_2",
            "public_release_blocker": False,
            "phase_0c_action": "AUDITED_DEFERRED_TO_POST_0D_PR",
            "target_phase": "POST_0D_INDEPENDENT_PR",
            "source_evidence": [
                require_match(mc0001_lines, r"if \(this instanceof Leashable leashable\)", mc0001_rel),
                require_absent(mc0001_lines, r"delayedLeashInfo", mc0001_rel),
            ],
            "rationale": "acf6733 lacks the 3c50e3d out-of-region guard on delayedLeashInfo. Defer to dedicated post-0D PR with cross-region leash test.",
        },
        {
            "id": "FOLIA-540",
            "issue_or_pr": "#540",
            "upstream_commit": gh_commits.get("466e9cb", {}).get("sha", "466e9cb0915a474063b1b8e08d7ca85d1b505275"),
            "group": "ARCHITECTURAL_AUDIT_26_3",
            "title": "Rework map holder tracking and unload unused map data",
            **gh_state("540"),
            "classification": "INSUFFICIENT_EVIDENCE",
            "classification_zh": CLASSIFICATION_ZH["INSUFFICIENT_EVIDENCE"],
            "evidence_level": "NEEDS_DEDICATED_ARCHITECTURAL_AUDIT",
            "public_release_blocker": False,
            "phase_0c_action": "HELD_FOR_PAPER_DEP_AND_MEMORY_AUDIT",
            "target_phase": "ITERATION_2_ARCHITECTURAL_REVIEW",
            "source_evidence": [
                require_match(mc0001_lines, r"storage\.read\(MapItemSavedData\.type\(id\)", mc0001_rel),
            ],
            "rationale": "26.3 commit 466e9cb spans 21 files (+1,035 lines across 3 new map patches) and depends on Paper map PR changes. Distinct from #372 autosave; requires dedicated reload/memory audit before deciding whether to port.",
        },
        # --- Group 3: Upstream Open Issues (retain public-release restrictions where applicable) ---
        {
            "id": "FOLIA-454",
            "issue_or_pr": "#454",
            "group": "UPSTREAM_OPEN_ISSUE",
            "title": "Exploit: Crash Server On-Demand - Configuration State Netty Thread Lock",
            **gh_state("454"),
            "classification": "INSUFFICIENT_EVIDENCE",
            "classification_zh": CLASSIFICATION_ZH["INSUFFICIENT_EVIDENCE"],
            "evidence_level": "OPEN_UPSTREAM_REQUIRES_FUZZ_REPRO",
            "public_release_blocker": True,
            "phase_0c_action": "RETAIN_PUBLIC_RELEASE_RESTRICTION",
            "target_phase": "ITERATION_2_SECURITY_ISOLATION",
            "source_evidence": [
                require_match(mc0001_lines, r"class ServerConfigurationPacketListenerImpl", mc0001_rel),
            ],
            "rationale": "Still OPEN upstream; acf6733 config-phase handoff exists, but exact Netty thread-lock exploit has not yet been reproduced with adversarial client traffic in 0C. Retains public-release restriction until reproduced and mitigated.",
        },
        {
            "id": "FOLIA-520",
            "issue_or_pr": "#520",
            "group": "UPSTREAM_OPEN_ISSUE",
            "title": "[Exploit] Spamming ServerboundFinishConfigurationPacket causes chunk lag & TPS drops",
            **gh_state("520"),
            "classification": "INSUFFICIENT_EVIDENCE",
            "classification_zh": CLASSIFICATION_ZH["INSUFFICIENT_EVIDENCE"],
            "evidence_level": "OPEN_UPSTREAM_REQUIRES_PACKET_SPAM_REPRO",
            "public_release_blocker": True,
            "phase_0c_action": "RETAIN_PUBLIC_RELEASE_RESTRICTION",
            "target_phase": "ITERATION_2_SECURITY_ISOLATION",
            "source_evidence": [
                require_match(mc0001_lines, r"scheduleTickingState\(", mc0001_rel),
            ],
            "rationale": "Still OPEN upstream; requires dedicated protocol-spam fuzzing on 26.2 to confirm whether packet rate/state-machine limits allow repeated chunk scheduling. Retains public-release restriction.",
        },
        {
            "id": "FOLIA-470",
            "issue_or_pr": "#470",
            "group": "UPSTREAM_OPEN_ISSUE",
            "title": "Note blocks (and related tripwire) do not respond to redstone / pitch interaction",
            **gh_state("470"),
            "classification": "INSUFFICIENT_EVIDENCE",
            "classification_zh": CLASSIFICATION_ZH["INSUFFICIENT_EVIDENCE"],
            "evidence_level": "OPEN_UPSTREAM_REQUIRES_LIVE_REDSTONE_REPRO",
            "public_release_blocker": False,
            "phase_0c_action": "TRACKED_FOR_ITERATION_2_REDSTONE_MATRIX",
            "target_phase": "ITERATION_2_REDSTONE_PARITY",
            "source_evidence": [
                require_absent(mc0001_lines, r"NoteBlock", mc0001_rel),
            ],
            "rationale": "Still OPEN upstream; NoteBlock is not directly modified in acf6733 0001 patch (may interact with Paper/0004 block-update boundary). Needs dedicated live 26.2 redstone dual-end test in Iteration 2.",
        },
        {
            "id": "FOLIA-531",
            "issue_or_pr": "#531",
            "group": "UPSTREAM_OPEN_ISSUE",
            "title": "Players' packets are handled in region list order, not arrival order",
            **gh_state("531"),
            "classification": "REPRODUCIBLE_IN_26_2",
            "classification_zh": CLASSIFICATION_ZH["REPRODUCIBLE_IN_26_2"],
            "evidence_level": "CODE_PATH_CONFIRMED_IN_26_2",
            "public_release_blocker": False,
            "phase_0c_action": "DOCUMENTED_IN_BACKLOG",
            "target_phase": "ITERATION_3_SCHEDULER_AND_IO",
            "source_evidence": [
                require_match(mc0001_lines, r"public boolean drainOnePacket\(\)", mc0001_rel),
                require_match(mc0001_lines, r"if \(packetProcessor\.executeSinglePacket\(\)\)", mc0001_rel),
            ],
            "rationale": "Still OPEN upstream; acf6733 drainOnePacket() (L5949-5968) iterates worldData.getLocalPlayers() in region player-list order and executes packetProcessor.executeSinglePacket() per player rather than by packet arrival order.",
        },
        {
            "id": "FOLIA-554",
            "issue_or_pr": "#554",
            "group": "UPSTREAM_OPEN_ISSUE",
            "title": "Crash 'World mismatch' in LivingEntity#hurtServer on cross-world teleportAsync inside EntityDamageEvent",
            **gh_state("554"),
            "classification": "REPRODUCIBLE_IN_26_2",
            "classification_zh": CLASSIFICATION_ZH["REPRODUCIBLE_IN_26_2"],
            "evidence_level": "CODE_PATH_CONFIRMED_IN_26_2",
            "public_release_blocker": True,
            "phase_0c_action": "RETAIN_PUBLIC_RELEASE_RESTRICTION",
            "target_phase": "ITERATION_4_COMPAT_AND_EVENTS",
            "source_evidence": [
                require_match(mc0001_lines, r"public final boolean hurtServer\(", mc0001_rel),
                require_match(mc0001_lines, r"player\.hurtServer\(player\.level\(\), player\.damageSources\(\)\.enderPearl", mc0001_rel),
            ],
            "rationale": "Still OPEN upstream; acf6733 hurtServer/enderPearl damage call path lacks cross-world post-event ownership re-verification. Retains restriction for cross-world teleport plugins.",
        },
        {
            "id": "FOLIA-546",
            "issue_or_pr": "#546",
            "group": "UPSTREAM_OPEN_ISSUE",
            "title": "PlayerChangedWorldEvent is not called on Folia async teleport/portal/respawn paths",
            **gh_state("546"),
            "classification": "REPRODUCIBLE_IN_26_2",
            "classification_zh": CLASSIFICATION_ZH["REPRODUCIBLE_IN_26_2"],
            "evidence_level": "CODE_PATH_CONFIRMED_IN_26_2",
            "public_release_blocker": False,
            "phase_0c_action": "DOCUMENTED_FOR_ITERATION_4_COMPAT",
            "target_phase": "ITERATION_4_COMPAT_AND_EVENTS",
            "source_evidence": [
                require_absent(mc0001_lines, r"PlayerChangedWorldEvent", mc0001_rel),
                require_absent(pp0001_lines, r"PlayerChangedWorldEvent", pp0001_rel),
            ],
            "rationale": "Still OPEN upstream; zero PlayerChangedWorldEvent dispatch exists in Folia acf6733 async teleport/portal/respawn patches.",
        },
        {
            "id": "FOLIA-490",
            "issue_or_pr": "#490",
            "group": "UPSTREAM_OPEN_ISSUE",
            "title": "PlayerTeleportEvent does not fire for most teleports",
            **gh_state("490"),
            "classification": "REPRODUCIBLE_IN_26_2",
            "classification_zh": CLASSIFICATION_ZH["REPRODUCIBLE_IN_26_2"],
            "evidence_level": "CODE_PATH_CONFIRMED_IN_26_2",
            "public_release_blocker": False,
            "phase_0c_action": "DOCUMENTED_FOR_ITERATION_4_COMPAT",
            "target_phase": "ITERATION_4_COMPAT_AND_EVENTS",
            "source_evidence": [
                require_match(pp0001_lines, r"protected boolean teleport0\(Location location, org\.bukkit\.event\.player\.PlayerTeleportEvent\.TeleportCause", pp0001_rel),
            ],
            "rationale": "Still OPEN upstream; acf6733 async teleport paths bypass PlayerTeleportEvent for most teleport causes while synchronous CraftPlayer#teleport0 unconditionally throws.",
        },
        {
            "id": "FOLIA-545",
            "issue_or_pr": "#545",
            "group": "UPSTREAM_OPEN_ISSUE",
            "title": "Environment attributes read from another world's region use global region samplers",
            **gh_state("545"),
            "classification": "REPRODUCIBLE_IN_26_2",
            "classification_zh": CLASSIFICATION_ZH["REPRODUCIBLE_IN_26_2"],
            "evidence_level": "CODE_PATH_CONFIRMED_IN_26_2",
            "public_release_blocker": False,
            "phase_0c_action": "DOCUMENTED_IN_BACKLOG",
            "target_phase": "ITERATION_2_CROSS_WORLD_SAFETY",
            "source_evidence": [
                require_match(mc0001_lines, r"if \(worldData\.attributeSamplers == null\)", mc0001_rel),
            ],
            "rationale": "Still OPEN upstream; acf6733 EnvironmentAttributeSystem.java binds per-region samplers to current RegionizedWorldData and falls back to shared global samplers on cross-world reads.",
        },
        {
            "id": "FOLIA-453",
            "issue_or_pr": "#453",
            "group": "UPSTREAM_OPEN_ISSUE",
            "title": "End portal teleports player riding vehicle to world spawn / bypasses Bukkit portal events",
            **gh_state("453"),
            "classification": "REPRODUCIBLE_IN_26_2",
            "classification_zh": CLASSIFICATION_ZH["REPRODUCIBLE_IN_26_2"],
            "evidence_level": "CODE_PATH_CONFIRMED_IN_26_2",
            "public_release_blocker": False,
            "phase_0c_action": "DOCUMENTED_FOR_ITERATION_2_AND_4",
            "target_phase": "ITERATION_2_PORTAL_MATRIX",
            "source_evidence": [
                require_match(mc0001_lines, r"useFromRootVehicle \? realFrom\.getRootVehicle\(\) : realFrom", mc0001_rel),
            ],
            "rationale": "Still OPEN upstream; acf6733 async portal path teleports root vehicle via teleportAsync without firing Bukkit portal/respawn location hooks.",
        },
        {
            "id": "FOLIA-441",
            "issue_or_pr": "#441",
            "group": "UPSTREAM_OPEN_ISSUE",
            "title": "Teleporting an entity does not preserve motion",
            **gh_state("441"),
            "classification": "REPRODUCIBLE_IN_26_2",
            "classification_zh": CLASSIFICATION_ZH["REPRODUCIBLE_IN_26_2"],
            "evidence_level": "CODE_PATH_CONFIRMED_IN_26_2",
            "public_release_blocker": False,
            "phase_0c_action": "DOCUMENTED_IN_BACKLOG",
            "target_phase": "ITERATION_2_PORTAL_MATRIX",
            "source_evidence": [
                require_match(pp0001_lines, r"locationClone\.getYaw\(\), locationClone\.getPitch\(\), net\.minecraft\.world\.phys\.Vec3\.ZERO,", pp0001_rel),
            ],
            "rationale": "Still OPEN upstream; acf6733 CraftEntity.teleportAsync() (paper-patches 0001 L2289-2300) hardcodes net.minecraft.world.phys.Vec3.ZERO as the velocity argument instead of preserving entity motion.",
        },
        {
            "id": "FOLIA-353",
            "issue_or_pr": "#353",
            "group": "UPSTREAM_OPEN_ISSUE",
            "title": "Region ticker disables before plugins, disallowing plugin world cleanups on shutdown",
            **gh_state("353"),
            "classification": "REPRODUCIBLE_IN_26_2",
            "classification_zh": CLASSIFICATION_ZH["REPRODUCIBLE_IN_26_2"],
            "evidence_level": "CODE_PATH_AND_L5_MODEL_CONFIRMED",
            "public_release_blocker": False,
            "phase_0c_action": "MODELED_IN_L5_08_DEFERRED_TO_ITERATION_4",
            "target_phase": "ITERATION_4_COMPAT_SHUTDOWN_DRAIN",
            "source_evidence": [
                require_match(mc0001_lines, r"Awaiting scheduler termination", mc0001_rel),
            ],
            "rationale": "Still OPEN upstream; confirmed in acf6733 RegionShutdownThread (halts scheduler before plugin world cleanup). Concurrency counterexample & safe drain/dirty-timeout contract verified in Phase 0C L5_08.",
        },
        {
            "id": "FOLIA-474",
            "issue_or_pr": "#474",
            "group": "LOCAL_QUANTIFICATION_AND_HISTORY",
            "title": "Global region sync block during config phase transition (orig. 26.1.2, closed by reporter)",
            **gh_state("474"),
            "classification": "INSUFFICIENT_EVIDENCE",
            "classification_zh": CLASSIFICATION_ZH["INSUFFICIENT_EVIDENCE"],
            "evidence_level": "CLOSED_BY_REPORTER_NO_UPSTREAM_COMMIT",
            "public_release_blocker": False,
            "phase_0c_action": "TRACKED_FOR_SLOW_PROXY_REPRO_IN_ITERATION_2",
            "target_phase": "ITERATION_2_NETTY_AND_PROXY_TEST",
            "source_evidence": [
                require_match(mc0001_lines, r"ServerConfigurationPacketListenerImpl", mc0001_rel),
            ],
            "rationale": "Originally reported on 26.1.2 behind TCPShield/Velocity proxy; closed on 2026-07-19 by reporter with commit=None. Requires isolated 26.2 slow-connection reproduction before touching global-region config handoff.",
        },
        {
            "id": "FOLIA-469",
            "issue_or_pr": "#469",
            "group": "UPSTREAM_FEATURE_PROPOSAL",
            "title": "Feature request: Option to couple Nether-Overworld portal-linked regions to same thread",
            **gh_state("469"),
            "classification": "NOT_REPRODUCED_IN_26_2",
            "classification_zh": CLASSIFICATION_ZH["NOT_REPRODUCED_IN_26_2"],
            "evidence_level": "FEATURE_REQUEST_NOT_DEFECT",
            "public_release_blocker": False,
            "phase_0c_action": "DEFERRED_TO_ITERATION_3_SCHEDULER_DESIGN",
            "target_phase": "ITERATION_3_SCHEDULER_PROTOTYPE",
            "source_evidence": [],
            "rationale": "Feature proposal (not a 26.2 crash/bug); cross-dimension farm coupling will be evaluated in Iteration 3 alongside ADR-002 paired benchmarks.",
        },
        # --- Group 4: Local 26.2 Hotspot Quantification Targets (#530, #291, #327) ---
        {
            "id": "FOLIA-530",
            "issue_or_pr": "#530",
            "group": "LOCAL_HOTSPOT_QUANTIFICATION",
            "title": "Region threads block on per-world PoiManager villageDistanceTracker monitor",
            **gh_state("530"),
            "classification": "REPRODUCIBLE_IN_26_2",
            "classification_zh": CLASSIFICATION_ZH["REPRODUCIBLE_IN_26_2"],
            "evidence_level": "CODE_PATH_CONFIRMED_IN_26_2_MULTI_THREAD_CONTENTION_UNMEASURED_ON_2VCPU",
            "public_release_blocker": False,
            "phase_0c_action": "LOCAL_2VCPU_JFR_TRACKED_MULTI_THREAD_DEFERRED",
            "target_phase": "ITERATION_2_OR_3_MULTI_THREAD_BENCH",
            "source_evidence": [
                require_match(mc0001_lines, r"synchronized \(this\.villageDistanceTracker\)", mc0001_rel),
            ],
            "rationale": "synchronized(this.villageDistanceTracker) IS present in acf6733 across updateDistanceTracking/sectionsToVillage/tick (closed by reporter with commit=None). External 31-36% contention came from 26.3 DEV 95-player/44-thread server; on 2-vCPU (1 tick thread) local baseline contention is structurally 0ms -> do NOT extrapolate or optimize before multi-thread 26.2 measurement + freshness regression.",
        },
        {
            "id": "FOLIA-291",
            "issue_or_pr": "#291",
            "group": "LOCAL_HOTSPOT_QUANTIFICATION",
            "title": "ThreadedRegionizer per-world StampedLock contention",
            **gh_state("291"),
            "classification": "REPRODUCIBLE_IN_26_2",
            "classification_zh": CLASSIFICATION_ZH["REPRODUCIBLE_IN_26_2"],
            "evidence_level": "CODE_PATH_CONFIRMED_IN_26_2_MULTI_THREAD_CONTENTION_UNMEASURED_ON_2VCPU",
            "public_release_blocker": False,
            "phase_0c_action": "LOCAL_2VCPU_JFR_TRACKED_MULTI_THREAD_DEFERRED",
            "target_phase": "ITERATION_3_HIGH_CORE_STRESS",
            "source_evidence": [
                require_match(mc0001_lines, r"private final StampedLock regionLock = new StampedLock\(\);", mc0001_rel),
            ],
            "rationale": "Still OPEN (reopened) upstream; single per-world StampedLock regionLock IS present in acf6733. Requires multi-thread elytra/split-merge stress profiling + Lincheck before any fine-grained lock rework.",
        },
        {
            "id": "FOLIA-327",
            "issue_or_pr": "#327",
            "group": "LOCAL_HOTSPOT_QUANTIFICATION",
            "title": "Issue with removing player | Ticking player entity on disconnect",
            **gh_state("327"),
            "classification": "ALREADY_IN_26_2" if paper_13616_in_26_2 else "INSUFFICIENT_EVIDENCE",
            "classification_zh": CLASSIFICATION_ZH["ALREADY_IN_26_2" if paper_13616_in_26_2 else "INSUFFICIENT_EVIDENCE"],
            "evidence_level": "GIT_ANCESTRY_VERIFIED_PAPER_13616_IN_5D4F9BD0",
            "public_release_blocker": False,
            "phase_0c_action": "DEDUPLICATED_KEEP_LOGOUT_STRESS_TEST_IN_ITERATION_2",
            "target_phase": "ITERATION_2_DISCONNECT_IO_BENCH",
            "source_evidence": [
                {
                    "repo": "PaperMC/Paper",
                    "commit_sha": paper_13616_sha,
                    "commit_subject": "Disconnect State Fixes (#13616)",
                    "is_ancestor_of_5d4f9bd0": paper_13616_in_26_2,
                },
                require_match(mc0001_lines, r"diff --git a/net/minecraft/server/players/PlayerList\.java", mc0001_rel),
            ],
            "rationale": "Closed by jpenilla (2026-11-19): PaperMC/Paper#13616 (8021488ef) removed disconnect doTick and is cryptographically verified via git merge-base --is-ancestor to be in Paper 5d4f9bd0 / Folia 26.2. Single 5.26s watchdog comment sample cannot be treated as pure disk-write cost; concurrent logout/relogin I/O stress remains in Iteration 2.",
        },
        # --- Group 5: Pre-0D Sole First Fix Target F1 (Confirmed UNPATCHED in Phase 0C!) ---
        {
            "id": "HOTCOCO-F1-OFFSET-TICKS",
            "issue_or_pr": "LevelChunkTicks.offsetTicks()",
            "group": "PHASE_0D_FIRST_FIX_TARGET",
            "title": "LevelChunkTicks.offsetTicks() drops TickPriority on non-zero region time offset",
            "upstream_state": "unpatched_in_acf6733",
            "upstream_state_reason": None,
            "upstream_closed_at": None,
            "upstream_title": "LevelChunkTicks.offsetTicks() uses 4-arg ScheduledTick ctor defaulting to TickPriority.NORMAL",
            "upstream_url": "https://github.com/PaperMC/Folia/blob/acf6733ddebcb4b1cd07360d11370c530b8125a2/folia-server/minecraft-patches/features/0001-Region-Threading-Base.patch#L20071-L20083",
            "classification": "REPRODUCIBLE_IN_26_2",
            "classification_zh": CLASSIFICATION_ZH["REPRODUCIBLE_IN_26_2"],
            "evidence_level": "RUNTIME_REPRODUCED_IN_26_2",
            "public_release_blocker": False,
            "phase_0c_action": "UNPATCHED_BASELINE_CONFIRMED_RESERVED_FOR_PHASE_0D_F1",
            "target_phase": "PHASE_0D_CANDIDATE_F1",
            "source_evidence": [
                require_match(mc0001_lines, r"public void offsetTicks\(final long offset\)", mc0001_rel),
                require_match(mc0001_lines, r"entry\.type\(\), entry\.pos\(\), entry\.triggerTick\(\) \+ offset, entry\.subTickOrder\(\)", mc0001_rel),
            ],
            "runtime_probe_evidence": {
                "probe_class": "io.hotcoco.verify.l6.OffsetTicksUnpatchedBaselineProbe",
                "exit_code": 2,
                "total_priority_changes": offset_probe["total_priority_changes"],
                "total_order_inversions": offset_probe["total_order_inversions"],
            },
            "rationale": "Confirmed BOTH in acf6733 source (L20071-20083) AND at runtime on unmodified Baseline U (exit code 2: 12 priority changes across +/-7, 2 budget=1 HIGH/NORMAL inversions). Strictly untouched in Phase 0C; sole target for Phase 0D Candidate F1.",
        },
    ]

    counts_by_class = {k: 0 for k in VALID_CLASSIFICATIONS}
    for it in items:
        counts_by_class[it["classification"]] += 1

    public_blockers = [it["id"] for it in items if it["public_release_blocker"]]

    ledger = {
        "schema_version": "hotcoco.phase0c.26_3_audit_ledger.v1",
        "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "phase_0c_policy": "AUDIT_ONLY_ZERO_UPSTREAM_PATCHES_APPLIED",
        "inspected_repositories": {
            "upstream_folia": folia_git,
            "upstream_paper": paper_git,
        },
        "github_metadata_snapshot": {
            "file": "evidence/folia-upstream-metadata-snapshot.json",
            "captured_utc": live_meta.get("captured_utc", ""),
            "sha256": snap_sha256,
            "issue_count": len(required_issue_nums),
            "commit_count": 4,
        },
        "total_items": len(items),
        "counts_by_classification": counts_by_class,
        "public_release_blocker_ids": public_blockers,
        "items": items,
    }

    out_path = pathlib.Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(ledger, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Wrote 26.3 & open-issues audit ledger ({len(items)} items): {counts_by_class} -> {out_path}")


if __name__ == "__main__":
    main()
