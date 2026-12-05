# Copyright 2026 - Solely by BrotherBoard
# Intended for personal use only
# Bug? Feedback? Discord >> @BrotherBoard

"""
BetterBRP v1.0.0 - See Everything

A more complete replay saver.
Appends to saved BRP files:
- Chat messages
- Spaz analog movements
- Spaz key presses
"""

plugman = dict(
    plugin_name="better_brp",
    description=(
        "A more complete replay saver. "
        "Saved BRP files should have: "
        "chat messages, "
        "spaz analog movements and "
        "spaz key presses."
    ),
    external_url="https://BroBordd.github.io/byBordd",
    authors=[
        {
            "name": "BrotherBoard",
            "email": "brobordd@gmail.com",
            "discord": "BrotherBoard",
            "github": "BroBordd"
        },
    ],
    version='1.0.0',
)

from collections import deque
from datetime import datetime
from os import replace
from os.path import basename, getsize, join
from struct import pack, unpack_from
from threading import Thread
from time import monotonic, sleep

from babase import AppTimer, Plugin, get_replays_dir, pushcall, screenmessage
from bascenev1 import get_chat_messages, get_connection_to_host_info_2


# huffman
def tree():
    table = {
        0: 101342, 1: 9667, 2: 3497, 3: 1072, 5: 3793, 8: 2815, 9: 5235,
        13: 3570, 17: 1383, 21: 2970, 24: 2857, 33: 1199, 63: 1494, 64: 1974,
        77: 1351, 191: 1475,
    }
    fq = [0] * 511
    pr = [0] * 511
    lf = [-1] * 511
    rt = [-1] * 511
    for i, v in table.items():
        fq[i] = v
    n = 256
    while n < 511:
        i = 0
        while pr[i] != 0:
            i += 1
        a = i
        i += 1
        while pr[i] != 0:
            i += 1
        b = i
        i += 1
        while i < n:
            if pr[i] == 0:
                if fq[a] > fq[b]:
                    if fq[i] < fq[a]:
                        a = i
                elif fq[i] < fq[b]:
                    b = i
            i += 1
        fq[n] = fq[a] + fq[b]
        pr[a] = pr[b] = n - 255
        rt[n] = a
        lf[n] = b
        n += 1
    return lf, rt


L, R = tree()


# inflate
def decode(s):
    if not s:
        return b''
    if not s[0] >> 7:
        return bytes(s)
    nb = (len(s) - 1) * 8 - (s[0] & 0x0F)
    if nb < 0:
        raise ValueError('invalid huffman data')
    p = s[1:] + b'\0\0'
    o = bytearray()
    t = 0
    try:
        while t < nb:
            fl = (p[t >> 3] >> (t & 7)) & 1
            t += 1
            if fl:
                n = 510
                while True:
                    if not (p[t >> 3] >> (t & 7)) & 1:
                        if L[n] == -1:
                            break
                        n = L[n]
                    else:
                        if R[n] == -1:
                            break
                        n = R[n]
                    t += 1
                    if L[n] == -1 and R[n] == -1:
                        break
                    if t > nb:
                        raise ValueError('huffman bit overrun')
                o.append(n)
            else:
                lo = t & 7
                b = p[t >> 3]
                if lo:
                    b = (b >> lo) | (p[(t >> 3) + 1] << (8 - lo))
                o.append(b & 255)
                t += 8
    except IndexError as e:
        raise ValueError('truncated huffman data') from e
    return bytes(o)


# encode
def varint(v):
    o = bytearray()
    while v >= 0x80:
        o.append((v & 0x7F) | 0x80)
        v >>= 7
    o.append(v)
    return bytes(o)


# parse
def unvarint(b, p):
    v = sh = 0
    while True:
        x = b[p]
        p += 1
        v |= (x & 0x7F) << sh
        if not x & 0x80:
            return v, p
        sh += 7


# fold
def zigzag(v):
    return ((v << 1) ^ (v >> 31)) & 0xFFFFFFFF


# unfold
def unzigzag(b, p):
    v, p = unvarint(b, p)
    return (v >> 1) ^ -(v & 1), p


# wrap
def frame(p):
    n = len(p)
    if n < 254:
        return bytes([n]) + p
    if n <= 65535:
        return b'\xfe' + pack('<H', n) + p
    return b'\xff' + pack('<I', n) + p


