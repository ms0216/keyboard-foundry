"""hhkb_tented のケース: 1 つの塊の体（殻）・プレート（柱とネジ穴を足す）・体の中のトレイ・底板。

    .venv/bin/python3 projects/hhkb_tented/tools/gen_case.py [傾き ...]   # STL と数字（既定は SHELL_DEGS 全部）
    .venv/bin/python3 projects/hhkb_tented/tools/gen_case.py --no-stl     # 数字だけ

決定記録: docs/decisions/2026-12-15-monolith.md。寸法は spec.py の「ケース」「1 つの塊の体」の節。

座標:
  - 体の座標: x 右・y 奥・z はプレートの法線で上。原点はプレート上面のキー領域の中心。傾きによらない
    （プレート・本体基板・トレイ・子基板・電池はこの座標で置く）
  - 机の座標: 机が z 0。体の座標を、外側の上の縁（キーの面の外側の縁）が高さ h_low（中の物が当たらない最低）に来るように、内側を deg 上げる
    （to_desk）。殻と底板は傾きごとに形が違うので机の座標で作る
体の外形: キーの面・奥・左右の壁に、手前の 1 枚の斜面（hand.corner・スペースの段の手前の縁から下へ）と、その下の手前の壁を足した
凸の塊（hull_points）。殻は外形の面をどれも壁の厚みだけ内へ寄せてくり抜き、底は底板（BASE_T）で閉じる。玉は斜面の窓から出る
（決定記録 2026-12-23-thumb-front）。

組み方（上から）: キーキャップ → スイッチ → プレート（1.5）→ 柱 → 本体基板（下からネジで柱へ。トレイを吊る所は
ネジの代わりに雄雌のスペーサー）→ トレイ（電池の箱・子基板）。プレートは殻の棚に載り、前後の縁の M2 で殻のボスへ。
玉のカップは殻の中から斜面の窓へ差し、耳 3 つで殻のインサートへ。底板は殻の底のボスへ M2 で。電池は底板の電池のふたから替える（#42）。

build123d の落とし穴（HHKB の gen_case.py の冒頭）: 形どうしをちょうど接する位置に置かない（非多様体）。
ここでは代数の書き方（a + b・a − b）だけを使い、ビルダーの文脈に入らない。
"""

import argparse
import json
import math
import re
import sys
from pathlib import Path

import numpy as np
from build123d import (Box, Cone, Cylinder, Face, Location, Plane, Pos, Rectangle, RectangleRounded, Rot, Shell, Solid, Vector, Wire,
                       export_stl, extrude)
from scipy.spatial import ConvexHull, HalfspaceIntersection

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from foundry.board_dump import AT, REF, _balanced   # noqa: E402
from foundry.layout import centered   # noqa: E402
from foundry.boardhash import _blocks       # noqa: E402
from foundry.mech import switch_of           # noqa: E402
from foundry.paths import BUILD              # noqa: E402
from foundry.plate import build_plate, plate_size   # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gen_trackball as tb                   # noqa: E402
import hand                                  # noqa: E402
import pod_geom as pg                        # noqa: E402

P = tb.PROJ          # 玉の受けと同じ spec を読む（別々に load すると、片方を書き換えた検査がもう片方に効かない）
S = P.spec
pg.share(P)
OUT = BUILD / "hhkb_tented" / "case"
SW = switch_of(S)
EPS = 0.01


def inner_sign(half):
    """内側（相手の半分の側）が +x なら 1。左の内側は右。"""
    return 1.0 if half == "left" else -1.0


# ---------------------------------------------------------------------------
# 高さ（spec から導く・体の座標）
# ---------------------------------------------------------------------------
PCB_TOP = -S.PLATE_TO_PCB_TOP
PCB_BOTTOM = PCB_TOP - S.PCB_T
SOCKET_BOTTOM = PCB_BOTTOM - S.SOCKET_DROP
CEIL = SOCKET_BOTTOM - S.FLOOR_CLEAR       # 本体基板の下の物の上限（ソケットの下端から FLOOR_CLEAR）
PLATE_BOTTOM = -SW.plate_t


def plate_dims(half):
    keys = P.pieces()[half]
    return plate_size(S, keys)


def box(x0, y0, z0, x1, y1, z1):
    return Pos((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2) * Box(x1 - x0, y1 - y0, z1 - z0)


def cyl(x, y, z0, z1, d):
    return Pos(x, y, (z0 + z1) / 2) * Cylinder(d / 2, z1 - z0)


# ---------------------------------------------------------------------------
# プレート: foundry のプレート ＋ 本体基板を締める柱 ＋ 体へ留めるネジ穴
# ---------------------------------------------------------------------------

def case_screws(half):
    """プレートを体へ留める M2 の位置（手前の縁と奥の縁）。"""
    return ([(x, -S.CASE_SCREW_Y) for x in S.CASE_SCREW_X[half]]
            + [(x, S.CASE_SCREW_Y) for x in S.CASE_SCREW_X_BACK[half]])


def plate_boss_box(x, y, wy):
    """プレートを留めるボス（体の座標の箱）: 内端は基板の縁の手前（ねじから CASE_BOSS_D / 2）、反対は壁の中の y = wy まで。
    幅は CASE_BOSS_W。円い柱だと内側の半分が肉 1.0 の薄い弧で単独に立つ（open-gaps #51）。"""
    yi = y - math.copysign(S.CASE_BOSS_D / 2, y)
    w = S.CASE_BOSS_W / 2
    return x - w, min(yi, wy), SOCKET_BOTTOM, x + w, max(yi, wy), PLATE_BOTTOM


def plate_part(half):
    keys = P.pieces()[half]
    part, (w, h), _ = build_plate(S, keys, half)
    # foundry のプレートは厚み方向 0..plate_t。上面を z=0 へ
    part = Pos(0, 0, -SW.plate_t) * part
    for x, y in S.MOUNTS[half]:
        post = cyl(x, y, PCB_TOP + EPS, PLATE_BOTTOM + 0.5, S.PCB_POST_D)
        part = part + post - cyl(x, y, PCB_TOP - 1, PLATE_BOTTOM - 0.3, S.PCB_POST_PILOT_D)
    for x, y in case_screws(half):
        part = part - cyl(x, y, -5, 1, S.M2_CLEAR_D)
    c = S.PLATE_TOP_CHAMFER              # 上面の外の縁を 45° で落とす（象の足・open-gaps #56）
    w, h = plate_dims(half)
    keep = Pos(0, 0, -c) * extrude(RectangleRounded(w, h, S.CORNER_R), c, taper=45)
    return part - (box(-w, -h, -c, w, h, 1.0) - keep)


# ---------------------------------------------------------------------------
# 子基板（左右共通・発注する板のファイルから読む）
# ---------------------------------------------------------------------------

DB_FILE = P.root / "pcb" / "db.kicad_pcb"     # 左右共通の子基板（gen_db.py が作る・発注する板そのもの）


def db_board(path=None):
    """子基板のファイルから読んだ事実（KiCad の座標・mm・y 下向き）。**寸法をここにも spec にも写さない。**
    outline (x0, y0, x1, y1)・parts {参照名: (x, y)}・holes [(x, y)]・antenna (x0, y0, x1, y1)。"""
    text = Path(path or DB_FILE).read_text()
    xs, ys = [], []
    for m in re.finditer(r"\(gr_(?:line|rect)\b", text):
        blk = _balanced(text, m.start())
        if '"Edge.Cuts"' in blk:
            for x, y in re.findall(r"\((?:start|end) ([-\d.]+) ([-\d.]+)\)", blk):
                xs.append(float(x))
                ys.append(float(y))
    parts = {}
    for _name, blk in _blocks(text):
        a = AT.search(blk)
        parts[REF.search(blk).group(1)] = (float(a.group(1)), float(a.group(2)))
    i = text.index('(name "ANTENNA_KEEPOUT")')
    poly = _balanced(text, text.index("(polygon", i))
    pts = [(float(x), float(y)) for x, y in re.findall(r"\(xy ([-\d.]+) ([-\d.]+)\)", poly)]
    return dict(outline=(min(xs), min(ys), max(xs), max(ys)), parts=parts,
                holes=sorted(v for k, v in parts.items() if re.fullmatch(r"H\d+", k)),
                antenna=(min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts)))


def db_size():
    x0, y0, x1, y1 = db_board()["outline"]
    return x1 - x0, y1 - y0


def jdb_xy(half):
    """本体基板の J_DB の (x, y)（体の座標。キー領域の中心 KiCad (150, 100) が原点・y は上下が逆）。"""
    x, y = S.MAIN_JDB_KICAD[half]
    return x - 150.0, -(y - 100.0)


def db_jmain_x(half):
    """子基板の J_MAIN の x（体の座標）。本体基板の J_DB の x にそろえる。内側の壁（DB_FROM_INNER_WALL）に
    当たるなら、当たらない所まで寄せる（ずれは FFC が撓んで吸う。検査が FFC_SLACK 以内を見る）。"""
    B = db_board()
    x0, _, x1, _ = B["outline"]
    jm = B["parts"]["J_MAIN"][0]
    wall_in = plate_dims(half)[0] / 2 + S.CASE_GAP
    lo = -wall_in + S.DB_FROM_INNER_WALL + (jm - x0)
    hi = wall_in - S.DB_FROM_INNER_WALL - (x1 - jm)
    return min(max(jdb_xy(half)[0], lo), hi)


def ffc_x(half):
    """子基板の FFC の口（J_MAIN）の x。"""
    return db_jmain_x(half)


# ---------------------------------------------------------------------------
# 体の中（体の座標・傾きによらない）: 子基板・電池・トレイ
# ---------------------------------------------------------------------------

def clip_rect(poly, x0, y0, x1, y1):
    """凸の多角形を矩形で切る（Sutherland–Hodgman）。"""
    for axis, lim, keep_lo in ((0, x0, False), (0, x1, True), (1, y0, False), (1, y1, True)):
        out = []
        for i, p in enumerate(poly):
            q = poly[i - 1]
            pin = p[axis] <= lim if keep_lo else p[axis] >= lim
            qin = q[axis] <= lim if keep_lo else q[axis] >= lim
            if pin != qin:
                t = (lim - q[axis]) / (p[axis] - q[axis])
                out.append(tuple(q[k] + t * (p[k] - q[k]) for k in (0, 1)))
            if pin:
                out.append(tuple(p))
        poly = out
    return poly


