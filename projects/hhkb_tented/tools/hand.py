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


def corner(half, deg, envelope=()):
    """角の面（体の座標）: (面の真ん中 q, 外向きの単位法線 n, 玉の中心 c)。玉の中心は休めた親指から Omnis の値をキーの面の
    座標で写し、法線は机の座標で Omnis と同じ向き（spec の OMNIS_*・決定記録 2026-12-15-monolith）。左は右と左右対称
    （ホイールとクリックの面）。玉は法線の向きへ TB_BALL_PROTRUDE 出る（面の真ん中は中心から n へ 半径 − 出る量）。
    本体基板は発注済みで削れないので、基板（裏のソケットまで）に当たる分だけ動かす:
      1. 角の面が基板の角を切るなら（傾きが小さいと法線がキーの面に沿って寝る: 28° で右 10.3 mm）、玉と面を法線の
         向きへ、基板が面の内 FACET_TO_PCB に入るまで出す
      2. 角の部品（envelope: 部品を包む点・カップの座標 = cup_frame の x・y・z）が基板の真下で、ソケットの下端から
         FLOOR_CLEAR より上へ来るなら（傾きが大きいと軸が下を向き、部品の底が上がる）、その分だけキーの面の奥へ沈める"""
    s = inner(half)
    tx, ty = arc(half, 0.0)
    du, dv, dw = S.OMNIS_BALL_FROM_THUMB
    c = (tx + s * du, ty + dv, dw)
    n = _normal(half, deg)
    d = S.TB_BALL_D / 2 - S.TB_BALL_PROTRUDE
    q = tuple(ci + d * ni for ci, ni in zip(c, n))
    lo, hi = pcb_box(half)
    out = max(sum(ni * (pi - qi) for ni, pi, qi in zip(n, (x, y, z), q))
              for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2]))
    k = max(0.0, out + S.FACET_TO_PCB)
    c = tuple(ci + k * ni for ci, ni in zip(c, n))
    ex, ey, _ = _frame(half, deg, n)
    g = S.FLOOR_CLEAR
    rise = [c[2] + e[0] * ex[2] + e[1] * ey[2] + e[2] * n[2] - (lo[2] - g) for e in envelope
            if lo[0] - g <= c[0] + e[0] * ex[0] + e[1] * ey[0] + e[2] * n[0] <= hi[0] + g
            and lo[1] - g <= c[1] + e[0] * ex[1] + e[1] * ey[1] + e[2] * n[1] <= hi[1] + g]
    sink = max([0.0] + rise)
    c = (c[0], c[1], c[2] - sink)
    return tuple(ci + d * ni for ci, ni in zip(c, n)), n, c


def _normal(half, deg):
    s = inner(half)
    yaw, elev = (math.radians(a) for a in S.OMNIS_FACET_YAW_ELEV)
    return desk_to_body(half, deg, (s * math.cos(elev) * math.cos(yaw), -math.cos(elev) * math.sin(yaw), math.sin(elev)))


def _frame(half, deg, n):
    up = desk_to_body(half, deg, (0.0, 0.0, 1.0))
    x = (up[1] * n[2] - up[2] * n[1], up[2] * n[0] - up[0] * n[2], up[0] * n[1] - up[1] * n[0])
    k = math.sqrt(sum(a * a for a in x))
    x = tuple(a / k for a in x)
    y = (n[1] * x[2] - n[2] * x[1], n[2] * x[0] - n[0] * x[2], n[0] * x[1] - n[1] * x[0])
    return x, y, n


def cup_frame(half, deg):
    """カップの座標の x・y・z 軸（体の座標の単位ベクトル）。z は角の面の法線、x は机で水平（机の上向き × 法線）、
    y は面の中で上向き（右手系）。机に対して決まるので、玉の重さはカップの座標でどの傾きでも同じ向き。"""
    return _frame(half, deg, _normal(half, deg))
