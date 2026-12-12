#!/usr/bin/env python3
"""Offline NBT & Anvil (.mca) integrity verifier for Phase 0A (hardened in R1).

Independently verifies on disk (without booting the server):
1. Player data file players/data/<uuid>.dat exists, parses as valid GZIP NBT,
   has exact DataVersion (default 4903), UUID (if present), Dimension
   (minecraft:overworld), Pos ([10.5, 101.0, 10.5]), and EXACT inventory match
   (single stack at slot 0: 7x minecraft:golden_apple; no moved slot, no extra stack).
2. Overworld Anvil region r.0.0.mca uses Vanilla-readable Zlib compression ID (2)
   and NEVER custom ID 127.
3. Chunk (0, 0) in r.0.0.mca has exact DataVersion (default 4903), exact xPos/zPos
   (0, 0), expected world marker block (minecraft:diamond_block at 10, 100, 10),
   and expected container BlockEntity at (11, 100, 10) with exact id
   (minecraft:chest) and EXACT items list (single stack at slot 0: 13x minecraft:emerald).
"""

import argparse
import gzip
import hashlib
import json
import math
import os
import struct
import sys
import uuid
import zlib


def offline_uuid_obj(username: str) -> uuid.UUID:
    raw = bytearray(hashlib.md5(f"OfflinePlayer:{username}".encode("utf-8")).digest())
    raw[6] = (raw[6] & 0x0F) | 0x30
    raw[8] = (raw[8] & 0x3F) | 0x80
    return uuid.UUID(bytes=bytes(raw))


def uuid_to_nbt_int_array(u: uuid.UUID) -> list[int]:
    return list(struct.unpack(">4i", u.bytes))


class NBTReader:
    def __init__(self, data: bytes):
        self.data = data
        self.pos = 0

    def read(self, n: int) -> bytes:
        out = self.data[self.pos : self.pos + n]
        if len(out) != n:
            raise EOFError("Unexpected EOF in NBT")
        self.pos += n
        return out

    def read_fmt(self, fmt: str):
        sz = struct.calcsize(fmt)
        return struct.unpack(fmt, self.read(sz))[0]

    def read_string(self) -> str:
        length = self.read_fmt(">H")
        return self.read(length).decode("utf-8", errors="replace")

    def read_payload(self, tag_type: int):
        if tag_type == 1:
            return self.read_fmt(">b")
        elif tag_type == 2:
            return self.read_fmt(">h")
        elif tag_type == 3:
            return self.read_fmt(">i")
        elif tag_type == 4:
            return self.read_fmt(">q")
        elif tag_type == 5:
            return self.read_fmt(">f")
        elif tag_type == 6:
            return self.read_fmt(">d")
        elif tag_type == 7:
            n = self.read_fmt(">i")
            return self.read(n)
        elif tag_type == 8:
            return self.read_string()
        elif tag_type == 9:
            elem_type = self.read_fmt(">B")
            length = self.read_fmt(">i")
            return [self.read_payload(elem_type) for _ in range(max(0, length))]
        elif tag_type == 10:
            res = {}
            while True:
                t = self.read_fmt(">B")
                if t == 0:
                    return res
                name = self.read_string()
                res[name] = self.read_payload(t)
        elif tag_type == 11:
            n = self.read_fmt(">i")
            return list(struct.unpack(f">{n}i", self.read(4 * n)))
        elif tag_type == 12:
            n = self.read_fmt(">i")
            return list(struct.unpack(f">{n}q", self.read(8 * n)))
        else:
            raise ValueError(f"Unknown NBT tag type: {tag_type}")

    def read_root(self):
        t = self.read_fmt(">B")
        if t != 10:
            raise ValueError(f"Expected root TAG_Compound (10), got {t}")
        _name = self.read_string()
        return self.read_payload(10)


def parse_gzip_nbt(path: str) -> dict:
    with gzip.open(path, "rb") as f:
        raw = f.read()
    return NBTReader(raw).read_root()


def read_chunk_from_mca(mca_path: str, cx: int, cz: int) -> tuple[int, dict]:
    with open(mca_path, "rb") as f:
        header = f.read(4096)
        idx = ((cx & 31) + (cz & 31) * 32) * 4
        entry = struct.unpack(">I", header[idx : idx + 4])[0]
        sector_offset = entry >> 8
        sector_count = entry & 0xFF
        if sector_offset == 0 or sector_count == 0:
            raise RuntimeError(f"Chunk ({cx},{cz}) not present in {mca_path}")
        f.seek(sector_offset * 4096)
        length = struct.unpack(">I", f.read(4))[0]
        comp_type = struct.unpack(">B", f.read(1))[0]
        payload = f.read(length - 1)
    if comp_type == 1:
        raw = gzip.decompress(payload)
    elif comp_type == 2:
        raw = zlib.decompress(payload)
    elif comp_type == 3:
        raw = payload
    else:
        raise RuntimeError(f"Non-standard or unsupported Anvil compression ID: {comp_type}")
    return comp_type, NBTReader(raw).read_root()