def interior(half):
    """体の中（体の座標）。トレイは本体基板の下面から雄雌のスペーサー（TRAY_STANDOFF_L）で吊った小さな板で、子基板だけを
    載せる。子基板は XIAO の上面が天井（CEIL）に来る高さでトレイのボスに載り、J_DB の真下（FFC は下へ折れるだけ）で、
    XIAO の USB を奥の壁へ。トレイの外形は、子基板（TRAY_MARGIN 外）と、子基板の真ん中にいちばん近い吊るネジ 2 つ
    （MOUNTS のうち子基板の手前の縁から TRAY_REACH より奥で、スペーサーが子基板を貫かないもの・半径 TRAY_MOUNT_R）の凸包を、壁の内面の TRAY_TO_WALL 内で切った形。電池は底板に載る（battery）。
    返り値: db・tray（z0, z1, 多角形）・mounts [(x, y)]"""
    w, h = plate_dims(half)
    hi = h / 2 + S.CASE_GAP
    wi = w / 2 + S.CASE_GAP
    B = db_board()
    dw, dl = db_size()
    tray_top = PCB_BOTTOM - S.TRAY_STANDOFF_L
    dx0 = db_jmain_x(half) - (B["parts"]["J_MAIN"][0] - B["outline"][0])
    dy1 = hi - S.DB_USB_OUT
    db_top = CEIL - S.XIAO_H
    db = (dx0, dy1 - dl, db_top - S.PCB_T, dx0 + dw, dy1, db_top)
    m, r = S.TRAY_MARGIN, S.TRAY_MOUNT_R
    cx, cy = (db[0] + db[3]) / 2, (db[1] + db[4]) / 2
    g = S.TRAY_STANDOFF_D / 2 + S.FLOOR_CLEAR      # スペーサーは子基板を貫けない（子基板の外形からこれだけ離れたねじだけ）
    near = [p for p in S.MOUNTS[half] if p[1] >= db[1] - S.TRAY_REACH
            and not (db[0] - g < p[0] < db[3] + g and db[1] - g < p[1] < db[4] + g)]
    mounts = sorted(near, key=lambda p: math.hypot(p[0] - cx, p[1] - cy))[:2]
    pts = [(x, y) for x in (db[0] - m, db[3] + m) for y in (db[1] - m, db[4] + m)]
    pts += [(x + r * math.cos(k * math.pi / 4), y + r * math.sin(k * math.pi / 4)) for x, y in mounts for k in range(8)]
    hull = ConvexHull(np.array(pts))
    g = S.TRAY_TO_WALL
    poly = clip_rect([tuple(hull.points[i]) for i in hull.vertices], -wi + g, -hi + g, wi - g, hi - g)
    return {"db": db, "tray": (tray_top - S.TRAY_T, tray_top, poly), "mounts": mounts}

def clip_half(poly, a, b, c):
    """凸の多角形を半平面 a x + b y + c <= 0 で切る。"""
    out = []
    for i, p in enumerate(poly):
        q = poly[i - 1]
        fp, fq = a * p[0] + b * p[1] + c, a * q[0] + b * q[1] + c
        if (fp <= 0) != (fq <= 0):
            t = fq / (fq - fp)
            out.append((q[0] + t * (p[0] - q[0]), q[1] + t * (p[1] - q[1])))
        if fp <= 0:
            out.append(tuple(p))
    return out


def tray_outline(half):
    """トレイの外形（体の座標の xy）。interior の多角形を、刷って試すどの傾き（SHELL_DEGS）の殻の内面からも、トレイの
    上下の面の高さで TRAY_TO_WALL 内に入るよう切る（トレイは傾きによらず 1 つ。外側の低い所で殻の底に近づく）。"""
    z0, z1, poly = interior(half)["tray"]
    for deg in S.SHELL_DEGS:
        o = desk_point(half, deg, (0.0, 0.0, 0.0))
        R = np.array([desk_dir(half, deg, e) for e in ((1, 0, 0), (0, 1, 0), (0, 0, 1))])   # 行 = 体の軸の机での向き
        for e in inner_planes(half, deg):
            nb = R @ e[:3]
            for z in (z0, z1):
                poly = clip_half(poly, nb[0], nb[1], nb[2] * z + float(e[:3] @ o) + e[3] + S.TRAY_TO_WALL)
    return poly


def db_to_body(half, kx, ky):
    """子基板の KiCad の座標 → 体の座標（x・y）。部品の面（XIAO）を上に、USB の端（KiCad の y の小さい側）を奥（+y）へ。"""
    B = db_board()
    jm = B["parts"]["J_MAIN"][0]
    d = interior(half)["db"]
    return db_jmain_x(half) + (kx - jm), d[4] - (ky - B["outline"][1])


def db_holes(half):
    """子基板の M2 の穴（体の座標）。発注する板のファイルから読む。"""
    return [db_to_body(half, kx, ky) for kx, ky in db_board()["holes"]]


def db_back_boxes(half):
    """子基板の裏（トレイの側）に出る部品の箱（体の座標・x0, y0, z0, x1, y1, z1）。外形は発注する板の B.CrtYd を読み、
    深さはどれも DB_UNDER_H（いちばん高い物で見込む）。抵抗・ダイオード・FFC の口・J_ACC・線をはんだ付けするパッド。"""
    text = DB_FILE.read_text()
    z1 = interior(half)["db"][2]
    out = {}
    for _name, blk in _blocks(text):
        if '(layer "B.Cu")' not in blk[:200]:
            continue
        a = AT.search(blk)
        x, y = float(a.group(1)), float(a.group(2))
        m = re.search(r"\(at [-\d.]+ [-\d.]+ ?([-\d.]*)\)", blk)
        t = math.radians(float(m.group(1) or 0))
        pts = []
        for f in re.finditer(r"\(fp_(?:line|rect|poly|circle)\b", blk):
            b = _balanced(blk, f.start())
            if '"B.CrtYd"' in b:
                pts += [(float(u), float(v)) for u, v in re.findall(r"\((?:start|end|xy|center) ([-\d.]+) ([-\d.]+)\)", b)]
        if not pts:
            continue
        g = [db_to_body(half, x + u * math.cos(t) - v * math.sin(t), y + u * math.sin(t) + v * math.cos(t)) for u, v in pts]
        xs, ys = [q[0] for q in g], [q[1] for q in g]
        out[REF.search(blk).group(1)] = (min(xs), min(ys), z1 - S.DB_UNDER_H, max(xs), max(ys), z1 - EPS)
    return out


def xiao_x(half):
    """XIAO の中心（USB の口）の x。"""
    return db_to_body(half, *db_board()["parts"]["U_MCU"])[0]


def antenna_rect(half):
    """アンテナの禁止域（チップ＋2.0mm・板のファイルの ANTENNA_KEEPOUT）の体の座標 (x0, y0, x1, y1)。"""
    a = db_board()["antenna"]
    (xa, ya), (xb, yb) = db_to_body(half, a[0], a[1]), db_to_body(half, a[2], a[3])
    return min(xa, xb), min(ya, yb), max(xa, xb), max(ya, yb)


def antenna_to_battery(half, deg):
    """XIAO のアンテナ（禁止域の縁・子基板の上面の高さ）と電池の箱の距離（mm・机の座標）。"""
    a, b = antenna_rect(half), battery(half, deg)
    z = interior(half)["db"][5]
    pts = [desk_point(half, deg, (x, y, z)) for x in np.linspace(a[0], a[2], 5) for y in np.linspace(a[1], a[3], 5)]
    return min(_box_dist(b, p) for p in pts)


def _box_dist(b, p):
    """机の座標の箱 (x0, y0, z0, x1, y1, z1) と点の距離。"""
    d = [max(b[i] - p[i], p[i] - b[i + 3], 0.0) for i in range(3)]
    return math.sqrt(sum(v * v for v in d))


def _desk_frame(half, deg):
    """体の座標 → 机の座標の (原点, 行 = 体の x・y・z 軸の机での向き)。点を numpy でまとめて移すため。"""
    o = desk_point(half, deg, (0.0, 0.0, 0.0))
    return o, np.array([desk_dir(half, deg, e) for e in ((1, 0, 0), (0, 1, 0), (0, 0, 1))])