# preamble
def header(d):
    if len(d) < 6 or unpack_from('<I', d, 0)[0] != 83749:
        raise ValueError('not a brp file')
    v = unpack_from('<H', d, 4)[0]
    if v < 24 or 38 <= v <= 55:
        raise ValueError(f'unsupported replay protocol {v}')
    p = 6
    if v >= 39:
        (c,) = unpack_from('<I', d, p)
        p += 4
        for _ in range(c):
            (n,) = unpack_from('<I', d, p)
            p += 4 + n
        if p > len(d):
            raise ValueError('truncated brp header')
    return v, v >= 44, p


# chunks
def records(d, p):
    n = len(d)
    while p < n:
        l = d[p]
        q = p + 1
        if l == 254:
            if q + 2 > n:
                return
            l = unpack_from('<H', d, q)[0]
            q += 2
        elif l == 255:
            if q + 4 > n:
                return
            l = unpack_from('<I', d, q)[0]
            q += 4
        if q + l > n:
            return
        yield d[q : q + l], q + l
        p = q + l


# duration
def millis(raw, cp):
    t = 0
    o = 1
    n = len(raw)
    while o < n:
        if cp:
            sz, o = unvarint(raw, o)
        else:
            if o + 2 > n:
                break
            sz = unpack_from('<H', raw, o)[0]
            o += 2
        if o + sz > n:
            break
        if sz:
            c = raw[o]
            if c == 0:
                t += unzigzag(raw, o + 1)[0] if cp else unpack_from('<i', raw, o + 1)[0]
            elif cp and c == 65:
                _, p = unzigzag(raw, o + 1)
                t += unzigzag(raw, p)[0]
            elif cp and c == 67:
                a, p = unzigzag(raw, o + 1)
                _, p = unzigzag(raw, p)
                t += a + unzigzag(raw, p)[0]
        o += sz
    return t


# message
def chat(text, ver):
    cp = ver >= 44
    if ver >= 39:
        text = '\x01' + text
    b = text[:1000].encode('utf-8', 'replace')
    sl = varint(zigzag(len(b))) if cp else pack('<i', len(b))
    c = bytes([50]) + sl + b + pack('<3f', 1.0, 1.0, 1.0)
    return bytes([1]) + (varint(len(c)) if cp else pack('<H', len(c))) + c


# integer
def signed(v):
    return varint(zigzag(v))


# opcode
def command(c, *a):
    return bytes([c]) + b''.join(signed(i) for i in a)


# vector
def floats(n, a, v):
    return command(24, n, a, len(v)) + pack(f'<{len(v)}f', *v)


# label
def string(n, a, t):
    b = t.encode()
    return command(26, n, a, len(b)) + b


# number
def scalar(n, a, v):
    return command(21, n, a) + pack('<f', v)


# bundle
def batch(cs_):
    o = bytearray([1])
    for c in cs_:
        o += varint(len(c)) + c
    return bytes(o)


# stream
def commands(raw):
    o = 1
    n = len(raw)
    while o < n:
        sz, o = unvarint(raw, o)
        if sz == 0 or o + sz > n:
            return
        yield raw[o], o + 1
        o += sz


