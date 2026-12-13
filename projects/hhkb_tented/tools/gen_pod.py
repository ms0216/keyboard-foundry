"""左手の親指の島の基板（クリック 2 個・ダイヤル 1 個・子基板への口 1 個）を作る。**KiCad の Python。**

    "$KICAD_PYTHON" projects/hhkb_tented/tools/gen_pod.py
    .venv/bin/python3 -m foundry.drc projects/hhkb_tented/pcb/pod.kicad_pcb

決定記録: docs/decisions/2026-12-14-thumb-pod.md。寸法・位置は spec.py の「左手の親指の島の基板」の節
（体の座標）。ここは体の座標 → KiCad の座標の写しと、部品の結線だけを持つ。

回路（行列もダイオードも無い。マイコンの内蔵プルアップで読む）:
  - クリック 2 個（MX・Kailh のホットスワップソケット）: 片側を CLICK_L / CLICK_R、もう片側を GND
  - ダイヤル（秋月 105770 = TOP-UP EC12PL）: A → ENC_A・B → ENC_B・C → GND、押し込み（端子 4 と 1）→ ENC_PUSH と GND。
    端子 2・3 は LED（使わない・つながない）。爪 2 本は GND
  - ENC_A は 100kΩ で V3V3 へ（R_ENC_A・付ける）。ENC_B にも 100kΩ の足跡（R_ENC_B）を置くが**既定は付けない**
    （HHKB の B 案: 止まっているとき B 相が閉じていても電流が流れない。../2608042258_HHKB_devided の
    docs/hardware/joystick/BUILD.md 3-4。個体で「いつも開いている」相が B だったら、R_ENC_B を付け R_ENC_A を外す）
  - 子基板への口 J_POD（JST SH 7 ピン横向き SM07B-SRSS-TB・裏・口を奥へ）。並びは子基板の口と同じ
    （1 V3V3・2 GND・3 ENC_A・4 ENC_B・5 ENC_PUSH・6 CLICK_L・7 CLICK_R）。1 番どうしをつなぐまっすぐな線 1 本
"""

import json
import re
import sys
from pathlib import Path

import pcbnew

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gen_db_right as db                     # noqa: E402  配線・ビアの道具を共有する（Freerouting の確かめ方も同じ）
import pod_geom                               # noqa: E402  J_POD の位置（ケースと同じ式）

from foundry import fab_fields, paths          # noqa: E402
from foundry.pcb import _apply_rules, thicken_silk   # noqa: E402
from foundry.pcb_rules import JLC, NPTH_EDGE_MIN, sync_project_rules   # noqa: E402

SPEC = db.SPEC
PROJ = db.PROJ
OUT = PROJ / "pcb" / "pod.kicad_pcb"
WORK = paths.BUILD / "hhkb_tented" / "pod_route"
FP = paths.KICAD_FOOTPRINTS
KEYSW = paths.LIB / "keyswitch.pretty"
MM = pcbnew.FromMM

# 子基板の口と同じ並び（決まっている。tests/test_hhkb_tented_pod.py が別に書いた表と突き合わせる）
# 口の 3〜7 番の役目は spec.POD_PINS が唯一の出所（ファームも同じ表を読む）
J_POD_NETS = {"1": "V3V3", "2": "GND", **{str(n): name for n, name in SPEC.POD_PINS.items()}}
POWER_NETS = {"V3V3", "GND"}
TRACK_W = 0.25
GND_CLEAR = 0.3
PASSES_TRIED = (100, 150, 200, 60, 80, 120, 250, 300)

# エンコーダの足跡（TOP-UP の図面 EC12PSD-010 の P.W.B MOUNTING DETAIL・取付面から見た図＝KiCad の表から見た図）。
# 軸が原点。図の上（押し込みと LED の 4 本）が KiCad の −y
ENC_SW_PINS = {"4": (-3.0, -7.0), "3": (-1.0, -7.0), "2": (1.0, -7.0), "1": (3.0, -7.0)}   # φ1.0 +0.2/−0
ENC_ABC_PINS = {"A": (-2.5, 7.5), "C": (0.0, 7.5), "B": (2.5, 7.5)}                        # φ1.1 +0.2/−0
ENC_LUGS = ((-5.6, 0.0), (5.6, 0.0))   # 角穴 2.0（x）× 2.1（y）。図の 13.2 は 2 つの角穴の外側の縁から縁
ENC_LUG_HOLE = (2.0, 2.1)
ENC_NETS = {"A": "ENC_A", "B": "ENC_B", "C": "GND", "4": "ENC_PUSH", "1": "GND", "MP": "GND"}


