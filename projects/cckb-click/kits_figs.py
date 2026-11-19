"""拡張キットの検討の絵（docs/kits-study.md）。**本番の枠・基板の立体を切った断面**に、口の候補（案 A・案 B）の外形を重ねる。

  kits_port_sections.png   右の縁（y = PORT_Y）と手前の縁（x = PORT_X）の断面 × 案 A／案 B
  kits_port_plan.png       上から: 口の候補の位置と、切った所

    .venv/bin/python3 projects/cckb-click/kits_figs.py

**重ねた口の外形は検討の値（この冒頭の定数）。本番の寸法ではない。**出典:
  案 A  SAMZO PR5W4036-4P-C-F（メス・本体側。LCSC C52286836）／PR5W5036-4P-C-H（オス・キット側。C52286835）の図面
        GA02103-P001・GA02114-P001: 面 19.50 × 4.00・本体の奥行き 4.00・脚（φ0.70）は本体の奥から 1.65 出て 90° 下へ曲がり、
        面から 5.65 の所で基板に入る（接点の軸から脚の先まで 3.65）・オスの接点の出 1.00（使う高さで 0）
        （最初の版は奥行きを 3.65・脚を面から 3.2 と読み違えていた。独立の見直し 2026-11-18 で直した）
  案 B  基板の縁の半穴（JLC の castellated holes: 穴 φ0.6 以上）＋ 枠の壁に磁石 φ4 × 2（supermagnete S-04-02: 約 4.1 N）
"""

from __future__ import annotations

import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from build123d import Plane  # noqa: E402

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import click_case as C  # noqa: E402
import click_case_figs as CF  # noqa: E402
import click_figs as F  # noqa: E402
import kits_study as K  # noqa: E402

S, LAY = C.S, C.LAY
OUT = HERE.parents[1] / "build" / "cckb-click" / "kits"
plt.rcParams["font.family"] = ["Hiragino Sans", "Arial Unicode MS", "sans-serif"]

PORT_Y = 10.25               # 右の口の脚 1 本を通る高さ（口の中心 9.0 ＋ 1.25: kits_study.py の leg_scan と trial）
PORT_X = 57.25               # 手前の口の脚 1 本を通る所（中心 56.0 ＋ 1.25。検討の時点の位置。本番は真ん中 x 0・kits-study §8.2）
CAP_EDGE, CAP_LOW, CAP_EDGE_LOW = K.CAP_EDGE, K.CAP_LOW, K.CAP_EDGE_LOW   # 値は kits_study.py の 1 か所だけ（見直し 3 回目 軽微 3）
A_FACE = (19.5, 4.0)         # 案 A の面（長さ・高さ）
A_DEPTH = 4.0                # 案 A の本体の奥行き
A_LEG_D = 0.7                # 脚の径
B_HOLE = 0.8                 # 案 B の半穴の径
B_MAG = (4.0, 2.0)           # 案 B の磁石（径・厚さ）
POGO = (1.0, 6.5, 0.7)       # 案 B のキット側のポゴピン（径・長さ・行程の半分）


def _rect(ax, x0, z0, x1, z1, fc, ec="k", lw=0.8, alpha=0.85, ls="-", hatch=None):
    ax.add_patch(plt.Rectangle((min(x0, x1), min(z0, z1)), abs(x1 - x0), abs(z1 - z0), fc=fc, ec=ec, lw=lw,
                               alpha=alpha, ls=ls, hatch=hatch))


def _base(ax, scene, cut, lim, title):
    CF._draw(ax, scene, cut, lim, title, levels=((0.0, "基板の上面 0"), (5.0, "枠の上面 5.0"), (3.0, "枠の下面 3.0")))


