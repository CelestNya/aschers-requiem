# -*- coding: utf-8 -*-
"""Single-run benchmark aligned to Keel official claims (modpack 1.7.10)."""
import ctypes
import json
import os
import shutil
import sys
import threading
import time

sys.path.insert(0, r'C:\Users\CelestNya\WorkBuddy\系统空间\mc_opt\scripts')
import al_smoke as sm
import al_keel_vs_ascherslink as kb
from weaknet_relay import WeakNetRelay
from win_ports import listening_ports_for_pid
import pregen_query

sm.GUI_PROBE = r'C:\Users\CelestNya\WorkBuddy\系统空间\mc_opt\scripts\asm_check\alguiprobe-lab.jar'
assert os.path.isfile(sm.GUI_PROBE), sm.GUI_PROBE

OUT_DIR = r'C:\Users\CelestNya\WorkBuddy\系统空间\mc_opt\ab_lab\KEEL_OFFICIAL_BENCH'
WORK_ROOT = r'D:\Projects\aschers-requiem\runtime\official_bench_clients'
RESULTS = os.path.join(OUT_DIR, 'results_v3.json')
os.makedirs(OUT_DIR, exist_ok=True)
os.makedirs(WORK_ROOT, exist_ok=True)

LOAD_RAD_CHUNKS = 11
LOAD_WANT = 249
DEADLINE = time.monotonic() + 25 * 60.0

GROUPS = [
    ('vanilla', {'jar': None, 'jar_name': '', 'label': 'no-opt vanilla TCP'}),
    ('keel', {'jar': kb.BASELINE_KEEL_JAR, 'jar_name': 'keel-0.1.0+1.7.10-forge.jar',
              'label': 'upstream Keel c56868c factory default'}),
    ('al', {'jar': kb.AL_JAR, 'jar_name': 'ascherslink-0.1.0+1.7.10-forge.jar',
            'label': 'AschersLink factory AUTO'}),
]

BW2_RELAY = dict(cs_rate_bps=2_000_000, sc_rate_bps=2_000_000, delay_ms=40.0,
                 jitter_ms=0.0, loss=0.0, max_queue_s=(256 * 1024 * 8.0 / 2_000_000))
FAST_RELAY = dict(cs_rate_bps=500_000_000, sc_rate_bps=500_000_000, delay_ms=0.0,
                  jitter_ms=0.0, loss=0.0, max_queue_s=5.0)

PART_B_CENTERS = [(-8, 216), (-248, -8), (168, 88)]

CSV_CACHE = {}


def csv_cached(cx, cz):
    k = (cx, cz)
    if k not in CSV_CACHE:
        CSV_CACHE[k] = pregen_query.csv_for_center(cx, cz, LOAD_WANT)
    return CSV_CACHE[k]


PART_A_CX, PART_A_CZ = -2, -1

state = {'started_at': time.strftime('%Y-%m-%d %H:%M:%S'), 'groups': {}}
save_lock = threading.Lock()
track_lock = threading.Lock()
all_spawned = []


def log(msg):
    line = '[%s] %s' % (time.strftime('%H:%M:%S'), msg)
    print(line, flush=True)
    with save_lock:
        try:
            with open(os.path.join(OUT_DIR, 'run_v3.log'), 'a', encoding='utf-8') as f:
                f.write(line + '\n')
        except Exception:
            pass


def save():
    with save_lock:
        tmp = RESULTS + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(state, f, ensure_ascii=False, indent=2)
        os.replace(tmp, RESULTS)


def avail_gib():
    class M(ctypes.Structure):
        _fields_ = [('dwLength', ctypes.c_ulong), ('dwMemoryLoad', ctypes.c_ulong),
                    ('ullTotalPhys', ctypes.c_ulonglong), ('ullAvailPhys', ctypes.c_ulonglong),
                    ('ullTotalPageFile', ctypes.c_ulonglong), ('ullAvailPageFile', ctypes.c_ulonglong),
                    ('ullTotalVirtual', ctypes.c_ulonglong), ('ullAvailVirtual', ctypes.c_ulonglong),
                    ('s', ctypes.c_ulonglong)]
    m = M()
    m.dwLength = ctypes.sizeof(M)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
    return m.ullAvailPhys / (1024 ** 3)


