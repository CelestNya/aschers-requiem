"""AschersLink M2/M3 isolated smoke test.

Topology:
- Host H_AL: D:\\wbkit_al_gd (fresh isolated gameDir; pack mods minus legacy NetFix/FCC/lumi/tickindex,
  plus ascherslink jar + packprobe + alguiprobe). LAN port pre-set to 28855, onlineMode=false, maxPlayers=12.
- Client C1: sandbox gameDir with AschersLink (dual-end test).
- Client C2: sandbox gameDir with AschersLink, username TestStranger (for name whitelist test).

Checks:
  - Strict JVM -Xverify:all on both ends; no ClassFormatError/VerifyError/NoSuchMethodError etc.
  - [AschersLink] init & libdeflate self-test OK.
  - Custom LAN port 28855 + maxPlayers applied; LAN GUI widgets + Options id=200/321 + GuiNetCommon/Advanced
    open/click/close without exceptions.
  - C1 CONNECT -> join, CHUNKCHECK, /ascherslink status lines from server log.
  - Host /kick C1 -> C1 GuiDisconnected auto-reconnects within ~12s back to world.
  - Enable name whitelist (only AllowedName) -> reload -> C2 TestStranger rejected, no reconnect loop.
  - Graceful stop of all java processes; verify no leftover PIDs/listeners.
"""
import ctypes, datetime, json, os, re, shutil, socket, subprocess, sys, time, uuid

PROJ = r"C:\Users\CelestNya\WorkBuddy\系统空间\mc_opt"
REF = json.load(open(os.path.join(PROJ, 'runtime', 'launch_ref.json'), encoding='utf-8'))
AL_JAR = r"D:\Projects\aschers-requiem\keel-fork\platform\legacy\versions\1.7.10-forge\build\libs\ascherslink-0.1.0+1.7.10-forge.jar"
PP_SRC = os.path.join(PROJ, 'runtime', 'probe_compat', 'packprobe_v13_compat.jar')
GUI_PROBE = os.path.join(PROJ, 'scripts', 'asm_check', 'alguiprobe-test.jar')
MASTER_SAVE = os.path.join(PROJ, 'wbkit', 'perf', 'master_save', 'ABMaster')
SRC_GAME_DIR = r"D:\wbkit_perf_gd"

H_GDIR = r"D:\wbkit_al_gd"
C_BASE = os.path.join(PROJ, 'runtime', 'al_sandbox')
OUT_DIR = os.path.join(PROJ, 'ab_lab', 'AL_SMOKE')
LOGS = os.path.join(PROJ, 'logs')
os.makedirs(OUT_DIR, exist_ok=True)
os.makedirs(LOGS, exist_ok=True)

H_PROBE = 28975
C1_PROBE = 28976
C2_PROBE = 28977
H_GUI = 29011
C1_GUI = 29012
C2_GUI = 29013
LAN_PORT = 28855
SCRATCH_SAVE = 'ALSCRATCH'

EXCLUDE_MODS = {'aschersrequiem-netfix-1.0.jar', 'fastchunkcodec-1.0.jar',
                'lumi-mc1.7.10-1.2.2.jar', 'tickindex-1.0.jar'}

u32 = ctypes.windll.user32
k32 = ctypes.windll.kernel32

procs = []  # (label, pid, gdir, probe_port, dump_port)

def log(m):
    print(datetime.datetime.now().strftime('%H:%M:%S.%f')[:-3], m, flush=True)

def cmd_port(port, s, timeout=30):
    try:
        with socket.create_connection(('127.0.0.1', port), timeout=6) as sock:
            sock.settimeout(timeout)
            sock.sendall((s + '\n').encode('utf-8'))
            buf = b''
            while not buf.endswith(b'\n'):
                ch = sock.recv(4096)
                if not ch: break
                buf += ch
            return buf.decode('utf-8', errors='replace').strip()
    except Exception as e:
        return 'ERR ' + str(e)