def battery(half, deg):
    """電池の箱（机の座標の箱 (x0, y0, z0, x1, y1, z1)）。底板の台の上に平らに置き（口を下・窓とふた: battery_door）、
    受け（BATT_CRADLE）で囲う。
    置き場は、殻の内面から 0.5・本体基板の裏のソケットとトレイの下面から FLOOR_CLEAR・アンテナから
    ANTENNA_TO_BATTERY_MIN 離れる所のうち、奥の内側の隅にいちばん近い所（内側は高いので余裕があり、重さが外側の縁から
    遠いほど倒れにくい。手前の内側の角には親指の部品がある）。箱の長い辺は机の x・y のどちらにも向けて試す。
    置けなければ None（h_low はこれが置ける高さまで縁を上げる）。
    以前は本体基板から吊ったトレイに載せていて、109 mm の箱がキーの面と一緒に傾き、外側の端が底板まで下がって
    左 28° の外側の縁の高さを決めていた（12.0 mm）。"""
    eq = inner_planes(half, deg)
    eq = eq[~np.isclose(eq[:, 2], -1.0)]          # 床（底板の上面）には載っている
    o, Rm = _desk_frame(half, deg)
    I = interior(half)
    tz0 = I["tray"][0]
    tpoly = I["tray"][2]
    t = S.BATT_CRADLE[0] + S.BATT_CRADLE_GAP
    fp = np.array(footprint(half, deg))
    s = inner_sign(half)
    x_in = fp[:, 0].max() if s > 0 else fp[:, 0].min()
    y_back = fp[:, 1].max()
    L, W, H = S.BATT_BOX
    z0, z1 = S.BATT_PLAT_T, S.BATT_PLAT_T + H      # 底板の台（ふたの沈みの上）に口を下にして載る
    ant = antenna_rect(half)
    dbz = I["db"][5]
    ant_pts = np.array([desk_point(half, deg, (x, y, dbz)) for x in np.linspace(ant[0], ant[2], 5)
                        for y in np.linspace(ant[1], ant[3], 5)])

    def ok(b):
        # 受けの外形まで殻の内面の内（0.5）
        cs = np.array([(x, y, z) for x in (b[0] - t, b[3] + t) for y in (b[1] - t, b[4] + t) for z in (z0, z1)])
        if (-(cs @ eq[:, :3].T + eq[:, 3])).min() < 0.5:
            return False
        # 上面を 2 mm 目で: 体の座標に戻して、ソケットの下端・トレイの下面から FLOOR_CLEAR 下か
        xs, ys = np.arange(b[0], b[3] + 1e-9, 2.0), np.arange(b[1], b[4] + 1e-9, 2.0)
        top = np.array([(x, y, z1) for x in np.append(xs, b[3]) for y in np.append(ys, b[4])])
        body = (top - o) @ Rm.T @ np.linalg.inv(Rm @ Rm.T)
        if (body[:, 2] > SOCKET_BOTTOM - S.FLOOR_CLEAR).any():
            return False
        from matplotlib.path import Path as _P
        under = _P(np.array(tpoly)).contains_points(body[:, :2], radius=-2 * S.FLOOR_CLEAR)
        if (body[under, 2] > tz0 - S.FLOOR_CLEAR).any():
            return False
        # 底板のねじの台と殻のボス（BASE_PAD の径）から受けの外へ
        for sx, sy in screws:
            if _box_dist((b[0] - t, b[1] - t, 0, b[3] + t, b[4] + t, 1), (sx, sy, 0)) < S.BASE_PAD[0] / 2 + 0.5:
                return False
        return min(_box_dist(b, p) for p in ant_pts) >= S.ANTENNA_TO_BATTERY_MIN

    screws = base_screws(half, deg)
    best = None
    for dx, dy in ((L, W), (W, L)):
        for i in range(0, 120):
            for j in range(0, 120):
                bx = x_in - s * (t + 0.5 + i * 2.0)
                by = y_back - (t + 0.5 + j * 2.0)
                b = (min(bx, bx - s * dx), by - dy, z0, max(bx, bx - s * dx), by, z1)
                if b[1] < fp[:, 1].min() or not (fp[:, 0].min() <= b[0] and b[3] <= fp[:, 0].max()):
                    continue
                cost = i * i + j * j
                if best is not None and cost >= best[0]:
                    continue
                if ok(b):
                    best = (cost, b)
    return None if best is None else tuple(float(v) for v in best[1])

def ffc_path(half):
    """FFC の道（体の座標）。J_DB の口は奥向き・J_MAIN の口は手前向き（どちらも FH12・HHKB の発注した板と子基板の足跡）
    なので S 字: J_DB の口から FFC_DIVE 奥で下へ折れ、子基板の上面の 1.0 上を手前へ、子基板の手前の縁を回って
    （半円）裏の J_MAIN へ。A タイプ（両端の接点が同じ面）は 180° を 2 回曲がると接点の面が元に戻るので合う。
    長さ = 両端の差し込み＋道（角は直角で数える＝長い側）。余り（FFC_L − 長さ）は子基板の手前の縁から前へ U 字に
    畳む（上の段で前へ 余り/2 出て、折り返して下の段で子基板の手前の縁へ戻り、裏の J_MAIN へ下りる。2 枚重ね。3 枚の Z では
    出口が前の端になり戻れない・2026-12-17 の独立の見直し。アンテナのある奥へは出さない）。返す: {"length", "fold_y", "boxes"}（boxes は仮の部品の箱）。"""
    jx, jy = jdb_xy(half)
    d = interior(half)["db"]
    mx, my = db_to_body(half, *db_board()["parts"]["J_MAIN"])
    za, zb, zc = PCB_BOTTOM - S.FH12_H / 2, d[5] + 1.0, d[2] - S.FH12_H / 2
    ya, ym = jy + S.FH12_MOUTH, my - S.FH12_MOUTH
    yd, yu = ya + S.FFC_DIVE, d[1] - 0.5
    r2 = (zb - zc) / 2
    length = 2 * S.FFC_INSERT + S.FFC_DIVE + (za - zb) + (yd - yu) + math.pi * r2 + (ym - yu)
    fy = yu - (S.FFC_L - length) / 2
    w = 3.25                      # 12 芯 0.5 mm ピッチの幅 6.5 の半分
    x0, x1 = min(jx, mx) - w, max(jx, mx) + w
    boxes = [(jx - w, ya, za - 0.5, jx + w, yd + 0.5, za + 0.5),          # 口から出て
             (jx - w, yd - 0.5, zb - 0.5, jx + w, yd + 0.5, za),          # 下へ
             (x0, fy, zb - 0.5, x1, yd + 0.5, zb + 1.3),                  # 手前へ（U 字に畳んだ余りごと）
             (mx - w, yu - r2, zc - 0.5, mx + w, yu, zb + 0.5),           # 子基板の手前の縁を回って
             (mx - w, yu, zc - 0.5, mx + w, ym - 0.6, zc + 0.5)]          # 裏の J_MAIN の口へ（口の外形 0.5 の手前まで）
    return {"length": length, "fold_y": fy, "boxes": boxes}


def ffc_length(half):
    """FFC の道の長さ（mm・ffc_path）。"""
    return ffc_path(half)["length"]


# J_ACC（付属品の口・JST SH 7 ピン横向き・子基板の裏）に挿すプラグとその線が占める所。プラグの幅は口の箱の外形
# （KiCad の足跡の Fab ±4.55。プラグは口の中に入るのでこれより細い）、高さは口の高さ 2.95（JST SH のカタログ）。
# プラグが口から出る長さ ACC_PLUG_OUT の先は線の束（7 本・1.0 ピッチで幅 7）が ACC_CABLE_BEND だけ進んで曲がる
ACC_HALF_W = 4.55
ACC_H = 2.95
CABLE_HALF_W = 3.5


def plug_boxes(half):
    """J_ACC の口の前の、プラグと線が要る所（体の座標）[(x0, y0, z0, x1, y1, z1)]。"""
    ax, _ = db_to_body(half, *db_board()["parts"]["J_ACC"])
    d = interior(half)["db"]
    z0, z1 = d[2] - ACC_H, d[2] - 0.05
    y_plug = d[1] - S.ACC_PLUG_OUT
    return [(ax - ACC_HALF_W, y_plug, z0, ax + ACC_HALF_W, d[1], z1),
            (ax - CABLE_HALF_W, y_plug - S.ACC_CABLE_BEND, z0, ax + CABLE_HALF_W, y_plug + 0.01, z1)]


def plug_part(half):
    a, b = plug_boxes(half)
    return box(*a) + box(*b)


DB_BOSS_D = 5.6     # HHKB の DB_BOSS_D（インサート φ3.2 の周りに 1.2）


def pwr_switch(half):
    """電源スイッチの本体の箱（体の座標・x0, y0, z0, x1, y1, z1）。XIAO の真下でトレイの上面に寝かせ、面（+y）を奥の壁の
    内面から PWR_SW_TO_WALL に置く。つまみは面の真ん中から +y へ出る。"""
    w, d, h = S.PWR_SW
    hi = plate_dims(half)[1] / 2 + S.CASE_GAP
    x, z0 = xiao_x(half), interior(half)["tray"][1]
    y1 = hi - S.PWR_SW_TO_WALL
    return (x - w / 2, y1 - d, z0, x + w / 2, y1, z0 + h)


def pwr_switch_part(half):
    """電源スイッチの仮部品（体の座標）: 本体・つまみ（ストロークの両端を包む）・背面の端子と線の付け根。"""
    b = pwr_switch(half)
    x, z = (b[0] + b[3]) / 2, (b[2] + b[5]) / 2
    k, out, travel = S.PWR_SW_KNOB
    kw = (k + travel) / 2
    tw, tl = S.PWR_SW_TAIL
    return (box(b[0], b[1], b[2] + EPS, b[3], b[4], b[5])
            + box(x - kw, b[4] - EPS, z - k / 2, x + kw, b[4] + out, z + k / 2)
            + box(x - tw / 2, b[1] - tl, b[2] + EPS, x + tw / 2, b[1] + EPS, b[5]))


def pwr_switch_holder(half):
    """トレイの上の電源スイッチの受け（体の座標）。本体を左右と上から PWR_SW_RIB の壁で抱え、背面の左右の端を爪で押さえる。
    前後は抜けていて、スイッチは奥の口から差す（端子は爪の間を抜ける）。付けたあとは奥の壁が抜け止め。"""
    b = pwr_switch(half)
    f, r = S.PWR_SW_FIT, S.PWR_SW_RIB
    z1 = interior(half)["tray"][1]
    hi = plate_dims(half)[1] / 2 + S.CASE_GAP
    y0, y1 = b[1] - f - r, hi - S.TRAY_TO_WALL
    x0, x1, top = b[0] - f, b[3] + f, b[5] + f
    lips = box(x0, y0, z1 - EPS, x0 + S.PWR_SW_LIP, b[1] - f, top) + box(x1 - S.PWR_SW_LIP, y0, z1 - EPS, x1, b[1] - f, top)
    return box(x0 - r, y0, z1 - EPS, x1 + r, y1, top + r) - box(x0, y0 - 1, z1, x1, y1 + 1, top) + lips


def tray_hook(half):
    """トレイの奥の舌とそれを受ける奥の壁のトンネル（体の座標の箱）: {"tongue", "block", "tunnel"}。舌は電源スイッチの受けの
    脇で、子基板のボス（から 0.3）に当たらない側（左は内側・右は外側になる）。舌の先はトレイの縁（奥の壁の内面から
    TRAY_TO_WALL）で、トンネルに TRAY_HOOK の深さ入る。"""
    w, depth = S.TRAY_HOOK
    f, t = S.TRAY_HOOK_FIT, S.TRAY_HOOK_WALL
    z0, z1, _ = interior(half)["tray"]
    hi = plate_dims(half)[1] / 2 + S.CASE_GAP
    b = pwr_switch(half)
    hx0, hx1 = b[0] - S.PWR_SW_FIT - S.PWR_SW_RIB, b[3] + S.PWR_SW_FIT + S.PWR_SW_RIB
    bw = w + 2 * (f + t)
    d = interior(half)["db"]
    tx0, tx1 = d[0] - S.TRAY_MARGIN, d[3] + S.TRAY_MARGIN
    y_open = hi - S.TRAY_TO_WALL - depth
    for a in (hx1 + 0.5, hx0 - 0.5 - bw):
        c = a + bw / 2
        if not tx0 <= c - w / 2 < c + w / 2 <= tx1:
            continue
        if any(abs(x - c) < bw / 2 + DB_BOSS_D / 2 + 0.3 and y + DB_BOSS_D / 2 + 0.3 > y_open for x, y in db_holes(half)):
            continue
        return {"tongue": (c - w / 2, y_open - 0.3, z0, c + w / 2, hi - S.TRAY_TO_WALL, z1),
                "block": (a, y_open, z0 - f - t, a + bw, hi + EPS, z1 + f + t),
                "tunnel": (c - w / 2 - f, y_open - 1, z0 - f, c + w / 2 + f, hi, z1 + f)}
    raise AssertionError((half, "トレイの舌の置き場が無い"))


