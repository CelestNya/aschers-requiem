# -*- coding: utf-8 -*-
# [审计警告] 本文件仅用于复现/核对旧 KEEL_VS_AL 原始数据。其 do_tour 使用 LOADEDR（以客户端实时坐标为中心）
# 判完成，tp 后客户端尚未到达新点时会拿旧位置区块误判完成（出现 0.05~0.15s 假耗时），并引发后续异常连跳。
# 因此本脚本产出的首访/回访巡回耗时与巡回 ping 已作废撤回，勿用于性能结论。新基准请用 bench_official_claims_v3.py。
"""Head-to-head in modpack: upstream Keel 1.7.10 default (c56868c) vs AschersLink AUTO default.

Isolates ONLY the network jar slot: all other mods, world save template, view distance, JVM flags,
relay link profile and probe commands are identical. Every measured client run is a brand-new
client JVM with a brand-new empty gameDir on D: (guaranteed cold disk cache). Pure factory AUTO
config on both sides (no custom keel.properties written; actual effective values read back via
LegacyNetwork.settings()).
"""
import json
import os
import shutil
import socket
import statistics
import sys
import time

sys.path.insert(0, r'C:\Users\CelestNya\WorkBuddy\系统空间\mc_opt\scripts')
import al_smoke as sm
from weaknet_relay import WeakNetRelay
from win_ports import listening_ports_for_pid

BASELINE_KEEL_JAR = (r'D:\Projects\aschers-requiem\keel-baseline-wt\platform\legacy\versions\1.7.10-forge'
                     r'\build\libs\keel-0.1.0+1.7.10-forge.jar')
AL_JAR = sm.AL_JAR
POP_WORLD = r'C:\Users\CelestNya\WorkBuddy\系统空间\mc_opt\wbkit\perf\populated_save\ABMasterPop'
WORK_ROOT = r'D:\Projects\aschers-requiem\runtime\kb_clients'
OUT_DIR = r'C:\Users\CelestNya\WorkBuddy\系统空间\mc_opt\ab_lab\KEEL_VS_AL'
RESULTS = os.path.join(OUT_DIR, 'results.json')
VIEW_DIST = 6
LOAD_RAD = 5          # core 11x11 = 121 chunk columns fully inside vd=6
LOAD_WANT = (2 * LOAD_RAD + 1) ** 2
STAGE1_SECS = 10.0
HOP_SETTLE_S = 1.0
HOP_TIMEOUT_S = 60.0
HOPS = [(-24, -8), (-8, 216), (-248, -8), (168, 88), (-232, 216)]  # 5 non-overlapping 13x13 pregen centers

GROUPS = {
    'keel_orig': {'jar': BASELINE_KEEL_JAR, 'jar_name': 'keel-0.1.0+1.7.10-forge.jar',
                  'label': '原版 Keel（上游默认 250/1500/adaptive off）'},
    'ascherslink': {'jar': AL_JAR, 'jar_name': 'ascherslink-0.1.0+1.7.10-forge.jar',
                    'label': 'AschersLink AUTO（1500/4000/adaptive on）'},
}
PROFILES = {
    'bw2_clean': {'label': '2Mbps 带宽节流（下行2M/上行512K，单向40ms+0~5ms抖动，0%丢包）',
                  'relay': dict(delay_ms=40.0, jitter_ms=5.0, loss=0.0, cs_rate_bps=512_000,
                                sc_rate_bps=2_000_000, max_queue_s=1.5)},
    'bw2_loss3': {'label': '2Mbps+3%丢包弱网节流（同上 + 双向各3%丢包）',
                  'relay': dict(delay_ms=40.0, jitter_ms=5.0, loss=0.03, cs_rate_bps=512_000,
                                sc_rate_bps=2_000_000, max_queue_s=1.5)},
}

state = {'groups': {}, 'preflight': {}, 'started_at': time.strftime('%Y-%m-%d %H:%M:%S')}


def log(msg):
    line = '[%s] %s' % (time.strftime('%H:%M:%S'), msg)
    print(line, flush=True)
    sm.log(line)


def save():
    os.makedirs(OUT_DIR, exist_ok=True)
    with open(RESULTS, 'w', encoding='utf-8') as f:
        json.dump(state, f, ensure_ascii=False, indent=2)


def free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


