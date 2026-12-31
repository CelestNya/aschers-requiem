# -*- coding: utf-8 -*-
import os
import struct
import zlib

SAVE_REGION = r'C:\Users\CelestNya\WorkBuddy\系统空间\mc_opt\wbkit\perf\populated_save\ABMasterPop\region'


def _read_terrain_pop(chunk_bytes):
    pos = 0

    def u8():
        nonlocal pos
        v = chunk_bytes[pos]
        pos += 1
        return v

    def u16():
        nonlocal pos
        v = struct.unpack_from('>H', chunk_bytes, pos)[0]
        pos += 2
        return v

    def i32():
        nonlocal pos
        v = struct.unpack_from('>i', chunk_bytes, pos)[0]
        pos += 4
        return v

    def skip(t):
        nonlocal pos
        if t == 1:
            pos += 1
        elif t == 2:
            pos += 2
        elif t in (3, 5):
            pos += 4
        elif t in (4, 6):
            pos += 8
        elif t == 7:
            n = i32(); pos += n
        elif t == 8:
            n = u16(); pos += n
        elif t == 9:
            et = u8(); n = i32()
            for _ in range(n):
                skip(et)
        elif t == 10:
            while True:
                tt = u8()
                if tt == 0:
                    break
                nn = u16(); pos += nn
                skip(tt)
        elif t == 11:
            n = i32(); pos += 4 * n
        elif t == 12:
            n = i32(); pos += 8 * n

    if u8() != 10:
        return None
    u16()
    result = None
    while True:
        tt = u8()
        if tt == 0:
            break
        nn = u16()
        name = chunk_bytes[pos:pos + nn].decode('utf-8', errors='replace')
        pos += nn
        if name == 'Level' and tt == 10:
            while True:
                t2 = u8()
                if t2 == 0:
                    break
                n2 = u16()
                nm = chunk_bytes[pos:pos + n2].decode('utf-8', errors='replace')
                pos += n2
                if nm == 'TerrainPopulated' and t2 == 1:
                    result = u8()
                else:
                    skip(t2)
        else:
            skip(tt)
    return result


def load_populated_map(cx, cz, half=16):
    m = {}
    for rx in range((cx - half) >> 5, ((cx + half) >> 5) + 1):
        for rz in range((cz - half) >> 5, ((cz + half) >> 5) + 1):
            p = os.path.join(SAVE_REGION, 'r.%d.%d.mca' % (rx, rz))
            if not os.path.exists(p):
                continue
            data = open(p, 'rb').read()
            for i in range(1024):
                off = struct.unpack_from('>I', data, i * 4)[0] >> 8
                if off == 0:
                    continue
                ccx = (i % 32) + rx * 32
                ccz = (i // 32) + rz * 32
                if abs(ccx - cx) > half or abs(ccz - cz) > half:
                    continue
                sec_len = struct.unpack_from('>I', data, off * 4096)[0]
                comp = data[off * 4096 + 5: off * 4096 + 4 + sec_len]
                try:
                    m[(ccx, ccz)] = _read_terrain_pop(zlib.decompress(comp))
                except Exception:
                    pass
    return m


def offsets_for_center(cx, cz, count=249):
    m = load_populated_map(cx, cz, half=12)
    offs = []
    for dx in range(-8, 9):
        for dz in range(-8, 9):
            if m.get((cx + dx, cz + dz)) == 1:
                offs.append((dx * dx + dz * dz, dx, dz))
    offs.sort()
    assert len(offs) >= count, 'only %d populated offsets for center (%d,%d)' % (len(offs), cx, cz)
    return [(dx, dz) for _, dx, dz in offs[:count]]


def csv_for_center(cx, cz, count=249):
    offs = offsets_for_center(cx, cz, count)
    return ','.join('%d:%d' % (dx, dz) for dx, dz in offs)