def option_a(ax, face, sign, protrude, leg_from_face, title_leg):
    """sign: 外へ向かう向き（+1 = +x、手前の縁は −1）。face: 枠の外面の座標。"""
    f = face + sign * protrude
    back = f - sign * A_DEPTH
    leg = f - sign * leg_from_face
    _rect(ax, f, 0.0, back, A_FACE[1], "#2b6cb0")                                  # 本体側のメス
    if abs(leg_from_face - A_DEPTH) > A_LEG_D:
        _rect(ax, back, A_FACE[1] / 2 - A_LEG_D / 2, leg - sign * A_LEG_D / 2, A_FACE[1] / 2 + A_LEG_D / 2, "#2b6cb0")
    _rect(ax, leg - A_LEG_D / 2, A_FACE[1] / 2 + A_LEG_D / 2, leg + A_LEG_D / 2, -1.65, "#2b6cb0")   # 脚（下へ・基板を抜ける）
    _rect(ax, f, 0.0, f + sign * A_DEPTH, A_FACE[1], "#e07b39", alpha=0.6)        # キット側のオス（付けた所）
    _rect(ax, f + sign * A_DEPTH, -2.1, f + sign * (A_DEPTH + 6), 6.0, "#f4c27a", alpha=0.35, ls="--")
    ax.text(f + sign * (A_DEPTH + 3), 3.2, "キット", ha="center", fontsize=8)
    ax.annotate(f"面（枠の外面から {protrude} 出す）", (f, 2.0), (f + sign * 1.5, 6.6), fontsize=8,
                arrowprops=dict(arrowstyle="->", lw=0.6))
    ax.annotate(title_leg, (leg, -1.0), (leg - sign * 6.0, -2.9), fontsize=8, arrowprops=dict(arrowstyle="->", lw=0.6))


def cap_zone(ax, face, sign):
    """縁を押し切ったキャップが来る所（キャップの端より内・高さ CAP_LOW より上）。"""
    e = face - sign * CAP_EDGE
    x0, x1 = sorted([e, e - sign * 12.0])
    ax.add_patch(plt.Rectangle((x0, CAP_LOW), x1 - x0, 5.0 - CAP_LOW, fc="none", ec="#c00000", lw=1.0, ls=":", hatch="..",
                               alpha=0.6))
    ax.plot([e, e], [CAP_LOW, 6.0], color="#c00000", lw=1.0)
    ax.text(e - sign * 0.2, 6.15, f"キャップの端（外面から {CAP_EDGE}）", color="#c00000", fontsize=7.5,
            ha="right" if sign > 0 else "left")


def option_b(ax, pcb_edge, face, sign):
    _rect(ax, pcb_edge - sign * B_HOLE / 2, -1.6, pcb_edge, 0.0, "#d4af37")           # 半穴（めっき）
    _rect(ax, face, 2.5 - B_MAG[0] / 2, face - sign * B_MAG[1], 2.5 + B_MAG[0] / 2, "#888", hatch="//")
    _rect(ax, face, 2.5 - B_MAG[0] / 2, face + sign * B_MAG[1], 2.5 + B_MAG[0] / 2, "#888", hatch="\\\\", alpha=0.6)
    _rect(ax, pcb_edge, -0.8 - POGO[0] / 2, pcb_edge + sign * POGO[1], -0.8 + POGO[0] / 2, "#e07b39", alpha=0.7)
    _rect(ax, face + sign * B_MAG[1], -2.1, face + sign * 8.5, 6.0, "#f4c27a", alpha=0.35, ls="--")
    ax.text(face + sign * 5.5, 3.2, "キット", ha="center", fontsize=8)


