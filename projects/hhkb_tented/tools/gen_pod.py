"""左の角の基板（クリック 2 個・ホイール・中クリック・子基板への口 1 個）を作る。**KiCad の Python。**

    "$KICAD_PYTHON" projects/hhkb_tented/tools/gen_pod.py
    .venv/bin/python3 -m foundry.drc projects/hhkb_tented/pcb/pod.kicad_pcb

決定記録: docs/decisions/2026-12-23-thumb-front.md。部品の位置・向き・外形は pod_geom（手前の斜面の上の面の座標。
3 つをキーの手前の縁に平行に一列）。ここは面の座標 → KiCad の座標の写しと、部品の結線だけを持つ。

回路（行列もダイオードも無い。マイコンの端子に直結）:
  - クリック 2 個（MX・Kailh のホットスワップソケット）: 片側を CLICK_L / CLICK_R、もう片側を GND（内蔵のプルアップ）
  - ホイール（ALPS EC10E1220501）: A → ENC_A・B → ENC_B・C → GND。脚 2 本は GND
  - A・B は 1MΩ で V3V3 へ（R_ENC_A・R_ENC_B）、1nF で GND へ（C_ENC_A・C_ENC_B）。止まった位置で両方の相が
    閉じていても 6.6µA（spec.ENCODER の注記）
  - 中クリック（XKB TS-1187A・表）: ENC_PUSH と GND（内蔵のプルアップ）
  - 子基板への口 J_POD（JST SH 7 ピン横向き SM07B-SRSS-TB・裏・口を面の座標の +y（斜面の下）へ）。並びは子基板の口と同じ
    （1 V3V3・2 ENC_A・3 GND・4 ENC_B・5 ENC_PUSH・6 CLICK_L・7 CLICK_R）。1 番どうしをつなぐまっすぐな線 1 本
"""

import json
import re
import sys
from pathlib import Path

import pcbnew

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gen_db as db                     # noqa: E402  配線・ビアの道具を共有する（Freerouting の確かめ方も同じ）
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
# 口の 2・4〜7 番の役目は spec.POD_PINS が唯一の出所（ファームも同じ表を読む）
J_POD_NETS = {"1": "V3V3", "3": "GND", **{str(n): name for n, name in SPEC.POD_PINS.items()}}
POWER_NETS = {"V3V3", "GND"}
TRACK_W = 0.25
GND_CLEAR = 0.3
PASSES_TRIED = (100, 150, 200, 60, 80, 120, 250, 300)

ENC_NETS = {"A": "ENC_A", "B": "ENC_B", "C": "GND", "MP": "GND"}
J_POD_ROT = 0          # 裏に返した J_POD の口（足跡の +y・固定の金具の側）を面の座標の +y へ（検査がパッドの位置で確かめる）


def to_kicad(x, y):
    """面の座標（y 上向き・外から見る）→ KiCad の座標（y 下向き・表から見る）。面の真ん中が KiCad の (150, 100)。"""
    return 150.0 + x, 100.0 - y


def encoder_footprint(board):
    """ALPS EC10E1220501 の足跡（カタログ p.295 の「取付穴」の図）。原点はホイールの中心（足跡の局所 = ホイールの
    局所。KiCad の y は下向きなので局所の y を反転して置く）。"""
    fp = pcbnew.FOOTPRINT(board)
    fp.SetFPID(pcbnew.LIB_ID("", "RotaryEncoder_Alps_EC10E_Horizontal"))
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
        p.SetPosition(pcbnew.VECTOR2I_MM(x, -y))
        fp.Add(p)

    pins, lugs = pod_geom.enc_pins()
    for n, (x, y) in pins.items():
        pad(n, x, y, 1.0, (1.6, 1.6))
    _, _, lw, ll = SPEC.EC10E_LUG
    for x, y in lugs:      # 脚の穴 1.8（局所の x）× 2.1（局所の y）
        pad("MP", x, y, (lw, ll), (lw + 0.8, ll + 0.8), pcbnew.PAD_SHAPE_OVAL)
    w, t, _top = SPEC.EC10E_BODY
    f = pod_geom.enc_face()
    for layer, (x0, x1, hy) in ((pcbnew.F_Fab, (f, f + t, w / 2)),
                                (pcbnew.F_CrtYd, (f - 0.25, max(f + t, lugs[0][0] + lw / 2 + 0.4) + 0.25, w / 2 + 0.25))):
        r = pcbnew.PCB_SHAPE(fp, pcbnew.SHAPE_T_RECT)
        r.SetStart(pcbnew.VECTOR2I_MM(x0, -hy))
        r.SetEnd(pcbnew.VECTOR2I_MM(x1, hy))
        r.SetLayer(layer)
        r.SetWidth(MM(0.05 if layer == pcbnew.F_CrtYd else 0.1))
        fp.Add(r)
    return fp


