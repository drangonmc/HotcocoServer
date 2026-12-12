#!/usr/bin/env python3
"""Minimal Minecraft Java Edition 26.2 (Protocol 776) offline loopback test client.

Purpose: Phase 0A isolated verification ONLY. Connects strictly to 127.0.0.1,
completes Handshake -> Login (offline) -> Configuration -> Play, responds to
KeepAlive/Ping/Teleport, signals readiness via a marker file, stays connected
until told to disconnect via a stop-flag file, and verifies live container state
when requested.

Exit codes (fail-closed):
  0 - Clean stop requested via --stop-file, PLAY + Position confirmed, and all
      requested live inventory assertions passed.
  2 - Server disconnected during Login.
  3 - Server disconnected during Configuration.
  4 - Server sent Play Disconnect packet.
  5 - Failed to reach PLAY + Position confirmation.
  6 - Unexpected EOF / socket drop before --stop-file was signaled.
  7 - Timed out waiting for --stop-file.
  8 - Live container(0) hotbar0(slot36) assertion failed.
"""

import argparse
import hashlib
import os
import socket
import struct
import sys
import time
import uuid
import zlib

PROTOCOL_VERSION = 776


def offline_uuid(username: str) -> uuid.UUID:
    raw = bytearray(hashlib.md5(f"OfflinePlayer:{username}".encode("utf-8")).digest())
    raw[6] = (raw[6] & 0x0F) | 0x30
    raw[8] = (raw[8] & 0x3F) | 0x80
    return uuid.UUID(bytes=bytes(raw))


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


def encode_string(s: str) -> bytes:
    data = s.encode("utf-8")
    return encode_varint(len(data)) + data


def read_exact(sock: socket.socket, n: int) -> bytes:
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise EOFError("Socket closed by server")
        buf.extend(chunk)
    return bytes(buf)


def read_varint_sock(sock: socket.socket) -> int:
    num = 0
    for shift in range(0, 35, 7):
        b = read_exact(sock, 1)[0]
        num |= (b & 0x7F) << shift
        if not (b & 0x80):
            if num >= (1 << 31):
                num -= 1 << 32
            return num
    raise ValueError("VarInt too big")


def decode_varint_bytes(data: bytes, offset: int = 0) -> tuple[int, int]:
    num = 0
    for i in range(5):
        b = data[offset + i]
        num |= (b & 0x7F) << (7 * i)
        if not (b & 0x80):
            if num >= (1 << 31):
                num -= 1 << 32
            return num, offset + i + 1
    raise ValueError("VarInt too big")


