#!/usr/bin/env python3
"""Automated positive + negative controls test suite for Phase 0A-R1 verifiers.

Reproduces every single false-positive defect reported in GPT 6.3 Astra's
PR #2 review (plus baseline positive & security controls) and proves that the
hardened Phase 0A-R1 scripts reject every single faulty case with non-zero exit.
"""

import argparse
import gzip
import hashlib
import json
import os
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import uuid
import zlib


SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
VERIFY_NBT = os.path.join(SCRIPT_DIR, "verify_nbt_and_anvil.py")
TEST_CLIENT = os.path.join(SCRIPT_DIR, "mc26_2_test_client.py")
VERIFY_SH = os.path.join(SCRIPT_DIR, "run_phase0a_verify.sh")


# --- Minimal NBT writer for deterministic synthetic world/player fixtures ---

def nbt_str(s: str) -> bytes:
    b = s.encode("utf-8")
    return struct.pack(">H", len(b)) + b


def write_tag(tag_type: int, name: str | None, payload: bytes) -> bytes:
    head = struct.pack(">B", tag_type)
    if name is not None:
        head += nbt_str(name)
    return head + payload


def encode_nbt_payload(val) -> tuple[int, bytes]:
    kind = val[0]
    data = val[1]
    if kind == "byte":
        return 1, struct.pack(">b", data)
    if kind == "int":
        return 3, struct.pack(">i", data)
    if kind == "double":
        return 6, struct.pack(">d", data)
    if kind == "str":
        return 8, nbt_str(data)
    if kind == "int_array":
        return 11, struct.pack(f">i{len(data)}i", len(data), *data)
    if kind == "long_array":
        return 12, struct.pack(f">i{len(data)}q", len(data), *data)
    if kind == "list":
        elem_kind, items = data
        elem_type_map = {"byte": 1, "int": 3, "double": 6, "str": 8, "compound": 10}
        et = elem_type_map[elem_kind]
        body = bytearray(struct.pack(">Bi", et, len(items)))
        for item in items:
            _, p = encode_nbt_payload((elem_kind, item))
            body.extend(p)
        return 9, bytes(body)
    if kind == "compound":
        body = bytearray()
        for k, v in data.items():
            t, p = encode_nbt_payload(v)
            body.extend(write_tag(t, k, p))
        body.append(0)
        return 10, bytes(body)
    raise ValueError(f"Unsupported kind: {kind}")


def encode_root_compound(mapping: dict) -> bytes:
    t, p = encode_nbt_payload(("compound", mapping))
    return write_tag(t, "", p)


def offline_uuid_obj(username: str) -> uuid.UUID:
    raw = bytearray(hashlib.md5(f"OfflinePlayer:{username}".encode("utf-8")).digest())
    raw[6] = (raw[6] & 0x0F) | 0x30
    raw[8] = (raw[8] & 0x3F) | 0x80
    return uuid.UUID(bytes=bytes(raw))


def build_block_states_section(marker_block: str = "minecraft:diamond_block", chest_block: str = "minecraft:chest") -> dict:
    # Section Y=6 covers world Y in [96..111]; local y=4 -> world y=100
    # Index = (ly << 8) | (lz << 4) | lx
    palette = [
        {"Name": ("str", "minecraft:air")},
        {"Name": ("str", marker_block)},
        {"Name": ("str", chest_block)},
    ]
    bits = 4
    vals_per_long = 64 // bits  # 16
    num_longs = (4096 + vals_per_long - 1) // vals_per_long
    longs = [0] * num_longs

    def set_block(lx: int, ly: int, lz: int, p_idx: int) -> None:
        idx = (ly << 8) | (lz << 4) | lx
        li = idx // vals_per_long
        bo = (idx % vals_per_long) * bits
        longs[li] |= (p_idx & 0xF) << bo

    set_block(10, 4, 10, 1)  # (10, 100, 10)
    set_block(11, 4, 10, 2)  # (11, 100, 10)

    # Convert unsigned 64-bit ints to signed int64 for NBT TAG_Long_Array
    signed_longs = [v - (1 << 64) if v >= (1 << 63) else v for v in longs]
    return {
        "Y": ("byte", 6),
        "block_states": (
            "compound",
            {
                "palette": ("list", ("compound", palette)),
                "data": ("long_array", signed_longs),
            },
        ),
    }


