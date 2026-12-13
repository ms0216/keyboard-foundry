"""hhkb_tented の左手の親指の島の基板（projects/hhkb_tented/pcb/pod.kicad_pcb）とケースの島の部分の検査。

突き合わせる外の事実（**生成器の定数とは比べない**）:
  - 子基板の口の並び（決まっている: 1 V3V3・2 GND・3 ENC_A・4 ENC_B・5 ENC_PUSH・6 CLICK_L・7 CLICK_R）
  - TOP-UP の図面 EC12PSD-010（秋月 105770 と同じ系列）: 足の位置・爪の角穴・軸の長さ
  - JST の eSH.pdf（SM07B-SRSS-TB・SHR-07V-S-B の寸法）
  - HHKB の B 案（../2608042258_HHKB_devided の docs/hardware/joystick/BUILD.md 3-4: B 相の 100k は外す）
各検査の下に「故意に壊すと落ちる」検査を置く。
"""

import copy
import json
import math
import re
import shutil
import sys

import pytest

from conftest import ROOT, require
from foundry import paths
from foundry.board_dump import AT, LAYER, REF, pads
from foundry.boardhash import _blocks

sys.path.insert(0, str(ROOT / "projects" / "hhkb_tented" / "tools"))
import pod_geom as pg  # noqa: E402

BOARD = paths.PROJECTS / "hhkb_tented" / "pcb" / "pod.kicad_pcb"
S = pg.S

# 子基板の口の並び（タスクで決まった表をそのまま写す。spec にも生成器にも依らない）
CONNECTOR = {"1": "V3V3", "2": "GND", "3": "ENC_A", "4": "ENC_B", "5": "ENC_PUSH", "6": "CLICK_L", "7": "CLICK_R"}
# TOP-UP の図面 EC12PSD-010（取付面から見た図。軸が原点。y は図の上が +）
DRAWING_ABC = {"A": (-2.5, -7.5), "C": (0.0, -7.5), "B": (2.5, -7.5)}
DRAWING_SW = {"4": (-3.0, 7.0), "3": (-1.0, 7.0), "2": (1.0, 7.0), "1": (3.0, 7.0)}
DRAWING_LUG_OUTER = 13.2      # 2 つの角穴（2.0 × 2.1）の外側の縁から縁
DRAWING_SHAFT_TOP = 25.0      # 取付面から軸の先
DRAWING_SWITCH = ("4", "1")   # 押し込みのスイッチは端子 4 と 1（2・3 は LED）


def kicad_to_body(x, y):
    return x - 150.0, 100.0 - y


def parts(text):
    out = {}
    for name, blk in _blocks(text):
        a = AT.search(blk)
        p = {}
        for n, net in pads(blk):
            p.setdefault(n, []).append(net)
        pad_at = [(m.group(1), float(m.group(2)), float(m.group(3))) for m in
                  re.finditer(r'\(pad "([^"]*)"[^\n]*\n\s*\(at ([-\d.]+) ([-\d.]+)', blk)]
        out[REF.search(blk).group(1)] = dict(
            fp=name.split(":")[-1], x=float(a.group(1)), y=float(a.group(2)),
            rot=float(a.group(3) or 0) % 360, layer=LAYER.search(blk).group(1), pads=p, pad_at=pad_at, blk=blk)
    return out


@pytest.fixture(scope="module")
def board():
    return parts(BOARD.read_text())


# ---------------------------------------------------------------------------
# 結線: 口のピン → ネット、そのネットに部品の何がつながるか
# ---------------------------------------------------------------------------

