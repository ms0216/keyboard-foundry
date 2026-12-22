"""子基板と左の角の基板の面付け（pcb/panel_db_pod.kicad_pcb・tools/panelize.py・決定記録 2026-12-14-co-order）。

発注するのは面付けした板。だから「面付けした板が、検査を通した 2 枚そのものか」と「桟が口の前に無いか」を見る。
"""

import json
import re
import shutil

import pytest

from conftest import require
from foundry import paths
from foundry.board_dump import AT, LAYER, REF
from foundry.boardhash import _blocks

PCB = paths.PROJECTS / "hhkb_tented" / "pcb"
PANEL = PCB / "panel_db_pod.kicad_pcb"
SOURCES = [PCB / "db.kicad_pcb", PCB / "pod.kicad_pcb"]
LCSC = re.compile(r'\(property "LCSC" "([^"]*)"')
ATTR = re.compile(r"\(attr ([^)]*)\)")
MOUTHS = ("J_ACC", "J_MAIN", "J_POD", "U_MCU")   # 口（プラグ・FFC・USB）のある部品


def footprints(text):
    out = {}
    for _, blk in _blocks(text):
        a = AT.search(blk)
        attr = ATTR.search(blk)
        lc = LCSC.search(blk)
        out[REF.search(blk).group(1)] = dict(
            x=float(a.group(1)), y=float(a.group(2)), rot=float(a.group(3) or 0) % 360,
            layer=LAYER.search(blk).group(1), lcsc=lc.group(1) if lc else None,
            placed="exclude_from_pos_files" not in (attr.group(1) if attr else ""))
    return out


def ordered(fps):
    """JLC が付ける物（配置表に出る物）: 参照名 → (LCSC・面・向き)。"""
    return {r: (f["lcsc"], f["layer"], f["rot"]) for r, f in fps.items() if f["placed"]}


@pytest.fixture(scope="module")
def panel():
    return footprints(PANEL.read_text())


def test_the_panel_orders_exactly_the_parts_of_the_two_boards(panel):
    want = {}
    for s in SOURCES:
        want.update(ordered(footprints(s.read_text())))
    assert ordered(panel) == want
    # 子基板 9（口の直列の 1kΩ 3 を 2026-12-17 に足した）・角 7（ソケット 2・J_POD・1MΩ 2・1nF 2。エンコーダと中クリックの
    # タクトは手ではんだ）
    assert len(want) == 16


def test_each_board_sits_in_the_panel_as_it_was_checked(panel):
    """部品どうしの位置が元の板と同じ（板ごとに 1 つのずれで重なる）。元の板を直して面付けし直していないと落ちる。"""
    for s in SOURCES:
        src = footprints(s.read_text())
        shifts = {(round(panel[r]["x"] - f["x"], 3), round(panel[r]["y"] - f["y"], 3))
                  for r, f in src.items() if not re.fullmatch(r"H\d+", r)}   # 取付穴は 2 枚で同じ名前（2 枚目は H1_1 へ）
        assert len(shifts) == 1, (s.name, shifts)
    text = PANEL.read_text()
    for kind in ("(segment", "(via", "(arc"):
        assert text.count(kind) == sum(s.read_text().count(kind) for s in SOURCES), kind


def test_panel_marks_are_not_ordered_as_parts(panel):
    marks = [r for r in panel if r.startswith("KiKit_")]
    assert marks and not [r for r in marks if panel[r]["placed"]]


def bite_lines(panel):
    """ミシン目の穴を切れ目ごとに: {切れ目の番号: [(x, y)]}。参照名は KiKit_MB_<切れ目>_<穴>。"""
    out = {}
    for r, f in panel.items():
        m = re.fullmatch(r"KiKit_MB_(\d+)_(\d+)", r)
        if m:
            out.setdefault(m.group(1), []).append((f["x"], f["y"]))
    return out


def only_side_edges(lines):
    """どの切れ目も縦の線（x が一定）= 桟は左右の縁だけ。"""
    return all(max(x for x, _ in pts) - min(x for x, _ in pts) < 0.01 for pts in lines.values())


