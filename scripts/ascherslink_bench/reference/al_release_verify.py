# -*- coding: utf-8 -*-
"""End-to-end verification of AschersLink modpack CF release zip (never touches real PCL2 instance).

Dynamic per-JVM probe ports (assigned by OS via ephemeral bind) avoid collisions with parallel sessions.
Phases:
  P0: Zip member-level diff audit against official upstream v0.4.2 CF zip.
  P1: Untouched release mods (32 jars, ZERO test probe jars in mods/) client boots to main menu.
  P2: Instrumented release tests (release overrides + 2 declared harness probe jars):
      - Compatibility both directions (new client -> old NetFix server; old client -> new AschersLink server)
      - Pack-level A/B: official v0.4.2 (NetFix) vs v0.4.3-ascherslink (AschersLink AUTO)
        Order [A,B,B,A,B,A,A,B] (n=4 each, counterbalanced halves), fresh cold client JVM per run.
"""
import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import al_smoke as sm
from weaknet_relay import WeakNetRelay
from al_lab_common import POP_WORLD, HOPS, LAN_PORT, RELAY_PORT

BASE_A_ZIP = r'D:\Projects\aschers-requiem\releases\aschers-requiem-v0.4.2-cf.zip'
NEW_B_ZIP = r'D:\Projects\aschers-requiem\releases\aschers-requiem-v0.4.3-ascherslink-cf.zip'
ROOT = os.path.join(sm.PROJ, 'runtime', 'al_rel_v3')
OUT_DIR = os.path.join(sm.PROJ, 'ab_lab', 'AL_RELEASE_VERIFY')
RESULT_JSON = os.path.join(OUT_DIR, 'results.json')
os.makedirs(OUT_DIR, exist_ok=True)
os.makedirs(ROOT, exist_ok=True)

state = {'zip_audit': {}, 'p1_pure_boot': {}, 'compat': {}, 'ab': {}, 'fatal': None, 'leftover': []}
CUR_HOST = None  # dict with pid, out, gdir, lan_port, probe, gui
relay = None


def free_port():
    s = socket.socket()
    s.bind(('127.0.0.1', 0))
    p = s.getsockname()[1]
    s.close()
    return p


def save():
    tmp = RESULT_JSON + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(state, f, ensure_ascii=False, indent=2)
    os.replace(tmp, RESULT_JSON)


def log(msg):
    sm.log('[REL] ' + msg)