def set_option(gdir, key, value):
    p = os.path.join(gdir, 'options.txt')
    txt = open(p, encoding='utf-8', errors='ignore').read() if os.path.exists(p) else ''
    lines = [l for l in txt.splitlines() if not l.startswith(key + ':')]
    lines.append('%s:%s' % (key, value))
    with open(p, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines) + '\n')


def prepare_gdir(gdir, net_jar, net_name):
    os.makedirs(gdir, exist_ok=True)
    mods_dst = os.path.join(gdir, 'mods')
    os.makedirs(mods_dst, exist_ok=True)
    base = []
    for fn in sorted(os.listdir(os.path.join(sm.SRC_GAME_DIR, 'mods'))):
        low = fn.lower()
        if not low.endswith('.jar') or low in sm.EXCLUDE_MODS:
            continue
        if any(k in low for k in ('packprobe', 'keel', 'ascherslink', 'alguiprobe')):
            continue
        shutil.copy2(os.path.join(sm.SRC_GAME_DIR, 'mods', fn), os.path.join(mods_dst, fn))
        base.append(fn)
    shutil.copy2(net_jar, os.path.join(mods_dst, net_name))
    shutil.copy2(sm.PP_SRC, os.path.join(mods_dst, 'zz_packprobe_ab.jar'))
    shutil.copy2(sm.GUI_PROBE, os.path.join(mods_dst, 'alguiprobe-test.jar'))
    cfg_dst = os.path.join(gdir, 'config')
    if not os.path.exists(cfg_dst):
        shutil.copytree(os.path.join(sm.SRC_GAME_DIR, 'config'), cfg_dst)
    # Neutralize any stale AschersLink tuning files in copied config so both groups run pure defaults.
    for fname in ('ascherslink-server.properties', 'ascherslink-client.properties',
                  'ascherslink-lan.properties', 'ascherslink-linkcache.properties'):
        p = os.path.join(cfg_dst, fname)
        if os.path.exists(p):
            with open(p, 'w', encoding='utf-8') as f:
                f.write('')
    # Remove keel.properties if inherited from template config so first-launch defaults are generated fresh.
    kp = os.path.join(cfg_dst, 'keel.properties')
    if os.path.exists(kp):
        os.remove(kp)  # single tiny config file per fresh dir, well below delete guard threshold
    src_opt = os.path.join(sm.SRC_GAME_DIR, 'options.txt')
    if os.path.exists(src_opt):
        shutil.copy2(src_opt, os.path.join(gdir, 'options.txt'))
    set_option(gdir, 'pauseOnLostFocus', 'false')
    set_option(gdir, 'renderDistance', '8')
    os.makedirs(os.path.join(gdir, 'saves'), exist_ok=True)
    with open(os.path.join(gdir, 'eula.txt'), 'w') as f:
        f.write('eula=true\n')
    return base


def stop_tracked_proc(pid, probe_port, tag):
    try:
        if sm.is_pid_alive(pid):
            sm.cmd_port(probe_port, 'SS_SAVE', timeout=10)
    except Exception:
        pass
    try:
        if sm.is_pid_alive(pid):
            sm.post_wm_close(pid)
    except Exception:
        pass
    t0 = time.time()
    while time.time() - t0 < 10 and sm.is_pid_alive(pid):
        time.sleep(0.5)
    if sm.is_pid_alive(pid):
        sm.subprocess.run(['taskkill', '/F', '/T', '/PID', str(pid)], capture_output=True)
        time.sleep(3)
    sm.procs[:] = [p for p in sm.procs if p[1] != pid]


def parse_kv(ret):
    out = {}
    if not ret or not ret.startswith('OK '):
        return {'raw': ret}
    for tok in ret[3:].split(' '):
        if '=' in tok:
            k, v = tok.split('=', 1)
            try:
                out[k] = int(v)
            except ValueError:
                try:
                    out[k] = float(v)
                except ValueError:
                    out[k] = v
    return out


def keel_cfg(port, keys):
    out = {}
    for k in keys:
        r = sm.cmd_port(port, 'KEELCFG ' + k, timeout=8)
        out[k] = r[3:].strip() if r.startswith('OK ') else r
    return out


def qstats(c_gui):
    return parse_kv(sm.cmd_port(c_gui, 'QSTATS', timeout=8))


