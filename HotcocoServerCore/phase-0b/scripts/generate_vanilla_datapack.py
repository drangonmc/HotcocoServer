#!/usr/bin/env python3
"""Generate deterministic Vanilla 26.2 GameTest datapack (pack_format [107, 1], Phase 0B-R1 hardened).

Produces three structures matching Candidate T's circuit topology AND embedding an explicit
Vanilla TestBlockMode.LOG proof of input redstone wire energization (closing B1):
  - hotcoco:repeater_signal (positive control):
      floor (0..4, 0, 0..2): minecraft:stone
      (0, 1, 0): minecraft:test_block[mode=start] (message="HOTCOCO_START_TRIGGERED")
      (1, 1, 0): minecraft:redstone_wire (primary input wire)
      (1, 1, 1): minecraft:redstone_wire (LOG tap wire; ONLY reachable via (1, 1, 0), NOT adjacent to START!)
      (1, 1, 2): minecraft:test_block[mode=log] (message="HOTCOCO_INPUT_WIRE_ACTIVATED")
      (2, 1, 0): minecraft:repeater[facing=west,delay=1]
      (3, 1, 0): minecraft:redstone_wire
      (4, 1, 0): minecraft:test_block[mode=accept]
  - hotcoco:repeater_broken (negative control):
      IDENTICAL except (2, 1, 0) is minecraft:air (input wire STILL powers LOG -> proves real input!).
  - hotcoco:repeater_no_input (live B1 infrastructure-failure adversarial control):
      BOTH (1, 1, 0) AND (2, 1, 0) are minecraft:air -> LOG never fires -> MUST be classified
      INFRASTRUCTURE_FAILURE, NEVER FAIL_BROKEN_CIRCUIT_REJECTED!
"""

import argparse
import gzip
import json
import os
import struct
import sys


def nbt_str(s: str) -> bytes:
    b = s.encode("utf-8")
    return struct.pack(">H", len(b)) + b


def write_tag(tag_type: int, name: str | None, payload: bytes) -> bytes:
    head = struct.pack(">B", tag_type)
    if name is not None:
        head += nbt_str(name)
    return head + payload


def encode_payload(val) -> tuple[int, bytes]:
    kind, data = val
    if kind == "byte":
        return 1, struct.pack(">b", data)
    if kind == "int":
        return 3, struct.pack(">i", data)
    if kind == "str":
        return 8, nbt_str(data)
    if kind == "list":
        elem_kind, items = data
        et_map = {"byte": 1, "int": 3, "str": 8, "compound": 10}
        et = et_map[elem_kind]
        buf = bytearray(struct.pack(">Bi", et, len(items)))
        for item in items:
            _, p = encode_payload((elem_kind, item))
            buf.extend(p)
        return 9, bytes(buf)
    if kind == "compound":
        buf = bytearray()
        for k, v in data.items():
            t, p = encode_payload(v)
            buf.extend(write_tag(t, k, p))
        buf.append(0)
        return 10, bytes(buf)
    raise ValueError(f"Unsupported NBT kind: {kind}")


def encode_root(mapping: dict) -> bytes:
    t, p = encode_payload(("compound", mapping))
    return write_tag(t, "", p)