def zip_audit():
    with zipfile.ZipFile(BASE_A_ZIP) as za, zipfile.ZipFile(NEW_B_ZIP) as zb:
        na = set(za.namelist())
        nb = set(zb.namelist())
        removed = sorted(na - nb)
        added = sorted(nb - na)
        changed = [n for n in sorted(na & nb) if za.read(n) != zb.read(n)]
        mods_a = [n for n in na if n.startswith('overrides/mods/') and n.endswith('.jar')]
        mods_b = [n for n in nb if n.startswith('overrides/mods/') and n.endswith('.jar')]
        al_sha = hashlib.sha256(zb.read('overrides/mods/ascherslink-0.1.0+1.7.10-forge.jar')).hexdigest()
        manifest = json.loads(zb.read('manifest.json').decode('utf-8'))
        ok = (
            removed == ['overrides/mods/AschersRequiem-NetFix-1.0.jar']
            and added == ['overrides/mods/ascherslink-0.1.0+1.7.10-forge.jar']
            and sorted(changed) == ['manifest.json', 'modlist.html']
            and len(mods_b) == 32 and len(mods_a) == 32
            and al_sha == '3115ae3db20ca8da0b5d38e0bcaecf12b97e21e74f45cb1557b9a88f546add85'
            and manifest.get('name') == '灰烬余晖'
            and manifest.get('minecraft', {}).get('modLoaders', [{}])[0].get('id') == 'forge-10.13.4.1614'
        )
        res = {'ok': ok, 'removed': removed, 'added': added, 'changed': changed,
               'mod_jars_count_b': len(mods_b), 'al_jar_sha256': al_sha, 'manifest_version': manifest.get('version'),
               'zip_sha256_deterministic': sha256_file(NEW_B_ZIP), 'zip_entries': len(nb)}
        state['zip_audit'] = res
        save()
        return ok


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def extract_overrides(zip_path, gdir, with_probes=True):
    os.makedirs(gdir, exist_ok=True)
    with zipfile.ZipFile(zip_path) as z:
        for info in z.infolist():
            if info.filename.startswith('overrides/') and not info.is_dir():
                rel = info.filename[len('overrides/'):]
                dst = os.path.join(gdir, rel)
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                with open(dst, 'wb') as f:
                    f.write(z.read(info.filename))
    if with_probes:
        shutil.copy2(sm.PP_SRC, os.path.join(gdir, 'mods', 'zz_packprobe_ab.jar'))
        shutil.copy2(sm.GUI_PROBE, os.path.join(gdir, 'mods', 'alguiprobe-test.jar'))
    set_opt(gdir, 'pauseOnLostFocus', 'false')
    set_opt(gdir, 'renderDistance', '8')
    os.makedirs(os.path.join(gdir, 'config'), exist_ok=True)
    with open(os.path.join(gdir, 'config', 'ascherslink-lan.properties'), 'w', encoding='utf-8') as f:
        f.write(f'lan.port={LAN_PORT}\nlan.maxPlayers=16\nlan.onlineMode=false\nlan.whitelistEnabled=false\n'
                f'lan.whitelist=\nlan.allowFlight=true\n')
    with open(os.path.join(gdir, 'eula.txt'), 'w') as f:
        f.write('eula=true\n')


def set_opt(gdir, key, val):
    p = os.path.join(gdir, 'options.txt')
    txt = open(p, encoding='utf-8', errors='ignore').read() if os.path.exists(p) else ''
    lines = [l for l in txt.splitlines() if not l.startswith(key + ':')]
    lines.append(f'{key}:{val}')
    with open(p, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines) + '\n')


def close_pid(pid, gui_port=None):
    try:
        if gui_port:
            sm.cmd_port(gui_port, 'DISCONNECT', timeout=6)
            time.sleep(0.8)
    except Exception:
        pass
    try:
        sm.post_wm_close(pid)
    except Exception:
        pass
    t0 = time.time()
    while time.time() - t0 < 10 and sm.is_pid_alive(pid):
        time.sleep(0.5)
    if sm.is_pid_alive(pid):
        subprocess.run(['taskkill', '/F', '/T', '/PID', str(pid)], capture_output=True)
    sm.procs[:] = [p for p in sm.procs if p[1] != pid]
    time.sleep(1.2)