def tray_hook_block(half):
    """奥の壁のトンネル（体の座標）。キーの面の側（刷るときに下を向く面）は壁へ 45° の斜面で上げる。"""
    from build123d import Polygon, extrude
    k = tray_hook(half)
    x0, y0, z0, x1, y1, z1 = k["block"]
    wedge = Location(Plane(origin=(x0, 0, 0), x_dir=(0, 1, 0), z_dir=(1, 0, 0))) * \
        extrude(Plane.XY * Polygon((y0, z1 - EPS), (y1, z1 - EPS), (y1, z1 + (y1 - y0))), amount=x1 - x0)
    return box(x0, y0, z0, x1, y1, z1) + wedge - box(*k["tunnel"])


def tray_part(half):
    """トレイ（体の座標）。板・子基板のボス（インサートを上から）・吊るネジの穴（下からのざぐり）。
    刷る向きは板を下（ボスが上へ立つ）。"""
    L = interior(half)
    z0, z1, _ = L["tray"]
    tray = Pos(0, 0, z0) * _prism(tray_outline(half), z1 - z0)
    d = L["db"]
    for x, y in db_holes(half):
        tray = tray + cyl(x, y, z1 - EPS, d[2], DB_BOSS_D) \
            - cyl(x, y, d[2] - (S.TB_INSERT_L + S.TB_INSERT_EXTRA), d[2] + 1, S.M2_INSERT_D)
    for x, y in L["mounts"]:
        tray = tray - cyl(x, y, z0 - 1, z1 + 1, S.M2_CLEAR_D) - cyl(x, y, z0 - 1, z0 + S.TRAY_T / 2, S.TB_CBORE_D)
    k = tray_hook(half)
    x0, y0, _, x1, _, _ = k["block"]
    tray = tray - box(x0 - 0.3, y0 - 0.3, z0 - 1, x1 + 0.3, y0 + 20, z1 + 1) + box(*k["tongue"])
    return tray + pwr_switch_holder(half)


# ---------------------------------------------------------------------------
# 角の部品の置き方（体の座標）と線の道
# ---------------------------------------------------------------------------

def pod_location(deg):
    """左の角の部品の面の座標（pod_geom）→ 体の座標の Location。原点は斜面の上の点（hand.corner の q）、z は斜面の法線。
    面の +y（口の側）は斜面の下、+x は体の外側（左）。"""
    q, n, _ = hand.corner("left", deg)
    return Location(Plane(origin=q, x_dir=(-1.0, 0.0, 0.0), z_dir=n))


def cable_route(half, deg):
    """角の部品から子基板の口 J_ACC のプラグの前（線を曲げる所）までの線の芯の折れ点（体の座標）。
    左: 角の基板の口に挿した差し込む側の後ろ → 基板の裏へ POD_CABLE_DIVE → プラグの前へまっすぐ。
    右: 組んだカップのいちばん下 → 玉の軸の逆へ CABLE_EXIT → プラグの前へまっすぐ（右のトレイは子基板より後ろにしか無い）。
    右はカップの中（センサー基板の J1 から出口まで）を TB_CABLE_IN_CUP で足す（cable_length）。"""
    a = plug_boxes(half)[1]
    end = ((a[0] + a[3]) / 2, (a[1] + a[4]) / 2, (a[2] + a[5]) / 2)
    if half == "left":
        cx, _ = pg.conn()
        s0 = tuple(float(v) for v in (pod_location(deg) * Pos(cx, pg.mouth_y() + S.POD_PLUG_ROOM, pg.plug_z())).position)
        n = hand.corner("left", deg)[1]
        s1 = tuple(a - S.POD_CABLE_DIVE * b for a, b in zip(s0, n))     # 角の基板の裏をくぐる深さまで（基板に当たらない）
        return [s0, s1, end]
    p = tb.P(deg=deg)
    n = np.array(p.axis)
    s0 = np.array(tuple((tb.body_location(p) * Pos(0, 0, tb.lowest_z(p) - S.CABLE_D / 2 - 0.5)).position))
    s1 = s0 - n * S.CABLE_EXIT + np.array((0.0, 0.0, S.CABLE_LIFT))
    return [tuple(map(float, s0)), tuple(map(float, s1)), end]


def cable_length(half, deg):
    """線に要る長さ（mm）: 道の長さ（右はカップの中の分を足す）。"""
    pts = cable_route(half, deg)
    return sum(math.dist(a, b) for a, b in zip(pts, pts[1:])) + (S.TB_CABLE_IN_CUP if half == "right" else 0.0)


def cable_part(half, deg):
    """線の束（径 CABLE_D の筒を折れ点ごとに。最後の区間はプラグの前に入るので、子基板の口の手前で止める）。体の座標。"""
    pts = [np.array(p) for p in cable_route(half, deg)]
    out = None
    for i, (a, b) in enumerate(zip(pts, pts[1:])):
        if i == len(pts) - 2:
            b = b + (a - b) / np.linalg.norm(a - b) * (S.CABLE_D / 2 + 0.5)
        v = b - a
        L = float(np.linalg.norm(v))
        seg = Location(Plane(origin=tuple((a + b) / 2), z_dir=tuple(v / L))) * Cylinder(S.CABLE_D / 2, L)
        out = seg if out is None else out + seg
    return out


def _prism(poly, height):
    """xy の凸の多角形を z 0..height に押し出す。"""
    from build123d import Plane, Polygon, extrude
    return extrude(Plane.XY * Polygon(*poly, align=None), amount=height, dir=(0, 0, 1))


# ---------------------------------------------------------------------------
# 殻（机の座標・傾きごと）
# ---------------------------------------------------------------------------

def rim(half):
    """体の上の縁（キーの面の外形＝プレート＋隙＋壁）(x0, y0, x1, y1)（体の座標）。"""
    w, h = plate_dims(half)
    o = S.CASE_GAP + S.CASE_WALL
    return -w / 2 - o, -h / 2 - o, w / 2 + o, h / 2 + o


_trial_h = None   # h_low の探索中だけ、試す高さを入れる
_h_cache = {}


def h_low(half, deg):
    """外側の上の縁の机からの高さ（mm）。中の物がどれも当たらない最低の高さを H_LOW_STEP 刻みで切り上げた値。
    低いほど手が机から上がらない（手首を反らさない）ので、写した数字ではなく傾きと中の物から決める。"""
    if _trial_h is not None:
        return _trial_h
    key = (half, float(deg))
    if key not in _h_cache:
        lo, hi = 0.0, 60.0
        assert fits_at(half, deg, hi), (half, deg)
        while hi - lo > 0.05:
            mid = (lo + hi) / 2
            lo, hi = (lo, mid) if fits_at(half, deg, mid) else (mid, hi)
        _h_cache[key] = math.ceil(hi / S.H_LOW_STEP) * S.H_LOW_STEP
    return _h_cache[key]


def fits_at(half, deg, h):
    """外側の縁を高さ h に置いたとき、子基板とトレイが test_the_inside_fits_in_the_shell と同じ余裕で殻の内に入り、手前の壁が残り（front_foot）、
    本体基板の裏のソケットの下端が底板の上面から FLOOR_CLEAR 離れ、電池の箱が置けるか。"""
    global _trial_h
    _trial_h = h
    try:
        if front_foot(half, deg)[2] <= S.BASE_T:
            return False
        m = interior_margin(half, deg)
        return (m["db"] >= 0.5 and m["tray"] >= S.TRAY_TO_WALL and socket_floor(half, deg) >= S.FLOOR_CLEAR
                and battery(half, deg) is not None)
    finally:
        _trial_h = None


BACK_PARTS = P.root / "reference" / "hhkb_back_parts.json"   # 発注した本体基板の裏の部品（B.CrtYd の外接箱）


def back_boxes(half):
    """本体基板の裏に出る物の、上から見た箱 [(x0, y0, x1, y1)]（体の座標）: ソケット（スイッチの位置ごとに SOCKET_ENVELOPE）、
    発注した板の裏の部品（ダイオード・595・コンデンサ・J_DB。どれも高さ 2.0 以下で SOCKET_DROP より低い）、基板を締める
    ねじの頭（MOUNTS・M2 なべ φ3.8）。深さはどれも SOCKET_DROP と見込む（大きい側）。"""
    pos, _ = centered(P.pieces()[half])
    x0, x1, y0, y1 = S.SOCKET_ENVELOPE
    out = [(x + x0, y + y0, x + x1, y + y1) for x, y in pos]
    for p in json.loads(BACK_PARTS.read_text())["boards"][half]:
        a, b, c, d = p["kicad"]
        out.append((a - 150.0, 100.0 - d, c - 150.0, 100.0 - b))
    out += [(x - 1.9, y - 1.9, x + 1.9, y + 1.9) for x, y in S.MOUNTS[half]]
    return out


def socket_floor(half, deg):
    """本体基板の裏に出る物（back_boxes）の下端の、底板の上面からの最小の高さ（mm）。以前は基板の外形いっぱいに
    見込んで、外側の縁を 0.3〜1.4 mm 高くしていた。"""
    o, Rm = _desk_frame(half, deg)
    pts = np.array([(x, y, SOCKET_BOTTOM) for a, b, c, d in back_boxes(half) for x in (a, c) for y in (b, d)])
    return float((o + pts @ Rm)[:, 2].min()) - S.BASE_T


def to_desk(half, deg):
    """体の座標 → 机の座標の Location。外側の上の縁を机の上 h_low に置き、内側を deg 上げる（hand.desk_to_body の逆）。"""
    x0, _, x1, _ = rim(half)
    z = h_low(half, deg)
    if half == "left":
        return Pos(x0, 0, z) * Rot(0, -deg, 0) * Pos(-x0, 0, 0)
    return Pos(x1, 0, z) * Rot(0, deg, 0) * Pos(-x1, 0, 0)