def sections(out):
    scene = CF._scene()
    xcut = lambda part: F.section(part, Plane.XZ.offset(PORT_Y), "X", "Z")      # noqa: E731
    ycut = lambda part: CF.yz(part, PORT_X)                                         # noqa: E731
    fig, axs = plt.subplots(2, 3, figsize=(24, 10.5))
    lim_r = (128.0, 158.0, -3.4, 7.2)
    lim_f = (-63.0, -33.0, -3.4, 7.2)
    face_r, face_f = 145.875, -50.625
    pcb_r, pcb_f = face_r - S.PCB_INSET_X, face_f + S.PCB_INSET_Y
    v1, v2 = K.VARIANTS["そのまま"], K.VARIANTS["曲げ直し"]
    cases = [("案 A1（脚をそのまま）", v1["out"], v1["leg"], f"脚（面から {v1['leg']:.2f}）"),
             (f"案 A2（脚を本体の奥で曲げ直す・曲げの内の半径 {K.BEND_R}）", v2["out"], v2["leg"], f"脚（面から {v2['leg']:.2f}）")]
    for col, (name, outp, legd, lt) in enumerate(cases):
        _base(axs[0, col], scene, xcut, lim_r, f"{name}・右の縁（y = {PORT_Y}）")
        option_a(axs[0, col], face_r, +1, outp, legd, lt)
        cap_zone(axs[0, col], face_r, +1)
        _base(axs[1, col], scene, ycut, lim_f, f"{name}・手前の縁（x = {PORT_X}）。左が手前")
        option_a(axs[1, col], face_f, -1, outp, legd, lt)
        cap_zone(axs[1, col], face_f, -1)
    _base(axs[0, 2], scene, xcut, lim_r, f"案 B（基板の縁の半穴 ＋ 磁石）・右の縁")
    option_b(axs[0, 2], pcb_r, face_r, +1)
    cap_zone(axs[0, 2], face_r, +1)
    _base(axs[1, 2], scene, ycut, lim_f, "案 B・手前の縁")
    option_b(axs[1, 2], pcb_f, face_f, -1)
    cap_zone(axs[1, 2], face_f, -1)
    fig.suptitle("口の断面（本番の枠・基板・キャップの立体を切った物に、口の外形を重ねた。青 = 本体のメス・橙 = キットのオス。"
                 "赤い点線の箱 = 縁を押し切ったキャップが来る所: ここに何も入れない）", fontsize=11)
    fig.tight_layout()
    fig.savefig(out, dpi=110)
    plt.close(fig)


def blocks(out):
    """全体のつながり（回路の役割だけ。部品の値は docs/kits-study.md）。"""
    fig, ax = plt.subplots(figsize=(16, 8.5))
    ax.set_xlim(0, 160)
    ax.set_ylim(0, 85)
    ax.axis("off")

    def box(x, y, w, h, text, fc, fs=9.5):
        ax.add_patch(plt.Rectangle((x, y), w, h, fc=fc, ec="k", lw=0.9))
        ax.text(x + w / 2, y + h / 2, text, ha="center", va="center", fontsize=fs)

    def line(pts, c="k", ls="-", lw=1.2):
        xs, ys = zip(*pts)
        ax.plot(xs, ys, ls, color=c, lw=lw)

    ax.text(2, 81, "本体（cckb-click）", fontsize=13, weight="bold")
    ax.text(112, 81, "キット（左・右・手前に最大 3 つ）", fontsize=13, weight="bold")
    box(2, 50, 22, 24, "XIAO nRF52840 Plus\n\nPC へ無線で\n送るのはここだけ", "#cfe0f5")
    box(2, 12, 22, 20, "CR1632\n（本体の電池）\n\n切り替え IC と\nINT の引き上げに使う", "#eeeeee")
    box(36, 44, 26, 30, "切り替え IC\nTCA9546A\n\n口ごとに I2C を分ける\n（0 / 1 / 2 番）\n\n普段は全部閉じ、\n読むときだけ\nその口を開く", "#ffe2b8")
    line([(24, 66), (36, 66)]); ax.text(25, 67, "SDA・SCL", fontsize=8.5)
    line([(24, 56), (30, 56), (30, 37), (68, 37), (68, 71), (72, 71)], "#c00000")
    line([(68, 57), (72, 57)], "#c00000")
    line([(68, 43), (72, 43)], "#c00000")
    ax.text(31, 38, "INT ×3（口ごとに XIAO へ直に・起こす）", fontsize=8.5, color="#c00000")
    line([(24, 52), (36, 52)], "#555", "--"); ax.text(25, 53, "RESET", fontsize=8.5, color="#555")
    box(36, 14, 26, 14, "引き上げ抵抗（本体側）\nSDA・SCL（上流）・RESET\nINT ×3 は 1 MΩ", "#eeeeee", 9)
    for i, (y, name) in enumerate(((70, "口・左"), (56, "口・手前"), (42, "口・右"))):
        box(72, y - 4, 12, 10, "静電気\n対策\nTPD4E05U06", "#e6f2e6", 7.5)
        box(88, y - 4, 10, 10, name + "\n磁石＋\n接点 4", "#d9d0f0", 8)
        line([(62, y + 1), (72, y + 1)])
        line([(84, y + 1), (88, y + 1)])
    box(110, 44, 22, 30, "キットのマイコン\n（無線なし）\n\nI2C の相手\n＝ 番地はどのキットも同じ\n\n種類・入力を返す\nINT を Low にして呼ぶ", "#cfe0f5")
    box(136, 56, 22, 18, "キー（テンキー）\nセンサー（トラックボール\n・トラックパッド）", "#fff6cc", 8.5)
    box(110, 14, 22, 20, "キットの電池\n（CR2032 など）\n\nSDA・SCL の引き上げは\nこの電池へ", "#eeeeee", 9)
    line([(98, 57), (110, 57)])
    line([(132, 64), (136, 64)])
    ax.text(99, 59, "GND・SDA・SCL・INT", fontsize=8)
    ax.text(2, 4, "本体の口には電源が出ていない（鞄の中で接点を金属がまたいでも、電池は短絡しない）。"
            "キットの電池が切れていても、本体はその口を閉じて（RESET）ほかの口を使い続ける。", fontsize=9.5)
    fig.savefig(out, dpi=110, bbox_inches="tight")
    plt.close(fig)