def kv(s):
    return kb.parse_kv(s)


def register_pid(pid, probe_port, tag):
    with track_lock:
        all_spawned.append((pid, probe_port, tag))


def fast_kill(pids):
    pids = [p for p in pids if p]
    for p in pids:
        if sm.is_pid_alive(p):
            try:
                sm.post_wm_close(p)
            except Exception:
                pass
    t0 = time.time()
    while time.time() - t0 < 6 and any(sm.is_pid_alive(p) for p in pids):
        time.sleep(0.5)
    for p in pids:
        if sm.is_pid_alive(p):
            sm.subprocess.run(['taskkill', '/F', '/T', '/PID', str(p)], capture_output=True)
    time.sleep(2)
    with track_lock:
        alive_ids = {p for p in pids if sm.is_pid_alive(p)}
        sm.procs[:] = [pr for pr in sm.procs if pr[1] not in pids]
    if alive_ids:
        log('WARNING still alive after taskkill: %s' % sorted(alive_ids))
    return sorted(alive_ids)


def prepare_one(gdir, net_jar, net_name):
    os.makedirs(gdir, exist_ok=True)
    mods_dst = os.path.join(gdir, 'mods')
    os.makedirs(mods_dst, exist_ok=True)
    for fn in sorted(os.listdir(os.path.join(sm.SRC_GAME_DIR, 'mods'))):
        low = fn.lower()
        if not low.endswith('.jar') or low in sm.EXCLUDE_MODS:
            continue
        if any(k in low for k in ('packprobe', 'keel', 'ascherslink', 'alguiprobe')):
            continue
        dst = os.path.join(mods_dst, fn)
        if not os.path.exists(dst):
            shutil.copy2(os.path.join(sm.SRC_GAME_DIR, 'mods', fn), dst)
    if net_jar:
        dst = os.path.join(mods_dst, net_name)
        if not os.path.exists(dst):
            shutil.copy2(net_jar, dst)
    for extra, src in (('zz_packprobe_ab.jar', sm.PP_SRC), ('alguiprobe-test.jar', sm.GUI_PROBE)):
        dst = os.path.join(mods_dst, extra)
        if not os.path.exists(dst):
            shutil.copy2(src, dst)
    cfg_dst = os.path.join(gdir, 'config')
    if not os.path.exists(cfg_dst):
        shutil.copytree(os.path.join(sm.SRC_GAME_DIR, 'config'), cfg_dst)
    for fname in ('ascherslink-server.properties', 'ascherslink-client.properties',
                  'ascherslink-lan.properties', 'ascherslink-linkcache.properties'):
        with open(os.path.join(cfg_dst, fname), 'w', encoding='utf-8') as f:
            f.write('')
    with open(os.path.join(cfg_dst, 'keel.properties'), 'w', encoding='utf-8') as f:
        f.write('')
    src_opt = os.path.join(sm.SRC_GAME_DIR, 'options.txt')
    if os.path.exists(src_opt):
        shutil.copy2(src_opt, os.path.join(gdir, 'options.txt'))
    kb.set_option(gdir, 'pauseOnLostFocus', 'false')
    kb.set_option(gdir, 'renderDistance', '10')
    os.makedirs(os.path.join(gdir, 'saves'), exist_ok=True)
    with open(os.path.join(gdir, 'eula.txt'), 'w') as f:
        f.write('eula=true\n')


def prep_group_dirs(gkey, gdef):
    h_gdir = os.path.join(WORK_ROOT, 'host_' + gkey + '_v3')
    prepare_one(h_gdir, gdef['jar'], gdef['jar_name'])
    save_dst = os.path.join(h_gdir, 'saves', sm.SCRATCH_SAVE)
    shutil.copytree(kb.POP_WORLD, save_dst, dirs_exist_ok=True)
    c_gdirs = {}
    for i in (1, 2, 3, 4):
        cg = os.path.join(WORK_ROOT, 'cli_%s_%d_v3' % (gkey, i))
        prepare_one(cg, gdef['jar'], gdef['jar_name'])
        c_gdirs[i] = cg
    return h_gdir, c_gdirs