def client_state(c_probe):
    return sm.cmd_port(c_probe, 'STATE', timeout=5)


def loaded_n(c_gui):
    r = sm.cmd_port(c_gui, 'LOADEDR %d' % LOAD_RAD, timeout=8)
    d = parse_kv(r)
    return d.get('loaded', -1), d.get('of', LOAD_WANT)


def squeue(h_gui):
    r = sm.cmd_port(h_gui, 'SQUEUE', timeout=6)
    return parse_kv(r).get('squeue', -1)


def enable_fly_ports(h_gui, c_gui):
    sm.cmd_port(h_gui, 'RUNCONSOLE gamemode 1 ALTestClient1', timeout=10)
    sm.cmd_port(h_gui, 'FLY', timeout=10)
    sm.cmd_port(c_gui, 'FLY', timeout=10)


def leave_ports(c_gui, c_probe, h_gui, timeout=22.0):
    sm.cmd_port(c_gui, 'DISCONNECT', timeout=15)
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout:
        st = client_state(c_probe)
        online = sm.cmd_port(h_gui, 'ONLINE', timeout=6)
        if 'world=0' in st and 'ALTestClient1' not in online:
            time.sleep(0.3)
            return True, round(time.monotonic() - t0, 2)
        if 'GuiDisconnected' in st:
            sm.cmd_port(c_gui, 'CLOSE', timeout=5)
        time.sleep(0.25)
    return False, round(time.monotonic() - t0, 2)


def delta_stats(snap_a, snap_b, qs_a, qs_b, wall):
    wire_b = (snap_b['sc']['out_bytes'] - snap_a['sc']['out_bytes']) + (snap_b.get('tcp_sc_bytes', 0) - snap_a.get('tcp_sc_bytes', 0))
    d = {
        'wall_s': round(wall, 2),
        'wire_rx_mb': round(wire_b / 1e6, 3),
        'wire_mbps': round(wire_b * 8.0 / wall / 1e6, 3),
        'relay_sc_drop_loss': snap_b['sc']['drop_loss'] - snap_a['sc']['drop_loss'],
        'relay_sc_drop_queue': snap_b['sc']['drop_queue'] - snap_a['sc']['drop_queue'],
        'sc_delay_p50_ms': snap_b['sc'].get('delay_p50_ms'),
        'sc_delay_p95_ms': snap_b['sc'].get('delay_p95_ms'),
    }
    if qs_a.get('vanillaRx') is not None and qs_b.get('vanillaRx') is not None:
        d['vanilla_rx_mb'] = round((qs_b['vanillaRx'] - qs_a['vanillaRx']) / 1e6, 3)
        d['vanilla_rx_mbps'] = round((qs_b['vanillaRx'] - qs_a['vanillaRx']) * 8.0 / wall / 1e6, 3)
    if qs_a.get('streamRx') is not None and qs_b.get('streamRx') is not None:
        d['stream_rx_mb'] = round((qs_b['streamRx'] - qs_a['streamRx']) / 1e6, 3)
        d['stream_rx_mbps'] = round((qs_b['streamRx'] - qs_a['streamRx']) * 8.0 / wall / 1e6, 3)
    return d