def desk_point(half, deg, p):
    return np.array(tuple((to_desk(half, deg) * Pos(*p)).position))


def desk_dir(half, deg, v):
    return desk_point(half, deg, v) - desk_point(half, deg, (0, 0, 0))


def front(half, deg):
    """手前の斜面 (斜面の上の点, 外向きの法線) と玉の中心（机の座標）。体の座標の値は hand.corner。"""
    q, n, c = hand.corner(half, deg)
    return desk_point(half, deg, q), desk_dir(half, deg, n), desk_point(half, deg, c)


def _sides(half, deg, depth):
    """体の手前の縁の y・外側の上の縁の x・内側の壁（キーの面の下 depth より下）の x（机の座標。高さによらない）。"""
    x0, y0, x1, _ = rim(half)
    xo, xi = (x0, x1) if half == "left" else (x1, x0)
    return y0, xo, _desk_x(half, deg, xi, -depth)


def _desk_x(half, deg, x, z):
    """体の (x, z) の机の x。to_desk の回し方のまま（h_low は外形から決まるので、外形を決める所からは呼べない。x は高さによらない）。"""
    x0, _, x1, _ = rim(half)
    xo, sgn = (x0, 1.0) if half == "left" else (x1, -1.0)
    a = math.radians(deg)
    return xo + (x - xo) * math.cos(a) - sgn * z * math.sin(a)


def _part_gap():
    """外形の面から、中の親指の部品までの下限（壁＋隙）。"""
    return S.CASE_WALL + S.TB_BODY_GAP + 0.5


def _depth_need(half, deg):
    """内側の壁をキーの面に直角に保つ深さ: 中の親指の部品が、その下の机に垂直な壁の内に収まるまで。"""
    x0, _, x1, _ = rim(half)
    xi, sgn = (x1, 1.0) if half == "left" else (x0, -1.0)
    out = max(sgn * _desk_x(half, deg, x, z) for x, _, z in thumb_part_points(half, deg)) + _part_gap()
    return (out - sgn * _desk_x(half, deg, xi, 0.0)) / math.sin(math.radians(deg))


def _front_need(half, deg, depth):
    """中の部品と玉の窓が収まるために、手前の壁が内側の端で手前の縁から出る量（mm）。手前の壁は外側の手前の隅を通る。"""
    y0, xo, xi = _sides(half, deg, depth)
    pts = [(p, _part_gap()) for p in thumb_part_points(half, deg)]
    if half == "right":
        q, _, _ = hand.corner(half, deg)
        e = math.radians(S.FRONT_EL_DEG)
        w = S.TB_BALL_D / 2 + S.TB_BALL_OPENING_GAP + S.FRONT_WINDOW_LIP     # 窓は球が抜ける筒（gen_trackball.body_cutout）
        for t in range(0, 181, 5):       # 手前の壁は斜めなので、いちばん近い縁は真下とは限らない
            u, v = w * math.cos(math.radians(t)), w * math.sin(math.radians(t))
            pts.append(((q[0] + u, q[1] - v * math.sin(e), q[2] - v * math.cos(e)), 0.0))
    return max((y0 - y + m) * (xi - xo) / (_desk_x(half, deg, x, z) - xo) for (x, y, z), m in pts)


_front_cache = {}


def front_out(deg):
    """(内側の壁を直角に保つ深さ, 手前の壁が内側の端で出る量)。左右同じ（一組に見えるように。多く要る方に合わせる）。"""
    key = (float(deg), S.FRONT_EL_DEG, tuple(sorted(S.FRONT_AT.items())), S.TB_BALL_PROTRUDE, tuple(sorted(S.POD_AT.items())), S.POD_HOLES, S.POD_CONN_AT,
           S.TB_FLANGE_AZ_DEG)
    if key not in _front_cache:      # h_low の探索が何度も呼ぶ（傾きと、上の値だけで決まる）
        d = max(_depth_need(h, deg) for h in ("left", "right"))
        _front_cache[key] = d, max(_front_need(h, deg, d) for h in ("left", "right"))
    return _front_cache[key]


def front_foot(half, deg):
    """手前の斜面・内側の壁・手前の壁が会う点（机の座標）。底板の上面より上に無いと、手前の壁が無くなる（fits_at が見る）。"""
    _, y0, _, _ = rim(half)
    depth, reach = front_out(deg)
    q, n, _ = front(half, deg)
    _, _, xi = _sides(half, deg, depth)
    y = y0 - reach
    return np.array((xi, y, float(n @ q - n[0] * xi - n[1] * y) / n[2]))


def hull_points(half, deg):
    """体の外形の凸包の点: 上の縁の 4 隅と、それをキーの面の法線の下向きに下ろした点（外側は机まで・内側は front_out の深さまで）、
    手前の斜面が内側の壁と手前の壁に会う点、それらを机へ真下に下ろした点。内側の壁は中の親指の部品が収まる深さまで
    キーの面に直角で（机まで直角にすると底が 50° で 265〜309 mm に広がった）、その下は机へ真っすぐ。手前の壁は机に垂直で、外側の手前の隅から内側へ front_out だけ斜めに出る（斜面が外側の隅で消え、底の線が 1 本になる）。"""
    x0, y0, x1, y1 = rim(half)
    top = [desk_point(half, deg, (x, y, 0.0)) for x in (x0, x1) for y in (y0, y1)]
    dn = -desk_dir(half, deg, (0.0, 0.0, 1.0))
    depth, _ = front_out(deg)
    inner = (False, False, True, True) if half == "left" else (True, True, False, False)
    deep = [p + dn * min(depth if i else math.inf, p[2] / -dn[2]) for p, i in zip(top, inner)]
    knee = desk_point(half, deg, (x1 if half == "left" else x0, y0 - depth * math.tan(math.radians(S.FRONT_EL_DEG)), -depth))
    foot = front_foot(half, deg)
    pts = top + deep + [knee, foot]
    return np.array(pts + [p * (1, 1, 0) for p in pts])


def thumb_part_points(half, deg):
    """斜面の下に組む親指の部品を包む点（体の座標）。右は組んだカップ（tb.envelope: 耳・シム最大のセンサー基板と下の逃げ）、
    左は角の基板の外形と口の前のプラグの余地を、斜面からソケットの
    下端まで。どちらも線が部品から出て曲がる所（cable_route の初めの 2 点）も。"""
    if half == "right":
        p = tb.P(deg=deg)
        core = [tb._vec_to_body(p, e) for e in tb.envelope(p)]
    else:
        loc = pod_location(deg)
        cx, _ = pg.conn()
        m = pg.mouth_y()
        poly = list(pg.outline()) + [(cx - 6.0, m + S.POD_PLUG_ROOM), (cx + 6.0, m + S.POD_PLUG_ROOM)]
        core = [tuple((loc * Pos(x, y, z)).position) for x, y in poly for z in (0.0, pg.SOCKET_BOTTOM)]
    return [tuple(map(float, c)) for c in core + [tuple(c) for c in cable_route(half, deg)[:2]]]


def planes(half, deg):
    """外形の面（凸包の面の方程式 a·x + d <= 0 を中とする）と、内側の手前の角を縦に落とす面（上から見て 45°・FRONT_CORNER）。"""
    n = np.array((inner_sign(half), -1.0, 0.0)) / math.sqrt(2)
    return np.vstack([ConvexHull(hull_points(half, deg)).equations, [*n, S.FRONT_CORNER - front_foot(half, deg) @ n]])


def _is_desk(eq):
    return np.isclose(eq[:, 2], -1.0) & np.isclose(eq[:, 3], 0.0, atol=1e-6)


def inner_planes(half, deg):
    """殻の内面の組: 机の面は底板の上面（BASE_T）へ、ほかは壁 CASE_WALL だけ内へ。"""
    eq = planes(half, deg).copy()
    eq[:, 3] += np.where(_is_desk(eq), S.BASE_T, S.CASE_WALL)
    return eq


def solid_from_planes(eq, inside):
    """面の組の中（凸）を Solid に。inside は中の 1 点。"""
    hs = HalfspaceIntersection(eq, inside)
    h = ConvexHull(hs.intersections)
    faces = []
    for simplex in h.simplices:
        pts = [Vector(*hs.intersections[i]) for i in simplex]
        faces.append(Face(Wire.make_polygon(pts, close=True)))
    return Solid(Shell(faces))


def inside_point(half, deg):
    x0, y0, x1, y1 = rim(half)
    return desk_point(half, deg, ((x0 + x1) / 2, (y0 + y1) / 2, -20.0))


def outer(half, deg):
    return solid_from_planes(planes(half, deg), inside_point(half, deg))


def _section(eq, zs, inside, shrink=0.0):
    """面の組の中（凸）を高さ zs で切った断面の共通部分を、shrink だけ内へ寄せた xy の凸の多角形（反時計回り）。
    立体どうしの共通部分では、ほとんど重なる 2 つで空が返ることがあった（2026-12-23・左 50° の底板）。"""
    eq2 = np.vstack([np.column_stack([eq[:, 0], eq[:, 1], eq[:, 2] * z + eq[:, 3]]) for z in zs])
    r = np.hypot(eq2[:, 0], eq2[:, 1])
    eq2 = eq2[r > 1e-9] / r[r > 1e-9][:, None]
    eq2[:, 2] += shrink
    pts = np.unique(HalfspaceIntersection(eq2, inside).intersections.round(6), axis=0)
    return [tuple(map(float, pts[i])) for i in ConvexHull(pts).vertices]


def footprint(half, deg):
    """体の机の上の外形（机の座標の xy の凸の多角形・反時計回り）。底板の外形。"""
    return _section(planes(half, deg), (0.0,), inside_point(half, deg)[:2])


def inner_footprint(half, deg, *zs, shrink=0.0):
    """殻の内面の、机からの高さ zs での断面（いくつかなら共通部分。xy の凸の多角形）を shrink だけ内へ寄せた物。"""
    return _section(inner_planes(half, deg), zs, inside_point(half, deg)[:2], shrink)