class Tagger:
    def __init__(s):
        s.t = {}
        s.p = {}
        s.x = {}
        s.f = []
        s.n = 6000
        s.c = 0

    # reserve
    def alloc(s, k):
        r = []
        while len(r) < k:
            if s.f:
                r.append(s.f.pop())
            elif s.n < 10000:
                r.append(s.n)
                s.n += 1
            else:
                s.f += r
                return None
        return r

    # assets
    def textures(s, sc, o):
        if sc not in s.t:
            u = set(s.t.values())
            k = 0
            while 999 - 5 * k in u:
                k += 1
            b = 999 - 5 * k
            s.t[sc] = b
            names = ('buttonJump', 'buttonBomb', 'buttonPickUp', 'buttonPunch', 'nub')
            for j, nm in enumerate(names):
                o.append(command(11, sc, b - j, len(nm)) + nm.encode())
        return s.t[sc]

    # overlay
    def build(s, sc, sp):
        if sp in s.x:
            return []
        d = s.alloc(25)
        if not d:
            return []
        o = []
        b = s.textures(sc, o)
        r, c, m, a, n = d[:5]
        p = d[5:9]
        i = d[9:13]
        j = d[13:17]
        nb, nu = d[17:19]
        cb, sa, sb, e, dl, cl = d[19:25]
        k = []

        def math(q, op, v1=None, v2=None):
            o.append(command(4, sc, 13, q))
            if v1:
                o.append(floats(q, 1, v1))
            if v2:
                o.append(floats(q, 2, v2))
            o.append(string(q, 3, op))
            o.append(command(5, q))

        def image(q, t, col, op):
            o.append(command(4, sc, 11, q))
            for z in (21, 8, 7):
                o.append(command(23, q, z, 1))
            o.extend(
                [
                    floats(
                        q,
                        0,
                        (0.24, 0.24) if t < 4 else (0.44 if q == nb else 0.24,) * 2,
                    ),
                    floats(q, 3, col),
                    scalar(q, 2, op),
                    command(33, q, 13, b - t),
                    command(5, q),
                ]
            )

        def combine(q):
            o.append(command(4, sc, 16, q))
            o.append(command(22, q, 5, 3))
            o.append(command(5, q))

        math(r, 'add', (0.0, 1.5, 0.0))
        math(a, 'add', (-0.4, 0.0, 0.0))
        math(m, 'multiply', None, (0.1, 0.1, 0.0))
        math(n, 'add')
        combine(c)
        combine(cb)
        math(sa, 'multiply')
        math(sb, 'multiply')
        math(e, 'add')
        math(dl, 'multiply', None, (-0.1, -0.1, -0.2))
        math(cl, 'add', None, (0.3, 0.23, 0.5))
        k += [(sp, 47, r, 2), (r, 0, a, 2)]
        k += [(sp, 76, c, 0), (sp, 77, c, 1), (sp, 76, c, 2)]
        k += [(sp, 77, cb, 0), (sp, 76, cb, 1), (sp, 77, cb, 2)]
        k += [(c, 4, m, 1), (m, 0, n, 1), (a, 0, n, 2)]
        k += [(c, 4, sa, 1), (c, 4, sa, 2), (cb, 4, sb, 1), (cb, 4, sb, 2)]
        k += [(sa, 0, e, 1), (sb, 0, e, 2)]
        k += [(e, 0, dl, 1), (dl, 0, cl, 1), (cl, 0, nb, 3), (cl, 0, nu, 3)]
        keys = (
            (69, 0, (0.2, 0.6, 0.2), (0.4, 1.0, 0.4), (0.35, -0.2, 0.0)),
            (71, 1, (0.6, 0.0, 0.0), (1.0, 0.0, 0.0), (0.55, 0.0, 0.0)),
            (74, 2, (0.2, 0.6, 0.6), (0.4, 1.0, 1.0), (0.35, 0.2, 0.0)),
            (70, 3, (0.6, 0.6, 0.2), (1.0, 1.0, 0.4), (0.15, 0.0, 0.0)),
        )
        for q in range(4):
            at, t, c0, c1, off = keys[q]
            math(p[q], 'add', off)
            image(i[q], t, c0, 0.35)
            image(j[q], t, c1, 0.0)
            k += [(r, 0, p[q], 2), (p[q], 0, i[q], 1), (p[q], 0, j[q], 1)]
            k.append((sp, at, j[q], 2))
        image(nb, 4, (0.3, 0.23, 0.5), 0.5)
        image(nu, 4, (0.3, 0.23, 0.5), 0.3)
        k += [(a, 0, nb, 1), (n, 0, nu, 1)]
        o += [command(19, *z) for z in k]
        s.x[sp] = (sc, d)
        s.c += 1
        return o

    # delete
    def remove(s, sp):
        sc, d = s.x.pop(sp)
        s.f += d
        return [command(7, q) for q in reversed(d)]

    # clear
    def drop(s, sc):
        o = []
        for sp in [q for q, v in s.x.items() if v[0] == sc]:
            o += s.remove(sp)
        for q in [q for q, v in s.p.items() if v == sc]:
            del s.p[q]
        b = s.t.pop(sc, None)
        if b is not None:
            o += [command(12, b - j) for j in range(5)]
        return o

    # watch
    def scan(s, raw):
        bf = []
        af = []
        for c, p in commands(raw):
            try:
                if c in (4, 68):
                    sc, p = unzigzag(raw, p)
                    ty, p = unzigzag(raw, p)
                    q, p = unzigzag(raw, p)
                    if ty == 18:
                        if c == 68:
                            af += s.build(sc, q)
                        else:
                            s.p[q] = sc
                elif c == 5:
                    q, p = unzigzag(raw, p)
                    if q in s.p:
                        af += s.build(s.p.pop(q), q)
                elif c == 7:
                    q, p = unzigzag(raw, p)
                    s.p.pop(q, None)
                    if q in s.x:
                        bf += s.remove(q)
                elif c == 3:
                    sc, p = unzigzag(raw, p)
                    bf += s.drop(sc)
            except IndexError:
                break
        return bf, af