def do_tour(group, c_gui, c_probe, h_gui, relay, stage_name):
    ping_start = sm.cmd_port(h_gui, 'PINGSTART 100', timeout=10)
    snap_a = relay.snapshot()
    qs_a = qstats(c_gui)
    t0 = time.monotonic()
    hops_out = []
    sq_peak = -1
    for x, z in HOPS:
        th0 = time.monotonic()
        sm.cmd_port(h_gui, 'RUNCONSOLE tp ALTestClient1 %d 150 %d' % (x, z), timeout=10)
        done = False
        stalled_zero_wire = False
        last_l = -1
        prev_l = -1
        last_l_change = time.monotonic()
        while time.monotonic() - th0 < HOP_TIMEOUT_S:
            l, _ = loaded_n(c_gui)
            last_l = l
            sq = squeue(h_gui)
            if sq > sq_peak:
                sq_peak = sq
            if l >= LOAD_WANT:
                done = True
                break
            if l != prev_l:
                prev_l = l
                last_l_change = time.monotonic()
            if time.monotonic() - last_l_change > 15.0 and time.monotonic() - th0 > 15.0:
                stalled_zero_wire = True
                break
            time.sleep(0.4)
        t_load = time.monotonic() - th0
        if done:
            time.sleep(HOP_SETTLE_S)
        st = client_state(c_probe)
        hops_out.append({'x': x, 'z': z, 'loaded_core': last_l, 'done': done,
                         'stalled_zero_wire': stalled_zero_wire,
                         't_to_121_s': round(t_load, 2),
                         'disconnected': 'GuiDisconnected' in st,
                         'gui': st.split('gui=')[-1].split()[0] if 'gui=' in st else ''})
        if 'GuiDisconnected' in st or 'world=0' in st:
            break
    wall = time.monotonic() - t0
    ping = sm.cmd_port(h_gui, 'PINGSTOP', timeout=10)
    snap_b = relay.snapshot()
    qs_b = qstats(c_gui)
    ds = delta_stats(snap_a, snap_b, qs_a, qs_b, wall)
    ds['hops'] = hops_out
    ds['hops_done'] = sum(1 for h in hops_out if h['done'])
    ts = [h['t_to_121_s'] for h in hops_out if h['done']]
    ds['hop_t_mean_s'] = round(statistics.mean(ts), 2) if ts else None
    ds['hop_t_median_s'] = round(statistics.median(ts), 2) if ts else None
    ds['squeue_peak'] = sq_peak
    ds['ping'] = parse_kv(ping)
    ds['ping_raw'] = ping
    ds['qs_end_transport'] = qs_b.get('transport')
    ds['ping_start_ret'] = ping_start
    return ds


def boot_host(group):
    g = GROUPS[group]
    h_gdir = os.path.join(WORK_ROOT, 'host_' + group)
    prepare_gdir(h_gdir, g['jar'], g['jar_name'])
    save_dst = os.path.join(h_gdir, 'saves', sm.SCRATCH_SAVE)
    shutil.copytree(POP_WORLD, save_dst, dirs_exist_ok=True)
    hp_port, hg_port = free_port(), free_port()
    tag = 'kbh_' + group + '_' + str(int(time.time()) % 100000)
    pid, out_log = sm.launch_client_like(tag, h_gdir, sm.REF['username'], sm.REF['uuid'], '6144m', hp_port, hg_port)
    sm.wait_probe_ready('kbh_' + group, pid, hp_port, need_menu=True, timeout=320)
    sm.cmd_port(hp_port, 'LOAD ' + sm.SCRATCH_SAVE, timeout=60)
    t0 = time.time()
    while time.time() - t0 < 150:
        st = sm.cmd_port(hp_port, 'STATE', timeout=10)
        if 'world=1' in st and 'gui=none' in st and ('save=' + sm.SCRATCH_SAVE) in st:
            break
        time.sleep(2)
    else:
        raise RuntimeError('host world load timeout')
    sm.cmd_port(hp_port, 'SS_NOPAUSE', timeout=10)
    time.sleep(2)
    vd_ret = sm.cmd_port(hg_port, 'SETVDV %d' % VIEW_DIST, timeout=10)
    sm.cmd_port(hg_port, 'RUNCONSOLE setworldspawn %d 150 %d' % (HOPS[0][0], HOPS[0][1]), timeout=10)
    sh = sm.cmd_port(hp_port, 'SHARELAN', timeout=30)
    time.sleep(2)
    lan_info = sm.cmd_port(hg_port, 'LANINFO', timeout=10)
    tcp_ports, udp_ports = listening_ports_for_pid(pid)
    cand_tcp = [p for p in tcp_ports if p not in (hp_port, hg_port)]
    lan_tcp = cand_tcp[0] if cand_tcp else 0
    # cross-check LANINFO port if present in listening ports
    li_port = parse_kv(lan_info).get('port')
    if isinstance(li_port, int) and li_port in tcp_ports and li_port not in (hp_port, hg_port):
        lan_tcp = li_port
    udp_cand = [p for p in udp_ports if p not in (137, 138, 1900, 5353, 5355)]
    lan_udp = lan_tcp if lan_tcp in udp_cand else (udp_cand[0] if udp_cand else lan_tcp)
    cfg_keys = ['connect.tcpDelayMillis', 'connect.quicTimeoutMillis', 'compression.adaptive',
                'quic.congestion', 'quic.resumeGraceSeconds', 'chunkCache.persistent']
    h_cfg = keel_cfg(hg_port, cfg_keys)
    info = {'pid': pid, 'out_log': out_log, 'probe_port': hp_port, 'gui_port': hg_port,
            'lan_tcp': lan_tcp, 'lan_udp': lan_udp, 'tcp_ports': tcp_ports, 'udp_ports': udp_ports,
            'sharelan': sh, 'lan_info': lan_info, 'vd': vd_ret, 'keel_cfg': h_cfg}
    log('host %s ready pid=%d lan_tcp=%s lan_udp=%s cfg=%s' % (group, pid, lan_tcp, lan_udp, json.dumps(h_cfg, ensure_ascii=False)))
    return info


