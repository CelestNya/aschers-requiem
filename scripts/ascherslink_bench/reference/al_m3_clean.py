# -*- coding: utf-8 -*-
"""AschersLink M3 clean parameter convergence lab (uses populated save copy, real channel-close disconnects)."""
import json
import os
import random
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import al_smoke as sm
from weaknet_relay import WeakNetRelay
from al_lab_common import (
    LAN_PORT, RELAY_PORT, HOPS, H_GUI, C1_GUI, H_PROBE, C1_PROBE,
    clear_adv, apply_adv, qstats, state_now, squeue, leave_world, enable_fly,
    boot_host, boot_client, stop_host_only, join_clean,
)

OUT_DIR = os.path.join(sm.PROJ, 'ab_lab', 'AL_M3_CLEAN')
os.makedirs(OUT_DIR, exist_ok=True)
RESULT_JSON = os.path.join(OUT_DIR, 'results.json')

state = {'preflight': {}, 'groups': {}, 'fatal': None}
relay = None


def save():
    tmp = RESULT_JSON + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(state, f, ensure_ascii=False, indent=2)
    os.replace(tmp, RESULT_JSON)


def pct(vals, p):
    if not vals:
        return 0.0
    vals = sorted(vals)
    return round(vals[min(len(vals) - 1, int(round(p / 100.0 * (len(vals) - 1))))], 1)


def chunkcheck_once():
    r = sm.cmd_port(C1_PROBE, 'CHUNKCHECK', timeout=20)
    info = {}
    for tok in r.split():
        if '=' in tok:
            k, v = tok.split('=', 1)
            try:
                info[k] = int(v)
            except ValueError:
                pass
    return info


def run_hs(name, client_cfg, relay_cfg, group):
    clear_adv(C1_GUI, False)
    clear_adv(C1_GUI, True)
    apply_adv(C1_GUI, False, client_cfg)
    leave_ok, leave_s = leave_world()
    relay.configure(**relay_cfg)
    joined, join_s, st = join_clean(relay, timeout=22)
    time.sleep(1.2)
    qs = qstats()
    rec = {
        'kind': 'handshake', 'client_cfg': client_cfg, 'relay_cfg': relay_cfg,
        'joined': joined, 'join_s': join_s, 'transport': qs.get('transport'),
        'state': st[:120], 'pre_leave_ok': leave_ok, 'pre_leave_s': leave_s,
    }
    post_ok, post_s = leave_world()
    rec['post_leave_ok'] = post_ok
    rec['post_leave_s'] = post_s
    group.setdefault('scenarios', {})[name] = rec
    sm.log(f"[{name}] joined={joined} trans={rec['transport']} join={join_s}s leave={post_ok}/{post_s}s")
    save()