def launch_group(gkey, h_gdir, c_gdirs):
    clients = {}
    hp_port, hg_port = kb.free_port(), kb.free_port()
    h_pid, h_log = sm.launch_client_like('obh_%s_%d' % (gkey, int(time.time()) % 10000),
                                         h_gdir, sm.REF['username'], sm.REF['uuid'],
                                         '3072m', hp_port, hg_port)
    register_pid(h_pid, hp_port, 'host_' + gkey)

    def spawn_client(i):
        cgdir = c_gdirs[i]
        cp, cg = kb.free_port(), kb.free_port()
        while len({cp, cg}) != 2:
            cp, cg = kb.free_port(), kb.free_port()
        user = 'ALTestClient%d' % i
        uuid_s = '12345678-1234-1234-1234-00000000009%d' % i
        tag = 'oc_%s_c%d_%d' % (gkey, i, int(time.time()) % 10000)
        pid, out_log = sm.launch_client_like(tag, cgdir, user, uuid_s, '2048m', cp, cg)
        register_pid(pid, cp, tag)
        cl = {'idx': i, 'pid': pid, 'cp': cp, 'cg': cg, 'user': user, 'gdir': cgdir,
              'tag': tag, 'out_log': out_log}
        clients[i] = cl
        return cl

    for i in (1, 2, 3):
        log('group %s avail RAM before c%d launch: %.2f GiB' % (gkey, i, avail_gib()))
        spawn_client(i)

    sm.wait_probe_ready('host_' + gkey, h_pid, hp_port, need_menu=True, timeout=340)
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
    vd_ret = sm.cmd_port(hg_port, 'SETVDV %d' % LOAD_RAD_CHUNKS, timeout=10)
    sm.cmd_port(hg_port, 'RUNCONSOLE setworldspawn -24 150 -8', timeout=10)
    for gr in ('doMobSpawning false', 'doRandomTick false', 'doDaylightCycle false', 'doFireTick false'):
        sm.cmd_port(hg_port, 'RUNCONSOLE gamerule ' + gr, timeout=10)
    sh = sm.cmd_port(hp_port, 'SHARELAN', timeout=30)
    time.sleep(2)
    lan_info = sm.cmd_port(hg_port, 'LANINFO', timeout=10)
    tcp_ports, udp_ports = listening_ports_for_pid(h_pid)
    cand_tcp = [p for p in tcp_ports if p not in (hp_port, hg_port)]
    lan_tcp = cand_tcp[0] if cand_tcp else 0
    li_port = kv(lan_info).get('port')
    if isinstance(li_port, int) and li_port in tcp_ports and li_port not in (hp_port, hg_port):
        lan_tcp = li_port
    udp_cand = [p for p in udp_ports if p not in (137, 138, 1900, 5353, 5355)]
    lan_udp = lan_tcp if lan_tcp in udp_cand else (udp_cand[0] if udp_cand else lan_tcp)
    h_info = {'pid': h_pid, 'probe_port': hp_port, 'gui_port': hg_port,
              'lan_tcp': lan_tcp, 'lan_udp': lan_udp, 'vd_set': vd_ret, 'sharelan': sh}

    for i in (1, 2, 3):
        cl = clients[i]
        sm.wait_probe_ready(cl['tag'], cl['pid'], cl['cp'], need_menu=True, timeout=340)
        cl['ready'] = True
    log('group %s host + 3 clients all ready; lan_tcp=%s lan_udp=%s' % (gkey, lan_tcp, lan_udp))

    def boot_4th():
        ag = avail_gib()
        log('4th client preboot check avail RAM: %.2f GiB' % ag)
        if ag < 3.6:
            log('4th client skipped by RAM guard')
            return
        try:
            cl4 = spawn_client(4)
            sm.wait_probe_ready(cl4['tag'], cl4['pid'], cl4['cp'], need_menu=True, timeout=340)
            cl4['ready'] = True
            log('4th client prebooted ready')
        except Exception as e:
            log('4th client preboot failed: %r' % e)

    t4 = threading.Thread(target=boot_4th, daemon=True)
    t4.start()
    return h_info, clients, t4


