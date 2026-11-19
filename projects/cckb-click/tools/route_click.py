"""cckb-click の基板を配線して、発注に使う板 projects/cckb-click/pcb/cckb-click_main.kicad_pcb を作る。**KiCad の Python。**

    tools/kb cckb-click pcb                                          # 未配線の板（置く・ネットを張る）
    "$KICAD_PYTHON" projects/cckb-click/tools/route_click.py         # ここ。配線 → ベタ → GND ビア
    .venv/bin/python3 -m foundry.drc projects/cckb-click/pcb/cckb-click_main.kicad_pcb

順序（docs/knowledge/pcb.md。CCKB の projects/cckb/tools/route_pcb.py と同じ）:
  1. **全部の網を決まった形で引く**（click_routes.plan: 行列・電源・XIAO と 595 の角〔corner_run〕・拡張キット〔kit_run〕。板の上のパッドから）。
     2026-11-19 から自動配線（Freerouting・升目の道探し）を使わない（前は SPI・電源の枝を Freerouting で引いた形を置き直していた。
     角で斜めの線とビアが絡んでいた: docs/kits-study.md §8.1）
  2. GND の SMD パッドに同じ層のスタブ → ビア（ベタが偶然被っている接続に頼らない。決まった線でもう繋いだパッドは除く）
  3. 両面の GND ベタ → リング（アンテナの禁止域の縁）→ フェンス → 格子 → 離島 → 塗り直し
  4. 保存と記録（route.json）

**ベタ・ビア・置けるかの判定は CCKB の道具をそのまま使う**（監査を 4 回通した物。projects/cckb/tools/route_pcb.py を読み込む。
CCKB の側は変えない）。
"""

import hashlib
import math
import importlib.util
import json
import re
import shutil
import sys
from pathlib import Path

import pcbnew

HERE = Path(__file__).resolve().parent
PROJ = HERE.parent
ROOT = PROJ.parents[1]
CCKB = ROOT / "projects" / "cckb"
for p in (str(ROOT), str(PROJ)):
    if p not in sys.path:
        sys.path.insert(0, p)


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


rp = _load("cckb_route_pcb", CCKB / "tools" / "route_pcb.py")       # Space・gnd_fanout・pour・ring・fence_and_grid・離島 ほか
board_geometry = sys.modules["board_geometry"]                      # rp が読み込んだ projects/cckb/tools/board_geometry.py

import click_layout                                     # noqa: E402
import click_routes                                     # noqa: E402
from foundry import boardhash                           # noqa: E402
from foundry.pcb import sync_project_rules              # noqa: E402
from foundry.project import load                        # noqa: E402

SRC = PROJ / "pcb" / "unrouted" / "cckb-click_main.kicad_pcb"
OUT = PROJ / "pcb" / "cckb-click_main.kicad_pcb"
MM = pcbnew.FromMM


def _extra():
    """projects/cckb-click/pcb_extra.py（ルール領域の名前と層・ベタだけを禁止する領域）。"""
    return sys.modules.get("click_pcb_extra") or _load("click_pcb_extra", PROJ / "pcb_extra.py")


# 拡張キットの細かいピンの部品（GND のファンアウトを細いスタブで探す）
KIT_REF = re.compile(r"U_TCA|U_ESD_[LFR]|C_TCA|C_INT_[LFR]|J_[LFR]")
KIT_STUB_W = 0.2          # ピンの間隔 0.5（USON-10）・0.65（TSSOP-16）の GND のピンから出す細いスタブ（CCKB の道具は 0.3 固定で出られない）


def _stub_clear(space, a, b, layer, w=KIT_STUB_W, clear=0.2):
    """a → b のスタブ（幅 w・layer）が、ほかの網の物から clear 以上離れているか。"""
    t = pcbnew.PCB_TRACK(space.board)
    t.SetStart(a)
    t.SetEnd(b)
    t.SetWidth(MM(w))
    t.SetLayer(layer)
    sh = t.GetEffectiveShape(layer)
    bb = t.GetBoundingBox()
    for ibb, it in space.items:
        if ibb.GetLeft() > bb.GetRight() + MM(1) or ibb.GetRight() < bb.GetLeft() - MM(1) or \
                ibb.GetTop() > bb.GetBottom() + MM(1) or ibb.GetBottom() < bb.GetTop() - MM(1):
            continue
        if it.GetNetname() == "GND" or not it.IsOnLayer(layer):
            continue
        if it.GetEffectiveShape(layer).Collide(sh, MM(clear)):
            return False
    return True