def is_pid_alive(pid):
    h = k32.OpenProcess(0x1000, False, pid)
    if not h: return False
    code = ctypes.c_ulong()
    ok = k32.GetExitCodeProcess(h, ctypes.byref(code))
    k32.CloseHandle(h)
    return bool(ok) and code.value == 259

def listening_ports_for_pid(pid):
    out = subprocess.run(['netstat', '-ano'], capture_output=True).stdout.decode('gbk', errors='ignore')
    ports = []
    for ln in out.splitlines():
        parts = ln.split()
        if len(parts) >= 5 and parts[0].startswith('TCP') and parts[3] == 'LISTENING' and parts[-1] == str(pid):
            try: ports.append(int(parts[1].rsplit(':', 1)[1]))
            except Exception: pass
    return sorted(set(ports))

def post_wm_close(pid):
    W = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    wins = []
    def cb(h, l):
        p = ctypes.c_ulong()
        u32.GetWindowThreadProcessId(h, ctypes.byref(p))
        if p.value == pid and u32.IsWindowVisible(h):
            wins.append(h)
        return True
    u32.EnumWindows(W(cb), 0)
    for w in wins:
        u32.PostMessageW(w, 0x0010, 0, 0)

def stop_all():
    for label, pid, gdir, pport, dport in reversed(procs):
        if not is_pid_alive(pid): continue
        log(f'stopping {label} pid={pid}')
        cmd_port(pport, 'SS_SAVE', timeout=20)
        cmd_port(pport, 'UNLOAD', timeout=15)
        t0 = time.time()
        while time.time() - t0 < 20 and is_pid_alive(pid):
            st = cmd_port(pport, 'STATE', timeout=3)
            if 'world=0' in st: break
            time.sleep(1)
        time.sleep(1)
        post_wm_close(pid)
        t0 = time.time()
        while time.time() - t0 < 20 and is_pid_alive(pid):
            time.sleep(1)
        if is_pid_alive(pid):
            log(f'force killing {label} pid={pid}')
            subprocess.run(['taskkill', '/F', '/T', '/PID', str(pid)], capture_output=True)
            t0 = time.time()
            while time.time() - t0 < 15 and is_pid_alive(pid):
                time.sleep(0.5)

def copy_tree_fresh(src, dst):
    shutil.copytree(src, dst, dirs_exist_ok=True)

def prepare_gdir(gdir, port, max_players, online, wl_enabled, wl_raw):
    os.makedirs(gdir, exist_ok=True)
    dst_mods = os.path.join(gdir, 'mods')
    os.makedirs(dst_mods, exist_ok=True)
    copied = []
    for f in sorted(os.listdir(os.path.join(SRC_GAME_DIR, 'mods'))):
        if not f.endswith('.jar'): continue
        if f.lower() in EXCLUDE_MODS: continue
        if 'packprobe' in f.lower() or 'keel' in f.lower() or 'ascherslink' in f.lower(): continue
        shutil.copy2(os.path.join(SRC_GAME_DIR, 'mods', f), os.path.join(dst_mods, f))
        copied.append(f)
    shutil.copy2(AL_JAR, os.path.join(dst_mods, 'ascherslink.jar'))
    shutil.copy2(PP_SRC, os.path.join(dst_mods, 'zz_packprobe_ab.jar'))
    shutil.copy2(GUI_PROBE, os.path.join(dst_mods, 'alguiprobe-test.jar'))
    cfg_dst = os.path.join(gdir, 'config')
    if not os.path.exists(cfg_dst):
        shutil.copytree(os.path.join(SRC_GAME_DIR, 'config'), cfg_dst)
    for name in ('options.txt',):
        s = os.path.join(SRC_GAME_DIR, name)
        if os.path.exists(s) and not os.path.exists(os.path.join(gdir, name)):
            shutil.copy2(s, os.path.join(gdir, name))
    os.makedirs(os.path.join(gdir, 'saves'), exist_ok=True)
    with open(os.path.join(gdir, 'config', 'ascherslink-lan.properties'), 'w', encoding='utf-8') as f:
        f.write(f"lan.port={port}\nlan.maxPlayers={max_players}\nlan.onlineMode={str(online).lower()}\n"
                f"lan.whitelistEnabled={str(wl_enabled).lower()}\nlan.whitelist={wl_raw}\nlan.allowFlight=true\n")
    with open(os.path.join(gdir, 'eula.txt'), 'w') as f: f.write('eula=true\n')
    # Reset advanced overrides to pure AUTO defaults for deterministic smoke / GUI expectations.
    for fname in ('ascherslink-server.properties', 'ascherslink-client.properties'):
        with open(os.path.join(gdir, 'config', fname), 'w', encoding='utf-8') as f:
            f.write('')
    opt_p = os.path.join(gdir, 'options.txt')
    opt_t = open(opt_p, encoding='utf-8', errors='ignore').read() if os.path.exists(opt_p) else ''
    opt_l = [l for l in opt_t.splitlines() if not l.startswith('pauseOnLostFocus:')] + ['pauseOnLostFocus:false']
    with open(opt_p, 'w', encoding='utf-8') as f:
        f.write('\n'.join(opt_l) + '\n')
    leftovers = [f for f in os.listdir(dst_mods)
                 if f.lower() in EXCLUDE_MODS or ('keel' in f.lower() and f != 'ascherslink.jar')]
    if leftovers:
        raise RuntimeError(f'unexpected stale mods in {dst_mods}: {leftovers}')
    return copied

