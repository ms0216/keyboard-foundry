"""左手の親指の島の、基板の外の形（エンコーダ・つまみ・口・差し込む側・線の通り道）。体の座標。

数字の関数（conn_y・mouth_y・knob_top・route_points・route_length）は**標準ライブラリだけ**で書く:
基板の生成器（gen_pod.py・KiCad の Python 3.9）も J_POD の位置をここから読む（同じ値を 2 か所に持たない）。
形（build123d）は関数の中で読む。
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from foundry.project import load   # noqa: E402

P = load("hhkb_tented")
S = P.spec        # gen_case は自分の spec をここへ入れ直す（検査の書き換えが両方に効くように）

# 高さ（gen_case と同じ導き方。gen_case は build123d を読むので、ここでは spec から直接）
PCB_TOP = -S.PLATE_TO_PCB_TOP
PCB_BOTTOM = PCB_TOP - S.PCB_T
SOCKET_BOTTOM = PCB_BOTTOM - S.SOCKET_DROP
FLOOR_TOP = SOCKET_BOTTOM - S.FLOOR_CLEAR

J_PAD_Y = 2.0          # KiCad の JST_SH_SM07B-SRSS-TB の足跡: 中心から信号のパッドの列まで（口の側）
J_PAD_HALF = 0.775     # 信号のパッドの長さ 1.55 の半分
EDGE = 0.3             # パッドの端と基板の外形の隙（JLC の銅と外形）
CABLE = (3.0, 1.6)     # 線 7 本（被覆 φ0.4〜0.8）を寝かせた束の幅・厚み（検査で通す角棒）


def share(project):
    """gen_case と同じ spec を見る（別々に load すると、片方を書き換えた検査がもう片方に効かない）。"""
    global P, S
    P, S = project, project.spec


def conn_y():
    """J_POD の中心の y。口の側の信号のパッドの端を、基板の奥の縁から EDGE 内に置く。"""
    return S.POD_PCB[3] - EDGE - J_PAD_HALF - J_PAD_Y


def mouth_y():
    """J_POD の口（差し込む面）の y。JST の SH の横向きは、口が信号の足の側にある。"""
    return conn_y() + J_PAD_Y


def knob_top():
    """つまみの上面の高さ（プレートの上面から）= 基板の上面 + 軸の先（取付面から）+ つまみが軸の先より出る量。"""
    return PCB_TOP + S.ENC_SHAFT[1] + S.KNOB_OVER_SHAFT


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
    db_to_body）。仮の値を spec に持たない（2026-12-14 に共通の子基板の位置が決まり、[暫定] を外した）。"""
    import gen_case as g      # gen_case が先にこのモジュールを読むので、呼ばれる時には読み終わっている
    ax, _ = g.db_to_body("left", *g.db_board()["parts"]["J_ACC"])
    return ax, g.spine_layout("left")["db"][1]


