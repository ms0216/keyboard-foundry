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
    cz0, cz1 = S.KEYCAP_Z
    for (x, y), w_u in [(p, k.w_u) for p, k in zip(pos, keys)]:
        cw = 19.05 * w_u - 1.0
        c = g.box(x - cw / 2, y - 9.0, cz0, x + cw / 2, y + 9.0, cz1)
        caps = c if caps is None else caps + c
    if half == "left":     # 翼のクリック 2 個のキャップ（部品の向きに回す）
        pg = g.pod_geom
        for n in ("left_click", "right_click"):
            caps = caps + pg.at(n, pg._box(-9.0, -9.0, cz0, 9.0, 9.0, cz1))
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
    if half == "left":
        out.update(pod_mocks())
    if half == "right":
        out["ball"] = Pos(*g.tb.P().center) * Sphere(S.TB_BALL_D / 2)
        out["cup"] = g.tb.to_body(g.tb.cup())
        out["cable"] = g.tb_cable()      # センサーの線（体の中の、床に沿う区間）
    return out


def pod_mocks():
    """左の親指の翼の中の仮部品（体の座標）。置き方は pod_geom（親指の弧の上）、寸法は spec の翼の節
    （ALPS の EC10E の図・JST の資料・Kailh の足跡から）。"""
    pg = g.pod_geom
    pb = g.PCB_TOP - S.PCB_T
    out = {"pod_pcb": pg.prism(pg.outline(), pb, g.PCB_TOP) - pg.at("wheel", pg._box(*pg.wheel_cut()[:2], pb - 1,
                                                                                         *pg.wheel_cut()[2:], g.PCB_TOP + 1))}
    socks = sw = None
    for name in ("left_click", "right_click"):
        # Kailh のソケットの裏の張り出し: 足跡の 2 つのパッドと 2 つのピンの筒を包む箱（KiCad の足跡の x −8.4〜7.2・
        # y −6.8〜−0.5。KiCad は y 下向きなので体の局所では y 0.5〜6.8）
        sb = pg.at(name, pg._box(-8.4, 0.5, g.SOCKET_BOTTOM, 7.2, 6.8, pb - g.EPS))
        socks = sb if socks is None else socks + sb
        # スイッチの胴（天板の下面から基板の上面まで・開口 14.0 より 0.1 小さく見込む）
        b = pg.at(name, pg._box(-6.95, -6.95, g.PCB_TOP + g.EPS, 6.95, 6.95, -S.POD_TOP_T - g.EPS))
        sw = b if sw is None else sw + b
    out["pod_sockets"], out["pod_switches"] = socks, sw
    out["encoder"] = pg.encoder()
    out["wheel"] = pg.wheel()
    out["plunger"] = pg.plunger()
    out["mid_switch"] = pg.mid_switch()
    out["pod_conn"] = pg.header()
    out["pod_plug"] = pg.plug()
    heads = None
    for x, y in pg.holes():      # 基板の裏のネジの頭（M2 なべ φ3.8・高さ 1.6）
        c = g.cyl(x, y, pb - 1.6, pb - g.EPS, 3.8)
        heads = c if heads is None else heads + c
    out["pod_screws"] = heads
    out["cable"] = pg.cable()
    return out


COLORS = {"body": "#3b3f46", "wing": "#5c6bc0", "plate": "#9aa3ad", "lid": "#555b63", "tent": "#c8b38a", "pcb": "#2e7d32", "sockets": "#7cb342",
          "caps": "#e8e4da", "battery": "#d84315", "db": "#1565c0", "ball": "#b0bec5", "cup": "#7e57c2", "palm": "#a1887f", "xiao": "#0d47a1",
          "ffc": "#ff8f00", "pod_pcb": "#2e7d32", "pod_sockets": "#7cb342", "pod_switches": "#bdbdbd",
          "encoder": "#455a64", "wheel": "#212121", "plunger": "#ef6c00", "mid_switch": "#fafafa", "wing_lid": "#5c6bc0", "pod_conn": "#fafafa", "pod_plug": "#fff176", "pod_screws": "#9e9e9e",
          "cable": "#e53935", "plug": "#f06292"}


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
        if half == "right":
            parts["wing"] = g.tb_wing()
        else:
            parts["wing"], parts["wing_lid"] = g.pod_wing(), g.pod_lid()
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
        ax.plot([], [], color=c, lw=3, label={"body": "体", "wing": "翼（玉の受け・クリック）", "plate": "プレート", "lid": "コブの蓋", "tent": "テントの台",
                                               "pcb": "本体基板", "sockets": "基板の裏の部品", "caps": "キーキャップ", "battery": "電池",
                                               "db": "子基板", "ball": "玉", "cup": "玉の受け", "palm": "手のひらの台",
                                               "xiao": "XIAO", "ffc": "FFC",
                                               "pod_pcb": "翼の基板", "pod_sockets": "翼のソケット", "pod_switches": "クリックの胴",
                                               "encoder": "ホイールのエンコーダ", "wheel": "ホイール", "plunger": "中クリックの押し棒",
                                               "mid_switch": "中クリックのタクト", "wing_lid": "翼の蓋",
                                               "pod_conn": "翼の口", "pod_plug": "線の差し込み側", "pod_screws": "翼のネジ", "cable": "線（翼・センサー）", "plug": "付属品の線"}[kind])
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
    for y, what in ((0.0, "ホーム段"), (g.tb.P().center[1], "玉の中心"), (70.0, "奥のコブ"), (-150.0, "手のひらの台"),
                    (round(g.pod_geom.place("wheel")[1]), "左のホイール"), (round(g.pod_geom.conn()[1]), "左の翼の口"), (50.35, "本体基板の奥の縁と棚の間・線の道")):
        p = OUT / f"section_{int(deg)}_y{int(y)}.png"
        section(meshes, y, p, f"断面 y = {y:g}（{what}）・テント {deg:g}°")
        print("描いた", p)


if __name__ == "__main__":
    main()
