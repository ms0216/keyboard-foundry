"""左手の親指の翼（クリック 2 個・ホイール・中クリック）の、部品の置き方と基板の外の形。体の座標。

部品の位置は**親指から**: 休めた親指の先を付け根（CMC）のまわりに内側へ回した弧（tools/hand.py の arc）の上に、
POD_ORDER の順で POD_PITCH おきに置く。どの部品も手前の縁（局所の −y）が付け根を向く（親指がまっすぐ来る向き）。
決定記録 docs/decisions/2026-12-15-left-thumb-wing.md。

数字の関数（place・local・holes・conn・outline・route_points ほか）は**標準ライブラリだけ**で書く:
基板の生成器（gen_pod.py・KiCad の Python 3.9）も同じ関数で部品を置く（同じ値を 2 か所に持たない）。
形（build123d）は関数の中で読む。
"""

import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
for _p in (ROOT, HERE):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))
from foundry.project import load   # noqa: E402
import hand                        # noqa: E402

P = load("hhkb_tented")
S = P.spec        # gen_case は自分の spec をここへ入れ直す（検査の書き換えが両方に効くように）

# 高さ（gen_case と同じ導き方。gen_case は build123d を読むので、ここでは spec から直接）
PCB_TOP = -S.PLATE_TO_PCB_TOP
PCB_BOTTOM = PCB_TOP - S.PCB_T
SOCKET_BOTTOM = PCB_BOTTOM - S.SOCKET_DROP
FLOOR_TOP = SOCKET_BOTTOM - S.FLOOR_CLEAR

J_MOUTH = 2.575        # KiCad の JST_SH_SM07B-SRSS-TB の足跡: 中心から口の面まで（足跡の +y・F.Fab の胴の縁）。
                       # JST の SH の図（側面）で信号の足は口の反対の面から 0.7 出て、固定の金具が口の側（右の gen_tb_sensor と同じ）
CABLE = (3.0, 1.6)     # 線 7 本（被覆 φ0.4〜0.8）を寝かせた束の幅・厚み（検査で通す角棒）
EDGE_GAP = 0.6         # 翼の基板の外形と、部品の外の縁（スイッチの胴・ソケット・口）の隙
SOCKET_EDGE = 1.4      # クリックのスイッチの箱の外の隙（ソケットの外の端子から縁沿いに GND の太い線（0.4）が通れる幅）
WALL_CLEAR = 1.0       # 翼の基板と体の内側の壁の外面の隙
# MX のスイッチの胴（14）と裏のソケット（KiCad の足跡 x −8.36〜7.12・y −6.9〜−0.8 を、体の局所 y 0.8〜6.9 へ）を包む
MX_BOX = (-8.6, -7.6, 7.4, 7.6)


def share(project):
    """gen_case と同じ spec を見る（別々に load すると、片方を書き換えた検査がもう片方に効かない）。"""
    global P, S
    P, S = project, project.spec
    hand.share(project)


# ---------------------------------------------------------------------------
# 置き方
# ---------------------------------------------------------------------------

def turns():
    """{部品: 休めた親指から内側へ回す角（°）}。弧に沿って POD_PITCH おき。"""
    d = math.degrees(S.POD_PITCH / hand.reach())
    return {n: S.POD_TURN0_DEG + i * d for i, n in enumerate(S.POD_ORDER)}


def place(name):
    """(x, y, 回す角°)。回す角は体の座標で反時計回り（KiCad の角度と同じ向き）。局所の −y が付け根を向く。"""
    t = turns()[name]
    x, y = hand.arc("left", t)
    return x, y, -(S.THUMB_YAW + t)


def local(name, lx, ly):
    """部品の局所の (lx, ly) → 体の (x, y)。"""
    x, y, r = place(name)
    a = math.radians(r)
    return x + lx * math.cos(a) - ly * math.sin(a), y + lx * math.sin(a) + ly * math.cos(a)


def rect(name, x0, y0, x1, y1):
    """局所の矩形 → 体の座標の 4 点（反時計回り）。"""
    return [local(name, x, y) for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]