def base_screws(half, deg):
    """底板を殻へ留める M2 の位置（机の xy）。内面の床の高さの断面の、上から見た 4 つの角（外側の手前・奥、内側の手前・
    奥）から内面に沿って 0.5 mm ずつ両方向へたどり、最初に次を満たす所: ねじの中心が台を切る断面（pad_sections）から
    直角に base_screw_inset()・ボスの上（BASE_BOSS_H と頭）に本体基板の裏のソケットまで FLOOR_CLEAR・ボスがトレイの入る道
    （tray_shadow）と、親指の部品を底から入れる道（thumb_shadow）の外。外側の縁を低くすると外側の隅にはボスの高さが無いので、内側へ寄る。以前は真ん中へ斜めに寄せて
    外側の 2 本が宙に浮き（#50）、次に手前・奥の壁に沿って y で測ってずらし、斜めの壁でバカ穴の肉が欠けた（#59）。"""
    poly = np.array(inner_footprint(half, deg, S.BASE_T + 0.5))
    secs = pad_sections(half, deg)
    shadows = tray_shadow(half, deg), thumb_shadow(half, deg)
    r = S.CASE_BOSS_D / 2
    k_in = base_screw_inset()
    walls = []                      # 断面の辺ごとの (辺の上の点, 内向きの単位法線)
    for sec in secs:
        for a, b in zip(sec, np.roll(sec, -1, 0)):
            e = b - a
            if np.hypot(*e) > 1e-6:
                walls.append((a, np.array((-e[1], e[0])) / np.hypot(*e)))
    top = S.BASE_PAD[1] + S.BASE_BOSS_H + r + S.FLOOR_CLEAR
    n = len(poly)
    edges = [(poly[i], poly[(i + 1) % n]) for i in range(n)]
    lens = [float(np.linalg.norm(b - a)) for a, b in edges]
    per = sum(lens)

    def at(arc):                    # 周の上の点と内向きの法線（反時計回りなので左が内）
        arc %= per
        for (a, b), ln in zip(edges, lens):
            if arc <= ln:
                e = (b - a) / ln
                return a + e * arc, np.array((-e[1], e[0]))
            arc -= ln

    def place(arc):
        q, nn = at(arc)
        p = q + nn * k_in
        for _ in range(60):         # 角の近くでは隣の辺からも k_in 離す（向きつきの距離で。距離だけで見ると、鋭い角で
            u, gap = min(((m, float(m @ (p - a))) for a, m in walls), key=lambda t: t[1])   # 壁の外に出た点が「離れている」ことになる）
            if gap >= k_in - 1e-6:
                break
            p = p + u * (k_in - gap)
        return p

    def ok(p):
        if min(float(m @ (p - a)) for a, m in walls) < k_in - 1e-3:
            return False
        if min(socket_plane_z(half, deg, *(p + d)) for d in r * np.array([(1, 0), (-1, 0), (0, 1), (0, -1)])) < top:
            return False
        return min(_poly_dist(sh, p) for sh in shadows) >= r + 0.5
    out = []
    starts = np.cumsum([0.0] + lens[:-1])
    for sx in (-1, 1):
        for sy in (-1, 1):
            k = int(np.argmax(poly[:, 0] * sx + poly[:, 1] * sy))
            for t in np.arange(0.0, per / 4, 0.5):
                cand = [place(starts[k] + sg * t) for sg in (1, -1)]
                good = [p for p in cand if ok(p)]
                if good:
                    out.append(tuple(good[0]))
                    break
            else:
                raise AssertionError((half, deg, "底板のボスの置き場が無い", sx, sy))
    return out


def thumb_shadow(half, deg):
    """親指の部品（右は組んだカップ・左は角の基板と口の前の余地）を机へ真下に下ろした外形（机の xy の凸の多角形）。底から
    真っすぐ上げて組むので、底板を留めるボスはこの外に置く（検査 test_the_cup_goes_in_from_inside）。"""
    xy = np.array([desk_point(half, deg, p)[:2] for p in thumb_part_points(half, deg)[:-2]])     # 最後の 2 点は線
    return xy[ConvexHull(xy).vertices]


def tray_shadow(half, deg):
    """トレイ（子基板・XIAO ごと）を机に真っすぐ下ろして入れる道の、上から見た外形（机の xy の凸の多角形）。滑らせる前
    （PWR_SW_SLIDE 手前）と後の両方と、手前でキーの面に直角に TRAY_LIFT 下げた所。底板を留めるボスはこの外に置く（rise_hits の検査）。"""
    I = interior(half)
    z0, z1, poly = I["tray"]
    d = I["db"]
    pts = [(x, y, z) for x, y in tray_outline(half) for z in (z0, z1)] + \
          [(x, y, z) for x in (d[0], d[3]) for y in (d[1], d[4]) for z in (d[2], d[5] + S.XIAO_H)]
    dy = np.array(desk_dir(half, deg, (0.0, -1.0, 0.0)))[:2] * S.PWR_SW_SLIDE
    dz = np.array(desk_dir(half, deg, (0.0, 0.0, -1.0)))[:2] * S.TRAY_LIFT
    xy = [desk_point(half, deg, c)[:2] for c in pts]
    xy = np.array([q + o for q in xy for o in (0.0, dy, dy + dz)])
    h = ConvexHull(xy)
    return xy[h.vertices]


def _poly_dist(poly, p):
    """凸多角形（反時計回り）から p までの距離。中なら 0。"""
    inside = all((b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0]) >= 0
                 for a, b in zip(poly, np.roll(poly, -1, 0)))
    return 0.0 if inside else _nearest_on(poly, p)[1]


PAD_ZS = (S.BASE_T + 0.05, S.BASE_PAD[1] + 0.05)


def pad_sections(half, deg):
    """底板のねじの台の下端と上端の高さでの、殻の内面の断面（凸なので、その間の断面は 2 つの共通部分を含む）。"""
    return [np.array(inner_footprint(half, deg, z)) for z in PAD_ZS]


def _nearest_on(poly, p):
    """多角形の辺の上で p に最も近い点と距離。"""
    best, bd = None, None
    for a, b in zip(poly, np.roll(poly, -1, 0)):
        t = np.clip(np.dot(p - a, b - a) / np.dot(b - a, b - a), 0, 1)
        q = a + t * (b - a)
        d = float(np.linalg.norm(q - p))
        if bd is None or d < bd:
            best, bd = q, d
    return best, bd


def base_screw_inset():
    """底板のねじの中心から殻の内面まで: バカ穴の半径 ＋ 肉 TB_MIN_WALL ＋ 底板の台と壁の隙 0.3（台は内面の 0.3 内で切る）。
    以前はボスが壁に 1.0 食い込む所（内面から約 1.6）に置き、台を内面で切るとバカ穴の肉が 0.05〜0.2 になった
    （2026-12-17 の独立の見直し）。"""
    return S.M2_CLEAR_D / 2 + S.TB_MIN_WALL + 0.3


def base_boss_spots(half, deg):
    """底板を留める殻のボスを壁へつなぐ: ねじごとに、ボスの円を最も近い内面の方へ 3 つ並べる中心（ねじの中心から、ボスが
    壁に 1.0 食い込む所まで）。ボスはその 3 つの柱の和で、上は base_boss_cut（刷る向きで 45°）で切る。宙に浮かない（#50・#62）。"""
    poly = np.array(inner_footprint(half, deg, S.BASE_PAD[1] + 0.5))
    r = S.CASE_BOSS_D / 2
    out = []
    for p in map(np.array, base_screws(half, deg)):
        best, dist = _nearest_on(poly, p)
        u = (best - p) / dist
        s = max(0.0, dist - (r - 1.0))
        out.append([tuple(p + u * s * f) for f in (0.0, 0.5, 1.0)])
    return out


def base_boss(half, deg, i, z_top):
    """底板を留める殻のボス i 本目（base_screws の順・殻で切る前）。base_boss_spots の柱を z_top まで伸ばし、base_boss_cut で切る。
    刷るときはキーの面が下なので、以前の机の向きの 45° の円錐は刷る向きで先が下を向き、24 本とも宙から刷り始めていた
    （2026-12-17 の独立の見直し・#62）。"""
    boss = None
    for bx, by in base_boss_spots(half, deg)[i]:
        c = cyl(bx, by, S.BASE_PAD[1], z_top, S.CASE_BOSS_D)
        boss = c if boss is None else boss + c
    return boss & base_boss_cut(half, deg, base_screws(half, deg)[i])


def base_boss_cut(half, deg, screw):
    """底板のボスを残す側（机の座標の大きな箱）。境の面は刷る向き（キーの面が下）で垂直から 45°: 面の外向きの法線 m は
    キーの面の法線 n と、n に直角で壁から離れる向き t の和。t は、ねじに最も近い殻の内面（机の面を除く・3 次元で）の
    内向きの法線を n に直角へ寄せた物。面は壁へ向かって（刷る向きで）上がるので、ボスは壁から 45° で張り出す形になり、
    宙から刷り始めない。インサートの下穴と肉（半径 M2_INSERT_D/2 + TB_MIN_WALL・下穴の上に TB_MIN_WALL）は全部残る所に
    面を置く。"""
    n = np.array(desk_dir(half, deg, (0.0, 0.0, 1.0)))
    eq = inner_planes(half, deg)
    p = np.array((screw[0], screw[1], S.BASE_PAD[1] + S.TB_INSERT_L / 2))
    walls = [e for e in eq[~_is_desk(eq)]]
    w = min(walls, key=lambda e: -(e[:3] @ p + e[3]) / np.linalg.norm(e[:3]))
    a = -w[:3] / np.linalg.norm(w[:3])
    t = a - (a @ n) * n
    t /= np.linalg.norm(t)
    m = (n + t) / np.linalg.norm(n + t)
    R = S.M2_INSERT_D / 2 + S.TB_MIN_WALL
    top = S.BASE_PAD[1] + S.TB_INSERT_L + S.TB_INSERT_EXTRA + S.TB_MIN_WALL
    need = [np.array((screw[0] + R * math.cos(q), screw[1] + R * math.sin(q), z))
            for q in np.linspace(0, 2 * math.pi, 36, endpoint=False) for z in (S.BASE_PAD[1], top)]
    c = max(p @ m for p in need)
    q0 = m * c
    return Location(Plane(origin=tuple(q0), z_dir=tuple(m))) * Pos(0, 0, -100) * Box(400, 400, 200)


