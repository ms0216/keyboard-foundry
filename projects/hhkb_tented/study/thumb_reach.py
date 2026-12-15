"""親指の付け根（CMC）の位置と、親指が楽に届く範囲を、平均の手で計算して絵にする（判断材料・検査ではない）。

    .venv/bin/python3 projects/hhkb_tented/study/thumb_reach.py   → build/hhkb_tented/thumb_reach.png

座標は体の座標（プレートの面・mm。y 0 = ホーム段、−y が手前）。手はまっすぐ奥へ向け、中指をホーム段のキーに置く。
値の出所（外の事実）:
  - 手の長さ 182.9・手の幅 83.1: 産総研 日本人の手の寸法 L02（手首のしわ〜中指の先）・B03（男性 50%）
    https://www.airc.aist.go.jp/dhrt/hand/data/L.pdf ・ B.pdf
  - 親指の骨の長さと CMC の位置の係数: Buchholz, Armstrong & Goldstein 1992（Ergonomics 35:261）。
    AnyBody の HandSeg.any と OpenBionics の setParametricModel.m の写しが一致
  - 打鍵中の親指の曲げ: Baker ら 2007（Clin Biomech 22:34）Fig. 4a の読み（MP 約 4°・IP 約 16°。左右の中間）
  - 楽に押せる CMC からの距離 87〜106mm・付け根の近くが最も悪い: Trudeau ら 2012（J Biomech）
推定（外の事実が無い）: CMC の高さはスペースのキーキャップの上面より 25mm 上（15〜35 で水平の長さは ±3mm しか
変わらない）・親指は手の軸から内側へ 15° 向く（スペースの上に先が来る角度の範囲 10〜17° の中）。
"""

import math
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt                       # noqa: E402
from matplotlib.patches import Circle, Rectangle, Wedge   # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import gen_case as g                                  # noqa: E402

plt.rcParams["font.family"] = ["Hiragino Sans", "sans-serif"]
S = g.S
U = 19.05
HL, HB = 182.9, 83.1
SEG = [0.251 * HL, 0.196 * HL, 0.158 * HL]           # 中手骨・基節骨・末節骨（関節の中心どうし）
MP, IP = 4.0, 16.0
CMC_H = 25.0
THUMB_YAW = 15.0
BAND = (87.0, 106.0)
MIDDLE = {"left": "D", "right": "K"}


def chord():
    a = 0.0
    x = y = 0.0
    for L, d in zip(SEG, (0.0, MP, IP)):
        a += math.radians(d)
        x += L * math.cos(a)
        y += L * math.sin(a)
    return math.hypot(x, y)


def hand(half):
    """(CMC, 親指の先) の (x, y)。中指をホーム段のキーに・親指の先をスペースの段の y に置く。"""
    keys = g.P.pieces()[half]
    pos, _ = g.centered(keys)
    mx = [p[0] for p, k in zip(pos, keys) if k.label == MIDDLE[half]][0]
    s = g.inner_sign(half)
    flat = math.sqrt(chord() ** 2 - CMC_H ** 2)
    tip_y = -2 * U
    cx = mx + s * 0.196 * HB
    cy = tip_y - flat * math.cos(math.radians(THUMB_YAW))
    tip = (cx + s * flat * math.sin(math.radians(THUMB_YAW)), tip_y)
    return (cx, cy), tip, flat


PROPOSE = (12.0, 22.0, 32.0)   # 休めた位置から CMC のまわりに親指を内側へ回す角（ボタンの間隔 約 19mm ≒ 10°）


def arc(half, phi):
    """休めた親指の先を、CMC のまわりに内側へ phi 度回した所。"""
    (cx, cy), _tip, flat = hand(half)
    a = math.radians(THUMB_YAW + phi)
    return (cx + g.inner_sign(half) * flat * math.sin(a), cy + flat * math.cos(a))


def current(half):
    """いまの部品の、親指が触れる所（体の座標）。"""
    if half == "left":
        names = {"left_click": "左クリック", "wheel": "ホイール", "right_click": "右クリック"}
        return {names[n]: g.pod_geom.place(n)[:2] for n in S.POD_ORDER}
    bx, by, _ = g.tb.P().center
    # 玉の頂（傾き 0 なのでプレートの法線の上＝中心の真上）と、親指が当たりそうな奥側 40° の所
    r = S.TB_BALL_D / 2
    return {"玉の頂": (bx, by), "玉の奥側 40°": (bx, by + r * math.sin(math.radians(40)))}