def route_points():
    """線の芯の通り道（体の座標・折れ点）。島の口の差し込む側の後ろ → 体の手前の帯の床 → 内側の壁ぎわの溝 →
    本体基板の奥の縁と奥の棚の間の隙（幅 3.35）へ折れる → FFC の手前で上がり、FFC とプラグの上（子基板の裏の高さ）
    を越える → 子基板の口のプラグの前の、線を曲げる所（gen_case.plug_boxes の 2 つめ）へ下りて入る。

    コブの床の上は FFC（子基板の J_MAIN から本体基板へ）が塞いでいて、J_ACC は FFC の向こう（内側）にある。
    だから床を這わずに、FFC の上を越える（2026-12-14。床を這わせた道は FFC とプラグに 30・16mm³ 食い込んでいた）。"""
    import gen_case as g
    xa, wi = channel_x()
    cx = (xa + wi) / 2
    cw, ct = CABLE
    zf = FLOOR_TOP + ct / 2
    back = _plate_half()[1] + S.CASE_GAP - S.LEDGE_W      # 奥の棚の内面
    pcb_back = _plate_half()[1] - S.PCB_INSET_Y            # 本体基板の奥の縁（基板と裏の部品はここまで）
    yo = (pcb_back + back) / 2                             # 隙の真ん中（線の束の幅 3.0 が両側に 0.18 ずつ残る）
    d = g.spine_layout("left")["db"]
    zo = d[2] + ct / 2 + 0.05                              # 子基板の裏の高さ（プラグの上・FFC の上）に線の下面
    jx = S.MAIN_JDB_KICAD["left"][0] - 150.0
    mx = g.db_jmain_x("left")
    x_up = max(jx, mx) + 3.25 + cw / 2 + 0.3                # FFC（幅 6.5）の外側で上がる
    a = g.plug_boxes("left")[1]                            # プラグの前の、線を曲げる所
    plug_back = mouth_y() + S.POD_PLUG_ROOM
    dbx, _ = db_end()
    return [(S.POD_CONN_X, plug_back, PCB_BOTTOM - S.SH_HEADER[2] / 2), (S.POD_CONN_X, plug_back + 1.0, zf),
            (cx, plug_back + 1.0, zf), (cx, yo, zf), (x_up, yo, zf), (x_up, yo, zo), (dbx, yo, zo),
            (dbx, a[1], (a[2] + a[5]) / 2)]


def route_length():
    p = route_points()
    return sum(((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2) ** 0.5 for a, b in zip(p, p[1:]))


# ---------------------------------------------------------------------------
# 形（build123d）
# ---------------------------------------------------------------------------

def _box(x0, y0, z0, x1, y1, z1):
    from build123d import Box, Pos
    return Pos((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2) * Box(abs(x1 - x0), abs(y1 - y0), abs(z1 - z0))


def _cyl(x, y, z0, z1, d):
    from build123d import Cylinder, Pos
    return Pos(x, y, (z0 + z1) / 2) * Cylinder(d / 2, z1 - z0)


def encoder(at):
    """本体・軸受け・軸・取付面の下へ出る足と爪（TOP-UP の図面 EC12PSD-010）。"""
    x, y = at
    w, d, h = S.ENC_BODY
    e = 0.01
    body = _box(x - w / 2, y - d / 2, PCB_TOP + e, x + w / 2, y + d / 2, PCB_TOP + h)
    body = body + _cyl(x, y, PCB_TOP + h - e, PCB_TOP + h + S.ENC_BUSH[1], S.ENC_BUSH[0])
    body = body + _cyl(x, y, PCB_TOP + h + S.ENC_BUSH[1] - e, PCB_TOP + S.ENC_SHAFT[1], S.ENC_SHAFT[0])
    # 足と爪の先（板の下）: 2 列の足と爪を包む箱
    body = body + _box(x - 7.0, y - 8.1, PCB_TOP - S.ENC_PIN_LEN, x + 7.0, y + 8.1, PCB_BOTTOM - e)
    return body


def knob(at):
    x, y = at
    t = knob_top()
    return _cyl(x, y, t - S.KNOB[1], t, S.KNOB[0])


def header():
    """J_POD の箱（裏・幅 SH_HEADER[0]・奥行 4.25・高さ 2.9。固定の金具の分 0.4 ずつ広く見込む）。"""
    w, dp, h = S.SH_HEADER
    m = mouth_y()
    return _box(S.POD_CONN_X - w / 2 - 0.4, m - dp, PCB_BOTTOM - h, S.POD_CONN_X + w / 2 + 0.4, m, PCB_BOTTOM - 0.01)


def plug():
    """差し込む側と線の根元が占める所（口の前 POD_PLUG_ROOM・幅 SH_PLUG[0]・厚み SH_PLUG[2]）。"""
    w, _l, t = S.SH_PLUG
    h = S.SH_HEADER[2]
    zc = PCB_BOTTOM - h / 2
    m = mouth_y()
    return _box(S.POD_CONN_X - w / 2, m + 0.01, zc - t / 2, S.POD_CONN_X + w / 2, m + S.POD_PLUG_ROOM, zc + t / 2)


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