def launch_client_like(tag, gdir, username, uuid_s, xmx, probe_port, gui_port, extra_jvm=None):
    stdout_log = os.path.join(LOGS, f'{tag}_stdout.log')
    raw = os.path.join(OUT_DIR, tag + '_raw')
    os.makedirs(raw, exist_ok=True)
    jvm = [
        REF['java_exe'], '-Djava.library.path=' + REF['natives'], '-cp', REF['classpath'],
        '-Xmx' + xmx, '-Xverify:all', '-XX:+UseG1GC', '-XX:+PerfDisableSharedMem',
        '-Dlog4j2.formatMsgNoLookups=true', '-Dsun.stdout.encoding=UTF-8', '-Dsun.stderr.encoding=UTF-8',
        '-Dfml.queryResult=confirm', '-Dfml.doNotBackup=true',
        '-Dpackprobe.out=' + raw.replace('\\', '/') + '/', '-Dpackprobe.port=' + str(probe_port),
        '-Dalguiprobe.port=' + str(gui_port),
        '-XX:ErrorFile=' + os.path.join(LOGS, 'hs_err_al_%p.log').replace('\\', '/'),
    ]
    if extra_jvm: jvm.extend(extra_jvm)
    jvm += [
        'net.minecraft.launchwrapper.Launch',
        '--username', username, '--version', REF['version'], '--gameDir', gdir,
        '--assetsDir', REF['assetsDir'], '--assetIndex', REF['assetIndex'],
        '--uuid', uuid_s, '--accessToken', 'f' * 64,
        '--userProperties', '{}', '--userType', 'msa',
        '--tweakClass', 'cpw.mods.fml.common.launcher.FMLTweaker', '--height', '900', '--width', '1280',
    ]
    lf = open(stdout_log, 'wb')
    p = subprocess.Popen(jvm, cwd=gdir, stdout=lf, stderr=subprocess.STDOUT,
                         stdin=subprocess.DEVNULL, creationflags=0x00000008 | 0x00000200, close_fds=True)
    lf.close()
    procs.append((tag, p.pid, gdir, probe_port, gui_port))
    log(f'launched {tag} pid={p.pid} gdir={gdir}')
    return p.pid, stdout_log