def holes():
    """翼の基板の取付穴（体の座標）。"""
    return [local(n, x, y) for n, x, y in S.POD_HOLES]


# ---- ホイール（局所の x が軸。+x に EC10E、−x に押し棒と中クリックのタクト）----

def wheel_axis_z():
    """ホイールの軸の高さ（プレートの上面から）= 基板の上面 + EC10E の取付面から軸の中心。"""
    return PCB_TOP + S.EC10E_H


def wheel_r():
    """ホイールの半径。頂をキーキャップの上面に揃える。"""
    return S.KEYCAP_Z[1] - wheel_axis_z()


def enc_face():
    """EC10E の、軸を差す面の局所の x。"""
    return S.WHEEL_W / 2 + S.WHEEL_GAP


def enc_pins():
    """EC10E の足（{名前: 局所}）と脚の穴（2 つ）。図の正面図（軸を差す面を見る）で左から A・B・C、C が共通。
    面を見る人は −x の側から +x を見るので、その左が +y。"""
    px = enc_face() + S.EC10E_PIN_FROM_FACE
    p = S.EC10E_PIN_P
    lug_x = px + S.EC10E_LUG[1]
    return ({"A": (px, p), "B": (px, 0.0), "C": (px, -p)},
            [(lug_x, -S.EC10E_LUG[0] / 2), (lug_x, S.EC10E_LUG[0] / 2)])


def mid_sw():
    """中クリックのタクトの中心（ホイールの局所）。押し棒（幅 5.1）が軸の丸い端を受け、真下のタクトを押す。"""
    return -(enc_face() + 2.55), 0.0


def wheel_cut():
    """翼の基板の、ホイールが落ち込む切り欠き（局所の矩形 x0, y0, x1, y1）。ホイールの下端は基板の上面より下へ来る。"""
    r, zc = wheel_r(), wheel_axis_z()
    h = math.sqrt(max(r * r - (zc - PCB_TOP) ** 2, 0.0))
    return -(S.WHEEL_W / 2 + 0.5), -(h + 0.5), S.WHEEL_W / 2 + 0.5, h + 0.5


# ---- 口と基板の外形 ----

def conn():
    """J_POD の中心（体の座標）。口は体の −x（内側の壁）へ向く。"""
    return local(*S.POD_CONN_AT)


def mouth_x():
    """口（差し込む面）の x。"""
    return conn()[0] - J_MOUTH


def body_x1():
    """左の体の内側の壁の外面の x。"""
    return _plate_half()[0] + S.CASE_GAP + S.CASE_WALL


def outline():
    """翼の基板の外形（体の座標・反時計回りの凸多角形）。部品の外の縁と取付穴の周りを包む凸包を、体の内側の壁の
    外面から WALL_CLEAR 外（x ≥）で切る。"""
    pts = []
    g = EDGE_GAP
    for n in ("left_click", "right_click"):
        x0, y0, x1, y1 = MX_BOX
        e = SOCKET_EDGE
        pts += rect(n, x0 - e, y0 - g, x1 + e, y1 + e)
    wx0 = mid_sw()[0] - 2.8 - g
    wx1 = enc_face() + S.EC10E_BODY[1] + g
    wy = max(S.EC10E_BODY[0] / 2, S.EC10E_LUG[0] / 2 + 1.2) + g
    pts += rect("wheel", wx0, -wy, wx1, wy)
    for x, y in holes():
        pts += [(x + math.cos(k * math.pi / 4) * 3.2, y + math.sin(k * math.pi / 4) * 3.2) for k in range(8)]
    cx, cy = conn()
    w = S.SH_HEADER[0] / 2 + 1.4
    pts += [(cx - J_MOUTH - 0.4, cy - w), (cx + 3.5, cy - w), (cx + 3.5, cy + w), (cx - J_MOUTH - 0.4, cy + w)]
    return _clip_x(_hull(pts), body_x1() + WALL_CLEAR)


