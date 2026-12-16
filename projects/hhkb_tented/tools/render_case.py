"""ケースを組んだ姿と断面を絵にする（build/hhkb_tented/case/*.png）。見るための道具で、検査ではない。

    .venv/bin/python3 projects/hhkb_tented/tools/render_case.py [角度]

仮部品（本体基板・キーキャップ・電池・子基板・玉）も置く。机の上に並べた姿を、正面・斜め・断面で描く。
"""

import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt                        # noqa: E402
import numpy as np                                     # noqa: E402
import trimesh                                         # noqa: E402
from build123d import Pos, Sphere, export_stl   # noqa: E402
from matplotlib.collections import LineCollection     # noqa: E402
from mpl_toolkits.mplot3d.art3d import Poly3DCollection   # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gen_case as g                                   # noqa: E402
import pod_geom as pg                                  # noqa: E402
from foundry.layout import centered                    # noqa: E402

plt.rcParams["font.family"] = ["Hiragino Sans", "sans-serif"]
S = g.S
OUT = g.OUT


def mocks(half, deg=S.TENT_DEG):
    """仮部品（机の座標）。体の座標で置いて to_desk で傾ける。"""
    w, h = g.plate_dims(half)
    keys = g.P.pieces()[half]
    pos, _ = centered(keys)
    out = {}
    out["pcb"] = g.box(-w / 2 + S.PCB_INSET_X, -h / 2 + S.PCB_INSET_Y, g.PCB_BOTTOM,
                       w / 2 - S.PCB_INSET_X, h / 2 - S.PCB_INSET_Y, g.PCB_TOP)
    # 基板の裏に出る物（ソケット・裏の部品・締めネジの頭。gen_case.back_boxes）。深さはどれも SOCKET_DROP
    socks = None
    for a, b_, c, d in g.back_boxes(half):
        b = g.box(a, b_, g.SOCKET_BOTTOM, c, d, g.PCB_BOTTOM - g.EPS)
        socks = b if socks is None else socks + b
    out["sockets"] = socks
    caps = None
    cz0, cz1 = S.KEYCAP_Z
    for (x, y), w_u in [(p, k.w_u) for p, k in zip(pos, keys)]:
        cw = 19.05 * w_u - 1.0
        c = g.box(x - cw / 2, y - 9.0, cz0, x + cw / 2, y + 9.0, cz1)
        caps = c if caps is None else caps + c
    out["caps"] = caps
    I = g.interior(half)
    d = I["db"]
    out["db"] = g.box(*d)
    # XIAO（USB の出まで・奥の壁の内面の手前 0.05 で止める）。面実装: 板の上 XIAO_H
    xx = g.xiao_x(half)
    out["xiao"] = g.box(xx - 8.9, d[4] - 21.0, d[5] + g.EPS, xx + 8.9, d[4] + S.DB_USB_OUT - 0.05, d[5] + S.XIAO_H)
    # FFC（12 芯・0.5mm ピッチで幅 6.5・厚み 0.3 を 1.0 に見込む）: 本体基板の J_DB から下りて、子基板の手前の縁を回り、
    # 裏の J_MAIN へ（gen_case.ffc_length と同じ道）
    jx, jy = g.jdb_xy(half)
    mx, my = g.db_to_body(half, *g.db_board()["parts"]["J_MAIN"])
    y0 = d[1] - 1.5
    # x のずれ（FFC_SLACK 以内）は本体基板の下の水平な所で撓んで吸う
    down = g.box(mx - 3.25, y0, d[2] - 1.0, mx + 3.25, y0 + 1.0, g.PCB_BOTTOM - g.EPS)
    top = g.box(min(jx, mx) - 3.25, min(jy, y0), g.PCB_BOTTOM - 1.0, max(jx, mx) + 3.25, max(jy, y0 + 1.0),
                g.PCB_BOTTOM - g.EPS)
    under = g.box(mx - 3.25, y0, d[2] - 1.0, mx + 3.25, my, d[2] - g.EPS)
    out["ffc"] = down + top + under
    out["plug"] = g.plug_part(half)       # J_ACC に挿したプラグと線の逃げ
    du = None
    for b in g.db_back_boxes(half).values():   # 子基板の裏の部品（深さ DB_UNDER_H で見込む）
        du = g.box(*b) if du is None else du + g.box(*b)
    out["db_under"] = du
    out["tray"] = g.tray_part(half)
    out["pwr_sw"] = g.pwr_switch_part(half)
    so = None
    for x, y in I["mounts"]:        # トレイを吊るスペーサー（本体基板の下面 → トレイの上面）
        c = g.cyl(x, y, I["tray"][1] + g.EPS, g.PCB_BOTTOM - g.EPS, S.TRAY_STANDOFF_D)
        so = c if so is None else so + c
    out["standoffs"] = so
    if half == "right":
        p = g.tb.P(deg=deg)
        out["ball"] = Pos(*p.center) * Sphere(S.TB_BALL_D / 2)
        out["cup"] = g.tb.to_body(g.tb.cup(), p)
        m = g.tb.mocks(p)
        sensor = None
        for k in ("pcb", "under"):
            sensor = m[k] if sensor is None else sensor + m[k]
        out["sensor"] = g.tb.to_body(sensor, p)
    else:
        loc = g.pod_location(deg)
        for k, v in pod_mocks().items():
            out[k] = loc * v
    out["cable"] = g.cable_part(half, deg)
    L = g.to_desk(half, deg)
    out = {k: L * v for k, v in out.items()}
    out["battery"] = g.box(*g.battery(half, deg))       # 電池は底板の上（机の座標）
    return out