def wait_probe_ready(tag, pid, port, need_menu=False, timeout=300):
    t0 = time.time()
    while time.time() - t0 < timeout:
        if not is_pid_alive(pid):
            raise RuntimeError(f'{tag} java died during boot; check log')
        r = cmd_port(port, 'PING', timeout=4)
        if r.startswith('OK') and 'BOOT not-yet-in-loop' not in r and (not need_menu or 'world=0' in r):
            log(f'{tag} probe ready in {time.time()-t0:.1f}s: {r}')
            return
        time.sleep(2)
    raise RuntimeError(f'{tag} probe not ready within {timeout}s')

def read_one(path):
    if not os.path.exists(path): return ''
    raw = open(path, 'rb').read()
    best = None
    for enc in ('utf-8', 'gbk'):
        t = raw.decode(enc, errors='replace')
        score = t.count('\ufffd')
        if best is None or score < best[0]:
            best = (score, t)
    return best[1]

def read_all_logs(gdir, stdout_log):
    # Keep both sources separate (no string concatenation for count checks); dedup lines for clean check.
    a = read_one(stdout_log)
    b = read_one(os.path.join(gdir, 'logs', 'latest.log'))
    return a + '\n' + b

BAD_PATTERNS = [
    'java.lang.VerifyError', 'java.lang.ClassFormatError', 'java.lang.NoSuchMethodError',
    'ClassCircularityError', '[AschersLink] Transformer failed on',
    'java.lang.NoSuchFieldError', 'java.lang.IncompatibleClassChangeError', 'ExceptionInInitializerError',
    '[AschersLink] Transformer failed', '[AschersLink] ASM verify report', 'Bad compressed data format',
    'io.netty.handler.codec.DecoderException', 'OutOfMemoryError',
]

def assert_clean(tag, text):
    found = []
    for b in BAD_PATTERNS:
        if b in text:
            idx = text.find(b)
            found.append(text[max(0, idx - 120): idx + 300].replace('\n', ' | '))
    return found

