# -*- coding: utf-8 -*-
import json
import os
import statistics

P = r'C:\Users\CelestNya\WorkBuddy\系统空间\mc_opt\ab_lab\KEEL_OFFICIAL_BENCH\results_v3.json'


def mean(xs):
    xs = [x for x in xs if isinstance(x, (int, float))]
    return round(statistics.mean(xs), 3) if xs else None


def med(xs):
    xs = [x for x in xs if isinstance(x, (int, float))]
    return round(statistics.median(xs), 3) if xs else None


def rng(xs):
    xs = [x for x in xs if isinstance(x, (int, float))]
    return [round(min(xs), 3), round(max(xs), 3)] if xs else None


def pct_gain(al, ctrl, lower_better=True):
    if not isinstance(al, (int, float)) or not isinstance(ctrl, (int, float)) or ctrl == 0:
        return None
    if lower_better:
        return round((1.0 - al / ctrl) * 100.0, 1)
    return round((al / ctrl - 1.0) * 100.0, 1)


def summarize_visit(visits, gkey):
    done_visits = [v for v in visits if v.get('done249') and v.get('connect_to_done_s')]
    out = {
        'n': len(visits),
        'done249_n': len(done_visits),
        'joined_n': sum(1 for v in visits if v.get('joined')),
        'transports': [v.get('transport') for v in visits],
        'connect_to_done_mean': mean([v.get('connect_to_done_s') for v in done_visits]),
        'connect_to_done_median': med([v.get('connect_to_done_s') for v in done_visits]),
        'connect_to_done_range': rng([v.get('connect_to_done_s') for v in done_visits]),
        'join_to_world_mean': mean([v.get('join_to_world_s') for v in done_visits]),
        'load_s_after_world_mean': mean([v.get('load_s') for v in done_visits]),
        'ping_p50_mean': mean([(v.get('ping') or {}).get('p50') for v in visits]),
        'ping_p95_mean': mean([(v.get('ping') or {}).get('p95') for v in visits]),
        'ping_p95_median_of': med([(v.get('ping') or {}).get('p95') for v in visits]),
        'ping_p95_range': rng([(v.get('ping') or {}).get('p95') for v in visits]),
        'ping_recv_mean': mean([(v.get('ping') or {}).get('recv') for v in visits]),
        'wire_conn_total_mib_mean': mean([(v.get('conn_down_wire_mib') or 0) + (v.get('conn_up_wire_mib') or 0) for v in done_visits]),
        'wire_down_mib_mean': mean([v.get('conn_down_wire_mib') for v in done_visits]),
        'wire_up_mib_mean': mean([v.get('conn_up_wire_mib') for v in done_visits]),
        'per_client_loadwin_down_mbps': mean([(v.get('load_win_down_wire_mib') or 0) * 8.0 / 1.048576 / v['load_s'] for v in done_visits if v.get('load_s') and v.get('load_s') > 0.05]),
        'per_client_conn_mbps': mean([((v.get('conn_down_wire_mib') or 0) + (v.get('conn_up_wire_mib') or 0)) * 8.0 / 1.048576 / v['connect_to_done_s'] for v in done_visits]),
    }
    if gkey == 'vanilla':
        out['app_stream_mib_mean'] = mean([(v.get('conn_down_tcp_stream_mib') or 0) + (v.get('conn_up_tcp_stream_mib') or 0) for v in done_visits])
        out['app_stream_src'] = 'TCP payload bytes at relay (excludes TCP/IP headers & retransmissions)'
    else:
        vals = []
        for v in done_visits:
            sr, stx = v.get('stream_rx'), v.get('stream_tx')
            if isinstance(sr, (int, float)) and isinstance(stx, (int, float)):
                vals.append((sr + stx) / 1048576.0)
        out['app_stream_mib_mean'] = mean(vals)
        out['app_stream_src'] = 'Keel ConnectionMetrics streamRx+streamTx (excludes transport overhead & retransmissions)'
    return out


def main():
    d = json.load(open(P, encoding='utf-8'))
    groups = d.get('groups', {})
    summ = {'A': {}, 'finished_at': d.get('finished_at')}
    for gk in ('vanilla', 'keel', 'al'):
        g = groups.get(gk) or {}
        if 'partA' not in g:
            continue
        pa = g['partA']
        firsts = [v['first'] for k, v in sorted(pa.items()) if 'first' in v]
        rets = [v['return'] for k, v in sorted(pa.items()) if 'return' in v]
        gout = {'cfg_host': g.get('cfg_host'), 'vd_set': g.get('vd_set'),
                'first': summarize_visit(firsts, gk), 'return': summarize_visit(rets, gk),
                'partB': g.get('partB', [])}
        c1 = pa.get('c1') or {}
        gout['client_cfg_c1'] = c1.get('keel_cfg')
        summ['A'][gk] = gout

    cmpA = {}
    for stage in ('first', 'return'):
        cmpA[stage] = {}
        for target, base in (('al', 'vanilla'), ('al', 'keel'), ('keel', 'vanilla')):
            if target not in summ['A'] or base not in summ['A']:
                continue
            t = summ['A'][target][stage]
            b = summ['A'][base][stage]
            key = '%s_vs_%s' % (target, base)
            cmpA[stage][key] = {
                'connect_to_done_saved_pct': pct_gain(t['connect_to_done_mean'], b['connect_to_done_mean'], True),
                'ping_p95_mean_drop_pct': pct_gain(t['ping_p95_mean'], b['ping_p95_mean'], True),
                'wire_bytes_saved_pct': pct_gain(t['wire_conn_total_mib_mean'], b['wire_conn_total_mib_mean'], True),
                'app_stream_saved_pct': pct_gain(t['app_stream_mib_mean'], b['app_stream_mib_mean'], True),
            }
    summ['comparisons_partA'] = cmpA

    b_by_n = {}
    for gk in ('vanilla', 'keel', 'al'):
        for step in (summ['A'].get(gk, {}).get('partB') or []):
            b_by_n.setdefault(step['n'], {})[gk] = step
    cmpB = {}
    for n, mp in sorted(b_by_n.items()):
        row = {'raw': mp, 'comparisons': {}}
        for target, base in (('al', 'vanilla'), ('al', 'keel'), ('keel', 'vanilla')):
            if target not in mp or base not in mp:
                continue
            t, b = mp[target], mp[base]
            row['comparisons']['%s_vs_%s' % (target, base)] = {
                'load_wall_saved_pct': pct_gain(t['load_wall_to_all_s'], b['load_wall_to_all_s'], True),
                'per_client_mib_saved_pct': pct_gain(t['load_per_client_mib'], b['load_per_client_mib'], True),
                'per_client_mbps_change_pct': pct_gain(t['load_per_client_mbps'], b['load_per_client_mbps'], False),
                'steady_down_kibs_change_pct': pct_gain(t['steady10s_per_client_down_kibs'], b['steady10s_per_client_down_kibs'], False),
            }
        cmpB[str(n)] = row
    summ['comparisons_partB'] = cmpB
    out_p = os.path.join(os.path.dirname(P), 'summary_v3.json')
    with open(out_p, 'w', encoding='utf-8') as f:
        json.dump(summ, f, ensure_ascii=False, indent=2)
    print(json.dumps(summ, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
