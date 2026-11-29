#!/usr/bin/env python3
"""
levin_crawl.py — a small Monero P2P (Levin protocol) crawler for measuring
ban-list adoption, written for this measurement (Python 3, stdlib only).

What it does, per reachable node (one TCP connection):
  1. Levin HANDSHAKE (cmd 1001) -> records the node's peer_id ("outer id"),
     its sync data, and the peer list it advertises (up to 250 entries).
  2. Levin PING (cmd 1003) on the same connection -> records the peer_id the
     node answers with there ("inner id").
A node whose outer and inner ids differ shows the proxy pattern described by
Boog900's p2p-proxy-checker (the signal behind the MRL ban list and the same
signal ProbeLab's Nebula crawl used).

Modes:
  probe IP PORT            single node, print everything (validation)
  crawl OUT.jsonl          BFS crawl from the monerod seed nodes
  revisit IN.jsonl OUT.jsonl   second visit to every honest node in IN.jsonl

Protocol references: monero-project/monero (levin_base.h, portable_storage),
cirocosta/go-monero pkg/levin (a working minimal implementation).
"""

import asyncio
import ipaddress
import json
import random
import struct
import sys
import time

# ---------------------------------------------------------------- constants

LEVIN_SIGNATURE = 0x0101010101012101
LEVIN_VERSION = 1
CMD_HANDSHAKE = 1001
CMD_PING = 1003
HEADER_SIZE = 33
MAX_PAYLOAD = 16 * 1024 * 1024

PS_SIG_A = 0x01011101
PS_SIG_B = 0x01020101

T_INT64, T_INT32, T_INT16, T_INT8 = 1, 2, 3, 4
T_UINT64, T_UINT32, T_UINT16, T_UINT8 = 5, 6, 7, 8
T_DOUBLE, T_STRING, T_BOOL, T_OBJECT, T_ARRAY = 9, 10, 11, 12, 13
T_FLAG_ARRAY = 0x80

MAINNET_ID = bytes([0x12, 0x30, 0xF1, 0x71, 0x61, 0x04, 0x41, 0x61,
                    0x17, 0x31, 0x00, 0x82, 0x16, 0xA1, 0xA1, 0x10])

SEED_NODES = [  # monerod's hardcoded IP seed nodes (net_node.inl), port 18080
    ("176.9.0.187", 18080), ("192.99.8.110", 18080), ("37.187.74.171", 18080),
    ("5.104.84.64", 18080), ("88.198.163.90", 18080), ("88.99.195.15", 18080),
]

MY_PEER_ID = random.getrandbits(64)

# ------------------------------------------------------- portable storage


def varint(n: int) -> bytes:
    if n <= 63:
        return bytes([(n << 2) | 0])
    if n <= 16383:
        return struct.pack("<H", (n << 2) | 1)
    if n <= 1073741823:
        return struct.pack("<I", (n << 2) | 2)
    return struct.pack("<Q", (n << 2) | 3)


def entry(name: str, ttype: int, value: bytes) -> bytes:
    nb = name.encode()
    return bytes([len(nb)]) + nb + bytes([ttype]) + value


def section(entries: list) -> bytes:
    return varint(len(entries)) + b"".join(entries)


def storage(entries: list) -> bytes:
    return struct.pack("<II", PS_SIG_A, PS_SIG_B) + b"\x01" + section(entries)


def u8(v):  return struct.pack("<B", v)
def u16(v): return struct.pack("<H", v)
def u32(v): return struct.pack("<I", v)
def u64(v): return struct.pack("<Q", v)


def blob(b: bytes) -> bytes:
    return varint(len(b)) + b


def handshake_payload() -> bytes:
    # Minimal request proven against live nodes (the shape go-monero/Nebula
    # use): monerod answers with full node_data + payload_data + peer list.
    # A fuller payload_data built by hand was rejected by live seeds (rc -1),
    # so the request stays minimal on purpose.
    node_data = section([
        entry("network_id", T_STRING, blob(MAINNET_ID)),
    ])
    return storage([
        entry("node_data", T_OBJECT, node_data),
    ])