def simple(out):
    """利用者向けの 1 枚: 右の縁の断面で、コネクタが枠から何 mm 出るか・なぜ内へ入れられないか。"""
    scene = CF._scene()
    xcut = lambda part: F.section(part, Plane.XZ.offset(PORT_Y), "X", "Z")      # noqa: E731
    fig, ax = plt.subplots(figsize=(13, 6.2))
    face_r = 145.875
    v = K.VARIANTS["そのまま"]
    _base(ax, scene, xcut, (130.0, 160.0, -4.5, 10.5), "右の縁を横から切った図（キーボードの右端。右がキット側）")
    option_a(ax, face_r, +1, v["out"], v["leg"], "脚: 基板の穴に通して、はんだ付け（JLC が付ける）")
    cap_zone(ax, face_r, +1)
    f = face_r + v["out"]
    for x in (face_r, f):
        ax.plot([x, x], [4.2, 8.6], color="k", lw=0.8, ls="--")
    ax.annotate("", (face_r, 8.3), (f, 8.3), arrowprops=dict(arrowstyle="<->", lw=1.6))
    ax.text((face_r + f) / 2, 8.7, f"枠から {v['out']} mm 出っ張る", ha="center", fontsize=13, weight="bold")
    ax.text(face_r - 0.3, 9.6, "枠の外側の面", ha="right", fontsize=10)
    ax.text(136.5, 7.1, "キーキャップを押し込んだときに\n来る所（赤い点の箱）。\nコネクタはここに入れられない", ha="center",
            fontsize=10, color="#c00000")
    ax.text(130.5, -4.1, "青 = 本体側の受け（基板に載る）  橙 = キット側（磁石でくっつく）", fontsize=10)
    fig.tight_layout()
    fig.savefig(out, dpi=120)
    plt.close(fig)


def simple_b(out):
    """利用者向けの 1 枚: 案 B（基板の縁の半穴＋磁石）。枠から出ないが、接点も位置合わせも自作。"""
    scene = CF._scene()
    xcut = lambda part: F.section(part, Plane.XZ.offset(PORT_Y), "X", "Z")      # noqa: E731
    fig, ax = plt.subplots(figsize=(13, 6.2))
    face_r = 145.875
    _base(ax, scene, xcut, (130.0, 160.0, -4.5, 10.5), "案 B: 右の縁を横から切った図（右がキット側）")
    option_b(ax, face_r - S.PCB_INSET_X, face_r, +1)
    cap_zone(ax, face_r, +1)
    ax.plot([face_r, face_r], [4.6, 8.6], color="k", lw=0.8, ls="--")
    ax.text(face_r, 8.8, "枠の外側の面: 何も出っ張らない", ha="center", fontsize=13)
    ax.annotate("基板の縁の半分に切った穴（金めっき）= 本体側の接点", (face_r - S.PCB_INSET_X - 0.2, -1.2), (133.0, -3.6),
                fontsize=10, arrowprops=dict(arrowstyle="->", lw=0.8))
    ax.annotate("キットのばねピンが\n基板の縁の穴に横から当たる", (149.0, -0.8), (151.5, -3.9), fontsize=10,
                arrowprops=dict(arrowstyle="->", lw=0.8))
    ax.annotate("磁石（枠の壁に埋める・キットにも 1 対）", (145.0, 3.5), (147.5, 7.0), fontsize=10,
                arrowprops=dict(arrowstyle="->", lw=0.8))
    fig.tight_layout()
    fig.savefig(out, dpi=120)
    plt.close(fig)