def _hull(pts):
    pts = sorted(set((round(x, 4), round(y, 4)) for x, y in pts))

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lo, hi = [], []
    for p in pts:
        while len(lo) >= 2 and cross(lo[-2], lo[-1], p) <= 0:
            lo.pop()
        lo.append(p)
    for p in reversed(pts):
        while len(hi) >= 2 and cross(hi[-2], hi[-1], p) <= 0:
            hi.pop()
        hi.append(p)
    return lo[:-1] + hi[:-1]


def _clip_x(poly, x0):
    """凸多角形の x ≥ x0 の側（Sutherland–Hodgman の 1 辺）。"""
    out = []
    n = len(poly)
    for i in range(n):
        a, b = poly[i], poly[(i + 1) % n]
        ia, ib = a[0] >= x0, b[0] >= x0
        if ia:
            out.append(a)
        if ia != ib:
            t = (x0 - a[0]) / (b[0] - a[0])
            out.append((x0, a[1] + (b[1] - a[1]) * t))
    return out


def inside(poly, x, y):
    """凸多角形（反時計回り）の中か。"""
    n = len(poly)
    for i in range(n):
        (ax, ay), (bx, by) = poly[i], poly[(i + 1) % n]
        if (bx - ax) * (y - ay) - (by - ay) * (x - ax) < 0:
            return False
    return True


def offset(poly, d):
    """凸多角形（反時計回り）を d だけ外へ広げた多角形（辺を平行に動かし、隣の辺どうしの交点を角にする）。"""
    n = len(poly)
    lines = []
    for i in range(n):
        (ax, ay), (bx, by) = poly[i], poly[(i + 1) % n]
        L = math.hypot(bx - ax, by - ay)
        nx, ny = (by - ay) / L, -(bx - ax) / L          # 外向きの法線（反時計回りの右）
        lines.append(((ax + nx * d, ay + ny * d), (bx - ax, by - ay)))
    out = []
    for i in range(n):
        (p, u), (q, v) = lines[i - 1], lines[i]
        den = u[0] * v[1] - u[1] * v[0]
        if abs(den) < 1e-12:
            out.append(q)
            continue
        t = ((q[0] - p[0]) * v[1] - (q[1] - p[1]) * v[0]) / den
        out.append((p[0] + u[0] * t, p[1] + u[1] * t))
    return out


# ---- 線の道 ----

def route_points():
    """線の芯の通り道（体の座標・折れ点）。翼の口の差し込む側の後ろ → 翼の床まで下りる → 体の内側の壁の外面ぎわ
    → 壁沿いに奥へ、壁の穴（POD_WALL_HOLE_Y）まで → 穴を抜けて体の内側の壁ぎわの溝 → 本体基板の奥の縁と奥の棚の
    間の隙（幅 3.35）へ折れる → FFC の手前で上がり、FFC とプラグの上（子基板の裏の高さ）を越える → 子基板の口の
    プラグの前の、線を曲げる所（gen_case.plug_boxes の 2 つめ）へ下りて入る。

    コブの床の上は FFC（子基板の J_MAIN から本体基板へ）が塞いでいて、J_ACC は FFC の向こう（内側）にある。
    だから床を這わずに、FFC の上を越える（2026-12-14。床を這わせた道は FFC とプラグに 30・16mm³ 食い込んでいた）。"""
    import gen_case as g
    xa, wi = channel_x()
    cx = (xa + wi) / 2
    cw, ct = CABLE
    zf = FLOOR_TOP + ct / 2
    back = _plate_half()[1] + S.CASE_GAP - S.LEDGE_W      # 奥の棚の内面
    pcb_back = _plate_half()[1] - S.PCB_INSET_Y            # 本体基板の奥の縁（基板と裏の部品はここまで）
    yo = (pcb_back + back) / 2                             # 隙の真ん中
    d = g.spine_layout("left")["db"]
    zo = d[2] + ct / 2 + 0.05                              # 子基板の裏の高さ（プラグの上・FFC の上）に線の下面
    jx = S.MAIN_JDB_KICAD["left"][0] - 150.0
    mx = g.db_jmain_x("left")
    x_up = max(jx, mx) + 3.25 + cw / 2 + 0.3                # FFC（幅 6.5）の外側で上がる
    a = g.plug_boxes("left")[1]                            # プラグの前の、線を曲げる所
    dbx, _ = db_end()
    _, cy = conn()
    xw = body_x1() + WALL_CLEAR + cw / 2                   # 翼の中の、体の壁の外面ぎわ
    x_back = mouth_x() - S.POD_PLUG_ROOM
    yh = S.POD_WALL_HOLE_Y
    return [(x_back, cy, PCB_BOTTOM - S.SH_HEADER[2] / 2), (x_back, cy, zf), (xw, cy, zf), (xw, yh, zf),
            (cx, yh, zf), (cx, yo, zf), (x_up, yo, zf), (x_up, yo, zo), (dbx, yo, zo),
            (dbx, a[1], (a[2] + a[5]) / 2)]