# delta
def added(a, b):
    if a == b:
        return []
    for k in range(min(len(a), len(b)), 0, -1):
        if a[-k:] == b[:k]:
            return b[k:]
    return list(b)


# merge
def splice(src, dst, ev):
    with open(src, 'rb') as f:
        d = f.read()
    ver, cp, po = header(d)
    rs = []
    end = po
    for pl, end in records(d, po):
        raw = decode(pl)
        ms = millis(raw, cp) if raw and raw[0] == 1 else 0
        rs.append((pl, ms, raw))
    tot = sum(r[1] for r in rs)
    ev = [(tot - b, t) for b, t in ev]
    if ev and min(t for t, _ in ev) < -3000:
        return None
    pe = deque(sorted(ev, key=lambda e: e[0]))
    out = bytearray(d[:po])
    cum = 0
    ins = 0
    tg = Tagger() if cp else None

    def emit(lim):
        nonlocal ins
        while pe and (lim is None or pe[0][0] <= lim):
            _, t = pe.popleft()
            out.extend(frame(chat(t, ver)))
            ins += 1

    for pl, ms, raw in rs:
        af = []
        if tg and raw and raw[0] == 1:
            bf, af = tg.scan(raw)
            if bf:
                out.extend(frame(batch(bf)))
        out.extend(frame(pl))
        if af:
            out.extend(frame(batch(af)))
        cum += ms
        emit(cum)
    emit(None)
    tmp = dst + '.tmp'
    with open(tmp, 'wb') as f:
        f.write(out)
    replace(tmp, dst)
    return tot, ins, len(d) - end, tg.c if tg else 0


# ba_meta require api 9
# ba_meta export babase.Plugin
class byBordd(Plugin):
    def __init__(s):
        s.tm = None
        s.cn = False
        s.sv = []
        s.ev = []
        s.pd = None

    # start
    def on_app_running(s):
        s.tm = AppTimer(0.5, s.tick, repeat=True)
        s.hook()

    # patch
    def hook(s):
        from baclassic._appmode import ClassicAppMode

        for nm, af in (('on_engine_will_reset', 0), ('on_engine_did_reset', 1)):
            o = getattr(ClassicAppMode, nm)
            if getattr(o, '_cib', 0):
                o = o._o

            def wrapper(m, *a, _o=o, _a=af, **k):
                if not _a:
                    s.ending()
                try:
                    return _o(m, *a, **k)
                finally:
                    if _a:
                        s.ended()

            wrapper._cib = 1
            wrapper._o = o
            setattr(ClassicAppMode, nm, wrapper)

    # before
    def ending(s):
        s.tick()
        s.stop(monotonic())

    # after
    def ended(s):
        p, s.pd = s.pd, None
        if p is None:
            return
        fo = get_replays_dir()
        st = datetime.now().strftime('%Y-%m-%d_%H-%M-%S')
        Thread(
            target=s.work,
            args=(join(fo, '__lastReplay.brp'), join(fo, f'replay_{st}.brp'), *p),
            daemon=True,
        ).start()

    # finish
    def stop(s, now):
        if not s.cn:
            return
        s.cn = False
        e, s.ev = s.ev, []
        s.sv = []
        s.pd = (e, now)

    # poll
    def tick(s):
        try:
            c = get_connection_to_host_info_2() is not None
            ch = list(get_chat_messages()) if c else []
        except Exception:
            return
        now = monotonic()
        if c and not s.cn:
            s.cn = True
            s.ev = []
            s.sv = ch
        elif c:
            for t in added(s.sv, ch):
                if len(s.ev) < 5000:
                    s.ev.append((now, t))
            s.sv = ch
        else:
            s.stop(now)

    # export
    def work(s, src, dst, ev, te):
        try:
            if not s.wait(src):
                return
            r = splice(src, dst, [((te - t) * 1000.0, x) for t, x in ev])
            if r is None:
                return
            m = f'Replay saved: {basename(dst)}'
        except Exception as e:
            m = f'Replay failed: {e}'
        pushcall(lambda: screenmessage(m), from_other_thread=True)

    # settle
    @staticmethod
    def wait(p):
        la = -1
        st = 0
        t0 = monotonic()
        while monotonic() - t0 < 10.0:
            try:
                z = getsize(p)
            except OSError:
                z = -1
            if z != -1 and la != -1 and z < la:
                return False
            st = st + 1 if (z == la and z > 6) else 0
            la = z
            if st >= 2:
                return True
            sleep(0.25)
        raise RuntimeError('replay file never settled')