def wiring_problems(b):
    bad = []
    j = b["J_POD"]["pads"]
    for n, want in CONNECTOR.items():
        if j.get(n) != [want]:
            bad.append(f"J_POD {n}: {j.get(n)} / 期待 {want}")
    e = b["ENC1"]["pads"]
    for pin, want in (("A", "ENC_A"), ("B", "ENC_B"), ("C", "GND"), ("4", "ENC_PUSH"), ("1", "GND")):
        if e.get(pin) != [want]:
            bad.append(f"ENC1 {pin}: {e.get(pin)} / 期待 {want}")
    for led in ("2", "3"):
        if e.get(led) != [""]:
            bad.append(f"ENC1 の LED の足 {led} がつながっている: {e.get(led)}")
    for ref, net in (("SW_CLICK_L", "CLICK_L"), ("SW_CLICK_R", "CLICK_R")):
        if sorted(sum((b[ref]["pads"].get(n, []) for n in ("1", "2")), [])) != sorted([net, "GND"]):
            bad.append(f"{ref}: {b[ref]['pads']}")
    for ref, net in (("R_ENC_A", "ENC_A"), ("R_ENC_B", "ENC_B")):
        if sorted(sum(b[ref]["pads"].values(), [])) != sorted(["V3V3", net]):
            bad.append(f"{ref}: {b[ref]['pads']}")
    # ダイオードも行列も無い（直接 GPIO）。板にある部品はこれだけ
    want_refs = {"J_POD", "ENC1", "SW_CLICK_L", "SW_CLICK_R", "R_ENC_A", "R_ENC_B", "H1", "H2", "H3"}
    if set(b) != want_refs:
        bad.append(f"部品の数が違う: 余り {sorted(set(b) - want_refs)} 不足 {sorted(want_refs - set(b))}")
    return bad


def test_every_connector_pin_carries_the_fixed_signal(board):
    assert wiring_problems(board) == []


def test_the_wiring_check_notices_swapped_pins(board):
    b = copy.deepcopy(board)
    p = b["J_POD"]["pads"]
    p["6"], p["7"] = p["7"], p["6"]
    assert len([s for s in wiring_problems(b) if s.startswith("J_POD")]) == 2
    b = copy.deepcopy(board)
    b["ENC1"]["pads"]["A"], b["ENC1"]["pads"]["B"] = b["ENC1"]["pads"]["B"], b["ENC1"]["pads"]["A"]
    assert len(wiring_problems(b)) == 2


def test_only_the_a_phase_pull_up_is_fitted(board):
    """HHKB の B 案: A 相の 100k は付け、B 相の 100k は付けない（足跡だけ）。BOM と CPL から外れていること。"""
    text = BOARD.read_text()
    blk = {r: p["blk"] for r, p in board.items()}
    assert "exclude_from_bom" in blk["R_ENC_B"] and "exclude_from_pos_files" in blk["R_ENC_B"]
    assert "exclude_from_bom" not in blk["R_ENC_A"]
    assert re.search(r'\(property "LCSC" "C149504"', blk["R_ENC_A"]), "A 相の 100k に LCSC の番号が無い"
    assert S.PARTS["res_100k"]["lcsc"] == "C149504"
    assert "res_100k_dnp" in S.NOT_ASSEMBLED and "encoder_ec12pl" in S.NOT_ASSEMBLED
    del text


def test_every_part_has_a_kind_for_ordering(board):
    left = [r for r in board if not re.fullmatch(r"H\d+", r) and not any(re.fullmatch(p, r) for p in S.FAB_KINDS)]
    assert left == []


# ---------------------------------------------------------------------------
# 位置: スイッチの中心 = spec のキーの位置。エンコーダの足 = 図面
# ---------------------------------------------------------------------------

def placement_problems(b):
    bad = []
    keys = S.THUMB_POD["left"]["keys"]
    for ref, name in (("SW_CLICK_L", "left_click"), ("SW_CLICK_R", "right_click"), ("ENC1", "dial")):
        got = kicad_to_body(b[ref]["x"], b[ref]["y"])
        if max(abs(got[0] - keys[name][0]), abs(got[1] - keys[name][1])) > 1e-3:
            bad.append(f"{ref} {got} / spec {keys[name]}")
    x0, y0, x1, y1 = S.POD_PCB
    for ref, p in b.items():
        x, y = kicad_to_body(p["x"], p["y"])
        if not (x0 < x < x1 and y0 < y < y1):
            bad.append(f"{ref} が基板の外 {x, y}")
    return bad