def leave_client(cl, h_gui, timeout=16.0):
    sm.cmd_port(cl['cg'], 'DISCONNECT', timeout=15)
    t0 = time.monotonic()
    user = cl['user']
    while time.monotonic() - t0 < timeout:
        st = kb.client_state(cl['cp'])
        online = sm.cmd_port(h_gui, 'ONLINE', timeout=6)
        if 'world=0' in st and user not in online:
            time.sleep(0.2)
            return True, round(time.monotonic() - t0, 2)
        if 'GuiDisconnected' in st:
            sm.cmd_port(cl['cg'], 'CLOSE', timeout=5)
        time.sleep(0.2)
    return False, round(time.monotonic() - t0, 2)


def relay_totals(relays):
    snaps = [r.snapshot() for r in relays]
    down = sum(s['sc']['out_bytes'] + s.get('tcp_sc_bytes', 0) for s in snaps)
    up = sum(s['cs']['out_bytes'] + s.get('tcp_cs_bytes', 0) for s in snaps)
    return down, up


def part_a_visit(cl, h_info, relay, target_cx, target_cz, gkey):
    hg = h_info['gui_port']
    relay.reset_state(stats_only=False)
    time.sleep(0.3)
    s0 = relay.snapshot()
    sm.cmd_port(hg, 'PINGSTOP', timeout=6)
    sm.cmd_port(cl['cp'], 'CONNECT 127.0.0.1 %d' % relay.listen_addr[1], timeout=15)
    t_c0 = time.monotonic()
    joined = False
    cx, cz = PART_A_CX, PART_A_CZ
    st = ''
    while time.monotonic() - t_c0 < 75:
        st = kb.client_state(cl['cp'])
        if 'GuiDisconnected' in st:
            break
        if 'GuiGameOver' in st:
            sm.cmd_port(cl['cg'], 'REVIVE', timeout=10)
            time.sleep(0.3)
            continue
        if 'world=1' in st:
            joined = True
            break
        time.sleep(0.04)
    t_enter = time.monotonic()
    s_enter = relay.snapshot()
    if joined:
        sm.cmd_port(hg, 'PINGSTART 100 %s' % cl['user'], timeout=8)
    last_done = -1
    done = False
    if joined and cx is not None:
        while time.monotonic() - t_enter < 45:
            if time.monotonic() > DEADLINE:
                break
            l = kv(sm.cmd_port(cl['cg'], 'LOADLIST %d %d %s' % (cx, cz, csv_cached(cx, cz)), timeout=8))
            last_done = l.get('done', -1)
            if last_done >= LOAD_WANT:
                done = True
                break
            stc = kb.client_state(cl['cp'])
            if 'world=0' in stc or 'GuiDisconnected' in stc:
                break
            time.sleep(0.05)
    t_done = time.monotonic()
    s_done = relay.snapshot()
    time.sleep(0.4)
    ping = kv(sm.cmd_port(hg, 'PINGSTOP', timeout=10))
    s_end = relay.snapshot()
    qs = kb.qstats(cl['cg'])
    out = {
        'joined': joined, 'done249': done, 'loaded_end': last_done,
        'target_chunk': [cx, cz],
        'join_to_world_s': round(t_enter - t_c0, 3),
        'load_s': round(t_done - t_enter, 3) if joined else None,
        'connect_to_done_s': round(t_done - t_c0, 3),
        'ping': ping,
        'transport': qs.get('transport') or ('Vanilla_TCP' if gkey == 'vanilla' else None),
        'stream_rx': qs.get('streamRx'), 'stream_tx': qs.get('streamTx'),
        'vanilla_rx': qs.get('vanillaRx'), 'vanilla_tx': qs.get('vanillaTx'),
        'qs_raw': qs.get('raw'),
    }
    out['load_win_down_wire_mib'] = round((s_done['sc']['out_bytes'] - s_enter['sc']['out_bytes']
                                           + s_done.get('tcp_sc_bytes', 0) - s_enter.get('tcp_sc_bytes', 0)) / 1048576.0, 4)
    out['load_win_up_wire_mib'] = round((s_done['cs']['out_bytes'] - s_enter['cs']['out_bytes']
                                         + s_done.get('tcp_cs_bytes', 0) - s_enter.get('tcp_cs_bytes', 0)) / 1048576.0, 4)
    out['conn_down_wire_mib'] = round((s_end['sc']['out_bytes'] - s0['sc']['out_bytes']
                                       + s_end.get('tcp_sc_bytes', 0) - s0.get('tcp_sc_bytes', 0)) / 1048576.0, 4)
    out['conn_up_wire_mib'] = round((s_end['cs']['out_bytes'] - s0['cs']['out_bytes']
                                     + s_end.get('tcp_cs_bytes', 0) - s0.get('tcp_cs_bytes', 0)) / 1048576.0, 4)
    out['conn_down_tcp_stream_mib'] = round((s_end.get('tcp_sc_bytes', 0) - s0.get('tcp_sc_bytes', 0)) / 1048576.0, 4)
    out['conn_up_tcp_stream_mib'] = round((s_end.get('tcp_cs_bytes', 0) - s0.get('tcp_cs_bytes', 0)) / 1048576.0, 4)
    l_ok, l_s = leave_client(cl, hg)
    out['leave_ok'] = l_ok
    out['leave_s'] = l_s
    return out