def draw(ax, half):
    keys = g.P.pieces()[half]
    pos, _ = g.centered(keys)
    x0, y0, x1, y1 = g.body_rect(half)
    ax.add_patch(Rectangle((x0, y0), x1 - x0, y1 - y0, fill=False, ec="#999", lw=0.8))
    for p, k in zip(pos, keys):
        w = k.w_u * U - 1.0
        fc = "#dbe8f5" if "Space" in k.label else "#f2f2f2"
        ax.add_patch(Rectangle((p[0] - w / 2, p[1] - U / 2 + 0.5), w, U - 1.0, fc=fc, ec="#bbb", lw=0.6))
    (cx, cy), tip, flat = hand(half)
    s = g.inner_sign(half)
    ax.add_patch(Wedge((cx, cy), BAND[1], 0 if half == "left" else 90, 90 if half == "left" else 180,
                       width=BAND[1] - BAND[0], fc="#c8e6c9", ec="none", alpha=0.7))
    w, h = g.plate_dims(half)
    ax.add_patch(Rectangle((-w / 2 + S.PCB_INSET_X, -h / 2 + S.PCB_INSET_Y), w - 2 * S.PCB_INSET_X, h - 2 * S.PCB_INSET_Y,
                           fill=False, ec="#2e7d32", lw=1.2, ls=":"))
    for k, phi in enumerate(PROPOSE):
        q = arc(half, phi)
        ax.plot(*q, "*", color="#1565c0", ms=13)
        ax.annotate(f"案 {k + 1}（親指を {phi:g}° 内へ）", q, (q[0] + s * 6, q[1] + 4 - 9 * k), fontsize=7.5, color="#1565c0")
    ax.plot([cx, tip[0]], [cy, tip[1]], color="#e53935", lw=3)
    ax.plot(*tip, "o", color="#e53935")
    ax.plot(cx, cy, "o", color="#6a1b9a", ms=9)
    ax.annotate(f"親指の付け根（CMC）\n({cx:.0f}, {cy:.0f})", (cx, cy), (cx - s * 60, cy - 12), fontsize=8,
                arrowprops=dict(arrowstyle="->", lw=0.6))
    ax.annotate("休めた親指の先\n（スペースの上）", tip, (tip[0] + s * 18, tip[1] + 28), fontsize=8, color="#c62828",
                arrowprops=dict(arrowstyle="->", lw=0.6, color="#c62828"))
    for name, (x, y) in current(half).items():
        d = math.hypot(x - cx, y - cy)
        ax.plot(x, y, "s", color="#37474f", ms=7)
        ax.annotate(f"いま: {name}\n付け根から {d:.0f}mm", (x, y), (x - s * 8, y - 22), fontsize=7.5)
    if half == "right":
        bx, by, _ = g.tb.P().center
        ax.add_patch(Circle((bx, by), S.TB_BALL_D / 2, fill=False, ec="#37474f", ls="--"))
    ax.set_aspect("equal")
    ax.set_xlim(min(x0, cx - 110) - 10, max(x1, cx + 110) + 10)
    ax.set_ylim(cy - 20, 60)
    ax.set_title(f"{'左' if half == 'left' else '右'}手（上から・プレートの面）", fontsize=11)
    ax.grid(alpha=0.25)


def main():
    fig, axs = plt.subplots(1, 2, figsize=(16, 9))
    for ax, half in zip(axs, ("left", "right")):
        draw(ax, half)
    fig.suptitle("緑の帯 = 親指の付け根から 87〜106mm（楽に押せる距離・Trudeau 2012）。"
                 "これより付け根に近いと親指を深く曲げる（最も成績が悪い）。点線の緑 = 本体基板（下に何も置けない）\n"
                 f"平均の手（産総研 男性 50%: 手の長さ {HL}・手の幅 {HB}）・親指の骨の長さは Buchholz 1992", fontsize=11)
    fig.tight_layout()
    out = g.BUILD / "hhkb_tented" / "thumb_reach.png"
    fig.savefig(out, dpi=100)
    for half in ("left", "right"):
        c, tip, flat = hand(half)
        print(half, "CMC", [round(v, 1) for v in c], "tip", [round(v, 1) for v in tip], "flat", round(flat, 1),
              {k: round(math.hypot(x - c[0], y - c[1]), 1) for k, (x, y) in current(half).items()})
    print("描いた", out)


if __name__ == "__main__":
    main()
