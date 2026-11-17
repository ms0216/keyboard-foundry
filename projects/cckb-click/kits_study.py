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


def plus_pads(d):
    """XIAO の足跡を Plus 用に作り直したとき（kits-study §5）の表の銅: 今の SMD のランド（2.8 × 1.7）を幅 PLUS_PAD_W に細め、
    Plus の増えたピンのうち使う物（PLUS_USED）に同じ形のランドを足す。スルーホールのビア（パッドの中のビア）はそのまま。"""
    out = []
    pads = {p["ref"]: p["at"] for p in d["pads"]}
    for it in d["F"]:
        if it.get("ref", "").startswith("U_MCU.") and "poly" in it:
            xs = [p[0] for poly in it["poly"] for p in poly]
            ys = [p[1] for poly in it["poly"] for p in poly]
            if max(xs) - min(xs) > 1.0:          # SMD のランド（ピンの並びの向きに 1.7）。0.8 の丸はパッドの中のビア
                cx = (max(xs) + min(xs)) / 2
                it = dict(it, poly=[[[cx - PLUS_PAD_W / 2, min(ys)], [cx + PLUS_PAD_W / 2, min(ys)],
                                     [cx + PLUS_PAD_W / 2, max(ys)], [cx - PLUS_PAD_W / 2, max(ys)]]])
        out.append(it)
    added = {}
    for name, (row, dx) in PLUS_EXTRA.items():
        if name not in PLUS_USED:
            continue
        x = (pads["U_MCU.D0"][0] + pads["U_MCU.D6"][0]) / 2 - dx
        cand = [it for it in d["F"] if it.get("ref") == ("U_MCU.D0" if row == "front" else "U_MCU.D7") and "poly" in it]
        ys = max(([p[1] for poly in it["poly"] for p in poly] for it in cand), key=lambda v: max(v) - min(v))   # SMD のランド（ビアの丸でなく）
        out.append({"poly": [[[x - PLUS_PAD_W / 2, min(ys)], [x + PLUS_PAD_W / 2, min(ys)],
                              [x + PLUS_PAD_W / 2, max(ys)], [x - PLUS_PAD_W / 2, max(ys)]]], "ref": f"U_MCU.{name}"})
        added[name] = (x, min(ys), max(ys))
    return out, added


def free_maps(d, plus=False):
    g = Grid(d)
    holes = g.canvas()
    dh = ImageDraw.Draw(holes)
    for h in d["holes"]:
        c, r = g.px(h["at"]), h["d"] / 2 / G
        dh.ellipse([c[0] - r, c[1] - r, c[0] + r, c[1] + r], fill=1)
    holes = np.array(holes, dtype=bool)
    m = {"d_hole": ndimage.distance_transform_edt(~holes) * G}
    edge = np.ones((g.ny, g.nx), bool)
    edge[1:-1, 1:-1] = False
    m["d_edge"] = ndimage.distance_transform_edt(~edge) * G
    layers = dict(F=d["F"], B=d["B"])
    m["plus"] = {}
    if plus:
        layers["F"], m["plus"] = plus_pads(d)
    track = {}
    for k in ("F", "B"):
        cu = raster(g, layers[k])
        m["dist" + k] = ndimage.distance_transform_edt(~cu) * G
        m["ko" + k] = raster(g, d["keepout"][k])
        m["vko" + k] = raster(g, d["via_keepout"][k])
        track[k] = ((m["dist" + k] >= TRACK_HALF + CLEAR) & (m["d_hole"] >= HOLE_CLEAR + TRACK_HALF)
                    & (m["d_edge"] >= EDGE_CLEAR + TRACK_HALF) & ~m["ko" + k])
    via = ((m["distF"] >= VIA_R + CLEAR) & (m["distB"] >= VIA_R + CLEAR) & (m["d_hole"] >= HOLE_CLEAR + VIA_R)
           & (m["d_edge"] >= EDGE_CLEAR + VIA_R) & track["F"] & track["B"] & ~m["vkoF"] & ~m["vkoB"])
    return g, track, via, m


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


