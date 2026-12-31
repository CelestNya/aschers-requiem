# -*- coding: utf-8 -*-
"""M3 refinement: saturated 2 Mbps downlink trade-offs + fine tcpDelay trade-off + forced-QUIC blackhole limits."""
import json
import os
import random
import sys
import time
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import al_smoke as sm
from weaknet_relay import WeakNetRelay
from al_lab_common import (
    RELAY_PORT, HOPS, H_GUI, C1_GUI, clear_adv, apply_adv, qstats, state_now,
    squeue, leave_world, enable_fly, boot_host, boot_client, stop_host_only, join_clean,
)

OUT_DIR = os.path.join(sm.PROJ, 'ab_lab', 'AL_M3_REFINE')
os.makedirs(OUT_DIR, exist_ok=True)
RESULT_JSON = os.path.join(OUT_DIR, 'results.json')
state = {'groups': {}, 'fatal': None}
relay = None

# Fixed generous client handshake so bandwidth/blackhole runs never silently drop to TCP via t=250.
HS_FIXED = {'connect.tcpDelayMillis': '1500', 'connect.quicTimeoutMillis': '4000'}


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


def run_hs(name, client_cfg, relay_cfg, group):
    clear_adv(C1_GUI, False)
    apply_adv(C1_GUI, False, client_cfg)
    leave_world()
    relay.configure(**relay_cfg)
    joined, join_s, st = join_clean(relay, timeout=22)
    time.sleep(1.0)
    qs = qstats()
    ok_l, ls_l = leave_world()
    rec = {'kind': 'handshake', 'client_cfg': client_cfg, 'relay_cfg': relay_cfg,
           'joined': joined, 'join_s': join_s, 'transport': qs.get('transport'),
           'leave_ok': ok_l, 'leave_s': ls_l}
    group.setdefault('scenarios', {})[name] = rec
    sm.log(f"[{name}] joined={joined} tr={rec['transport']} join={join_s}s leave={ok_l}/{ls_l}s")
    save()


