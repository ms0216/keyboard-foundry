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
                       export_stl, fillet)  # noqa: F401

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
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
    return (-w / 2 - o, -h / 2 - o, w / 2 + o, h / 2 + S.CASE_GAP + S.CASE_WALL + S.SPINE_D + S.CASE_WALL)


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


def side_channel():
    """体の内側の壁ぎわの線の溝（手前の棚の内面から奥の棚の内面まで）。本体基板の縁と壁の間の 1.0 に、
    棚の下を削って幅 POD_CHANNEL_W にする。天井は 45°（壁ぎわが低い）で、支え無しで刷れる。"""
    w, h = plate_dims("left")
    wi, hi = w / 2 + S.CASE_GAP, h / 2 + S.CASE_GAP
    hw, hin = S.POD_CHANNEL_H
    xa = wi - S.POD_CHANNEL_W
    pts = [(xa, FLOOR_TOP), (wi + EPS, FLOOR_TOP), (wi + EPS, FLOOR_TOP + hw),
           (wi - S.LEDGE_W, FLOOR_TOP + hin), (xa, FLOOR_TOP + hin)]
    y0, y1 = -hi + S.LEDGE_W - EPS, hi - S.LEDGE_W + EPS
    poly = Polygon(*pts, align=None)
    return Pos(0, y0, 0) * extrude(Plane.XZ * poly, amount=y1 - y0, dir=(0, 1, 0))


POD_RIB = (0.5, 0.9)   # 溝の内側の縁の低い堤（幅・床からの高さ）。本体基板の下（ソケットの下端の 0.1 下まで）で線を溝に留める


def channel_rib():
    w, h = plate_dims("left")
    wi, hi = w / 2 + S.CASE_GAP, h / 2 + S.CASE_GAP
    xa = wi - S.POD_CHANNEL_W
    return box(xa - POD_RIB[0], -hi + S.LEDGE_W + 3.0, FLOOR_TOP - EPS, xa, hi - S.LEDGE_W - 3.0, FLOOR_TOP + POD_RIB[1])


# ---------------------------------------------------------------------------
# 奥のコブの中身の配置（電池・子基板・USB・電源スイッチ）
# ---------------------------------------------------------------------------

def spine_layout(half):
    """{名前: (x0, y0, z0, x1, y1, z1)}。電池は外側、子基板は内側の壁ぎわ（アンテナを電池から離す）。"""
    w, h = plate_dims(half)
    s = inner_sign(half)
    y0 = h / 2 + S.CASE_GAP + S.CASE_WALL      # コブの内側の手前端（プレートの奥の縁の後ろに壁 1 枚）
    y1 = y0 + S.SPINE_D
    wall_in = w / 2 + S.CASE_GAP               # 左右の壁の内面の |x|
    bl, bw, bh = S.BATT_BOX
    bx_out = -s * (wall_in - S.BATT_WIRE_ROOM)            # 電池の外側の端
    bx_in = bx_out + s * bl
    by = (y0 + y1) / 2
    batt = (min(bx_out, bx_in), by - bw / 2, SPINE_FLOOR, max(bx_out, bx_in), by + bw / 2, SPINE_FLOOR + bh)
    dw, dl = S.DB_SIZE[half]
    dx_in = s * (wall_in - S.DB_FROM_INNER_WALL)
    dx_out = dx_in - s * dw
    db_y1 = y1 - 2.0                           # USB の出 2.0 を奥の壁の内面まで
    db_z0 = SPINE_FLOOR + S.DB_BOSS_H
    db = (min(dx_in, dx_out), db_y1 - dl, db_z0, max(dx_in, dx_out), db_y1, db_z0 + S.PCB_T)
    # 蓋のネジ: 手前の帯（電池の前）の外側の端と、電池と子基板の間
    lid_screws = [(bx_out + s * 3.5, y0 + 4.0), ((bx_in + dx_out) / 2, y0 + 4.0)]
    return {"spine": (-wall_in, y0, FLOOR_TOP, wall_in, y1, S.SPINE_TOP_IN), "battery": batt, "db": db,
            "lid_screws": lid_screws}


DB_BOSS_D = 5.6     # HHKB の DB_BOSS_D（インサート φ3.2 の周りに 1.2）


def db_holes(half):
    """子基板の M2 の穴（体の座標）。右は発注する板のファイルから読む。"""
    if half == "left":
        holes = S.DB_HOLES_LEFT_KICAD
    else:
        text = (P.root / "pcb" / "db_right.kicad_pcb").read_text()
        holes = [(float(x), float(y)) for x, y in
                 re.findall(r'\(footprint "MountingHole[^"]*"\s*\(layer "[^"]+"\)\s*\(uuid "[^"]+"\)\s*\(at ([\d.]+) ([\d.]+)', text)]
    ox, oy = S.DB_CORNER_KICAD[half]
    d = spine_layout(half)["db"]
    return [(d[0] + (kx - ox), d[4] - (ky - oy)) for kx, ky in holes]