def boot_pure_client_check():
    gdir = os.path.join(ROOT, 'pure_c1')
    extract_overrides(NEW_B_ZIP, gdir, with_probes=False)
    set_opt(gdir, 'renderDistance', '12')  # keep release default renderDistance for pure boot
    mods = sorted(os.listdir(os.path.join(gdir, 'mods')))
    pp_port, gp_port = free_port(), free_port()
    pid, out_log = sm.launch_client_like('pure_c1', gdir, 'PureBoot1',
                                         '12345678-1234-1234-1234-0000000000a1',
                                         '4096m', pp_port, gp_port)
    t0 = time.time()
    menu_signal = False
    while time.time() - t0 < 150:
        if not sm.is_pid_alive(pid):
            break
        txt = open(out_log, encoding='utf-8', errors='ignore').read() if os.path.exists(out_log) else ''
        if 'Created:' in txt and ('SoundSystem' in txt or 'OpenAL' in txt) and time.time() - t0 > 40:
            menu_signal = True
            break
        time.sleep(2.5)
    time.sleep(10)
    alive = sm.is_pid_alive(pid)
    txt = open(out_log, encoding='utf-8', errors='ignore').read() if os.path.exists(out_log) else ''
    fl = os.path.join(gdir, 'logs', 'fml-client-latest.log')
    fml_txt = open(fl, encoding='utf-8', errors='ignore').read() if os.path.exists(fl) else ''
    aschers_seen = ('ascherslink' in (txt + fml_txt).lower())
    fatal_lines = [l for l in (txt + '\n' + fml_txt).splitlines()
                   if ('/FATAL]' in l or 'Exception in thread' in l
                       or 'java.lang.NoClassDefFoundError' in l or 'java.lang.VerifyError' in l
                       or ('Mixin apply' in l and 'ERROR' in l))][:8]
    import ctypes
    from ctypes import wintypes
    u32 = ctypes.windll.user32
    wins = []
    WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)

    def _cb(hwnd, lparam):
        p = wintypes.DWORD()
        u32.GetWindowThreadProcessId(hwnd, ctypes.byref(p))
        if p.value == pid and u32.IsWindowVisible(hwnd):
            n = u32.GetWindowTextLengthW(hwnd)
            buf = ctypes.create_unicode_buffer(n + 1)
            u32.GetWindowTextW(hwnd, buf, n + 1)
            wins.append(buf.value)
        return True

    u32.EnumWindows(WNDENUMPROC(_cb), 0)
    ev_lines = ([l.strip()[:200] for l in txt.splitlines() if 'Created:' in l][:2]
                + [l.strip()[:200] for l in txt.splitlines() if 'OpenAL' in l][:2])
    close_pid(pid)
    res = {'alive_after_menu_window': alive, 'startup_log_signal': menu_signal, 'visible_windows': wins,
           'evidence_lines': ev_lines, 'ascherslink_logged': aschers_seen,
           'mods_count': len([m for m in mods if m.endswith('.jar')]),
           'no_probes_in_mods': not any('probe' in m.lower() for m in mods),
           'fatal_sample': fatal_lines, 'ok': bool(alive and menu_signal and wins and aschers_seen and not fatal_lines)}
    state['p1_pure_boot'] = res
    save()
    log(f"P1 pure boot ok={res['ok']} aschersLogged={aschers_seen} mods={res['mods_count']}")
    return res['ok']


def boot_host_release(pack, tag):
    global CUR_HOST
    zip_path = BASE_A_ZIP if pack == 'A' else NEW_B_ZIP
    gdir = os.path.join(ROOT, f'host_{pack}_{tag}')
    extract_overrides(zip_path, gdir, with_probes=True)
    save_dir = os.path.join(gdir, 'saves', sm.SCRATCH_SAVE)
    shutil.copytree(POP_WORLD, save_dir, dirs_exist_ok=True)
    hp, hg = free_port(), free_port()
    pid, out_log = sm.launch_client_like(f'rel_h_{pack}_{tag}', gdir, sm.REF['username'], sm.REF['uuid'],
                                         '6144m', hp, hg)
    CUR_HOST = {'pid': pid, 'out': out_log, 'gdir': gdir, 'probe': hp, 'gui': hg, 'pack': pack}
    sm.wait_probe_ready(f'h{pack}', pid, hp, need_menu=True, timeout=320)
    sm.cmd_port(hp, 'LOAD ' + sm.SCRATCH_SAVE, timeout=60)
    t0 = time.time()
    while time.time() - t0 < 180:
        st = sm.cmd_port(hp, 'STATE', timeout=10)
        if 'world=1' in st and 'gui=none' in st:
            break
        time.sleep(2)
    else:
        raise RuntimeError(f'host {pack} world load timeout: {st}')
    sm.cmd_port(hp, 'SS_NOPAUSE')
    sm.cmd_port(hg, 'SETVDV 5', timeout=10)
    time.sleep(1.0)
    # Pack B uses fixed LAN port 28855 via AschersLink; vanilla pack A picks a random LAN port via PerfProbe SHARELAN.
    sh = sm.cmd_port(hp, 'SHARELAN', timeout=30)
    cands = []
    if pack == 'B' and f'lan={LAN_PORT}' in sh:
        cands.append(LAN_PORT)
    for tok in re.findall(r'\d+', sh):
        v = int(tok)
        if 1024 <= v <= 65535 and v not in cands and v != LAN_PORT:
            cands.append(v)
    lan_p = None
    for cand in cands:
        s = socket.socket()
        s.settimeout(2.0)
        try:
            s.connect(('127.0.0.1', cand))
            s.close()
            lan_p = cand
            break
        except OSError:
            s.close()
    if lan_p is None:
        raise RuntimeError(f'host {pack} SHARELAN TCP listener unreachable, candidates={cands}, raw={sh}')
    CUR_HOST['lan_port'] = lan_p
    log(f"boot_host {pack}/{tag} SHARELAN raw={sh} verified_lan_port={lan_p} hp={hp} hg={hg}")
    return CUR_HOST


