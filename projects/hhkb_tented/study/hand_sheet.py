"""手を置いて確かめる原寸の紙（A4 縦・左右 1 枚ずつ）。玉と左の翼の位置を、体を刷る前に確かめる。

    .venv/bin/python3 projects/hhkb_tented/study/hand_sheet.py   → build/hhkb_tented/hand_sheet_{left,right}.pdf

**倍率 100%（「用紙に合わせる」を切る）で刷り、100mm の物差しを定規で測ってから使う。**
描くのはプレートの面（傾けた面）に沿った長さ。キーキャップの上面・玉の頂・クリックの位置が実物と同じ所に来る。
"""

import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt                       # noqa: E402
from matplotlib.patches import Circle, Polygon, Rectangle   # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import gen_case as g                                  # noqa: E402

S = g.S
U = 19.05
A4 = (210.0, 297.0)


def sheet(half):
    fig = plt.figure(figsize=(A4[0] / 25.4, A4[1] / 25.4))
    ax = fig.add_axes([0, 0, 1, 1])
    x0, y0, x1, y1 = g.body_rect(half)
    ex = g.thumb_extension(half)
    cx = (x0 + x1) / 2
    cy = (min(y0, ex[1]) + y1) / 2
    ax.set_xlim(cx - A4[0] / 2, cx + A4[0] / 2)
    ax.set_ylim(cy - A4[1] / 2, cy + A4[1] / 2)
    ax.set_aspect("equal")
    ax.axis("off")
    ax.add_patch(Rectangle((x0, y0), x1 - x0, y1 - y0, fill=False, lw=0.8, ec="#555"))
    ax.add_patch(Rectangle((ex[0], ex[1]), ex[2] - ex[0], ex[3] - ex[1], fill=False, lw=0.8, ec="#555", ls="--"))
    keys = g.P.pieces()[half]
    pos, _ = g.centered(keys)
    for (x, y), k in zip(pos, keys):
        w = U * k.w_u - 1.0
        home = abs(y) < 1e-6
        ax.add_patch(Rectangle((x - w / 2, y - 9.0), w, 18.0, fill=home, fc="#e8f0ff", ec="#333", lw=0.6))
    hx = g.home_x(half)
    ax.plot([hx], [0], "+", color="#c00", ms=14, mew=1.2)
    ax.text(hx, 3, "手の中心（ホーム段）", ha="center", fontsize=7, color="#c00")
    if half == "right":
        bx, by, _ = g.tb.P().center
        ax.add_patch(Circle((bx, by), S.TB_BALL_D / 2, fill=True, fc="#fff3c4", ec="#a07800", lw=1.0))
        ax.plot([bx], [by], "+", color="#a07800", ms=10)
        ax.text(bx, by - 4, f"玉 φ{S.TB_BALL_D:g}\n中心 ({bx:g}, {by:g})", ha="center", va="top", fontsize=7)
    else:
        pg = g.pod_geom          # 左の翼: 親指の弧の上に左クリック・ホイール・右クリック（部品の向きに回す）
        for name in S.POD_ORDER:
            kx, ky, _ = pg.place(name)
            if name == "wheel":
                hw, hl = S.WHEEL_W / 2, pg.wheel_r()
                poly, label = pg.rect(name, -hw, -hl, hw, hl), "ホイール"
            else:
                poly, label = pg.rect(name, -9, -9, 9, 9), {"left_click": "左クリック", "right_click": "右クリック"}[name]
            ax.add_patch(Polygon(poly, closed=True, fill=True, fc="#fff3c4", ec="#a07800"))
            ax.text(kx, ky - 12, label, ha="center", va="top", fontsize=7)
    # 物差し 100mm（刷ったら定規で測る）
    sx, sy = cx - 50, cy - A4[1] / 2 + 12
    ax.plot([sx, sx + 100], [sy, sy], color="k", lw=1.2)
    for t in (0, 50, 100):
        ax.plot([sx + t, sx + t], [sy - 2, sy + 2], color="k", lw=1.0)
    ax.text(sx + 50, sy + 3, "100mm（倍率 100% で刷り、定規で測ってから使う）", ha="center", fontsize=8)
    ax.text(cx, cy + A4[1] / 2 - 8,
            f"hhkb_tented {'左' if half == 'left' else '右'}手・原寸（プレートの面に沿った長さ）\n"
            "手をホーム段に置き、親指が" + ("玉の頂に楽に乗るか" if half == "right" else "クリックとホイールに楽に届くか") + "を見る",
            ha="center", va="top", fontsize=9)
    out = g.BUILD / "hhkb_tented" / f"hand_sheet_{half}.pdf"
    fig.savefig(out)
    fig.savefig(out.with_suffix(".png"), dpi=60)
    plt.close(fig)
    print("描いた", out)


if __name__ == "__main__":
    plt.rcParams["font.family"] = ["Hiragino Sans", "sans-serif"]
    for half in S.PIECES:
        sheet(half)
