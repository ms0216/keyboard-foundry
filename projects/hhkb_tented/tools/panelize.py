"""左右共通の子基板と左の角の基板を 1 枚に面付けする（JLC にまとめて発注するため。決定記録 2026-12-14-co-order）。

KiCad の Python（3.9）＋ KiKit で動かす:
    "$KICAD_PYTHON" projects/hhkb_tented/tools/panelize.py
出力: pcb/panel_db_pod.kicad_pcb（発注するのはこれ。もとの 2 枚は面付けの元として残す）

並べ方: [枠] 子基板 [隙] 角の基板 [枠]。桟（タブ）は**左右の縁だけ**に付ける:
- 子基板は下の縁に J_ACC と FFC の口（J_MAIN）、上の縁に XIAO の USB が出る（XIAO は利用者が手ではんだ）
- 左の角の基板は多角形で、桟は斜めの縁にも付く。J_POD の口は外形の縁（0.4 内）にあり、プラグは縁の外へ出る。
  桟の跡が口の前に来ていないことを検査が口から桟までの距離で見る
桟の跡（ミシン目を折った残り）が口の前に残ると、プラグが奥まで入らない。だから口のある縁には桟を付けない。
枠の上下の帯は、組み立ての機械が板を送るときにつかむレール（JLC の基準穴と基準マークをここに置く）。

センサー基板（pcb/tb_sensor）は部品が表なので入れない（2 枚は裏。混ぜると両面の組み立てになる）。
"""

import sys
from pathlib import Path

import pcbnew
from kikit import panelize_ui_impl as ki
from kikit.panelize import Origin, Panel
from kikit.units import mm as MM
from pcbnew import VECTOR2I

HERE = Path(__file__).resolve().parent
PCB = HERE.parent / "pcb"
BOARDS = [PCB / "db.kicad_pcb", PCB / "pod.kicad_pcb"]
OUT = PCB / "panel_db_pod.kicad_pcb"

GAP = 3.0           # 板と板・板と枠の隙（ミシン目の穴 φ0.5 と、折った跡を削る余地）
FRAME_W = 5.0       # 枠の幅（JLC の組み立てのレールは 5mm 以上）
TAB_W = 3.0         # 桟の幅
MILL_R = 1.0        # 内角の丸み（JLC の外形の刃は φ2.0 まで小さくならない）


def preset():
    return ki.obtainPreset([":jlcTooling"],
        layout={"type": "grid"},
        tabs={"type": "fixed", "hcount": "2", "vcount": "0", "hwidth": f"{TAB_W}mm", "vwidth": f"{TAB_W}mm",
              "mindistance": "1mm"},
        cuts={"type": "mousebites", "drill": "0.5mm", "spacing": "0.8mm", "offset": "0.25mm", "prolong": "0.5mm"},
        framing={"type": "frame", "width": f"{FRAME_W}mm", "hspace": f"{GAP}mm", "vspace": f"{GAP}mm", "cuts": "none"},
        # 基準穴（JLC の 3 穴・φ1.152）と基準マークは枠の帯の真ん中（外の縁から FRAME_W / 2）。既定の 0 だと穴が角で切れた
        tooling={"type": "3hole", "hoffset": f"{FRAME_W / 2}mm", "voffset": f"{FRAME_W / 2}mm", "size": "1.152mm"},
        fiducials={"type": "3fid", "hoffset": "10mm", "voffset": f"{FRAME_W / 2}mm", "coppersize": "1mm", "opening": "2mm"},
        post={"millradius": f"{MILL_R}mm"})


def edge_box(path):
    b = pcbnew.LoadBoard(str(path))
    return b, b.GetBoardEdgesBoundingBox()