def gnd_fanout_click(board, space):
    """GND の SMD パッドから同じ層のスタブ → ビア（CCKB の rp.gnd_fanout）。拡張キットの細かいピンの部品（KIT_REF）だけは、
    幅 0.2 のスタブで、どの向き・5 mm まで探す。置いた物の名前の一覧を返す。"""
    kit = [(fp, p) for fp in board.GetFootprints() if KIT_REF.fullmatch(fp.GetReference())
           for p in fp.Pads() if p.GetNetname() == "GND" and p.GetAttribute() == pcbnew.PAD_ATTRIB_SMD]
    gnd = board.FindNet("GND")
    # 決まった線（click_routes.corner_run・kit_run）がもう GND のビアへ繋いだパッド（595 の 13 番・TCA の GND）は、ファンアウトに見せない
    ends = {(e.x, e.y) for t in board.GetTracks() if t.GetClass() == "PCB_TRACK" and t.GetNetname() == "GND" for e in (t.GetStart(), t.GetEnd())}
    done_pads = [p for fp in board.GetFootprints() for p in fp.Pads()
                 if p.GetNetname() == "GND" and p.GetAttribute() == pcbnew.PAD_ATTRIB_SMD
                 and any(abs(x - p.GetPosition().x) <= p.GetBoundingBox().GetWidth() / 2 and
                         abs(y - p.GetPosition().y) <= p.GetBoundingBox().GetHeight() / 2 for x, y in ends)]
    kit = [(fp, p) for fp, p in kit if p not in done_pads]
    hidden = [p for _, p in kit] + done_pads
    for p in hidden:                              # CCKB の道具に見せない（太いスタブで探して落ちる）
        p.SetNetCode(0)
    try:
        placed = rp.gnd_fanout(board, space)
    finally:
        for p in hidden:
            p.SetNet(gnd)
    space.refresh()
    failed = []
    for fp, p in kit:
        q, c = p.GetPosition(), fp.GetPosition()
        layer = pcbnew.F_Cu
        out = math.atan2(q.y - c.y, q.x - c.x) if (q.x, q.y) != (c.x, c.y) else 0.0
        dirs = sorted((math.radians(a) for a in range(0, 360, 10)), key=lambda a: abs(math.remainder(a - out, 2 * math.pi)))
        done = False
        for dist in (0.7, 0.9, 1.2, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0, 4.5, 5.0):
            for ang in dirs:
                pos = pcbnew.VECTOR2I(int(q.x + math.cos(ang) * MM(dist)), int(q.y + math.sin(ang) * MM(dist)))
                if space.free(pos, "GND") and _stub_clear(space, q, pos, layer):
                    space.add_via(pos, "GND")
                    t = pcbnew.PCB_TRACK(board)
                    t.SetStart(q)
                    t.SetEnd(pos)
                    t.SetWidth(MM(KIT_STUB_W))
                    t.SetLayer(layer)
                    t.SetNet(gnd)
                    board.Add(t)
                    space.items.append((t.GetBoundingBox(), t))
                    placed.append(f"{fp.GetReference()}.{p.GetNumber()}")
                    done = True
                    break
            if done:
                break
        if not done:
            failed.append((fp, p))
    # 出口の無いパッド: 同じ部品の、もうビアを持つ GND のパッドへ真っ直ぐ結ぶ（USON-10 の 3 番と 8 番は本体の下で向かい合う 0.77 間隔）
    left = []
    for fp, p in failed:
        sib = [o for o in fp.Pads() if o.GetNetname() == "GND" and o.GetNumber() != p.GetNumber()
               and f"{fp.GetReference()}.{o.GetNumber()}" in placed]
        q = p.GetPosition()
        sib.sort(key=lambda o: math.hypot(o.GetPosition().x - q.x, o.GetPosition().y - q.y))
        if sib and math.hypot(sib[0].GetPosition().x - q.x, sib[0].GetPosition().y - q.y) < MM(1.0) \
                and _stub_clear(space, q, sib[0].GetPosition(), pcbnew.F_Cu):
            t = pcbnew.PCB_TRACK(board)
            t.SetStart(q)
            t.SetEnd(sib[0].GetPosition())
            t.SetWidth(MM(KIT_STUB_W))
            t.SetLayer(pcbnew.F_Cu)
            t.SetNet(gnd)
            board.Add(t)
            space.items.append((t.GetBoundingBox(), t))
            placed.append(f"{fp.GetReference()}.{p.GetNumber()}→{sib[0].GetNumber()}")
        else:
            left.append(f"{fp.GetReference()}.{p.GetNumber()}")
    if left:
        raise SystemExit(f"拡張キットの GND のファンアウトが置けないパッド: {left}")
    return placed