def parts():
    """(参照名, 足跡（(ライブラリ, 名前) か "encoder"）, (x, y, 角度, 面)（KiCad の座標）, {パッド: ネット}, 値)。"""
    pg = pod_geom
    out = []
    for name, ref, net in (("left_click", "SW_CLICK_L", "CLICK_L"), ("right_click", "SW_CLICK_R", "CLICK_R")):
        # 足跡は表に置き、ソケットのパッド（裏）でつなぐ（本体基板と同じ。fab_fields が CPL の面を裏に直す）
        x, y, r = pg.place(name)
        out.append((ref, (KEYSW, SW_FP), (*to_kicad(x, y), r, "F"), {"1": net, "2": "GND"}, "CPG151101S11-2"))
    wx, wy, wr = pg.place("wheel")
    out.append(("ENC1", "encoder", (*to_kicad(wx, wy), wr, "F"), ENC_NETS, "EC10E1220501"))
    mx, my = pg.local("wheel", *pg.mid_sw())
    out.append(("SW_MID", (FP / "Button_Switch_SMD.pretty", "SW_Push_1P1T_XKB_TS-1187A"),
                (*to_kicad(mx, my), wr + 90, "F"), {"1": "ENC_PUSH", "2": "GND"}, "TS-1187A-B-A-B"))
    cx, cy = pg.conn()
    out.append(("J_POD", (FP / "Connector_JST.pretty", "JST_SH_SM07B-SRSS-TB_1x07-1MP_P1.00mm_Horizontal"),
                (*to_kicad(cx, cy), J_POD_ROT, "B"), J_POD_NETS, "SM07B-SRSS-TB"))
    # 抵抗とコンデンサは裏（JLC で組む部品を全部裏にそろえる）。2 × 2
    for i, (ref, kind, nets, val) in enumerate((
            ("R_ENC_A", "R_0805_2012Metric", {"1": "V3V3", "2": "ENC_A"}, "1M"),
            ("R_ENC_B", "R_0805_2012Metric", {"1": "V3V3", "2": "ENC_B"}, "1M"),
            ("C_ENC_A", "C_0603_1608Metric", {"1": "ENC_A", "2": "GND"}, "1nF"),
            ("C_ENC_B", "C_0603_1608Metric", {"1": "ENC_B", "2": "GND"}, "1nF"))):
        px, py = pg.local(*PASSIVES_AT[ref])
        lib = "Resistor_SMD.pretty" if ref.startswith("R") else "Capacitor_SMD.pretty"
        out.append((ref, (FP / lib, kind), (*to_kicad(px, py), pg.place(PASSIVES_AT[ref][0])[2], "B"), nets, val))
    for i, (x, y) in enumerate(pg.holes(), 1):
        out.append((f"H{i}", (FP / "MountingHole.pretty", "MountingHole_2.2mm_M2"), (*to_kicad(x, y), 0, "F"), {}, "M2"))
    return out


# 受け身の部品の位置（部品の局所）。エンコーダの足の列の +y（口の右隣・右クリックのソケットの上）に 2 × 2（段の間 3.0）。
# 裏のソケットの箱（y 6.8 まで）・口（x 4.9 まで）・H3 のねじの頭（x 12.96 から）・外形の上の縁から離した。
# 足の列の手前（−y）に置いたときは、Freerouting がその辺り（面の座標 y −8 より下）へ 1 本も線を引かず、
# 位置・向き・段の間・固定の引き出しをどう変えても 4 本残った（2026-12-15・原因は突き止めていない）。
# 口のそばにあれば、線から入る雑音もここで落ちる
PASSIVES_AT = {"R_ENC_A": ("wheel", 7.6, 11.4), "C_ENC_A": ("wheel", 11.2, 11.4),
               "R_ENC_B": ("wheel", 7.6, 8.4), "C_ENC_B": ("wheel", 11.2, 8.4)}


SW_FP = "SW_Hotswap_Kailh_MX_1.00u"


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
    """角の基板の外形（KiCad の座標の多角形）。"""
    return [to_kicad(x, y) for x, y in pod_geom.outline()]


def wheel_cut_kicad():
    """ホイールが落ち込む切り欠き（KiCad の座標の 4 点）。"""
    x0, y0, x1, y1 = pod_geom.wheel_cut()
    return [to_kicad(*pod_geom.local("wheel", x, y)) for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]


def bbox_kicad():
    pts = outline_kicad()
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


def _loop(board, pts):
    for a, b in zip(pts, pts[1:] + pts[:1]):
        seg = pcbnew.PCB_SHAPE(board, pcbnew.SHAPE_T_SEGMENT)
        seg.SetStart(pcbnew.VECTOR2I_MM(*a))
        seg.SetEnd(pcbnew.VECTOR2I_MM(*b))
        seg.SetLayer(pcbnew.Edge_Cuts)
        seg.SetWidth(MM(0.1))
        board.Add(seg)


def _outline(board):
    _loop(board, outline_kicad())
    _loop(board, wheel_cut_kicad())