def route_length():
    p = route_points()
    return sum(((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2) ** 0.5 for a, b in zip(p, p[1:]))


def _plate_half():
    """左のプレートの (幅 / 2, 奥行 / 2)（foundry.plate.plate_size と同じ式。build123d を読まないために写す）。"""
    from foundry.layout import centered
    _, (kw, kh) = centered(P.pieces()["left"])
    return (kw + S.PLATE_MARGIN_X * 2) / 2, (kh + S.PLATE_MARGIN_Y * 2) / 2


def channel_x():
    """体の内側の壁ぎわの溝の (内側の縁, 壁の内面)。"""
    wi = _plate_half()[0] + S.CASE_GAP
    return wi - S.POD_CHANNEL_W, wi


def db_end():
    """左の子基板の口 J_ACC の口の真ん中（体の座標・口の面の y）。**子基板のファイルから**（gen_case.db_board・
    db_to_body）。"""
    import gen_case as g      # gen_case が先にこのモジュールを読むので、呼ばれる時には読み終わっている
    ax, _ = g.db_to_body("left", *g.db_board()["parts"]["J_ACC"])
    return ax, g.spine_layout("left")["db"][1]


# ---------------------------------------------------------------------------
# 形（build123d）
# ---------------------------------------------------------------------------

def _box(x0, y0, z0, x1, y1, z1):
    from build123d import Box, Pos
    return Pos((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2) * Box(abs(x1 - x0), abs(y1 - y0), abs(z1 - z0))


def at(name, shape):
    """部品の局所の形を体の座標へ（中心へ動かし、回す）。"""
    from build123d import Pos, Rot
    x, y, r = place(name)
    return Pos(x, y, 0) * Rot(0, 0, r) * shape


def prism(poly, z0, z1):
    """体の座標の多角形を z0〜z1 に押し出す。"""
    from build123d import Plane, Polygon, Pos, extrude
    return Pos(0, 0, z0) * extrude(Plane.XY * Polygon(*poly, align=None), amount=z1 - z0)


def encoder():
    """EC10E の本体（取付面から上端まで）と、取付面の下へ出る足と脚（3.5）。"""
    w, t, top = S.EC10E_BODY
    f = enc_face()
    zc = wheel_axis_z()
    body = _box(f, -w / 2, PCB_TOP + 0.01, f + t, w / 2, zc + top)
    lug_x = enc_pins()[1][0][0]
    body = body + _box(f, -S.EC10E_LUG[0] / 2 - 0.9, PCB_TOP - 3.5, max(f + t, lug_x + 1.0),
                       S.EC10E_LUG[0] / 2 + 0.9, PCB_BOTTOM - 0.01)
    return at("wheel", body)


def wheel(body=True):
    """ホイール（円柱・軸は局所の x）と、EC10E の中空軸へ差す六角の側（φ2.58 の丸で見込む）。反対の面（押し棒の側）は
    押し棒の軸 φ2.0 を受ける穴 φ2.2・深さ PEG_IN ＋ 0.5。軸が片側だけなので、穴の面を下にして寝かせて刷れる
    （両側に軸があった頃は、軸の先 5mm² で立っていた・2026-12-15 の inspect_mesh）。"""
    from build123d import Cylinder, Pos, Rot
    r, zc = wheel_r(), wheel_axis_z()
    f = enc_face()
    w2 = S.WHEEL_W / 2
    out = Pos(0, 0, zc) * Rot(0, 90, 0) * Cylinder(r, S.WHEEL_W)
    hex_end = f + 3.0
    out = out + Pos((w2 + hex_end) / 2, 0, zc) * Rot(0, 90, 0) * Cylinder(1.29, hex_end - w2)
    d = PEG_IN + 0.5
    out = out - Pos(-w2 + d / 2 - 0.01, 0, zc) * Rot(0, 90, 0) * Cylinder(1.1, d + 0.02)
    return at("wheel", out) if body else out


PEG_IN = 2.5     # 押し棒の軸がホイールの穴へ入る深さ（ホイールを押して軸が傾いても抜けない長さ）


def plunger(body=True):
    """中クリックの押し棒（別に刷る小さな部品）: タクトの上面から軸の上 2.5 まで。ホイールの側の面から軸 φ2.0 が
    ホイールの穴へ PEG_IN 入る（ホイールはこの軸のまわりに回る）。軸を上にして、反対の面を下にして刷る。"""
    from build123d import Cylinder, Pos, Rot
    sx, _ = mid_sw()
    zc = wheel_axis_z()
    b = _box(sx - 2.55, -2.55, PCB_TOP + S.MID_SW_H, sx + 2.55, 2.55, zc + 2.5)
    x0, x1 = sx + 2.55 - 0.01, -S.WHEEL_W / 2 + PEG_IN
    b = b + Pos((x0 + x1) / 2, 0, zc) * Rot(0, 90, 0) * Cylinder(1.0, x1 - x0)
    return at("wheel", b) if body else b


def mid_switch():
    """中クリックのタクト（5.1 角・高さ MID_SW_H）。"""
    sx, _ = mid_sw()
    return at("wheel", _box(sx - 2.55, -2.55, PCB_TOP + 0.01, sx + 2.55, 2.55, PCB_TOP + S.MID_SW_H))


def header():
    """J_POD の箱（裏・口を −x へ。幅 SH_HEADER[0]・奥行 4.25・高さ 2.9。固定の金具の分 0.4 ずつ広く見込む）。"""
    w, dp, h = S.SH_HEADER
    m = mouth_x()
    _, cy = conn()
    return _box(m, cy - w / 2 - 0.4, PCB_BOTTOM - h, m + dp, cy + w / 2 + 0.4, PCB_BOTTOM - 0.01)


def plug():
    """差し込む側と線の根元が占める所（口の前 POD_PLUG_ROOM・幅 SH_PLUG[0]・厚み SH_PLUG[2]）。"""
    w, _l, t = S.SH_PLUG
    h = S.SH_HEADER[2]
    zc = PCB_BOTTOM - h / 2
    m = mouth_x()
    _, cy = conn()
    return _box(m - S.POD_PLUG_ROOM, cy - w / 2, zc - t / 2, m - 0.01, cy + w / 2, zc + t / 2)


def cable(p=None):
    """線の束（CABLE の角棒）を折れ点（既定は route_points）ごとに箱でつないだもの（検査で通す）。最初の区間（差し込む
    側のすぐ後ろ）は plug() が、高さの変わる所は線が撓んで越えるので、箱にしない。p を渡すときは最初の区間を除いて渡す。"""
    if p is None:
        p = route_points()[1:]
    cw, ct = CABLE
    out = None
    for a, b in zip(p, p[1:]):
        if a[2] != b[2]:
            continue
        seg = _box(min(a[0], b[0]) - cw / 2, min(a[1], b[1]) - cw / 2, a[2] - ct / 2,
                   max(a[0], b[0]) + cw / 2, max(a[1], b[1]) + cw / 2, a[2] + ct / 2)
        out = seg if out is None else out + seg
    return out