def snap_to_pad_centers(board, tol=MM(0.002)):
    """決まった線の端のうち、同じ網のパッドの中心から tol 以内の物を中心ぴったりに合わせる（合わせた数）。
    計画の座標は 0.1 µm に丸めてあるので、パッドの中心（nm）と食い違い、GND のつながりを端の一致で数える道具
    （CCKB の gnd_components）が、静電気対策の GND のパッドを浮いていると見た（2026-11-19）。"""
    centers = {}
    for fp in board.GetFootprints():
        for pd in fp.Pads():
            if pd.GetNetname():
                centers.setdefault(pd.GetNetname(), []).append(pd.GetPosition())
    n = 0
    for t in board.GetTracks():
        if t.GetClass() != "PCB_TRACK":
            continue
        for get, put in ((t.GetStart, t.SetStart), (t.GetEnd, t.SetEnd)):
            q = get()
            c = next((c for c in centers.get(t.GetNetname(), ()) if c != q and abs(c.x - q.x) <= tol and abs(c.y - q.y) <= tol), None)
            if c is not None:
                put(c)
                n += 1
    return n


def main(argv=()):
    proj = load(PROJ)
    lay = click_layout.Layout(proj)
    board = pcbnew.LoadBoard(str(SRC))
    geo = board_geometry.dump_board(board)
    segs, mvias, wide = click_routes.plan(proj, geo["pads"])
    n_mx = rp.lay_segments(board, segs)
    rp.lay_vias(board, mvias)
    pw_w = proj.spec.POWER_TRACK_W
    n_pw = rp.lay_segments(board, wide, width=pw_w)
    n_snap = snap_to_pad_centers(board)
    space = rp.Space(board)
    fan = gnd_fanout_click(board, space)
    fan_vias = [rp.cad(t.GetPosition()) for t in board.GetTracks() if t.GetClass() == "PCB_VIA" and t.GetNetname() == "GND"]
    print(f"   行列 {n_mx} 区間・ビア {len(mvias)} / 電源の決まった線 {n_pw} 区間 / GND ファンアウト {len(fan)} 個", flush=True)
    n_thin = rp.widen_thin(board)
    print(f"   細い線を太らせた: {n_thin} / 端をパッドの中心に合わせた: {n_snap}", flush=True)

    from foundry.pcb import to_kicad
    _extra().no_fill_areas(board, lay, to_kicad)     # ベタだけを禁止する領域は、配線の後で足す（理由は pcb_extra.NO_FILL_LAYERS）
    rp.pour(board)
    rp.fill(board)
    space = rp.Space(board)
    n_ring = rp.ring(board, space, lay.antenna_keepout())
    n_fence, n_grid = rp.fence_and_grid(board, space)
    # 束の帯（表のベタを塗らない所）に落ちた格子・フェンスのビアは、表に繋がる銅が無い（KiCad の via_dangling）。
    # **離島の手当ての前に**消す（後で消すと、そのビアだけで繋がっていた島が浮く）
    band = lay.fanout_band()
    in_band = [v for v in board.GetTracks() if v.GetClass() == "PCB_VIA" and v.GetNetname() == "GND"
               and rp.cad(v.GetPosition()) not in fan_vias            # パッドのスタブの先のビアは残す（表はスタブに繋がっている）
               and band[0] < rp.cad(v.GetPosition())[0] < band[2] and band[1] - 0.3 < rp.cad(v.GetPosition())[1] < band[3] + 0.3]
    for v in in_band:
        board.Remove(v)
    if in_band:
        rp.fill(board)
    print(f"   束の帯に落ちた縫いのビアを消した: {len(in_band)}", flush=True)
    space = rp.Space(board)
    n_is, left = rp.stitch_islands(board, space)
    n_dbl, single = rp.double_single_via_islands(board, space)
    removed = sum(a for _, a in left)
    for z in rp.gnd_zones(board):                 # 繋げなかった島は消す（浮いた銅は 2.4GHz でアンテナになりうる）
        z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
    rp.fill(board)
    n_join = rp.join_gnd_components(board, rp.Space(board))
    n_orphan = rp.orphan_gnd_vias(board)
    if n_orphan:
        rp.fill(board)
    n_decl = rp.declared_gnd_vias(board, getattr(proj.spec, "GND_STITCH_AT", ()))
    if n_decl:
        rp.fill(board)
    if len(rp.gnd_components(board)) != 1:
        raise SystemExit(f"GND が {len(rp.gnd_components(board))} 個の成分に分かれたまま")
    print(f"   GND ビア: リング {n_ring} / フェンス {n_fence} / 格子 {n_grid} / 離島 {n_is} / 消した島 {len(left)} 個 {removed:.2f} mm²"
          f" / 1 本の島に足した {n_dbl} / 1 本のまま {[(round(a, 1), round(L, 1)) for _, a, L in single]}"
          f" / 浮いた組を本土へつないだビア {n_join} / 浮いた組のビアを消した {n_orphan} / 宣言したビア {n_decl}", flush=True)

    board.BuildConnectivity()
    unconnected = board.GetConnectivity().GetUnconnectedCount(False)
    board.Save(str(OUT))
    shutil.copy(SRC.with_suffix(".kicad_pro"), OUT.with_suffix(".kicad_pro"))
    sync_project_rules(OUT, getattr(proj.spec, "DRC_SEVERITY", None),
                       pth_hole_clearance=getattr(proj.spec, "DRC_PTH_HOLE_CLEARANCE", False),
                       tighten=getattr(proj.spec, "DRC_RULES", None))
    areas = {("F" if lay_ == pcbnew.F_Cu else "B"): round(sum(a for l2, a, _, _ in rp.islands(board) if l2 == lay_), 1)
             for lay_ in (pcbnew.F_Cu, pcbnew.B_Cu)}
    rec = dict(board=OUT.name, unrouted=SRC.name, unrouted_fingerprint=boardhash.fingerprint(SRC),
               unrouted_sha256=hashlib.sha256(SRC.read_bytes()).hexdigest(),
               routing="planned",
               matrix_segments=n_mx, matrix_vias=len(mvias), power_segments=n_pw, gnd_fanout=len(fan), ring=n_ring, fence=n_fence, grid=n_grid,
               band_vias_removed=len(in_band), island_vias=n_is, second_island_vias=n_dbl, declared_vias=n_decl,
               single_via_islands=[dict(layer="F.Cu" if l_ == pcbnew.F_Cu else "B.Cu", area_mm2=round(a, 2), length_mm=round(L, 2))
                                   for l_, a, L in single],
               islands_removed=len(left), islands_removed_mm2=round(removed, 2), joined_vias=n_join,
               orphan_vias_removed=n_orphan, gnd_area_mm2=areas, unconnected=unconnected)
    (PROJ / "pcb" / "route.json").write_text(json.dumps(rec, ensure_ascii=False, indent=2) + "\n")
    print(f"{'OK' if unconnected == 0 else 'NG'} {OUT.name}: 未配線 {unconnected} / GND の面積 {areas}")
    return 0 if unconnected == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
