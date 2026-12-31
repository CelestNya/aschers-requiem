# -*- coding: utf-8 -*-
"""Shared clean-bench helpers for AschersLink M3 weak-network lab (never touches real instance or MASTER_SAVE)."""
import os
import shutil
import time

import al_smoke as sm
from al_weaknet_lab import prepare_gdir_keep

POP_WORLD = r'C:\Users\CelestNya\WorkBuddy\系统空间\mc_opt\wbkit\perf\populated_save\ABMasterPop'
LAN_PORT = 28855
RELAY_PORT = 28950

# 13 centers with full 11x11 (radius 5 chunks) pre-generated coverage, pairwise >= 160 blocks apart.
HOPS = [(-280, -8), (-264, 152), (-248, 312), (-120, -56), (-104, 104), (-88, 264),
        (-72, 424), (40, 24), (56, 184), (72, 344), (168, 472), (216, 120), (232, 280)]

H_GUI, C1_GUI = sm.H_GUI, sm.C1_GUI
H_PROBE, C1_PROBE = sm.H_PROBE, sm.C1_PROBE


def set_option(gdir, key, value):
    p = os.path.join(gdir, 'options.txt')
    txt = open(p, encoding='utf-8', errors='ignore').read() if os.path.exists(p) else ''
    lines = [l for l in txt.splitlines() if not l.startswith(key + ':')]
    lines.append(f'{key}:{value}')
    with open(p, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines) + '\n')


def copy_pop_save(host_gdir):
    dst = os.path.join(host_gdir, 'saves', sm.SCRATCH_SAVE)
    shutil.copytree(POP_WORLD, dst, dirs_exist_ok=True)
    return dst


def clear_adv(port, side):
    for _ in range(2):
        sm.cmd_port(port, f'RESETADV {str(side).lower()}', timeout=15)


def apply_adv(port, side, mapping):
    for k, v in mapping.items():
        sm.cmd_port(port, f'SETADV {str(side).lower()} {k} {v}', timeout=15)


def qstats():
    ret = sm.cmd_port(C1_GUI, 'QSTATS', timeout=8)
    out = {}
    if not ret.startswith('OK '):
        return out
    body = ret[3:]
    if body in ('none', 'nometrics'):
        return {'raw': body}
    for tok in body.split(' '):
        if '=' in tok:
            k, v = tok.split('=', 1)
            if k in ('transport', 'recovering'):
                out[k] = v
            else:
                try:
                    out[k] = int(v)
                except ValueError:
                    out[k] = v
    return out


def state_now():
    return sm.cmd_port(C1_PROBE, 'STATE', timeout=5)


def squeue():
    r = sm.cmd_port(H_GUI, 'SQUEUE', timeout=5)
    for tok in r.split():
        if tok.startswith('squeue='):
            try:
                return int(tok.split('=')[1])
            except ValueError:
                return -9
    return -9


def enable_fly():
    sm.cmd_port(H_GUI, 'RUNCONSOLE gamemode 1 ALTestClient1', timeout=10)
    sm.cmd_port(H_GUI, 'FLY', timeout=10)
    sm.cmd_port(C1_GUI, 'FLY', timeout=10)


def leave_world(timeout=10.0):
    st = state_now()
    if 'world=0' in st and 'ALTestClient1' not in sm.cmd_port(H_GUI, 'ONLINE', timeout=6):
        return True, 0.0
    sm.cmd_port(C1_GUI, 'DISCONNECT', timeout=15)
    t0 = time.monotonic()
    online = ''
    while time.monotonic() - t0 < timeout:
        st = state_now()
        online = sm.cmd_port(H_GUI, 'ONLINE', timeout=6)
        if 'world=0' in st and 'ALTestClient1' not in online:
            time.sleep(0.4)  # settle server tick cleanup
            return True, round(time.monotonic() - t0, 2)
        if 'GuiDisconnected' in st:
            sm.cmd_port(C1_GUI, 'CLOSE', timeout=5)
        time.sleep(0.25)
    sm.log(f'WARN leave_world slow: {st[:100]} online={online}')
    return False, round(time.monotonic() - t0, 2)