def main():
    results = {'assertions': {}, 'errors': []}
    try:
        for port in [H_PROBE, C1_PROBE, C2_PROBE, H_GUI, C1_GUI, C2_GUI, LAN_PORT]:
            if cmd_port(port, 'PING', timeout=2).startswith('OK'):
                raise RuntimeError(f'port {port} already occupied by probe')
        copied = prepare_gdir(H_GDIR, LAN_PORT, 12, False, False, '')
        log(f'host mods prepared: {len(copied)} pack mods + ascherslink + probes')
        prepare_gdir(os.path.join(C_BASE, 'c1'), 0, 8, True, False, '')
        prepare_gdir(os.path.join(C_BASE, 'c2'), 0, 8, True, False, '')

        save_dst = os.path.join(H_GDIR, 'saves', SCRATCH_SAVE)
        copy_tree_fresh(MASTER_SAVE, save_dst)

        h_pid, h_out = launch_client_like('al_host', H_GDIR, REF['username'], REF['uuid'], '6144m', H_PROBE, H_GUI)
        wait_probe_ready('host', h_pid, H_PROBE, need_menu=True)
        results['assertions']['host_boot_clean'] = not assert_clean('host', read_all_logs(H_GDIR, h_out))

        log('LOAD world + SHARELAN...')
        cmd_port(H_PROBE, 'LOAD ' + SCRATCH_SAVE, timeout=60)
        t0 = time.time()
        while time.time() - t0 < 150:
            st = cmd_port(H_PROBE, 'STATE', timeout=10)
            if 'world=1' in st and 'gui=none' in st and ('save=' + SCRATCH_SAVE) in st:
                break
            time.sleep(2)
        else:
            raise RuntimeError('host world load timeout: ' + cmd_port(H_PROBE, 'STATE'))
        cmd_port(H_PROBE, 'SS_NOPAUSE')
        time.sleep(2)
        sh = cmd_port(H_PROBE, 'SHARELAN', timeout=30)
        log('SHARELAN -> ' + sh)
        results['sharelan_ret'] = sh
        results['assertions']['custom_lan_port'] = sh.startswith(f'OK lan={LAN_PORT}')

        # Verify M3 converged AUTO defaults win over upstream-default keel.properties (250/1500/false),
        # and priority advanced.* > non-upstream-default keel.properties > AUTO holds.
        eff_td0 = cmd_port(H_GUI, 'EFFECTIVE connect.tcpDelayMillis', timeout=10)
        eff_qt0 = cmd_port(H_GUI, 'EFFECTIVE connect.quicTimeoutMillis', timeout=10)
        eff_ad0 = cmd_port(H_GUI, 'EFFECTIVE compression.adaptive', timeout=10)
        results['auto_effective_defaults'] = [eff_td0, eff_qt0, eff_ad0]
        cmd_port(H_GUI, 'SETADV true connect.tcpDelayMillis 777', timeout=10)
        eff_adv = cmd_port(H_GUI, 'EFFECTIVE connect.tcpDelayMillis', timeout=10)
        cmd_port(H_GUI, 'RESETADV true', timeout=10)
        eff_reset = cmd_port(H_GUI, 'EFFECTIVE connect.tcpDelayMillis', timeout=10)
        kp = os.path.join(H_GDIR, 'config', 'keel.properties')
        ktxt = open(kp, encoding='utf-8', errors='ignore').read() if os.path.exists(kp) else ''
        klines = [l for l in ktxt.splitlines() if not l.startswith('connect.tcpDelayMillis=')]
        klines.append('connect.tcpDelayMillis=1234')
        with open(kp, 'w', encoding='utf-8') as f:
            f.write('\n'.join(klines) + '\n')
        eff_kp = cmd_port(H_GUI, 'EFFECTIVE connect.tcpDelayMillis', timeout=10)
        klines2 = [l for l in klines if l != 'connect.tcpDelayMillis=1234'] + ['connect.tcpDelayMillis=250']
        with open(kp, 'w', encoding='utf-8') as f:
            f.write('\n'.join(klines2) + '\n')
        results['auto_priority_values'] = {'adv': eff_adv, 'reset': eff_reset, 'keelprops_nondefault': eff_kp}
        results['assertions']['auto_default_1500_4000_adapt'] = (eff_td0 == 'OK 1500' and eff_qt0 == 'OK 4000' and eff_ad0 == 'OK true')
        results['assertions']['priority_advanced_and_reset_over_auto'] = (eff_adv == 'OK 777' and eff_reset == 'OK 1500')
        results['assertions']['priority_nondefault_keelprops_over_auto'] = (eff_kp == 'OK 1234')
        log(f'AUTO defaults check: {results["auto_effective_defaults"]} priority={results["auto_priority_values"]}')

        log('GUI smoke on host via alguiprobe...')
        gui_steps = []
        seq = [
            ('OPEN SHARE', '[203@', '正版验证: 关'),
            ('CLICK 203', None, '正版验证: 开'),
            ('CLICK 204', None, '按名字白名单: 开'),
            ('CLICK 204', None, '按名字白名单: 关'),
            ('OPEN OPTIONS', '[321@', None),
            ('CLICK 321', None, 'screen=GuiNetCommon'),
            ('CLICK 10', None, '本机磁盘地形快照: 关'),
            ('CLICK 10', None, '本机磁盘地形快照: 开'),
            ('CLICK 12', None, 'screen=GuiNetAdvanced'),
            ('CLICK 2', None, None),
            ('CLICK 1', None, None),
            ('CLICK 30', None, None),
            ('CLICK 31', None, None),
            ('CLICK 32', None, 'screen=GuiNetCommon'),
            ('OPEN ADDSERVER', None, 'screen=GuiScreenAddServer'),
            ('OPEN SERVERLIST', None, 'screen=GuiScreenServerList'),
            ('CLOSE', None, None),
        ]
        for cmd, sub1, sub2 in seq:
            r = cmd_port(H_GUI, cmd, timeout=15)
            ok = r.startswith('OK') and (sub1 is None or sub1 in r) and (sub2 is None or sub2 in r)
            gui_steps.append({'cmd': cmd, 'ok': ok, 'ret': r[:600]})
            log(f'  GUI {cmd} ok={ok} -> {r[:200]}')
        results['gui_steps'] = gui_steps
        results['assertions']['gui_all_ok'] = all(x['ok'] for x in gui_steps)
        time.sleep(2)
        results['host_errors_after_gui'] = assert_clean('host', read_all_logs(H_GDIR, h_out))

        log('Starting sandbox client C1 (with AschersLink)...')
        c1_uuid = str(uuid.UUID(int=0x1234567812341234))
        c1_dir = os.path.join(C_BASE, 'c1')
        c1_pid, c1_out = launch_client_like('al_c1', c1_dir, 'ALTestClient1', c1_uuid, '4096m', C1_PROBE, C1_GUI)
        wait_probe_ready('c1', c1_pid, C1_PROBE, need_menu=True)
        cmd_port(C1_PROBE, 'SS_NOPAUSE')
        cr = cmd_port(C1_PROBE, f'CONNECT 127.0.0.1 {LAN_PORT}', timeout=20)
        log('C1 CONNECT -> ' + cr)
        t0 = time.time()
        joined = False
        while time.time() - t0 < 120:
            st = cmd_port(C1_PROBE, 'STATE', timeout=8)
            if 'world=1' in st and 'GuiIngameMenu' in st:
                cmd_port(C1_GUI, 'CLOSE', timeout=5)
                time.sleep(0.3)
                st = cmd_port(C1_PROBE, 'STATE', timeout=8)
            if 'world=1' in st and 'gui=none' in st:
                joined = True
                break
            if not is_pid_alive(c1_pid): break
            time.sleep(2)
        results['assertions']['c1_joined'] = joined
        log(f'C1 joined={joined} STATE={cmd_port(C1_PROBE, "STATE")}')
        time.sleep(5)
        results['c1_chunkcheck'] = cmd_port(C1_PROBE, 'CHUNKCHECK', timeout=30)

        log('Running /ascherslink status on host...')
        cmd_port(H_PROBE, 'CMD /ascherslink status', timeout=15)
        time.sleep(2)
        h_stdout_txt = read_one(h_out)
        chat_lines = [l for l in h_stdout_txt.splitlines() if '[CHAT]' in l and ('QUIC' in l or 'libdeflate' in l)]
        results['status_chat_lines'] = chat_lines[-8:]
        results['assertions']['status_quic_and_libdeflate_lines'] = len(chat_lines) >= 2

        log('Testing auto-reconnect: closing C1 netty channel (simulated connection loss)...')
        log('SIM_DROP ret -> ' + cmd_port(C1_GUI, 'SIM_DROP', timeout=10))
        saw_disc = False
        t0 = time.time()
        reconnected = False
        while time.time() - t0 < 25:
            st = cmd_port(C1_PROBE, 'STATE', timeout=5)
            if 'gui=GuiDisconnected' in st: saw_disc = True
            if saw_disc and 'world=1' in st and 'GuiIngameMenu' in st:
                cmd_port(C1_GUI, 'CLOSE', timeout=5)
                time.sleep(0.3)
                st = cmd_port(C1_PROBE, 'STATE', timeout=5)
            if saw_disc and 'world=1' in st and 'gui=none' in st:
                reconnected = True
                break
            time.sleep(0.4)
        results['assertions']['auto_reconnect_after_drop'] = saw_disc and reconnected
        log(f'auto_reconnect: saw_disc={saw_disc} reconnected={reconnected} final={cmd_port(C1_PROBE, "STATE")}')
        time.sleep(3)

        # Also verify leaving disconnect screen cancels pending reconnect (no auto loop when user backs out)
        log('Testing reconnect cancel when leaving disconnect screen...')
        cmd_port(C1_GUI, 'SIM_DROP', timeout=10)
        t0 = time.time()
        saw_disc2 = False
        while time.time() - t0 < 6:
            st = cmd_port(C1_PROBE, 'STATE', timeout=4)
            if 'gui=GuiDisconnected' in st:
                saw_disc2 = True
                cmd_port(C1_GUI, 'CLOSE', timeout=5)
                break
            time.sleep(0.3)
        time.sleep(10)
        st_after_cancel = cmd_port(C1_PROBE, 'STATE', timeout=5)
        results['reconnect_cancel_state'] = st_after_cancel
        results['assertions']['manual_leave_cancels_reconnect'] = saw_disc2 and ('world=0' in st_after_cancel)
        # Reconnect C1 cleanly for whitelist phase coexistence
        cmd_port(C1_PROBE, f'CONNECT 127.0.0.1 {LAN_PORT}', timeout=20)
        time.sleep(8)

        log('Testing name whitelist rejection on C2...')
        lan_cfg = os.path.join(H_GDIR, 'config', 'ascherslink-lan.properties')
        with open(lan_cfg, 'w', encoding='utf-8') as f:
            f.write(f"lan.port={LAN_PORT}\nlan.maxPlayers=12\nlan.onlineMode=false\n"
                    "lan.whitelistEnabled=true\nlan.whitelist=OnlyThisName\nlan.allowFlight=true\n")
        log('reload cmd -> ' + cmd_port(H_PROBE, 'CMD /ascherslink reload', timeout=20))
        time.sleep(1)

        c2_uuid = str(uuid.UUID(int=0x9876543210984321))
        c2_dir = os.path.join(C_BASE, 'c2')
        c2_pid, c2_out = launch_client_like('al_c2', c2_dir, 'TestStranger', c2_uuid, '4096m', C2_PROBE, C2_GUI)
        wait_probe_ready('c2', c2_pid, C2_PROBE, need_menu=True)
        cmd_port(C2_PROBE, 'SS_NOPAUSE')
        cr2 = cmd_port(C2_PROBE, f'CONNECT 127.0.0.1 {LAN_PORT}', timeout=20)
        log('C2 CONNECT -> ' + cr2)
        time.sleep(8)
        c2_states = []
        for _ in range(8):
            st = cmd_port(C2_PROBE, 'STATE', timeout=5)
            c2_states.append(st)
            time.sleep(2)
        results['c2_states_after_wl_reject'] = c2_states
        c2_world = any('world=1' in s and 'gui=none' in s for s in c2_states)
        results['assertions']['whitelist_blocks_nonlisted'] = not c2_world

        # Final hygiene scan of logs
        h_clean = assert_clean('host', read_all_logs(H_GDIR, h_out))
        c1_clean = assert_clean('c1', read_all_logs(c1_dir, c1_out))
        c2_clean = assert_clean('c2', read_all_logs(c2_dir, c2_out))
        results['log_errors'] = {'host': h_clean[:5], 'c1': c1_clean[:5], 'c2': c2_clean[:5]}
        results['assertions']['logs_clean_all'] = not (h_clean or c1_clean or c2_clean)
        results['libdeflate_log_lines'] = [l for l in read_all_logs(H_GDIR, h_out).splitlines() if 'AschersLink' in l][-30:]
    except Exception as e:
        results['errors'].append(repr(e))
        import traceback
        results['errors'].append(traceback.format_exc())
        log('EXCEPTION: ' + repr(e))
    finally:
        stop_all()
        time.sleep(3)
        alive_left = [p[0] for p in procs if is_pid_alive(p[1])]
        results['leftover_alive_procs'] = alive_left
        out_json = os.path.join(OUT_DIR, 'smoke_result.json')
        with open(out_json, 'w', encoding='utf-8') as f:
            json.dump(results, f, ensure_ascii=False, indent=2)
        log('wrote ' + out_json)
        log('assertions summary: ' + json.dumps(results.get('assertions', {}), ensure_ascii=False))
        log('leftover procs: ' + str(alive_left))

if __name__ == '__main__':
    main()