def enable_creative_fly():
    h = CUR_HOST
    sm.cmd_port(h['gui'], 'RUNCONSOLE gamemode 1 ALTestClient1', timeout=10)
    sm.cmd_port(h['gui'], 'RUNCONSOLE tp ALTestClient1 -280 150 -8', timeout=10)
    sm.cmd_port(h['gui'], 'FLY', timeout=10)


def qstats_safe(cg):
    try:
        r = sm.cmd_port(cg, 'QSTATS', timeout=8)
    except Exception:
        return {}
    out = {}
    if r.startswith('OK '):
        for tok in r[3:].split():
            if '=' in tok:
                k, v = tok.split('=', 1)
                out[k] = v
    return out


def measure_one_run(pack, tag, relay_cfg, max_hops=8):
    global relay
    h = CUR_HOST
    lan_port = h['lan_port']
    if relay is not None:
        try:
            relay.close()
        except Exception:
            pass
        time.sleep(0.3)
    relay = WeakNetRelay(RELAY_PORT, lan_port)
    relay.configure(**relay_cfg)

    zip_path = BASE_A_ZIP if pack == 'A' else NEW_B_ZIP
    gdir = os.path.join(ROOT, f'client_{pack}_{tag}')
    extract_overrides(zip_path, gdir, with_probes=True)
    cp, cg = free_port(), free_port()
    c_pid, c_out = sm.launch_client_like(f'rel_c_{pack}_{tag}', gdir, 'ALTestClient1',
                                         '12345678-1234-1234-1234-000000000099',
                                         '4096m', cp, cg)
    rec = {'pack': pack, 'tag': tag, 'probe_ports': [cp, cg]}
    try:
        sm.wait_probe_ready(f'c{pack}', c_pid, cp, need_menu=True, timeout=300)
        if pack == 'B':
            rec['eff_tcpDelay'] = sm.cmd_port(cg, 'EFFECTIVE connect.tcpDelayMillis', timeout=8)
            rec['eff_quicTimeout'] = sm.cmd_port(cg, 'EFFECTIVE connect.quicTimeoutMillis', timeout=8)
            rec['eff_adaptive'] = sm.cmd_port(cg, 'EFFECTIVE compression.adaptive', timeout=8)

        relay.reset_state(stats_only=False)
        time.sleep(0.5)
        t0 = time.monotonic()
        sm.cmd_port(cp, f'CONNECT 127.0.0.1 {RELAY_PORT}', timeout=15)
        joined = False
        saw_gui_err = False
        st = ''
        while time.monotonic() - t0 < 35:
            st = sm.cmd_port(cp, 'STATE', timeout=5)
            if 'GuiDisconnected' in st:
                saw_gui_err = True
            if 'world=1' in st:
                joined = True
                break
            time.sleep(0.2)
        rec['joined'] = joined
        rec['join_s'] = round(time.monotonic() - t0, 2)
        rec['gui_disconnected_during_join'] = saw_gui_err
        time.sleep(1.2)
        rec['transport_after_join'] = qstats_safe(cg).get('transport') if pack == 'B' else 'Vanilla_or_NetFix_TCP'

        if not joined:
            rec['error_state'] = st[:160]
            return rec

        enable_creative_fly()
        try:
            sm.cmd_port(cg, 'FLY', timeout=10)
        except Exception:
            pass
        sm.cmd_port(h['gui'], 'RUNCONSOLE tp ALTestClient1 -280 150 -8', timeout=10)
        time.sleep(2.5)

        tour = HOPS[:max_hops]
        hop_results = []
        snap0 = relay.snapshot()
        batch_wire_start = snap0['sc']['out_bytes'] + snap0['tcp_sc_bytes']
        tb0 = time.monotonic()
        saw_disc = False
        for idx, (hx, hz) in enumerate(tour):
            snap_h0 = relay.snapshot()
            b0 = snap_h0['sc']['out_bytes'] + snap_h0['tcp_sc_bytes']
            t_tp = time.monotonic()
            sm.cmd_port(h['gui'], f'RUNCONSOLE tp ALTestClient1 {hx} 150 {hz}', timeout=15)
            loaded = 0
            t_load = None
            while time.monotonic() - t_tp < 20.0:
                r = sm.cmd_port(cg, 'LOADED25', timeout=8)
                for tok in r.split():
                    if tok.startswith('loaded='):
                        try:
                            loaded = int(tok.split('=')[1])
                        except ValueError:
                            pass
                if loaded == 25:
                    t_load = round(time.monotonic() - t_tp, 2)
                    break
                st_now = sm.cmd_port(cp, 'STATE', timeout=5)
                if 'world=0' in st_now and 'GuiDisconnected' in st_now:
                    saw_disc = True
                time.sleep(0.12)
            time.sleep(0.5)
            snap_h1 = relay.snapshot()
            b1 = snap_h1['sc']['out_bytes'] + snap_h1['tcp_sc_bytes']
            hop_results.append({'idx': idx, 'pos': [hx, hz], 't_load25_s': t_load, 'loaded25': loaded,
                                'wire_mb_during_hop': round((b1 - b0) / 1048576.0, 3)})
        dur_batch = time.monotonic() - tb0
        snap_end = relay.snapshot()
        total_sc_wire = snap_end['sc']['out_bytes'] + snap_end['tcp_sc_bytes']
        loads = [h['t_load25_s'] for h in hop_results if h['t_load25_s'] is not None]
        rec.update({
            'tour_wall_s': round(dur_batch, 2),
            'hops_completed_25of25': len(loads),
            'hop_t_load_mean_s': round(sum(loads) / len(loads), 2) if loads else None,
            'hop_t_load_max_s': max(loads) if loads else 0.0,
            'batch_sc_wire_mb': round((total_sc_wire - batch_wire_start) / 1048576.0, 3),
            'hop_details': hop_results,
            'saw_disconnect_during_tour': saw_disc,
            'transport_end': qstats_safe(cg).get('transport') if pack == 'B' else rec['transport_after_join'],
        })
        return rec
    finally:
        time.sleep(0.8)
        close_pid(c_pid, cg)
        time.sleep(1.2)
        try:
            rec['client_log_errors'] = sm.assert_clean(f'rel_c_{pack}_{tag}', sm.read_all_logs(gdir, c_out))[:8]
        except Exception as e:
            rec['client_log_errors'] = [str(e)]
        save()