def write_synthetic_server_dir(
    root: str,
    *,
    username: str = "HotcocoTest0A",
    player_dv: int = 4903,
    player_pos: list[float] | None = None,
    player_dim: str = "minecraft:overworld",
    player_inv: list[dict] | None = None,
    chunk_dv: int = 4903,
    chunk_xpos: int = 0,
    chunk_zpos: int = 0,
    anvil_comp_id: int = 2,
    marker_block: str = "minecraft:diamond_block",
    chest_block: str = "minecraft:chest",
    chest_be_id: str = "minecraft:chest",
    chest_items: list[dict] | None = None,
) -> None:
    if player_pos is None:
        player_pos = [10.5, 101.0, 10.5]
    if player_inv is None:
        player_inv = [{"Slot": ("byte", 0), "id": ("str", "minecraft:golden_apple"), "count": ("int", 7)}]
    if chest_items is None:
        chest_items = [{"Slot": ("byte", 0), "id": ("str", "minecraft:emerald"), "count": ("int", 13)}]

    u = offline_uuid_obj(username)
    uid_ints = list(struct.unpack(">4i", u.bytes))

    pdir = os.path.join(root, "world", "players", "data")
    rdir = os.path.join(root, "world", "dimensions", "minecraft", "overworld", "region")
    os.makedirs(pdir, exist_ok=True)
    os.makedirs(rdir, exist_ok=True)

    p_nbt = encode_root_compound(
        {
            "DataVersion": ("int", player_dv),
            "UUID": ("int_array", uid_ints),
            "Dimension": ("str", player_dim),
            "Pos": ("list", ("double", player_pos)),
            "Inventory": ("list", ("compound", player_inv)),
        }
    )
    with gzip.open(os.path.join(pdir, f"{u}.dat"), "wb") as f:
        f.write(p_nbt)

    c_nbt = encode_root_compound(
        {
            "DataVersion": ("int", chunk_dv),
            "xPos": ("int", chunk_xpos),
            "zPos": ("int", chunk_zpos),
            "yPos": ("int", -4),
            "Status": ("str", "minecraft:full"),
            "sections": ("list", ("compound", [build_block_states_section(marker_block, chest_block)])),
            "block_entities": (
                "list",
                (
                    "compound",
                    [
                        {
                            "id": ("str", chest_be_id),
                            "x": ("int", 11),
                            "y": ("int", 100),
                            "z": ("int", 10),
                            "Items": ("list", ("compound", chest_items)),
                        }
                    ],
                ),
            ),
        }
    )
    if anvil_comp_id == 2:
        payload = zlib.compress(c_nbt)
    else:
        payload = c_nbt

    body = struct.pack(">IB", len(payload) + 1, anvil_comp_id) + payload
    sectors = (len(body) + 4095) // 4096
    padded_body = body + b"\x00" * (sectors * 4096 - len(body))

    locations = bytearray(4096)
    struct.pack_into(">I", locations, 0, (2 << 8) | sectors)
    timestamps = bytes(4096)
    with open(os.path.join(rdir, "r.0.0.mca"), "wb") as f:
        f.write(locations)
        f.write(timestamps)
        f.write(padded_body)


# --- Minimal mock MC 26.2 server for client unexpected-EOF & wrong-item-ID controls ---

def encode_varint(val: int) -> bytes:
    if val < 0:
        val += 1 << 32
    out = bytearray()
    while True:
        b = val & 0x7F
        val >>= 7
        if val:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def send_mc_pkt(sock: socket.socket, pid: int, payload: bytes = b"") -> None:
    inner = encode_varint(pid) + payload
    sock.sendall(encode_varint(len(inner)) + inner)


def recv_mc_pkt(sock: socket.socket) -> tuple[int, bytes]:
    def read_vi():
        num = 0
        for shift in range(0, 35, 7):
            b = sock.recv(1)[0]
            num |= (b & 0x7F) << shift
            if not (b & 0x80):
                return num
        raise ValueError("vi")

    length = read_vi()
    buf = bytearray()
    while len(buf) < length:
        c = sock.recv(length - len(buf))
        if not c:
            raise EOFError()
        buf.extend(c)
    # decode pid
    pid = buf[0]
    return pid, bytes(buf[1:])