def to_kicad(x, y):
    """体の座標（y 上向き）→ KiCad の座標（y 下向き）。キー領域の中心が KiCad の (150, 100)（render_case の FFC_FROM と同じ）。"""
    return 150.0 + x, 100.0 - y


def encoder_footprint(board):
    """秋月 105770（EC12PL）の足跡を図面の値で作る。KiCad の標準の EC12E とは押し込みの足の数と間隔が違う。"""
    fp = pcbnew.FOOTPRINT(board)
    fp.SetFPID(pcbnew.LIB_ID("", "RotaryEncoder_TopUp_EC12PL-Switch_Vertical"))
    fp.SetAttributes(pcbnew.FP_THROUGH_HOLE)

    def pad(num, x, y, drill, size, shape=pcbnew.PAD_SHAPE_CIRCLE):
        p = pcbnew.PAD(fp)
        p.SetNumber(num)
        p.SetAttribute(pcbnew.PAD_ATTRIB_PTH)
        p.SetLayerSet(pcbnew.PAD.PTHMask())
        p.SetShape(shape)
        p.SetSize(pcbnew.VECTOR2I_MM(*size))
        if isinstance(drill, tuple):
            p.SetDrillShape(pcbnew.PAD_DRILL_SHAPE_OBLONG)
            p.SetDrillSize(pcbnew.VECTOR2I_MM(*drill))
        else:
            p.SetDrillSize(pcbnew.VECTOR2I_MM(drill, drill))
        p.SetPosition(pcbnew.VECTOR2I_MM(x, y))
        fp.Add(p)

    for n, (x, y) in ENC_SW_PINS.items():
        pad(n, x, y, 1.0, (1.6, 1.6))
    for n, (x, y) in ENC_ABC_PINS.items():
        pad(n, x, y, 1.1, (1.8, 1.8))
    for x, y in ENC_LUGS:
        pad("MP", x, y, ENC_LUG_HOLE, (ENC_LUG_HOLE[0] + 1.0, ENC_LUG_HOLE[1] + 1.0), pcbnew.PAD_SHAPE_OVAL)
    w, d, _h = SPEC.ENC_BODY
    for layer, (hx, y0, y1) in ((pcbnew.F_Fab, (w / 2, -d / 2, d / 2)),
                                (pcbnew.F_CrtYd, (7.15, -8.0, 8.65))):
        r = pcbnew.PCB_SHAPE(fp, pcbnew.SHAPE_T_RECT)
        r.SetStart(pcbnew.VECTOR2I_MM(-hx, y0))
        r.SetEnd(pcbnew.VECTOR2I_MM(hx, y1))
        r.SetLayer(layer)
        r.SetWidth(MM(0.05 if layer == pcbnew.F_CrtYd else 0.1))
        fp.Add(r)
    return fp


def parts():
    """(参照名, 足跡（(ライブラリ, 名前) か "encoder"）, (x, y, 角度, 面)（KiCad の座標）, {パッド: ネット}, 値)。"""
    keys = SPEC.THUMB_POD["left"]["keys"]
    out = []
    for name, ref, net in (("left_click", "SW_CLICK_L", "CLICK_L"), ("right_click", "SW_CLICK_R", "CLICK_R")):
        # 足跡は表に置き、ソケットのパッド（裏）でつなぐ（本体基板と同じ。fab_fields が CPL の面を裏に直す）
        out.append((ref, (KEYSW, SW_FP), (*to_kicad(*keys[name]), SPEC.POD_SWITCH_ROT[name], "F"),
                    {"1": net, "2": "GND"}, "CPG151101S11-2"))
    out.append(("ENC1", "encoder", (*to_kicad(*keys["dial"]), 0, "F"), ENC_NETS, "105770 EC12PL"))
    cx, cy = to_kicad(SPEC.POD_CONN_X, conn_y())
    out.append(("J_POD", (FP / "Connector_JST.pretty", "JST_SH_SM07B-SRSS-TB_1x07-1MP_P1.00mm_Horizontal"),
                (cx, cy, 0, "B"), J_POD_NETS, "SM07B-SRSS-TB"))
    # 抵抗は裏（JLC で組む部品を全部裏にそろえる）。エンコーダの A・B の足の近く
    ex, ey = to_kicad(*keys["dial"])
    out.append(("R_ENC_A", (FP / "Resistor_SMD.pretty", "R_0805_2012Metric"), (ex, ey + 11.5, 0, "B"),
                {"1": "V3V3", "2": "ENC_A"}, "100k"))
    out.append(("R_ENC_B", (FP / "Resistor_SMD.pretty", "R_0805_2012Metric"), (ex + 4.5, ey + 11.5, 0, "B"),
                {"1": "V3V3", "2": "ENC_B"}, "100k DNP"))
    for i, (x, y) in enumerate(SPEC.POD_HOLES, 1):
        out.append((f"H{i}", (FP / "MountingHole.pretty", "MountingHole_2.2mm_M2"), (*to_kicad(x, y), 0, "F"), {}, "M2"))
    return out


