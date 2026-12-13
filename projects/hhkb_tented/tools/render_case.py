"""ケースを組んだ姿と断面を絵にする（build/hhkb_tented/case/*.png）。見るための道具で、検査ではない。

    .venv/bin/python3 projects/hhkb_tented/tools/render_case.py [角度]

仮部品（本体基板・キーキャップ・電池・子基板・玉）も置く。机の上に台ごと並べた姿を、正面・斜め・断面で描く。
"""

import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt                        # noqa: E402
import numpy as np                                     # noqa: E402
import trimesh                                         # noqa: E402
from build123d import Plane, Polygon, Pos, Sphere, export_stl, extrude   # noqa: E402
from matplotlib.collections import LineCollection     # noqa: E402
from mpl_toolkits.mplot3d.art3d import Poly3DCollection   # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gen_case as g                                   # noqa: E402

plt.rcParams["font.family"] = ["Hiragino Sans", "sans-serif"]
S = g.S
OUT = g.OUT


# 本体基板の J_DB（体の座標）。spec.MAIN_JDB_KICAD（HHKB の発注した板の KiCad の座標）から: x − 150・−(y − 100)。
# 検査 test_the_ffc_mock_starts_at_the_ordered_connector が tests/fixtures/hhkb_jdb.json と突き合わせる
FFC_FROM = {h: (x - 150.0, -(y - 100.0)) for h, (x, y) in S.MAIN_JDB_KICAD.items()}


def mocks(half):
    """仮部品（体の座標）。"""
    w, h = g.plate_dims(half)
    keys = g.P.pieces()[half]
    pos, _ = g.centered(keys)
    out = {}
    pcb = g.box(-w / 2 + S.PCB_INSET_X, -h / 2 + S.PCB_INSET_Y, g.PCB_TOP - S.PCB_T,
                w / 2 - S.PCB_INSET_X, h / 2 - S.PCB_INSET_Y, g.PCB_TOP)
    out["pcb"] = pcb
    # 基板の裏に出る物（ソケット・FFC の口・締めネジの頭）。基板の外形いっぱいに見込む（大きい側）
    out["sockets"] = g.box(-w / 2 + S.PCB_INSET_X, -h / 2 + S.PCB_INSET_Y, g.SOCKET_BOTTOM,
                           w / 2 - S.PCB_INSET_X, h / 2 - S.PCB_INSET_Y, g.PCB_TOP - S.PCB_T)
    caps = None
    for (x, y), k in zip(pos, keys):
        cw = 19.05 * k.w_u - 1.0
        c = g.box(x - cw / 2, y - 9.0, 6.2, x + cw / 2, y + 9.0, 13.8)
        caps = c if caps is None else caps + c
    out["caps"] = caps
    L = g.spine_layout(half)
    out["battery"] = g.box(*L["battery"])
    d = L["db"]
    out["db"] = g.box(d[0], d[1], d[2], d[3], d[4], d[5])
    # XIAO（USB の出まで・奥の壁の内面の手前 0.05 で止める）。左右とも面実装: 板の上 1.2＋USB 3.3
    xx = g.xiao_x(half)
    out["xiao"] = g.box(xx - 8.9, d[4] - 21.0, d[5] + 0.01, xx + 8.9, d[4] + S.DB_USB_OUT - 0.05, d[5] + 1.2 + 3.3)
    # FFC（12 芯・0.5mm ピッチで幅 6.5）: 子基板の J_MAIN から子基板の手前の縁までは真っすぐ、そこから本体基板の
    # J_DB までは斜めに（x のずれは長さ全体で吸う）。高さは床（コブでは上げた床）の上から基板の裏まで（大きい側）
    jx, jy = FFC_FROM[half]
    B = g.db_board()
    mx, my = g.db_to_body(half, *B["parts"]["J_MAIN"])
    z0, z1 = g.SPINE_FLOOR + 0.05, g.PCB_TOP - S.PCB_T - 0.05
    under = g.box(mx - 3.25, d[1], z0, mx + 3.25, my, z1)
    slant = Polygon((mx - 3.25, d[1]), (mx + 3.25, d[1]), (jx + 3.25, jy), (jx - 3.25, jy), align=None)
    # 向きを明示する（多角形の回り方で押し出しが下へ伸び、床に 435mm³ めり込んだ）
    out["ffc"] = under + Pos(0, 0, z0) * extrude(Plane.XY * slant, amount=z1 - z0, dir=(0, 0, 1))
    # J_ACC に挿したプラグと線の逃げ（gen_case.plug_boxes）
    out["plug"] = g.plug_part(half)
    if half == "right":
        out["ball"] = Pos(*S.TB_BALL_CENTER) * Sphere(S.TB_BALL_D / 2)
        out["cup"] = g.tb.to_body(g.tb.cup())
    return out