def build_structure_nbt(include_input_wire: bool, include_repeater: bool) -> bytes:
    palette = [
        {"Name": ("str", "minecraft:stone")},  # 0
        {"Name": ("str", "minecraft:air")},  # 1
        {
            "Name": ("str", "minecraft:test_block"),
            "Properties": ("compound", {"mode": ("str", "start")}),
        },  # 2
        {"Name": ("str", "minecraft:redstone_wire")},  # 3
        {
            "Name": ("str", "minecraft:repeater"),
            "Properties": (
                "compound",
                {
                    "delay": ("str", "1"),
                    "facing": ("str", "west"),
                    "locked": ("str", "false"),
                    "powered": ("str", "false"),
                },
            ),
        },  # 4
        {
            "Name": ("str", "minecraft:test_block"),
            "Properties": ("compound", {"mode": ("str", "accept")}),
        },  # 5
        {
            "Name": ("str", "minecraft:test_block"),
            "Properties": ("compound", {"mode": ("str", "log")}),
        },  # 6
    ]

    blocks = []
    # Full solid stone floor at y=0, x=0..4, z=0..2 (symmetric under all 4 rotations)
    for x in range(5):
        for z in range(3):
            blocks.append({"pos": ("list", ("int", [x, 0, z])), "state": ("int", 0)})

    # y=1 main circuit line (z=0) + input-wire activation LOG tap (z=1..2)
    blocks.append(
        {
            "pos": ("list", ("int", [0, 1, 0])),
            "state": ("int", 2),
            "nbt": (
                "compound",
                {
                    "id": ("str", "minecraft:test_block"),
                    "mode": ("str", "start"),
                    "message": ("str", "HOTCOCO_START_TRIGGERED"),
                    "powered": ("byte", 0),
                },
            ),
        }
    )
    blocks.append(
        {
            "pos": ("list", ("int", [1, 1, 0])),
            "state": ("int", 3 if include_input_wire else 1),
        }
    )
    # LOG tap branch: (1,1,1) wire -> (1,1,2) test_block[mode=log]; diagonally separated from START (0,1,0)
    blocks.append({"pos": ("list", ("int", [1, 1, 1])), "state": ("int", 3)})
    blocks.append(
        {
            "pos": ("list", ("int", [1, 1, 2])),
            "state": ("int", 6),
            "nbt": (
                "compound",
                {
                    "id": ("str", "minecraft:test_block"),
                    "mode": ("str", "log"),
                    "message": ("str", "HOTCOCO_INPUT_WIRE_ACTIVATED"),
                    "powered": ("byte", 0),
                },
            ),
        }
    )
    blocks.append(
        {
            "pos": ("list", ("int", [2, 1, 0])),
            "state": ("int", 4 if include_repeater else 1),
        }
    )
    blocks.append({"pos": ("list", ("int", [3, 1, 0])), "state": ("int", 3)})
    blocks.append(
        {
            "pos": ("list", ("int", [4, 1, 0])),
            "state": ("int", 5),
            "nbt": (
                "compound",
                {
                    "id": ("str", "minecraft:test_block"),
                    "mode": ("str", "accept"),
                    "message": ("str", ""),
                    "powered": ("byte", 0),
                },
            ),
        }
    )

    root = {
        "DataVersion": ("int", 4903),
        "size": ("list", ("int", [5, 2, 3])),
        "palette": ("list", ("compound", palette)),
        "blocks": ("list", ("compound", blocks)),
        "entities": ("list", ("compound", [])),
    }
    return encode_root(root)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--packs-root", required=True, help="Directory passed to Vanilla --packs")
    args = ap.parse_args()

    pack_dir = os.path.join(args.packs_root, "hotcoco-phase0b")
    struct_dir = os.path.join(pack_dir, "data", "hotcoco", "structure")
    inst_dir = os.path.join(pack_dir, "data", "hotcoco", "test_instance")
    os.makedirs(struct_dir, exist_ok=True)
    os.makedirs(inst_dir, exist_ok=True)

    mcmeta = {
        "pack": {
            "description": "HotcocoServerCore Phase 0B-R1 Vanilla 26.2 positive, negative & no-input controls",
            "min_format": [107, 1],
            "max_format": [107, 1],
        }
    }
    with open(os.path.join(pack_dir, "pack.mcmeta"), "w", encoding="utf-8") as f:
        json.dump(mcmeta, f, indent=2)
        f.write("\n")

    specs = [
        ("repeater_signal", True, True),
        ("repeater_broken", True, False),
        ("repeater_no_input", False, False),
    ]
    for name, has_in, has_rep in specs:
        nbt_bytes = build_structure_nbt(include_input_wire=has_in, include_repeater=has_rep)
        with gzip.GzipFile(os.path.join(struct_dir, f"{name}.nbt"), "wb", mtime=0) as f:
            f.write(nbt_bytes)
        inst = {
            "type": "minecraft:block_based",
            "environment": "minecraft:default",
            "max_ticks": 16,
            "setup_ticks": 2,
            "structure": f"hotcoco:{name}",
            "required": True,
        }
        with open(os.path.join(inst_dir, f"{name}.json"), "w", encoding="utf-8") as f:
            json.dump(inst, f, indent=2)
            f.write("\n")

    print(f"Generated Vanilla 26.2 GameTest datapack (3 structures: signal, broken, no_input) in {pack_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