def build_tabs(t, panel, framing):
    """桟を付ける（ki.buildTabs の fixed と同じ）。ただし隣の板と向き合う縁では、隣の板の高さの範囲だけ: 背の高い板の
    はみ出した所にも桟が作られ、どこにもつながらない出っ張りが残った（2026-12-23）。"""
    panel.clearTabsAnnotations()
    panel.buildTabAnnotationsFixed(t["hcount"], t["vcount"], t["hwidth"], t["vwidth"], t["mindistance"], framing)
    subs = panel.substrates
    for i, s in enumerate(subs):
        for dx, n in ((-1, i + 1), (1, i - 1)):          # 桟の向きは板の中へ: 右の縁は (-1, 0)、左の縁は (1, 0)
            if 0 <= n < len(subs):
                _, y0, _, y1 = subs[n].bounds()
                s.annotations = [a for a in s.annotations if a.direction[0] != dx or y0 <= a.origin[1] <= y1]
    return panel.buildTabsFromAnnotations(t["fillet"])


def main(out=OUT):
    p = preset()
    first, _ = edge_box(BOARDS[0])
    panel = Panel(str(out))
    panel.inheritDesignSettings(first)
    panel.inheritProperties(first)
    panel.inheritTitleBlock(first)
    panel.inheritLayerNames(first)

    # 左から順に、縦の真ん中をそろえて並べる。参照名は 2 枚で重ならない（重なったら止める）。網の名前は板ごとに分ける
    refs, x = set(), 0
    substrates = []
    for i, path in enumerate(BOARDS):
        b, bb = edge_box(path)
        mine = {f.GetReference(): f for f in b.GetFootprints()}
        clash = refs & set(mine)
        # 取付穴（H1〜）は 2 枚とも同じ名前。部品表にも配置表にも出ない物だけ、2 枚目以降で名前に板の印を付ける
        bad = [r for r in clash if not (mine[r].IsExcludedFromBOM() and mine[r].IsExcludedFromPosFiles())]
        if bad:
            raise SystemExit(f"参照名が重なる（部品表に出る物）: {sorted(bad)}")
        refs |= set(mine)
        w = bb.GetWidth()
        panel.appendBoard(str(path), VECTOR2I(x + w // 2, 0), origin=Origin.Center,
                          tolerance=5 * MM, netRenamer=lambda n, orig, i=i: f"B{i}-{orig}",
                          refRenamer=lambda n, orig, c=frozenset(clash), i=i: f"{orig}_{i}" if orig in c else orig, inheritDrc=False)
        x += w + int(GAP * MM)
    substrates = panel.substrates
    framing = ki.dummyFramingSubstrate(substrates, p)
    panel.buildPartitionLineFromBB(framing)
    tab_cuts = build_tabs(p["tabs"], panel, framing)
    pre = panel.boardSubstrate.substrates
    frame_cuts = ki.buildFraming(p, panel)
    ki.buildTabFillets(p, panel, pre)
    ki.buildTooling(p, panel)
    ki.buildFiducials(p, panel)
    ki.buildPostprocessing(p["post"], panel)
    ki.makeTabCuts(p, panel, tab_cuts)
    ki.makeOtherCuts(p, panel, frame_cuts)
    # 銅の塗りは、ミシン目の穴を入れたあとに塗り直す（元の板の塗りのままだと、穴が子基板の GND の塗りに 0mm で
    # かかった。折った縁に銅が出る。2026-12-14 の DRC で見つけた）
    panel.save(refillAllZones=True)
    tidy(out)
    print("面付けした", out)


def tidy(path):
    """面付けのあとの片付け:
    - 隣り合う桟の切れ目が同じ所に開けた穴（DRC の holes_co_located）の後の方を消す
    - 基準マーク・基準穴・ミシン目を部品表と配置表から外す（Fabrication Toolkit が配置表に載せていた）"""
    b = pcbnew.LoadBoard(str(path))
    seen, gone = set(), 0
    for fp in list(b.GetFootprints()):
        if not fp.GetReference().startswith("KiKit_"):
            continue
        fp.SetExcludedFromBOM(True)
        fp.SetExcludedFromPosFiles(True)
        if not fp.GetReference().startswith("KiKit_MB_"):
            continue
        p = fp.GetPosition()
        key = (round(p.x / 1000), round(p.y / 1000))      # 1µm で同じ所
        if key in seen:
            b.Remove(fp)
            gone += 1
        seen.add(key)
    b.Save(str(path))
    print("重なったミシン目の穴を消した", gone)


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else OUT)
