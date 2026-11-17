"""拡張キットの検討（docs/kits-study.md）: 配線済みの板に、キットの口への線が通るかを測る。**検討用。本番の板は変えない。**

    "$KICAD_PYTHON" projects/cckb-click/tools/kits_dump_copper.py projects/cckb-click/pcb/cckb-click_main.kicad_pcb build/cckb-click/kits/copper.json
    .venv/bin/python3 projects/cckb-click/kits_study.py

板の銅（ベタを除く）を 0.1 mm の升に塗り、線の中心が置ける升（銅から 0.3 = 線の半分 0.1 ＋ 隙 0.2）と、ビアが置ける升
（両面とも銅から 0.5 = ビアの半径 0.3 ＋ 隙 0.2）を出す。決めた始点から口まで、表と裏を行き来する最短の道を 1 本ずつ探し、
引いた道のまわり 0.4（線 0.2 ＋ 隙 0.2）を塞いでから次を探す（後の線ほど遠回りになる = 引けたなら、少なくともこの順では引ける）。
**これは道があることの見積もりで、DRC の代わりではない**（ベタの切れ方・GND の戻りは見ていない。本番は route_click と DRC）。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402
from scipy import ndimage  # noqa: E402
from scipy.sparse import coo_matrix  # noqa: E402
from scipy.sparse.csgraph import dijkstra  # noqa: E402

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
OUT = ROOT / "build" / "cckb-click" / "kits"
plt.rcParams["font.family"] = ["Hiragino Sans", "Arial Unicode MS", "sans-serif"]

G = 0.1                      # 升の大きさ
TRACK_HALF, CLEAR, VIA_R = 0.1, 0.2, 0.3   # 板の Default の決まり（cckb-click_main.kicad_pro: 線 0.2・隙 0.2・ビア 0.6）
HOLE_CLEAR = 0.28            # 同 min_hole_clearance
EDGE_CLEAR = 0.3             # 同 min_copper_edge_clearance
VIA_COST = 30.0              # ビア 1 個を 3 mm の遠回りと同じに見る（無駄に層を替えない）


class Grid:
    def __init__(self, d):
        (self.x0, self.y0), (self.x1, self.y1) = d["edge"]
        self.nx = int(round((self.x1 - self.x0) / G)) + 1
        self.ny = int(round((self.y1 - self.y0) / G)) + 1

    def px(self, p):
        return ((p[0] - self.x0) / G, (self.y1 - p[1]) / G)

    def ij(self, p):
        return int(round((self.y1 - p[1]) / G)), int(round((p[0] - self.x0) / G))

    def xy(self, i, j):
        return self.x0 + j * G, self.y1 - i * G

    def canvas(self):
        return Image.new("1", (self.nx, self.ny), 0)


def raster(g, items, holes=None):
    im = g.canvas()
    dr = ImageDraw.Draw(im)
    for it in items:
        if "seg" in it:
            a, b = (g.px(p) for p in it["seg"])
            r = it["w"] / 2 / G
            dr.line([a, b], fill=1, width=max(1, int(round(it["w"] / G))))
            for c in (a, b):
                dr.ellipse([c[0] - r, c[1] - r, c[0] + r, c[1] + r], fill=1)
        elif "via" in it:
            c, r = g.px(it["via"]), it["d"] / 2 / G
            dr.ellipse([c[0] - r, c[1] - r, c[0] + r, c[1] + r], fill=1)
        else:
            for poly in it["poly"]:
                dr.polygon([g.px(p) for p in poly], fill=1)
    return np.array(im, dtype=bool)


def free_maps(d):
    g = Grid(d)
    holes = g.canvas()
    dh = ImageDraw.Draw(holes)
    for h in d["holes"]:
        c, r = g.px(h["at"]), h["d"] / 2 / G
        dh.ellipse([c[0] - r, c[1] - r, c[0] + r, c[1] + r], fill=1)
    holes = np.array(holes, dtype=bool)
    d_hole = ndimage.distance_transform_edt(~holes) * G
    edge = np.ones((g.ny, g.nx), bool)
    edge[1:-1, 1:-1] = False
    d_edge = ndimage.distance_transform_edt(~edge) * G
    track, dist = {}, {}
    for k in ("F", "B"):
        cu = raster(g, d[k])
        dist[k] = ndimage.distance_transform_edt(~cu) * G
        ko = raster(g, d["keepout"][k])
        track[k] = ((dist[k] >= TRACK_HALF + CLEAR) & (d_hole >= HOLE_CLEAR + TRACK_HALF)
                    & (d_edge >= EDGE_CLEAR + TRACK_HALF) & ~ko)
    via = ((dist["F"] >= VIA_R + CLEAR) & (dist["B"] >= VIA_R + CLEAR) & (d_hole >= HOLE_CLEAR + VIA_R)
           & (d_edge >= EDGE_CLEAR + VIA_R) & track["F"] & track["B"])
    return g, track, via


def route(g, track, via, starts, goal_box):
    """starts: 始点の候補の升（層, i, j）。goal_box: (層の組, x0, y0, x1, y1)。表 = 0・裏 = 1 の 2 枚を 1 つの図にして最短の道。"""
    ny, nx = g.ny, g.nx
    free = np.stack([track["F"], track["B"]])
    idx = -np.ones(free.shape, np.int64)
    idx[free] = np.arange(free.sum())
    rows, cols, w = [], [], []
    for L in (0, 1):
        for di, dj in ((0, 1), (1, 0), (1, 1), (1, -1)):
            a = idx[L, max(0, -di):ny - max(0, di), max(0, -dj):nx - max(0, dj)]
            b = idx[L, max(0, di):, max(0, dj):][:a.shape[0], :a.shape[1]]
            if dj < 0:
                a = idx[L, 0:ny - di, 1:nx]
                b = idx[L, di:ny, 0:nx - 1]
            m = (a >= 0) & (b >= 0)
            rows.append(a[m])
            cols.append(b[m])
            w.append(np.full(m.sum(), G * (1.4142 if di and dj else 1.0)))
    m = via & (idx[0] >= 0) & (idx[1] >= 0)
    rows.append(idx[0][m])
    cols.append(idx[1][m])
    w.append(np.full(m.sum(), VIA_COST))
    r, c, ww = np.concatenate(rows), np.concatenate(cols), np.concatenate(w)
    n = int(free.sum())
    A = coo_matrix((ww, (r, c)), shape=(n, n)).tocsr()
    src = [idx[s] for s in starts if idx[s] >= 0]
    if not src:
        return None
    dist, pred, srci = dijkstra(A, directed=False, indices=src, return_predecessors=True, min_only=True)
    layers, x0, y0, x1, y1 = goal_box
    best, bi = np.inf, None
    for L in layers:
        i0, j0 = g.ij((x0, y1))
        i1, j1 = g.ij((x1, y0))
        sub = idx[L, i0:i1 + 1, j0:j1 + 1]
        ok = sub[sub >= 0]
        if ok.size:
            k = ok[np.argmin(dist[ok])]
            if dist[k] < best:
                best, bi = dist[k], k
    if bi is None or not np.isfinite(best):
        return None
    where = np.argwhere(free)
    path = []
    k = bi
    while k >= 0:
        path.append(tuple(where[k]))
        k = pred[k]
    return path[::-1], best


def block(g, track, via, path):
    """引いた道の中心から 0.4 以内（線 0.2 ＋ 隙 0.2）を、その層で塞ぐ。ビアの所は両面を 0.6 塞ぐ。"""
    for L, key in ((0, "F"), (1, "B")):
        m = np.zeros((g.ny, g.nx), bool)
        for (l, i, j) in path:
            if l == L:
                m[i, j] = True
        dd = ndimage.distance_transform_edt(~m) * G
        track[key] &= dd >= 2 * TRACK_HALF + CLEAR
        via &= dd >= VIA_R + CLEAR + TRACK_HALF
    vias = [(i, j) for (a, b) in zip(path, path[1:]) if a[0] != b[0] for (_, i, j) in [a]]
    if vias:
        m = np.zeros((g.ny, g.nx), bool)
        for i, j in vias:
            m[i, j] = True
        dd = ndimage.distance_transform_edt(~m) * G
        for key in ("F", "B"):
            track[key] &= dd >= VIA_R + CLEAR + TRACK_HALF
        via &= dd >= 2 * VIA_R + CLEAR
    return vias


def draw_free(g, track, via, out, marks=()):
    fig, axs = plt.subplots(2, 1, figsize=(18, 13))
    ext = [g.x0, g.x1, g.y0, g.y1]
    for ax, k in zip(axs, ("F", "B")):
        ax.imshow(track[k], extent=ext, cmap="Greys_r", vmin=0, vmax=1, interpolation="nearest")
        ax.set_title(f"{'表' if k == 'F' else '裏'}: 白 = 線の中心を置ける所（銅・穴・禁止域・縁から離れた所。ベタは除いて見る）")
        for x, y, s in marks:
            ax.plot(x, y, "r+", ms=12)
            ax.text(x, y + 1.5, s, color="r", fontsize=9)
    fig.tight_layout()
    fig.savefig(out, dpi=110)
    plt.close(fig)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    d = json.loads((OUT / "copper.json").read_text())
    g, track, via = free_maps(d)
    draw_free(g, track, via, OUT / "free_space.png")
    print("free cells F/B/via:", track["F"].mean().round(3), track["B"].mean().round(3), via.mean().round(3))


# 検討の置き方（**決めた値ではない**。docs/kits-study.md §6）。切り替え IC は板の真ん中寄りの空き（TSSOP-16 が入る所を探した）、
# 口は左右の縁の真ん中・手前の縁の右寄り（ねじの間）。XIAO の上がりは D9（いまの空き）と D1（同）
TCA_AT = (16.9, 6.3)
PORTS = {"左": (-145.6, -12.0, -144.4, 18.0), "右": (144.4, -15.0, 145.6, 18.0), "手前": (30.0, -50.3, 80.0, -49.1)}


def box_cells(g, track, layers, box):
    x0, y0, x1, y1 = box
    i0, j0 = g.ij((x0, y1))
    i1, j1 = g.ij((x1, y0))
    out = []
    for L, k in layers:
        sub = np.argwhere(track[k][i0:i1 + 1, j0:j1 + 1])
        out += [(L, i0 + a, j0 + b) for a, b in sub]
    return out


def trial(d):
    g, track, via = free_maps(d)
    pads = {p["ref"]: p["at"] for p in d["pads"]}
    tca = (TCA_AT[0] - 2.5, TCA_AT[1] - 3.2, TCA_AT[0] + 2.5, TCA_AT[1] + 3.2)
    nets = [("SCL（D9 → 切り替え）", ("pad", "U_MCU.D9"), tca), ("SDA（D1 → 切り替え）", ("pad", "U_MCU.D1"), tca)]
    for name, box in PORTS.items():
        nets += [(f"SDA_{name}", ("box", tca), box), (f"SCL_{name}", ("box", tca), box)]
    nets += [(f"INT_{name}", ("box", (-140.0, -30.0, -120.0, -24.0)), box) for name, box in PORTS.items()]
    res = []
    for name, (kind, s), goal in nets:
        if kind == "pad":
            i, j = g.ij(pads[s])
            starts = [(L, i + di, j + dj) for L in (0, 1) for di in range(-4, 5) for dj in range(-4, 5)]
        else:
            starts = box_cells(g, track, ((0, "F"), (1, "B")), s)
        r = route(g, track, via, starts, ((0, 1), *goal))
        if r is None:
            res.append((name, None, None, []))
            print(name, "引けない")
            continue
        path, cost = r
        vias = block(g, track, via, path)
        length = cost - VIA_COST * len(vias)
        res.append((name, path, length, vias))
        print(f"{name}: 長さ {length:.0f} mm・ビア {len(vias)}")
    return g, res


def draw_trial(g, res, out):
    img = plt.imread(ROOT / "build" / "cckb-click" / "pcb_F.png")
    fig, ax = plt.subplots(figsize=(18, 7))
    ax.imshow(img, extent=[g.x0, g.x1, g.y0, g.y1], alpha=0.45)
    cols = {"左": "#1f77b4", "右": "#d62728", "手前": "#2ca02c"}
    for name, path, length, vias in res:
        if path is None:
            continue
        c = next((v for k, v in cols.items() if name.endswith(k)), "#9467bd")
        for L, ls in ((0, "-"), (1, "--")):
            pts = [g.xy(i, j) if l == L else (np.nan, np.nan) for (l, i, j) in path]
            xs, ys = zip(*pts)
            ax.plot(xs, ys, ls, color=c, lw=1.4)
        for i, j in vias:
            ax.plot(*g.xy(i, j), "o", mfc="none", mec="k", ms=5)
    x, y = TCA_AT
    ax.add_patch(plt.Rectangle((x - 2.5, y - 3.2), 5, 6.4, fc="orange", ec="k", alpha=0.8))
    ax.text(x + 3, y + 3, "切り替え IC（仮の位置）", fontsize=10)
    for name, (x0, y0, x1, y1) in PORTS.items():
        ax.add_patch(plt.Rectangle((x0, y0), x1 - x0, y1 - y0, fc=cols[name], ec="k", alpha=0.6))
        ax.text((x0 + x1) / 2, (y0 + y1) / 2, f"口・{name}", fontsize=11, ha="center", va="center",
                bbox=dict(fc="w", alpha=0.8))
    ax.set_title("試しに引いた線（実線 = 表・破線 = 裏・○ = ビア）。配線済みの板の銅・穴・禁止域を避けて最短で。**DRC の代わりではない**")
    ax.set_xlim(g.x0 - 2, g.x1 + 2)
    ax.set_ylim(g.y0 - 2, g.y1 + 2)
    ax.set_aspect("equal")
    fig.tight_layout()
    fig.savefig(out, dpi=110)
    plt.close(fig)