# 検討の置き方（**決めた値ではない**。docs/kits-study.md §5・§8）
PLUS_PAD_W = 0.8             # Plus 用に細めたランドの幅（増えた半穴 0.9 の縁がピンから 0.82 → 隣のランドの縁 0.4 と 0.42 離れる）
# Plus の増えたピン: (列, Seeed の足跡の x)。板の x = ピンの並びの中心 − 足跡の x（今の D0〜D6・D7〜D10 で確かめた向き）。
# 出典: Seeed_Studio_XIAO_nRF52840_Plus.zip の足跡 MOUDLE23P-XIAO-HALF-HOLE のパッド 15〜23
PLUS_EXTRA = {"D11": ("front", 6.35), "D12": ("front", 3.81), "D13": ("front", 1.27), "D14": ("front", -1.27),
              "D15": ("front", -3.81), "D16": ("front", -6.35), "D17": ("back", -6.35), "D18": ("back", -3.81),
              "D19": ("back", -1.27)}
# 使うピン（D14・D15 = NFC・D16 = 電池の電圧の線は使わない）。手前の列は今の D2〜D6 の「ランドの中のビア」で混んでいて、
# 増えたピンを 3 本とも裏へ落とすと 1 本引けなかった（2026-11-18 の試し）→ 手前の列からは速い I/O の 2 本（SDA・SCL）だけ、
# INT は奥の列の D17〜D19（表のまま上へ出られる）、RESET は今の空きの D9（奥の列）
PIN_USE = {"SDA": "D11", "SCL": "D12", "INT_左": "D17", "INT_手前": "D18", "INT_右": "D19", "RESET": "D9"}
PLUS_USED = {v for v in PIN_USE.values() if v in PLUS_EXTRA}
TCA_AT = (14.9, -14.7)       # 切り替え IC（TCA9546A・TSSOP-16）。7 × 5.5 の空き（表）から 1 つ
TCA_PITCH, TCA_ROW, TCA_PAD = 0.65, 2.86, (1.45, 0.45)   # TSSOP-16 のランド（ピッチ・列の中心・大きさ）
TCA_PINS = {"RESET": 3, "SD0": 4, "SC0": 5, "SD1": 6, "SC1": 7, "SD2": 9, "SC2": 10, "SCL": 14, "SDA": 15}   # TI SCPS205B §5
# 案 A（SAMZO PR5W・図面 GA02103-P001）: 面を枠の外面から A_OUT 出し、脚は面から A_LEG の所で基板に入る（4 本・ピッチ 2.5・ランド φ1.30）
A_OUT, A_LEG, A_PITCH, A_LAND, A_DRILL = 1.0, 5.65, 2.5, 1.30, 0.85
A_HALF = 19.5 / 2            # 面の長さの半分（ねじの柱と重ならないように）
SCREW_KEEP = 2.0             # ねじの柱の半幅（spec.SCREW_BOSS_HALF）
FRAME = (145.875, 50.625)    # 枠の外面（x・y の絶対値）
HOLE_TO_HOLE = 0.45          # 板の min_hole_to_hole


def tca_pads():
    out = {}
    cx, cy = TCA_AT
    for n in range(1, 17):
        if n <= 8:
            x, y = cx - TCA_ROW, cy + (3.5 - (n - 1)) * TCA_PITCH
        else:
            x, y = cx + TCA_ROW, cy + (-3.5 + (n - 9)) * TCA_PITCH
        out[n] = (x - TCA_PAD[0] / 2, y - TCA_PAD[1] / 2, x + TCA_PAD[0] / 2, y + TCA_PAD[1] / 2)
    return out


