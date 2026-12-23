"""刷る前に手元の HHKB 分割機で届きやすさを試すための、目印の位置と絵（docs/try-before-print.md が使う）。

親指の部品は体に付いていて傾きによらない（hand.corner）ので、キーの面を水平に置いた HHKB の手前に、
高さをそろえた箱を置いて印を付ければ、刷る形と同じ位置関係になる。

    .venv/bin/python3 projects/hhkb_tented/study/tryout.py     # 表と build/hhkb_tented/tryout.png
"""

import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / "projects/hhkb_tented/tools")]
import gen_trackball as tb   # noqa: E402
import hand                  # noqa: E402
import pod_geom as pg        # noqa: E402
from foundry.layout import centered   # noqa: E402

S = hand.S
HOME = {"left": "F", "right": "J"}
NAMES = {"left_click": "左クリック", "wheel": "ホイール", "right_click": "右クリック", "ball": "玉"}


def keys(half):
    ks = hand.P.pieces()[half]
    return list(zip(ks, centered(ks)[0]))


def home(half):
    return next(p for k, p in keys(half) if k.label == HOME[half])


def touch():
    """親指が下りて触る玉の面の点（外へ出た帽子のうち、休めた親指の先に最も近い点・体の座標）。"""
    _, n, c = hand.corner("right", 0.0)
    r = S.TB_BALL_D / 2
    v = [a - b for a, b in zip((*hand.arc("right"), S.KEYCAP_Z[1]), c)]
    k = math.hypot(*v)
    v = [a / k for a in v]
    cos_cap, dot = (r - S.TB_BALL_PROTRUDE) / r, sum(a * b for a, b in zip(v, n))
    if dot < cos_cap:            # 帽子の外を向くので、縁の上の最も近い点へ
        t = [a - dot * b for a, b in zip(v, n)]
        k = math.hypot(*t)
        sin_cap = math.sqrt(1 - cos_cap ** 2)
        v = [cos_cap * b + sin_cap * a / k for a, b in zip(t, n)]
    return tuple(a + r * b for a, b in zip(c, v))


def spots(half):
    """部品 → 親指が触る点（体の座標）。左は面の座標（pod_geom）でキャップ・ホイールの上面。"""
    if half == "right":
        return {"ball": touch()}
    q, n, _ = hand.corner("left", 0.0)
    y = (0.0, -n[2], n[1])      # 面の +y（斜面の下）: x 軸 (−1,0,0) と法線の外積
    out = {}
    for name in S.POD_AT:
        px, py = pg.place(name)[:2]
        out[name] = tuple(a + S.KEYCAP_Z[1] * b + py * c for a, b, c in zip(q, n, y))
        out[name] = (out[name][0] - px, *out[name][1:])
    return out


def marks(half):
    """部品 → (内側へ, 手前へ, 下へ)（F・J のキーの上面の真ん中から・mm）。"""
    hx, hy = home(half)
    return {k: (hand.inner(half) * (p[0] - hx), hy - p[1], S.KEYCAP_Z[1] - p[2]) for k, p in spots(half).items()}


def draw(path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Rectangle
    tb._font(plt)
    fig, axes = plt.subplots(1, 2, figsize=(15, 6.6))
    for ax, half in zip(axes, ("left", "right")):
        hx, hy = home(half)
        edge = hand.front_edge(half)
        ax.add_patch(Rectangle((-100, edge - 50), 200, 49, fc="#f3e3c3", ec="#a98b4f"))
        for k, (x, y) in keys(half):
            w, h = k.w_mm - 1, k.h_mm - 1
            on = k.label == HOME[half]
            ax.add_patch(Rectangle((x - w / 2, y - h / 2), w, h, fc="#ffd166" if on else "#eeeeee", ec="#999999"))
            if on:
                ax.text(x, y, k.label, ha="center", va="center", fontsize=15)
        m = marks(half)
        down = next(iter(m.values()))[2]
        ax.text(-98, edge - 47, f"箱（上の面が {HOME[half]} のキーの上面より {down:.0f} mm 低い）", ha="left", fontsize=13, color="#7a5f25")
        for name, (a, b, z) in m.items():
            x, y = hx + hand.inner(half) * a, hy - b
            ax.plot(x, y, "o", ms=17, color="#d62828")
            side = "右" if x > hx else "左"
            up = name in ("wheel", "left_click")     # 右クリックは左クリックのすぐ下なので、上の段は上に書く
            ax.text(x, y + (4.5 if up else -4.5), f"{NAMES[name]}\n{side}へ {abs(x - hx):.0f}" + (f"\n（箱の面より {z - down:.0f} 低い）" if z - down > 1 else ""), ha="center",
                    va="bottom" if up else "top", fontsize=11.5)
        b = next(iter(m.values()))[1]
        ax.plot([hx, hx], [hy - 9, hy - b], "--", color="#1d6fb8")
        ax.annotate("", (hx + (24 if half == "right" else -24), hy), (hx + (24 if half == "right" else -24), hy - b),
                    arrowprops={"arrowstyle": "<->", "color": "#1d6fb8", "lw": 2})
        ax.text(hx + (27 if half == "right" else -27), hy - b / 2, f"手前へ {b:.0f}", color="#1d6fb8", fontsize=14,
                ha="left" if half == "right" else "right", bbox={"fc": "white", "ec": "none"})
        ax.set_title({"left": "左手側", "right": "右手側"}[half] + "（真上から・手前が下・単位 mm）", fontsize=15)
        ax.set_xlim(-102, 102)
        ax.set_ylim(edge - 53, 53)
        ax.set_aspect("equal")
        ax.axis("off")
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=110)


if __name__ == "__main__":
    for h in HOME:
        for name, (a, b, c) in marks(h).items():
            print(f"{h:5} {NAMES[name]:6} {HOME[h]} から 内側へ {a:5.1f}・手前へ {b:5.1f}・下へ {c:5.1f} mm")
    out = ROOT / "build/hhkb_tented/tryout.png"
    draw(out)
    print(out)