PIN = dict(tip_d=0.9, tip_out=2.0, body_d=1.5, body_len=7.0)   # 利用者の手持ちの uxcell ポゴピン（Amazon B0GH2PL314）
HALF_HOLE = 1.2                                                # 本体の縁の半穴の径（kits-study.md K2 の部品）


def simple_pin(out):
    """上から見た図: 基板の縁の半穴に、キットのばねピンが当たる所。付ける前・付けた後。"""
    from matplotlib.patches import Circle, FancyBboxPatch, Rectangle
    inset = S.PCB_INSET_X
    r = HALF_HOLE / 2
    fig, axs = plt.subplots(1, 2, figsize=(14, 5.6))
    for ax, attached in zip(axs, (False, True)):
        frame = 0.0                                              # 枠の外側の面を 0 に
        edge = frame - inset                                     # 基板の縁
        kit = frame if attached else frame + 2.6                 # キットの面
        ax.add_patch(Rectangle((-6, -3), 6 - inset, 6, fc="#7fb77e", ec="k", lw=0.8))         # 基板（上から）
        ax.add_patch(Circle((edge, 0), r, fc="white", ec="#d4af37", lw=2.5))                    # 半穴（金めっき）
        ax.add_patch(Rectangle((edge, -r - 0.1), r + 0.2, 2 * r + 0.2, fc="white", ec="none"))  # 縁の外は空
        ax.plot([frame, frame], [-3, 3], color="k", lw=1, ls="--")
        ax.add_patch(Rectangle((kit, -3), 6, 6, fc="#f4c27a", alpha=0.35, ec="k", lw=0.8, ls="--"))   # キット
        tip_end = edge - r if attached else kit - PIN["tip_out"]   # 付けたら溝の底で止まる
        stick = kit - tip_end
        ax.add_patch(FancyBboxPatch((tip_end + PIN["tip_d"] / 2, -PIN["tip_d"] / 2), stick - PIN["tip_d"] / 2,
                                    PIN["tip_d"], boxstyle="round,pad=0", fc="#e8c14a", ec="k", lw=0.8))
        ax.add_patch(Circle((tip_end + PIN["tip_d"] / 2, 0), PIN["tip_d"] / 2, fc="#e8c14a", ec="k", lw=0.8))
        ax.add_patch(Rectangle((kit, -PIN["body_d"] / 2), 5.5, PIN["body_d"], fc="#d9a520", ec="k", lw=0.8))
        ax.annotate("", (tip_end, 1.6), (kit, 1.6), arrowprops=dict(arrowstyle="<->", lw=1.2))
        ax.text(kit + 0.3, 1.45, f"← 先が出ている長さ {stick:.1f} mm", ha="left", fontsize=11)
        ax.text(-5.8, 2.5, "本体の基板（上から見た所）", fontsize=10)
        ax.text(kit + 0.3, 2.5, "キット（ピンの胴の肩をキットの面に揃える）", fontsize=10)
        ax.text(frame + 0.05, -2.8, "枠の外側の面", fontsize=9)
        ax.annotate(f"半分に切った穴 φ{HALF_HOLE}（金めっき）", (edge - r, -0.3), (-5.8, -2.0), fontsize=10,
                    arrowprops=dict(arrowstyle="->", lw=0.8))
        ax.set_title("付ける前: ピンの先は 2.0 mm 出ている" if not attached
                     else f"付けた後: 先は溝の底で止まり、{PIN['tip_out'] - stick:.1f} mm 押し込まれる", fontsize=12)
        ax.set_xlim(-6, 6.5); ax.set_ylim(-3.2, 3.2); ax.set_aspect("equal"); ax.set_xticks([]); ax.set_yticks([])
    fig.tight_layout()
    fig.savefig(out, dpi=120)
    plt.close(fig)


C_PAD_AT = 2.0      # 案 C: 枠の外面から表のパッドの中心まで（キャップの端 3.689 − 隙 0.4 − パッドの半径 0.8 より外）
C_PAD = 1.6         # 案 C: 表の丸いパッド（ENIG・追加料金なし）
C_NOTCH = 3.2       # 案 C: 枠の切り欠きの奥行き（枠の外面から。キャップの端より 0.49 外）