def run_bw(name, client_cfg, server_cfg, relay_cfg, group, duration=20.0, vd=5):
    clear_adv(C1_GUI, False)
    clear_adv(H_GUI, True)
    clear_adv(C1_GUI, True)
    apply_adv(C1_GUI, False, client_cfg)
    apply_adv(H_GUI, True, server_cfg)
    sm.cmd_port(H_GUI, f'SETVD {vd}', timeout=10)
    relay.configure(**relay_cfg)
    leave_ok, leave_s = leave_world()
    joined, join_s, st = join_clean(relay, timeout=25)
    rec = {'kind': 'bandwidth', 'client_cfg': client_cfg, 'server_cfg': server_cfg,
           'relay_cfg': relay_cfg, 'joined': joined, 'join_s': join_s, 'vd': vd,
           'pre_leave_ok': leave_ok}
    if not joined:
        rec['error'] = st[:200]
        group.setdefault('scenarios', {})[name] = rec
        leave_world()
        save()
        sm.log(f'[{name}] JOIN FAILED: {st[:120]}')
        return

    # Standardize initial position, settle first burst, then start measurement window.
    ax, az = HOPS[0]
    sm.cmd_port(H_GUI, f'RUNCONSOLE tp ALTestClient1 {ax} 150 {az}', timeout=10)
    sm.cmd_port(H_GUI, 'FLY', timeout=10)
    sm.cmd_port(C1_GUI, 'FLY', timeout=10)
    time.sleep(2.2)
    sm.cmd_port(C1_GUI, 'CLOSE', timeout=5)
    enable_fly()
    relay.reset_state(stats_only=True)
    qs0 = qstats()

    # Shuffled hop order unique per scenario name (reproducible).
    order = HOPS[1:] + HOPS[:1]
    import zlib as _zlib
    rnd = random.Random(_zlib.crc32(name.encode('utf-8')))
    rnd.shuffle(order)
    hop_interval = 1.2  # 121 cols per hop / 1.2s ~= vanilla 100 chunks/s cap -> continuous backlog

    t0 = time.monotonic()
    next_hop_t = 0.0
    hop_idx = 0
    next_sample_t = 0.0
    rtt_samples, q_samples, sq_samples = [], [], []
    saw_disc = False
    menu_dismissals = 0
    while time.monotonic() - t0 < duration:
        el = time.monotonic() - t0
        if el >= next_hop_t:
            hx, hz = order[hop_idx % len(order)]
            sm.cmd_port(H_GUI, f'RUNCONSOLE tp ALTestClient1 {hx} 150 {hz}', timeout=10)
            hop_idx += 1
            next_hop_t += hop_interval
        if el >= next_sample_t:
            next_sample_t += 0.5
            qs = qstats()
            if 'rttUs' in qs:
                rtt_samples.append(qs['rttUs'] / 1000.0)
            if 'queued' in qs:
                q_samples.append(qs['queued'] / 1024.0)
            sq = squeue()
            if sq >= 0:
                sq_samples.append(sq)
            st_now = state_now()
            if 'world=0' in st_now or 'GuiDisconnected' in st_now or 'GuiGameOver' in st_now:
                saw_disc = True
            elif 'world=1' in st_now and 'gui=' in st_now and 'gui=none' not in st_now:
                sm.cmd_port(C1_GUI, 'CLOSE', timeout=5)
                menu_dismissals += 1
        time.sleep(0.04)

    dur = time.monotonic() - t0
    qs_end = qstats()
    snap = relay.snapshot()
    cc = chunkcheck_once()
    udp_b, tcp_b = snap['sc']['out_bytes'], snap['tcp_sc_bytes']
    total_b = udp_b + tcp_b

    def delta(key):
        return qs_end.get(key, 0) - qs0.get(key, 0)

    vanilla_rx_b = max(0, delta('vanillaRx'))
    stream_rx_b = max(0, delta('streamRx'))
    rec.update({
        'duration_s': round(dur, 2), 'hops_issued': hop_idx,
        'transport': qs_end.get('transport'), 'optimized': qs_end.get('optimized'),
        'wire_mbps_total': round(total_b * 8.0 / dur / 1e6, 3),
        'stream_rx_mbps': round(stream_rx_b * 8.0 / dur / 1e6, 3),
        'vanilla_equiv_mbps': round(vanilla_rx_b * 8.0 / dur / 1e6, 3),
        'vanilla_equiv_mb': round(vanilla_rx_b / 1024.0 / 1024.0, 2),
        'wire_over_stream_ratio': round(total_b / stream_rx_b, 3) if stream_rx_b > 0 else None,
        'rtt_end_ms': round(qs_end.get('rttUs', 0) / 1000.0, 1),
        'rtt_min_ms': round(qs_end.get('minRttUs', 0) / 1000.0, 1),
        'rtt_sample_p50_ms': pct(rtt_samples, 50),
        'rtt_sample_p95_ms': pct(rtt_samples, 95),
        'quic_queued_peak_kb': round(max(q_samples), 1) if q_samples else None,
        'squeue_avg': round(sum(sq_samples) / len(sq_samples), 1) if sq_samples else None,
        'squeue_max': max(sq_samples) if sq_samples else None,
        'chunk_pkts_delta': delta('chunkPkts'),
        'nonLoaded_end': cc.get('nonLoaded'),
        'sent_delta': delta('sent'), 'lost_delta': delta('lost'),
        'quic_declared_loss_pct': round(100.0 * delta('lost') / delta('sent'), 2) if delta('sent') > 0 else None,
        'cong_events_delta': delta('congEvents'),
        'cs_saved_kb': round(delta('csSavedB') / 1024.0, 1),
        'saw_disconnected': saw_disc, 'menu_dismissals': menu_dismissals,
        'relay_sc_delay_p50_ms': snap['sc']['delay_p50_ms'],
        'relay_sc_delay_p95_ms': snap['sc']['delay_p95_ms'],
        'relay_sc_delay_max_ms': snap['sc']['delay_max_ms'],
        'relay_sc_drop_loss': snap['sc']['drop_loss'],
        'relay_sc_drop_queue': snap['sc']['drop_queue'],
    })
    group.setdefault('scenarios', {})[name] = rec
    sm.log(f"[{name}] trans={rec['transport']} wire={rec['wire_mbps_total']}Mbps vanEq={rec['vanilla_equiv_mbps']}Mbps "
           f"({rec['vanilla_equiv_mb']}MB) sqAvg/Max={rec['squeue_avg']}/{rec['squeue_max']} "
           f"rttP50/P95={rec['rtt_sample_p50_ms']}/{rec['rtt_sample_p95_ms']}ms "
           f"scDelayP50/P95={rec['relay_sc_delay_p50_ms']}/{rec['relay_sc_delay_p95_ms']}ms nlEnd={rec['nonLoaded_end']} disc={saw_disc}")
    leave_world()
    save()


