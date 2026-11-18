"""拡張キットの検討: kits_study.py の試しの線を、**板の複製**に書いて kicad-cli の DRC で判定する。**KiCad の Python（3.9・標準ライブラリだけ）。**

    "$KICAD_PYTHON" projects/cckb-click/tools/kits_drc_trial.py

本番の板（pcb/cckb-click_main.kicad_pcb）は読むだけ。build/cckb-click/kits/drc/ に複製を作り、次を足してから
ベタを塗り直して DRC をかける（独立の見直し 2 回目 重要 3: 升の近似では規則を守っているか判定できない）:
  - XIAO の足跡を Plus 用に: SMD のランドを幅 0.8 に細め、使う増えたピンにランドを足す（kits_study.xiao_pads と同じ値）
  - 切り替え IC: KiCad の Package_SO:TSSOP-16_4.4x5mm_P0.65mm
  - 口の脚: 貫通のランド φ1.30・穴 φ0.85 × 4
  - 試しの線（幅 0.2）・ビア（0.6 / 0.3）。ピンのランドの上で層を替える所は、足跡の貫通のランド（今の D0〜D6 と同じ作り）にする
結果は build/cckb-click/kits/drc/result.json（足した物が関わる違反と、元の板の違反の数）。
"""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pcbnew

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from foundry.paths import KICAD_CLI, KICAD_FOOTPRINTS  # noqa: E402
from foundry.pcb import ORIGIN  # noqa: E402

KITS = ROOT / "build" / "cckb-click" / "kits"
SRC = ROOT / "projects" / "cckb-click" / "pcb" / "cckb-click_main"
W, VIA_D, VIA_DRILL = 0.2, 0.6, 0.3
PIN_VIA = (0.6, 0.3)          # 足跡の中の貫通のランド（φ0.6 / 0.3 = ビアと同じ。kits_study がこの大きさで隙を見ている。モジュールの縁より外にだけ）


def P(x, y):
    return pcbnew.VECTOR2I_MM(ORIGIN[0] + x, ORIGIN[1] - y)


def net(board, name):
    n = board.FindNet(name)
    if n is None:
        n = pcbnew.NETINFO_ITEM(board, name)
        board.Add(n)
    return n


def inside(r, x, y):
    return r[0] - 1e-6 <= x <= r[2] + 1e-6 and r[1] - 1e-6 <= y <= r[3] + 1e-6


def simplify(pts):
    out = [pts[0]]
    for i in range(1, len(pts) - 1):
        a, b, c = out[-1], pts[i], pts[i + 1]
        if abs((b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])) > 1e-9:
            out.append(b)
    out.append(pts[-1])
    return out