def part_b_step(h_info, sub_clients, relays, center):
    hg = h_info['gui_port']
    x, z = center
    cx, cz = x >> 4, z >> 4
    for cl in sub_clients:
        if 'world=1' in kb.client_state(cl['cp']):
            leave_client(cl, hg)
    for r in relays:
        r.configure(**FAST_RELAY)
        r.reset_state(stats_only=False)
    time.sleep(0.3)
    for cl, r in zip(sub_clients, relays):
        sm.cmd_port(cl['cp'], 'CONNECT 127.0.0.1 %d' % r.listen_addr[1], timeout=15)
    t0 = time.monotonic()
    all_joined = False
    while time.monotonic() - t0 < 100:
        ok_n = sum(1 for cl in sub_clients if 'world=1' in kb.client_state(cl['cp']))
        if ok_n == len(sub_clients):
            all_joined = True
            break
        for cl in sub_clients:
            st = kb.client_state(cl['cp'])
            if 'GuiGameOver' in st:
                sm.cmd_port(cl['cg'], 'REVIVE', timeout=10)
        time.sleep(0.2)
    for cl in sub_clients:
        sm.cmd_port(hg, 'RUNCONSOLE gamemode 1 %s' % cl['user'], timeout=10)
        sm.cmd_port(cl['cg'], 'FLY', timeout=8)
    down_a, up_a = relay_totals(relays)
    t_b0 = time.monotonic()
    for cl in sub_clients:
        sm.cmd_port(hg, 'RUNCONSOLE tp %s %d 150 %d' % (cl['user'], x, z), timeout=10)
    t_clock0 = time.monotonic()
    t_done_i = {}
    done_map = {}
    while time.monotonic() - t_clock0 < 60 and time.monotonic() < DEADLINE:
        for cl in sub_clients:
            if cl['idx'] in t_done_i:
                continue
            l = kv(sm.cmd_port(cl['cg'], 'LOADLIST %d %d %s' % (cx, cz, csv_cached(cx, cz)), timeout=8))
            d = l.get('done', -1)
            done_map[cl['idx']] = d
            if d >= LOAD_WANT:
                t_done_i[cl['idx']] = round(time.monotonic() - t_clock0, 3)
        if len(t_done_i) == len(sub_clients):
            break
        time.sleep(0.04)
    t_done = time.monotonic()
    down_b, up_b = relay_totals(relays)
    load_wall = t_done - t_clock0
    ds_c, us_c = relay_totals(relays)
    t_c = time.monotonic()
    time.sleep(10.0)
    ds_d, us_d = relay_totals(relays)
    idle_wall = time.monotonic() - t_c
    n = len(sub_clients)
    out = {
        'n': n, 'center': [x, z], 'target_chunk': [cx, cz],
        'all_joined': all_joined, 'done_count': len(t_done_i), 'of_n': n,
        'load_wall_to_all_s': round(load_wall, 3),
        'per_client_t_s': t_done_i, 'done_map_end': done_map,
        'load_total_down_mib': round((down_b - down_a) / 1048576.0, 4),
        'load_total_up_mib': round((up_b - up_a) / 1048576.0, 4),
        # [归档时修正] 原运行版此处误写为 (down_b + up_b - down_a - up_b)，up_b 自减抵消漏算上上行；
        # 注意：results_v3.json 中已落盘的 load_per_client_mib 仍是旧公式结果，重算时请用本条修正公式。
        'load_per_client_mib_fixed': round((down_b + up_b - down_a - up_a) / 1048576.0 / n, 4),
        'load_per_client_mib': round((down_b + up_b - down_a - up_a) / 1048576.0 / n, 4),
        'load_total_mbps': round((down_b + up_b - down_a - up_a) * 8.0 / max(load_wall, 0.01) / 1e6, 3),
        'load_per_client_mbps': round((down_b + up_b - down_a - up_a) * 8.0 / max(load_wall, 0.01) / 1e6 / n, 3),
        'steady10s_per_client_down_kibs': round((ds_d - ds_c) / idle_wall / 1024.0 / n, 2),
        'steady10s_per_client_up_kibs': round((us_d - us_c) / idle_wall / 1024.0 / n, 2),
        'steady10s_total_down_kibs': round((ds_d - ds_c) / idle_wall / 1024.0, 2),
    }
    out['leave_ok'] = all(leave_client(cl, hg)[0] for cl in sub_clients)
    return out


