"""hhkb_tented のケース: プレート（柱とネジ穴を足す）・体（トレイ＋奥のコブ＋親指の張り出し）・コブの蓋・テントの台。

    .venv/bin/python3 projects/hhkb_tented/tools/gen_case.py            # 全部
    .venv/bin/python3 projects/hhkb_tented/tools/gen_case.py --no-stl   # 形の数字だけ

決定記録: docs/decisions/2026-12-14-case-architecture.md。寸法は spec.py の「ケース」の節。
座標: x 右・y 奥・z はプレートの法線で上。原点はプレート上面のキー領域の中心。

組み方（上から）: キーキャップ → スイッチ → プレート（1.5）→ 柱 → 本体基板（下からネジで柱へ）
→ 体（トレイ）。プレートは体の棚に載り、前後の縁の M2 で体のインサートへ留める。体は台（テント）に
磁石と外側のつばで載る。台は角度ごとに別の部品で、差し替える。

build123d の落とし穴（HHKB の gen_case.py の冒頭）: 形どうしをちょうど接する位置に置かない（非多様体）。
ここでは代数の書き方（a + b・a − b）だけを使い、ビルダーの文脈に入らない。
"""

import argparse
import json
import math
import re
import sys
from pathlib import Path

from build123d import (Align, Axis, Box, Cylinder, Location, Plane, Polygon, Pos, Rot, Vector, extrude,
                       export_stl, fillet, mirror)  # noqa: F401

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from foundry.board_dump import AT, REF, _balanced   # noqa: E402
from foundry.boardhash import _blocks       # noqa: E402
from foundry.layout import centered          # noqa: E402
from foundry.mech import switch_of           # noqa: E402
from foundry.paths import BUILD              # noqa: E402
from foundry.plate import build_plate, plate_size   # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gen_trackball as tb                   # noqa: E402
import pod_geom                              # noqa: E402

P = tb.PROJ          # 玉の受けと同じ spec を読む（別々に load すると、片方を書き換えた検査がもう片方に効かない）
S = P.spec
pod_geom.share(P)
OUT = BUILD / "hhkb_tented" / "case"
SW = switch_of(S)
EPS = 0.01


def inner_sign(half):
    """内側（相手の半分の側）が +x なら 1。左の内側は右。"""
    return 1.0 if half == "left" else -1.0


# ---------------------------------------------------------------------------
# 高さ（spec から導く）
# ---------------------------------------------------------------------------
PCB_TOP = -S.PLATE_TO_PCB_TOP
SOCKET_BOTTOM = PCB_TOP - S.PCB_T - S.SOCKET_DROP
FLOOR_TOP = SOCKET_BOTTOM - S.FLOOR_CLEAR
BODY_BOTTOM = FLOOR_TOP - S.FLOOR_T
PLATE_BOTTOM = -SW.plate_t
SPINE_RAISE = 1.3          # コブの床を上げる量（磁石の穴 2.1 の上に床を 1.2 残す＝0.4 ノズルで 6 層）
SPINE_FLOOR = FLOOR_TOP + SPINE_RAISE
LID_LAP = 1.0              # コブの開口の縁に残す天板の幅（蓋が載る）。3.0 だと子基板のネジの真上に 1.3 かかり、
                           # インサートもネジも真上から入らなかった（独立の見直し 2026-12-14）。蓋は 2 本のネジのボスでも受ける
LID_T = 1.6


def plate_dims(half):
    keys = P.pieces()[half]
    return plate_size(S, keys)


def body_rect(half):
    """体の外形（トレイの部分・奥のコブを含む）(x0, y0, x1, y1)。"""
    w, h = plate_dims(half)
    o = S.CASE_GAP + S.CASE_WALL
    return (-w / 2 - o, -h / 2 - o, w / 2 + o, h / 2 + S.CASE_GAP + S.CASE_WALL + spine_d() + S.CASE_WALL)