COLORS = {"body": "#3b3f46", "plate": "#9aa3ad", "lid": "#555b63", "tent": "#c8b38a", "pcb": "#2e7d32", "sockets": "#7cb342",
          "caps": "#e8e4da", "battery": "#d84315", "db": "#1565c0", "ball": "#b0bec5", "cup": "#7e57c2", "palm": "#a1887f", "xiao": "#0d47a1",
          "ffc": "#ff8f00", "plug": "#f06292"}


def tmesh(part, path):
    export_stl(part, str(path))
    return trimesh.load(str(path))


def scene(deg, gap=40.0):
    """{名前: trimesh}（机の座標）。左右を gap 離して並べる。"""
    tmp = OUT / "_render"
    tmp.mkdir(parents=True, exist_ok=True)
    meshes = {}
    for half in S.PIECES:
        L = g.body_to_desk(half, deg)
        x0, _, x1, _ = g.body_rect(half)
        shift = (-x1 - gap / 2) if half == "left" else (-x0 + gap / 2)
        parts = {"body": g.body_part(half), "plate": g.plate_part(half), "lid": g.lid_part(half), **mocks(half)}
        for name, p in parts.items():
            meshes[f"{half}_{name}"] = tmesh(Pos(shift, 0, 0) * (L * p), tmp / f"{half}_{name}.stl")
        meshes[f"{half}_tent"] = tmesh(Pos(shift, 0, 0) * g.tent_part(half, deg), tmp / f"{half}_tent.stl")
        meshes[f"{half}_palm"] = tmesh(Pos(shift, 0, 0) * g.palm_part(half, deg), tmp / f"{half}_palm.stl")
    return meshes


def draw(ax, meshes, elev, azim):
    for name, m in meshes.items():
        kind = name.split("_", 1)[1]
        pc = Poly3DCollection(m.vertices[m.faces], facecolor=COLORS.get(kind, "#888"), edgecolor="none",
                              alpha=0.35 if kind == "body" else 0.9)
        ax.add_collection3d(pc)
    allv = np.vstack([m.vertices for m in meshes.values()])
    lo, hi = allv.min(0), allv.max(0)
    c, r = (lo + hi) / 2, (hi - lo).max() / 2
    ax.set_xlim(c[0] - r, c[0] + r)
    ax.set_ylim(c[1] - r, c[1] + r)
    ax.set_zlim(0, 2 * r)
    ax.view_init(elev=elev, azim=azim)
    ax.set_box_aspect((1, 1, 1))
    ax.set_axis_off()


def section(meshes, y, path, title):
    fig, ax = plt.subplots(figsize=(14, 5))
    for name, m in meshes.items():
        # 切り口の線分だけ描く（trimesh の section は networkx を要る。依存を増やさない）
        segs = trimesh.intersections.mesh_plane(m, plane_normal=(0, 1, 0), plane_origin=(0, y, 0))
        if len(segs) == 0:
            continue
        kind = name.split("_", 1)[1]
        ax.add_collection(LineCollection(segs[:, :, [0, 2]], colors=COLORS.get(kind, "#888"), linewidths=1.4))
    ax.axhline(0, color="k", lw=0.8)
    ax.autoscale()
    for kind, c in COLORS.items():
        ax.plot([], [], color=c, lw=3, label={"body": "体", "plate": "プレート", "lid": "コブの蓋", "tent": "テントの台",
                                               "pcb": "本体基板", "sockets": "基板の裏の部品", "caps": "キーキャップ", "battery": "電池",
                                               "db": "子基板", "ball": "玉", "cup": "玉の受け", "palm": "手のひらの台",
                                               "xiao": "XIAO", "ffc": "FFC", "plug": "付属品の線"}[kind])
    ax.legend(loc="upper left", fontsize=8, ncol=9)
    ax.set_aspect("equal")
    ax.set_title(title)
    ax.set_xlabel("x (mm)")
    ax.set_ylabel("机からの高さ (mm)")
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)


def main():
    deg = float(sys.argv[1]) if len(sys.argv) > 1 else S.TENT_DEG
    meshes = scene(deg)
    fig = plt.figure(figsize=(16, 8))
    for i, (elev, azim, t) in enumerate(((5, -90, "正面（手前から）"), (35, -60, "斜め前から"))):
        ax = fig.add_subplot(1, 2, i + 1, projection="3d")
        draw(ax, meshes, elev, azim)
        ax.set_title(f"{t}・テント {deg:g}°")
    fig.tight_layout()
    p = OUT / f"assembly_{int(deg)}.png"
    fig.savefig(p, dpi=100)
    plt.close(fig)
    print("描いた", p)
    for y, what in ((0.0, "ホーム段"), (S.TB_BALL_CENTER[1], "玉の中心"), (70.0, "奥のコブ"), (-150.0, "手のひらの台")):
        p = OUT / f"section_{int(deg)}_y{int(y)}.png"
        section(meshes, y, p, f"断面 y = {y:g}（{what}）・テント {deg:g}°")
        print("描いた", p)


if __name__ == "__main__":
    main()