def main(trial=None, work=None):
    """trial: 試しの線の JSON（既定 build/cckb-click/kits/trial.json）。work: 板の複製と結果を置く所（既定 …/kits/drc）。"""
    t = json.loads(Path(trial or KITS / "trial.json").read_text())
    work = Path(work or KITS / "drc")
    work.mkdir(parents=True, exist_ok=True)
    dst = work / "trial.kicad_pcb"
    shutil.copy(str(SRC) + ".kicad_pcb", dst)
    shutil.copy(str(SRC) + ".kicad_pro", work / "trial.kicad_pro")
    board = pcbnew.LoadBoard(str(dst))
    added_refs, added_nets = set(), set()

    # --- XIAO を Plus 用に ---
    mcu = board.FindFootprintByReference("U_MCU")
    xp = t["xiao_pads"]
    smd = {}
    for p in mcu.Pads():
        if p.GetAttribute() == pcbnew.PAD_ATTRIB_SMD:
            sz = p.GetSize(pcbnew.F_Cu) if hasattr(p, "GetSize") else p.GetSize()
            long_mm = max(pcbnew.ToMM(sz.x), pcbnew.ToMM(sz.y))
            p.SetSize(pcbnew.F_Cu, pcbnew.VECTOR2I_MM(long_mm, 0.8)) if p.GetSize(pcbnew.F_Cu).x > p.GetSize(pcbnew.F_Cu).y \
                else p.SetSize(pcbnew.F_Cu, pcbnew.VECTOR2I_MM(0.8, long_mm))
            smd[p.GetNumber()] = p
    pin_net = {pin: name for name, pin in t["pins"].items()}
    for name, r in xp.items():
        if name in smd:
            pad = smd[name]
        else:
            pad = pcbnew.PAD(smd["D0"])
            pad.SetNumber(name)
            mcu.Add(pad)
            pad.SetSize(pcbnew.F_Cu, pcbnew.VECTOR2I_MM(r[3] - r[1], r[2] - r[0]))   # D0 の向き（長い辺が板の y）のまま
            pad.SetPosition(P((r[0] + r[2]) / 2, (r[1] + r[3]) / 2))
            smd[name] = pad
        if name in pin_net:
            n = net(board, "KIT_" + pin_net[name])
            pad.SetNet(n)
            added_nets.add(n.GetNetname())

    # --- Plus の裏に出ている銅（はんだが触れうる: 見直し 3 回目 致命 1）。基板の銅ではないが、DRC に隙を見させるために
    #     表のランドとして入れる。網はそのピンの網（使わない増えたピンは、それぞれ別の網＝何にも触れてはいけない）
    for name, shape in t["plus_bottom"]:
        pad = pcbnew.PAD(mcu)
        pad.SetAttribute(pcbnew.PAD_ATTRIB_SMD)
        ls = pcbnew.LSET()
        ls.AddLayer(pcbnew.F_Cu)
        pad.SetLayerSet(ls)
        if "circle" in shape:
            pad.SetShape(pcbnew.PAD_SHAPE_CIRCLE)
            pad.SetSize(pcbnew.F_Cu, pcbnew.VECTOR2I_MM(shape["d"], shape["d"]))
            at = shape["circle"]
        else:
            pts = shape["poly"][0]
            xs, ys = [q[0] for q in pts], [q[1] for q in pts]
            pad.SetShape(pcbnew.PAD_SHAPE_RECT)
            pad.SetSize(pcbnew.F_Cu, pcbnew.VECTOR2I_MM(max(xs) - min(xs), max(ys) - min(ys)))
            pad.SetOrientationDegrees(0)
            at = ((max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2)
        pad.SetNumber(name + "_裏")
        mcu.Add(pad)
        if "circle" not in shape:
            pad.SetOrientation(pcbnew.EDA_ANGLE(0, pcbnew.DEGREES_T))
        pad.SetPosition(P(*at))
        own = [p for p in mcu.Pads() if p.GetNumber() == name]
        if own and own[0].GetNetCode() > 0:
            pad.SetNet(own[0].GetNet())
        else:                                   # 網の無いピン（D1・5V・使わない増えたピン）: そのピンのランドと裏の銅を同じ仮の網に
            n = net(board, "PLUS_" + name)
            pad.SetNet(n)
            for p in own:
                p.SetNet(n)
            added_nets.add(n.GetNetname())

    # --- 口の脚の近くの GND のビア（縫いのビア）を動かす物として消す ---
    moved = {tuple(round(v, 3) for v in xy) for xy in t["moved_vias"]}
    for tr in list(board.GetTracks()):
        if tr.GetClass() == "PCB_VIA" and tr.GetNetname() == "GND":
            q = tr.GetPosition()
            xy = (round(pcbnew.ToMM(q.x) - ORIGIN[0], 3), round(ORIGIN[1] - pcbnew.ToMM(q.y), 3))
            if any(abs(xy[0] - a) < 0.002 and abs(xy[1] - b) < 0.002 for a, b in moved):
                board.Remove(tr)

    # --- 切り替え IC ---
    fp = pcbnew.FootprintLoad(str(KICAD_FOOTPRINTS / "Package_SO.pretty"), "TSSOP-16_4.4x5mm_P0.65mm")
    fp.SetReference("U_TCA")
    board.Add(fp)
    fp.SetPosition(P(*t["tca_at"]))
    fp.SetOrientationDegrees(t.get("tca_rot", 0))     # kits_study.tca_pads と同じ向き
    added_refs.add("U_TCA")
    tca_net = {15: "SDA", 14: "SCL", 3: "RESET", 4: "SDA_左", 5: "SCL_左", 6: "SDA_手前", 7: "SCL_手前",
               9: "SDA_右", 10: "SCL_右"}
    for p in fp.Pads():
        nm = tca_net.get(int(p.GetNumber()))
        if nm:
            n = net(board, "KIT_" + nm)
            p.SetNet(n)
            added_nets.add(n.GetNetname())

    # --- 口の脚 ---
    leg_fp = {}
    for key, (x, y) in t["legs"].items():
        edge, k = key[:-1], int(key[-1])
        if edge not in leg_fp:
            f = pcbnew.FOOTPRINT(board)
            f.SetReference("J_" + {"左": "L", "右": "R", "手前": "F"}[edge])
            board.Add(f)
            leg_fp[edge] = f
            added_refs.add(f.GetReference())
        f = leg_fp[edge]
        pad = pcbnew.PAD(f)
        if t.get("kind") == "smd":       # 案 D: 横向きの受けのパッド（表だけ）。左右の口は奥行きが x
            a, w = t["pad"]
            sx, sy = (w, a) if edge in ("左", "右") else (a, w)
            pad.SetAttribute(pcbnew.PAD_ATTRIB_SMD)
            pad.SetShape(pcbnew.PAD_SHAPE_RECTANGLE)
            pad.SetSize(pcbnew.F_Cu, pcbnew.VECTOR2I_MM(sx, sy))
            pad.SetLayerSet(pad.SMDMask())
        else:
            pad.SetAttribute(pcbnew.PAD_ATTRIB_PTH)
            pad.SetShape(pcbnew.PAD_SHAPE_CIRCLE)
            pad.SetSize(pcbnew.F_Cu, pcbnew.VECTOR2I_MM(t["leg_land"], t["leg_land"]))
            pad.SetDrillSize(pcbnew.VECTOR2I_MM(t["leg_drill"], t["leg_drill"]))
            pad.SetLayerSet(pad.PTHMask())
        if t.get("castellated"):          # 案 B: 縁の半穴（外形が穴の中心を通る。JLC の castellated holes）
            pad.SetProperty(pcbnew.PAD_PROP_CASTELLATED)
        pad.SetNumber(str(k + 1))
        f.Add(pad)
        pad.SetPosition(P(x, y))
        nm = ["GND", "SDA_" + edge, "SCL_" + edge, "INT_" + edge][k]
        n = board.FindNet("GND") if nm == "GND" else net(board, "KIT_" + nm)
        pad.SetNet(n)
        if nm != "GND":
            added_nets.add(n.GetNetname())

    # --- 案 D: 位置決めの突起の穴（穴だけ・銅なし）と、本体のコートヤード ---
    if t.get("kind") == "smd":
        bw, bd, _ = t["body"]
        for edge, c in t["ports"].items():
            f = leg_fp[edge]
            for q in t["pegs"][edge]:
                h = pcbnew.PAD(f)
                h.SetAttribute(pcbnew.PAD_ATTRIB_NPTH)
                h.SetShape(pcbnew.PAD_SHAPE_CIRCLE)
                h.SetSize(pcbnew.F_Cu, pcbnew.VECTOR2I_MM(t["peg_d"], t["peg_d"]))
                h.SetDrillSize(pcbnew.VECTOR2I_MM(t["peg_d"], t["peg_d"]))
                h.SetLayerSet(h.UnplatedHoleMask())
                f.Add(h)
                h.SetPosition(P(*q))
            # 本体の外形 + 0.25 をコートヤードに（面は枠の外面 = 基板の縁の 0.3 外）
            face = {"右": 145.875, "左": -145.875, "手前": -50.625}[edge]
            if edge == "手前":
                x0, x1, y0, y1 = c - bw / 2, c + bw / 2, face, face + bd
            else:
                s = 1 if edge == "右" else -1
                x0, x1 = sorted([face, face - s * bd])
                y0, y1 = c - bw / 2, c + bw / 2
            cy = pcbnew.PCB_SHAPE(f)
            cy.SetShape(pcbnew.SHAPE_T_RECT)
            cy.SetLayer(pcbnew.F_CrtYd)
            cy.SetStart(P(x0 - 0.25, y1 + 0.25))
            cy.SetEnd(P(x1 + 0.25, y0 - 0.25))
            cy.SetWidth(pcbnew.FromMM(0.05))
            f.Add(cy)

    # --- 案 D: 口の GND のパッドから内へ、GND のスタブとビア ---
    for (px, py), (vx, vy) in t.get("gnd_pad_vias", []):
        gnd = board.FindNet("GND")
        v = pcbnew.PCB_VIA(board)
        board.Add(v)
        v.SetPosition(P(vx, vy))
        v.SetWidth(pcbnew.FromMM(VIA_D))
        v.SetDrill(pcbnew.FromMM(VIA_DRILL))
        v.SetNet(gnd)
        tr = pcbnew.PCB_TRACK(board)
        board.Add(tr)
        tr.SetStart(P(px, py))
        tr.SetEnd(P(vx, vy))
        tr.SetWidth(pcbnew.FromMM(W))
        tr.SetLayer(pcbnew.F_Cu)
        tr.SetNet(gnd)

    # --- 足した GND のビア（kits_study.py --stitch: GND の帯がビアから遠い所に打つ）---
    for x, y in t.get("extra_gnd_vias", []):
        v = pcbnew.PCB_VIA(board)
        board.Add(v)
        v.SetPosition(P(x, y))
        v.SetWidth(pcbnew.FromMM(VIA_D))
        v.SetDrill(pcbnew.FromMM(VIA_DRILL))
        v.SetNet(board.FindNet("GND"))

    # --- 線とビア ---
    layers = {0: pcbnew.F_Cu, 1: pcbnew.B_Cu}
    vias = 0
    for r in t["routes"]:
        if not r["ok"]:
            continue
        n = net(board, "KIT_" + r["net"])
        added_nets.add(n.GetNetname())
        runs, cur = [], [r["path"][0]]
        for q in r["path"][1:]:
            if q[0] != cur[-1][0]:
                runs.append(cur)
                x, y = q[1], q[2]
                pin = next((nm for nm, rr in xp.items() if inside(rr, x, y)), None)
                on_leg = t.get("kind") != "smd" and any(abs(x - lx) <= t["leg_land"] / 2 and abs(y - ly) <= t["leg_land"] / 2
                                                        for lx, ly in t["legs"].values())
                if pin:
                    pad = pcbnew.PAD(mcu)
                    pad.SetAttribute(pcbnew.PAD_ATTRIB_PTH)
                    pad.SetShape(pcbnew.PAD_SHAPE_CIRCLE)
                    pad.SetSize(pcbnew.F_Cu, pcbnew.VECTOR2I_MM(*[PIN_VIA[0]] * 2))
                    pad.SetDrillSize(pcbnew.VECTOR2I_MM(*[PIN_VIA[1]] * 2))
                    pad.SetLayerSet(pad.PTHMask())
                    pad.SetNumber(pin)
                    mcu.Add(pad)
                    rr = xp[pin]
                    pad.SetPosition(P((rr[0] + rr[2]) / 2, y))      # ランドの中心線に（kits_study も中心の列にだけビアを許す）
                    pad.SetNet(n)
                elif not on_leg:
                    v = pcbnew.PCB_VIA(board)
                    board.Add(v)
                    v.SetPosition(P(x, y))
                    v.SetWidth(pcbnew.FromMM(VIA_D))
                    v.SetDrill(pcbnew.FromMM(VIA_DRILL))
                    v.SetNet(n)
                    vias += 1
                cur = [q]
            else:
                cur.append(q)
        runs.append(cur)
        for run in runs:
            if len(run) < 2:
                continue
            pts = simplify([(q[1], q[2]) for q in run])
            for a, b in zip(pts, pts[1:]):
                tr = pcbnew.PCB_TRACK(board)
                board.Add(tr)
                tr.SetStart(P(*a))
                tr.SetEnd(P(*b))
                tr.SetWidth(pcbnew.FromMM(W))
                tr.SetLayer(layers[run[0][0]])
                tr.SetNet(n)
    board.Save(str(dst))

    raw = work / "drc.json"
    rc = subprocess.run([KICAD_CLI, "pcb", "drc", "--refill-zones", "--severity-all", "--format", "json",
                         "-o", str(raw), str(dst)], capture_output=True, text=True)
    if rc.returncode not in (0, 5) or not raw.exists():
        raise SystemExit(f"kicad-cli が失敗（{rc.returncode}）: {rc.stderr[-400:]}")
    rep = json.loads(raw.read_text())

    # この板の基板の検査（kits_study.py --checks）にかける写し: Plus の裏の仮のランドを抜いて保存し、kicad-cli でベタを塗り直す
    # （pcbnew の ZONE_FILLER をこの中で呼ぶと KiCad が落ちた）
    for p in list(mcu.Pads()):
        if p.GetNumber().endswith("_裏"):
            mcu.Remove(p)
        elif p.GetNetname().startswith("PLUS_"):      # 裏の銅のために付けた仮の網を外す（D1・D9・5V…は元どおり網なし）
            p.SetNetCode(0)
    clean = work / "clean.kicad_pcb"
    board.Save(str(clean))
    shutil.copy(str(SRC) + ".kicad_pro", work / "clean.kicad_pro")
    subprocess.run([KICAD_CLI, "pcb", "drc", "--refill-zones", "--save-board", "--format", "json",
                    "-o", str(work / "clean_drc.json"), str(clean)], capture_output=True, text=True)
    keys = added_nets | added_refs | {"U_MCU"}

    def ours(v):
        return any(any(k in it.get("description", "") for k in keys) for it in v.get("items", []))

    def module_only(v):
        """Plus のモジュール自身の銅どうし（裏の輪と半穴のランド: Seeed の足跡の寸法で、基板の側では直せない）。"""
        its = v.get("items", [])
        return len(its) == 2 and all("_裏" in it.get("description", "") for it in its)
    module_internal = [v for v in rep.get("violations", []) if module_only(v)]
    viol = [v for v in rep.get("violations", []) if not module_only(v)]
    unc = rep.get("unconnected_items", [])
    mine = [v for v in viol if ours(v)]
    mine_unc = [v for v in unc if ours(v)]
    kinds = {}
    for v in mine:
        kinds[v.get("type")] = kinds.get(v.get("type"), 0) + 1
    res = {"module_internal": len(module_internal), "violations_total": len(viol), "violations_ours": len(mine), "kinds_ours": kinds,
           "unconnected_total": len(unc), "unconnected_ours": len(mine_unc), "vias_added": vias,
           "details_ours": [[v.get("type"), v.get("severity"), [it.get("description") for it in v.get("items", [])]]
                            for v in mine[:60]],
           "details_other": [[v.get("type"), v.get("severity"), [it.get("description") for it in v.get("items", [])]]
                             for v in viol if not ours(v)][:30],
           "unconnected_ours_details": [[it.get("description") for it in v.get("items", [])] for v in mine_unc[:30]]}
    (work / "result.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
    base = json.loads((SRC.parent / "cckb-click_main.drc.json").read_text())
    res["baseline"] = {k: base[k] for k in ("violations", "unconnected", "warnings")}
    kinds_all = {}
    for v in viol + unc:
        kinds_all[v.get("type")] = kinds_all.get(v.get("type"), 0) + 1
    res["kinds_all"] = kinds_all
    (work / "result.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
    print(json.dumps({k: res[k] for k in ("baseline", "module_internal", "violations_total", "violations_ours", "kinds_all", "unconnected_total",
                                          "unconnected_ours", "vias_added")}, ensure_ascii=False))


if __name__ == "__main__":
    main(*sys.argv[1:3])
