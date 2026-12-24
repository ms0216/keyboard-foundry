"""発注する 2 枚（面付けの板・センサー基板）を**実際に発注する道具**（Fabrication Toolkit）に通し、その配置表どおりに
JLC の部品データ（EasyEDA・外の事実）を置いて、番号ごとのパッドと位置決めの穴が板に乗るかを見る。

JLC は配置表の座標に自分の部品データの原点を置き、回転をかける（裏の部品は回してから左右を裏返す。cckb の検査と同じ式）。
cckb-click では口の受け 3 個が 180° 逆に載る指示だった。ここでは MX のソケット 2 個の原点が 3.86 mm ずれていた（2026-12-24）。
"""

import csv
import json
import math
import shutil
import subprocess
from pathlib import Path

import pytest

from conftest import require
from foundry import paths

PCB = paths.PROJECTS / "hhkb_tented" / "pcb"
PLUGINS = Path.home() / "Documents/KiCad/10.0/3rdparty/plugins"
TOOL = "com_github_bennymeg_JLC-Plugin-for-KiCad"
EE = json.loads((Path(__file__).parent / "fixtures/easyeda/footprints_hhkb_tented.json").read_text())["parts"]
UNIT = 0.254
TOL = 0.35      # いちばん違うのは FFC の口の固定の足 0.32（足の大きさの違い）。位置決めのピンの間隔 0.5 より小さい
DUMP = """
import json, pcbnew, sys
b = pcbnew.LoadBoard(sys.argv[1]); o = b.GetDesignSettings().GetAuxOrigin()
json.dump([[f.GetReference(), p.GetNumber(), (p.GetPosition().x - o.x) / 1e6, (o.y - p.GetPosition().y) / 1e6,
            p.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH] for f in b.GetFootprints() for p in f.Pads()], open(sys.argv[2], "w"))
"""


def off(row, part, pads):
    """この行の部品を置いたときの、いちばん大きいずれ [mm]。"""
    a, side = math.radians(float(row["Rotation"])), -1 if row["Layer"] == "bottom" else 1
    hx, hy = part["head"]

    def at(x, y):
        x, y = (x - hx) * UNIT, (hy - y) * UNIT
        return (float(row["Mid X"]) + side * (x * math.cos(a) - y * math.sin(a)),
                float(row["Mid Y"]) + x * math.sin(a) + y * math.cos(a))

    copper = [(n, (x, y)) for _, n, x, y, bare in pads if n and not bare]
    if len(copper) != len(part["pads"]):
        return math.inf
    named = {n for n, _ in copper}
    # 固定の足は、JLC が続き番号・こちらが MP。番号の無い相手は、番号の付いていない足とだけ比べる
    worst = max(min((math.dist(at(x, y), p) for m, p in copper
                     if m == n or (n not in named and not m.isdigit())), default=math.inf)
                for n, x, y, _, _ in part["pads"])
    bare = [(x, y) for _, _, x, y, b in pads if b]
    return max([worst] + [min((math.dist(at(x, y), p) for p in bare), default=math.inf) for x, y, _ in part["holes"]])


def misplaced(rows, lcsc, pads):
    out = {}
    for r in rows:
        ref = r["Designator"]
        d = off(r, EE[lcsc[ref]], [p for p in pads if p[0] == ref])
        if d > TOL:
            out[ref] = round(d, 2)
    return out


@pytest.fixture(scope="module", params=[("panel_db_pod", 16, "bottom"), ("tb_sensor", 12, "top")], ids=lambda p: p[0])
def order(request, tmp_path_factory):
    require(paths.KICAD_PYTHON, "Fabrication Toolkit")
    require(PLUGINS / TOOL, "Fabrication Toolkit")
    name, count, side = request.param
    d = tmp_path_factory.mktemp("ft")
    for suf in (".kicad_pcb", ".kicad_pro"):
        shutil.copy(PCB / (name + suf), d)
    board = d / (name + ".kicad_pcb")
    r = subprocess.run([paths.KICAD_PYTHON, "-m", TOOL + ".cli", "-p", str(board), "-t", "-nI"],
                       cwd=PLUGINS, capture_output=True, text=True, timeout=600)
    assert (d / "production/positions.csv").exists(), r.stdout[-2000:] + r.stderr[-2000:]
    subprocess.run([paths.KICAD_PYTHON, "-c", DUMP, str(board), str(d / "pads.json")], check=True, capture_output=True, timeout=300)

    def read(f):
        return list(csv.DictReader((d / "production" / f).open(encoding="utf-8-sig")))
    lcsc = {x.strip(): b["LCSC Part #"] for b in read("bom.csv") for x in b["Designator"].split(",")}
    return name, count, side, read("positions.csv"), lcsc, json.loads((d / "pads.json").read_text())


def test_jlc_places_every_ordered_part_on_its_pads(order):
    _, count, side, rows, lcsc, pads = order
    assert len(rows) == count and {r["Designator"] for r in rows} == set(lcsc)
    assert {r["Layer"] for r in rows} == {side}
    assert misplaced(rows, lcsc, pads) == {}


def test_the_check_notices_any_part_turned_or_shifted(order):
    """**壊すと落ちる**: どの部品も、1 個だけ 90°・180° 回す／0.5 mm ずらすと、その部品だけが出る。"""
    _, _, _, rows, lcsc, pads = order
    for r in rows:
        for turn, dx in ((90, 0), (180, 0), (0, 0.5)):
            bad = dict(r, Rotation=float(r["Rotation"]) + turn, **{"Mid X": float(r["Mid X"]) + dx})
            assert set(misplaced([bad if q is r else q for q in rows], lcsc, pads)) == {r["Designator"]}, (r, turn, dx)


def test_the_check_notices_the_socket_without_its_offset(order):
    """ソケットの原点を直さない配置表（足跡の原点のまま = HHKB で出した物）は落ちる。"""
    name, _, _, rows, lcsc, pads = order
    if name != "panel_db_pod":
        return
    centre = {r: next((x, y) for ref, n, x, y, bare in pads
                      if ref == r and bare and all(math.dist((x, y), (u, v)) < 5.7 for q, _, u, v, b in pads if q == r and b))
              for r in ("SW_CLICK_L", "SW_CLICK_R")}
    raw = [dict(r, **{"Mid X": centre[r["Designator"]][0], "Mid Y": centre[r["Designator"]][1]})
           if r["Designator"] in centre else r for r in rows]
    assert set(misplaced(raw, lcsc, pads)) == set(centre)