def socket_plane_z(half, deg, x, y):
    """本体基板の裏のソケットの下端の面（体の座標の z = SOCKET_BOTTOM）の、机の (x, y) での高さ。"""
    p0 = desk_point(half, deg, (0.0, 0.0, SOCKET_BOTTOM))
    n = desk_dir(half, deg, (0.0, 0.0, 1.0))
    return float(p0[2] - (n[0] * (x - p0[0]) + n[1] * (y - p0[1])) / n[2])


def body_part(half, deg):
    """殻（机の座標）。外形の面をどれも壁 CASE_WALL だけ内へ寄せた形でくり抜き、机の面は底板の上面（BASE_T）まで
    上げる（殻は BASE_T より下に無い）。上はプレートの穴。
    中に足す物: プレートの縁を受ける棚（壁ぎわの幅 LEDGE_W の環を、プレートの下面からソケットの下端まで）・プレートを
    留めるボス・底板を留めるボス・玉のカップの耳の座（右）。奥の壁に XIAO の USB の口と、その下に電源スイッチの穴。"""
    eq = planes(half, deg).copy()
    eq[:, 3] += np.where(_is_desk(eq), S.BASE_T, 0.0)
    L = to_desk(half, deg)
    ip = inside_point(half, deg)
    shell_outer = solid_from_planes(eq, ip)
    body = shell_outer - solid_from_planes(inner_planes(half, deg), ip)
    w, h = plate_dims(half)
    wi, hi = w / 2 + S.CASE_GAP, h / 2 + S.CASE_GAP
    lw = S.LEDGE_W
    # 殻の天井（キーの面の下 CASE_WALL）のうち、プレートの下になる所を抜く（環とボスを足す前に）
    body = body - L * box(-wi, -hi, -S.CASE_WALL - 1.0, wi, hi, 1.0)
    # 外は殻の外形まで埋める（下で shell_outer で切る）。壁は斜めに離れていくので、1 mm だけ外へ出すと棚と壁の間に細い溝が残った
    ring = box(-2 * wi, -2 * hi, SOCKET_BOTTOM, 2 * wi, 2 * hi, PLATE_BOTTOM) \
        - box(-wi + lw, -hi + lw, SOCKET_BOTTOM - 1, wi - lw, hi - lw, PLATE_BOTTOM + 1)
    ins = S.TB_INSERT_L + S.TB_INSERT_EXTRA
    for x, y in case_screws(half):        # プレートを留めるボス（壁と一体の角の塊）とインサートの下穴（上から）
        ring = ring + box(*plate_boss_box(x, y, math.copysign(hi + 1.0, y)))
    body = body + ((L * ring) & shell_outer)
    for x, y in case_screws(half):
        body = body - L * cyl(x, y, PLATE_BOTTOM - ins, PLATE_BOTTOM + 1, S.M2_INSERT_D)
    # 底板のねじの台は殻の内面の 0.3 内で切ってあるので、体の側に台の逃げは要らない（外壁を削らない・#57）
    for i, (x, y) in enumerate(base_screws(half, deg)):
        body = body + (base_boss(half, deg, i, shell_outer.bounding_box().max.Z) & shell_outer)
        body = body - cyl(x, y, S.BASE_PAD[1] - 1, S.BASE_PAD[1] + ins, S.M2_INSERT_D)
    # 奥の壁: USB の口（XIAO の中心）と、その真下（トレイの上の受け）の電源スイッチのつまみの口
    d = interior(half)["db"]
    ux = xiao_x(half)
    uz = d[5] + S.XIAO_H / 2
    sw = pwr_switch(half)
    sz = (sw[2] + sw[5]) / 2
    for (hw, hh), z in ((S.USB_HOLE, uz), (S.PWR_SWITCH_HOLE, sz)):
        body = body - L * box(ux - hw / 2, hi - 1, z - hh / 2, ux + hw / 2, hi + S.CASE_WALL + 1, z + hh / 2)
    body = body + L * tray_hook_block(half)
    if half == "right":
        body = body + (cup_seat(deg) & shell_outer) - L * tb.body_cutout(tb.P(deg=deg))
    else:
        body = body - L * (pod_location(deg) * pod_cuts()) + L * (pod_location(deg) * pod_posts())
    return body


def pod_cuts():
    """左の斜面から引く物（面の座標）: 角の基板の上の面の壁を POD_TOP_T まで薄くする窪み（基板の外形の 0.4 外）・
    クリックの MX の穴・ホイールと EC10E と押し棒の窓。"""
    out = pg.prism(pg.offset(pg.outline(), 0.4), -S.CASE_WALL - 1.0, -S.POD_TOP_T)
    for n in ("left_click", "right_click"):
        c = SW.cutout / 2
        out = out + pg.prism(pg.rect(n, -c, -c, c, c), -S.POD_TOP_T - 1, 1)
    return out + pg.prism(wheel_window(), -S.POD_TOP_T - 1, 1)


def pod_posts():
    """角の基板を吊る柱（面の壁の内面から基板の上面まで）とインサートの下穴（面の座標）。"""
    out = None
    for x, y in pg.holes():
        post = cyl(x, y, pg.PCB_TOP + EPS, -S.POD_TOP_T + 0.5, S.POD_POST_D) \
            - cyl(x, y, pg.PCB_TOP - 1, pg.PCB_TOP + S.POD_INSERT_DEPTH, S.M2_INSERT_D)
        out = post if out is None else out + post
    return out


def wheel_window():
    """面の壁の、ホイール・EC10E・押し棒が抜ける窓（面の座標の多角形）。押し棒の所は押し棒の 0.2 外（押し棒の案内）。
    ホイールの所は面の外面でのホイールの弦の 0.6 外。"""
    r, zc = pg.wheel_r(), pg.wheel_axis_z()
    h = math.sqrt(r * r - zc * zc) + 0.6
    f = pg.enc_face()
    sx, _ = pg.mid_sw()
    w2 = S.WHEEL_W / 2 + 0.6
    ew = S.EC10E_BODY[0] / 2 + 0.4
    loc = [(sx - 2.75, -2.75), (-w2, -2.75), (-w2, -h), (w2, -h), (w2, -ew), (f + S.EC10E_BODY[1] + 0.4, -ew),
           (f + S.EC10E_BODY[1] + 0.4, ew), (w2, ew), (w2, h), (-w2, h), (-w2, 2.75), (sx - 2.75, 2.75)]
    return [pg.local("wheel", x, y) for x, y in loc]


def cup_seat(deg):
    """右の玉のカップの耳が当たる座（机の座標）: 耳ごとの台で、カップの縁の面（耳の上面）から斜面まで。
    耳のインサートが入る肉（殻の壁 2.4 だけではインサート 3.0＋1.5 が入らない）。耳の無い方位には出さない
    （上の方位は本体基板が近い）。"""
    p = tb.P(deg=deg)
    top = p.r - S.TB_BALL_PROTRUDE
    w = p.ear_w / 2 + S.CASE_WALL
    seat = None
    for az in p.flange_az:
        pad = Rot(0, 0, az) * box(p.r_out - 1.0, -w, p.rim, p.r_ear + w, w, top)
        seat = pad if seat is None else seat + pad
    return to_desk("right", deg) * tb.to_body(seat, p)


def interior_margin(half, deg):
    """体の中の物（子基板とその上の XIAO・トレイ）の隅が、殻の内面（底は底板の上面）から離れている最小の距離（mm）。
    中の物は凸の箱・板で殻の内は凸なので、隅で見れば足りる。電池は battery が置き場を探すときに同じ余裕で見る。"""
    eq = inner_planes(half, deg)
    I = interior(half)
    z0, z1, _ = I["tray"]
    poly = tray_outline(half)
    d = I["db"]
    corners = {"db": [(x, y, z) for x in (d[0], d[3]) for y in (d[1], d[4]) for z in (d[2], d[5] + S.XIAO_H)],
               "tray": [(x, y, z) for x, y in poly for z in (z0, z1)]}
    return {k: round(float(min(-(eq[:, :3] @ desk_point(half, deg, c) + eq[:, 3]).max() for c in cs)), 2)
            for k, cs in corners.items()}


# ---------------------------------------------------------------------------
# 底板（机の座標・傾きごと）
# ---------------------------------------------------------------------------

def door_boss_r():
    """ふたのねじのインサートのボスの半径（下穴のまわりに TB_MIN_WALL）。"""
    return S.M2_INSERT_D / 2 + S.TB_MIN_WALL


def battery_door(half, deg):
    """電池の窓とふたの置き方（机の xy）: window（窓）・door（閉じたふた）・rebate（ふたの沈み。ねじの側へ爪の長さ＋隙だけ
    長く、ふたをそこへ置いてから爪の側へ滑らせて爪を溝へ差す）・hook（爪）・slide（ふたを外すときに滑らせる向きと長さ）・
    screw（ふたのねじの中心）・plat（台の外形。殻の内面で切る前）。箱は奥の内側の隅に寄せてあるので、ねじは隅から遠い端
    （長い辺が x なら外側の端、y なら手前の端）、爪はその反対の端。"""
    b = battery(half, deg)
    x0, y0, x1, y1 = b[0], b[1], b[3], b[4]
    e, lip, (tl, _, ti), g = S.BATT_WINDOW_IN, S.BATT_DOOR_LIP, S.BATT_DOOR_TONGUE, S.BATT_DOOR_GAP
    w = (x0 + e, y0 + e, x1 - e, y1 - e)
    t = S.BATT_CRADLE[0] + S.BATT_CRADLE_GAP
    r = door_boss_r()
    m_ = S.M2_FLAT_HEAD[0] / 2 + 0.1 + 1.4 - r     # 皿穴の縁からふたの端まで 1.4
    if (x1 - x0) >= (y1 - y0):
        if inner_sign(half) > 0:
            sc = (x0 - t - r - 0.3, (y0 + y1) / 2)
            d = (sc[0] - r - m_, w[1] - lip, w[2] + lip, w[3] + lip)
            hook = (d[2] - g - 0.5, w[1] + ti, d[2] + tl, w[3] - ti)
        else:
            sc = (x1 + t + r + 0.3, (y0 + y1) / 2)
            d = (w[0] - lip, w[1] - lip, sc[0] + r + m_, w[3] + lip)
            hook = (d[0] - tl, w[1] + ti, d[0] + g + 0.5, w[3] - ti)
    else:
        sc = ((x0 + x1) / 2, y0 - t - r - 0.3)
        d = (w[0] - lip, sc[1] - r - m_, w[2] + lip, w[3] + lip)
        hook = (w[0] + ti, d[3] - g - 0.5, w[2] - ti, d[3] + tl)
    k = tl + g + 0.1                   # 爪が溝から抜けきるまで滑らせる長さ
    if (x1 - x0) >= (y1 - y0):
        sl = (-k, 0.0) if inner_sign(half) > 0 else (k, 0.0)
    else:
        sl = (0.0, -k)
    rb = (min(d[0], d[0] + sl[0]), min(d[1], d[1] + sl[1]), max(d[2], d[2] + sl[0]), max(d[3], d[3] + sl[1]))
    m = S.BATT_DOOR_WALL
    plat = (min(rb[0], hook[0]) - m, min(rb[1], hook[1]) - m, max(rb[2], hook[2]) + m, max(rb[3], hook[3]) + m)
    # 爪の溝は爪の所だけ。爪はふたの内の面と同じ高さ（沈みの深さの中）なので、滑らせると沈みの中へ抜ける
    return dict(window=w, door=d, rebate=rb, hook=hook, slot=hook, slide=sl, screw=sc, plat=plat)