def run_mock_eof_client_test(tmpdir: str, mode: str) -> subprocess.CompletedProcess:
    """mode='eof_after_ready' drops connection right after READY; mode='wrong_item_id' sends item_id=123 then stops cleanly."""
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", 0))
    port = srv.getsockname()[1]
    srv.listen(1)

    ready_file = os.path.join(tmpdir, f"ready_{mode}")
    stop_file = os.path.join(tmpdir, f"stop_{mode}")

    def server_thread():
        conn, _ = srv.accept()
        conn.settimeout(5.0)
        try:
            recv_mc_pkt(conn)  # Handshake
            recv_mc_pkt(conn)  # Login Start
            send_mc_pkt(conn, 0x02, b"\x00" * 16 + b"\x01A\x00")  # Login Finished
            recv_mc_pkt(conn)  # Login Ack
            recv_mc_pkt(conn)  # Client Info
            send_mc_pkt(conn, 0x03)  # Finish Configuration
            recv_mc_pkt(conn)  # Ack Finish Config
            send_mc_pkt(conn, 0x31, b"\x00")  # Play Login
            send_mc_pkt(conn, 0x48, encode_varint(1))  # Player Position (triggers READY)
            recv_mc_pkt(conn)  # Accept Teleportation
            # Wait briefly until client creates ready_file
            for _ in range(50):
                if os.path.exists(ready_file):
                    break
                time.sleep(0.05)
            if mode == "eof_after_ready":
                # Drop TCP socket unexpectedly BEFORE stop_file exists
                conn.close()
                return
            elif mode == "wrong_item_id":
                # Send Container Set Content (0x12): win_id=0, state_id=1, slot_count=46, 36 empty slots, slot36 count=7 item_id=123
                payload = (
                    encode_varint(0)
                    + encode_varint(1)
                    + encode_varint(46)
                    + (b"\x00" * 36)
                    + encode_varint(7)
                    + encode_varint(123)
                    + (b"\x00" * 10)
                )
                send_mc_pkt(conn, 0x12, payload)
                time.sleep(0.2)
                open(stop_file, "w").close()
                time.sleep(0.5)
        except Exception:
            pass
        finally:
            try:
                conn.close()
            except Exception:
                pass
            srv.close()

    t = threading.Thread(target=server_thread, daemon=True)
    t.start()
    cmd = [
        sys.executable,
        TEST_CLIENT,
        "--host",
        "127.0.0.1",
        "--port",
        str(port),
        "--ready-file",
        ready_file,
        "--stop-file",
        stop_file,
        "--max-hold-sec",
        "5",
    ]
    if mode == "wrong_item_id":
        cmd += ["--expect-hotbar0-count", "7", "--expect-hotbar0-item-id", "1014"]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    t.join(timeout=3.0)
    return proc