SW_FP = "SW_Hotswap_Kailh_MX_1.00u"


def conn_y():
    """J_POD の中心の y（体の座標）。pod_geom（ケースの仮部品と同じ式）。"""
    return pod_geom.conn_y()


def place(board):
    for ref, lib, (x, y, rot, side), nets, value in parts():
        if lib == "encoder":
            fp = encoder_footprint(board)
        else:
            fp = pcbnew.FootprintLoad(str(lib[0]), lib[1])
            if fp is None:
                raise SystemExit(f"足跡を読めない: {lib}")
        fp.SetReference(ref)
        fp.SetValue(value)
        board.Add(fp)
        if side == "B":
            fp.Flip(fp.GetPosition(), pcbnew.FLIP_DIRECTION_LEFT_RIGHT)
        fp.SetOrientationDegrees(rot)
        fp.SetPosition(pcbnew.VECTOR2I_MM(x, y))
        seen = set()
        for pad in fp.Pads():
            num = pad.GetNumber()
            if num in nets:
                pad.SetNet(db._net(board, nets[num]))
                seen.add(num)
            elif num == "MP" and ref.startswith("J_"):
                pad.SetNet(db._net(board, "GND"))
        missing = set(nets) - seen
        if missing:
            raise SystemExit(f"{ref}: 足跡に無いパッド {sorted(missing)}")


def outline_kicad():
    x0, y0, x1, y1 = SPEC.POD_PCB
    a, b = to_kicad(x0, y1), to_kicad(x1, y0)
    return a[0], a[1], b[0], b[1]


def _outline(board):
    X0, Y0, X1, Y1 = outline_kicad()
    pts = [(X0, Y0), (X1, Y0), (X1, Y1), (X0, Y1)]
    for a, b in zip(pts, pts[1:] + pts[:1]):
        seg = pcbnew.PCB_SHAPE(board, pcbnew.SHAPE_T_SEGMENT)
        seg.SetStart(pcbnew.VECTOR2I_MM(*a))
        seg.SetEnd(pcbnew.VECTOR2I_MM(*b))
        seg.SetLayer(pcbnew.Edge_Cuts)
        seg.SetWidth(MM(0.1))
        board.Add(seg)


def _hole_keepouts(board):
    """ねじの頭（裏・M2 なべ φ3.8）の円の中に線・ビアを通さない（右の子基板と同じ作法）。"""
    import math
    for ref, _, (x, y, _r, _s), _n, _v in parts():
        if not re.fullmatch(r"H\d", ref):
            continue
        z = pcbnew.ZONE(board)
        pts = pcbnew.VECTOR_VECTOR2I()
        rr = db.HEAD_R / math.cos(math.pi / 8)
        for i in range(8):
            a = 2 * math.pi * (i + 0.5) / 8
            pts.append(pcbnew.VECTOR2I_MM(x + rr * math.cos(a), y + rr * math.sin(a)))
        z.AddPolygon(pts)
        z.SetIsRuleArea(True)
        z.SetZoneName(f"HEAD_{ref}")
        ls = pcbnew.LSET()
        ls.AddLayer(pcbnew.F_Cu)
        ls.AddLayer(pcbnew.B_Cu)
        z.SetLayerSet(ls)
        z.SetDoNotAllowTracks(True)
        z.SetDoNotAllowVias(True)
        z.SetDoNotAllowZoneFills(False)
        z.SetDoNotAllowPads(False)
        z.SetDoNotAllowFootprints(False)
        board.Add(z)


def power_class(board):
    ns = board.GetDesignSettings().m_NetSettings
    nc = pcbnew.NETCLASS("PWR")
    nc.SetTrackWidth(MM(db.PWR_W))
    ns.SetNetclass("PWR", nc)
    for n in sorted(POWER_NETS):
        ns.SetNetclassPatternAssignment(n, "PWR")
    board.SynchronizeNetsAndNetClasses(True)