def box(x0, y0, z0, x1, y1, z1):
    return Pos((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2) * Box(x1 - x0, y1 - y0, z1 - z0)


def cyl(x, y, z0, z1, d):
    return Pos(x, y, (z0 + z1) / 2) * Cylinder(d / 2, z1 - z0)


def rounded_box(x0, y0, z0, x1, y1, z1, r):
    b = box(x0, y0, z0, x1, y1, z1)
    return fillet(b.edges().filter_by(Axis.Z), r) if r > 0 else b


# ---------------------------------------------------------------------------
# プレート: foundry のプレート ＋ 本体基板を締める柱 ＋ 体へ留めるネジ穴
# ---------------------------------------------------------------------------

def case_screws(half):
    """プレートを体へ留める M2 の位置（手前の縁と奥の縁）。"""
    return ([(x, -S.CASE_SCREW_Y) for x in S.CASE_SCREW_X[half]]
            + [(x, S.CASE_SCREW_Y) for x in S.CASE_SCREW_X_BACK[half]])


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
    if half == "left":
        part = part + pod_tab()
    return part


# ---------------------------------------------------------------------------
# 左手の親指の島: プレートから続く舌（天板）・島の基板の柱・線の通り道
# 決定記録 docs/decisions/2026-12-14-thumb-pod.md。寸法は spec.py の「左手の親指の島の基板」の節
# ---------------------------------------------------------------------------

def pod_inner():
    """島の内側（壁の内面）(x0, y0, x1, y1)。奥の端は体の手前の外面。"""
    ex0, ey0, ex1, _ = S.THUMB_POD["left"]["rect"]
    return ex0 + S.CASE_WALL, ey0 + S.CASE_WALL, ex1 - S.CASE_WALL, body_rect("left")[1]


def pod_tab():
    """島の天板（プレートと 1 枚）。島の壁の段（POD_LAP）に載り、体の手前の壁の上を渡ってプレートへつながる。
    下に島の基板を吊る柱（熱圧入インサート）を持つ。開口: クリック 2 個の MX の穴・ダイヤルの本体の窓。"""
    ix0, iy0, ix1, iy1 = pod_inner()
    w, h = plate_dims("left")
    L = S.POD_LAP - S.CASE_GAP
    z0 = -S.POD_TOP_T
    tab = box(ix0 - L, iy0 - L, z0, ix1 + L, iy1, 0.0)
    tab = tab + box(ix0 - L, iy1 - 1.0, z0, w / 2, -h / 2 + 1.0, 0.0)   # 壁の上を渡る所（プレートに 1.0 重ねる）
    keys = S.THUMB_POD["left"]["keys"]
    for name, (kx, ky) in keys.items():
        if name == "dial":
            ww, dd = S.ENC_BODY[0] + 2 * S.ENC_OPEN_GAP, S.ENC_BODY[1] + 2 * S.ENC_OPEN_GAP
        else:
            ww = dd = SW.cutout
        tab = tab - box(kx - ww / 2, ky - dd / 2, PLATE_BOTTOM - 1, kx + ww / 2, ky + dd / 2, 1)
    for x, y in S.POD_HOLES:
        tab = tab + cyl(x, y, PCB_TOP + EPS, PLATE_BOTTOM + 0.5, S.POD_POST_D)
        tab = tab - cyl(x, y, PCB_TOP - 1, PCB_TOP + S.POD_INSERT_DEPTH, S.M2_INSERT_D)
    return tab


def pod_slot():
    """島から体の中へ線を通す溝（体の手前の壁と棚を床から天板の下まで抜く。上は舌がふさぐ）。
    差し込む側（SH_PLUG の幅 10.0）ごと上から落とせる幅。"""
    w, h = plate_dims("left")
    wi, hi = w / 2 + S.CASE_GAP, h / 2 + S.CASE_GAP
    x0 = S.POD_CONN_X - S.POD_SLOT_W / 2
    x1 = min(S.POD_CONN_X + S.POD_SLOT_W / 2, wi)
    return box(x0, pod_inner()[3] - EPS, FLOOR_TOP, x1, -hi + S.LEDGE_W + EPS, PLATE_BOTTOM)


def side_channel(half="left"):
    """体の内側の壁ぎわの線の溝（手前の棚の内面から奥の棚の内面まで）。本体基板の縁と壁の間の 1.0 に、
    棚の下を削って幅 POD_CHANNEL_W にする。天井は 45°（壁ぎわが低い）で、支え無しで刷れる。
    左は島の線、右はセンサーの線が通る（右は左の鏡。内側の壁は左が +x・右が −x）。右は翼のトンネルから奥だけ。"""
    w, h = plate_dims(half)
    wi, hi = w / 2 + S.CASE_GAP, h / 2 + S.CASE_GAP
    hw, hin = S.POD_CHANNEL_H
    xa = wi - S.POD_CHANNEL_W
    pts = [(xa, FLOOR_TOP), (wi + EPS, FLOOR_TOP), (wi + EPS, FLOOR_TOP + hw),
           (wi - S.LEDGE_W, FLOOR_TOP + hin), (xa, FLOOR_TOP + hin)]
    y0, y1 = -hi + S.LEDGE_W - EPS, hi - S.LEDGE_W + EPS
    if half == "right":
        # 右の線は翼のトンネルから入る。その手前は使わない（翼を留めるネジの頭がある）
        y0 = _tb_slot_points()[1][1] - TB_WIRE_SLOT[0] / 2
    poly = Polygon(*pts, align=None)
    out = Pos(0, y0, 0) * extrude(Plane.XZ * poly, amount=y1 - y0, dir=(0, 1, 0))
    return out if half == "left" else mirror(out, Plane.YZ)


POD_RIB = (0.5, 0.9)   # 溝の内側の縁の低い堤（幅・床からの高さ）。本体基板の下（ソケットの下端の 0.1 下まで）で線を溝に留める


def channel_rib(half="left"):
    w, h = plate_dims(half)
    wi, hi = w / 2 + S.CASE_GAP, h / 2 + S.CASE_GAP
    xa = wi - S.POD_CHANNEL_W
    # 両端は本体基板の縁まで（その外で線が内側へ折れて、基板と棚の間の隙を通る。pod_geom.route_points・tb_route_points）
    s = 1 if half == "left" else -1
    x0, x1 = sorted((s * (xa - POD_RIB[0]), s * xa))
    return box(x0, -h / 2 + S.PCB_INSET_Y, FLOOR_TOP - EPS, x1, h / 2 - S.PCB_INSET_Y, FLOOR_TOP + POD_RIB[1])


# ---------------------------------------------------------------------------
# 奥のコブの中身の配置（電池・子基板・USB・電源スイッチ）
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


def spine_d():
    """コブの内側の奥行: 子基板の長さ＋USB の出＋手前の隙。"""
    return db_size()[1] + S.DB_USB_OUT + S.SPINE_FRONT_ROOM


def jdb_x(half):
    """本体基板の J_DB の x（体の座標。キー領域の中心 KiCad x 150 が原点）。"""
    return S.MAIN_JDB_KICAD[half][0] - 150.0


def db_jmain_x(half):
    """子基板の J_MAIN の x（体の座標）。本体基板の J_DB の x にそろえる。内側の壁（DB_FROM_INNER_WALL）に
    当たるなら、当たらない所まで寄せる（ずれは FFC が撓んで吸う。検査が FFC_SLACK 以内を見る）。"""
    B = db_board()
    x0, _, x1, _ = B["outline"]
    jm = B["parts"]["J_MAIN"][0]
    wall_in = plate_dims(half)[0] / 2 + S.CASE_GAP
    lo = -wall_in + S.DB_FROM_INNER_WALL + (jm - x0)
    hi = wall_in - S.DB_FROM_INNER_WALL - (x1 - jm)
    return min(max(jdb_x(half), lo), hi)


def db_to_body(half, kx, ky):
    """子基板の KiCad の座標 → 体の座標。裏返さず、USB の端（KiCad の y の小さい側）を奥（+y）へ。"""
    B = db_board()
    jm = B["parts"]["J_MAIN"][0]
    d = spine_layout(half)["db"]
    return db_jmain_x(half) + (kx - jm), d[4] - (ky - B["outline"][1])


def spine_layout(half):
    """{名前: (x0, y0, z0, x1, y1, z1)}。電池は外側。子基板は J_MAIN を本体基板の J_DB にそろえる。"""
    w, h = plate_dims(half)
    s = inner_sign(half)
    y0 = h / 2 + S.CASE_GAP + S.CASE_WALL      # コブの内側の手前端（プレートの奥の縁の後ろに壁 1 枚）
    y1 = y0 + spine_d()
    wall_in = w / 2 + S.CASE_GAP               # 左右の壁の内面の |x|
    bl, bw, bh = S.BATT_BOX
    bx_out = -s * (wall_in - S.BATT_WIRE_ROOM)            # 電池の外側の端
    bx_in = bx_out + s * bl
    by = (y0 + y1) / 2
    batt = (min(bx_out, bx_in), by - bw / 2, SPINE_FLOOR, max(bx_out, bx_in), by + bw / 2, SPINE_FLOOR + bh)
    B = db_board()
    kx0, _, kx1, _ = B["outline"]
    dw, dl = db_size()
    jm = B["parts"]["J_MAIN"][0]
    dx0 = db_jmain_x(half) - (jm - kx0)
    db_y1 = y1 - S.DB_USB_OUT                  # USB の出を奥の壁の内面まで
    db_z0 = SPINE_FLOOR + S.DB_BOSS_H
    db = (dx0, db_y1 - dl, db_z0, dx0 + dw, db_y1, db_z0 + S.PCB_T)
    dx_out = db[0] if half == "left" else db[3]          # 子基板の電池の側の端
    # 蓋のネジ: 手前の帯（電池の前）の外側の端と、電池と子基板の間
    lid_screws = [(bx_out + s * 3.5, y0 + 4.0), ((bx_in + dx_out) / 2, y0 + 4.0)]
    return {"spine": (-wall_in, y0, FLOOR_TOP, wall_in, y1, S.SPINE_TOP_IN), "battery": batt, "db": db,
            "lid_screws": lid_screws}


DB_BOSS_D = 5.6     # HHKB の DB_BOSS_D（インサート φ3.2 の周りに 1.2）


def db_holes(half):
    """子基板の M2 の穴（体の座標）。発注する板のファイルから読む。"""
    return [db_to_body(half, kx, ky) for kx, ky in db_board()["holes"]]


def xiao_x(half):
    """XIAO の中心（USB の口）の x。"""
    return db_to_body(half, *db_board()["parts"]["U_MCU"])[0]


def ffc_x(half):
    """子基板の FFC の口（J_MAIN）の x。"""
    return db_jmain_x(half)


def antenna_rect(half):
    """アンテナの禁止域（チップ＋2.0mm・板のファイルの ANTENNA_KEEPOUT）の体の座標 (x0, y0, x1, y1)。"""
    a = db_board()["antenna"]
    (xa, ya), (xb, yb) = db_to_body(half, a[0], a[1]), db_to_body(half, a[2], a[3])
    return min(xa, xb), min(ya, yb), max(xa, xb), max(ya, yb)


def antenna_to_battery(half):
    """XIAO のアンテナ（禁止域の縁）と電池の箱の x の隙（下限の検査に使う）。電池は外側にある。"""
    b = spine_layout(half)["battery"]
    a = antenna_rect(half)
    return b[0] - a[2] if half == "right" else a[0] - b[3]


# J_ACC（付属品の口・JST SH 7 ピン横向き）に挿すプラグとその線が占める所。プラグの幅は口の箱の外形（KiCad の足跡の
# Fab ±4.55。プラグは口の中に入るのでこれより細い）、高さは口の高さ 2.95（JST SH のカタログ）。プラグが口から出る
# 長さ ACC_PLUG_OUT の先は線の束（7 本・1.0 ピッチで幅 7）が ACC_CABLE_BEND だけ進んで床へ曲がる
ACC_HALF_W = 4.55
ACC_H = 2.95
CABLE_HALF_W = 3.5


def plug_boxes(half):
    """J_ACC の口の前の、プラグと線が要る所（体の座標）[(x0, y0, z0, x1, y1, z1)]。"""
    ax, _ = db_to_body(half, *db_board()["parts"]["J_ACC"])
    d = spine_layout(half)["db"]
    z0, z1 = d[2] - ACC_H, d[2] - 0.05
    y_plug = d[1] - S.ACC_PLUG_OUT
    return [(ax - ACC_HALF_W, y_plug, z0, ax + ACC_HALF_W, d[1], z1),
            (ax - CABLE_HALF_W, y_plug - S.ACC_CABLE_BEND, z0, ax + CABLE_HALF_W, y_plug + 0.01, z1)]


def plug_part(half):
    a, b = plug_boxes(half)
    return box(*a) + box(*b)


# ---------------------------------------------------------------------------
# 体（トレイ＋コブ＋親指の張り出し）
# ---------------------------------------------------------------------------

def thumb_extension(half):
    """親指の張り出しの外形 (x0, y0, x1, y1)（上から見た外接の矩形）。右は玉の受けの翼（tb_wing）、左は
    クリックとダイヤルの島。"""
    if half == "left":
        return S.THUMB_POD["left"]["rect"]
    bb = tb_wing().bounding_box()
    return (bb.min.X, bb.min.Y, bb.max.X, bb.max.Y)


def tb_wing():
    """右の玉の受けの翼（体の座標）。体の手前・内側の角から外へ張り出す（open-gaps #29・spec の TB_THUMB_TURN_DEG と
    TB_AXIS_TILT_DEG）。
      - 襟: 軸のまわりの円板。カップの縁（耳の上面）から、球が TB_BALL_PROTRUDE 出る高さまで。耳のインサートが入る
      - 橋: 体の内側の壁から襟まで。上はプレートの上面（親指はキャップの上面の高さで玉へ渡る。橋はその下）、
        下はカップの縁の面（カップを軸に沿って下から抜き差しする向きを塞がない）。体の底より下は、台の内側の面から
        1mm 離す（台は体の底の全面の下にある）
    はじめは橋の上を襟の面（軸に垂直）で切っていたが、その面は体の内側の縁で体の底より 4.5 下を通り、翼が体に
    点でしか触れていなかった（2026-12-15 に絵で見た）。
    """
    p = tb.P()
    top = p.r - S.TB_BALL_PROTRUDE
    rw = p.r_ear + p.ear_w / 2 + S.CASE_WALL
    collar = tb.to_body(Pos(0, 0, (p.rim + top) / 2) * Cylinder(rw, top - p.rim), p)
    x0 = body_rect("right")[0]
    cx, cy, _ = p.center
    big = 1000.0
    above_rim = tb.to_body(Pos(0, 0, p.rim + big / 2) * Box(big, big, big), p)
    yb = max([cy + rw] + [y + S.M2_INSERT_D / 2 + 3.0 for y, _ in S.TB_WING_SCREWS])   # 奥はネジの周りまで
    bridge = (box(cx - rw, cy - rw, BODY_BOTTOM, x0 + S.CASE_WALL, yb, 0.0)
              + box(cx - rw, cy - rw, -big, x0 - 1.0, yb, BODY_BOTTOM + EPS)) & above_rim
    # 体の外面まで（体と別の部品。体の外面に面で当たる）
    wing = (collar + bridge) & box(-big, -big, -big, x0, big, big)
    wing = wing - tb.body_cutout() - wire_slot()
    for y, z in S.TB_WING_SCREWS:      # 体の壁を抜けてくる M2 のインサート（翼の側）
        wing = wing - (Pos(x0 - (S.TB_INSERT_L + S.TB_INSERT_EXTRA) / 2 + EPS, y, z) * Rot(0, 90, 0)
                       * Cylinder(S.M2_INSERT_D / 2, S.TB_INSERT_L + S.TB_INSERT_EXTRA))
    return wing


WING_HEAD_SINK = 1.8   # 翼のネジの頭（M2 なべ 高さ 1.6）を棚の柱へ沈める深さ


def wing_screw_holes():
    """体の内側の壁の、翼を留める M2 のバカ穴と、頭を沈めるざぐり（棚の柱の内面から WING_HEAD_SINK 沈める。
    頭が柱の面に出ると本体基板の縁 −85.85 に当たる。プレートと本体基板の間には頭の入る高さが無い）。"""
    x0 = body_rect("right")[0]
    wi = plate_dims("right")[0] / 2 + S.CASE_GAP
    out = None
    xa, xb = x0 - 1.0, -(wi - S.LEDGE_W) + 1.0          # 壁の外面の外 → 棚の柱の内面の内
    for y, z in S.TB_WING_SCREWS:
        h = Pos((xa + xb) / 2, y, z) * Rot(0, 90, 0) * Cylinder(S.M2_CLEAR_D / 2, xb - xa) \
            + Pos(-(wi - S.LEDGE_W) - WING_HEAD_SINK + 2.0, y, z) * Rot(0, 90, 0) * Cylinder(S.TB_CBORE_D / 2, 4.0)
        out = h if out is None else out + h
    return out


TB_WIRE_SLOT = (10.0, 4.0)  # センサーの線（JST SH 7 本）をカップの奥から体の中へ通す溝（幅・カップの外面から奥へ）。
                            # 幅は SH 7 ピンのハウジング（約 9）が通る 10


def _tb_slot_points():
    """センサーの線がカップの外面に沿って上がる溝の芯の、下端と上端（体の座標）。溝はカップの奥（カップの座標の +y・
    センサー基板の J1 の側）の外面に沿い、軸に平行。下端は組んだカップのいちばん下、上端はカップの縁の面。"""
    p = tb.P()
    yv = p.r_out + S.TB_BODY_GAP + TB_WIRE_SLOT[1] / 2
    return tb._vec_to_body(p, (0.0, yv, tb.lowest_z(p) - 1.0)), tb._vec_to_body(p, (0.0, yv, p.rim))


def _tb_tunnel_z():
    """翼の中を体へ向かう線のトンネルの芯の高さ（体の床に沿う線と同じ）。"""
    return FLOOR_TOP + pod_geom.CABLE[1] / 2


def wire_slot():
    """センサーの線の通り道（体の座標）。カップの奥の外面に沿う溝（軸に平行）＋翼の中を体の内側の壁ぎわの溝まで
    横に通るトンネル。幅は SH 7 ピンのハウジング（約 9）が通る TB_WIRE_SLOT[0]（組むとき差し込む側ごと通す）。"""
    p = tb.P()
    sw, sd = TB_WIRE_SLOT
    y0 = p.r_out + S.TB_BODY_GAP - 1.0
    slot = tb.to_body(Pos(0, y0 + (sd + 1.0) / 2, 0) * _zbox(sw, sd + 1.0, tb.lowest_z(p) - 2.0, p.rim + 4.0), p)
    (_, ys, _), (xr, _, _) = _tb_slot_points()[1], _tb_slot_points()[1]
    w, _ = plate_dims("right")
    cx = -(w / 2 + S.CASE_GAP - S.POD_CHANNEL_W / 2)
    zt = _tb_tunnel_z()
    tunnel = box(xr - sw / 2, ys - sw / 2, zt - 2.0, cx, ys + sw / 2, zt + 2.0)
    return slot + tunnel


def _zbox(w, d, z0, z1):
    return Pos(0, 0, (z0 + z1) / 2) * Box(w, d, z1 - z0)


def tb_route_points():
    """右のセンサーの線の芯の通り道（体の座標・折れ点）。カップの溝の下端 → 溝を軸に沿って縁の面まで → 翼の中の
    トンネルを体の内側の壁ぎわの溝（side_channel("right")）まで → 溝を奥へ → 本体基板の奥の縁と奥の棚の間の隙を
    J_ACC の前まで → プラグの前の、線を曲げる所（plug_boxes の 2 つめ）へ上がって入る。
    カップの中で J1 から溝の下までは TB_CABLE_IN_CUP で足す（route の外）。島の線（pod_geom.route_points）と同じ考え。

    2026-12-15: 玉を体の手前（y −84）から体の内側の角の外の翼へ移した（open-gaps #29）。線は手前の帯を通らず、
    翼の中のトンネルから直に壁ぎわの溝へ入る。"""
    lo, hi_pt = _tb_slot_points()
    zf = _tb_tunnel_z()
    w, h = plate_dims("right")
    wi, hi = w / 2 + S.CASE_GAP, h / 2 + S.CASE_GAP
    cx = -(wi - S.POD_CHANNEL_W / 2)                       # 壁ぎわの溝の真ん中
    pcb_y = h / 2 - S.PCB_INSET_Y                          # 本体基板の手前・奥の縁
    yo = (pcb_y + hi - S.LEDGE_W) / 2                      # 奥の隙の真ん中
    ax, _ = db_to_body("right", *db_board()["parts"]["J_ACC"])
    a = plug_boxes("right")[1]
    ys = hi_pt[1]
    return [lo, hi_pt, (hi_pt[0], ys, zf), (cx, ys, zf), (cx, yo, zf), (ax, yo, zf),
            (ax, a[1], (a[2] + a[5]) / 2)]


def tb_cable():
    """右のセンサーの線の束（体の中の、床に沿う区間）。検査で体・本体基板・FFC・プラグなどと当てる。"""
    return pod_geom.cable(tb_route_points()[1:])


def tb_cable_length():
    """右のセンサーの線に要る長さ（mm）: 道の長さ＋カップの中の分。"""
    p = tb_route_points()
    return S.TB_CABLE_IN_CUP + sum(math.dist(a, b) for a, b in zip(p, p[1:]))


def body_part(half):
    w, h = plate_dims(half)
    x0, y0, x1, y1 = body_rect(half)
    top = 0.0
    body = rounded_box(x0, y0, BODY_BOTTOM, x1, y1, top, 4.0)
    # 奥のコブは天井まで高い
    L = spine_layout(half)
    sp = L["spine"]
    body = body + rounded_box(x0, sp[1] - S.CASE_WALL, BODY_BOTTOM, x1, y1, sp[5] + S.FLOOR_T, 4.0)
    # 親指の張り出し
    if half == "left":
        ex0, ey0, ex1, ey1 = thumb_extension(half)
        # 角は 2.0: 天板の段（壁の内側 1.0）の角が 6.0 の丸みから外へ抜けないように（壁が 1.15 残る）
        body = body + rounded_box(ex0, ey0, BODY_BOTTOM, ex1, ey1 + 3.0, top, 2.0)
    # 中をくり抜く: プレートの下（棚を残す）
    wi, hi = w / 2 + S.CASE_GAP, h / 2 + S.CASE_GAP
    body = body - box(-wi, -hi, PLATE_BOTTOM, wi, hi, top + 1)                      # プレートが入る
    body = body - box(-wi + S.LEDGE_W, -hi + S.LEDGE_W, FLOOR_TOP, wi - S.LEDGE_W, hi - S.LEDGE_W, PLATE_BOTTOM + EPS)
    # コブの中。プレートの下の空間とは基板より下の高さだけでつなぐ（FFC の通り道。上は棚と壁を残す）
    body = body - box(sp[0], sp[1], sp[2], sp[3], sp[4], sp[5])
    body = body - box(sp[0], hi - S.LEDGE_W - EPS, sp[2], sp[3], sp[1] + EPS, PCB_TOP - S.PCB_T)
    # 子基板の前だけは子基板の下面まで開ける: J_ACC のプラグの頂（子基板の下面 −0.05）が、本体基板の高さで止めた
    # 通り道（上の行）の天井より 0.55 高い。本体基板はここまで来ない（基板の奥の縁は棚より手前）
    d = L["db"]
    body = body - box(d[0], hi - S.LEDGE_W - EPS, sp[2], d[3], sp[1] + EPS, d[2])
    o = LID_LAP
    body = body - box(sp[0] + o, sp[1] + o, sp[5] - 1, sp[3] - o, sp[4] - o, sp[5] + S.FLOOR_T + 1)  # 蓋の開口
    # 前の面は棚の下まで出す（sp[1] ちょうどだとボスの円柱と接して面が非多様体になった）
    body = body + box(sp[0] - EPS, hi - S.LEDGE_W - 2 * EPS, FLOOR_TOP - EPS, sp[3] + EPS, sp[4] + EPS, SPINE_FLOOR)
    for lx, ly in L["lid_screws"]:
        body = body + cyl(lx, ly, SPINE_FLOOR - EPS, sp[5] + EPS, 5.2) - cyl(lx, ly, sp[5] - 6.0, sp[5] + S.FLOOR_T + 1, S.M2_INSERT_D)
    # 子基板のボス（板の M2 の穴の真下。インサートを上から）
    d = L["db"]
    for cx, cy in db_holes(half):
        body = body + cyl(cx, cy, SPINE_FLOOR - EPS, d[2], DB_BOSS_D) \
            - cyl(cx, cy, d[2] - (S.TB_INSERT_L + S.TB_INSERT_EXTRA), d[2] + 1, S.M2_INSERT_D)
    # 奥の壁: USB の口（XIAO の中心）と電源スイッチの溝
    s = inner_sign(half)
    usb_x = xiao_x(half)
    usb_z = d[5] + 1.2 + 1.6                   # [暫定] 左右とも面実装: XIAO の板 1.2 の上に USB-C の中心（高さ 3.2 の半分）
    body = body - box(usb_x - 6.5, y1 - S.CASE_WALL - 1, usb_z - 4.0, usb_x + 6.5, y1 + 1, usb_z + 4.0)
    b = L["battery"]
    sw_x = (b[0] + b[3]) / 2 - s * 20.0
    body = body - box(sw_x - 2.2, y1 - S.CASE_WALL - 1, 1.0, sw_x + 2.2, y1 + 1, 5.0)
    # 親指の張り出しの中（体の中とつなぐ線の通り道を含む）
    if half == "left":
        # 島は上が開いた箱。天板はプレートから続く舌（pod_tab）で、島の壁の内側の段（POD_LAP）と体の手前の壁の
        # 上に載る。体の中とは線の溝（pod_slot）だけでつなぐ（棚とボスを残す。独立の見直し 2026-12-14）
        ix0, iy0, ix1, iy1 = pod_inner()
        Lp = S.POD_LAP
        body = body - box(ix0, iy0, FLOOR_TOP, ix1, iy1 + EPS, top + 1)
        body = body - box(ix0 - Lp, iy0 - Lp, -S.POD_TOP_T, ix1 + Lp, iy1 + EPS, top + 1)
        body = body - box(ix0 - Lp, iy1 - EPS, -S.POD_TOP_T, wi, -hi + EPS, top + 1)
        body = body - pod_slot() - side_channel()
        body = body + channel_rib()
    if half == "right":
        body = body - wire_slot() - side_channel("right") - wing_screw_holes()
        body = body + channel_rib("right")
    # プレートを留めるボス（棚から床まで）とインサートの下穴。くり抜きのあとに足す（島の通り道に削られない）
    for x, y in case_screws(half):
        body = body + cyl(x, y, FLOOR_TOP - EPS, PLATE_BOTTOM, S.CASE_BOSS_D)
        body = body - cyl(x, y, PLATE_BOTTOM - 5.0, PLATE_BOTTOM + 1, S.M2_INSERT_D)
    # 台と合わせる磁石の穴（底から）。電池の下と手前の縁の帯（基板の外）
    for mx, my in magnet_points(half):
        body = body - cyl(mx, my, BODY_BOTTOM - 1, BODY_BOTTOM + S.MAGNET[1] + 0.1, S.MAGNET[0] + 0.2)
        if my < 0:      # 手前の帯だけ当て板（コブの床は全体を SPINE_RAISE 上げてある）。基板の裏の部品の下端で止める
            body = body + cyl(mx, my, FLOOR_TOP - EPS, min(FLOOR_TOP + SPINE_RAISE, SOCKET_BOTTOM - 0.1), S.MAGNET[0] + 3.0)
    return body


def magnet_points(half):
    x0, y0, x1, y1 = body_rect(half)
    ym = -plate_dims(half)[1] / 2 + 2.5                 # 手前の縁の帯（プレートの縁の 2.5 内・基板の外）
    yr = (spine_layout(half)["spine"][1] + spine_layout(half)["spine"][4]) / 2
    xs = [x0 + 35, x1 - 35]
    front = xs           # 玉の受けは体の外の翼（tb_wing）にあり、体の底の下へは出ない（2026-12-15 まで右は避けていた）
    # 奥は電池の下（子基板のインサートの下穴と床の中で重ならない）
    b = spine_layout(half)["battery"]
    return [(x, ym) for x in front] + [(b[0] + 15.0, yr), (b[3] - 15.0, yr)]


def lid_part(half):
    x0, y0, x1, y1 = body_rect(half)
    sp = spine_layout(half)["spine"]
    # 蓋はコブの天板の上に載る（開口より LID_LAP − 0.2 だけ広い）。ネジ 2 本で天板の下のボスへ
    top = sp[5] + S.FLOOR_T
    o = LID_LAP
    lid = rounded_box(sp[0] + 0.2, sp[1] + 0.2, top + EPS, sp[3] - 0.2, sp[4] - 0.2, top + LID_T, 2.0)
    for lx, ly in spine_layout(half)["lid_screws"]:
        lid = lid - cyl(lx, ly, top - 1, top + LID_T + 1, S.M2_CLEAR_D)
    del o
    return lid


# ---------------------------------------------------------------------------
# テントの台（角度ごと）
# ---------------------------------------------------------------------------

def tent_profile(half, deg):
    """台の断面（机の座標: 外側の縁から内側へ u・上へ v）。体の底は (0, TENT_EDGE_H) を通って deg 傾いた直線。
    返り値: (外形, くり抜き)。くり抜きは壁 TENT_WALL を残す（手前の端は閉じ、奥は開ける。手前の端を下に
    立てて刷るので張り出しが無く、閉じた端が接地面になる）。"""
    x0, _, x1, _ = body_rect(half)
    B = x1 - x0
    t = math.radians(deg)
    c, s = math.cos(t), math.sin(t)
    h0, W = S.TENT_EDGE_H, S.TENT_WALL
    lt, lh = S.TENT_LIP

    def m(sb, hb):          # 体の座標（底に沿って sb・底から法線へ hb）→ 机
        return (sb * c - hb * s, h0 + sb * s + hb * c)

    a = m(-lt, (lt * s - h0) / c)       # つばの外の面と机の交点
    outline = [(a[0], 0.0), m(-lt, lh), m(0, lh), m(0, 0), m(B, 0), (m(B, 0)[0], 0.0)]

    def under(u):                       # 体の底から W 下がった線
        return h0 + u * math.tan(t) - W / c

    ub = m(B, 0)[0] - W
    ua = (W + 2.0 - h0 + W / c) / math.tan(t)
    hole = [(ua, W), (ub, W), (ub, under(ub)), (ua, under(ua))] if ub - ua > 5 else None
    return outline, hole


def tent_part(half, deg):
    x0, y0, x1, y1 = body_rect(half)
    outline, hole = tent_profile(half, deg)
    sgn, edge = (1.0, x0) if half == "left" else (-1.0, x1)

    def placed(pts):
        poly = Polygon(*[(edge + sgn * u, v) for u, v in pts], align=None)
        # 向きを明示する（多角形の回り方で面の法線が逆になり、くり抜きが反対へ伸びた）
        return Pos(0, y0, 0) * extrude(Plane.XZ * poly, amount=y1 - y0, dir=(0, 1, 0))

    part = placed(outline)
    if hole:
        # 手前の端は壁 TENT_WALL で閉じる: 立てて刷るときの接地面（ブリムを使わない）。奥の端は開けたまま
        part = part - Pos(0, y0 + S.TENT_WALL, 0) * extrude(
            Plane.XZ * Polygon(*[(edge + sgn * u, v) for u, v in hole], align=None),
            amount=y1 - y0 - S.TENT_WALL + 5, dir=(0, 1, 0))
    L = body_to_desk(half, deg)
    if half == "right":
        part = part - L * (tb.body_cutout() + wire_slot())      # 体の下へ出るカップと線の逃げ
    # 磁石の穴（体の底の穴と向かい合う）
    for mx, my in magnet_points(half):
        part = part - L * Pos(mx, my, BODY_BOTTOM - (S.MAGNET[1] + 0.1) / 2 + EPS) * Cylinder(
            (S.MAGNET[0] + 0.2) / 2, S.MAGNET[1] + 0.1)
    return part


def home_x(half):
    """ホーム段の手の中心の x（ホーム段のキーの x の平均。体の座標）。"""
    keys = P.pieces()[half]
    pos, _ = centered(keys)
    home = [p[0] for p, k in zip(pos, keys) if abs(p[1]) < 1e-6]
    return sum(home) / len(home)


def palm_part(half, deg):
    """手のひらの台（机の座標・体の外側の縁が x0/x1 にある姿。y は体の手前 5mm に置いた一例）。
    上面 = プレートの面の延長 + PALM_RISE。幅は外側の縁から手の中心を PALM_PAST_HAND 越えるまで。
    体に寄せたときに玉の受け（右）・親指の島（左）が来る**奥の内側の角だけ**を欠く（幅を切ると手の中心まで
    届かなかった。独立の見直し 2026-12-14）。中身ありの形にし、中の密度はスライサーの充填に任せる。"""
    x0, y0, x1, _ = body_rect(half)
    t = math.radians(deg)
    lift = (0 - BODY_BOTTOM + S.PALM_RISE) / math.cos(t)       # 体の底の線からプレートの面まで（鉛直）

    def top(u):
        return S.TENT_EDGE_H + u * math.tan(t) + lift

    W = (home_x(half) - x0 if half == "left" else x1 - home_x(half)) + S.PALM_PAST_HAND
    sgn, edge = (1.0, x0) if half == "left" else (-1.0, x1)
    gap = 5.0
    yb = y0 - gap - S.PALM_D
    poly = Polygon(*[(edge + sgn * u, v) for u, v in [(0, 0), (W, 0), (W, top(W)), (0, top(0))]], align=None)
    part = Pos(0, yb, 0) * extrude(Plane.XZ * poly, amount=S.PALM_D, dir=(0, 1, 0))
    # 欠き: 体の手前へ出る物の、台の高さより下の部分の外 3mm。台を体まで（gap → 0.5）寄せても当たらない
    ex0, ey0, ex1, ey1 = thumb_extension(half)
    front = (tb.body_cutout() + tb_wing()) if half == "right" else box(ex0, ey0, BODY_BOTTOM, ex1, ey1, 0)
    lb = ((body_to_desk(half, deg) * front) & box(x0 - 50, -300, -1, x1 + 50, 300, top(W) + 1)).bounding_box()
    ny = lb.min.Y - 3.0 - (gap - 0.5)
    if half == "left":
        part = part - box(lb.min.X - 3.0, ny, -1, x1 + 50, y0 + 1, 300)
    else:
        part = part - box(x0 - 50, ny, -1, lb.max.X + 3.0, y0 + 1, 300)
    return part


def palm_notch(half, deg):
    """欠いたあとに残る内側の部分の奥行（mm）。薄すぎると折れる（検査が 15 以上を見る）。"""
    bb = palm_part(half, deg).bounding_box()
    x0, y0, x1, _ = body_rect(half)
    W = (home_x(half) - x0 if half == "left" else x1 - home_x(half)) + S.PALM_PAST_HAND
    inner = x0 + W - 1.0 if half == "left" else x1 - W + 1.0
    probe = Pos(inner, (bb.min.Y + bb.max.Y) / 2, 0) * Box(0.5, 1000, 0.5)
    sl = palm_part(half, deg) & (Pos(0, 0, 1.0) * probe)
    return round(sl.bounding_box().max.Y - sl.bounding_box().min.Y, 1)


def body_to_desk(half, deg):
    """体の座標 → 机の座標の Location（外側の底の縁が机の外側の縁 (0, TENT_EDGE_H) に来る）。"""
    x0, y0, x1, y1 = body_rect(half)
    if half == "left":
        # 外側は −x。外側の底の縁 (x0, BODY_BOTTOM) を原点へ寄せ、y 軸まわりに −deg（内側 +x が上がる）
        return Pos(x0, 0, S.TENT_EDGE_H) * Rot(0, -deg, 0) * Pos(-x0, 0, -BODY_BOTTOM)
    return Pos(x1, 0, S.TENT_EDGE_H) * Rot(0, deg, 0) * Pos(-x1, 0, -BODY_BOTTOM)


# ---------------------------------------------------------------------------

def facts(half, deg=S.TENT_DEG):
    """形から読んだ数字（検査と報告が読む）。"""
    x0, y0, x1, y1 = body_rect(half)
    t = math.radians(deg)
    B = x1 - x0
    keys = P.pieces()[half]
    pos, _ = centered(keys)
    home = [p for p, k in zip(pos, keys) if abs(p[1]) < 1e-6]
    s = inner_sign(half)
    # ホーム段の中心（x の平均）の、机からの高さ（プレート上面）
    hx = sum(p[0] for p in home) / len(home)
    dist = (hx - x0) if half == "left" else (x1 - hx)          # 外側の縁から
    plate_h = S.TENT_EDGE_H + dist * math.sin(t) + (0 - BODY_BOTTOM) * math.cos(t)
    return dict(plate_w_h=plate_dims(half), body=(round(B, 2), round(y1 - y0, 2)),
                body_bottom=round(BODY_BOTTOM, 2), floor_top=round(FLOOR_TOP, 2),
                socket_bottom=round(SOCKET_BOTTOM, 2), tent_deg=deg,
                inner_edge_height=round(S.TENT_EDGE_H + B * math.sin(t), 1),
                ffc_x=round(xiao_x(half), 2),
                home_plate_height=round(plate_h, 1), antenna_to_battery=round(antenna_to_battery(half), 2),
                spine=spine_layout(half), palm_inner_depth=palm_notch(half, deg))


PRINT_DIR = BUILD / "hhkb_tented"     # tools/kb hhkb_tented slice が読む場所（刷る向きに置く）


def print_pose(name, part):
    """刷る向き。体・蓋は底を下（体の座標のまま）、プレートは上面を下。台は端（y の小さい側）を下に立てる:
    断面がそのまま床の形になり、張り出しが無い（くり抜きも縦の筒になる）。"""
    if name.startswith(("tent", "palm")):
        part = Rot(90, 0, 0) * part
    elif name == "plate":
        part = Rot(180, 0, 0) * part        # 柱が下へ出るので、上面をベッドに
    elif name == "wing":
        part = Rot(0, 90, 0) * part         # 体の外面に当たる平らな面（x = 体の内側の縁）をベッドに
    return Pos(0, 0, -part.bounding_box().min.Z) * part


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-stl", action="store_true")
    a = ap.parse_args(argv)
    OUT.mkdir(parents=True, exist_ok=True)
    report = {}
    for half in S.PIECES:
        report[half] = facts(half)
        if a.no_stl:
            continue
        parts = {"plate": plate_part(half), "body": body_part(half), "lid": lid_part(half)}
        if half == "right":
            parts["wing"] = tb_wing()
        for deg in S.TENT_SET:
            parts[f"tent{int(deg)}"] = tent_part(half, deg)
            parts[f"palm{int(deg)}"] = palm_part(half, deg)
        for name, part in parts.items():
            part = print_pose(name, part)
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