def simple_c(out):
    """案 C: 基板の表の縁の近くに平らなパッド。枠に上の開いた切り欠き。キットは上から差し込み、ピンを真下に当てる。"""
    from matplotlib.patches import Circle
    scene = CF._scene()
    xcut = lambda part: F.section(part, Plane.XZ.offset(PORT_Y), "X", "Z")      # noqa: E731
    fig, ax = plt.subplots(figsize=(13, 7.2))
    face = 145.875
    _base(ax, scene, xcut, (132.0, 156.0, -4.5, 14.5), "案 C: 右の縁を横から切った図（右がキット側）。枠を切り欠き、キットを上から差す")
    _rect(ax, face - C_NOTCH, 0.0, face + 0.05, 5.3, "white", ec="white", alpha=1.0)          # 枠の切り欠き（刷り直せる側）
    ax.plot([face - C_NOTCH, face - C_NOTCH], [0, 5.0], color="k", lw=0.8)
    cap_zone(ax, face, +1)
    px = face - C_PAD_AT
    _rect(ax, px - C_PAD / 2, 0.0, px + C_PAD / 2, 0.12, "#d4af37", alpha=1.0)                 # 表のパッド（金めっき）
    pin_d, tip_d = PIN["body_d"], PIN["tip_d"]
    tip_out = 2.0 - 1.0                                                                            # 付けた所: 行程 2.0 の半分押し込む
    _rect(ax, px - tip_d / 2, 0.12, px + tip_d / 2, 0.12 + tip_out, "#e8c14a", alpha=1.0)
    _rect(ax, px - pin_d / 2, 0.12 + tip_out, px + pin_d / 2, 0.12 + tip_out + PIN["body_len"], "#d9a520", alpha=1.0)
    tongue0 = face - C_NOTCH + 0.3
    _rect(ax, tongue0, 0.12 + tip_out + 0.2, face, 12.5, "#f4c27a", alpha=0.45, ls="--")          # キットの舌（上から差す）
    _rect(ax, face, -2.1, face + 9.0, 12.5, "#f4c27a", alpha=0.35, ls="--")                       # キットの本体
    ax.text(face + 4.5, 6.0, "キット", ha="center", fontsize=12)
    ax.annotate("キットの舌: 上から切り欠きに差し込む", (tongue0 + 0.8, 10.5), (134.0, 12.5), fontsize=10,
                arrowprops=dict(arrowstyle="->", lw=0.8))
    ax.annotate("ばねピン（手持ちの 9 mm）を縦に。真下に押し当てる", (px, 4.0), (133.0, 8.2), fontsize=10,
                arrowprops=dict(arrowstyle="->", lw=0.8))
    ax.annotate("基板の表の平らなパッド（金めっき・追加料金なし）", (px, 0.1), (133.0, -3.5), fontsize=10,
                arrowprops=dict(arrowstyle="->", lw=0.8))
    ax.annotate("枠の切り欠き（刷る物なので後から直せる）", (face - C_NOTCH, 4.5), (147.5, -3.5), fontsize=10,
                arrowprops=dict(arrowstyle="->", lw=0.8))
    ax.annotate("", (face, 13.6), (face - C_NOTCH, 13.6), arrowprops=dict(arrowstyle="<->", lw=1.0))
    ax.text(face - C_NOTCH / 2, 13.85, f"{C_NOTCH}", ha="center", fontsize=10)
    fig.tight_layout()
    fig.savefig(out, dpi=120)
    plt.close(fig)