def stop_host_clean(tag):
    global CUR_HOST
    h = CUR_HOST
    if h is None:
        return []
    pid, gdir, out_log, hp = h['pid'], h['gdir'], h['out'], h['probe']
    try:
        sm.cmd_port(hp, 'SS_SAVE', timeout=20)
        sm.cmd_port(hp, 'UNLOAD', timeout=15)
    except Exception:
        pass
    time.sleep(1.5)
    close_pid(pid)
    CUR_HOST = None
    try:
        return sm.assert_clean(f'rel_h_{tag}', sm.read_all_logs(gdir, out_log))[:8]
    except Exception as e:
        return [str(e)]


def run_all():
    global CUR_HOST
    assert zip_audit(), f"zip audit failed: {state['zip_audit']}"
    log('P0 zip diff audit PASSED')
    if '--skip-p1' not in sys.argv:
        if not boot_pure_client_check():
            raise RuntimeError('P1 pure release mods client boot failed: ' + json.dumps(state['p1_pure_boot']))

    relay_cfg_compat = dict(delay_ms=45, jitter_ms=20, loss=0.02, cs_rate_bps=8_000_000, sc_rate_bps=20_000_000)
    for direction, h_pack, c_pack in [('newClient_to_oldServer', 'A', 'B'), ('oldClient_to_newServer', 'B', 'A')]:
        state['compat'][direction] = {'ok': False}
        save()
        try:
            boot_host_release(h_pack, 'compat')
            r = measure_one_run(c_pack, 'compat_' + c_pack, relay_cfg_compat)
            state['compat'][direction] = {
                'ok': bool(r.get('joined') and r.get('hops_completed_25of25', 0) == 8 and not r.get('client_log_errors')),
                'detail': {k: r.get(k) for k in ('joined', 'join_s', 'transport_after_join', 'transport_end',
                                                'hops_completed_25of25', 'hop_t_load_mean_s', 'tour_wall_s',
                                                'batch_sc_wire_mb', 'eff_tcpDelay', 'eff_quicTimeout',
                                                'eff_adaptive', 'client_log_errors', 'error_state')},
            }
        except Exception as e:
            state['compat'][direction] = {'ok': False, 'exception': repr(e)}
        finally:
            state['compat'][direction]['host_log_errors'] = stop_host_clean(h_pack + '_compat')
            save()
            log(f"compat {direction}: ok={state['compat'][direction].get('ok')} "
                f"detail={state['compat'][direction].get('detail') or state['compat'][direction].get('exception')}")

    relay_cfg_ab = dict(delay_ms=45, jitter_ms=20, loss=0.03, cs_rate_bps=4_000_000, sc_rate_bps=4_000_000, max_queue_s=2.5)
    order = ['A', 'B', 'B', 'A', 'B', 'A', 'A', 'B']
    state['ab'] = {'order': order, 'relay_cfg': relay_cfg_ab, 'runs': []}
    save()
    cur_h_pack = None
    for idx, pack in enumerate(order):
        if pack != cur_h_pack or CUR_HOST is None:
            if CUR_HOST is not None:
                stop_host_clean(cur_h_pack + '_ab_switch')
                time.sleep(2)
            cur_h_pack = pack
            boot_host_release(pack, f'ab{idx+1}')
        run_rec = measure_one_run(pack, f'ab_r{idx+1}_{pack}', relay_cfg_ab)
        run_rec['run_index'] = idx + 1
        state['ab']['runs'].append(run_rec)
        save()
        log(f"AB [{idx+1}/8] pack={pack} joined={run_rec.get('joined')} join={run_rec.get('join_s')}s "
            f"done={run_rec.get('hops_completed_25of25')}/8 tour={run_rec.get('tour_wall_s')}s "
            f"wireMB={run_rec.get('batch_sc_wire_mb')} tr={run_rec.get('transport_end')}")


def main():
    try:
        run_all()
    except Exception:
        import traceback
        state['fatal'] = traceback.format_exc()
        log('FATAL ' + state['fatal'][-800:])
        save()
    finally:
        try:
            stop_host_clean('final_cleanup')
        except Exception:
            pass
        if relay is not None:
            try:
                relay.close()
            except Exception:
                pass
        try:
            sm.stop_all()
        except Exception:
            pass
        time.sleep(3)
        state['leftover'] = [p[0] for p in sm.procs if sm.is_pid_alive(p[1])]
        save()
        log(f"RELEASE VERIFY DONE leftover={state['leftover']} fatal={'yes' if state['fatal'] else 'no'}")


if __name__ == '__main__':
    if '--selfcheck' in sys.argv:
        print('selfcheck ok:', free_port() != free_port(), os.path.isfile(NEW_B_ZIP))
    else:
        main()