def run_bash_lib_case(bash_snippet: str) -> subprocess.CompletedProcess:
    script = f'set -euo pipefail\nHOTCOCO_VERIFY_LIB_ONLY=1 source "{VERIFY_SH}"\n{bash_snippet}\n'
    return subprocess.run(["bash", "-c", script], capture_output=True, text=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-json", default="")
    args = ap.parse_args()

    results = []
    all_ok = True

    def record(name: str, expect_pass: bool, proc: subprocess.CompletedProcess) -> None:
        nonlocal all_ok
        actual_pass = proc.returncode == 0
        ok = actual_pass == expect_pass
        if not ok:
            all_ok = False
        snippet = (proc.stderr.strip() or proc.stdout.strip()).splitlines()
        msg = snippet[-1] if snippet else ""
        results.append(
            {
                "case": name,
                "expected": "PASS" if expect_pass else "FAIL_REJECTED",
                "actual": "PASS" if actual_pass else f"REJECTED(rc={proc.returncode})",
                "control_ok": ok,
                "diagnostic": msg[:220],
            }
        )

    with tempfile.TemporaryDirectory(prefix="hotcoco-phase0a-controls-") as td:
        # 1. Positive control: valid synthetic world & player
        d_ok = os.path.join(td, "valid")
        write_synthetic_server_dir(d_ok)
        record(
            "01_positive_valid_world_and_player",
            True,
            subprocess.run([sys.executable, VERIFY_NBT, "--server-dir", d_ok], capture_output=True, text=True),
        )

        # 2-3. Bash log helper controls (reproducing Astra's ! grep false-positives)
        log_err = os.path.join(td, "has_error.log")
        with open(log_err, "w", encoding="utf-8") as f:
            f.write("[12:00:00 INFO]: boot\n[12:00:01 ERROR]: Boom\n")
        record("02_neg_log_contains_ERROR", False, run_bash_lib_case(f'assert_no_error_logs "{log_err}"'))
        record(
            "03_neg_log_file_missing",
            False,
            run_bash_lib_case(f'assert_no_error_logs "{os.path.join(td, "does_not_exist.log")}"'),
        )

        # 4. Bash session check: item_registry_id=123 instead of 1014
        good_con = os.path.join(td, "good.console.log")
        with open(good_con, "w", encoding="utf-8") as f:
            f.write(
                "[12:00:00 INFO]: [bootstrap] Loading Folia 26.2-DEV-HEAD@acf6733 (1970-01-01T00:00:00Z)\n"
                "[12:00:00 INFO]: [PluginInitializerManager] Initialized 0 plugins\n"
                "[12:00:01 INFO]: HotcocoTest0A[/127.0.0.1:40000] logged in with entity id 1 at ([minecraft:overworld]10.5, 101.0, 10.5)\n"
                "[12:00:01 INFO]: Found 1 matching item(s) on player HotcocoTest0A\n"
                "[12:00:01 INFO]: Could not set the block\n"
                "[12:00:01 INFO]: Could not set the block\n"
            )
        bad_cli = os.path.join(td, "bad_item_id.client.log")
        with open(bad_cli, "w", encoding="utf-8") as f:
            f.write("[client] Live container(0) state=1 slots=46 hotbar0(slot36): count=7 item_registry_id=123\n")
        record(
            "04_neg_bash_live_item_registry_id_123",
            False,
            run_bash_lib_case(f'assert_verify_session_logs "{good_con}" "{bad_cli}" "HotcocoTest0A" "1014"'),
        )

        # 5-6. Client live protocol controls: unexpected EOF after READY & wrong item_id=123
        record("05_neg_client_unexpected_eof_after_ready", False, run_mock_eof_client_test(td, "eof_after_ready"))
        record("06_neg_client_live_item_registry_id_123", False, run_mock_eof_client_test(td, "wrong_item_id"))

        # 7-17. Offline NBT & Anvil negative controls (all 6 Astra false-positives + 4 existing + ID 127)
        nbt_mutations = [
            ("07_neg_player_dataversion_4902", {"player_dv": 4902}),
            ("08_neg_chunk_dataversion_4902", {"chunk_dv": 4902}),
            (
                "09_neg_golden_apple_moved_to_slot_5",
                {"player_inv": [{"Slot": ("byte", 5), "id": ("str", "minecraft:golden_apple"), "count": ("int", 7)}]},
            ),
            (
                "10_neg_extra_golden_apple_stack_in_inventory",
                {
                    "player_inv": [
                        {"Slot": ("byte", 0), "id": ("str", "minecraft:golden_apple"), "count": ("int", 7)},
                        {"Slot": ("byte", 1), "id": ("str", "minecraft:golden_apple"), "count": ("int", 3)},
                    ]
                },
            ),
            (
                "11_neg_chest_emerald_moved_to_slot_2",
                {"chest_items": [{"Slot": ("byte", 2), "id": ("str", "minecraft:emerald"), "count": ("int", 13)}]},
            ),
            (
                "12_neg_extra_chest_item_stack",
                {
                    "chest_items": [
                        {"Slot": ("byte", 0), "id": ("str", "minecraft:emerald"), "count": ("int", 13)},
                        {"Slot": ("byte", 1), "id": ("str", "minecraft:diamond"), "count": ("int", 1)},
                    ]
                },
            ),
            ("13_neg_chest_block_entity_id_barrel", {"chest_be_id": "minecraft:barrel"}),
            ("14_neg_chunk_xpos_changed_to_1", {"chunk_xpos": 1}),
            (
                "15_neg_golden_apple_wrong_count_6",
                {"player_inv": [{"Slot": ("byte", 0), "id": ("str", "minecraft:golden_apple"), "count": ("int", 6)}]},
            ),
            (
                "16_neg_emerald_wrong_count_12",
                {"chest_items": [{"Slot": ("byte", 0), "id": ("str", "minecraft:emerald"), "count": ("int", 12)}]},
            ),
            ("17_neg_diamond_block_missing", {"marker_block": "minecraft:stone"}),
            ("18_neg_player_pos_offset", {"player_pos": [12.5, 101.0, 10.5]}),
            ("19_neg_anvil_custom_compression_id_127", {"anvil_comp_id": 127}),
        ]
        for cname, kwargs in nbt_mutations:
            mdir = os.path.join(td, cname)
            write_synthetic_server_dir(mdir, **kwargs)
            record(
                cname,
                False,
                subprocess.run([sys.executable, VERIFY_NBT, "--server-dir", mdir], capture_output=True, text=True),
            )

        # 20. JAR SHA-256 mismatch rejection
        fake_jar = os.path.join(td, "fake.jar")
        with open(fake_jar, "wb") as f:
            f.write(b"not-baseline-U")
        record(
            "20_neg_jar_sha256_mismatch",
            False,
            run_bash_lib_case(
                f'verify_file_sha256 "{fake_jar}" "0b9026c1dabf8da468c660b7b86901d57699b2772b0bb3ebc84e3ff79a39bdb7" "test-jar"'
            ),
        )

        # 21. Refusal to destructively overwrite existing non-empty sandbox root
        nonempty = os.path.join(td, "nonempty_sandbox")
        os.makedirs(nonempty, exist_ok=True)
        with open(os.path.join(nonempty, "prior.txt"), "w") as f:
            f.write("keep me")
        record(
            "21_neg_refuse_overwrite_nonempty_sandbox",
            False,
            subprocess.run(["bash", VERIFY_SH, fake_jar, nonempty, "25575"], capture_output=True, text=True),
        )

    summary = {
        "total_controls": len(results),
        "passed_controls": sum(1 for r in results if r["control_ok"]),
        "all_controls_passed": all_ok,
        "cases": results,
    }
    text = json.dumps(summary, indent=2, ensure_ascii=False)
    print(text)
    if args.out_json:
        with open(args.out_json, "w", encoding="utf-8") as f:
            f.write(text + "\n")
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