def run_cold(group, profile, rep, host_info):
    g = GROUPS[group]
    pf = PROFILES[profile]
    client_root = WORK_ROOT
    os.makedirs(client_root, exist_ok=True)
    gdir = os.path.join(client_root, 'cli_%s_%s_r%d' % (group, profile, rep))
    if os.path.exists(gdir):
        gdir = gdir + '_t%d' % int(time.time())
    prepare_gdir(gdir, g['jar'], g['jar_name'])
    cp_port, cg_port = free_port(), free_port()
    rl_port = free_port()
    while rl_port in (cp_port, cg_port):
        rl_port = free_port()
    relay = WeakNetRelay(rl_port, host_info['lan_tcp'], udp_server_port=host_info['lan_udp'])
    relay.configure(**pf['relay'])
    tag = 'kb_%s_%s_r%d' % (group, profile, rep)
    c_pid = None
    c_log = None
    res = {'group': group, 'profile': profile, 'rep': rep, 'gdir': gdir, 'relay_port': rl_port}
    try:
        c_pid, c_log = sm.launch_client_like(tag, gdir, 'ALTestClient1',
                                             '12345678-1234-1234-1234-000000000099',
                                             '4096m', cp_port, cg_port)
        res['c_pid'] = c_pid
        sm.wait_probe_ready(tag, c_pid, cp_port, need_menu=True, timeout=300)
        cfg_keys = ['connect.tcpDelayMillis', 'connect.quicTimeoutMillis', 'compression.adaptive',
                    'quic.congestion', 'quic.resumeGraceSeconds', 'chunkCache.persistent']
        res['client_keel_cfg'] = keel_cfg(cg_port, cfg_keys)
        # Neutralize link cache / auto-reconnect only if the command exists (AL-specific, ignored on baseline Keel).
        sm.cmd_port(cg_port, 'CLEAR_LINKMEM', timeout=6)
        sm.cmd_port(cg_port, 'SETAUTORE false', timeout=6)
        relay.reset_state(stats_only=False)
        time.sleep(0.5)
        t0 = time.monotonic()
        sm.cmd_port(cp_port, 'CONNECT 127.0.0.1 %d' % rl_port, timeout=15)
        joined = False
        while time.monotonic() - t0 < 45:
            st = client_state(cp_port)
            if 'world=1' in st:
                if 'GuiGameOver' in st:
                    sm.cmd_port(cg_port, 'REVIVE', timeout=15)
                    time.sleep(0.4)
                    continue
                joined = True
                break
            if 'GuiDisconnected' in st:
                res['early_disconnect_state'] = st
                break
            time.sleep(0.25)
        res['joined'] = joined
        res['join_s'] = round(time.monotonic() - t0, 2)
        res['state_after_join'] = client_state(cp_port)
        if not joined:
            res['ok'] = False
            return res
        sm.cmd_port(cg_port, 'CLOSE', timeout=6)
        enable_fly_ports(host_info['gui_port'], cg_port)
        sm.cmd_port(cg_port, 'SETAUTORE false', timeout=6)
        qs_join = qstats(cg_port)
        res['transport_after_join'] = qs_join.get('transport')
        res['qs_after_join'] = qs_join

        # Stage 1: initial chunks settle under throttle (fixed 10s window)
        p1_start = sm.cmd_port(host_info['gui_port'], 'PINGSTART 100', timeout=10)
        s1_a = relay.snapshot()
        q1_a = qstats(cg_port)
        w1a = time.monotonic()
        sq1 = []
        while time.monotonic() - w1a < STAGE1_SECS:
            sq1.append(squeue(host_info['gui_port']))
            time.sleep(0.5)
        w1b = time.monotonic()
        p1 = parse_kv(sm.cmd_port(host_info['gui_port'], 'PINGSTOP', timeout=10))
        s1_b = relay.snapshot()
        q1_b = qstats(cg_port)
        s1 = delta_stats(s1_a, s1_b, q1_a, q1_b, w1b - w1a)
        l_after1, _ = loaded_n(cg_port)
        s1['loaded_core_end'] = l_after1
        s1['squeue_max'] = max(sq1) if sq1 else -1
        s1['ping'] = p1
        s1['ping_start'] = p1_start
        res['stage1_initial_10s'] = s1

        # Stage 2: first-visit tour of 5 non-overlapping areas
        res['stage2_tour_first'] = do_tour(group, cg_port, cp_port, host_info['gui_port'], relay, 'first')
        # Stage 3: return-visit tour of same 5 areas (cache/delta reuse)
        res['stage3_tour_return'] = do_tour(group, cg_port, cp_port, host_info['gui_port'], relay, 'return')

        res['state_before_leave'] = client_state(cp_port)
        l_ok, l_s = leave_ports(cg_port, cp_port, host_info['gui_port'])
        res['leave_ok'] = l_ok
        res['leave_s'] = l_s
        res['ok'] = True
        return res
    finally:
        try:
            relay.close()
        except Exception:
            pass
        if c_pid:
            stop_tracked_proc(c_pid, cp_port, tag)
        try:
            lines = open(c_log, encoding='utf-8', errors='ignore').read().splitlines() if c_log and os.path.exists(c_log) else []
            res['client_log_errors'] = [l.strip()[:180] for l in lines
                                        if ('Exception' in l or 'FATAL' in l)
                                        and 'onDisconnect' not in l and 'Disconnected' not in l][:10]
        except Exception as e:
            res['client_log_errors'] = ['err_collect:' + str(e)]