def run_bw(name, client_cfg, server_cfg, relay_cfg, group, duration=20.0):
    cc_all = dict(HS_FIXED)
    cc_all.update(client_cfg)
    clear_adv(C1_GUI, False)
    clear_adv(H_GUI, True)
    apply_adv(C1_GUI, False, cc_all)
    apply_adv(H_GUI, True, server_cfg)
    sm.cmd_port(H_GUI, 'SETVD 5', timeout=10)
    relay.configure(**relay_cfg)
    leave_world()
    joined, join_s, st = join_clean(relay, timeout=25)
    rec = {'kind': 'bandwidth', 'client_cfg': cc_all, 'server_cfg': server_cfg,
           'relay_cfg': relay_cfg, 'joined': joined, 'join_s': join_s}
    if not joined:
        rec['error'] = st[:200]
        group.setdefault('scenarios', {})[name] = rec
        save()
        leave_world()
        return

    ax, az = HOPS[0]
    sm.cmd_port(H_GUI, f'RUNCONSOLE tp ALTestClient1 {ax} 150 {az}', timeout=10)
    sm.cmd_port(H_GUI, 'FLY', timeout=10)
    sm.cmd_port(C1_GUI, 'FLY', timeout=10)
    time.sleep(2.0)
    sm.cmd_port(C1_GUI, 'CLOSE', timeout=5)
    enable_fly()
    relay.reset_state(stats_only=True)
    qs0 = qstats()

    order = HOPS[1:] + HOPS[:1]
    rnd = random.Random(zlib.crc32(name.encode('utf-8')))
    rnd.shuffle(order)
    hop_interval = 1.2

    t0 = time.monotonic()
    next_hop_t = 0.0
    next_sample_t = 0.0
    hop_idx = 0
    rtts, infls, cwnds, sqs = [], [], [], []
    saw_disc = False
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
                rtts.append(qs['rttUs'] / 1000.0)
                if qs.get('minRttUs'):
                    infls.append(max(0.0, (qs['rttUs'] - qs['minRttUs']) / 1000.0))
            if 'cwnd' in qs and qs['cwnd'] > 0:
                cwnds.append(qs['cwnd'])
            sq = squeue()
            if sq >= 0:
                sqs.append(sq)
            st_now = state_now()
            if 'world=0' in st_now or 'GuiDisconnected' in st_now or 'GuiGameOver' in st_now:
                saw_disc = True
        time.sleep(0.04)

    dur = time.monotonic() - t0
    qs_end = qstats()
    snap = relay.snapshot()

    def delta(k):
        return qs_end.get(k, 0) - qs0.get(k, 0)

    van_b = max(0, delta('vanillaRx'))
    stream_b = max(0, delta('streamRx'))
    udp_b, tcp_b = snap['sc']['out_bytes'], snap['tcp_sc_bytes']
    total_b = udp_b + tcp_b
    rec.update({
        'duration_s': round(dur, 2), 'transport': qs_end.get('transport'),
        'wire_mbps_total': round(total_b * 8.0 / dur / 1e6, 3),
        'vanilla_equiv_mbps': round(van_b * 8.0 / dur / 1e6, 3),
        'vanilla_equiv_mb': round(van_b / 1048576.0, 2),
        'rtt_min_ms': round(qs_end.get('minRttUs', 0) / 1000.0, 1),
        'rtt_p50_ms': pct(rtts, 50), 'rtt_p95_ms': pct(rtts, 95),
        'rtt_infl_p50_ms': pct(infls, 50), 'rtt_infl_p95_ms': pct(infls, 95),
        'cwnd_avg_kb': round(sum(cwnds) / len(cwnds) / 1024.0, 1) if cwnds else None,
        'squeue_avg': round(sum(sqs) / len(sqs), 1) if sqs else None,
        'squeue_max': max(sqs) if sqs else None,
        'lost_pct': round(100.0 * delta('lost') / delta('sent'), 2) if delta('sent') > 0 else None,
        'cong_events': delta('congEvents'),
        'sc_delay_p50_ms': snap['sc']['delay_p50_ms'], 'sc_delay_p95_ms': snap['sc']['delay_p95_ms'],
        'sc_delay_max_ms': snap['sc']['delay_max_ms'], 'sc_drop_queue': snap['sc']['drop_queue'],
        'saw_disconnected': saw_disc,
    })
    group.setdefault('scenarios', {})[name] = rec
    sm.log(f"[{name}] tr={rec['transport']} vanEq={rec['vanilla_equiv_mbps']}Mbps wire={rec['wire_mbps_total']}Mbps "
           f"rttInflP50/P95={rec['rtt_infl_p50_ms']}/{rec['rtt_infl_p95_ms']}ms sqAvg={rec['squeue_avg']} "
           f"scDelP95={rec['sc_delay_p95_ms']}ms tr={rec['transport']} disc={saw_disc}")
    leave_world()
    save()


def run_bh(name, blackhole_s, group):
    cc_all = dict(HS_FIXED, **{'quic.resumeGraceSeconds': '15'})
    clear_adv(C1_GUI, False)
    apply_adv(C1_GUI, False, cc_all)
    relay.configure(delay_ms=30, jitter_ms=5, loss=0.005, sc_rate_bps=20_000_000, cs_rate_bps=20_000_000)
    leave_world()
    joined, join_s, st = join_clean(relay, timeout=25)
    sm.cmd_port(C1_GUI, 'SETAUTORE false', timeout=10)
    rec = {'kind': 'blackhole', 'blackhole_s': blackhole_s, 'joined': joined, 'join_s': join_s}
    if not joined:
        rec['error'] = st[:200]
        group.setdefault('scenarios', {})[name] = rec
        save()
        return
    time.sleep(2.0)
    qs_before = qstats()
    rec['transport_before'] = qs_before.get('transport')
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
    while time.monotonic() - t_off < 10.0:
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
        'flow_resumed_after_off_s': flow_after_s, 'transport_after': qs_after.get('transport'),
    })
    group.setdefault('scenarios', {})[name] = rec
    sm.log(f"[{name}] bh={blackhole_s}s pre={rec['transport_before']} survived={rec['survived']} "
           f"resum+={rec['resumptions_delta']} flowAfter={flow_after_s}s trAfter={rec['transport_after']} screens={rec['screens_seen']}")
    leave_world()
    save()


