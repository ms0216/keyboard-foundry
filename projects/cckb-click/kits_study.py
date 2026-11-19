"""拡張キットの検討（docs/kits-study.md）: 口の置ける所と、口への線が通るかを測る。**検討用。本番の板は変えない。**

    "$KICAD_PYTHON" projects/cckb-click/tools/kits_dump_copper.py projects/cckb-click/pcb/cckb-click_main.kicad_pcb build/cckb-click/kits/copper.json
    .venv/bin/python3 projects/cckb-click/kits_study.py            # 口の置ける所・試しの線 → build/cckb-click/kits/trial.json と絵
    "$KICAD_PYTHON" projects/cckb-click/tools/kits_drc_trial.py     # 試しの線を板の複製に書いて kicad-cli の DRC（判定はこちら）

1. 口の置ける所（leg_scan）: 磁石コネクタの 4 本の脚のランドが、配線済みの板の銅・穴・禁止域に当たらず、面がねじの柱に掛からない
   口の中心の範囲。コネクタはキャップの縁より外に収める（CAP_EDGE: 枠の外面からキャップの端まで。本番の立体で全姿勢を測った値）。
2. 試しの線（trial）: 0.1 mm の升で、表と裏を行き来する最短の道を 1 本ずつ探す。升は近似なので**ここでは「道の候補」まで**。
   規則を守っているかは kits_drc_trial.py が板の複製に線を書いて kicad-cli の DRC で判定する（独立の見直し 2 回目 重要 3）。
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
sys.path.insert(0, str(HERE))
import spec as S  # noqa: E402

OUT = ROOT / "build" / "cckb-click" / "kits"
plt.rcParams["font.family"] = ["Hiragino Sans", "Arial Unicode MS", "sans-serif"]

G = 0.1                      # 升の大きさ
TRACK_HALF, CLEAR, VIA_R = 0.1, 0.2, 0.3   # 板の Default の決まり（cckb-click_main.kicad_pro: 線 0.2・隙 0.2・ビア 0.6）
VIA_DRILL = 0.3
HOLE_CLEAR = 0.28            # 同 min_hole_clearance
EDGE_CLEAR = 0.3             # 同 min_copper_edge_clearance
HOLE_TO_HOLE = 0.45          # 同 min_hole_to_hole
VIA_COST = 30.0              # ビア 1 個を 3 mm の遠回りと同じに見る（無駄に層を替えない）
SAFE = 0.08                  # 升の近似の分だけ隙を足す（距離は升の中心どうしで測る＝本当の縁まで最大 G/√2 ≈ 0.07 短い）

# --- XIAO Plus（kits-study §5）-------------------------------------------------------------
PLUS_PAD_W = 0.8             # Plus 用に細めたランドの幅（増えた半穴 0.9 の縁がピンから 0.82 → 隣のランドの縁 0.4 と 0.42 離れる）
# Plus の増えたピン: (列, Seeed の足跡の x)。板の x = ピンの並びの中心 − 足跡の x（今の D0〜D6・D7〜D10 で確かめた向き）。
# 出典: Seeed_Studio_XIAO_nRF52840_Plus.zip の足跡 MOUDLE23P-XIAO-HALF-HOLE のパッド 15〜23
PLUS_EXTRA = {"D11": ("front", 6.35), "D12": ("front", 3.81), "D13": ("front", 1.27), "D14": ("front", -1.27),
              "D15": ("front", -3.81), "D16": ("front", -6.35), "D17": ("back", -6.35), "D18": ("back", -3.81),
              "D19": ("back", -1.27)}
# 使うピン。手前の列は今の D2〜D6 の「ランドの中のビア」で裏が混むので、速い I/O の 2 本（SDA・SCL）だけ。INT と RESET は奥の列と D9。
# 口は左・右・手前の 3 つ。置き場所の決まり（柱・コートヤード）を守る TCA の置き場所 × 引く順（乱数）× 左の INT のピンを試し、
# 全部の線に道がある組（余裕は少ない: 140 通りの乱数の順のうち 1 つ）
PIN_USE = {"SDA": "D11", "SCL": "D12", "RESET": "D17", "INT_手前": "D18", "INT_右": "D19", "INT_左": "D13"}
PORTS_USE = ("左", "右", "手前")
# 1 本ずつ引くので順で結果が変わる。`kits_study.py --search 140`（乱数の種 7）で道があった 1 つ（左の脚の並びを直した後・2026-11-18）。
# 左の INT は D13（D9 は今のファームで SPI の MISO・内蔵の引き下げ付き: 見直し 6 回目 重要 1）
NET_ORDER = ["INT_手前", "SDA", "SDA_手前", "SCL_左", "SCL", "SDA_右", "SCL_手前", "SCL_右", "INT_右", "SDA_左", "INT_左", "RESET"]

# --- 切り替え IC（TCA9546A・TSSOP-16。KiCad の Package_SO:TSSOP-16_4.4x5mm_P0.65mm）----------
TCA_AT = (-36.92, -40.77)    # 手前の段の 2.25u のキーの中（tca_candidates の 130 か所から。探索で選んだ。見直し 4 回目 致命 1 のあと）
TCA_ROT = 90                 # 90° 回す: 幅の広いキーの真ん中のランドと空きランドの間に、595 と同じように置く（ランドどうしを
                             # 結ぶ線は本体の下＝ピンの列の間をくぐる）。回さないと、どのキーの穴の中でもスイッチのコートヤードと重なった
TCA_PITCH, TCA_ROW, TCA_PAD = 0.65, 2.8625, (1.475, 0.4)
TCA_PINS = {"RESET": 3, "SD0": 4, "SC0": 5, "SD1": 6, "SC1": 7, "SD2": 9, "SC2": 10, "SD3": 11, "SC3": 12, "SCL": 14, "SDA": 15}   # TI SCPS205B §5
CH = {"左": 3, "手前": 0, "右": 1}       # click_circuit.PORTS と同じ（2026-11-19 に基板の上の向きで選び直した）

# --- 磁石コネクタ（SAMZO PR5W・図面 GA02103-P001）-------------------------------------------
A_DEPTH, A_HALF, A_PITCH, A_LAND, A_DRILL, A_LEG_D = 4.0, 19.5 / 2, 2.5, 1.30, 0.85, 0.7
A_LEG_BEHIND = 1.65          # 脚が本体の奥から出る長さ（図面のまま）
# 置き方 2 つ: 面を枠の外面から出す量と、面から脚の中心まで
BEND_R = 0.35                # 曲げ直すときの内側の半径（[暫定] 図面の工場の曲げも 0.3〜0.5 ある。現物で測る: 見直し 3 回目 重要 1）
# --- 案 B: 基板の縁の半穴（K2 の決定 2026-11-18）------------------------------------------------
# 本体に部品を付けない。縁の半穴の内の金めっき（ENIG）にキットのばねピン（利用者の手持ち uxcell: 先 φ0.9・行程 2.0）が当たる。
# 穴の中心は基板の縁の上（= 枠の外面から PCB_INSET）。穴 φ1.2: 先 φ0.9 が溝に入って中心に寄り、救済の丸ピン（φ0.5 前後）も入る。
# ランド φ1.8（輪 0.3）。並びは案 A と同じ 2.5 おき（胴 φ1.5 のピンが並ぶ）。
B_HOLE, B_LAND = 1.2, 1.8
assert S.PCB_INSET_X == S.PCB_INSET_Y            # 縁の 3 辺とも同じ寸法で置く
VARIANTS = {"そのまま": dict(out=2.8, leg=A_DEPTH + A_LEG_BEHIND, land=A_LAND, drill=A_DRILL, end=A_LEG_D / 2),
            "曲げ直し": dict(out=1.8, leg=A_DEPTH + BEND_R + A_LEG_D / 2, land=A_LAND, drill=A_DRILL, end=A_LEG_D / 2),
            "半穴": dict(out=0.0, leg=S.PCB_INSET_X, land=B_LAND, drill=B_HOLE, end=B_LAND / 2)}
# 半穴は JLC の追加料金が辺 3 で ¥6,486（基板 ¥637 の約 10 倍・利用者が見積もりで確かめた 2026-11-19）→ 利用者の判断で外した。

# --- 案 D: 横向きの受け（的）を表に付ける（柯睿 KZF04P03UFT1-R・LCSC C55342482・図面 2025.4.23 D.0）----------
# 2026-11-19 に鑫扬泽 YZ199315035T（C5296825・$0.97@10）から替えた（$0.54@10・利用者の決定）。図面で比べて本体・パッド・
# 接点の高さ 1.30・間隔 2.5・金 3u' over Ni 50u' は同じ。違うのは位置決めの突起だけ（奥の端から 1.5 → 1.75）。
# [まだ] 図面にリフローの耐熱が書いていない（YZ は PA46・280℃）。発注前にメーカーか LCSC で確かめる。
# 面に φ1.47 の円錐の窪み 4 つ（120°）（2.5 おき・ピンの先が中心に寄る）。金 3u' over Ni 50u'（案 A の SAMZO と同じ）。JLC が表に付ける。
# 面を枠の外面に揃える（基板の縁より 0.3 外に出る）。磁石は枠の壁に埋める（刷る物）。組になるピン側は利用者の手持ちのピンか YZ165615055F（C5296819・2.5 おき）。
D_BODY = (11.0, 3.5, 2.5)            # 幅・奥行き（面から奥の端）・高さ
# パッド（縁に沿う幅・奥行き）。図面の RECOMMENDED PCB LAYOUT は本体の奥の端から内へ 2.3（本体の下に隠れる）。
# **本体の奥の端より 0.6 外へ伸ばす**: JLC が縁の近くの部品を断ったとき（規約: 本体と縁は 2.5 以上・この部品は縁から 0.3 外に出る）、
# こてで付けられるように（直せる側に倒す）。伸ばした所の高さは 0（銅だけ）なので、キャップ（下面 1.62 まで）に当たらない
# 1.0 では手前の口の真ん中の 2 本（SDA・SCL）がどの位置でも抜けられない（手前の縁から約 4.6 内の表の線）。0.6 なら 12 本とも道がある（2026-11-19）
D_PAD_EXT = 0.6
D_PAD = (1.6, 2.3 + D_PAD_EXT)
D_PEG = (10.5 / 2, 3.5 - 1.75, 0.7)  # 位置決めの突起 φ0.5 の穴: 口の中心から縁に沿って ±5.25・面から 1.75（奥の端から 1.75）・φ0.7（穴だけ）
CAP_EDGE_LOW = 3.70                  # 高さ 2.6 より下でキャップが来る所（枠の外面から。click_case.cap_pose の latched と全姿勢・
                                     # 左右と手前の端の列で測った 2026-11-19。全高では 3.689）
D_CAP_GAP = 0.2                      # [暫定] 奥の端（3.5）とキャップの隙 3.70 − 3.5。当たったら端の列のキャップ（刷る物）を細く刷り直す
VARIANTS["横の的"] = dict(out=0.0, leg=D_BODY[1] + D_PAD_EXT - D_PAD[1] / 2, depth=D_BODY[1], kind="smd",
                         cap_limit=CAP_EDGE_LOW - D_CAP_GAP + 1e-9)
VARIANT = "横の的"
SMD = VARIANTS[VARIANT].get("kind") == "smd"
LAND = D_PAD[1] if SMD else VARIANTS[VARIANT]["land"]      # 端子の大きさの目安（GND のビアを動かす半径・絵）
DRILL = None if SMD else VARIANTS[VARIANT]["drill"]
FRAME = (145.875, 50.625)    # 枠の外面（x・y の絶対値）= spec の外形
CAP_EDGE = 3.689             # 枠の外面からキャップの端まで（左・右・手前とも。click_case.cap_pose の全姿勢の外接箱で測った）
CAP_LOW = 1.62               # 縁を押し切ったキャップの下面のいちばん低い所（同じく全姿勢で測った）
CAP_GAP = 0.4                # コネクタ（脚・曲がり・本体）とキャップの端の隙（隙 0.2 ＋ 脚の位置の公差 ±0.15 ＋ 枠と基板の位置合わせ: 見直し 3 回目 軽微 8）
CORNER = 2.0                 # 枠の角の丸み（spec.CORNER_R）。面がここに掛からない
SCREW_KEEP = 2.0             # ねじの柱の半幅（spec.SCREW_BOSS_HALF）


class Grid:
    """升 (i, j) の中心が (x0 + j G, y1 − i G)。外形の内側だけ（見直し 2 回目 重要 3: 外形の外に 1 行はみ出していた）。"""

    def __init__(self, d):
        (self.x0, self.y0), (self.x1, self.y1) = d["edge"]
        self.nx = int(np.floor((self.x1 - self.x0) / G + 1e-9)) + 1
        self.ny = int(np.floor((self.y1 - self.y0) / G + 1e-9)) + 1

    def px(self, p):
        # PIL は画素 j を [j, j+1) として塗る（中心は j + 0.5）。升 j の中心 = x0 + j G に合わせる（最初は半升ずれていた: DRC で分かった）
        return ((p[0] - self.x0) / G + 0.5, (self.y1 - p[1]) / G + 0.5)

    def ij(self, p):
        return int(round((self.y1 - p[1]) / G)), int(round((p[0] - self.x0) / G))

    def xy(self, i, j):
        return self.x0 + j * G, self.y1 - i * G


def raster(g, items):
    """銅の形を升に塗る（PIL の多角形を小数の座標で。線は幅どおりの帯 ＋ 両端の円）。"""
    im = Image.new("1", (g.nx, g.ny), 0)
    dr = ImageDraw.Draw(im)
    for it in items:
        if "seg" in it:
            (ax, ay), (bx, by) = (g.px(p) for p in it["seg"])
            r = it["w"] / 2 / G
            L = np.hypot(bx - ax, by - ay)
            if L > 1e-9:
                nx, ny = -(by - ay) / L * r, (bx - ax) / L * r
                dr.polygon([(ax + nx, ay + ny), (bx + nx, by + ny), (bx - nx, by - ny), (ax - nx, ay - ny)], fill=1)
            for cx, cy in ((ax, ay), (bx, by)):
                dr.ellipse([cx - r, cy - r, cx + r, cy + r], fill=1)
        elif "via" in it or "circle" in it:
            c, r = g.px(it.get("via") or it["circle"]), it["d"] / 2 / G
            dr.ellipse([c[0] - r, c[1] - r, c[0] + r, c[1] + r], fill=1)
        else:
            for poly in it["poly"]:
                dr.polygon([g.px(p) for p in poly], fill=1)
    return np.array(im, dtype=bool)


def edt(mask):
    return ndimage.distance_transform_edt(~mask) * G


def rect(x0, y0, x1, y1):
    return {"poly": [[[x0, y0], [x1, y0], [x1, y1], [x0, y1]]]}


# --- 端子 ----------------------------------------------------------------------------------
def xiao_pads(d):
    """Plus 用に作り直した足跡の表のランド: {ピンの名前: (x0, y0, x1, y1)}。今のランド（2.8 × 1.7）を幅 0.8 に細め、
    使う増えたピンに同じ長さのランドを足す。パッドの中のビア（φ0.8）はそのまま別に残る。"""
    smd = {}
    for it in d["F"]:
        ref = it.get("ref", "")
        if ref.startswith("U_MCU.") and "poly" in it:
            xs = [p[0] for poly in it["poly"] for p in poly]
            ys = [p[1] for poly in it["poly"] for p in poly]
            if max(xs) - min(xs) > 1.0:          # SMD のランド（ピンの並びの向きに 1.7）。0.8 の丸はパッドの中のビア
                cx = (max(xs) + min(xs)) / 2
                smd[ref[6:]] = (cx - PLUS_PAD_W / 2, min(ys), cx + PLUS_PAD_W / 2, max(ys))
    cx = (smd["D0"][0] + smd["D6"][2]) / 2
    _, _, front, back = xiao_geom(d)
    for name, (row, dx) in PLUS_EXTRA.items():
        if name in PIN_USE.values():
            ref = smd["D0" if row == "front" else "D7"]
            x = cx - dx
            # 足すランドはモジュールの縁から PAD_INSIDE だけ内へ（裏の輪から離す）。外側の端は今のランドと同じ
            y0, y1 = (ref[1], front + PAD_INSIDE) if row == "front" else (back - PAD_INSIDE, ref[3])
            smd[name] = (x - PLUS_PAD_W / 2, y0, x + PLUS_PAD_W / 2, y1)
    return smd


PLUS_RING = (7.62, 1.4)       # Plus の裏の、ピン 1〜14 の貫通の輪（モジュールの中心から縁の向きに ±7.62・φ1.4。Seeed の KiCad）
PLUS_CAST = (8.89, 0.9, 1.26) # Plus の縁の半穴の裏のランド（中心から ±8.89・幅 0.9・内へ 1.26）
PAD_INSIDE = 0.2             # 足すランドがモジュールの縁から内へ入る量（裏の輪から離す: 見直し 3 回目 致命 1）


def xiao_geom(d):
    """XIAO のピンの x（D0〜D10）と、モジュールの中心の y・手前と奥の縁の y。"""
    pin = {}
    for it in d["F"]:
        ref = it.get("ref", "")
        if ref.startswith("U_MCU.") and "poly" in it:          # 14 本（D0〜D10・3V3・GND・5V）
            xs = [p[0] for poly in it["poly"] for p in poly]
            ys = [p[1] for poly in it["poly"] for p in poly]
            if max(xs) - min(xs) > 1.0:
                pin[ref[6:]] = ((max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2)
    cy = (pin["D0"][1] + pin["D7"][1]) / 2
    return pin, cy, cy - PLUS_CAST[0], cy + PLUS_CAST[0]


def plus_bottom(d):
    """Plus の裏に出ている銅（はんだが触れうる）: ピン 1〜14 の輪と、増えた 9 本の半穴の裏のランド。[(名前, 図形)]。"""
    pin, cy, front, back = xiao_geom(d)
    cx = (pin["D0"][0] + pin["D6"][0]) / 2
    out = []
    for name, (x, y) in pin.items():
        ry = cy - PLUS_RING[0] if y < cy else cy + PLUS_RING[0]
        out.append((name, {"circle": (x, ry), "d": PLUS_RING[1]}))
    for name, (row, dx) in PLUS_EXTRA.items():
        x = cx - dx
        if row == "front":
            out.append((name, rect(x - PLUS_CAST[1] / 2, front, x + PLUS_CAST[1] / 2, front + PLUS_CAST[2])))
        else:
            out.append((name, rect(x - PLUS_CAST[1] / 2, back - PLUS_CAST[2], x + PLUS_CAST[1] / 2, back)))
    return out


TCA_COURTYARD = (3.85, 2.75)   # KiCad の TSSOP-16_4.4x5mm_P0.65mm のコートヤード（半幅・半高）


def tca_candidates(d, step=0.5):
    """切り替え IC（90° 回す）を置ける中心: tests/test_cckb_click_pcb.py の placement_problems と同じ条件（コートヤードがキーの穴の中・
    柱・押さえの足・ねじの穴から 0.2 以上）＋ ほかの足跡のコートヤードと重ならない（DRC）＋ ピンのランドの 2 列のまわり 0.25 に
    表の銅が無い（列の間＝本体の下は、ランドどうしを結ぶ線がくぐってよい: 595 と同じ）。GND のビアは動かせるので見ない。
    見直し 4 回目 致命 1: 最初は表の銅の空きだけで選び、枠の柱に 0.65 重なっていた。"""
    import click_layout as LY
    from foundry.project import load
    lay = LY.Layout(load("cckb-click"))
    s = lay.s
    posts = lay.post_rects()
    feet = [(c, s.HOLDDOWN_D / 2) for _, c, kind in lay.screws() if kind == "holddown"]
    holes = [(c, s.SCREW_HOLE_D / 2 + 0.2) for _, c, kind in lay.screws()]
    m = base_maps(without_gnd_vias(d))
    g = m["g"]
    dF = edt(m["cuF"])
    cx, cy = TCA_COURTYARD if TCA_ROT == 0 else TCA_COURTYARD[::-1]
    lo, hi, half = TCA_ROW - TCA_PAD[0] / 2, TCA_ROW + TCA_PAD[0] / 2, 3.5 * TCA_PITCH + TCA_PAD[1] / 2

    def near(x0, y0, x1, y1):
        i0, j0 = g.ij((x0, y1))
        i1, j1 = g.ij((x1, y0))
        return dF[i0:i1 + 1, j0:j1 + 1].min()
    out = []
    for k in lay.keys:
        h = lay.hole(k)
        for x in np.arange(h[0] + cx, h[2] - cx + 1e-9, step):
            for y in np.arange(h[1] + cy, h[3] - cy + 1e-9, step):
                box = (x - cx, y - cy, x + cx, y + cy)
                if any(LY.rect_gap(box, p) < 0.2 for p in posts):
                    continue
                if any(LY.circle_rect_gap(c, r, box) < 0.2 for c, r in feet + holes):
                    continue
                if any(LY.rect_gap(box, tuple(c["box"])) < 0.0 for c in d["courtyards"]):   # DRC の courtyards_overlap
                    continue
                if TCA_ROT == 0:
                    cols = [(x - hi, y - half, x - lo, y + half), (x + lo, y - half, x + hi, y + half)]
                else:
                    cols = [(x - half, y - hi, x + half, y - lo), (x - half, y + lo, x + half, y + hi)]
                if min(near(*c) for c in cols) < CLEAR + 0.05:
                    continue
                out.append((round(float(x), 2), round(float(y), 2), k.i))
    return out


def tca_pads():
    """TSSOP-16 のランド {番号: 外接の矩形}。TCA_ROT = 0: 1〜8 番が左の列（1 番が上）。90: KiCad で反時計回りに 90°
    （板の上から見て反時計回り。1 番は左下の角へ）。kits_drc_trial.py が足跡を同じ角度に回す。"""
    out = {}
    cx, cy = TCA_AT
    w, h = TCA_PAD if TCA_ROT == 0 else TCA_PAD[::-1]
    for n in range(1, 17):
        if n <= 8:
            x, y = -TCA_ROW, (3.5 - (n - 1)) * TCA_PITCH
        else:
            x, y = TCA_ROW, (-3.5 + (n - 9)) * TCA_PITCH
        if TCA_ROT == 90:
            x, y = -y, x
        out[n] = (cx + x - w / 2, cy + y - h / 2, cx + x + w / 2, cy + y + h / 2)
    return out


def legs(edge, c, variant=None):
    """口の 4 本の脚の中心（GND・SDA・SCL・INT の順。縁に沿って +y／+x の向きに並べる）。"""
    v = VARIANTS[variant or VARIANT]
    inset = v["leg"] - v["out"]                      # 枠の外面から脚の中心まで
    offs = [(-1.5 + k) * A_PITCH for k in range(4)]
    if edge == "右":
        return [(FRAME[0] - inset, c + o) for o in offs]
    if edge == "左":
        # キットは付け替えても平面の中で回るだけ（裏返らない）。右の口を 180° 回すと左の口 → 左は並びが逆（GND が +y の端）。
        # 手前は右を −90° 回した物 → +x の向きに同じ並び（見直し 6 回目 致命 1: 左だけ鏡写しで、同じキットが付かなかった）
        return [(-FRAME[0] + inset, c - o) for o in offs]
    return [(c + o, -FRAME[1] + inset) for o in offs]


def deepest(variant):
    """コネクタのいちばん奥（脚の奥の縁）の、枠の外面からの距離。"""
    v = VARIANTS[variant]
    return (v["depth"] if "depth" in v else v["leg"] + v["end"]) - v["out"]


def pad_rect(edge, p):
    """案 D のパッド（x0, y0, x1, y1）。左右の口は奥行きが x、手前は y。"""
    a, w = D_PAD[0] / 2, D_PAD[1] / 2
    hx, hy = (w, a) if edge in ("左", "右") else (a, w)
    return (p[0] - hx, p[1] - hy, p[0] + hx, p[1] + hy)


def pegs(edge, c):
    """案 D の位置決めの穴の中心 2 つ。"""
    off, d_in = D_PEG[0], D_PEG[1]
    if edge == "右":
        return [(FRAME[0] - d_in, c + s * off) for s in (-1, 1)]
    if edge == "左":
        return [(-FRAME[0] + d_in, c + s * off) for s in (-1, 1)]
    return [(c + s * off, -FRAME[1] + d_in) for s in (-1, 1)]


def port_free_smd(m, edge, c):
    """案 D の 4 つのパッド（表）と位置決めの穴 2 つが、銅・禁止域・穴に当たらないか。"""
    g = m["g"]
    for p in legs(edge, c):
        x0, y0, x1, y1 = pad_rect(edge, p)
        i0, j0 = g.ij((x0, y1))
        i1, j1 = g.ij((x1, y0))
        if i0 < 0 or j0 < 0 or i1 >= g.ny or j1 >= g.nx:
            return False
        sl = (slice(i0, i1 + 1), slice(j0, j1 + 1))
        if m["dF"][sl].min() < CLEAR + SAFE or m["koF"][sl].min() <= SAFE or m["vkoF"][sl].min() < 0:
            return False
        if m["hole"][sl].min() < HOLE_CLEAR + SAFE:
            return False
    r = D_PEG[2] / 2
    for q in pegs(edge, c):
        i, j = g.ij(q)
        if m["hole"][i, j] < r + HOLE_TO_HOLE or m["dF"][i, j] < r + HOLE_CLEAR + SAFE or m["dB"][i, j] < r + HOLE_CLEAR + SAFE:
            return False
    return True


# --- 地図 ----------------------------------------------------------------------------------
def base_maps(d):
    """端子以外の銅（表・裏）・穴・禁止域・縁を、距離の地図にする。XIAO の SMD のランドは Plus 用に置き換えるので外す。"""
    g = Grid(d)
    m = {"g": g}
    keep = lambda it: not (it.get("ref", "").startswith("U_MCU.") and "poly" in it      # noqa: E731
                           and np.ptp([p[0] for poly in it["poly"] for p in poly]) > 1.0)
    for k in ("F", "B"):
        m["cu" + k] = raster(g, [it for it in d[k] if keep(it)])
        m["ko" + k] = edt(raster(g, d["keepout"][k]))
        # 縁の 0.32 の帯（EDGE_KEEPOUT: 銅と外形の隙 0.3）を除いた物。半穴は縁に掛ける接点なので、口の所だけこの帯から外す
        m["kox" + k] = edt(raster(g, [it for it in d["keepout"][k] if it.get("ref") != "EDGE_KEEPOUT"]))
        m["vko" + k] = edt(raster(g, d["via_keepout"][k]))
    m["hole"] = edt(raster(g, [{"circle": h["at"], "d": h["d"]} for h in d["holes"]]))
    edge = np.ones((g.ny, g.nx), bool)
    edge[1:-1, 1:-1] = False
    m["edge"] = edt(edge) + G / 2      # 端の升の中心は外形から G/2 内
    return m


def leg_free(m, p, variant=None):
    g = m["g"]
    v = VARIANTS[variant or VARIANT]
    i, j = g.ij(p)
    i, j = min(max(i, 0), g.ny - 1), min(max(j, 0), g.nx - 1)     # 半穴の中心は外形の線の上 → いちばん端の升で見る
    land = v["land"]
    need = land / 2 + CLEAR
    ko = "kox" if v["out"] == 0.0 else "ko"
    return (m["dF"][i, j] >= need and m["dB"][i, j] >= need and m["hole"][i, j] >= v["drill"] / 2 + HOLE_TO_HOLE
            and m[ko + "F"][i, j] > land / 2 and m[ko + "B"][i, j] > land / 2
            and m["vkoF"][i, j] > land / 2 and m["vkoB"][i, j] > land / 2)


def leg_scan(m, variant=None, screws=None):
    """縁に沿って口の中心を 0.05 ずつ動かし、4 本の脚が銅・穴・禁止域に当たらず、面がねじの柱に掛からない範囲。
    コネクタがキャップの端より外に収まらない置き方なら空（見直し 2 回目 致命 1）。"""
    variant = variant or VARIANT
    if deepest(variant) > VARIANTS[variant].get("cap_limit", CAP_EDGE - CAP_GAP):
        return {"左": [], "右": [], "手前": []}
    screws = screws if screws is not None else S.SCREWS_PERIMETER + S.SCREWS_SPARE + S.SCREWS_COVER
    m.setdefault("dF", edt(m["cuF"]))
    m.setdefault("dB", edt(m["cuB"]))
    out = {}
    for edge, lo, hi in (("左", -45.0, 45.0), ("右", -45.0, 45.0), ("手前", -140.0, 140.0)):
        ok = []
        for c in np.arange(lo, hi, 0.05):
            if edge == "手前":
                clash = any(abs(c - sx) < A_HALF + SCREW_KEEP for sx, sy in screws if sy < -40) \
                    or abs(c) + A_HALF > FRAME[0] - CORNER
            else:
                side = 1 if edge == "右" else -1
                clash = any(abs(c - sy) < A_HALF + SCREW_KEEP for sx, sy in screws if sx * side > 140) \
                    or abs(c) + A_HALF > FRAME[1] - CORNER        # 面が枠の角に掛からない（見直し 3 回目 軽微 2）
            smd = VARIANTS[variant].get("kind") == "smd"
            if not clash and (port_free_smd(m, edge, c) if smd
                              else all(leg_free(m, p, variant) for p in legs(edge, c, variant))):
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


def pick(sp, prefer):
    """範囲（幅 1.0 以上）の中で prefer にいちばん近い所（範囲の端から 0.5 内へ）。"""
    best = None
    for a, b in spans(sp):
        if b - a < 1.0:
            continue
        c = min(max(prefer, a + 0.5), b - 0.5)
        if best is None or abs(c - prefer) < abs(best - prefer):
            best = c
    return best


# --- 道を探す --------------------------------------------------------------------------------
def route(g, free, via_ok, starts, goals):
    """free: (2, ny, nx)。starts・goals: 升 (層, i, j) の集まり。最短の道 [(層, i, j)...] と長さ（ビアは VIA_COST）。"""
    ny, nx = g.ny, g.nx
    idx = -np.ones(free.shape, np.int64)
    idx[free] = np.arange(free.sum())
    rows, cols, w = [], [], []
    for L in (0, 1):
        for di, dj, c in ((0, 1, G), (1, 0, G), (1, 1, G * 1.4142), (1, -1, G * 1.4142)):
            if dj >= 0:
                a = idx[L, 0:ny - di, 0:nx - dj]
                b = idx[L, di:ny, dj:nx]
            else:
                a = idx[L, 0:ny - di, -dj:nx]
                b = idx[L, di:ny, 0:nx + dj]
            mk = (a >= 0) & (b >= 0)
            if di and dj:            # 斜めは、角を挟む 2 つの升も空いているときだけ（角を擦らない）
                if dj > 0:
                    c1, c2 = idx[L, 0:ny - di, dj:nx], idx[L, di:ny, 0:nx - dj]
                else:
                    c1, c2 = idx[L, 0:ny - di, 0:nx + dj], idx[L, di:ny, -dj:nx]
                mk &= (c1 >= 0) & (c2 >= 0)
            rows.append(a[mk])
            cols.append(b[mk])
            w.append(np.full(mk.sum(), c))
    mk = via_ok & (idx[0] >= 0) & (idx[1] >= 0)
    rows.append(idx[0][mk])
    cols.append(idx[1][mk])
    w.append(np.full(mk.sum(), VIA_COST))
    n = int(free.sum())
    A = coo_matrix((np.concatenate(w), (np.concatenate(rows), np.concatenate(cols))), shape=(n, n)).tocsr()
    src = sorted({int(idx[s]) for s in starts if idx[s] >= 0})
    dst = np.array(sorted({int(idx[t]) for t in goals if idx[t] >= 0}))
    if not src or not dst.size:
        return None
    dist, pred, _ = dijkstra(A, directed=False, indices=src, return_predecessors=True, min_only=True)
    k = int(dst[np.argmin(dist[dst])])
    if not np.isfinite(dist[k]):
        return None
    where = np.argwhere(free)
    path = []
    while k >= 0:
        path.append(tuple(int(v) for v in where[k]))
        k = pred[k]
    return path[::-1], float(dist[idx[path[0]]])


def nets(ports):
    """(名前, 端子 a, 端子 b)。端子は ("pin", ピン) / ("tca", 番号) / ("leg", (口, 何本目))。
    順: XIAO と切り替え IC の間（SCL・SDA・RESET）→ 口の INT（XIAO の角から口まで直に）→ 切り替え IC と口の間。
    1 本ずつ引くので順で結果が変わる（NET_ORDER の順に並べ替える）。"""
    out = [("SCL", ("pin", PIN_USE["SCL"]), ("tca", TCA_PINS["SCL"])),
           ("SDA", ("pin", PIN_USE["SDA"]), ("tca", TCA_PINS["SDA"])),
           ("RESET", ("pin", PIN_USE["RESET"]), ("tca", TCA_PINS["RESET"]))]
    out += [(f"INT_{e}", ("pin", PIN_USE[f"INT_{e}"]), ("leg", (e, 3))) for e in ports]
    for e in ports:
        out += [(f"SDA_{e}", ("tca", TCA_PINS[f"SD{CH[e]}"]), ("leg", (e, 1))),
                (f"SCL_{e}", ("tca", TCA_PINS[f"SC{CH[e]}"]), ("leg", (e, 2)))]
    by = {n[0]: n for n in out}
    return [by[n] for n in NET_ORDER if n in by] + [n for n in out if n[0] not in NET_ORDER]


# XIAO の GND ピンから上へ、新しい線を通さない帯（表）。奥の列から出る線が GND ピンの上に柵を作って、XIAO の GND が
# 電池の GND から切れた（見直し 4 回目 重要 1）。GND のベタがここを通って外へ出る
GND_LANE = (-139.6, -30.1, -137.6, -23.0)
# 新しい線に囲まれて浮く GND のビア（XIAO の左脇の小さなベタの島。DRC の via_dangling と未配線で分かった）→ 消す物に入れる
ISOLATED_GND_VIAS = [(-142.5, -28.1), (-142.625, -30.625)]
MOVE_VIA_R = LAND / 2 + CLEAR + VIA_R + 0.05   # 脚の中心からこの内の GND のビア（縫いのビア）は動かす物として外す（1.2）


def drop_gnd_vias(d, leg_pts):
    """脚の近くの GND のビアを除いた板（縫いのビアは動かせる）と、除いた数。"""
    near = lambda v: any(np.hypot(v[0] - x, v[1] - y) < MOVE_VIA_R for x, y in leg_pts)      # noqa: E731
    out = dict(d)
    gone = set()
    for k in ("F", "B"):
        keep = []
        for it in d[k]:
            if "via" in it and it["net"] == "GND" and near(it["via"]):
                gone.add(tuple(it["via"]))
                continue
            keep.append(it)
        out[k] = keep
    return out, sorted(gone)


def trial(d, ports):
    """Plus のピン → TCA9546A → 口、と口の INT → Plus のピン（kits-study §5 の案 P）を 1 本ずつ引く。
    端子（その線の両端）は、その線を探すときだけ障害物から外す。引いた線は銅として残す。"""
    lp = {(e, k): p for e, c in ports.items() for k, p in enumerate(legs(e, c))}
    peg_pts = [q for e, c in ports.items() for q in pegs(e, c)] if SMD else []
    d, moved = drop_gnd_vias(d, list(lp.values()) + peg_pts)
    # 切り替え IC のコートヤード（＋0.5）の中の GND のビアも動かす（置き場所の候補は GND のビアを見ずに選んでいる。
    # 残すと IC のランドの真下に来た: DRC で分かった）
    hx, hy = TCA_COURTYARD if TCA_ROT == 0 else TCA_COURTYARD[::-1]
    under = lambda v: abs(v[0] - TCA_AT[0]) <= hx + 0.5 and abs(v[1] - TCA_AT[1]) <= hy + 0.5     # noqa: E731
    gone = sorted({tuple(it["via"]) for it in d["F"] if "via" in it and it["net"] == "GND" and under(it["via"])})
    d = dict(d, F=[it for it in d["F"] if not ("via" in it and tuple(it["via"]) in gone)],
             B=[it for it in d["B"] if not ("via" in it and tuple(it["via"]) in gone)])
    moved = sorted(set(moved) | set(gone) | {v for v in ISOLATED_GND_VIAS})
    m = base_maps(d)
    m["moved_vias"] = moved
    g = m["g"]
    xp = xiao_pads(d)
    tp = tca_pads()
    # 端子の升は「升の中心がランドの中（縁から 0.05 内）」で決める（塗りで決めると縁の外の升が入る: DRC で分かった）。
    # ほかの線にとっての障害物は塗り（大きめ）を使う
    yy, xx = np.mgrid[0:g.ny, 0:g.nx]
    cx, cy = g.x0 + xx * G, g.y1 - yy * G

    def inside_rect(r, e=0.05):
        return (cx >= r[0] + e) & (cx <= r[2] - e) & (cy >= r[1] + e) & (cy <= r[3] - e)

    terms, obst = {}, {}
    for name, shape in plus_bottom(d):          # Plus の裏の銅: そのピンの線にとってだけ障害物でない
        obst[("pin", name + "_bottom")] = {"F": raster(g, [shape])}
    for n, r in xp.items():
        terms[("pin", n)] = {"F": inside_rect(r)}
        obst[("pin", n)] = {"F": raster(g, [rect(*r)])}
    for n, r in tp.items():
        terms[("tca", n)] = {"F": inside_rect(r)}
        obst[("tca", n)] = {"F": raster(g, [rect(*r)])}
    for key, p in lp.items():
        if SMD:                 # 表のパッドだけ（裏は空き）
            r = pad_rect(key[0], p)
            terms[("leg", key)] = {"F": inside_rect(r)}
            obst[("leg", key)] = {"F": raster(g, [rect(*r)])}
            continue
        c = np.hypot(cx - p[0], cy - p[1]) <= LAND / 2 - 0.1
        terms[("leg", key)] = {"F": c, "B": c}
        oc = raster(g, [{"circle": p, "d": LAND}])
        obst[("leg", key)] = {"F": oc, "B": oc}
    peg_hole = edt(raster(g, [{"circle": q, "d": D_PEG[2]} for q in peg_pts])) if peg_pts else None
    routed = {"F": raster(g, [rect(*GND_LANE)]) if GND_LANE else np.zeros((g.ny, g.nx), bool),
              "B": np.zeros((g.ny, g.nx), bool)}
    routed_vias = []
    res = []
    for name, a, b in nets(ports):
        cu = {}
        for k in ("F", "B"):
            own = {(t[0], t[1] + "_bottom") for t in (a, b) if t[0] == "pin"}
            others = [t[k] for key, t in obst.items() if k in t and key not in (a, b) and key not in own]
            cu[k] = m["cu" + k] | routed[k] | (np.any(others, axis=0) if others else False)
        dF, dB = edt(cu["F"]), edt(cu["B"])
        own = {t[1] for t in (a, b) if t[0] == "leg"}       # 自分の脚の穴は、自分の線が着く所なので穴の隙を見ない
        if SMD:
            hole = np.minimum(m["hole"], peg_hole)
        else:
            hole = np.minimum(m["hole"], edt(raster(g, [{"circle": p, "d": DRILL} for key, p in lp.items() if key not in own])))
        free = np.stack([
            (dF >= TRACK_HALF + CLEAR + SAFE) & (m["koF"] > TRACK_HALF + SAFE) & (hole >= HOLE_CLEAR + TRACK_HALF + SAFE)
            & (m["edge"] >= EDGE_CLEAR + TRACK_HALF + SAFE),
            (dB >= TRACK_HALF + CLEAR + SAFE) & (m["koB"] > TRACK_HALF + SAFE) & (hole >= HOLE_CLEAR + TRACK_HALF + SAFE)
            & (m["edge"] >= EDGE_CLEAR + TRACK_HALF + SAFE)])
        # XIAO のモジュールの外形の中では層を替えない（足跡の貫通にされて、Plus の裏の輪に近づく: 見直し 5 回目 重要 1）
        mx0, my0 = S.XIAO_AT[0] - S.XIAO_L / 2 - VIA_R, S.XIAO_AT[1] - S.XIAO_W / 2 - VIA_R
        mx1, my1 = S.XIAO_AT[0] + S.XIAO_L / 2 + VIA_R, S.XIAO_AT[1] + S.XIAO_W / 2 + VIA_R
        in_module = (cx >= mx0) & (cx <= mx1) & (cy >= my0) & (cy <= my1)
        via_ok = ~in_module & ((dF >= VIA_R + CLEAR + SAFE) & (dB >= VIA_R + CLEAR + SAFE)
                  & (m["koF"] > VIA_R + SAFE) & (m["koB"] > VIA_R + SAFE) & (m["vkoF"] > VIA_R + SAFE) & (m["vkoB"] > VIA_R + SAFE)
                  & (hole >= HOLE_TO_HOLE + VIA_DRILL / 2 + SAFE) & (m["edge"] >= EDGE_CLEAR + VIA_R + SAFE))
        for v in routed_vias:          # 引いた線のビアどうし
            via_ok &= ~(np.hypot(*np.ogrid[-v[0]:g.ny - v[0], -v[1]:g.nx - v[1]]) * G < 2 * VIA_R + CLEAR + SAFE)
        # 端子の上（その線の銅の上）は線の中心を置いてよい。ピンのランドの中心線にはビアを打ってよい（今の D2〜D6 と同じ）
        cells = {}
        for t in (a, b):
            cells[t] = []
            for L, k in ((0, "F"), (1, "B")):
                if k in terms[t]:
                    free[L] |= terms[t][k]
                    cells[t] += [(L, i, j) for i, j in np.argwhere(terms[t][k])]
            if t[0] == "pin":
                x0, y0, x1, y1 = xp[t[1]]
                _, _, front, back = xiao_geom(d)
                # ランドの中の貫通は、モジュールの縁より外（輪がモジュールに掛からない）にだけ
                y1 = min(y1, front - VIA_R) if y0 < front else y1
                y0 = max(y0, back + VIA_R) if y1 > back else y0
                if y1 < y0:
                    continue
                i0, j0 = g.ij((x0, y1))
                i1, j1 = g.ij((x1, y0))
                jc = (j0 + j1) // 2
                # 足跡の中の貫通のランド（足跡の一部）なので、表の XIAO_UNDERSIDE（表の銅の禁止）は見ない
                okv = (dB[i0:i1 + 1, jc] >= VIA_R + CLEAR + SAFE) & (m["koB"][i0:i1 + 1, jc] > VIA_R + SAFE) \
                    & (m["vkoB"][i0:i1 + 1, jc] > VIA_R + SAFE)
                via_ok[i0:i1 + 1, jc] |= okv
                free[1][i0:i1 + 1, jc] |= okv
            if t[0] == "leg" and not SMD:       # 脚は穴なので、ランドの上で表と裏を行き来できる
                via_ok |= terms[t]["F"]
        if SMD:                 # 表のパッドの中と縁から VIA_R + CLEAR にはビアを打たない（はんだがビアに吸われる）
            for t_ in (a, b):
                if t_[0] == "leg":
                    via_ok &= edt(raster(g, [rect(*pad_rect(t_[1][0], lp[t_[1]]))])) > VIA_R + CLEAR + SAFE
        r = route(g, free, via_ok, cells[a], cells[b])
        if r is None:
            res.append({"net": name, "ok": False})
            print(f"{name}: 道の候補が無い")
            continue
        path, cost = r
        on_leg = np.any([terms[t]["F"] for t in (a, b) if t[0] == "leg" and not SMD] or [np.zeros((g.ny, g.nx), bool)], axis=0)
        changes = [(p[1], p[2]) for p, q in zip(path, path[1:]) if p[0] != q[0]]
        vias = [c for c in changes if not on_leg[c]]          # 脚の穴の上で層を替えるのはビアではない
        for L, k in ((0, "F"), (1, "B")):
            mk = np.zeros((g.ny, g.nx), bool)
            for (l, i, j) in path:
                if l == L:
                    mk[i, j] = True
            routed[k] |= edt(mk) <= TRACK_HALF
        for i, j in vias:
            routed["F"] |= np.hypot(*np.ogrid[-i:g.ny - i, -j:g.nx - j]) * G <= VIA_R
            routed["B"] |= np.hypot(*np.ogrid[-i:g.ny - i, -j:g.nx - j]) * G <= VIA_R
            routed_vias.append((i, j))
        length = cost - VIA_COST * len(changes)
        res.append({"net": name, "ok": True, "length": round(length, 1), "vias": len(vias),
                    "path": [(l, *g.xy(i, j)) for (l, i, j) in path], "via_at": [g.xy(i, j) for i, j in vias],
                    "ends": [list(a), list(b)]})
        print(f"{name}: 長さ {length:.0f} mm・ビア {len(vias)}")
    return m, res, xp, tp, lp


# --- 絵 ------------------------------------------------------------------------------------
def draw_trial(g, res, tp, lp, scan, out, note=""):
    img = plt.imread(ROOT / "build" / "cckb-click" / "pcb_F.png")
    fig, ax = plt.subplots(figsize=(18, 7.8))
    ax.imshow(img, extent=[g.x0, g.x1, g.y0, g.y1], alpha=0.45)
    cols = {"左": "#1f77b4", "右": "#d62728", "手前": "#2ca02c"}
    for r in res:
        if not r["ok"]:
            continue
        c = next((v for k, v in cols.items() if r["net"].endswith(k)), "#9467bd")
        for L, ls in ((0, "-"), (1, "--")):
            pts = [(x, y) if l == L else (np.nan, np.nan) for (l, x, y) in r["path"]]
            xs, ys = zip(*pts)
            ax.plot(xs, ys, ls, color=c, lw=1.4)
        for x, y in r["via_at"]:
            ax.plot(x, y, "o", mfc="none", mec="k", ms=5)
    for rr in tp.values():
        ax.add_patch(plt.Rectangle((rr[0], rr[1]), rr[2] - rr[0], rr[3] - rr[1], fc="orange", ec="k", lw=0.4))
    ax.text(TCA_AT[0] + 4, TCA_AT[1] + 3, "切り替え IC TCA9546A（仮の位置）", fontsize=10)
    for (e, k), p in lp.items():
        ax.add_patch(plt.Circle(p, LAND / 2, fc=cols[e], ec="k", lw=0.5))
    for e, sp in scan.items():
        for a, b in spans(sp):
            if e == "手前":
                ax.plot([a, b], [g.y0 - 1.2] * 2, color=cols[e], lw=5, solid_capstyle="butt")
            else:
                x = g.x1 + 1.2 if e == "右" else g.x0 - 1.2
                ax.plot([x, x], [a, b], color=cols[e], lw=5, solid_capstyle="butt")
    ax.set_title("試しに引いた線（実線 = 表・破線 = 裏・○ = ビア）。丸 = 口の接点・縁の太線 = 接点が銅に当たらない口の中心の範囲。" + note,
                 fontsize=10)
    ax.set_xlim(g.x0 - 3, g.x1 + 3)
    ax.set_ylim(g.y0 - 3, g.y1 + 3)
    ax.set_aspect("equal")
    fig.tight_layout()
    fig.savefig(out, dpi=110)
    plt.close(fig)


BOARD_TESTS = ["test_no_copper_where_the_antenna_the_xiao_pads_the_screw_heads_and_the_cell_are",
               "test_no_via_under_a_switch_body_in_a_pad_or_under_the_cell",
               "test_both_layers_are_poured_and_every_gnd_smd_pad_has_its_own_via",
               "test_no_gnd_strip_ends_far_from_a_via", "test_no_long_gnd_island_hangs_on_a_single_via",
               "test_each_decoupling_capacitor_returns_to_its_ic_without_a_detour",
               "test_no_silk_text_sits_on_a_mask_opening",
               "test_the_rows_leave_the_xiao_on_the_back_and_nothing_else_is_on_top_under_it",
               "test_the_battery_sense_line_keeps_away_from_the_row_lines", "test_no_via_sits_on_the_test_pad"]


def board_checks(pcb):
    """この板の基板の検査（tests/test_cckb_click_board.py）を、試しの板（Plus の裏の仮のランドを抜いて塗り直した物）にかける。
    DRC だけでは見えない、この板の決まり（GND の帯の長さ・ランドの中のビア…）を見る（見直し 5 回目 致命 1）。"""
    sys.path.insert(0, str(ROOT / "tests"))
    import test_cckb_click_board as T
    from foundry import paths
    f = facts_of(pcb, T, paths)
    res = {}
    for name in BOARD_TESTS:
        try:
            getattr(T, name)(f)
            res[name] = "通る"
        except AssertionError as e:
            res[name] = "赤: " + str(e).split("\n")[0][:400]
    return res


def trial_copper(d, t):
    """試しの板の銅（元の板 − 動かす GND のビア ＋ 引いた線・ビア ＋ TCA のランド ＋ 口の脚 ＋ 足した GND のビア）を d の形で。"""
    gone = {tuple(v) for v in t["moved_vias"]}
    out = {k: [it for it in d[k] if not ("via" in it and tuple(it["via"]) in gone)] for k in ("F", "B")}
    for r in t["routes"]:
        if not r["ok"]:
            continue
        pts = r["path"]
        for a, b in zip(pts, pts[1:]):
            if a[0] == b[0]:
                out["F" if a[0] == 0 else "B"].append({"seg": [a[1:], b[1:]], "w": 2 * TRACK_HALF})
        for v in r["via_at"]:
            for k in ("F", "B"):
                out[k].append({"via": v, "d": 2 * VIA_R})
    global TCA_AT, TCA_ROT
    TCA_AT, TCA_ROT = tuple(t["tca_at"]), t.get("tca_rot", 0)
    out["F"] += [rect(*r) for r in tca_pads().values()] + [rect(*r) for r in t["xiao_pads"].values()]
    for key, p in t["legs"].items():
        if t.get("kind") == "smd":
            out["F"].append(rect(*pad_rect(key[:-1], p)))
            continue
        for k in ("F", "B"):
            out[k].append({"circle": p, "d": LAND})
    holes = list(d["holes"]) + [{"at": q, "d": D_PEG[2]} for qs in t.get("pegs", {}).values() for q in qs]
    out["holes"] = holes
    for v in t.get("extra_gnd_vias", []):
        for k in ("F", "B"):
            out[k].append({"via": v, "d": 2 * VIA_R})
    return dict(d, **out)


def stitch_spot(d, t, at, allowed=None, reach=6.0):
    """at のいちばん近くで、GND のビア（φ0.6）を打てる所（銅・穴・禁止域・縁から離れる・XIAO のモジュールの外）。
    allowed: 打ってよい点の一覧（kits_strip_points.py: at と同じベタの切れ端の中で、裏にもベタがある所）。無ければ None。"""
    dd = trial_copper(d, t)
    m = base_maps(dd)
    g = m["g"]
    dF, dB = edt(m["cuF"]), edt(m["cuB"])
    yy, xx = np.mgrid[0:g.ny, 0:g.nx]
    cx, cy = g.x0 + xx * G, g.y1 - yy * G
    mod = ((np.abs(cx - S.XIAO_AT[0]) <= S.XIAO_L / 2 + VIA_R) & (np.abs(cy - S.XIAO_AT[1]) <= S.XIAO_W / 2 + VIA_R))
    ok = (~mod & (dF >= VIA_R + CLEAR + SAFE) & (dB >= VIA_R + CLEAR + SAFE) & (m["koF"] > VIA_R + SAFE)
          & (m["koB"] > VIA_R + SAFE) & (m["vkoF"] > VIA_R + SAFE) & (m["vkoB"] > VIA_R + SAFE)
          & (m["hole"] >= HOLE_TO_HOLE + VIA_DRILL / 2 + SAFE) & (m["edge"] >= EDGE_CLEAR + VIA_R + SAFE)
          & (np.hypot(cx - at[0], cy - at[1]) <= reach))
    if allowed is not None:
        mask = np.zeros_like(ok)
        for x, y in allowed:
            i, j = g.ij((x, y))
            if 0 <= i < g.ny and 0 <= j < g.nx:
                mask[max(0, i - 1):i + 2, max(0, j - 1):j + 2] = True
        ok &= mask
    if not ok.any():
        return None
    dist = np.where(ok, np.hypot(cx - at[0], cy - at[1]), np.inf)
    i, j = np.unravel_index(np.argmin(dist), dist.shape)
    return [round(float(cx[i, j]), 3), round(float(cy[i, j]), 3)]


def gnd_pad_via(d, t, p, s, upto=4.0):
    """パッドの中心 p から内向き s へ真っすぐ、パッドの端の先で GND のビアを打てて、そこまでのスタブ（表・幅 0.2）が
    ほかの銅に当たらない、いちばん近い所（stitch_spot だけだとスタブがほかの線をまたいだ: DRC の tracks_crossing で分かった）。"""
    dd = trial_copper(d, t)
    edge = "手前" if abs(p[1] + FRAME[1]) < 5 else ("右" if p[0] > 0 else "左")
    pad = rect(*pad_rect(edge, p))
    dd = dict(dd, F=[it for it in dd["F"] if it != pad])          # 自分のパッドはスタブの障害物にしない
    m = base_maps(dd)
    g = m["g"]
    dF, dB = edt(m["cuF"]), edt(m["cuB"])
    x0, y0, x1, y1 = pad_rect(edge, p)
    for k in range(int(round(upto / G))):
        r = k * G
        v = (p[0] + s[0] * r, p[1] + s[1] * r)
        # ビアの縁はパッドの縁から 0.2 以上（はんだを吸わない）
        if x0 - VIA_R - 0.2 < v[0] < x1 + VIA_R + 0.2 and y0 - VIA_R - 0.2 < v[1] < y1 + VIA_R + 0.2:
            continue
        v = (p[0] + s[0] * r, p[1] + s[1] * r)
        i, j = g.ij(v)
        if not (dF[i, j] >= VIA_R + CLEAR + SAFE and dB[i, j] >= VIA_R + CLEAR + SAFE and m["koF"][i, j] > VIA_R + SAFE
                and m["koB"][i, j] > VIA_R + SAFE and m["vkoF"][i, j] > VIA_R + SAFE and m["vkoB"][i, j] > VIA_R + SAFE
                and m["hole"][i, j] >= HOLE_TO_HOLE + VIA_DRILL / 2 + SAFE):
            continue
        seg = [g.ij((p[0] + s[0] * q, p[1] + s[1] * q)) for q in np.arange(0.0, r, G / 2)]
        if all(dF[a, b] >= TRACK_HALF + CLEAR + SAFE and m["hole"][a, b] >= TRACK_HALF + HOLE_CLEAR + SAFE for a, b in seg):
            return [round(float(v[0]), 3), round(float(v[1]), 3)]
    return None


def stitch(trial_path, rounds=5):
    """GND の帯がビアから遠い所（この板の gnd_far・上限 15 mm）に、打てるいちばん近い所へ GND のビアを足して、
    DRC と基板の検査をかけ直す。通るか、打てる所が無くなるまで（見直し 5 回目 致命 1）。"""
    import subprocess
    sys.path.insert(0, str(ROOT / "tests"))
    import test_cckb_click_board as T
    from foundry import paths
    d = json.loads((OUT / "copper.json").read_text())
    tp = Path(trial_path)
    t = json.loads(tp.read_text())
    t["extra_gnd_vias"] = []                      # 前の回の分は捨てて、最初から打ち直す
    tp.write_text(json.dumps(t, ensure_ascii=False))
    for n in range(rounds):
        t = json.loads(tp.read_text())
        r = subprocess.run([paths.KICAD_PYTHON, str(HERE / "tools" / "kits_drc_trial.py"), str(tp), str(OUT / "drc")],
                           capture_output=True, text=True)
        drc = json.loads((OUT / "drc" / "result.json").read_text())
        facts = facts_of(OUT / "drc" / "clean.kicad_pcb", T, paths)
        far = T.gnd_far(facts)
        worst = max(far.items(), key=lambda kv: kv[1][0])
        print(f"[{n}] DRC 違反 {drc['violations_total']}（{drc['kinds_all']}）・未配線 {drc['unconnected_total']}・"
              f"gnd_far {', '.join(f'{k} {v[0]:.1f}' for k, v in far.items())}・足した GND のビア {len(t.get('extra_gnd_vias', []))}")
        if worst[1][0] <= T.GND_REACH_MAX:
            return t
        pts_file = OUT / "drc" / "strip_points.json"
        subprocess.run([paths.KICAD_PYTHON, str(HERE / "tools" / "kits_strip_points.py"), str(OUT / "drc" / "clean.kicad_pcb"),
                        worst[0], str(worst[1][1][0]), str(worst[1][1][1]), str(pts_file)], capture_output=True, text=True)
        allowed = json.loads(pts_file.read_text()) if pts_file.exists() else []
        spot = stitch_spot(d, t, worst[1][1], allowed=allowed, reach=40.0)
        if spot is None:
            print("  打てる所が無い:", worst)
            return t
        t.setdefault("extra_gnd_vias", []).append(spot)
        tp.write_text(json.dumps(t, ensure_ascii=False))
    return t


def facts_of(pcb, T, paths):
    import subprocess
    import tempfile
    out = Path(tempfile.mkdtemp()) / "facts.json"
    r = subprocess.run([paths.KICAD_PYTHON, str(ROOT / "projects/cckb/tools/board_facts.py"), str(pcb), str(out)]
                       + [T._arg(v) for v in T.regions().values()], cwd=ROOT, capture_output=True, text=True)
    if not (r.returncode == 0 and r.stdout.startswith("OK")):
        raise SystemExit(r.stdout + r.stderr)
    f = json.loads(out.read_text())
    f["region"] = {n: f["copper_in"][i]["area"] for i, n in enumerate(T.regions())}
    return f


def search_orders(d, ports, n=140, seed=7, int_left=("D9", "D1", "D13")):
    """引く順を乱数で変えて道を探す（1 本ずつ引くので順で結果が変わる）。全部の線に道があった (順, 左の INT のピン) の一覧。
    結果を NET_ORDER・PIN_USE に写して使う（見直し 6 回目 軽微 3: 探し方をコードに残す）。"""
    import contextlib
    import io
    import random
    global NET_ORDER
    rnd = random.Random(seed)
    names = [x[0] for x in nets(ports)]
    found = []
    for it in range(n):
        if "左" in ports:
            PIN_USE["INT_左"] = int_left[it % len(int_left)]
        NET_ORDER = rnd.sample(names, len(names))
        with contextlib.redirect_stdout(io.StringIO()):
            _, res, _, _, _ = trial(d, ports)
        bad = [r["net"] for r in res if not r["ok"]]
        print(it, PIN_USE.get("INT_左"), NET_ORDER[:3], "→", bad or "全部", flush=True)
        if not bad:
            found.append((list(NET_ORDER), PIN_USE.get("INT_左")))
    return found


def without_gnd_vias(d):
    """GND のビア（縫いのビア。動かせる）を除いた板。"""
    return dict(d, F=[it for it in d["F"] if not ("via" in it and it["net"] == "GND")],
                B=[it for it in d["B"] if not ("via" in it and it["net"] == "GND")])


if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] == "--search":
    d = json.loads((OUT / "copper.json").read_text())
    sc = leg_scan(base_maps(without_gnd_vias(d)))
    # 手前 56.0 は検討の時点（口の前の板）の位置。本番は spec.KIT_PORTS（2026-11-19 から真ん中 x 0・kits-study §8.2）
    ports = {e: pick(sc[e], {"左": 9.0, "右": 9.0, "手前": 56.0}[e]) for e in PORTS_USE}
    found = search_orders(d, ports, n=int(sys.argv[2]) if len(sys.argv) > 2 else 140)
    (OUT / "search.json").write_text(json.dumps(found, ensure_ascii=False))
    print("道があった:", len(found))
    raise SystemExit(0)

if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] == "--stitch":
    stitch(OUT / "trial.json")
    raise SystemExit(0)

if __name__ == "__main__" and len(sys.argv) > 2 and sys.argv[1] == "--checks":
    for k, v in board_checks(sys.argv[2]).items():
        print(f"{v[:3]:3} {k}  {v[3:] if v.startswith('赤') else ''}")
    raise SystemExit(0)

if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    d = json.loads((OUT / "copper.json").read_text())
    m, m0 = base_maps(d), base_maps(without_gnd_vias(d))
    scans = {}
    for v in VARIANTS:
        lim = VARIANTS[v].get("cap_limit", CAP_EDGE - CAP_GAP)
        print(f"[{v}] 面を {VARIANTS[v]['out']} 出す・いちばん奥 {deepest(v):.2f}（ここまで: {lim:.2f}）")
        for name, mm in (("今の板", m), ("GND のビアを動かせば", m0)):
            sc = leg_scan(mm, v)
            scans[(v, name)] = sc
            for e, sp in sc.items():
                print(f"  {name}・口・{e}:", [(a, b) for a, b in spans(sp)])
    scan = scans[(VARIANT, "GND のビアを動かせば")]
    ports = {e: pick(scan[e], {"左": 9.0, "右": 9.0, "手前": 56.0}[e]) for e in PORTS_USE}
    print("試す口の中心:", ports)
    ports = {e: c for e, c in ports.items() if c is not None}
    m, res, xp, tp, lp = trial(d, ports)
    print("動かす GND のビア:", m["moved_vias"])
    (OUT / "trial.json").write_text(json.dumps({
        "variant": VARIANT, "ports": ports, "pins": PIN_USE, "xiao_pads": xp, "tca_at": TCA_AT, "tca_rot": TCA_ROT,
        "legs": {f"{e}{k}": p for (e, k), p in lp.items()}, "routes": res, "moved_vias": m["moved_vias"],
        "plus_bottom": plus_bottom(d), "leg_drill": DRILL, "leg_land": LAND, "castellated": VARIANT == "半穴",
        "kind": "smd" if SMD else "pth", "pad": D_PAD, "pegs": {e: pegs(e, c) for e, c in ports.items()} if SMD else {},
        "peg_d": D_PEG[2], "body": D_BODY}, ensure_ascii=False))
    if SMD:
        # 口の GND のパッド（表）にも、この板の決まりどおり自分のビアとスタブを付ける（test_..._every_gnd_smd_pad_has_its_own_via）。
        # パッドの奥の端から内へ、打てるいちばん近い所
        tt = json.loads((OUT / "trial.json").read_text())
        tt["gnd_pad_vias"] = []
        for e, c in ports.items():
            p = lp[(e, 0)]
            s = {"右": (-1, 0), "左": (1, 0), "手前": (0, 1)}[e]
            # 内向き → 斜め → 横（GND は端のパッドなので、隣のパッドの無い側へ。右は −y・左は +y・手前は −x）
            away = {"右": (0, -1), "左": (0, 1), "手前": (-1, 0)}[e]
            dirs = [(np.cos(a) * s[0] + np.sin(a) * away[0], np.cos(a) * s[1] + np.sin(a) * away[1])
                    for a in np.radians(np.arange(0, 91, 10))]
            spot = next((v for v in (gnd_pad_via(d, tt, p, q) for q in dirs) if v), None)
            print(f"口・{e} の GND のパッドのビア:", spot)
            if spot:
                tt["gnd_pad_vias"].append([list(p), spot])
        (OUT / "trial.json").write_text(json.dumps(tt, ensure_ascii=False))
    draw_trial(m["g"], res, tp, lp, scan, OUT / "trial_routes.png", note="判定は DRC（kits_drc_trial.py）")


# --- 本番の置き場所を探す（2026-11-19・案 D の本番化）---------------------------------------------
# 足跡の大きさ（KiCad の標準・lib の物を pcbnew で読んで測った値。回さない向き）: (コートヤードの半幅・半高, [パッドの中心・大きさ])
PART_FP = {
    "0402": ((0.975, 0.515), [((-0.51, 0.0), (0.54, 0.64)), ((0.51, 0.0), (0.54, 0.64))]),
    "uson10": ((0.955, 1.545), [((sx * 0.385, (k - 2) * 0.5), (0.3, 0.55)) for sx in (-1, 1) for k in range(5)]),
}


def _rot(fp, deg):
    (hw, hh), pads = PART_FP[fp]
    if deg % 180 == 0:
        return (hw, hh), pads
    return (hh, hw), [((-y, x), (h, w)) for (x, y), (w, h) in pads]


def place_spots(d, want, taken=(), step=0.25, pad_clear=0.3):
    """部品を 1 つずつ、目標の点にいちばん近い置ける所へ: tests の placement_problems と同じ条件（コートヤードがキーの穴の中・
    柱・押さえの足・ねじの穴から 0.2 以上）＋ ほかのコートヤードと重ならない（置いた物も足していく）＋ パッドのまわり pad_clear に
    表の銅が無い（GND のビアは配線の後で打ち直すので見ない）。want = [(参照名, 足跡, 目標の点)]。{参照名: (x, y, 度)}。"""
    import click_layout as LY
    from foundry.project import load
    lay = LY.Layout(load("cckb-click"))
    s = lay.s
    posts = lay.post_rects()
    circles = [(c, s.HOLDDOWN_D / 2) for _, c, kind in lay.screws() if kind == "holddown"] + \
              [(c, s.SCREW_HOLE_D / 2 + 0.2) for _, c, kind in lay.screws()]
    m = base_maps(without_gnd_vias(d))
    g = m["g"]
    dF = edt(m["cuF"])
    boxes = [tuple(c["box"]) for c in d["courtyards"]] + list(taken)
    holes = [lay.hole(k) for k in lay.keys]
    out = {}

    def copper_gap(b):
        i0, j0 = g.ij((b[0], b[3]))
        i1, j1 = g.ij((b[2], b[1]))
        return dF[max(i0, 0):i1 + 1, max(j0, 0):j1 + 1].min()
    for ref, fp, (tx, ty) in want:
        best = None
        for deg in (0, 90):
            (hw, hh), pads = _rot(fp, deg)
            for h in holes:
                for x in np.arange(h[0] + hw, h[2] - hw + 1e-9, step):
                    for y in np.arange(h[1] + hh, h[3] - hh + 1e-9, step):
                        dist = np.hypot(x - tx, y - ty)
                        if best is not None and dist >= best[0]:
                            continue
                        box = (x - hw, y - hh, x + hw, y + hh)
                        if any(LY.rect_gap(box, p) < 0.2 for p in posts):
                            continue
                        if any(LY.circle_rect_gap(c, r, box) < 0.2 for c, r in circles):
                            continue
                        if any(LY.rect_gap(box, b) < 0.0 for b in boxes):
                            continue
                        if any(copper_gap((x + px - w / 2, y + py - hh2 / 2, x + px + w / 2, y + py + hh2 / 2)) < pad_clear + SAFE
                               for (px, py), (w, hh2) in pads):
                            continue
                        best = (dist, round(float(x), 3), round(float(y), 3), deg, box)
        if best is None:
            raise SystemExit(f"{ref}: 置ける所が無い")
        out[ref] = best[1:4]
        boxes.append(best[4])
    return out