def pod_mocks():
    """左の角の部品の仮部品（面の座標）。置き方は pod_geom、寸法は spec の角の部品の節
    （ALPS の EC10E の図・JST の資料・Kailh の足跡から）。"""
    pb = pg.PCB_BOTTOM
    out = {"pod_pcb": pg.prism(pg.outline(), pb, pg.PCB_TOP) - pg.at("wheel", pg._box(*pg.wheel_cut()[:2], pb - 1,
                                                                                     *pg.wheel_cut()[2:], pg.PCB_TOP + 1))}
    socks = sw = caps = None
    cz0, cz1 = S.KEYCAP_Z
    for name in ("left_click", "right_click"):
        # Kailh のソケットの裏の張り出し: 足跡の 2 つのパッドと 2 つのピンの筒を包む箱（KiCad の足跡の x −8.4〜7.2・
        # y −6.8〜−0.5。KiCad は y 下向きなので局所では y 0.5〜6.8）
        sb = pg.at(name, pg._box(-8.4, 0.5, pg.SOCKET_BOTTOM, 7.2, 6.8, pb - g.EPS))
        socks = sb if socks is None else socks + sb
        # スイッチの胴（面の壁の下面から基板の上面まで・開口 14.0 より 0.1 小さく見込む）
        b = pg.at(name, pg._box(-6.95, -6.95, pg.PCB_TOP + g.EPS, 6.95, 6.95, -S.POD_TOP_T - g.EPS))
        sw = b if sw is None else sw + b
        c = pg.at(name, pg._box(-9.0, -9.0, cz0, 9.0, 9.0, cz1))
        caps = c if caps is None else caps + c
    out["pod_sockets"], out["pod_switches"], out["pod_caps"] = socks, sw, caps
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
    return out


COLORS = {"body": "#3b3f46", "base": "#6d4c41", "plate": "#9aa3ad", "tray": "#8d6e63", "pcb": "#2e7d32", "sockets": "#7cb342",
          "caps": "#e8e4da", "battery": "#d84315", "db": "#1565c0", "db_under": "#42a5f5", "ball": "#b0bec5", "cup": "#7e57c2", "xiao": "#0d47a1",
          "ffc": "#ff8f00", "plug": "#f06292", "sensor": "#2a9d8f", "cable": "#e53935", "pod_pcb": "#2e7d32",
          "pod_sockets": "#7cb342", "pod_switches": "#bdbdbd", "pod_caps": "#e8e4da", "encoder": "#455a64", "wheel": "#212121",
          "plunger": "#ef6c00", "mid_switch": "#fafafa", "pod_conn": "#fafafa", "pod_plug": "#fff176", "pod_screws": "#9e9e9e", "pwr_sw": "#c62828", "standoffs": "#616161"}
