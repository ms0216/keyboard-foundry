"""拡張キットの検討: 配線済みの板から、表と裏の銅・穴・禁止域を多角形で書き出す。**KiCad の Python（3.9・標準ライブラリだけ）。**

    "$KICAD_PYTHON" projects/cckb-click/tools/kits_dump_copper.py <板.kicad_pcb> <出力.json>

ベタ（GND の塗り）は書かない（線を足せば塗りは避けて引き直される）。禁止域（ルール領域）は書く。
座標は CAD（キー領域の中心が原点・Y 上向き・mm）。kits_study.py が読んで、線を通せる道を探す。
"""

import json
import sys
from pathlib import Path

import pcbnew

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from foundry.pcb import ORIGIN  # noqa: E402

ERR = pcbnew.FromMM(0.005)
LAYERS = {"F": pcbnew.F_Cu, "B": pcbnew.B_Cu}


def cad(p):
    return [round(pcbnew.ToMM(p.x) - ORIGIN[0], 4), round(ORIGIN[1] - pcbnew.ToMM(p.y), 4)]


def polys(ps):
    out = []
    for i in range(ps.OutlineCount()):
        o = ps.Outline(i)
        out.append([cad(o.CPoint(j)) for j in range(o.PointCount())])
    return out


def rule(res, z, name):
    if not z.GetIsRuleArea():
        return
    key = "keepout" if z.GetDoNotAllowTracks() else "via_keepout" if z.GetDoNotAllowVias() else None
    if key:
        for k, l in LAYERS.items():
            if z.IsOnLayer(l):
                res[key][k].append({"poly": polys(z.Outline()), "ref": name})


def _key(it):
    """物の鍵（SWIG の包みは取り出すたびに別の物になるので id は使えない）。"""
    q = it.GetPosition()
    if it.GetClass() == "PCB_TRACK":
        e = it.GetEnd()
        return ("t", it.GetNetname(), it.GetLayer(), it.GetStart().x, it.GetStart().y, e.x, e.y)
    if it.GetClass() == "PAD":
        return ("p", it.GetParentFootprint().GetReference(), it.GetNumber(), q.x, q.y)
    return ("v", it.GetNetname(), q.x, q.y)


def clusters(board):
    """網ごとに、銅（パッド・線・ビア）が触れ合ってできる塊の番号 {鍵: 番号}。GND は数えない（ベタで繋がる）。
    検討の図（kits_study・絵の道具）が、もう繋がっている所（木）と、まだ繋ぐ所を分けるのに使う。"""
    items = [(p, p.GetNetname()) for fp in board.GetFootprints() for p in fp.Pads()] + [(t, t.GetNetname()) for t in board.GetTracks()]
    by = {}
    for it, n in items:
        if n and n != "GND":
            by.setdefault(n, []).append(it)
    out = {}
    for n, its in by.items():
        parent = list(range(len(its)))

        def find(i):
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i
        for i in range(len(its)):
            for j in range(i + 1, len(its)):
                a, b = its[i], its[j]
                if not a.GetBoundingBox().Intersects(b.GetBoundingBox()):
                    continue
                for l in LAYERS.values():
                    if a.IsOnLayer(l) and b.IsOnLayer(l) and a.GetEffectiveShape(l).Collide(b.GetEffectiveShape(l), 0):
                        parent[find(i)] = find(j)
                        break
        for i, it in enumerate(its):
            out[_key(it)] = find(i)
    return out


def main(src, dst):
    board = pcbnew.LoadBoard(src)
    cl = clusters(board)
    res = {k: [] for k in LAYERS}
    res["holes"] = []
    res["keepout"] = {k: [] for k in LAYERS}       # 線もビアも禁止
    res["via_keepout"] = {k: [] for k in LAYERS}   # ビアだけ禁止（SW_BODY_KEEPOUT・TP_VIA_KEEPOUT。見直し 3）
    res["pads"] = []
    res["courtyards"] = []   # 表のコートヤードの外接の矩形（DRC の courtyards_overlap を、切り替え IC の置き場所で避ける: 見直し 4 回目のあと）
    for t in board.GetTracks():
        if t.GetClass() == "PCB_VIA":
            for k in LAYERS:
                res[k].append({"via": cad(t.GetPosition()), "d": pcbnew.ToMM(t.GetWidth(pcbnew.F_Cu)),
                               "net": t.GetNetname(), "cl": cl.get(_key(t))})
        else:
            for k, l in LAYERS.items():
                if t.GetLayer() == l:
                    res[k].append({"seg": [cad(t.GetStart()), cad(t.GetEnd())], "w": pcbnew.ToMM(t.GetWidth()),
                                   "net": t.GetNetname(), "cl": cl.get(_key(t))})
    for fp in board.GetFootprints():
        cy = fp.GetCourtyard(pcbnew.F_CrtYd)
        if cy.OutlineCount():
            bb = cy.BBox()
            a, b = cad(pcbnew.VECTOR2I(bb.GetLeft(), bb.GetBottom())), cad(pcbnew.VECTOR2I(bb.GetRight(), bb.GetTop()))
            res["courtyards"].append({"ref": fp.GetReference(), "box": [a[0], a[1], b[0], b[1]]})
        for p in fp.Pads():
            for k, l in LAYERS.items():
                if p.IsOnLayer(l):
                    ps = pcbnew.SHAPE_POLY_SET()
                    p.TransformShapeToPolygon(ps, l, 0, ERR, pcbnew.ERROR_OUTSIDE)
                    res[k].append({"poly": polys(ps), "net": p.GetNetname(), "ref": f"{fp.GetReference()}.{p.GetNumber()}",
                                   "cl": cl.get(_key(p))})
            if p.HasHole():
                res["holes"].append({"at": cad(p.GetPosition()), "d": pcbnew.ToMM(p.GetDrillSize().x),
                                     "ref": f"{fp.GetReference()}.{p.GetNumber()}"})
            res["pads"].append({"ref": f"{fp.GetReference()}.{p.GetNumber()}", "at": cad(p.GetPosition()),
                                "net": p.GetNetname()})
        for z in fp.Zones():
            rule(res, z, fp.GetReference())
    for z in board.Zones():
        rule(res, z, z.GetZoneName())
    bb = board.GetBoardEdgesBoundingBox()
    res["edge"] = [cad(pcbnew.VECTOR2I(bb.GetLeft(), bb.GetBottom())), cad(pcbnew.VECTOR2I(bb.GetRight(), bb.GetTop()))]
    with open(dst, "w") as f:
        json.dump(res, f)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