def run_bh(name, blackhole_s, group, client_extra=None):
    clear_adv(C1_GUI, False)
    clear_adv(H_GUI, True)
    apply_adv(C1_GUI, False, client_extra or {})
    relay.configure(delay_ms=30, jitter_ms=5, loss=0.005, sc_rate_bps=20_000_000, cs_rate_bps=20_000_000)
    leave_world()
    joined, join_s, st = join_clean(relay, timeout=25)
    sm.cmd_port(C1_GUI, 'SETAUTORE false', timeout=10)
    rec = {'kind': 'blackhole', 'blackhole_s': blackhole_s, 'joined': joined, 'join_s': join_s}
    if not joined:
        rec['error'] = st[:200]
        group.setdefault('scenarios', {})[name] = rec
        save()
        leave_world()
        return
    time.sleep(2.0)
    qs_before = qstats()
    rec['transport_before'] = qs_before.get('transport')
    rec['udp_recv_before'] = qs_before.get('udpRecv', 0)
    relay.set_blackhole(True)
    t_end = time.monotonic() + blackhole_s
    saw_disc = False
    screens = set()
    while time.monotonic() < t_end:
        st_now = state_now()
        for tok in st_now.split():
            if tok.startswith('gui='):
                screens.add(tok)
        if 'GuiDisconnected' in st_now or 'GuiGameOver' in st_now or 'world=0' in st_now:
            saw_disc = True
        time.sleep(0.2)
    relay.set_blackhole(False)
    t_off = time.monotonic()
    flow_after_s = None
    qs_at_off = qstats()
    base_recv = qs_at_off.get('udpRecv', 0)
    while time.monotonic() - t_off < 8.0:
        qs_now = qstats()
        if qs_now.get('udpRecv', base_recv) > base_recv and flow_after_s is None:
            flow_after_s = round(time.monotonic() - t_off, 2)
        st_now = state_now()
        for tok in st_now.split():
            if tok.startswith('gui='):
                screens.add(tok)
        if 'GuiDisconnected' in st_now or 'GuiGameOver' in st_now or 'world=0' in st_now:
            saw_disc = True
        time.sleep(0.2)
    qs_after = qstats()
    st_final = state_now()
    rec.update({
        'saw_disconnected': saw_disc, 'screens_seen': sorted(screens),
        'survived': not saw_disc and 'world=1' in st_final,
        'resumptions_delta': qs_after.get('resumptions', 0) - qs_before.get('resumptions', 0),
        'recovering': qs_after.get('recovering'),
        'rtt_after_ms': round(qs_after.get('rttUs', 0) / 1000.0, 1) if 'rttUs' in qs_after else None,
        'flow_resumed_after_off_s': flow_after_s,
        'transport_after': qs_after.get('transport'),
    })
    group.setdefault('scenarios', {})[name] = rec
    sm.log(f"[{name}] bh={blackhole_s}s pre={rec['transport_before']} survived={rec['survived']} "
           f"resum+={rec['resumptions_delta']} flowAfter={flow_after_s}s transAfter={rec['transport_after']} screens={rec['screens_seen']}")
    leave_world()
    save()