def check_section_block(chunk_nbt: dict, x: int, y: int, z: int) -> str:
    sec_y = y >> 4
    lx, ly, lz = x & 15, y & 15, z & 15
    for sec in chunk_nbt.get("sections", []):
        if sec.get("Y") == sec_y:
            bs = sec.get("block_states", {})
            palette = bs.get("palette", [])
            if len(palette) == 1:
                return palette[0]["Name"]
            data = bs.get("data", [])
            bits = max(4, (len(palette) - 1).bit_length())
            vals_per_long = 64 // bits
            block_index = (ly << 8) | (lz << 4) | lx
            long_idx = block_index // vals_per_long
            bit_off = (block_index % vals_per_long) * bits
            mask = (1 << bits) - 1
            long_val = data[long_idx] & 0xFFFFFFFFFFFFFFFF
            p_idx = (long_val >> bit_off) & mask
            return palette[p_idx]["Name"]
    raise RuntimeError(f"Section Y={sec_y} not found for ({x},{y},{z})")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--server-dir", required=True)
    ap.add_argument("--username", default="HotcocoTest0A")
    ap.add_argument("--world-name", default="world")
    ap.add_argument("--expected-data-version", type=int, default=4903)
    ap.add_argument("--expected-anvil-compression", type=int, default=2)
    ap.add_argument("--expected-item-id", default="minecraft:golden_apple")
    ap.add_argument("--expected-item-slot", type=int, default=0)
    ap.add_argument("--expected-item-count", type=int, default=7)
    ap.add_argument("--expected-chest-item-id", default="minecraft:emerald")
    ap.add_argument("--expected-chest-item-slot", type=int, default=0)
    ap.add_argument("--expected-chest-item-count", type=int, default=13)
    ap.add_argument("--marker-x", type=int, default=10)
    ap.add_argument("--marker-y", type=int, default=100)
    ap.add_argument("--marker-z", type=int, default=10)
    ap.add_argument("--chest-x", type=int, default=11)
    ap.add_argument("--chest-y", type=int, default=100)
    ap.add_argument("--chest-z", type=int, default=10)
    args = ap.parse_args()

    world_dir = os.path.join(args.server_dir, args.world_name)
    uid_obj = offline_uuid_obj(args.username)
    uid = str(uid_obj)
    expected_uuid_ints = uuid_to_nbt_int_array(uid_obj)

    # Support MC 26.1+ players/data/<uuid>.dat (and check fallback playerdata/ just in case)
    pdat_26 = os.path.join(world_dir, "players", "data", f"{uid}.dat")
    pdat_legacy = os.path.join(world_dir, "playerdata", f"{uid}.dat")
    pdat = pdat_26 if os.path.exists(pdat_26) else pdat_legacy
    if not os.path.exists(pdat):
        raise SystemExit(f"FAIL: player data file missing at {pdat_26} (and {pdat_legacy})")

    player_nbt = parse_gzip_nbt(pdat)
    player_pos = player_nbt.get("Pos", [])
    player_dim = player_nbt.get("Dimension")
    player_dv = player_nbt.get("DataVersion")
    player_uuid_ints = player_nbt.get("UUID")

    if player_dv != args.expected_data_version:
        raise SystemExit(
            f"FAIL: expected player DataVersion {args.expected_data_version}, got {player_dv}"
        )
    if player_uuid_ints is not None and player_uuid_ints != expected_uuid_ints:
        raise SystemExit(
            f"FAIL: expected player NBT UUID {expected_uuid_ints}, got {player_uuid_ints}"
        )
    if (
        len(player_pos) != 3
        or any(not isinstance(v, (int, float)) or not math.isfinite(v) for v in player_pos)
        or not (abs(player_pos[0] - 10.5) <= 0.01)
        or not (abs(player_pos[1] - 101.0) <= 0.01)
        or not (abs(player_pos[2] - 10.5) <= 0.01)
    ):
        raise SystemExit(
            f"FAIL: expected finite player Pos near [10.5, 101.0, 10.5], got {player_pos}"
        )
    if player_dim != "minecraft:overworld":
        raise SystemExit(f"FAIL: expected player Dimension minecraft:overworld, got {player_dim}")

    inv = player_nbt.get("Inventory", [])
    inv_summary = [
        {"slot": item.get("Slot"), "id": item.get("id"), "count": item.get("count", item.get("Count"))}
        for item in inv
    ]
    expected_inv = [
        {
            "slot": args.expected_item_slot,
            "id": args.expected_item_id,
            "count": args.expected_item_count,
        }
    ]
    if inv_summary != expected_inv:
        raise SystemExit(
            f"FAIL: expected exact player inventory {expected_inv}, got {inv_summary}"
        )

    # Support MC 26.1+ dimensions/minecraft/overworld/region/r.0.0.mca
    mca_26 = os.path.join(world_dir, "dimensions", "minecraft", "overworld", "region", "r.0.0.mca")
    mca_legacy = os.path.join(world_dir, "region", "r.0.0.mca")
    mca = mca_26 if os.path.exists(mca_26) else mca_legacy
    if not os.path.exists(mca):
        raise SystemExit(f"FAIL: overworld region file missing at {mca_26} (and {mca_legacy})")

    expected_cx = args.marker_x >> 4
    expected_cz = args.marker_z >> 4
    comp_type, chunk_nbt = read_chunk_from_mca(mca, expected_cx, expected_cz)
    if comp_type == 127:
        raise SystemExit("FAIL: Anvil region uses custom compression ID 127 (not Vanilla-readable!)")
    if comp_type != args.expected_anvil_compression:
        raise SystemExit(
            f"FAIL: expected Anvil compression ID {args.expected_anvil_compression}, got {comp_type}"
        )

    chunk_dv = chunk_nbt.get("DataVersion")
    if chunk_dv != args.expected_data_version:
        raise SystemExit(
            f"FAIL: expected chunk DataVersion {args.expected_data_version}, got {chunk_dv}"
        )
    chunk_xpos = chunk_nbt.get("xPos")
    chunk_zpos = chunk_nbt.get("zPos")
    if chunk_xpos != expected_cx or chunk_zpos != expected_cz:
        raise SystemExit(
            f"FAIL: expected chunk (xPos,zPos)=({expected_cx},{expected_cz}), got ({chunk_xpos},{chunk_zpos})"
        )

    marker_block = check_section_block(chunk_nbt, args.marker_x, args.marker_y, args.marker_z)
    chest_block = check_section_block(chunk_nbt, args.chest_x, args.chest_y, args.chest_z)
    if marker_block != "minecraft:diamond_block":
        raise SystemExit(f"FAIL: expected minecraft:diamond_block at marker, got {marker_block}")
    if chest_block != "minecraft:chest":
        raise SystemExit(f"FAIL: expected minecraft:chest at chest pos, got {chest_block}")

    matching_bes = [
        be
        for be in chunk_nbt.get("block_entities", [])
        if be.get("x") == args.chest_x and be.get("y") == args.chest_y and be.get("z") == args.chest_z
    ]
    if len(matching_bes) != 1:
        raise SystemExit(
            f"FAIL: expected exactly 1 BlockEntity at ({args.chest_x},{args.chest_y},{args.chest_z}), found {len(matching_bes)}"
        )
    chest_be = matching_bes[0]
    chest_be_id = chest_be.get("id")
    if chest_be_id != "minecraft:chest":
        raise SystemExit(f"FAIL: expected chest BlockEntity id minecraft:chest, got {chest_be_id}")

    chest_items = [
        {"slot": it.get("Slot"), "id": it.get("id"), "count": it.get("count", it.get("Count"))}
        for it in chest_be.get("Items", [])
    ]
    expected_chest_items = [
        {
            "slot": args.expected_chest_item_slot,
            "id": args.expected_chest_item_id,
            "count": args.expected_chest_item_count,
        }
    ]
    if chest_items != expected_chest_items:
        raise SystemExit(
            f"FAIL: expected exact chest items {expected_chest_items}, got {chest_items}"
        )

    result = {
        "status": "PASS",
        "server_dir": os.path.abspath(args.server_dir),
        "server_dir_inode": os.stat(args.server_dir).st_ino,
        "player_uuid": uid,
        "player_dat_path": os.path.relpath(pdat, args.server_dir),
        "player_data_version": player_dv,
        "player_dimension": player_dim,
        "player_pos": player_pos,
        "player_inventory": inv_summary,
        "overworld_mca_path": os.path.relpath(mca, args.server_dir),
        "anvil_compression_id": comp_type,
        "chunk_data_version": chunk_dv,
        "chunk_xpos": chunk_xpos,
        "chunk_zpos": chunk_zpos,
        "marker_block": {"pos": [args.marker_x, args.marker_y, args.marker_z], "block": marker_block},
        "chest_block": {
            "pos": [args.chest_x, args.chest_y, args.chest_z],
            "block": chest_block,
            "block_entity_id": chest_be_id,
            "items": chest_items,
        },
    }
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