def simple_d(out):
    """案 D: 横向きの受け（KZF04P03UFT1-R・C55342482）を表に付け、面を枠の外面に揃える。枠に窓。キットはピン側（YZ165615055F など）。"""
    scene = CF._scene()
    xcut = lambda part: F.section(part, Plane.XZ.offset(PORT_Y), "X", "Z")      # noqa: E731
    fig, ax = plt.subplots(figsize=(13, 6.6))
    face = 145.875
    bw, bd, bh = K.D_BODY
    _base(ax, scene, xcut, (132.0, 158.0, -4.5, 9.5), "案 D: 右の縁を横から切った図（右がキット側）。横向きの受けを基板に載せ、面を枠に揃える")
    _rect(ax, face - bd - 0.05, 0.0, face + 0.05, bh + 0.25, "white", ec="white", alpha=1.0)        # 枠の窓（刷る物）
    ax.plot([face - bd - 0.05, face - bd - 0.05, face], [0, bh + 0.25, bh + 0.25], color="k", lw=0.8)
    cap_zone(ax, face, +1)
    _rect(ax, face - bd, 0.0, face, bh, "#2b6cb0", alpha=1.0)                                       # 受け（本体側）
    pad0 = face - bd
    _rect(ax, pad0, -0.05, pad0 + K.D_PAD[1], 0.0, "#d4af37", alpha=1.0)                             # パッド（表）
    ax.add_patch(plt.Polygon([[face, 1.30 - 0.75], [face - 0.6, 1.30], [face, 1.30 + 0.75]], fc="white", ec="#d4af37", lw=1.2))  # 円錐の窪み（面の中）
    kit = face
    pin_face = kit + 0.5        # ピン側（C5296819）の工作高度 4.0 = 本体 3.5 ＋ 0.5: キットの面から 0.5 奥に引っ込めて付ける（見直し 7 回目 重要 1）
    _rect(ax, pin_face, 0.0, pin_face + 3.5, bh, "#e07b39", alpha=0.85)                              # キットのピン側の本体
    _rect(ax, face - 0.45, 1.30 - 0.5, pin_face, 1.30 + 0.5, "#e8c14a", alpha=1.0)                     # ピンの先（窪みに入る）
    _rect(ax, kit, -2.1, kit + 10.0, 5.0, "#f4c27a", alpha=0.35, ls="--")
    ax.annotate("ピン側はキットの面から 0.5 奥（ばねを規定の高さで使う）", (pin_face, 0.3), (147.5, -1.6), fontsize=9.5,
                arrowprops=dict(arrowstyle="->", lw=0.8))
    ax.text(kit + 6.5, 3.6, "キット", ha="center", fontsize=12)
    ax.plot([face - CAP_EDGE_LOW, face - CAP_EDGE_LOW], [0.0, 2.6], color="#c00000", lw=1.2, ls="--")
    ax.annotate("", (face - CAP_EDGE_LOW, 3.3), (face - bd, 3.3), arrowprops=dict(arrowstyle="<->", lw=1.0, color="#c00000"))
    ax.annotate(f"キャップとの隙 {CAP_EDGE_LOW - bd:.2f}（高さ 2.6 より下で、キャップは外面から {CAP_EDGE_LOW} まで）",
                (face - bd - 0.1, 3.3), (132.5, 8.6), fontsize=10, color="#c00000",
                arrowprops=dict(arrowstyle="->", lw=0.8, color="#c00000"))
    ax.plot([face, face], [-4.0, 8.0], color="k", lw=0.8, ls=":")
    ax.text(face + 0.1, 8.2, "枠の外側の面 = 受けの面（出っ張り 0）", fontsize=10.5)
    ax.annotate(f"受け（基板に JLC が付ける）幅 {bw}・奥行き {bd}・高さ {bh}", (face - bd / 2, bh / 2), (133.0, 7.4), fontsize=10,
                arrowprops=dict(arrowstyle="->", lw=0.8))
    ax.annotate("枠の窓（刷る物。磁石も枠の壁に埋める）", (face - bd, bh + 0.2), (133.0, -3.2), fontsize=10,
                arrowprops=dict(arrowstyle="->", lw=0.8))
    ax.annotate("ピンの先が円錐の窪みに入って中心に寄る", (face - 0.3, 1.3), (147.5, -3.2), fontsize=10,
                arrowprops=dict(arrowstyle="->", lw=0.8))
    fig.tight_layout()
    fig.savefig(out, dpi=120)
    plt.close(fig)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    if "--simple" in sys.argv:
        simple(OUT / "kits_port_simple.png")
        simple_b(OUT / "kits_port_simple_b.png")
        simple_pin(OUT / "kits_port_pin.png")
        simple_c(OUT / "kits_port_simple_c.png")
        simple_d(OUT / "kits_port_simple_d.png")
        sys.exit()
    blocks(OUT / "kits_blocks.png")
    if "--blocks-only" not in sys.argv:
        sections(OUT / "kits_port_sections.png")