def test_the_switches_and_the_dial_sit_on_the_spec_key_positions(board):
    assert placement_problems(board) == []


def test_the_placement_check_notices_a_moved_switch(board):
    b = copy.deepcopy(board)
    b["SW_CLICK_R"]["x"] += 1.0
    assert placement_problems(b)


def encoder_pin_problems(b):
    """エンコーダの足（パッドの位置）が図面と同じ。KiCad の足跡の座標は y 下向き → 図の y を反転して比べる。"""
    bad = []
    e = b["ENC1"]
    assert e["rot"] == 0.0
    at = {}
    for n, x, y in e["pad_at"]:
        at.setdefault(n, []).append((x, -y))
    for n, (x, y) in {**DRAWING_ABC, **DRAWING_SW}.items():
        if at.get(n) != [(x, y)]:
            bad.append(f"足 {n}: {at.get(n)} / 図面 {(x, y)}")
    lugs = sorted(at.get("MP", []))
    hole = re.findall(r'\(pad "MP"[\s\S]*?\(drill oval ([\d.]+) ([\d.]+)\)', e["blk"])
    if len(lugs) != 2 or abs((lugs[1][0] - lugs[0][0]) + float(hole[0][0]) - DRAWING_LUG_OUTER) > 1e-6:
        bad.append(f"爪の角穴: {lugs} {hole}")
    return bad


def test_the_encoder_pins_and_lugs_match_the_drawing(board):
    """足 7 本と爪の角穴 2 つ（基板にはんだ付けして留める）が図面の位置。爪をはんだ付けすれば、エンコーダは
    基板に固く留まる（HHKB で「爪は厚い板で曲がらない・はんだ付けして留める端子」と分かった）。"""
    assert encoder_pin_problems(board) == []


def test_the_encoder_check_notices_a_mirrored_footprint(board):
    b = copy.deepcopy(board)
    b["ENC1"]["pad_at"] = [(n, -x, y) for n, x, y in b["ENC1"]["pad_at"]]
    assert len(encoder_pin_problems(b)) >= 4


# ---------------------------------------------------------------------------
# DRC
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def drc_record(tmp_path_factory):
    from foundry import drc

    require(paths.KICAD_CLI, "DRC")
    d = tmp_path_factory.mktemp("drc")
    for suf in (".kicad_pcb", ".kicad_pro"):
        shutil.copy(BOARD.with_suffix(suf), d / BOARD.with_suffix(suf).name)
    return drc.run(d / BOARD.name)


def test_the_board_has_no_drc_violation_and_nothing_unrouted(drc_record):
    """違反 0・未配線 0。警告は Kailh のソケットの足跡そのものの hole_to_hole（0.4398 < JLC 0.45）がキー 1 つに 1 件
    だけ（HHKB の本体基板と同じ・tests/test_regression_hhkb.py）。数が変わったら別の穴が近づいたということ。"""
    assert drc_record["violations"] == 0, drc_record["details"]
    assert drc_record["unconnected"] == 0
    assert drc_record["warning_kinds"] == {"hole_to_hole": 2}, drc_record["warning_kinds"]


def test_the_committed_drc_record_is_what_the_drc_says_now(drc_record):
    from foundry import drc

    assert json.loads(drc.report_path(BOARD).read_text()) == drc_record


# ---------------------------------------------------------------------------
# 高さ: つまみとキーキャップ
# ---------------------------------------------------------------------------

def knob_facts():
    """(つまみの上面, キーキャップの上面, つまみの側面と隣のキーキャップの横の隙)。プレートの上面から mm。"""
    top = pg.PCB_TOP + DRAWING_SHAFT_TOP + S.KNOB_OVER_SHAFT
    keys = S.THUMB_POD["left"]["keys"]
    dx, dy = keys["dial"]
    cap_half = (19.05 - 1.0) / 2           # render_case の仮のキーキャップと同じ幅
    gap = min(math.hypot(max(abs(kx - dx) - cap_half, 0), max(abs(ky - dy) - cap_half, 0))
              for n, (kx, ky) in keys.items() if n != "dial") - S.KNOB[0] / 2
    return top, S.KEYCAP_Z[1], gap