def legs(edge, c):
    """口の 4 本の脚の中心（GND・SDA・SCL・INT の順）。edge: 左・右・手前。c: 縁に沿った中心。"""
    offs = [(-1.5 + k) * A_PITCH for k in range(4)]
    if edge == "右":
        x = FRAME[0] + A_OUT - A_LEG
        return [(x, c + o) for o in offs]
    if edge == "左":
        x = -FRAME[0] - A_OUT + A_LEG
        return [(x, c + o) for o in offs]
    y = -FRAME[1] - A_OUT + A_LEG
    return [(c + o, y) for o in offs]


def leg_free(g, m, p):
    i, j = g.ij(p)
    if not (0 <= i < g.ny and 0 <= j < g.nx):
        return False
    need = A_LAND / 2 + CLEAR
    return (m["distF"][i, j] >= need and m["distB"][i, j] >= need and m["d_hole"][i, j] >= A_DRILL / 2 + HOLE_TO_HOLE
            and not (m["koF"][i, j] or m["koB"][i, j] or m["vkoF"][i, j] or m["vkoB"][i, j]))


def leg_scan(g, m, screws):
    """縁に沿って口の中心を 0.05 ずつ動かし、4 本の脚が銅・穴・禁止域に当たらず、面がねじの柱に掛からない範囲。"""
    out = {}
    for edge, lo, hi in (("左", -45.0, 45.0), ("右", -45.0, 45.0), ("手前", -140.0, 140.0)):
        ok = []
        for c in np.arange(lo, hi, 0.05):
            if edge == "手前":
                clash = any(abs(c - sx) < A_HALF + SCREW_KEEP for sx, sy in screws if sy < -40)
            else:
                side = 1 if edge == "右" else -1
                clash = any(abs(c - sy) < A_HALF + SCREW_KEEP for sx, sy in screws if sx * side > 140)
            if not clash and all(leg_free(g, m, p) for p in legs(edge, c)):
                ok.append(round(float(c), 2))
        out[edge] = ok
    return out


def spans(vals, step=0.05):
    out = []
    for v in vals:
        if out and v - out[-1][1] <= step + 1e-6:
            out[-1][1] = v
        else:
            out.append([v, v])
    return out


def _rect_cells(g, r):
    x0, y0, x1, y1 = r
    i0, j0 = g.ij((x0, y1))
    i1, j1 = g.ij((x1, y0))
    return i0, i1, j0, j1


def _circle(g, c, r):
    yy, xx = np.ogrid[:g.ny, :g.nx]
    ci, cj = g.ij(c)
    return (yy - ci) ** 2 + (xx - cj) ** 2 <= (r / G) ** 2