NAMES = {"body": "ケース", "base": "底板", "plate": "プレート", "tray": "子基板を載せる板（トレイ）", "pcb": "キーの基板",
         "sockets": "キーの基板の裏の部品", "caps": "キーキャップ", "battery": "電池の箱（単3×2）", "db": "子基板", "db_under": "子基板の裏の部品",
         "ball": "玉", "cup": "玉の受け", "xiao": "XIAO（マイコン）", "ffc": "平たいケーブル（FFC）",
         "plug": "ケーブルの差し込み口", "sensor": "玉のセンサー基板", "cable": "ケーブル（JST SH 7 本）",
         "pod_pcb": "親指用の基板", "pod_sockets": "親指用の基板のソケット", "pod_switches": "クリックのスイッチ",
         "pod_caps": "クリックのキャップ", "encoder": "ホイールの回転を読む部品", "wheel": "ホイール",
         "plunger": "中クリックの押し棒", "mid_switch": "中クリックのスイッチ", "pod_conn": "親指用の基板の差し込み口",
         "pod_plug": "ケーブルの差し込む側", "pod_screws": "親指用の基板のネジ", "pwr_sw": "電源スイッチ", "standoffs": "トレイを吊るスペーサー"}


def tmesh(part, path):
    export_stl(part, str(path))
    return trimesh.load(str(path))


def scene(deg, gap=40.0):
    """{名前: trimesh}（机の座標）。左右を gap 離して並べる。"""
    tmp = OUT / "_render"
    tmp.mkdir(parents=True, exist_ok=True)
    meshes = {}
    xs = {h: [p[0] for p in g.footprint(h, deg)] for h in S.PIECES}
    for half in S.PIECES:
        shift = (-max(xs[half]) - gap / 2) if half == "left" else (-min(xs[half]) + gap / 2)
        parts = {"body": g.body_part(half, deg), "base": g.base_part(half, deg),
                 "plate": g.to_desk(half, deg) * g.plate_part(half), **mocks(half, deg)}
        for name, p in parts.items():
            meshes[f"{half}_{name}"] = tmesh(Pos(shift, 0, 0) * p, tmp / f"{half}_{name}.stl")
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
    fig, ax = plt.subplots(figsize=(14, 6.5))
    seen = []
    for name, m in meshes.items():
        # 切り口の線分だけ描く（trimesh の section は networkx を要る。依存を増やさない）
        segs = trimesh.intersections.mesh_plane(m, plane_normal=(0, 1, 0), plane_origin=(0, y, 0))
        if len(segs) == 0:
            continue
        kind = name.split("_", 1)[1]
        seen.append(kind)
        ax.add_collection(LineCollection(segs[:, :, [0, 2]], colors=COLORS.get(kind, "#888"), linewidths=1.4))
    ax.axhline(0, color="k", lw=0.8)
    ax.autoscale()
    for kind, c in COLORS.items():
        if kind in seen:  # 断面に写った物だけ
            ax.plot([], [], color=c, lw=3, label=NAMES[kind])
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.15), fontsize=9, ncol=5)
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
        ax.set_title(f"{t}・傾き {deg:g}°")
    fig.tight_layout()
    p = OUT / f"assembly_{int(deg)}.png"
    fig.savefig(p, dpi=100)
    plt.close(fig)
    print("描いた", p)
    for y, what in ((0.0, "ホーム段"), (round(g.tb.P(deg=deg).center[1]), "玉の中心"), (40.0, "子基板と右の電池")):
        p = OUT / f"section_{int(deg)}_y{int(y)}.png"
        section(meshes, y, p, f"断面 y = {y:g}（{what}）・傾き {deg:g}°")
        print("描いた", p)


if __name__ == "__main__":
    main()