def test_the_knob_height_follows_the_drawing_and_sits_beside_the_caps():
    """つまみの上面は図面の軸の長さから: 基板の上面 −5.0 ＋ 25.0 ＋ 1.0 = +21.0。DSA のキーキャップの上面 +13.8 より
    7.2 高い（決定記録に書いた欠点）。つまみは隣のキャップの上に被らず、横に 2.0 以上空く。"""
    top, cap, gap = knob_facts()
    assert abs(top - pg.knob_top()) < 1e-9 and abs(top - 21.0) < 1e-9
    assert gap >= 2.0, gap
    assert top - S.KNOB[1] < cap, "つまみの下端がキャップの上面より上（キャップの上に浮いている）"


def test_the_knob_check_notices_a_dial_next_to_a_key(monkeypatch):
    keys = copy.deepcopy(S.THUMB_POD)
    keys["left"]["keys"]["dial"] = (33.0, -67.0)
    monkeypatch.setattr(S, "THUMB_POD", keys)
    assert knob_facts()[2] < 2.0


# ---------------------------------------------------------------------------
# 線の長さ
# ---------------------------------------------------------------------------

def test_the_cable_is_long_enough_for_the_route():
    """道の長さ（島の差し込む側の後ろ → 子基板の差し込む側の後ろ）＋余り 20 ≦ 買う線の長さ。"""
    assert pg.route_length() + 20.0 <= S.POD_CABLE_L, pg.route_length()


def test_the_length_check_notices_a_far_daughterboard(monkeypatch):
    monkeypatch.setattr(pg, "db_end", lambda: (68.0, 100.0))
    assert pg.route_length() + 20.0 > 120.0


def test_the_plug_dimensions_are_the_jst_drawing():
    """JST の eSH.pdf: SM07B-SRSS-TB は B 9.0・奥行 4.25・高さ 2.9。SHR-07V-S-B は幅 10.0・長さ 5・厚み 2.8。"""
    assert S.SH_HEADER == (9.0, 4.25, 2.9) and S.SH_PLUG == (10.0, 5.0, 2.8)
    assert S.POD_SLOT_W >= S.SH_PLUG[0] + 2 * 0.5


def test_the_fixed_connector_table_is_what_the_firmware_reads():
    """この検査が独立に持つ口の並び（CONNECTOR）と、ファームが読む spec.POD_PINS が同じ。片方だけ直すと、
    基板は正しくてもクリックが別の端子で読まれる。"""
    assert {k: v for k, v in CONNECTOR.items() if k not in ("1", "2")} == {str(n): v for n, v in S.POD_PINS.items()}


def test_the_daughterboard_port_reaches_the_firmware_pins():
    """子基板の J_ACC の 3〜7 番 → 板の配線 → XIAO のパッド → nRF の端子 が spec.ACC_PORT（ファームが読む表）と同じ。
    左はこの表でダイヤルとクリックを読むので、ここがずれると押したのと別のクリックが出る。"""
    import test_hhkb_tented_sensor as ts
    db = ts.daughterboard()
    mcu = dict(db["U_MCU"]["pads"])
    for n, net in db["J_ACC"]["pads"]:
        if n.isdigit() and int(n) in S.ACC_PORT:
            pads = {p for p, pn in mcu.items() if pn == net and p in ts.XIAO_PAD_GPIO}
            assert {ts.XIAO_PAD_GPIO[p] for p in pads} == {S.ACC_PORT[int(n)]}, (n, net, pads)


def test_the_port_trace_notices_a_swap(monkeypatch):
    port = dict(S.ACC_PORT)
    port[6], port[7] = port[7], port[6]
    monkeypatch.setattr(S, "ACC_PORT", port)
    with pytest.raises(AssertionError):
        test_the_daughterboard_port_reaches_the_firmware_pins()
