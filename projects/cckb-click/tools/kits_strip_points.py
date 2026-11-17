"""拡張キットの検討: 塗った板で、点 (x, y) を含む GND のベタの切れ端の中で、裏にも GND のベタがある所を 0.25 mm おきに書き出す。
**KiCad の Python（3.9・標準ライブラリだけ）。** kits_study.py の --stitch が、ここから GND のビアを打つ所を選ぶ。

    "$KICAD_PYTHON" projects/cckb-click/tools/kits_strip_points.py <塗った板> <層 F.Cu|B.Cu> <x> <y> <出力.json>
"""

import json
import sys
from pathlib import Path

import pcbnew

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from foundry.pcb import ORIGIN  # noqa: E402

STEP = 0.25


def main(src, layer_name, x, y, dst):
    b = pcbnew.LoadBoard(src)
    layer = b.GetLayerID(layer_name)
    other = pcbnew.B_Cu if layer == pcbnew.F_Cu else pcbnew.F_Cu
    at = pcbnew.VECTOR2I_MM(ORIGIN[0] + float(x), ORIGIN[1] - float(y))
    fills = {}
    for z in b.Zones():
        if z.GetIsRuleArea() or z.GetNetname() != "GND":
            continue
        for l in (layer, other):
            if z.IsOnLayer(l):
                fills.setdefault(l, []).append(z.GetFilledPolysList(l))
    strip = None
    for ps in fills.get(layer, []):
        for i in range(ps.OutlineCount()):
            if ps.Outline(i).PointInside(at):
                strip = ps.Outline(i)
    pts = []
    if strip is not None:
        bb = strip.BBox()
        x0, x1 = pcbnew.ToMM(bb.GetLeft()), pcbnew.ToMM(bb.GetRight())
        y0, y1 = pcbnew.ToMM(bb.GetTop()), pcbnew.ToMM(bb.GetBottom())
        xi = x0
        while xi <= x1:
            yi = y0
            while yi <= y1:
                q = pcbnew.VECTOR2I_MM(xi, yi)
                if strip.PointInside(q) and any(ps.Contains(q) for ps in fills.get(other, [])):
                    pts.append([round(xi - ORIGIN[0], 3), round(ORIGIN[1] - yi, 3)])
                yi += STEP
            xi += STEP
    with open(dst, "w") as f:
        json.dump(pts, f)


if __name__ == "__main__":
    main(*sys.argv[1:6])