def pour(board):
    gnd = board.FindNet("GND")
    for layer in (pcbnew.F_Cu, pcbnew.B_Cu):
        z = db._rect_zone(board, *outline_kicad())
        z.SetNet(gnd)
        z.SetLayer(layer)
        z.SetZoneName(f"GND_{'F' if layer == pcbnew.F_Cu else 'B'}")
        z.SetLocalClearance(MM(GND_CLEAR))
        z.SetMinThickness(MM(0.25))
        z.SetPadConnection(pcbnew.ZONE_CONNECTION_FULL)
        z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
        board.Add(z)
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    board.BuildConnectivity()


def _grid():
    X0, Y0, X1, Y1 = outline_kicad()
    pts = []
    y = Y0 + 1.2
    while y < Y1 - 1.0:
        x = X0 + 1.2
        while x < X1 - 1.0:
            pts.append((x, y))
            x += 3.0
        y += 3.0
    return pts


def _routed_board(passes):
    board = pcbnew.CreateEmptyBoard()
    board.SetCopperLayerCount(2)
    _apply_rules(board)
    board.GetDesignSettings().m_NetSettings.GetDefaultNetclass().SetTrackWidth(MM(TRACK_W))
    _outline(board)
    place(board)
    _hole_keepouts(board)
    power_class(board)
    info = db.freeroute(board, passes, work=WORK, stem="pod")
    info["one_sided_vias_dropped"] = db.drop_one_sided_vias(board)
    info["one_sided_vias_left"] = db.one_sided_vias(board)
    board.BuildConnectivity()
    info.update(passes=passes, unconnected_after_route=board.GetConnectivity().GetUnconnectedCount(True))
    return board, info


def tidy_silk(board):
    """参照名は隠す（小さな板で互いに重なる）。口の 1 番と、付けない抵抗にだけ短い文字を裏に置く。"""
    for fp in board.GetFootprints():
        for f in fp.GetFields():
            if f.IsReference():
                f.SetVisible(False)
        for g in list(fp.GraphicalItems()):
            if g.GetLayer() in (pcbnew.F_SilkS, pcbnew.B_SilkS):
                fp.Remove(g)
    h = JLC["text_height_min"]
    ex, ey = to_kicad(*SPEC.THUMB_POD["left"]["keys"]["dial"])
    for text, (x, y) in {"A 100k": (ex, ey + 13.4), "B DNP": (ex + 5.0, ey + 13.4)}.items():
        t = pcbnew.PCB_TEXT(board)
        t.SetText(text)
        t.SetLayer(pcbnew.B_SilkS)
        t.SetMirrored(True)
        t.SetPosition(pcbnew.VECTOR2I_MM(x, y))
        t.SetTextSize(pcbnew.VECTOR2I_MM(h, h))
        t.SetTextThickness(pcbnew.FromMM(0.15))
        board.Add(t)


def main():
    tries = []
    for passes in PASSES_TRIED:
        board, info = _routed_board(passes)
        tries.append({k: info[k] for k in ("passes", "log_unrouted", "unconnected_after_route")})
        print("  試行", tries[-1])
        if info["log_unrouted"] == 0 and info["unconnected_after_route"] == 0 and not info["one_sided_vias_left"]:
            break
    else:
        raise SystemExit(f"どの回数でも引ききれなかった: {tries}")
    info["tries"] = tries
    info["gnd_vias"] = db.stitch(board, _grid())
    pour(board)
    thicken_silk(board)
    tidy_silk(board)
    n, unknown = fab_fields.stamp(board, SPEC)
    if unknown:
        raise SystemExit(f"種類の決まっていない部品（spec.FAB_KINDS）: {unknown}")
    info["fab_fields"] = n
    X0, Y0, X1, Y1 = outline_kicad()
    bad = []
    for fp in board.GetFootprints():
        for pad in fp.Pads():
            if pad.GetAttribute() != pcbnew.PAD_ATTRIB_NPTH:
                continue
            x, y = pcbnew.ToMM(pad.GetPosition().x), pcbnew.ToMM(pad.GetPosition().y)
            gap = min(x - X0, X1 - x, y - Y0, Y1 - y) - pcbnew.ToMM(pad.GetDrillSize().x) / 2
            if gap < NPTH_EDGE_MIN:
                bad.append(f"{fp.GetReference()} が外形まで {gap:.2f}mm")
    if bad:
        raise SystemExit("穴が外形に近すぎる: " + "; ".join(bad))
    info["unconnected"] = board.GetConnectivity().GetUnconnectedCount(True)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    pcbnew.SaveBoard(str(OUT), board)
    sync_project_rules(OUT)
    (PROJ / "pcb" / "pod_route.json").write_text(json.dumps(info, ensure_ascii=False, indent=1) + "\n")
    print("OK" if info["unconnected"] == 0 and info["log_unrouted"] == 0 else "NG", OUT, info)


if __name__ == "__main__":
    main()
