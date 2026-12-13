"""テントの角度の判断材料: 前腕のねじれ（減る）と、ホーム列の高さ（上がる）を同じ図に。

    .venv/bin/python3 projects/hhkb_tented/study/tent_tradeoff.py   → build/hhkb_tented/tent_tradeoff.png

ねじれ（回内）: 平らなキーボードで約 61°（Marklin 1999 / Simoneau 1999 の実測 60〜62°）。
傾き 1.5° につき 1° 減る（Marklin & Simoneau の NIOSH 報告 R03 OH03184 p.148 の経験則）。
**この経験則が裏付けられているのは自分で選んだ角度の範囲（19〜42°）まで。**それより上は外挿。

ホーム列の上がり: 外側の縁を支点に回すので、上がる量は「外側の縁からホーム列の手の中心まで
の距離 × sin(角度)」。寸法（発注した基板の配列）だけで決まり、推定は入らない。
手の中心はホーム列のキーの x の平均（人差し指〜小指の真ん中あたり）とした。
"""

import math
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from foundry.layout import centered          # noqa: E402
from foundry.project import load             # noqa: E402

FLAT_PRONATION = 61.0      # Marklin 1999・Simoneau 1999（60〜62°）
TILT_PER_PRONATION = 1.5   # NIOSH R03 OH03184 p.148
SELF_SELECTED = (19.3, 42.0)   # Marklin 1999: 左 19.3〜37.2・右 24.5〜42.0
SELF_MEAN = {"左": 27.8, "右": 32.8}
CARPAL_MIN_PRONATION = 45.0    # Rempel ら 1998（Marklin 1999 の引用）: 手根管の圧が最も低い


def hand_distance(project, piece):
    keys, rc = project.matrix(piece)
    pos, _ = centered(keys)
    half = max(abs(x) for x, _ in pos) + 19.05 / 2 + project.spec.PLATE_MARGIN_X
    home = [x for (x, _), (r, _) in zip(pos, rc) if r == 2]
    mid = sum(home) / len(home)
    return (mid + half) if piece == "left" else (half - mid)


def main():
    p = load(ROOT / "projects" / "hhkb_tented")
    d = {"左": hand_distance(p, "left"), "右": hand_distance(p, "right")}
    ths = [i * 0.5 for i in range(0, 101)]
    plt.rcParams["font.family"] = "Hiragino Sans"
    fig, ax = plt.subplots(figsize=(11, 6.5))
    ax.axvspan(*SELF_SELECTED, color="#e8f0e0", zorder=0)
    ax.text(SELF_SELECTED[0] + 0.5, 63, "実験で人が自分で選んだ角度の範囲\n（Marklin 1999・90 人）", fontsize=9, color="#4a7a30", va="top")
    pr = [max(0.0, FLAT_PRONATION - t / TILT_PER_PRONATION) for t in ths]
    ax.plot(ths, pr, color="#4a6fa5", lw=2.5, label="前腕のねじれ（左の目盛・推定）")
    ax.axhline(CARPAL_MIN_PRONATION, color="#4a6fa5", ls=":", lw=1)
    t45 = (FLAT_PRONATION - CARPAL_MIN_PRONATION) * TILT_PER_PRONATION
    ax.text(0.5, CARPAL_MIN_PRONATION + 0.8, f"ねじれ 45°: 手首の管の圧が最も低い（約 {t45:.0f}° の傾きで届く）", fontsize=9, color="#4a6fa5")
    ax.set_xlabel("内側を持ち上げる角度 (°)")
    ax.set_ylabel("前腕のねじれ (°)  0 = 握手の向き", color="#4a6fa5")
    ax.set_ylim(0, 65)
    ax2 = ax.twinx()
    for name, col in (("左", "#e08080"), ("右", "#b03030")):
        ax2.plot(ths, [d[name] * math.sin(math.radians(t)) for t in ths], color=col, lw=2,
                 label=f"{name}手の中心が平置きより上がる量（右の目盛・外側の縁から {d[name]:.0f} mm）")
        m = SELF_MEAN[name]
        ax2.plot([m], [d[name] * math.sin(math.radians(m))], "o", color=col)
        ax2.annotate(f"{name}の平均 {m}°", (m, d[name] * math.sin(math.radians(m))), textcoords="offset points",
                     xytext=(6, -14), fontsize=9, color=col)
    ax2.set_ylabel("ホーム列の手の中心が上がる量 (mm)", color="#b03030")
    ax2.set_ylim(0, 100)
    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax.legend(h1 + h2, l1 + l2, loc="lower left", fontsize=9)
    ax.set_xlim(0, 50)
    ax.grid(alpha=0.3)
    ax.set_title("傾けるほど前腕のねじれは減り、手は高くなる（HHKB 分割機の配列で計算）", fontsize=13)
    out = ROOT / "build" / "hhkb_tented" / "tent_tradeoff.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=110, bbox_inches="tight")
    print("OK", out, {k: round(v, 1) for k, v in d.items()}, f"45°に届く角度 {t45:.1f}")


if __name__ == "__main__":
    main()