class MCConnection:
    def __init__(self, host: str, port: int, timeout: float = 20.0):
        if host not in ("127.0.0.1", "localhost", "::1"):
            raise ValueError(f"Refusing non-loopback host: {host}")
        self.sock = socket.create_connection((host, port), timeout=timeout)
        self.sock.settimeout(timeout)
        self.compression_threshold = -1

    def send_packet(self, packet_id: int, payload: bytes = b"") -> None:
        inner = encode_varint(packet_id) + payload
        if self.compression_threshold >= 0:
            if len(inner) >= self.compression_threshold:
                compressed = zlib.compress(inner)
                frame = encode_varint(len(inner)) + compressed
            else:
                frame = encode_varint(0) + inner
        else:
            frame = inner
        self.sock.sendall(encode_varint(len(frame)) + frame)

    def recv_packet(self) -> tuple[int, bytes]:
        frame_len = read_varint_sock(self.sock)
        frame = read_exact(self.sock, frame_len)
        if self.compression_threshold >= 0:
            data_len, off = decode_varint_bytes(frame, 0)
            if data_len == 0:
                inner = frame[off:]
            else:
                inner = zlib.decompress(frame[off:])
        else:
            inner = frame
        pid, off = decode_varint_bytes(inner, 0)
        return pid, inner[off:]

    def close(self) -> None:
        try:
            self.sock.close()
        except OSError:
            pass


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, required=True)
    ap.add_argument("--username", default="HotcocoTest0A")
    ap.add_argument("--ready-file", required=True)
    ap.add_argument("--stop-file", required=True)
    ap.add_argument("--max-hold-sec", type=float, default=45.0)
    ap.add_argument("--expect-hotbar0-count", type=int, default=-1)
    ap.add_argument("--expect-hotbar0-item-id", type=int, default=-1)
    args = ap.parse_args()

    player_uuid = offline_uuid(args.username)
    print(f"[client] Connecting to {args.host}:{args.port} as {args.username} ({player_uuid})", flush=True)
    conn = MCConnection(args.host, args.port, timeout=20.0)
    try:
        # 1. Handshake (0x00, next_state=2 LOGIN)
        hs = (
            encode_varint(PROTOCOL_VERSION)
            + encode_string(args.host)
            + struct.pack(">H", args.port)
            + encode_varint(2)
        )
        conn.send_packet(0x00, hs)

        # 2. Login Start (SERVERBOUND_HELLO 0x00: username + UUID)
        conn.send_packet(0x00, encode_string(args.username) + player_uuid.bytes)

        # Login loop
        while True:
            pid, payload = conn.recv_packet()
            if pid == 0x00:  # CLIENTBOUND_LOGIN_DISCONNECT
                print(f"[client] Login disconnected: {payload!r}", file=sys.stderr, flush=True)
                return 2
            elif pid == 0x03:  # CLIENTBOUND_LOGIN_COMPRESSION
                threshold, _ = decode_varint_bytes(payload, 0)
                conn.compression_threshold = threshold
                print(f"[client] Compression threshold set to {threshold}", flush=True)
            elif pid == 0x02:  # CLIENTBOUND_LOGIN_FINISHED
                print("[client] Login finished; sending Login Acknowledged (0x03)", flush=True)
                conn.send_packet(0x03)
                break
            else:
                print(f"[client] Ignoring login packet 0x{pid:02x}", flush=True)

        # 3. Configuration loop
        # Send Client Information (0x00)
        client_info = (
            encode_string("en_us")
            + struct.pack(">b", 4)  # view distance
            + encode_varint(0)  # chat mode: full
            + struct.pack(">?", True)  # chat colors
            + struct.pack(">B", 0x7F)  # displayed skin parts
            + encode_varint(1)  # main hand: right
            + struct.pack(">?", False)  # text filtering
            + struct.pack(">?", True)  # allow server listings
            + encode_varint(0)  # particle status: all
        )
        conn.send_packet(0x00, client_info)

        while True:
            pid, payload = conn.recv_packet()
            if pid == 0x02:  # CLIENTBOUND_DISCONNECT
                print(f"[client] Config disconnect: {payload!r}", file=sys.stderr, flush=True)
                return 3
            elif pid == 0x04:  # CLIENTBOUND_KEEP_ALIVE
                conn.send_packet(0x04, payload[:8])
            elif pid == 0x05:  # CLIENTBOUND_PING
                conn.send_packet(0x05, payload[:4])
            elif pid == 0x0E:  # CLIENTBOUND_SELECT_KNOWN_PACKS
                conn.send_packet(0x07, encode_varint(0))
            elif pid == 0x03:  # CLIENTBOUND_FINISH_CONFIGURATION
                print("[client] Finish Configuration received; acking (0x03)", flush=True)
                conn.send_packet(0x03)
                break

        # 4. Play loop
        conn.sock.settimeout(0.5)
        entered_play = False
        position_acked = False
        clean_stop = False
        observed_hotbar0: tuple[int, int | None] | None = None
        container_parse_error = False
        deadline = time.monotonic() + args.max_hold_sec

        while time.monotonic() < deadline:
            if entered_play and os.path.exists(args.stop_file):
                clean_stop = True
                print("[client] Stop flag detected; disconnecting cleanly", flush=True)
                break
            try:
                pid, payload = conn.recv_packet()
            except socket.timeout:
                continue
            except EOFError:
                if entered_play and os.path.exists(args.stop_file):
                    clean_stop = True
                    print("[client] Stop flag detected at EOF; disconnecting cleanly", flush=True)
                    break
                print(
                    "[client] ERROR: Server unexpectedly closed connection before stop flag!",
                    file=sys.stderr,
                    flush=True,
                )
                return 6

            if pid == 0x31:  # CLIENTBOUND_LOGIN (Play)
                entered_play = True
                print("[client] Entered PLAY state!", flush=True)
            elif pid == 0x48:  # CLIENTBOUND_PLAYER_POSITION
                tp_id, _ = decode_varint_bytes(payload, 0)
                conn.send_packet(0x00, encode_varint(tp_id))  # SERVERBOUND_ACCEPT_TELEPORTATION
                if not position_acked:
                    position_acked = True
                    with open(args.ready_file, "w", encoding="utf-8") as rf:
                        rf.write(f"READY {args.username} {player_uuid}\n")
                    print(f"[client] Position confirmed (tp_id={tp_id}); wrote {args.ready_file}", flush=True)
            elif pid == 0x2C:  # CLIENTBOUND_KEEP_ALIVE
                conn.send_packet(0x1C, payload[:8])
            elif pid == 0x3D:  # CLIENTBOUND_PING
                conn.send_packet(0x2D, payload[:4])
            elif pid == 0x12:  # CLIENTBOUND_CONTAINER_SET_CONTENT
                try:
                    win_id, off = decode_varint_bytes(payload, 0)
                    state_id, off = decode_varint_bytes(payload, off)
                    slot_count, off = decode_varint_bytes(payload, off)
                    if win_id == 0:
                        if slot_count < 37 or len(payload) < off + 37:
                            raise ValueError(
                                f"Truncated or short container(0) payload (slots={slot_count}, remaining={len(payload) - off})"
                            )
                        if payload[off : off + 36] != b"\x00" * 36:
                            observed_hotbar0 = None
                            print(
                                f"[client] Live container(0) state={state_id} slots={slot_count}: non-empty slot(s) detected in slots 0..35",
                                flush=True,
                            )
                        else:
                            s36_count, off2 = decode_varint_bytes(payload, off + 36)
                            if s36_count > 0:
                                s36_item_id, _ = decode_varint_bytes(payload, off2)
                                observed_hotbar0 = (s36_count, s36_item_id)
                                print(
                                    f"[client] Live container(0) state={state_id} slots={slot_count} hotbar0(slot36): count={s36_count} item_registry_id={s36_item_id}",
                                    flush=True,
                                )
                            else:
                                observed_hotbar0 = (0, None)
                                print(
                                    f"[client] Live container(0) state={state_id} slots={slot_count} hotbar0(slot36): empty",
                                    flush=True,
                                )
                except Exception as exc:
                    observed_hotbar0 = None
                    container_parse_error = True
                    print(f"[client] ERROR: Container(0x12) parse error: {exc}", file=sys.stderr, flush=True)
            elif pid == 0x20:  # CLIENTBOUND_DISCONNECT
                print(f"[client] Play disconnect: {payload!r}", file=sys.stderr, flush=True)
                return 4

        if not (entered_play and position_acked):
            print("[client] ERROR: Failed to reach PLAY + position confirmation", file=sys.stderr, flush=True)
            return 5
        if not clean_stop:
            print("[client] ERROR: Timed out before stop flag was signaled", file=sys.stderr, flush=True)
            return 7
        if args.expect_hotbar0_count >= 0:
            if container_parse_error or observed_hotbar0 is None:
                print(
                    f"[client] ERROR: Expected hotbar0 count={args.expect_hotbar0_count} item_id={args.expect_hotbar0_item_id}, but container(0) parsing failed or no valid state was observed (parse_error={container_parse_error})",
                    file=sys.stderr,
                    flush=True,
                )
                return 8
            obs_count, obs_item_id = observed_hotbar0
            if obs_count != args.expect_hotbar0_count or (
                args.expect_hotbar0_item_id >= 0 and obs_item_id != args.expect_hotbar0_item_id
            ):
                print(
                    f"[client] ERROR: Live hotbar0 mismatch: expected (count={args.expect_hotbar0_count}, item_id={args.expect_hotbar0_item_id}), got (count={obs_count}, item_id={obs_item_id})",
                    file=sys.stderr,
                    flush=True,
                )
                return 8
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(main())
