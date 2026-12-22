"""平均の手の親指（付け根 CMC・休めた先・内側へ回した先）。体の座標（プレートの面・y 0 = ホーム段・−y が手前）。

親指で使う部品（右の玉・左のクリックとホイール）の位置はここから導く（spec の「平均の手」の節・open-gaps #29）。
**標準ライブラリだけ**（基板の生成器 gen_pod.py・KiCad の Python 3.9 も読む）。

模型: 手はまっすぐ奥へ向け、中指をホーム段の HAND_MIDDLE_KEY に置く。親指は打鍵中の曲げ（THUMB_FLEX）で、
先をスペースの段の中心の y に置く。CMC の位置は Buchholz 1992 の係数、骨の長さも同じ。
"""

import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from foundry.project import load   # noqa: E402

P = load("hhkb_tented")
S = P.spec
U = 19.05


def share(project):
    """gen_case・gen_trackball と同じ spec を見る（検査の書き換えが両方に効くように）。"""
    global P, S
    P, S = project, project.spec


def inner(half):
    """内側（相手の半分の側）が +x なら 1。"""
    return 1.0 if half == "left" else -1.0


def reach():
    """CMC から休めた親指の先までの、プレートの面に沿った長さ（mm）。"""
    a = x = y = 0.0
    for k, d in zip(S.THUMB_SEG, (0.0, *S.THUMB_FLEX)):
        a += math.radians(d)
        x += k * S.HAND_L * math.cos(a)
        y += k * S.HAND_L * math.sin(a)
    return math.sqrt(x * x + y * y - S.THUMB_CMC_H ** 2)


def cmc(half):
    """親指の付け根（CMC）の (x, y)。"""
    from foundry.layout import centered
    keys = P.pieces()[half]
    pos, _ = centered(keys)
    mx = [p[0] for p, k in zip(pos, keys) if k.label == S.HAND_MIDDLE_KEY[half]]
    assert len(mx) == 1, (half, S.HAND_MIDDLE_KEY[half])
    tip_y = -2 * U                    # スペースの段の中心（ホーム段から 2 段手前）
    return mx[0] + inner(half) * S.THUMB_CMC[1] * S.HAND_B, tip_y - reach() * math.cos(math.radians(S.THUMB_YAW))


def arc(half, turn=0.0):
    """休めた親指の先を、CMC のまわりに内側へ turn 度回した所の (x, y)。turn 0 が休めた先。"""
    cx, cy = cmc(half)
    a = math.radians(S.THUMB_YAW + turn)
    return cx + inner(half) * reach() * math.sin(a), cy + reach() * math.cos(a)


def dist(half, xy):
    """CMC からの距離（プレートの面）。"""
    cx, cy = cmc(half)
    return math.hypot(xy[0] - cx, xy[1] - cy)



def desk_to_body(half, deg, v):
    """机の座標の向き → 体の座標の向き。体は内側（左は +x・右は −x）を deg 上げて机に置く（gen_case.to_desk と同じ回し方）。"""
    a = math.radians(deg if half == "left" else -deg)
    x, y, z = v
    return (x * math.cos(a) + z * math.sin(a), y, -x * math.sin(a) + z * math.cos(a))


def pcb_box(half):
    """本体基板（裏のソケットの下端まで）の箱 ((x0, y0, z0), (x1, y1, z1))（体の座標）。プレートの外形から HHKB の
    基板の内寄せ（PCB_INSET_*）を引く（gen_case と同じ導き方。ここは標準ライブラリだけなので foundry.layout から）。"""
    from foundry.layout import centered
    _, (kw, kh) = centered(P.pieces()[half])
    w, h = kw + 2 * S.PLATE_MARGIN_X, kh + 2 * S.PLATE_MARGIN_Y
    top = -S.PLATE_TO_PCB_TOP
    bottom = top - S.PCB_T - S.SOCKET_DROP
    return (-w / 2 + S.PCB_INSET_X, -h / 2 + S.PCB_INSET_Y, bottom), (w / 2 - S.PCB_INSET_X, h / 2 - S.PCB_INSET_Y, top)


def front_edge(half):
    """体の手前の上の縁（プレートの面 z 0）の y。"""
    from foundry.layout import centered
    _, (_, kh) = centered(P.pieces()[half])
    return -(kh / 2 + S.PLATE_MARGIN_Y + S.CASE_GAP + S.CASE_WALL)


def corner(half, deg):
    """手前の斜面の親指の部品（体の座標）: (斜面の上の点 q, 外向きの単位法線 n, 玉の中心 c)。決定記録 2026-12-23-thumb-front。
    斜面は手前の上の縁を通り、法線はキーの面から FRONT_EL_DEG 起きる。q は FRONT_AT（休めた親指の先から内側へ・縁から斜面に
    沿って下へ）。右の玉は斜面から TB_BALL_PROTRUDE 出る（c は q から面の下へ 半径 − 出る量）。左の角の基板は q に原点を置く
    （gen_case.pod_location）。体に付くので傾き deg によらない（deg は呼ぶ側の揃えのため）。"""
    du, down = S.FRONT_AT[half]
    n = _normal()
    e = math.radians(S.FRONT_EL_DEG)
    q = (arc(half, 0.0)[0] + inner(half) * du, front_edge(half) - down * math.sin(e), -down * math.cos(e))
    d = S.TB_BALL_D / 2 - S.TB_BALL_PROTRUDE
    return q, n, tuple(qi - d * ni for qi, ni in zip(q, n))


def _normal():
    """手前の斜面の外向きの法線（体の座標）。"""
    e = math.radians(S.FRONT_EL_DEG)
    return (0.0, -math.cos(e), math.sin(e))


def _frame(half, deg, n):
    up = desk_to_body(half, deg, (0.0, 0.0, 1.0))
    x = (up[1] * n[2] - up[2] * n[1], up[2] * n[0] - up[0] * n[2], up[0] * n[1] - up[1] * n[0])
    k = math.sqrt(sum(a * a for a in x))
    x = tuple(a / k for a in x)
    y = (n[1] * x[2] - n[2] * x[1], n[2] * x[0] - n[0] * x[2], n[0] * x[1] - n[1] * x[0])
    return x, y, n


def cup_frame(half, deg):
    """カップの座標の x・y・z 軸（体の座標の単位ベクトル）。z は斜面の法線、x は机で水平（机の上向き × 法線）、
    y は斜面の中で机に対して上向き（右手系）。"""
    return _frame(half, deg, _normal())