def xiao_x(half):
    """XIAO の中心（＝子基板の FFC の口）の x。"""
    s = inner_sign(half)
    wall_in = plate_dims(half)[0] / 2 + S.CASE_GAP
    return s * (wall_in - S.DB_FROM_INNER_WALL - S.DB_XIAO_FROM_INNER[half])


def antenna_to_battery(half):
    """XIAO のアンテナの端（子基板の手前の端の近く）と電池の箱の x の隙（下限の検査に使う）。"""
    L = spine_layout(half)
    b, d = L["battery"], L["db"]
    return b[0] - d[3] if half == "right" else d[0] - b[3]


# ---------------------------------------------------------------------------
# 体（トレイ＋コブ＋親指の張り出し）
# ---------------------------------------------------------------------------

def thumb_extension(half):
    """親指の張り出しの外形 (x0, y0, x1, y1)。右は玉の受け（カップの外形＋壁と、体の側のインサート 3 個を
    包む）、左はクリックとダイヤルの島。"""
    if half == "left":
        return S.THUMB_POD["left"]["rect"]
    bx, by, _ = S.TB_BALL_CENTER
    r = tb.P().r_out + S.TB_BODY_GAP + S.CASE_WALL
    xs = [bx - r, bx + r] + [q["pos"][0] + sg * TB_BOSS_R for q in tb.body_insert_points() for sg in (-1, 1)]
    ys = [by - r] + [q["pos"][1] - TB_BOSS_R for q in tb.body_insert_points()]
    return (min(xs), min(ys), max(xs), -plate_dims(half)[1] / 2)


TB_BOSS_R = 4.5        # 体の側のインサート（φ3.2）の周りに残す肉の半径（壁 2.9）
TB_WIRE_SLOT = (10.0, 4.0)  # センサーの線（JST SH 7 本）をカップの奥から体の中へ通す溝（幅・カップの外面から奥へ）。
                            # 幅は SH 7 ピンのハウジング（約 9）が通る 10


def wire_slot():
    """センサーの線の溝（体の座標）。カップの奥の外面に沿って、組んだカップのいちばん下から体の床の上まで。
    体と**台の両方**から引く（体にだけ開けていて、台の天板が線を 0.3mm の隙で挟んでいた。独立の見直し 2026-12-14）。"""
    bx, by, _ = S.TB_BALL_CENTER
    sw, sd = TB_WIRE_SLOT
    yb = by + tb.P().r_out + S.TB_BODY_GAP
    low = tb.body_cutout().bounding_box().min.Z
    hi = plate_dims("right")[1] / 2 + S.CASE_GAP
    return box(bx - sw / 2, yb - 1.0, low, bx + sw / 2, max(yb + sd, -hi + S.LEDGE_W + 1), FLOOR_TOP + 2.0)


def tb_seat_z():
    """カップの耳が当たる体の座面の z（体の座標）。"""
    return min(q["pos"][2] for q in tb.body_insert_points())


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
    ex0, ey0, ex1, ey1 = thumb_extension(half)
    # 左の角は 2.0: 天板の段（壁の内側 1.0）の角が 6.0 の丸みから外へ抜けないように（壁が 1.15 残る）
    body = body + rounded_box(ex0, ey0, BODY_BOTTOM, ex1, ey1 + 3.0, top, 12.0 if half == "right" else 2.0)
    # 中をくり抜く: プレートの下（棚を残す）
    wi, hi = w / 2 + S.CASE_GAP, h / 2 + S.CASE_GAP
    body = body - box(-wi, -hi, PLATE_BOTTOM, wi, hi, top + 1)                      # プレートが入る
    body = body - box(-wi + S.LEDGE_W, -hi + S.LEDGE_W, FLOOR_TOP, wi - S.LEDGE_W, hi - S.LEDGE_W, PLATE_BOTTOM + EPS)
    # コブの中。プレートの下の空間とは基板より下の高さだけでつなぐ（FFC の通り道。上は棚と壁を残す）
    body = body - box(sp[0], sp[1], sp[2], sp[3], sp[4], sp[5])
    body = body - box(sp[0], hi - S.LEDGE_W - EPS, sp[2], sp[3], sp[1] + EPS, PCB_TOP - S.PCB_T)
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
    usb_z = d[5] + (1.2 + 1.6 if half == "right" else 8.5 + 2.0 + 2.3)   # [暫定] 右は面実装、左はソケット（HHKB）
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
        body = body - tb.body_cutout() - wire_slot()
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
    if half == "right":
        # 手前の内側の磁石は、体の下へ出るカップ（と台の切り欠き）を避けて中ほどへ
        bx = S.TB_BALL_CENTER[0]
        keep = tb.P().r_out + S.TB_BODY_GAP + S.MAGNET[0] / 2 + 3.0 + TB_WIRE_SLOT[0] / 2
        front = [bx + keep if abs(x - bx) < keep else x for x in xs]
    else:
        front = xs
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
    front = tb.body_cutout() if half == "right" else box(ex0, ey0, BODY_BOTTOM, ex1, ey1, 0)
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