class Reader:
    def __init__(self, buf: bytes):
        self.b = buf
        self.i = 0

    def take(self, n: int) -> bytes:
        out = self.b[self.i:self.i + n]
        if len(out) != n:
            raise ValueError("short buffer")
        self.i += n
        return out

    def varint(self) -> int:
        first = self.b[self.i]
        mark = first & 3
        if mark == 0:
            self.i += 1
            return first >> 2
        if mark == 1:
            v = struct.unpack("<H", self.take(2))[0]
            return v >> 2
        if mark == 2:
            v = struct.unpack("<I", self.take(4))[0]
            return v >> 2
        v = struct.unpack("<Q", self.take(8))[0]
        return v >> 2

    def value(self, ttype: int):
        if ttype & T_FLAG_ARRAY:
            base = ttype & 0x7F
            count = self.varint()
            return [self.value(base) for _ in range(count)]
        if ttype == T_INT64:
            return struct.unpack("<q", self.take(8))[0]
        if ttype == T_INT32:
            return struct.unpack("<i", self.take(4))[0]
        if ttype == T_INT16:
            return struct.unpack("<h", self.take(2))[0]
        if ttype == T_INT8:
            return struct.unpack("<b", self.take(1))[0]
        if ttype == T_UINT64:
            return struct.unpack("<Q", self.take(8))[0]
        if ttype == T_UINT32:
            return struct.unpack("<I", self.take(4))[0]
        if ttype == T_UINT16:
            return struct.unpack("<H", self.take(2))[0]
        if ttype == T_UINT8:
            return self.take(1)[0]
        if ttype == T_DOUBLE:
            return struct.unpack("<d", self.take(8))[0]
        if ttype == T_STRING:
            n = self.varint()
            return self.take(n)
        if ttype == T_BOOL:
            return self.take(1)[0] != 0
        if ttype == T_OBJECT:
            return self.section()
        if ttype == T_ARRAY:
            count = self.varint()
            out = []
            for _ in range(count):
                t = self.take(1)[0]
                out.append(self.value(t))
            return out
        raise ValueError(f"unknown portable-storage type {ttype}")

    def section(self) -> dict:
        count = self.varint()
        out = {}
        for _ in range(count):
            nlen = self.take(1)[0]
            name = self.take(nlen).decode("utf-8", "replace")
            t = self.take(1)[0]
            out[name] = self.value(t)
        return out


def parse_storage(buf: bytes) -> dict:
    r = Reader(buf)
    a, b = struct.unpack("<II", r.take(8))
    if a != PS_SIG_A or b != PS_SIG_B:
        raise ValueError("bad portable-storage signature")
    ver = r.take(1)[0]
    if ver != 1:
        raise ValueError(f"bad portable-storage version {ver}")
    return r.section()


# ------------------------------------------------------------------- levin


def levin_header(command: int, length: int, flags: int = 1) -> bytes:
    return (
        struct.pack("<Q", LEVIN_SIGNATURE)
        + struct.pack("<Q", length)
        + b"\x01"  # expects response
        + struct.pack("<I", command)
        + struct.pack("<i", 0)  # return code
        + struct.pack("<I", flags)
        + struct.pack("<I", LEVIN_VERSION)
    )


async def read_message(reader: asyncio.StreamReader, want_cmd: int,
                       timeout: float):
    """Read levin messages until the response to want_cmd arrives."""
    async def _read():
        while True:
            head = await reader.readexactly(HEADER_SIZE)
            sig, length = struct.unpack("<QQ", head[:16])
            if sig != LEVIN_SIGNATURE:
                raise ValueError("bad levin signature")
            if length > MAX_PAYLOAD:
                raise ValueError("payload too large")
            command = struct.unpack("<I", head[17:21])[0]
            flags = struct.unpack("<I", head[25:29])[0]
            payload = await reader.readexactly(length) if length else b""
            if command == want_cmd and (flags & 2):
                return payload
    return await asyncio.wait_for(_read(), timeout)


def find_peer_addrs(obj, out: list):
    """Recursively collect (ip, port) from any nested m_ip/m_port pair."""
    if isinstance(obj, dict):
        if "m_ip" in obj and "m_port" in obj:
            v = obj["m_ip"]
            ip = ".".join(str((v >> (8 * k)) & 0xFF) for k in range(4))
            out.append((ip, obj["m_port"]))
            return
        for val in obj.values():
            find_peer_addrs(val, out)
    elif isinstance(obj, list):
        for item in obj:
            find_peer_addrs(item, out)