def run_group(gkey, gdef, prebuilt):
    log('================ GROUP %s (%s) ================' % (gkey, gdef['label']))
    if gkey in prebuilt:
        h_gdir, c_gdirs = prebuilt.pop(gkey)
    else:
        h_gdir, c_gdirs = prep_group_dirs(gkey, gdef)
    h_info, clients, t4 = launch_group(gkey, h_gdir, c_gdirs)
    g_out = {'vd_set': h_info.get('vd_set'), 'partA': {}, 'partB': []}
    relays = {}
    try:
        hg = h_info['gui_port']
        g_out['cfg_host'] = kb.keel_cfg(hg, ['connect.tcpDelayMillis', 'connect.quicTimeoutMillis',
                                            'compression.adaptive', 'chunkCache.enabled'])
        log('group %s host cfg: %s' % (gkey, g_out['cfg_host']))
        if gkey == 'keel':
            assert str(g_out['cfg_host'].get('connect.tcpDelayMillis')) == '250', g_out['cfg_host']
        elif gkey == 'al':
            assert str(g_out['cfg_host'].get('connect.tcpDelayMillis')) == '1500', g_out['cfg_host']

        for i in list(clients.keys()):
            rl_port = kb.free_port()
            relays[i] = WeakNetRelay(rl_port, h_info['lan_tcp'], udp_server_port=h_info['lan_udp'])
            relays[i].configure(**BW2_RELAY)

        first_cx = first_cz = None
        for i in (1, 2, 3):
            if i not in clients or time.monotonic() > DEADLINE:
                continue
            cl = clients[i]
            cl['keel_cfg'] = kb.keel_cfg(cl['cg'], ['connect.tcpDelayMillis', 'connect.quicTimeoutMillis',
                                                   'compression.adaptive', 'chunkCache.enabled'])
            if i == 1 and gkey != 'vanilla':
                exp = '250' if gkey == 'keel' else '1500'
                assert str(cl['keel_cfg'].get('connect.tcpDelayMillis')) == exp, cl['keel_cfg']
            if 'world=1' in kb.client_state(cl['cp']):
                leave_client(cl, hg)
            first = part_a_visit(cl, h_info, relays[i], first_cx, first_cz, gkey)
            if first['target_chunk'] and first_cx is None:
                first_cx, first_cz = first['target_chunk']
            ret = part_a_visit(cl, h_info, relays[i], first_cx, first_cz, gkey)
            g_out['partA']['c%d' % i] = {'keel_cfg': cl.get('keel_cfg'), 'first': first, 'return': ret}
            state['groups'][gkey] = g_out
            save()
            log('A %s c%d first: tr=%s t=%s done=%s p95=%s wireMiB=%.3f | ret: tr=%s t=%s p95=%s' % (
                gkey, i, first['transport'], first['load_s'], first['loaded_end'],
                (first['ping'] or {}).get('p95'), first['conn_down_wire_mib'] + first['conn_up_wire_mib'],
                ret['transport'], ret['load_s'], (ret['ping'] or {}).get('p95')))

        t4.join(timeout=60)
        avail_idx = sorted(i for i, c in list(clients.items()) if c.get('ready') and i in relays)
        ns = [1, 2, 4] if 4 in avail_idx else [1, 2, min(3, len(avail_idx))]
        for si, n in enumerate(ns):
            if n > len(avail_idx) or n < 1 or time.monotonic() > DEADLINE:
                continue
            sub = [clients[i] for i in avail_idx[:n]]
            rsub = [relays[i] for i in avail_idx[:n]]
            step = part_b_step(h_info, sub, rsub, PART_B_CENTERS[si % len(PART_B_CENTERS)])
            g_out['partB'].append(step)
            state['groups'][gkey] = g_out
            save()
            log('B %s N=%d allJoined=%s done=%s/%s loadWall=%ss perClMiB=%s perClMbps=%s idleDownKiB/s=%s' % (
                gkey, n, step['all_joined'], step['done_count'], n, step['load_wall_to_all_s'],
                step['load_per_client_mib'], step['load_per_client_mbps'], step['steady10s_per_client_down_kibs']))
    finally:
        for r in relays.values():
            try:
                r.close()
            except Exception:
                pass
        pids = [h_info['pid']] + [c['pid'] for c in list(clients.values())]
        left = fast_kill(pids)
        log('group %s cleanup leftover=%s' % (gkey, left))