def base_part(half, deg):
    """底板: 体の机の上の外形（footprint）を BASE_T。殻の底のボスへ M2 で（頭は下からざぐりに沈める）。電池の箱の下は
    BATT_PLAT_T の台にして、窓とふたの沈み・爪の溝・ふたのねじのボスを付け、箱の受け（BATT_CRADLE の低い壁）を台の上に
    立てる（battery_door）。電池は底板を外さずに、ふたを外して替える。"""
    base = _prism(footprint(half, deg), S.BASE_T)
    b = battery(half, deg)
    D = battery_door(half, deg)
    pt, dt = S.BATT_PLAT_T, S.BATT_REBATE_D
    clip = _prism(inner_footprint(half, deg, S.BASE_T + 0.05, pt + 0.5, shrink=0.3), pt + 1)     # 台は殻の内面から 0.3 内
    pl = D["plat"]
    plat = box(pl[0], pl[1], S.BASE_T - EPS, pl[2], pl[3], pt) & clip
    for spots in base_boss_spots(half, deg):  # 殻のボスは底板のねじの台（BASE_PAD[1]）の上に立つ: 台はそこで BASE_PAD[1] まで
        for x, y in spots:
            plat = plat - cyl(x, y, S.BASE_PAD[1], pt + 1, S.CASE_BOSS_D + 0.6)
    base = base + plat
    t, gp = S.BATT_CRADLE[0], S.BATT_CRADLE_GAP
    ring = box(b[0] - gp - t, b[1] - gp - t, pt - EPS, b[3] + gp + t, b[4] + gp + t, pt + S.BATT_CRADLE[1]) \
        - box(b[0] - gp, b[1] - gp, pt - 1, b[3] + gp, b[4] + gp, pt + S.BATT_CRADLE[1] + 1)
    base = base + ring
    pad_clip = _prism(inner_footprint(half, deg, *PAD_ZS, shrink=0.3), pt + 1)
    for x, y in base_screws(half, deg):      # 台は殻の内面から 0.3 内で切る（外壁を削らない・#57）
        base = base + (cyl(x, y, S.BASE_T - EPS, S.BASE_PAD[1], S.BASE_PAD[0]) & pad_clip)
        base = base - cyl(x, y, -1, S.BASE_PAD[1] + 1, S.M2_CLEAR_D) - cyl(x, y, -1, S.BASE_HEAD_SINK, S.TB_CBORE_D)
    ins = S.TB_INSERT_L + S.TB_INSERT_EXTRA
    sx, sy = D["screw"]
    base = base + cyl(sx, sy, pt - EPS, dt + ins + S.TB_MIN_WALL, 2 * door_boss_r()) \
        - cyl(sx, sy, dt - 0.1, dt + ins, S.M2_INSERT_D)
    w, d, hk = D["window"], D["rebate"], D["slot"]
    tt = S.BATT_DOOR_TONGUE[1]
    # 窓の縁は沈みの天井から 45° で窓へ絞る（刷るとき窓の縁が片持ちの張り出しにならない・独立の見直し）
    c = min(S.BATT_DOOR_LIP, pt - dt - 0.4)
    cw, ch = w[2] - w[0], w[3] - w[1]
    funnel = Pos((w[0] + w[2]) / 2, (w[1] + w[3]) / 2, dt - EPS) * extrude(Rectangle(cw + 2 * c, ch + 2 * c), c + EPS, taper=45)
    e = S.PLATE_TOP_CHAMFER         # 沈みの口（ベッドの面）の象の足をふたの面取りと一緒に逃がす
    mouth = Pos((d[0] + d[2]) / 2, (d[1] + d[3]) / 2, -EPS) * extrude(Rectangle(d[2] - d[0] + 2 * e, d[3] - d[1] + 2 * e), e + EPS, taper=45)
    base = base - box(w[0], w[1], -1, w[2], w[3], pt + 1) - box(d[0], d[1], -1, d[2], d[3], dt) - funnel - mouth \
        - box(hk[0] - 0.3, hk[1] - 0.3, dt - tt - 0.1, hk[2] + 0.3, hk[3] + 0.3, dt)
    return base


def door_part(half, deg):
    """電池のふた（机の座標・底板の沈みに入れた位置）。片端に爪（内の面と同じ面で外へ出る）、もう片端に皿ねじの穴（頭は
    下面に沈む）。刷るときは内の面を下にする（print_pose）。"""
    D = battery_door(half, deg)
    d, hk, (sx, sy) = D["door"], D["hook"], D["screw"]
    g_, tt = S.BATT_DOOR_GAP, S.BATT_DOOR_TONGUE[1]
    top = S.BATT_REBATE_D           # ふたの内の面（刷るときベッドに着く面）。ねじで沈みの天井へ引き寄せる
    z0 = top - S.BATT_DOOR_T        # 外の面は底面より BATT_REBATE_D − BATT_DOOR_T 引っ込む（天井の橋が垂れても出ない）
    x0, y0, x1, y1 = d[0] + g_, d[1] + g_, d[2] - g_, d[3] - g_
    e = S.PLATE_TOP_CHAMFER         # ベッドに着く面の縁の面取り（象の足で沈みの口に当たらない・プレートと同じ）
    keep = Pos((x0 + x1) / 2, (y0 + y1) / 2, top - e) * extrude(Rectangle(x1 - x0, y1 - y0), e, taper=45)
    door = box(x0, y0, z0, x1, y1, top) - (box(x0 - 1, y0 - 1, top - e, x1 + 1, y1 + 1, top + 1) - keep)
    door = door + box(hk[0], hk[1], top - tt, hk[2], hk[3], top)
    R, r = S.M2_FLAT_HEAD[0] / 2 + 0.1, S.M2_CLEAR_D / 2
    return door - cyl(sx, sy, z0 - 1, top + 1, S.M2_CLEAR_D) \
        - Pos(sx, sy, z0 + (R - r) / 2 - EPS) * Cone(R, r, R - r + 2 * EPS)     # 90° の頭に合う 45° の皿穴


# ---------------------------------------------------------------------------

def facts(half, deg):
    """形から読んだ数字（検査と報告が読む）。"""
    bb = outer(half, deg).bounding_box()
    I = interior(half)
    return dict(deg=deg, height=round(bb.max.Z, 1), width=round(bb.max.X - bb.min.X, 1), depth=round(bb.max.Y - bb.min.Y, 1),
                plate_w_h=plate_dims(half), antenna_to_battery=round(antenna_to_battery(half, deg), 2),
                ffc_length=round(ffc_length(half), 1), ffc_x=round(ffc_x(half), 2),
                h_low=h_low(half, deg), battery=[round(v, 2) for v in battery(half, deg)], db=[round(v, 2) for v in I["db"]],
                tray_mounts=I["mounts"])


PRINT_DIR = BUILD / "hhkb_tented"     # tools/kb hhkb_tented slice が読む場所（刷る向きに置く）


def print_pose(name, part, half="right", deg=None):
    """刷る向き。殻はキーの面を下（プレートの棚と穴がベッドに載り、キーの面に直角な壁は真っすぐ立つ）。
    プレートは上面を下（柱が上へ）。トレイと底板は板を下（体の座標・机の座標のまま）。ホイールと押し棒は軸を縦に。"""
    if name == "body":
        part = to_desk(half, deg).inverse() * part
        part = Rot(180, 0, 0) * part
    elif name == "plate":
        part = Rot(180, 0, 0) * part        # 柱が下へ出るので、上面をベッドに
    elif name == "door":
        part = Rot(180, 0, 0) * part        # 内の面（爪と同じ面）をベッドに。皿穴は上へ開く
    elif name in ("wheel", "plunger"):
        part = Rot(0, -90, 0) * part        # 軸を縦に・局所の −x の面を下（ホイールは穴の面・押し棒は軸の反対の面）
    return Pos(0, 0, -part.bounding_box().min.Z) * part


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("degs", nargs="*", type=float)
    ap.add_argument("--no-stl", action="store_true")
    a = ap.parse_args(argv)
    degs = a.degs or list(S.SHELL_DEGS)
    OUT.mkdir(parents=True, exist_ok=True)
    report = {}
    for half in S.PIECES:
        report[half] = {f"{d:g}": facts(half, d) for d in degs}
        if a.no_stl:
            continue
        parts = {"plate": (plate_part(half), None), "tray": (tray_part(half), None)}
        if half == "left":
            parts.update(wheel=(pg.wheel(body=False), None), plunger=(pg.plunger(body=False), None))
        for d in degs:
            parts[f"body{d:g}"] = (body_part(half, d), d)
            parts[f"base{d:g}"] = (base_part(half, d), d)
            parts[f"door{d:g}"] = (door_part(half, d), d)
        for name, (part, d) in parts.items():
            part = print_pose(re.sub(r"\d+$", "", name), part, half, d)
            path = PRINT_DIR / f"case_{half}_{name}.stl"
            export_stl(part, str(path))
            print("書いた", path, f"体積 {part.volume / 1000:.1f} cm³")
    if not a.no_stl:
        cup = tb.cup()          # カップの座標＝刷る向き（底が下・縁が上）
        export_stl(Pos(0, 0, -cup.bounding_box().min.Z) * cup, str(PRINT_DIR / "tb_cup.stl"))
    (OUT / "facts.json").write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n")
    print(json.dumps(report, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
