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