def db_edges(panel):
    """面付けの中の子基板の左右の縁の x と、上下の範囲 (x0, x1, y0, y1)。"""
    text = SOURCES[0].read_text()
    pts = [(float(x), float(y)) for item in re.findall(r"\n\t\(gr_\w+\n.*?\n\t\)", text, re.S) if '"Edge.Cuts"' in item
           for x, y in re.findall(r"\((?:start|mid|end) ([-\d.]+) ([-\d.]+)\)", item)]
    src = footprints(text)["U_MCU"]
    dx, dy = panel["U_MCU"]["x"] - src["x"], panel["U_MCU"]["y"] - src["y"]
    xs, ys = [x + dx for x, _ in pts], [y + dy for _, y in pts]
    return min(xs), max(xs), min(ys), max(ys)


def db_lines(panel, lines):
    """子基板の切れ目だけ（角の基板は多角形で、桟が斜めの縁にも付く）: 真ん中が子基板の外形の縁から 0.6 以内。"""
    x0, x1, y0, y1 = db_edges(panel)

    def on_edge(pts):
        x, y = sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)
        if not (x0 - 0.6 <= x <= x1 + 0.6 and y0 - 0.6 <= y <= y1 + 0.6):
            return False
        return min(abs(x - x0), abs(x - x1), abs(y - y0), abs(y - y1)) <= 0.6
    return {k: v for k, v in lines.items() if on_edge(v)}


def nearest_bite(panel, lines, ref):
    x, y = panel[ref]["x"], panel[ref]["y"]
    return min(((px - x) ** 2 + (py - y) ** 2) ** 0.5 for pts in lines.values() for px, py in pts)


def test_tabs_are_off_every_mouth(panel):
    """子基板の口（J_ACC・FFC・XIAO の USB）は上下の縁にある → 子基板の桟は左右の縁だけ。角の J_POD の口は外形の縁
    （0.4 内）にあり、プラグは縁の外へ出る → 桟がプラグの長さ（5）＋口の半分の奥行より近くに無い（口の前の縁に無い）。
    桟の跡が口の前に残るとプラグが奥まで入らない。"""
    lines = bite_lines(panel)
    assert len(lines) >= 8, lines.keys()
    dbl = db_lines(panel, lines)
    assert len(dbl) == 4 and only_side_edges(dbl)      # 左右 2 つずつ。多いのは、つながる相手のいない出っ張り（2026-12-23）
    for r in ("J_ACC", "J_MAIN", "U_MCU"):
        assert panel[r]["rot"] in (0.0, 90.0, 180.0, 270.0)
    # 口は上下を向く: FFC・JST は 0/180、XIAO（USB が板の縦の端）は 90
    assert {panel[r]["rot"] for r in ("J_ACC", "J_MAIN")} <= {0.0, 180.0}
    assert panel["U_MCU"]["rot"] in (90.0, 270.0)
    assert nearest_bite(panel, lines, "J_POD") >= 5.0 + 4.25 / 2


def test_the_edge_check_notices_a_tab_on_a_top_edge_or_by_the_pod_mouth(panel):
    lines = bite_lines(panel)
    x, y = panel["J_ACC"]["x"], panel["J_ACC"]["y"]
    y = min(db_edges(panel)[2:], key=lambda e: abs(e - y))      # 口のある縁
    lines["999"] = [(x, y), (x + 0.8, y), (x + 1.6, y)]
    assert not only_side_edges(db_lines(panel, lines))
    x, y = panel["J_POD"]["x"], panel["J_POD"]["y"]
    lines["998"] = [(x - 4.0, y)]
    assert nearest_bite(panel, lines, "J_POD") < 5.0 + 4.25 / 2


@pytest.fixture(scope="module")
def drc_record(tmp_path_factory):
    from foundry import drc

    require(paths.KICAD_CLI, "DRC")
    d = tmp_path_factory.mktemp("drc")
    for suf in (".kicad_pcb", ".kicad_pro", ".kicad_dru"):
        shutil.copy(PANEL.with_suffix(suf), d / PANEL.with_suffix(suf).name)
    return drc.run(d / PANEL.name)


def test_the_panel_has_no_drc_violation(drc_record):
    """違反 0・未配線 0。警告はミシン目の穴どうし（0.3mm・わざと）と、角の Kailh の足跡の 2 件（元の板と同じ）だけ。"""
    print("DRC 警告の内訳:", drc_record["warning_kinds"])
    assert drc_record["violations"] == 0, drc_record["details"]
    assert drc_record["unconnected"] == 0
    assert set(drc_record["warning_kinds"]) <= {"hole_to_hole"}


def test_the_committed_drc_record_is_what_the_drc_says_now(drc_record):
    from foundry import drc

    assert json.loads(drc.report_path(PANEL).read_text()) == drc_record