def main():
    if '--selfcheck' in sys.argv:
        assert os.path.isfile(kb.BASELINE_KEEL_JAR) and os.path.isfile(kb.AL_JAR)
        assert os.path.isdir(kb.POP_WORLD)
        print('SELF_CHECK_OK')
        return
    try:
        log('prebuilding group dirs (vanilla) ...')
        prebuilt = {'vanilla': prep_group_dirs('vanilla', GROUPS[0][1])}

        def bg_prep_rest():
            for gk, gd in GROUPS[1:]:
                try:
                    prebuilt[gk] = prep_group_dirs(gk, gd)
                    log('background prebuilt dirs for %s' % gk)
                except Exception as e:
                    log('bg prep failed for %s: %r' % (gk, e))

        tbg = threading.Thread(target=bg_prep_rest, daemon=True)
        tbg.start()
        for gkey, gdef in GROUPS:
            if time.monotonic() > DEADLINE:
                log('DEADLINE reached, stopping before group %s' % gkey)
                break
            try:
                run_group(gkey, gdef, prebuilt)
            except Exception as e:
                log('GROUP %s FAILED: %r' % (gkey, e))
                state['groups'].setdefault(gkey, {})['fatal_error'] = repr(e)
                save()
    finally:
        with track_lock:
            pids = [p[0] for p in all_spawned]
        fast_kill(pids)
        state['finished_at'] = time.strftime('%Y-%m-%d %H:%M:%S')
        save()
        log('ALL DONE or exited; results at ' + RESULTS)


if __name__ == '__main__':
    main()