def _cut_keepout(board):
    """ホイールの切り欠きの周り 0.6 に線・ビアを通さない（自動配線が切り欠きの縁の隙 0.3 を守らなかった）。"""
    x0, y0, x1, y1 = pod_geom.wheel_cut()
    m = 0.6
    z = pcbnew.ZONE(board)
    pts = pcbnew.VECTOR_VECTOR2I()
    for x, y in ((x0 - m, y0 - m), (x1 + m, y0 - m), (x1 + m, y1 + m), (x0 - m, y1 + m)):
        pts.append(pcbnew.VECTOR2I_MM(*to_kicad(*pod_geom.local("wheel", x, y))))
    z.AddPolygon(pts)
    z.SetIsRuleArea(True)
    z.SetZoneName("WHEEL_CUT")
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


def _hole_keepouts(board):
    """ねじの頭（裏・M2 なべ φ3.8）の円の中に線・ビアを通さない（子基板と同じ作法）。"""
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
    db.thermal_pads(board)
    gnd = board.FindNet("GND")
    for layer in (pcbnew.F_Cu, pcbnew.B_Cu):
        z = pcbnew.ZONE(board)
        pts = pcbnew.VECTOR_VECTOR2I()
        for x, y in outline_kicad():
            pts.append(pcbnew.VECTOR2I_MM(x, y))
        z.AddPolygon(pts)
        z.SetNet(gnd)
        z.SetLayer(layer)
        z.SetZoneName(f"GND_{'F' if layer == pcbnew.F_Cu else 'B'}")
        z.SetLocalClearance(MM(GND_CLEAR))
        z.SetMinThickness(MM(0.25))
        z.SetPadConnection(pcbnew.ZONE_CONNECTION_FULL)
        db.pour_zone_thermal(z)
        z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
        board.Add(z)
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    board.BuildConnectivity()


def _grid():
    """GND を縫うビアの候補（外形の 1.2 内・ホイールの切り欠きの外）。"""
    X0, Y0, X1, Y1 = bbox_kicad()
    inner = pod_geom.offset(pod_geom.outline(), -1.2)
    cx0, cy0, cx1, cy1 = pod_geom.wheel_cut()
    pts = []
    y = Y0 + 1.2
    while y < Y1 - 1.0:
        x = X0 + 1.2
        while x < X1 - 1.0:
            bx, by = x - 150.0, 100.0 - y
            lx, ly = _to_local("wheel", bx, by)
            if pod_geom.inside(inner, bx, by) and not (cx0 - 1.0 < lx < cx1 + 1.0 and cy0 - 1.0 < ly < cy1 + 1.0):
                pts.append((x, y))
            x += 3.0
        y += 3.0
    return pts


def _to_local(name, x, y):
    """面の (x, y) → 部品の局所。"""
    import math
    px, py, r = pod_geom.place(name)
    a = math.radians(-r)
    dx, dy = x - px, y - py
    return dx * math.cos(a) - dy * math.sin(a), dx * math.sin(a) + dy * math.cos(a)


def _edge_gap(x, y):
    """KiCad の座標の点から、外形とホイールの切り欠きの辺までの最短距離。"""
    best = 1e9
    for loop in (outline_kicad(), wheel_cut_kicad()):
        for (ax, ay), (bx, by) in zip(loop, loop[1:] + loop[:1]):
            vx, vy = bx - ax, by - ay
            t = max(0.0, min(1.0, ((x - ax) * vx + (y - ay) * vy) / (vx * vx + vy * vy)))
            best = min(best, ((x - ax - vx * t) ** 2 + (y - ay - vy * t) ** 2) ** 0.5)
    return best


def _routed_board(passes):
    board = pcbnew.CreateEmptyBoard()
    board.SetCopperLayerCount(2)
    _apply_rules(board)
    board.GetDesignSettings().m_NetSettings.GetDefaultNetclass().SetTrackWidth(MM(TRACK_W))
    _outline(board)
    place(board)
    _hole_keepouts(board)
    _cut_keepout(board)
    power_class(board)
    info = db.freeroute(board, passes, work=WORK, stem="pod")
    info["one_sided_vias_dropped"] = db.drop_one_sided_vias(board)
    info["one_sided_vias_left"] = db.one_sided_vias(board)
    board.BuildConnectivity()
    info.update(passes=passes, unconnected_after_route=board.GetConnectivity().GetUnconnectedCount(True))
    return board, info


def tidy_silk(board):
    """参照名と足跡の絵の線は消す（小さな板で互いに重なる）。"""
    for fp in board.GetFootprints():
        for f in fp.GetFields():
            if f.IsReference():
                f.SetVisible(False)
        for g in list(fp.GraphicalItems()):
            if g.GetLayer() in (pcbnew.F_SilkS, pcbnew.B_SilkS):
                fp.Remove(g)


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
    bad = []
    for fp in board.GetFootprints():
        for pad in fp.Pads():
            if pad.GetAttribute() != pcbnew.PAD_ATTRIB_NPTH:
                continue
            x, y = pcbnew.ToMM(pad.GetPosition().x), pcbnew.ToMM(pad.GetPosition().y)
            gap = _edge_gap(x, y) - pcbnew.ToMM(pad.GetDrillSize().x) / 2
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