def main():
    if '--selfcheck' in sys.argv:
        for k in GROUPS:
            assert os.path.isfile(GROUPS[k]['jar']), GROUPS[k]['jar']
        assert os.path.isdir(POP_WORLD)
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind(('127.0.0.1', 0))
        s.listen(1)
        ptest = s.getsockname()[1]
        tps, _ = listening_ports_for_pid(os.getpid())
        s.close()
        assert ptest in tps, 'iphlpapi port lookup failed: expected %s in %s' % (ptest, tps)
        print('SELF_CHECK_OK port_lookup=%d' % ptest)
        return
    only_preflight = '--preflight-only' in sys.argv
    if os.path.exists(RESULTS):
        try:
            old = json.load(open(RESULTS, encoding='utf-8'))
            if old.get('preflight', {}).get('ok'):
                state['preflight'] = old['preflight']
        except Exception:
            pass
    os.makedirs(WORK_ROOT, exist_ok=True)
    sm.stop_all()
    time.sleep(3)
    try:
        # Preflight: verify baseline Keel probe compat (QSTATS, ping th, LOADEDR, clean disconnect, KEELCFG defaults)
        if not state.get('preflight', {}).get('ok'):
            log('PREFLIGHT on baseline Keel starting...')
            h_info = boot_host('keel_orig')
            # Short single-hop probe check instead of full run to keep preflight quick
            relay = WeakNetRelay(free_port(), h_info['lan_tcp'], udp_server_port=h_info['lan_udp'])
            relay.configure(**PROFILES['bw2_clean']['relay'])
            gdir = os.path.join(WORK_ROOT, 'cli_preflight_keel_%d' % int(time.time()))
            prepare_gdir(gdir, GROUPS['keel_orig']['jar'], GROUPS['keel_orig']['jar_name'])
            cp, cg = free_port(), free_port()
            rlp = relay.listen_addr[1]
            c_pid = None
            try:
                c_pid, clog = sm.launch_client_like('kb_pf_c', gdir, 'ALTestClient1',
                                                    '12345678-1234-1234-1234-000000000099', '4096m', cp, cg)
                sm.wait_probe_ready('kb_pf_c', c_pid, cp, need_menu=True, timeout=300)
                sm.cmd_port(cg, 'CLEAR_LINKMEM', timeout=6)
                sm.cmd_port(cg, 'SETAUTORE false', timeout=6)
                relay.reset_state(stats_only=False)
                time.sleep(0.5)
                sm.cmd_port(cp, 'CONNECT 127.0.0.1 %d' % rlp, timeout=15)
                t0 = time.monotonic()
                while time.monotonic() - t0 < 40 and 'world=1' not in client_state(cp):
                    time.sleep(0.25)
                time.sleep(6)
                qs = qstats(cg)
                joined_before_leave = 'world=1' in client_state(cp)
                sm.cmd_port(h_info['gui_port'], 'PINGSTART 100', timeout=10)
                time.sleep(4)
                pg = sm.cmd_port(h_info['gui_port'], 'PINGSTOP', timeout=10)
                ln = sm.cmd_port(cg, 'LOADEDR %d' % LOAD_RAD, timeout=8)
                l_ok, l_s = leave_ports(cg, cp, h_info['gui_port'])
                cfg_c = keel_cfg(cg, ['connect.tcpDelayMillis', 'connect.quicTimeoutMillis', 'compression.adaptive'])
                state['preflight'] = {'ok': joined_before_leave and l_ok and qs.get('transport') is not None,
                                      'qs': qs, 'ping': pg, 'loaded': ln, 'leave_ok': l_ok, 'leave_s': l_s,
                                      'client_cfg': cfg_c, 'host_cfg': h_info['keel_cfg'],
                                      'relay_port': rlp, 'lan_tcp': h_info['lan_tcp'], 'lan_udp': h_info['lan_udp']}
                save()
                log('PREFLIGHT result: ' + json.dumps(state['preflight'], ensure_ascii=False))
            finally:
                relay.close()
                if c_pid:
                    stop_tracked_proc(c_pid, cp, 'kb_pf_c')
            # stop host
            stop_tracked_proc(h_info['pid'], h_info['probe_port'], 'host')
            time.sleep(4)
            if not state['preflight']['ok']:
                raise RuntimeError('Preflight failed: ' + json.dumps(state['preflight'], ensure_ascii=False))
        if only_preflight:
            sm.stop_all()
            return

        # Main matrix: blocks in A, B, B, A order -> P1 on first two blocks, P2 on last two blocks.
        order = [('keel_orig', 'bw2_clean', 1), ('keel_orig', 'bw2_clean', 2), ('keel_orig', 'bw2_clean', 3)]
        blocks = [
            ('keel_orig', 'bw2_clean'),
            ('ascherslink', 'bw2_clean'),
            ('ascherslink', 'bw2_loss3'),
            ('keel_orig', 'bw2_loss3'),
        ]
        for bi, (grp, prof) in enumerate(blocks):
            block_key = '%s__%s' % (grp, prof)
            existing = state['groups'].get(block_key, [])
            reps_to_run = [r for r in (1, 2, 3) if r not in [x.get('rep') for x in existing]]
            if not reps_to_run:
                continue
            log('=== BLOCK %d: %s / %s (reps %s) ===' % (bi + 1, grp, prof, reps_to_run))
            h_info = boot_host(grp)
            block_list = list(existing)
            try:
                for rep in reps_to_run:
                    log('--- run %s %s r%d start ---' % (grp, prof, rep))
                    r = run_cold(grp, prof, rep, h_info)
                    block_list.append(r)
                    block_list.sort(key=lambda x: x.get('rep', 0))
                    state['groups'][block_key] = block_list
                    save()
                    log('run done ok=%s joined=%s tr=%s join_s=%s s1_wire=%.3fMbps s2_121=%s/%d tmean=%s ping_p95=%s' % (
                        r.get('ok'), r.get('joined'), r.get('transport_after_join'), r.get('join_s'),
                        (r.get('stage1_initial_10s') or {}).get('wire_mbps', 0),
                        (r.get('stage2_tour_first') or {}).get('hops_done'),
                        len((r.get('stage2_tour_first') or {}).get('hops') or []),
                        (r.get('stage2_tour_first') or {}).get('hop_t_mean_s'),
                        ((r.get('stage2_tour_first') or {}).get('ping') or {}).get('p95')))
            finally:
                stop_tracked_proc(h_info['pid'], h_info['probe_port'], 'host_' + grp)
                time.sleep(4)
        state['finished_at'] = time.strftime('%Y-%m-%d %H:%M:%S')
        save()
    finally:
        sm.stop_all()
        time.sleep(3)


if __name__ == '__main__':
    main()