def boot_host(tag, congestion='bbr', grace=0, vd=5):
    prepare_gdir_keep(sm.H_GDIR, LAN_PORT, 16, False, False, '')
    set_option(sm.H_GDIR, 'pauseOnLostFocus', 'false')
    set_option(sm.H_GDIR, 'renderDistance', '6')
    copy_pop_save(sm.H_GDIR)
    h_pid, h_out = sm.launch_client_like('m3h_' + tag, sm.H_GDIR, sm.REF['username'], sm.REF['uuid'],
                                         '6144m', H_PROBE, H_GUI)
    sm.wait_probe_ready('host_' + tag, h_pid, H_PROBE, need_menu=True, timeout=320)
    sm.cmd_port(H_PROBE, 'LOAD ' + sm.SCRATCH_SAVE, timeout=60)
    t0 = time.time()
    while time.time() - t0 < 150:
        st = sm.cmd_port(H_PROBE, 'STATE', timeout=10)
        if 'world=1' in st and 'gui=none' in st and ('save=' + sm.SCRATCH_SAVE) in st:
            break
        time.sleep(2)
    else:
        raise RuntimeError('host world load timeout')
    sm.cmd_port(H_PROBE, 'SS_NOPAUSE')
    time.sleep(2)
    clear_adv(H_GUI, True)
    apply_adv(H_GUI, True, {'quic.congestion': congestion, 'quic.resumeGraceSeconds': str(grace)})
    sh = sm.cmd_port(H_PROBE, 'SHARELAN', timeout=30)
    vd_ret = sm.cmd_port(H_GUI, f'SETVD {vd}', timeout=10)
    sm.log(f'[{tag}] SHARELAN={sh} vd={vd_ret} effCon={sm.cmd_port(H_GUI, "EFFECTIVE quic.congestion")} '
           f'effGrace={sm.cmd_port(H_GUI, "EFFECTIVE quic.resumeGraceSeconds")}')
    if not sh.startswith(f'OK lan={LAN_PORT}'):
        raise RuntimeError('SHARELAN failed: ' + sh)
    return h_pid, h_out


def boot_client(tag='m3_c1', gdir_name='m3_c1'):
    wn_dir = os.path.join(sm.C_BASE, gdir_name)
    prepare_gdir_keep(wn_dir, 0, 8, True, False, '')
    set_option(wn_dir, 'pauseOnLostFocus', 'false')
    set_option(wn_dir, 'renderDistance', '8')
    with open(os.path.join(wn_dir, 'config', 'ascherslink-client.properties'), 'w', encoding='utf-8') as f:
        f.write('chunkCache.persistent=false\nautoReconnect=false\n')
    c_pid, c_out = sm.launch_client_like(tag, wn_dir, 'ALTestClient1',
                                         '12345678-1234-1234-1234-000000000099',
                                         '4096m', C1_PROBE, C1_GUI)
    sm.wait_probe_ready(tag, c_pid, C1_PROBE, need_menu=True, timeout=300)
    sm.cmd_port(C1_GUI, 'SETAUTORE false', timeout=10)
    return c_pid, c_out, wn_dir


def stop_host_only(pid):
    sm.cmd_port(H_PROBE, 'SS_SAVE', timeout=20)
    sm.cmd_port(H_PROBE, 'UNLOAD', timeout=15)
    time.sleep(2)
    sm.post_wm_close(pid)
    t0 = time.time()
    while time.time() - t0 < 12 and sm.is_pid_alive(pid):
        time.sleep(0.5)
    if sm.is_pid_alive(pid):
        sm.subprocess.run(['taskkill', '/F', '/T', '/PID', str(pid)], capture_output=True)
        t0 = time.time()
        while time.time() - t0 < 10 and sm.is_pid_alive(pid):
            time.sleep(0.5)
    sm.procs[:] = [p for p in sm.procs if p[1] != pid]
    time.sleep(2)


def join_clean(relay, timeout=22):
    sm.cmd_port(C1_GUI, 'CLEAR_LINKMEM', timeout=10)
    sm.cmd_port(C1_GUI, 'SETAUTORE false', timeout=10)
    relay.reset_state(stats_only=False)
    time.sleep(0.45)  # outlast relay _ignore_until (0.4s)
    t0 = time.monotonic()
    sm.cmd_port(C1_PROBE, f'CONNECT 127.0.0.1 {RELAY_PORT}', timeout=15)
    while time.monotonic() - t0 < timeout:
        st = state_now()
        if 'world=1' in st:
            if 'GuiGameOver' in st:
                sm.cmd_port(C1_GUI, 'REVIVE', timeout=15)
                time.sleep(0.4)
                continue
            sm.cmd_port(C1_GUI, 'CLOSE', timeout=5)
            enable_fly()
            sm.cmd_port(C1_GUI, 'SETAUTORE false', timeout=10)
            return True, round(time.monotonic() - t0, 2), st
        time.sleep(0.25)
    st = state_now()
    return ('world=1' in st), round(time.monotonic() - t0, 2), st