def main():
    global relay
    relay = WeakNetRelay(RELAY_PORT, 28855)
    relay.configure()
    try:
        # Phase A + B on bbr host
        h_pid, h_out = boot_host('r1', 'bbr', 0, vd=5)
        c_pid, c_out, wn_dir = boot_client(tag='m3r_c1', gdir_name='m3r_c1')
        g1 = {'scenarios': {}}
        state['groups']['g1'] = g1

        # Saturated 2 Mbps downlink (offered stream ~2.5 Mbps > cap)
        bw2 = dict(delay_ms=30, jitter_ms=5, loss=0.01, cs_rate_bps=8_000_000, sc_rate_bps=2_000_000,
                   max_queue_s=2.0)
        cg = {'quic.resumeGraceSeconds': '0'}
        for name, cc_extra, sc in [
            ('s2_base_r1', {}, {}),
            ('s2_adapt_r1', {}, {'compression.adaptive': 'true'}),
            ('s2_base_r2', {}, {}),
            ('s2_adapt_r2', {}, {'compression.adaptive': 'true'}),
            ('s2_base_r3', {}, {}),
            ('s2_adapt_r3', {}, {'compression.adaptive': 'true'}),
            ('s2_tq20_adapt', {}, {'compression.adaptive': 'true', 'chunks.targetQueueMillis': '20'}),
            ('s2_tq120_adapt', {}, {'compression.adaptive': 'true', 'chunks.targetQueueMillis': '120'}),
            ('s2_pacing_off_r1', {}, {'pacing.enabled': 'false'}),
            ('s2_pacing_off_r2', {}, {'pacing.enabled': 'false'}),
        ]:
            ccfg = dict(cg, **cc_extra)
            run_bw(name, ccfg, sc, bw2, g1, duration=20.0)

        # Fine handshake candidates on punch1, punch2, and dead-UDP (tcp fallback penalty)
        cand = [('t1000_q3000', '1000', '3000'), ('t1500_q4000', '1500', '4000'),
                ('t1800_q4500', '1800', '4500'), ('t2000_q5000', '2000', '5000')]
        base_udp_dead = dict(delay_ms=30, jitter_ms=5, loss=0.0, udp_blackhole=True)
        for rnd in (1, 2, 3):
            for label, td, qt in cand + [('base_t250_q1500', '250', '1500')]:
                cfg = {'quic.resumeGraceSeconds': '0', 'connect.tcpDelayMillis': td, 'connect.quicTimeoutMillis': qt}
                run_hs(f'udpbh_{label}_r{rnd}', cfg, base_udp_dead, g1)
        for rnd in (1, 2, 3, 4, 5, 6):
            for label, td, qt in cand:
                cfg = {'quic.resumeGraceSeconds': '0', 'connect.tcpDelayMillis': td, 'connect.quicTimeoutMillis': qt}
                run_hs(f'punch1_{label}_r{rnd}', cfg,
                       dict(delay_ms=50, jitter_ms=25, loss=0.02, cs_drop_next=1), g1)
        for rnd in (1, 2, 3, 4):
            for label, td, qt in cand:
                cfg = {'quic.resumeGraceSeconds': '0', 'connect.tcpDelayMillis': td, 'connect.quicTimeoutMillis': qt}
                run_hs(f'punch2_{label}_r{rnd}', cfg,
                       dict(delay_ms=50, jitter_ms=25, loss=0.02, cs_drop_next=2), g1)

        g1['log_errors'] = sm.assert_clean('r1_host', sm.read_all_logs(sm.H_GDIR, h_out))[:10]
        save()

        # Phase C: forced-QUIC blackhole boundary on bbr grace=15
        leave_world()
        stop_host_only(h_pid)
        relay.configure()
        g2 = {'scenarios': {}}
        state['groups']['g2_bh'] = g2
        h_pid2, h_out2 = boot_host('r2', 'bbr', 15, vd=5)
        run_bh('bh_12s_a', 12, g2)
        run_bh('bh_12s_b', 12, g2)
        run_bh('bh_15s', 15, g2)
        run_bh('bh_17s', 17, g2)
        errs = sm.assert_clean('r2_host', sm.read_all_logs(sm.H_GDIR, h_out2))
        g2['log_errors'] = errs[:10]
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
        state['leftover'] = [p[0] for p in sm.procs if sm.is_pid_alive(p[1])]
        save()
        sm.log('REFINE DONE leftover=' + str(state['leftover']))


if __name__ == '__main__':
    main()