def trial(d, ports):
    """Plus のピン → TCA9546A → 3 つの口、と口の INT → Plus のピン（kits-study §5 の案 P）を 1 本ずつ引く。"""
    g, track, via, m = free_maps(d, plus=True)
    tp = tca_pads()
    pin_box = {name: (x - PLUS_PAD_W / 2, y0, x + PLUS_PAD_W / 2, y1) for name, (x, y0, y1) in m["plus"].items()}
    for name in set(PIN_USE.values()) - set(pin_box):     # 今からあるピン（細めたランド）
        it = max((it for it in d["F"] if it.get("ref") == f"U_MCU.{name}" and "poly" in it),
                 key=lambda it: np.ptp([p[1] for poly in it["poly"] for p in poly]))
        xs = [p[0] for poly in it["poly"] for p in poly]
        ys = [p[1] for poly in it["poly"] for p in poly]
        cx = (max(xs) + min(xs)) / 2
        pin_box[name] = (cx - PLUS_PAD_W / 2, min(ys), cx + PLUS_PAD_W / 2, max(ys))
    tca_all = np.zeros((g.ny, g.nx), bool)
    for r in tp.values():
        i0, i1, j0, j1 = _rect_cells(g, r)
        tca_all[i0:i1 + 1, j0:j1 + 1] = True
    leg_pts = {(e, k): p for e, c in ports.items() for k, p in enumerate(legs(e, c))}
    legs_all = np.zeros((g.ny, g.nx), bool)
    for p in leg_pts.values():
        legs_all |= _circle(g, p, A_LAND / 2)
    obst = ndimage.distance_transform_edt(~(tca_all | legs_all)) * G < TRACK_HALF + CLEAR
    track["F"] &= ~obst
    track["B"] &= ~(ndimage.distance_transform_edt(~legs_all) * G < TRACK_HALF + CLEAR)
    via &= ndimage.distance_transform_edt(~(tca_all | legs_all)) * G >= VIA_R + CLEAR
    ch = {"左": 0, "手前": 1, "右": 2}
    nets = [(f"INT_{e}", ("pin", PIN_USE[f"INT_{e}"]), ("leg", (e, 3))) for e in ports]
    nets += [("SDA", ("pin", PIN_USE["SDA"]), ("tca", TCA_PINS["SDA"])),
            ("SCL", ("pin", PIN_USE["SCL"]), ("tca", TCA_PINS["SCL"])),
            ("RESET", ("pin", PIN_USE["RESET"]), ("tca", TCA_PINS["RESET"]))]
    # 順: 口の INT（XIAO の角から口まで直に行く・遠回りできない）→ XIAO と切り替え IC の間 → 切り替え IC と口の間
    for e in ports:
        nets += [(f"SDA_{e}", ("tca", TCA_PINS[f"SD{ch[e]}"]), ("leg", (e, 1))),
                 (f"SCL_{e}", ("tca", TCA_PINS[f"SC{ch[e]}"]), ("leg", (e, 2)))]
    res = []
    for name, a, b in nets:
        tr = {k: v.copy() for k, v in track.items()}
        vi = via.copy()

        def term(t):
            kind, v = t
            if kind == "pin":
                # 自分のランドの上は線を置いてよい・ランドの向き（y）にだけ 0.35 はみ出してよい（隣のランドとの間 0.47 は通れない）。
                # ランドの中心線にはビアを打ってよい（今の D2〜D6 と同じ「ランドの中のビア」。裏の銅・禁止域は見る）
                x0, y0, x1, y1 = pin_box[v]
                i0, i1, j0, j1 = _rect_cells(g, (x0, y0 - 0.35, x1, y1 + 0.35))
                tr["F"][i0:i1 + 1, j0:j1 + 1] = True
                jc = (j0 + j1) // 2
                ok = (m["distB"][i0:i1 + 1, jc] >= VIA_R + CLEAR) & ~m["vkoB"][i0:i1 + 1, jc] & ~m["koB"][i0:i1 + 1, jc]
                vi[i0:i1 + 1, jc] |= ok
                tr["B"][i0:i1 + 1, jc] |= ok
                return [(0, i, j) for i in range(i0, i1 + 1) for j in range(j0, j1 + 1)]
            if kind == "tca":
                x0, y0, x1, y1 = tp[v]
                i0, i1, j0, j1 = _rect_cells(g, (x0 - 0.6, y0, x1 + 0.6, y1))
                tr["F"][i0:i1 + 1, j0:j1 + 1] = True
                return [(0, i, j) for i in range(i0, i1 + 1) for j in range(j0, j1 + 1)]
            mask = _circle(g, leg_pts[v], A_LAND / 2 + TRACK_HALF + CLEAR)
            cells = []
            for L, k in ((0, "F"), (1, "B")):
                tr[k] |= mask & (m["dist" + k] >= TRACK_HALF + CLEAR)
                cells += [(L, i, j) for i, j in np.argwhere(_circle(g, leg_pts[v], A_LAND / 2))]
            return cells
        starts = term(a)
        goals = term(b)
        r = route_to(g, tr, vi, starts, goals)
        if r is None:
            res.append((name, None, None, []))
            print(f"{name}: 引けない")
            continue
        path, cost = r
        vias = block(g, track, via, path)
        res.append((name, path, cost - VIA_COST * len(vias), vias))
        print(f"{name}: 長さ {cost - VIA_COST * len(vias):.0f} mm・ビア {len(vias)}")
    return g, res, tp, leg_pts