async def visit(ip: str, port: int, hs_timeout: float = 12.0) -> dict:
    """One handshake + ping visit. Returns a result record (never raises)."""
    rec = {"ip": ip, "port": port, "t": int(time.time())}
    try:
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection(ip, port), timeout=6.0)
    except Exception as e:
        rec["error"] = "connect:" + type(e).__name__
        return rec
    try:
        payload = handshake_payload()
        writer.write(levin_header(CMD_HANDSHAKE, len(payload)) + payload)
        await writer.drain()
        resp = await read_message(reader, CMD_HANDSHAKE, hs_timeout)
        hs = parse_storage(resp)
        nd = hs.get("node_data", {})
        pd = hs.get("payload_data", {})
        rec["outer_id"] = nd.get("peer_id")
        rec["my_port"] = nd.get("my_port")
        rec["rpc_port"] = nd.get("rpc_port")
        rec["support_flags"] = nd.get("support_flags")
        rec["height"] = pd.get("current_height")
        rec["top_version"] = pd.get("top_version")
        rec["pruning_seed"] = pd.get("pruning_seed")
        peers = []
        find_peer_addrs(hs.get("local_peerlist_new", []), peers)
        rec["peers"] = peers
        # ping on the same connection; the request must carry an empty
        # portable-storage payload (a zero-length payload is refused, rc -1)
        try:
            pp = storage([])
            writer.write(levin_header(CMD_PING, len(pp)) + pp)
            await writer.drain()
            presp = await read_message(reader, CMD_PING, 8.0)
            if presp:
                ping = parse_storage(presp)
                rec["inner_id"] = ping.get("peer_id")
                rec["ping_status"] = (
                    ping.get("status", b"").decode("utf-8", "replace")
                    if isinstance(ping.get("status"), bytes) else None)
            else:
                rec["inner_id"] = None
                rec["ping_status"] = "empty"
        except Exception as e:
            rec["inner_id"] = None
            rec["ping_status"] = "error:" + type(e).__name__
        rec["ok"] = True
    except Exception as e:
        rec["error"] = "visit:" + type(e).__name__ + ":" + str(e)[:80]
    finally:
        try:
            writer.close()
        except Exception:
            pass
    return rec


# -------------------------------------------------------------------- modes


async def probe(ip: str, port: int):
    rec = await visit(ip, port)
    print(json.dumps(rec, indent=1, default=str)[:4000])


async def crawl(outpath: str, max_discovered: int = 90000,
                concurrency: int = 120):
    seen = set()
    queue = asyncio.Queue()
    for s in SEED_NODES:
        seen.add(s)
        queue.put_nowait(s)
    sem = asyncio.Semaphore(concurrency)
    stats = {"ok": 0, "err": 0}
    out = open(outpath, "a", buffering=1)

    async def worker():
        while True:
            ip, port = await queue.get()
            try:
                async with sem:
                    rec = await visit(ip, port)
                out.write(json.dumps(rec) + "\n")
                if rec.get("ok"):
                    stats["ok"] += 1
                    for pip, pport in rec.get("peers", []):
                        key = (pip, pport)
                        if key not in seen and len(seen) < max_discovered:
                            seen.add(key)
                            queue.put_nowait(key)
                else:
                    stats["err"] += 1
            finally:
                queue.task_done()

    workers = [asyncio.create_task(worker()) for _ in range(concurrency)]
    await queue.join()
    for w in workers:
        w.cancel()
    out.close()
    print(f"crawl done: discovered={len(seen)} ok={stats['ok']} "
          f"err={stats['err']}", flush=True)


async def revisit(inpath: str, outpath: str, concurrency: int = 100):
    targets = []
    with open(inpath) as f:
        for line in f:
            rec = json.loads(line)
            if not rec.get("ok"):
                continue
            outer, inner = rec.get("outer_id"), rec.get("inner_id")
            if inner is not None and outer != inner:
                continue  # proxy-pattern nodes: not part of the honest set
            targets.append((rec["ip"], rec["port"]))
    targets = list(dict.fromkeys(targets))
    print(f"revisiting {len(targets)} honest nodes", flush=True)
    sem = asyncio.Semaphore(concurrency)
    out = open(outpath, "a", buffering=1)

    async def one(ip, port):
        async with sem:
            rec = await visit(ip, port)
        rec["revisit_of"] = f"{ip}:{port}"
        out.write(json.dumps(rec) + "\n")

    await asyncio.gather(*(one(ip, p) for ip, p in targets))
    out.close()
    print("revisit done", flush=True)


def main():
    mode = sys.argv[1]
    if mode == "probe":
        asyncio.run(probe(sys.argv[2], int(sys.argv[3])))
    elif mode == "crawl":
        asyncio.run(crawl(sys.argv[2]))
    elif mode == "revisit":
        asyncio.run(revisit(sys.argv[2], sys.argv[3]))
    else:
        print(__doc__)
        sys.exit(1)


if __name__ == "__main__":
    main()
