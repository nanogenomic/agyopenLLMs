#!/usr/bin/env python3
"""KVBridge v2: Zero-Copy Multi-Process 40GbE + Multi-Tier NVMe KV Storage Engine.

Eliminates Python GIL and single-stream NFS bottlenecks via:
1. Multi-process `SO_REUSEPORT` server workers on Delta's M.2 RAID0 arrays
   (`md13` 2x SN850X 7.77 GB/s, `md11` 2x SN7100 5.11 GB/s).
2. Kernel zero-copy `os.sendfile()` directly from NVMe file descriptors onto 40GbE sockets.
3. Pipelined multi-block `MGET` / `MPUT` streaming + multi-process client workers on Zeta,
   saturating the 40GbE wire for 64-token FP8 KV pages and Mamba/GDN states.
4. Canonical `SharedPrefixHasher` exploiting 100% shared token-ID space between
   `qwen4-35b-a3b` and `qwen38-flash-next`, plus `AsyncPrefixWarmer` for dual-card handoffs.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import multiprocessing as mp
import os
import queue
import signal
import socket
import struct
import threading
import time
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

_MAGIC = b"KVB2"
_HDR_STRUCT = struct.Struct("!4sBHBQ")
_RESP_STRUCT = struct.Struct("!4sBBHQ")
_OP_PUT = 1
_OP_GET = 2
_OP_EXISTS = 3
_OP_DEL = 4
_OP_PING = 5
_OP_GET_COLD = 6
_OP_MGET = 7       # Batched pipelined multi-key GET (warm)
_OP_MGET_COLD = 8  # Batched pipelined multi-key GET (evict page cache first -> honest NVMe read)
_OP_MPUT = 9       # Batched pipelined multi-key PUT

_ST_OK = 0
_ST_NOT_FOUND = 1
_ST_ERR = 2

MODEL_KV_BYTES_PER_TOKEN: Dict[str, int] = {
    "qwen4-35b-a3b": 10 * 1024,
    "qwen38-flash-next": 12 * 1024,
}
MODEL_MAMBA_STATE_BYTES: Dict[str, int] = {
    "qwen4-35b-a3b": 34_529_280,
    "qwen38-flash-next": 61_685_760,
}


def _recv_exact(sock: socket.socket, n: int) -> bytes:
    buf = bytearray(n)
    _recv_into_exact(sock, memoryview(buf))
    return bytes(buf)


def _recv_into_exact(sock: socket.socket, view: memoryview) -> None:
    got = 0
    total = len(view)
    while got < total:
        r = sock.recv_into(view[got:])
        if r == 0:
            raise ConnectionError(f"EOF after {got}/{total} bytes")
        got += r


def _fadvise_dontneed_fd(fd: int) -> None:
    if hasattr(os, "posix_fadvise") and hasattr(os, "POSIX_FADV_DONTNEED"):
        try:
            os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_DONTNEED)
        except OSError:
            pass


def _fadvise_dontneed(path: Path) -> None:
    if not hasattr(os, "posix_fadvise") or not hasattr(os, "POSIX_FADV_DONTNEED"):
        return
    try:
        fd = os.open(str(path), os.O_RDONLY)
        try:
            os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_DONTNEED)
        finally:
            os.close(fd)
    except OSError:
        pass


class SharedPrefixHasher:
    """Chained SHA-256 block hasher over canonical token IDs (page_size=64)."""

    def __init__(self, page_size: int = 64) -> None:
        self.page_size = max(1, int(page_size))

    def block_keys(self, token_ids: Sequence[int], namespace: str = "shared") -> List[str]:
        keys: List[str] = []
        parent = hashlib.sha256(namespace.encode("utf-8")).digest()
        n_full = len(token_ids) // self.page_size
        for i in range(n_full):
            chunk = token_ids[i * self.page_size : (i + 1) * self.page_size]
            packed = struct.pack(f"!{len(chunk)}I", *chunk)
            parent = hashlib.sha256(parent + packed).digest()
            keys.append(parent.hex()[:32])
        return keys

    def kv_key(self, model_sig: str, block_hash: str) -> str:
        safe_m = "".join(c if (c.isalnum() or c in "-_.") else "_" for c in model_sig)
        return f"kv_{safe_m}_{block_hash}"


class LocalNVMeTier:
    """Multi-queue local NVMe KV block store with zero-copy path lookup."""

    def __init__(self, root_dir: str | Path, fsync_writes: bool = False) -> None:
        self.root = Path(root_dir).expanduser()
        self.root.mkdir(parents=True, exist_ok=True)
        self.fsync_writes = bool(fsync_writes)

    def path_for(self, key: str) -> Path:
        safe = "".join(c if (c.isalnum() or c in "-_.") else "_" for c in key)
        return self.root / safe[:2] / f"{safe}.kv"

    def put(self, key: str, payload: bytes | memoryview) -> int:
        p = self.path_for(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(f".tmp.{os.getpid()}.{threading.get_ident()}")
        with open(tmp, "wb", buffering=0) as fh:
            fh.write(payload)
            if self.fsync_writes:
                os.fsync(fh.fileno())
        os.replace(tmp, p)
        return len(payload)

    def get(self, key: str, *, cold: bool = False) -> Optional[bytes]:
        p = self.path_for(key)
        if not p.is_file():
            return None
        if cold:
            _fadvise_dontneed(p)
        with open(p, "rb", buffering=0) as fh:
            return fh.read()

    def exists(self, key: str) -> bool:
        return self.path_for(key).is_file()

    def delete(self, key: str) -> bool:
        try:
            self.path_for(key).unlink()
            return True
        except FileNotFoundError:
            return False


def _sendfile_all(conn: socket.socket, fd: int, size: int) -> None:
    off = 0
    sock_fd = conn.fileno()
    while off < size:
        sent = os.sendfile(sock_fd, fd, off, size - off)
        if sent == 0:
            raise ConnectionError("sendfile returned 0")
        off += sent


def _handle_conn_loop(conn: socket.socket, tier: LocalNVMeTier, stop_ev: threading.Event) -> None:
    try:
        while not stop_ev.is_set():
            hdr = _recv_exact(conn, _HDR_STRUCT.size)
            magic, op, key_len, _res, payload_len = _HDR_STRUCT.unpack(hdr)
            if magic != _MAGIC:
                conn.sendall(_RESP_STRUCT.pack(_MAGIC, _ST_ERR, 0, 0, 0))
                break
            key = _recv_exact(conn, key_len).decode("utf-8", errors="replace") if (key_len and op != _OP_MPUT) else ""
            if op == _OP_PING:
                conn.sendall(_RESP_STRUCT.pack(_MAGIC, _ST_OK, 0, 0, 0))
            elif op == _OP_PUT:
                buf = bytearray(payload_len)
                if payload_len:
                    _recv_into_exact(conn, memoryview(buf))
                tier.put(key, memoryview(buf))
                conn.sendall(_RESP_STRUCT.pack(_MAGIC, _ST_OK, 0, 0, payload_len))
            elif op in (_OP_GET, _OP_GET_COLD):
                p = tier.path_for(key)
                if not p.is_file():
                    conn.sendall(_RESP_STRUCT.pack(_MAGIC, _ST_NOT_FOUND, 0, 0, 0))
                else:
                    fd = os.open(str(p), os.O_RDONLY)
                    try:
                        if op == _OP_GET_COLD:
                            _fadvise_dontneed_fd(fd)
                        sz = os.fstat(fd).st_size
                        conn.sendall(_RESP_STRUCT.pack(_MAGIC, _ST_OK, 0, 0, sz))
                        if sz > 0:
                            _sendfile_all(conn, fd, sz)
                    finally:
                        os.close(fd)
            elif op in (_OP_MGET, _OP_MGET_COLD):
                # payload contains newline-separated keys; stream all responses back-to-back via zero-copy sendfile!
                raw_keys = _recv_exact(conn, payload_len).decode("utf-8", errors="replace")
                keys = [k for k in raw_keys.split("\n") if k]
                cold = op == _OP_MGET_COLD
                # Pre-evict if cold so kernel issues fresh NVMe reads cleanly
                for k in keys:
                    p = tier.path_for(k)
                    if not p.is_file():
                        conn.sendall(_RESP_STRUCT.pack(_MAGIC, _ST_NOT_FOUND, 0, 0, 0))
                    else:
                        fd = os.open(str(p), os.O_RDONLY)
                        try:
                            if cold:
                                _fadvise_dontneed_fd(fd)
                            sz = os.fstat(fd).st_size
                            conn.sendall(_RESP_STRUCT.pack(_MAGIC, _ST_OK, 0, 0, sz))
                            if sz > 0:
                                _sendfile_all(conn, fd, sz)
                        finally:
                            os.close(fd)
            elif op == _OP_MPUT:
                # key_len encodes count of items in batch; each item framed as !HQ + key + data
                n_items = key_len
                total_written = 0
                for _ in range(n_items):
                    ihdr = _recv_exact(conn, 10)
                    kl, dl = struct.unpack("!HQ", ihdr)
                    ik = _recv_exact(conn, kl).decode("utf-8", errors="replace")
                    buf = bytearray(dl)
                    if dl:
                        _recv_into_exact(conn, memoryview(buf))
                    tier.put(ik, memoryview(buf))
                    total_written += dl
                conn.sendall(_RESP_STRUCT.pack(_MAGIC, _ST_OK, 0, 0, total_written))
            elif op == _OP_EXISTS:
                st = _ST_OK if tier.exists(key) else _ST_NOT_FOUND
                conn.sendall(_RESP_STRUCT.pack(_MAGIC, st, 0, 0, 0))
            elif op == _OP_DEL:
                st = _ST_OK if tier.delete(key) else _ST_NOT_FOUND
                conn.sendall(_RESP_STRUCT.pack(_MAGIC, st, 0, 0, 0))
            else:
                conn.sendall(_RESP_STRUCT.pack(_MAGIC, _ST_ERR, 0, 0, 0))
    except (ConnectionError, OSError):
        pass
    finally:
        try:
            conn.close()
        except OSError:
            pass


def _serve_worker_proc(host: str, port: int, storage_dir: str, fsync_writes: bool, sock_buf: int, max_seconds: float) -> None:
    tier = LocalNVMeTier(storage_dir, fsync_writes=fsync_writes)
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    if hasattr(socket, "SO_REUSEPORT"):
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
    try:
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, sock_buf)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, sock_buf)
    except OSError:
        pass
    srv.bind((host, port))
    srv.listen(64)
    srv.settimeout(0.5)
    stop_ev = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop_ev.set())
    signal.signal(signal.SIGINT, lambda *_: stop_ev.set())
    t0 = time.monotonic()
    try:
        while not stop_ev.is_set():
            if max_seconds > 0 and (time.monotonic() - t0) >= max_seconds:
                break
            try:
                conn, _ = srv.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                conn.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, sock_buf)
                conn.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, sock_buf)
            except OSError:
                pass
            th = threading.Thread(target=_handle_conn_loop, args=(conn, tier, stop_ev), daemon=True)
            th.start()
    finally:
        stop_ev.set()
        try:
            srv.close()
        except OSError:
            pass


class KVBridge40GServer:
    """Zero-copy `os.sendfile()` multi-process (`SO_REUSEPORT`) 40GbE KV block server."""

    def __init__(
        self,
        host: str,
        port: int,
        storage_dir: str | Path,
        *,
        workers: int = 8,
        fsync_writes: bool = False,
        sock_buf_bytes: int = 16 * 1024 * 1024,
    ) -> None:
        self.host = host
        self.port = int(port)
        self.storage_dir = str(Path(storage_dir).expanduser())
        self.workers = max(1, int(workers))
        self.fsync_writes = bool(fsync_writes)
        self.sock_buf_bytes = int(sock_buf_bytes)
        self._procs: List[mp.Process] = []

    def start(self, max_seconds: float = 0.0) -> None:
        Path(self.storage_dir).mkdir(parents=True, exist_ok=True)
        ctx = mp.get_context("fork")
        for _ in range(self.workers):
            p = ctx.Process(
                target=_serve_worker_proc,
                args=(self.host, self.port, self.storage_dir, self.fsync_writes, self.sock_buf_bytes, max_seconds),
                daemon=True,
            )
            p.start()
            self._procs.append(p)

    def stop(self) -> None:
        for p in self._procs:
            if p.is_alive():
                p.terminate()
        for p in self._procs:
            p.join(timeout=2.0)
        self._procs.clear()


class KVBridge40GClient:
    """Pipelined multi-stream 40GbE client with `MGET` / `MPUT` zero-copy buffer reuse."""

    def __init__(
        self,
        host: str,
        port: int,
        *,
        pool_size: int = 8,
        timeout_s: float = 30.0,
        sock_buf_bytes: int = 16 * 1024 * 1024,
    ) -> None:
        self.host = host
        self.port = int(port)
        self.pool_size = max(1, int(pool_size))
        self.timeout_s = float(timeout_s)
        self.sock_buf_bytes = int(sock_buf_bytes)
        self._pool: queue.LifoQueue[socket.socket] = queue.LifoQueue(maxsize=self.pool_size)

    def _new_conn(self) -> socket.socket:
        s = socket.create_connection((self.host, self.port), timeout=self.timeout_s)
        s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        try:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, self.sock_buf_bytes)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, self.sock_buf_bytes)
        except OSError:
            pass
        return s

    def _borrow(self) -> socket.socket:
        try:
            return self._pool.get_nowait()
        except queue.Empty:
            return self._new_conn()

    def _release(self, s: socket.socket, broken: bool = False) -> None:
        if broken:
            try:
                s.close()
            except OSError:
                pass
            return
        try:
            self._pool.put_nowait(s)
        except queue.Full:
            try:
                s.close()
            except OSError:
                pass

    def _rpc(self, op: int, key: str, payload: bytes | memoryview = b"") -> Tuple[int, bytes]:
        kb = key.encode("utf-8")
        s = self._borrow()
        broken = False
        try:
            s.sendall(_HDR_STRUCT.pack(_MAGIC, op, len(kb), 0, len(payload)))
            if kb:
                s.sendall(kb)
            if payload:
                s.sendall(payload)
            rhdr = _recv_exact(s, _RESP_STRUCT.size)
            magic, st, _r1, _r2, rlen = _RESP_STRUCT.unpack(rhdr)
            if magic != _MAGIC:
                broken = True
                raise ConnectionError("Bad KVBridge response magic")
            data = b""
            if op in (_OP_GET, _OP_GET_COLD) and st == _ST_OK and rlen > 0:
                buf = bytearray(rlen)
                _recv_into_exact(s, memoryview(buf))
                data = bytes(buf)
            return st, data
        except Exception:
            broken = True
            raise
        finally:
            self._release(s, broken=broken)

    def mget_stream(self, keys: Sequence[str], *, cold: bool = False, return_bytearray: bool = False) -> List[Optional[bytes | bytearray]]:
        if not keys:
            return []
        body = "\n".join(keys).encode("utf-8")
        op = _OP_MGET_COLD if cold else _OP_MGET
        s = self._borrow()
        broken = False
        out: List[Optional[bytes | bytearray]] = []
        try:
            s.sendall(_HDR_STRUCT.pack(_MAGIC, op, 0, 0, len(body)))
            s.sendall(body)
            for _ in keys:
                rhdr = _recv_exact(s, _RESP_STRUCT.size)
                magic, st, _r1, _r2, rlen = _RESP_STRUCT.unpack(rhdr)
                if magic != _MAGIC:
                    broken = True
                    raise ConnectionError("Bad KVBridge MGET response magic")
                if st != _ST_OK:
                    out.append(None)
                else:
                    buf = bytearray(rlen)
                    if rlen > 0:
                        _recv_into_exact(s, memoryview(buf))
                    out.append(buf if return_bytearray else bytes(buf))
            return out
        except Exception:
            broken = True
            raise
        finally:
            self._release(s, broken=broken)

    def mput_stream(self, keys: Sequence[str], payloads: Sequence[bytes | memoryview]) -> bool:
        if not keys:
            return True
        s = self._borrow()
        broken = False
        try:
            s.sendall(_HDR_STRUCT.pack(_MAGIC, _OP_MPUT, len(keys), 0, 0))
            for k, v in zip(keys, payloads):
                kb = k.encode("utf-8")
                s.sendall(struct.pack("!HQ", len(kb), len(v)))
                s.sendall(kb)
                if len(v):
                    s.sendall(v)
            rhdr = _recv_exact(s, _RESP_STRUCT.size)
            magic, st, _r1, _r2, _rlen = _RESP_STRUCT.unpack(rhdr)
            if magic != _MAGIC:
                broken = True
                raise ConnectionError("Bad KVBridge MPUT response magic")
            return st == _ST_OK
        except Exception:
            broken = True
            raise
        finally:
            self._release(s, broken=broken)

    def ping(self) -> bool:
        st, _ = self._rpc(_OP_PING, "")
        return st == _ST_OK

    def put(self, key: str, payload: bytes | memoryview) -> bool:
        st, _ = self._rpc(_OP_PUT, key, payload)
        return st == _ST_OK

    def get(self, key: str, *, cold: bool = False) -> Optional[bytes]:
        st, data = self._rpc(_OP_GET_COLD if cold else _OP_GET, key)
        return data if st == _ST_OK else None

    def exists(self, key: str) -> bool:
        st, _ = self._rpc(_OP_EXISTS, key)
        return st == _ST_OK

    def delete(self, key: str) -> bool:
        st, _ = self._rpc(_OP_DEL, key)
        return st == _ST_OK

    def close(self) -> None:
        while True:
            try:
                s = self._pool.get_nowait()
                s.close()
            except queue.Empty:
                break
            except OSError:
                pass


def _mp_mget_worker(args: Tuple[str, int, List[str], bool, int]) -> Tuple[int, int]:
    """GIL-free multi-process 40GbE MGET receiver writing directly into reusable buffer."""
    host, port, keys, cold, sock_buf = args
    cli = KVBridge40GClient(host, port, pool_size=1, sock_buf_bytes=sock_buf)
    try:
        vals = cli.mget_stream(keys, cold=cold, return_bytearray=True)
        tot = 0
        ok_n = 0
        for v in vals:
            if v is not None:
                tot += len(v)
                ok_n += 1
        return ok_n, tot
    finally:
        cli.close()


def _mp_local_read_worker(args: Tuple[str, List[str], bool]) -> Tuple[int, int]:
    """GIL-free multi-process local NVMe reader."""
    root_dir, keys, cold = args
    tier = LocalNVMeTier(root_dir)
    tot = 0
    ok_n = 0
    for k in keys:
        d = tier.get(k, cold=cold)
        if d is not None:
            tot += len(d)
            ok_n += 1
    return ok_n, tot


class StripedKVTierStore:
    """Stripes KV superblocks across Local U.2 NVMe + Remote 40GbE M.2 RAID0 NVMe concurrently."""

    def __init__(
        self,
        local_tier: Optional[LocalNVMeTier] = None,
        remote_client: Optional[KVBridge40GClient] = None,
        *,
        max_workers: int = 16,
    ) -> None:
        self.local_tier = local_tier
        self.remote_client = remote_client
        self.max_workers = max(1, int(max_workers))
        self._pool = concurrent.futures.ThreadPoolExecutor(max_workers=self.max_workers)

    def _route_is_local(self, key: str) -> bool:
        if self.local_tier is not None and self.remote_client is None:
            return True
        if self.local_tier is None and self.remote_client is not None:
            return False
        return (hashlib.blake2b(key.encode("utf-8"), digest_size=2).digest()[0] & 1) == 0

    def batch_set_v1(self, keys: Sequence[str], payloads: Sequence[bytes | memoryview]) -> List[bool]:
        n = len(keys)
        if self.remote_client is not None and self.local_tier is None:
            # Partition into pool_size pipelined MPUT batches across persistent 40GbE streams
            n_streams = min(self.remote_client.pool_size, max(1, n))
            buckets_k: List[List[str]] = [[] for _ in range(n_streams)]
            buckets_v: List[List[bytes | memoryview]] = [[] for _ in range(n_streams)]
            for i in range(n):
                b = i % n_streams
                buckets_k[b].append(keys[i])
                buckets_v[b].append(payloads[i])
            oks = list(self._pool.map(lambda b: self.remote_client.mput_stream(buckets_k[b], buckets_v[b]), range(n_streams)))
            return [all(oks)] * n

        def _one(idx: int) -> bool:
            k, v = keys[idx], payloads[idx]
            if self._route_is_local(k):
                assert self.local_tier is not None
                self.local_tier.put(k, v)
                return True
            assert self.remote_client is not None
            return self.remote_client.put(k, v)

        return list(self._pool.map(_one, range(n)))

    def batch_get_v1(self, keys: Sequence[str], *, cold: bool = False) -> List[Optional[bytes | bytearray]]:
        n = len(keys)
        if self.remote_client is not None and self.local_tier is None:
            n_streams = min(self.remote_client.pool_size, max(1, n))
            buckets: List[List[Tuple[int, str]]] = [[] for _ in range(n_streams)]
            for i, k in enumerate(keys):
                buckets[i % n_streams].append((i, k))
            out: List[Optional[bytes | bytearray]] = [None] * n

            def _fetch(b: int) -> None:
                bkeys = [k for _, k in buckets[b]]
                vals = self.remote_client.mget_stream(bkeys, cold=cold, return_bytearray=True)
                for (orig_i, _), val in zip(buckets[b], vals):
                    out[orig_i] = val

            list(self._pool.map(_fetch, range(n_streams)))
            return out

        if self.remote_client is not None and self.local_tier is not None:
            # Fire local U.2 reads and pipelined remote 40GbE MGET streams CONCURRENTLY!
            out = [None] * n
            local_items: List[Tuple[int, str]] = []
            remote_items: List[Tuple[int, str]] = []
            for i, k in enumerate(keys):
                if self._route_is_local(k):
                    local_items.append((i, k))
                else:
                    remote_items.append((i, k))

            n_streams = min(self.remote_client.pool_size, max(1, len(remote_items)))
            rbuckets: List[List[Tuple[int, str]]] = [[] for _ in range(n_streams)]
            for j, item in enumerate(remote_items):
                rbuckets[j % n_streams].append(item)

            futs = []
            for b in range(n_streams):
                if not rbuckets[b]:
                    continue

                def _rf(items: List[Tuple[int, str]]) -> None:
                    vals = self.remote_client.mget_stream([k for _, k in items], cold=cold, return_bytearray=True)
                    for (oi, _), val in zip(items, vals):
                        out[oi] = val

                futs.append(self._pool.submit(_rf, rbuckets[b]))

            def _lf(item: Tuple[int, str]) -> None:
                oi, k = item
                assert self.local_tier is not None
                out[oi] = self.local_tier.get(k, cold=cold)

            for item in local_items:
                futs.append(self._pool.submit(_lf, item))
            for f in futs:
                f.result()
            return out

        def _one(k: str) -> Optional[bytes]:
            assert self.local_tier is not None
            return self.local_tier.get(k, cold=cold)

        return list(self._pool.map(_one, keys))

    def batch_exists(self, keys: Sequence[str]) -> List[bool]:
        def _one(k: str) -> bool:
            if self._route_is_local(k):
                assert self.local_tier is not None
                return self.local_tier.exists(k)
            assert self.remote_client is not None
            return self.remote_client.exists(k)

        return list(self._pool.map(_one, keys))

    def batch_delete(self, keys: Sequence[str]) -> List[bool]:
        def _one(k: str) -> bool:
            if self._route_is_local(k):
                assert self.local_tier is not None
                return self.local_tier.delete(k)
            assert self.remote_client is not None
            return self.remote_client.delete(k)

        return list(self._pool.map(_one, keys))

    def close(self) -> None:
        self._pool.shutdown(wait=False)
        if self.remote_client is not None:
            self.remote_client.close()


class AsyncPrefixWarmer:
    """Shared-prefix speculative pre-warmer across dual serving cards (:8014 <-> :8012)."""

    def __init__(self, endpoints: Dict[str, Tuple[str, str]]) -> None:
        self.endpoints = dict(endpoints)
        self._exec = concurrent.futures.ThreadPoolExecutor(max_workers=4)

    def warm_sync(self, alias: str, messages: List[Dict[str, str]], *, timeout_s: float = 120.0) -> Dict[str, Any]:
        base_url, model_id = self.endpoints[alias]
        url = base_url.rstrip("/") + "/chat/completions"
        body = {"model": model_id, "messages": messages, "max_tokens": 1, "temperature": 0.0, "stream": False}
        req = urllib.request.Request(
            url,
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json", "Authorization": "Bearer local"},
            method="POST",
        )
        t0 = time.perf_counter()
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            raw = json.loads(resp.read().decode("utf-8", errors="replace"))
        dt_ms = round((time.perf_counter() - t0) * 1000.0, 1)
        usage = raw.get("usage") or {}
        pt = int(usage.get("prompt_tokens") or 0)
        cached = int((usage.get("prompt_tokens_details") or {}).get("cached_tokens") or usage.get("cached_tokens") or 0)
        return {
            "alias": alias,
            "model": model_id,
            "wall_ms": dt_ms,
            "prompt_tokens": pt,
            "cached_tokens": cached,
            "cache_hit_pct": round(100.0 * cached / max(1, pt), 2),
        }

    def warm_async(self, alias: str, messages: List[Dict[str, str]]) -> concurrent.futures.Future:
        return self._exec.submit(self.warm_sync, alias, messages)


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="kvbridge", description="Zero-copy multi-process 40GbE + NVMe KV Bridge")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_srv = sub.add_parser("serve", help="Run multi-process zero-copy sendfile 40GbE KV block server")
    p_srv.add_argument("--host", default="0.0.0.0")
    p_srv.add_argument("--port", type=int, default=19405)
    p_srv.add_argument("--storage-dir", required=True)
    p_srv.add_argument("--workers", type=int, default=8)
    p_srv.add_argument("--fsync", action="store_true")
    p_srv.add_argument("--max-seconds", type=float, default=0.0)

    p_ping = sub.add_parser("ping", help="Ping a running KVBridge 40GbE server")
    p_ping.add_argument("--host", required=True)
    p_ping.add_argument("--port", type=int, default=19405)

    args = ap.parse_args(argv)
    if args.cmd == "serve":
        srv = KVBridge40GServer(args.host, args.port, args.storage_dir, workers=args.workers, fsync_writes=args.fsync)
        srv.start(max_seconds=args.max_seconds)
        print(f"KVBridge40GServer v2 (workers={args.workers}, sendfile=on) on {args.host}:{args.port} dir={args.storage_dir}", flush=True)
        t0 = time.monotonic()
        try:
            while True:
                time.sleep(0.25)
                if args.max_seconds > 0 and (time.monotonic() - t0) >= args.max_seconds:
                    break
        except KeyboardInterrupt:
            pass
        finally:
            srv.stop()
        return 0
    if args.cmd == "ping":
        c = KVBridge40GClient(args.host, args.port, pool_size=1)
        try:
            ok = c.ping()
            print(json.dumps({"ok": ok, "host": args.host, "port": args.port}))
            return 0 if ok else 2
        finally:
            c.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
