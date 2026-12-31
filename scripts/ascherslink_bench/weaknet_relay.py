# -*- coding: utf-8 -*-
"""Local UDP + TCP impairment relay for AschersLink M3 weak-network convergence tests.

Single UDP socket bound to 127.0.0.1:port forwards to server 127.0.0.1:server_port.
Server replies return to that same socket so source address matches what client sent to.
TCP listens on the same numeric port (independent namespace) and forwards to server_port.
"""
import heapq
import random
import select
import socket
import threading
import time


class _DirStat:
    __slots__ = ('packets_in', 'bytes_in', 'packets_out', 'bytes_out', 'dropped_loss', 'dropped_queue', 'delays_ms')

    def __init__(self):
        self.packets_in = 0
        self.bytes_in = 0
        self.packets_out = 0
        self.bytes_out = 0
        self.dropped_loss = 0
        self.dropped_queue = 0
        self.delays_ms = []


class WeakNetRelay:
    def __init__(self, listen_port, server_port, listen_host='127.0.0.1', server_host='127.0.0.1', udp_server_port=None):
        self.listen_addr = (listen_host, listen_port)
        self.server_addr = (server_host, server_port)
        self.udp_server_addr = (server_host, udp_server_port if udp_server_port else server_port)
        self.lock = threading.RLock()
        # config
        self.delay_ms = 0.0
        self.jitter_ms = 0.0
        self.loss = 0.0
        self.cs_drop_next = 0
        self.blackhole = False
        self.udp_blackhole = False
        self.cs_rate_bps = 0.0  # 0 = unlimited
        self.sc_rate_bps = 0.0
        self.max_queue_s = 1.5
        self.tcp_delay_ms = 0.0

        self._next_tx = {'cs': 0.0, 'sc': 0.0}
        self._heaps = {'cs': [], 'sc': []}
        self._seq = 0
        self._client_addr = None
        self._ignore_until = time.monotonic() + 0.2
        self.cs = _DirStat()
        self.sc = _DirStat()
        self.tcp_bytes_cs = 0
        self.tcp_bytes_sc = 0
        self._running = True
        self._conns = []

        self.usock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.usock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4 * 1024 * 1024)
        self.usock.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 4 * 1024 * 1024)
        self.usock.bind(self.listen_addr)
        self.usock.setblocking(False)

        self.tsock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.tsock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.tsock.bind(self.listen_addr)
        self.tsock.listen(16)
        self.tsock.settimeout(0.5)

        self._uthread = threading.Thread(target=self._udp_loop, name='wn-udp', daemon=True)
        self._uthread.start()
        self._tthread = threading.Thread(target=self._tcp_accept_loop, name='wn-tcp', daemon=True)
        self._tthread.start()

    def configure(self, delay_ms=0.0, jitter_ms=0.0, loss=0.0, cs_rate_bps=0.0, sc_rate_bps=0.0,
                  cs_drop_next=0, blackhole=False, tcp_delay_ms=0.0, max_queue_s=1.5, udp_blackhole=False):
        with self.lock:
            self.delay_ms = delay_ms
            self.jitter_ms = jitter_ms
            self.loss = loss
            self.cs_rate_bps = cs_rate_bps
            self.sc_rate_bps = sc_rate_bps
            self.cs_drop_next = cs_drop_next
            self.blackhole = blackhole
            self.udp_blackhole = udp_blackhole
            self.tcp_delay_ms = tcp_delay_ms
            self.max_queue_s = max_queue_s

    def set_blackhole(self, flag):
        with self.lock:
            self.blackhole = flag

    def reset_state(self, stats_only=False):
        """Clear queued packets and stats. When not stats_only, also forget client addr and flush stale."""
        with self.lock:
            if not stats_only:
                self._client_addr = None
                self._heaps['cs'].clear()
                self._heaps['sc'].clear()
                self._next_tx = {'cs': 0.0, 'sc': 0.0}
                self._ignore_until = time.monotonic() + 0.4
            self.cs = _DirStat()
            self.sc = _DirStat()
            self.tcp_bytes_cs = 0
            self.tcp_bytes_sc = 0

    @staticmethod
    def _pct(sorted_vals, p):
        if not sorted_vals:
            return 0.0
        idx = min(len(sorted_vals) - 1, max(0, int(round(p / 100.0 * (len(sorted_vals) - 1)))))
        return sorted_vals[idx]

    def snapshot(self):
        with self.lock:
            def pack(d):
                vals = sorted(d.delays_ms)
                return {
                    'in_pkts': d.packets_in, 'in_bytes': d.bytes_in,
                    'out_pkts': d.packets_out, 'out_bytes': d.bytes_out,
                    'drop_loss': d.dropped_loss, 'drop_queue': d.dropped_queue,
                    'delay_avg_ms': round(sum(vals) / len(vals), 1) if vals else 0.0,
                    'delay_p50_ms': round(self._pct(vals, 50), 1),
                    'delay_p95_ms': round(self._pct(vals, 95), 1),
                    'delay_max_ms': round(max(vals), 1) if vals else 0.0,
                }
            return {
                'cs': pack(self.cs), 'sc': pack(self.sc),
                'tcp_cs_bytes': self.tcp_bytes_cs, 'tcp_sc_bytes': self.tcp_bytes_sc,
            }

    def _udp_loop(self):
        sock = self.usock
        while self._running:
            now = time.monotonic()
            timeout = 0.02
            with self.lock:
                next_due = None
                for h in self._heaps.values():
                    if h:
                        next_due = h[0][0] if next_due is None else min(next_due, h[0][0])
            if next_due is not None:
                timeout = max(0.0, min(timeout, next_due - now))
            try:
                r, _, _ = select.select([sock], [], [], timeout)
            except OSError:
                break
            if r:
                for _ in range(512):
                    try:
                        data, addr = sock.recvfrom(65535)
                    except (BlockingIOError, InterruptedError):
                        break
                    except OSError:
                        break
                    now = time.monotonic()
                    with self.lock:
                        if now < self._ignore_until:
                            continue
                        if addr == self.udp_server_addr or addr == self.server_addr:
                            direction = 'sc'
                        else:
                            direction = 'cs'
                            if self._client_addr is None or self._client_addr != addr:
                                # Only adopt new client address when no pending cs heap from previous client
                                self._client_addr = addr
                        st = self.cs if direction == 'cs' else self.sc
                        st.packets_in += 1
                        st.bytes_in += len(data)
                        if self.blackhole or self.udp_blackhole:
                            st.dropped_loss += 1
                            continue
                        if direction == 'cs' and self.cs_drop_next > 0:
                            self.cs_drop_next -= 1
                            st.dropped_loss += 1
                            continue
                        if self.loss > 0 and random.random() < self.loss:
                            st.dropped_loss += 1
                            continue
                        target = self.udp_server_addr if direction == 'cs' else self._client_addr
                        if target is None:
                            st.dropped_queue += 1
                            continue
                        rate = self.cs_rate_bps if direction == 'cs' else self.sc_rate_bps
                        start = max(now, self._next_tx[direction])
                        tx_dur = (len(data) * 8.0 / rate) if rate > 0 else 0.0
                        q_wait = start - now
                        if q_wait > self.max_queue_s:
                            st.dropped_queue += 1
                            continue
                        self._next_tx[direction] = start + tx_dur
                        delay_s = (self.delay_ms / 1000.0) + (random.uniform(0, self.jitter_ms) / 1000.0)
                        deliver_at = start + tx_dur + delay_s
                        self._seq += 1
                        heapq.heappush(self._heaps[direction], (deliver_at, self._seq, data, target))
                        st.delays_ms.append((deliver_at - now) * 1000.0)
                        if len(st.delays_ms) > 60000:
                            del st.delays_ms[:20000]

            # Flush due deliveries
            due_now = time.monotonic()
            batch = []
            with self.lock:
                for dname in ('cs', 'sc'):
                    h = self._heaps[dname]
                    st = self.cs if dname == 'cs' else self.sc
                    while h and h[0][0] <= due_now:
                        _, _, data, target = heapq.heappop(h)
                        batch.append((data, target, st))
            for data, target, st in batch:
                try:
                    sock.sendto(data, target)
                    with self.lock:
                        st.packets_out += 1
                        st.bytes_out += len(data)
                except OSError:
                    pass

    def _tcp_accept_loop(self):
        while self._running:
            try:
                c, _ = self.tsock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                s = socket.create_connection(self.server_addr, timeout=10)
                c.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            except OSError:
                c.close()
                continue
            threading.Thread(target=self._tcp_pump, args=(c, s, 'cs'), daemon=True).start()
            threading.Thread(target=self._tcp_pump, args=(s, c, 'sc'), daemon=True).start()

    def _tcp_pump(self, src, dst, direction):
        try:
            while self._running:
                # Never read-and-discard during blackhole (would punch holes in TCP byte stream).
                # Pause reading instead; TCP backpressure holds data safely in kernel buffers.
                with self.lock:
                    bh = self.blackhole
                if bh:
                    time.sleep(0.05)
                    continue
                data = src.recv(16384)
                if not data:
                    break
                with self.lock:
                    rate = self.cs_rate_bps if direction == 'cs' else self.sc_rate_bps
                    delay_ms = self.delay_ms + self.tcp_delay_ms
                    loss = self.loss
                    cs_drop = self.cs_drop_next if direction == 'cs' else 0
                    if direction == 'cs' and self.cs_drop_next > 0:
                        self.cs_drop_next -= 1
                    if direction == 'cs':
                        self.tcp_bytes_cs += len(data)
                    else:
                        self.tcp_bytes_sc += len(data)
                # Token-bucket pacing per direction so TCP obeys the same bandwidth cap as UDP.
                now = time.monotonic()
                tx_dur = (len(data) * 8.0 / rate) if rate > 0 else 0.0
                with self.lock:
                    start = max(now, self._next_tx.get('t' + direction, 0.0))
                    self._next_tx['t' + direction] = start + tx_dur
                target_start = start
                if target_start > now:
                    time.sleep(min(target_start - now, 2.0))
                # One-way propagation delay matching UDP (per segment).
                if delay_ms > 0:
                    time.sleep(min(delay_ms / 1000.0, 1.0))
                # TCP does not lose bytes: emulate packet loss via RTO stall (~200-400ms extra hold).
                if loss > 0 and random.random() < loss:
                    time.sleep(0.25)
                # Initial handshake segment drop on UDP maps to SYN retransmission delay on TCP.
                if cs_drop:
                    time.sleep(0.6)
                dst.sendall(data)
        except OSError:
            pass
        finally:
            try:
                dst.shutdown(socket.SHUT_WR)
            except OSError:
                pass

    def close(self):
        self._running = False
        try:
            self.usock.close()
        except OSError:
            pass
        try:
            self.tsock.close()
        except OSError:
            pass