def preflight():
    relay.configure(delay_ms=45, jitter_ms=15, loss=0.02, cs_rate_bps=10_000_000, sc_rate_bps=20_000_000)
    out = {'rounds': []}
    state['preflight'] = out
    for i in range(2):
        st_res = {}
        th = threading.Thread(target=lambda: st_res.setdefault('raw', sm.cmd_port(H_GUI, 'STALLWATCH 14', timeout=30)), daemon=True)
        th.start()
        time.sleep(0.5)
        relay.configure(delay_ms=45, jitter_ms=15, loss=0.02, cs_rate_bps=10_000_000, sc_rate_bps=20_000_000)
        joined, join_s, st = join_clean(relay, timeout=22)
        qs = qstats()
        hx, hz = HOPS[i * 4]
        sm.cmd_port(H_GUI, f'RUNCONSOLE tp ALTestClient1 {hx} 150 {hz}', timeout=10)
        ok, ls = leave_world()
        th.join(timeout=30)
        raw = st_res.get('raw', 'none')
        out['rounds'].append({'joined': joined, 'join_s': join_s, 'transport': qs.get('transport'),
                              'leave_ok': ok, 'leave_s': ls, 'stall': raw[:800]})
        sm.log(f'[preflight {i+1}] joined={joined} trans={qs.get("transport")} join={join_s}s leave={ok}/{ls}s stall={raw[:120]}')
        save()
    ok_all = all(r['joined'] and r['leave_ok'] for r in out['rounds'])
    # Parse count= and maxMs=
    stalls_ok = True
    for r in out['rounds']:
        s = r['stall']
        try:
            cnt = int(s.split('count=')[1].split()[0])
            mx = int(s.split('maxMs=')[1].split()[0])
            if cnt > 1 or mx > 1500:
                stalls_ok = False
        except Exception:
            stalls_ok = False
    out['ok'] = ok_all and stalls_ok
    save()
    return out['ok']