def route_to(g, track, via, starts, goals):
    """route() と同じ図で、終点を升の集まりで渡す。"""
    gi, gj = zip(*[(i, j) for _, i, j in goals])
    box = (min(gj), max(gj), min(gi), max(gi))
    x0, y1 = g.xy(box[2], box[0])
    x1, y0 = g.xy(box[3], box[1])
    return route(g, track, via, starts, ((0, 1), x0, y0, x1, y1))


def draw_trial(g, res, tp, leg_pts, scan, out):
    img = plt.imread(ROOT / "build" / "cckb-click" / "pcb_F.png")
    fig, ax = plt.subplots(figsize=(18, 7.6))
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
    for r in tp.values():
        ax.add_patch(plt.Rectangle((r[0], r[1]), r[2] - r[0], r[3] - r[1], fc="orange", ec="k", lw=0.4))
    ax.text(TCA_AT[0] + 4, TCA_AT[1] + 3, "切り替え IC TCA9546A（仮の位置）", fontsize=10)
    for (e, k), p in leg_pts.items():
        ax.add_patch(plt.Circle(p, A_LAND / 2, fc=cols[e], ec="k", lw=0.5))
    for e, sp in scan.items():
        for a, b in spans(sp):
            if e == "手前":
                ax.plot([a, b], [g.y0 - 1.2] * 2, color=cols[e], lw=5, solid_capstyle="butt")
            else:
                x = g.x1 + 1.2 if e == "右" else g.x0 - 1.2
                ax.plot([x, x], [a, b], color=cols[e], lw=5, solid_capstyle="butt")
    ax.set_title("試しに引いた線（実線 = 表・破線 = 裏・○ = ビア）。丸 = 口の脚・縁の太線 = 脚が銅に当たらない口の中心の範囲。"
                 "**DRC の代わりではない**", fontsize=10.5)
    ax.set_xlim(g.x0 - 3, g.x1 + 3)
    ax.set_ylim(g.y0 - 3, g.y1 + 3)
    ax.set_aspect("equal")
    fig.tight_layout()
    fig.savefig(out, dpi=110)
    plt.close(fig)


def pick(sp, prefer):
    """範囲の中で prefer にいちばん近い所（範囲の端から 0.5 内へ）。"""
    best = None
    for a, b in spans(sp):
        if b - a < 1.0:
            continue
        c = min(max(prefer, a + 0.5), b - 0.5)
        if best is None or abs(c - prefer) < abs(best - prefer):
            best = c
    return best


if __name__ == "__main__":
    sys.path.insert(0, str(HERE))
    import spec as S  # noqa: E402
    OUT.mkdir(parents=True, exist_ok=True)
    d = json.loads((OUT / "copper.json").read_text())
    g, track, via, m = free_maps(d)
    draw_free(g, track, via, OUT / "free_space.png")
    scan = leg_scan(g, m, S.SCREWS_PERIMETER + S.SCREWS_SPARE + S.SCREWS_COVER)
    for e, sp in scan.items():
        print(f"口・{e}: 脚が当たらない中心の範囲", [(a, b) for a, b in spans(sp)])
    ports = {e: pick(sp, {"左": 2.0, "右": 2.0, "手前": 56.0}[e]) for e, sp in scan.items()}
    print("選んだ中心:", ports)
    ports = {e: c for e, c in ports.items() if c is not None}
    g, res, tp, leg_pts = trial(d, ports)
    draw_trial(g, res, tp, leg_pts, scan, OUT / "trial_routes.png")
    # 手前の口: ROW4 の表の線（手前を端から端まで走る）を避けて引き直す前提なら、脚が入る範囲（見直し 1）
    d2 = dict(d, F=[it for it in d["F"] if not ("seg" in it and it["net"] == "ROW4")])
    g2, _, _, m2 = free_maps(d2)
    front = leg_scan(g2, m2, S.SCREWS_PERIMETER + S.SCREWS_SPARE + S.SCREWS_COVER)["手前"]
    print("口・手前（ROW4 の線を除いて見る）:", [(a, b) for a, b in spans(front)])