def main():
    global relay
    relay = WeakNetRelay(RELAY_PORT, LAN_PORT)
    relay.configure()
    logs = []
    try:
        # Preflight on G1 host config
        h_pid, h_out = boot_host('g1', 'bbr', 0, vd=5)
        c_pid, c_out, wn_dir = boot_client()
        logs.append(('g1_c1', c_out, wn_dir))
        ok_pre = preflight()
        if not ok_pre:
            sm.log('PREFLIGHT FAILED -> aborting before full matrix')
            return
        if '--preflight-only' in sys.argv:
            sm.log('PREFLIGHT ONLY PASSED -> clean exit')
            return

        g1 = {'congestion': 'bbr', 'grace': 0, 'scenarios': {}}
        state['groups']['g1_bbr_g0'] = g1

        mild = dict(delay_ms=45, jitter_ms=20, loss=0.03, cs_drop_next=0,
                    cs_rate_bps=8_000_000, sc_rate_bps=20_000_000)
        punch1 = dict(delay_ms=50, jitter_ms=25, loss=0.02, cs_drop_next=1,
                      cs_rate_bps=8_000_000, sc_rate_bps=20_000_000)
        punch2 = dict(delay_ms=50, jitter_ms=25, loss=0.02, cs_drop_next=2,
                      cs_rate_bps=8_000_000, sc_rate_bps=20_000_000)
        pairs = [('t250_q1500', '250', '1500'), ('t600_q2000', '600', '2000'),
                 ('t1000_q3000', '1000', '3000'), ('t1500_q4000', '1500', '4000')]
        for rnd in (1, 2, 3):
            for label, td, qt in pairs:
                cfg = {'quic.resumeGraceSeconds': '0', 'connect.tcpDelayMillis': td, 'connect.quicTimeoutMillis': qt}
                run_hs(f'mild_{label}_r{rnd}', cfg, mild, g1)
            for label, td, qt in pairs:
                cfg = {'quic.resumeGraceSeconds': '0', 'connect.tcpDelayMillis': td, 'connect.quicTimeoutMillis': qt}
                run_hs(f'punch1_{label}_r{rnd}', cfg, punch1, g1)
        for rnd in (1, 2):
            for label, td, qt in pairs:
                cfg = {'quic.resumeGraceSeconds': '0', 'connect.tcpDelayMillis': td, 'connect.quicTimeoutMillis': qt}
                run_hs(f'punch2_{label}_r{rnd}', cfg, punch2, g1)

        bw4 = dict(delay_ms=30, jitter_ms=5, loss=0.01, cs_rate_bps=4_000_000, sc_rate_bps=4_000_000,
                   max_queue_s=2.5)
        cg0 = {'quic.resumeGraceSeconds': '0'}
        bw_cases = [
            ('bw4_base_r1', cg0, {}),
            ('bw4_base_r2', cg0, {}),
            ('bw4_adapt_r1', cg0, {'compression.adaptive': 'true'}),
            ('bw4_adapt_r2', cg0, {'compression.adaptive': 'true'}),
            ('bw4_tq20_adapt', cg0, {'compression.adaptive': 'true', 'chunks.targetQueueMillis': '20'}),
            ('bw4_tq120_adapt', cg0, {'compression.adaptive': 'true', 'chunks.targetQueueMillis': '120'}),
            ('bw4_pacing_off_r1', cg0, {'pacing.enabled': 'false'}),
            ('bw4_pacing_off_r2', cg0, {'pacing.enabled': 'false'}),
            ('bw4_lvl5', cg0, {'compression.level': '5'}),
            ('bw4_lvl5_adapt', cg0, {'compression.level': '5', 'compression.adaptive': 'true'}),
        ]
        for name, cc, sc in bw_cases:
            run_bw(name, cc, sc, bw4, g1, duration=20.0, vd=5)

        g1_errs = []
        for tag, p, gd in logs + [('g1_host', h_out, sm.H_GDIR)]:
            g1_errs.extend(sm.assert_clean(tag, sm.read_all_logs(gd, p)))
        g1['log_errors'] = g1_errs[:12]
        save()

        # Group 2: bbr, production grace=15 -> blackhole survival
        leave_world()
        stop_host_only(h_pid)
        relay.reset_state(stats_only=False)
        relay.configure()
        g2 = {'congestion': 'bbr', 'grace': 15, 'scenarios': {}}
        state['groups']['g2_bbr_g15'] = g2
        h_pid2, h_out2 = boot_host('g2', 'bbr', 15, vd=5)
        for bh_s in (3, 6, 9, 12):
            run_bh(f'bh_{bh_s}s', bh_s, g2, client_extra={'quic.resumeGraceSeconds': '15'})

        # Group 3: cubic, grace=15 -> bandwidth + blackhole comparison
        leave_world()
        stop_host_only(h_pid2)
        relay.reset_state(stats_only=False)
        relay.configure()
        g3 = {'congestion': 'cubic', 'grace': 15, 'scenarios': {}}
        state['groups']['g3_cubic_g15'] = g3
        h_pid3, h_out3 = boot_host('g3', 'cubic', 15, vd=5)
        run_bw('cub_bw4_base_r1', {}, {}, bw4, g3, duration=20.0, vd=5)
        run_bw('cub_bw4_base_r2', {}, {}, bw4, g3, duration=20.0, vd=5)
        run_bw('cub_bw4_adapt_r1', {}, {'compression.adaptive': 'true'}, bw4, g3, duration=20.0, vd=5)
        run_bw('cub_bw4_adapt_r2', {}, {'compression.adaptive': 'true'}, bw4, g3, duration=20.0, vd=5)
        run_bh('cub_bh_9s', 9, g3, client_extra={'quic.resumeGraceSeconds': '15'})

        errs2 = []
        for tag, p, gd in [('g3_host', h_out3, sm.H_GDIR), ('c1_all', c_out, wn_dir)]:
            errs2.extend(sm.assert_clean(tag, sm.read_all_logs(gd, p)))
        g3['log_errors'] = errs2[:12]
        state['assertions'] = {'logs_clean': not (g1.get('log_errors') or errs2)}
        save()
    except Exception:
        import traceback
        state['fatal'] = traceback.format_exc()
        sm.log('FATAL ' + state['fatal'][-600:])
        save()
    finally:
        try:
            sm.stop_all()
        except Exception as e:
            sm.log('stop_all err ' + repr(e))
        if relay is not None:
            relay.close()
        time.sleep(3)
        alive = [p[0] for p in sm.procs if sm.is_pid_alive(p[1])]
        state['leftover_alive_procs'] = alive
        save()
        sm.log('M3 CLEAN LAB DONE leftover alive=' + str(alive))


if __name__ == '__main__':
    if '--selfcheck' in sys.argv:
        import inspect
        sig = set(inspect.signature(WeakNetRelay.configure).parameters)
        print('selfcheck ok, configure params:', sorted(sig), 'HOPS:', len(HOPS), 'POP exists:', os.path.isdir(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'wbkit', 'perf', 'populated_save')))
        sys.exit(0)
    main()
