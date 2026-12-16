"""hhkb_tented の左の角の基板（projects/hhkb_tented/pcb/pod.kicad_pcb）の検査。左クリック・ホイール・右クリックを
左の角の面に一列に並べた板（面の座標: 原点は面の真ん中・x は面の中で下向き・z は面の外向きの法線）。

突き合わせる外の事実（**生成器の定数とは比べない**）:
  - 子基板の口の並び（決まっている: 1 V3V3・2 ENC_A・3 GND・4 ENC_B・5 ENC_PUSH・6 CLICK_L・7 CLICK_R）
  - ALPS の EC10E のカタログ（p.295 の取付穴の図・EC10E1220501）: 足 A・B・C の 2.5 おき・軸を差す面から見て
    左から A・B・C（C が共通）・取付の脚の穴 1.8 × 2.1 の中心どうし 9.0・足の列から脚まで 2.0・取付の高さ 9.0
  - JST の eSH.pdf（SM07B-SRSS-TB の側面図: 信号の足は口の反対の面から 0.7 出る。固定の金具は口の側。
    SHR-07V-S-B の寸法）
  - 手の型（tools/hand.py: 日本人の男の 50 パーセンタイルの手から出した親指の付け根）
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
import gen_case as gc  # noqa: E402
import hand  # noqa: E402
import pod_geom as pg  # noqa: E402

BOARD = paths.PROJECTS / "hhkb_tented" / "pcb" / "pod.kicad_pcb"
S = pg.S

# 子基板の口の並び（タスクで決まった表をそのまま写す。spec にも生成器にも依らない）
CONNECTOR = {"1": "V3V3", "2": "ENC_A", "3": "GND", "4": "ENC_B", "5": "ENC_PUSH", "6": "CLICK_L", "7": "CLICK_R"}
# ALPS EC10E のカタログの図（軸を差す面を見る。y は面を見て左が +・x は面から奥が +）
DRAWING_PIN_P = 2.5
DRAWING_PIN_DRILL = 1.0
DRAWING_LUG_PITCH = 9.0       # 脚の穴の中心どうし（図の 10.8 は外の縁どうし）
DRAWING_LUG_BEHIND = 2.0      # 足の列から脚の穴の中心まで
DRAWING_LUG_HOLE = (1.8, 2.1)
DRAWING_MOUNT_H = 9.0         # 基板の上面から軸の中心


def kicad_to_facet(x, y):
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
    for pin, want in (("A", ["ENC_A"]), ("B", ["ENC_B"]), ("C", ["GND"]), ("MP", ["GND", "GND"])):
        if e.get(pin) != want:
            bad.append(f"ENC1 {pin}: {e.get(pin)} / 期待 {want}")
    for ref, nets in (("SW_CLICK_L", ["CLICK_L", "GND"]), ("SW_CLICK_R", ["CLICK_R", "GND"]),
                      ("SW_MID", ["ENC_PUSH", "GND"]),
                      ("R_ENC_A", ["V3V3", "ENC_A"]), ("R_ENC_B", ["V3V3", "ENC_B"]),
                      ("C_ENC_A", ["ENC_A", "GND"]), ("C_ENC_B", ["ENC_B", "GND"])):
        got = {n: sorted(set(v)) for n, v in b[ref]["pads"].items() if n in ("1", "2")}
        if sorted(sum(got.values(), [])) != sorted(nets):
            bad.append(f"{ref}: {b[ref]['pads']}")
    # ダイオードも行列も無い（直接 GPIO）。板にある部品はこれだけ
    want_refs = {"J_POD", "ENC1", "SW_CLICK_L", "SW_CLICK_R", "SW_MID", "R_ENC_A", "R_ENC_B", "C_ENC_A", "C_ENC_B",
                 "H1", "H2", "H3"}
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
    b = copy.deepcopy(board)
    b["SW_MID"]["pads"]["2"] = ["ENC_A"] * len(b["SW_MID"]["pads"]["2"])
    assert wiring_problems(b)


def test_both_phases_have_a_1m_pull_up_and_a_1nf_cap_and_hand_soldered_parts_are_off_the_order(board):
    """EC10E1220501 は 24 クリック・12 パルス: 止まった所で両相とも閉じていることがある。内蔵の引き上げ（約 13k）だと
    止まっている間ずっと 0.25mA 流れるので、外の 1MΩ で引き上げる（流れるのは 1 相 3.3µA）。1nF は線の雑音を落とす。
    エンコーダと中クリックのタクトは手ではんだ付け（BOM と CPL から外れていること）。"""
    blk = {r: p["blk"] for r, p in board.items()}
    for ref, lcsc in (("R_ENC_A", "C17514"), ("R_ENC_B", "C17514"), ("C_ENC_A", "C1588"), ("C_ENC_B", "C1588")):
        assert "exclude_from_bom" not in blk[ref], ref
        assert re.search(rf'\(property "LCSC" "{lcsc}"', blk[ref]), ref
    for ref in ("ENC1", "SW_MID"):
        assert "exclude_from_bom" in blk[ref] and "exclude_from_pos_files" in blk[ref], ref
    assert {"encoder_ec10e", "tact_ts1187a"} <= set(S.NOT_ASSEMBLED)


def test_every_part_has_a_kind_for_ordering(board):
    left = [r for r in board if not re.fullmatch(r"H\d+", r) and not any(re.fullmatch(p, r) for p in S.FAB_KINDS)]
    assert left == []


# ---------------------------------------------------------------------------
# 位置: 3 つの部品は角の面に一列（ケースの柱と窓と同じ pod_geom）。局所の −y が親指の付け根を向く（手の型）
# ---------------------------------------------------------------------------

def cmc_angles():
    """傾きごとの、面の −y と、面の真ん中から親指の付け根（手の型）への向きの間の角（°・面に写して測る）。"""
    from build123d import Pos

    out = {}
    for deg in S.SHELL_DEGS:
        x, y, _ = tuple((gc.pod_location(deg).inverse() * Pos(*hand.cmc("left"), 0)).position)
        out[deg] = math.degrees(math.atan2(abs(x), -y)) if y < 0 else 180.0
    return out


def placement_problems(b):
    """3 つの中心がケースの見込み（pod_geom.place）と同じ・回していない・外形の中に全部の部品。"""
    bad = []
    for ref, name in (("SW_CLICK_L", "left_click"), ("ENC1", "wheel"), ("SW_CLICK_R", "right_click")):
        x, y = kicad_to_facet(b[ref]["x"], b[ref]["y"])
        px, py, pr = pg.place(name)
        if math.hypot(x - px, y - py) > 1e-3:
            bad.append(f"{ref} の位置 ({x:.3f}, {y:.3f}) / ケース ({px:.3f}, {py:.3f})")
        if abs((b[ref]["rot"] - pr + 180) % 360 - 180) > 1e-3:
            bad.append(f"{ref} の向き {b[ref]['rot']}")
    poly = pg.outline()
    for ref, p in b.items():
        if not pg.inside(poly, *kicad_to_facet(p["x"], p["y"])):
            bad.append(f"{ref} が基板の外")
    return bad


def test_the_clicks_and_the_wheel_sit_where_the_case_expects(board):
    assert placement_problems(board) == []


def test_the_placement_check_notices_a_moved_or_turned_part(board):
    b = copy.deepcopy(board)
    b["SW_CLICK_R"]["x"] += 1.0
    assert placement_problems(b)
    b = copy.deepcopy(board)
    b["ENC1"]["rot"] += 10.0
    assert placement_problems(b)


def test_the_parts_face_the_thumb_base_at_every_tilt():
    """回さずに置いた部品の局所の −y（スイッチの足の向き・ホイールの回る向きの手前）が、どの傾きでも親指の付け根
    （手の型）から 10° 以内。親指はホイールを付け根へ向けて引き、クリックを付け根の側から押す。"""
    assert max(cmc_angles().values()) < 10.0, cmc_angles()


def test_the_thumb_base_check_notices_a_turned_facet(monkeypatch):
    monkeypatch.setattr(S, "OMNIS_FACET_YAW_ELEV", (S.OMNIS_FACET_YAW_ELEV[0] + 40.0, S.OMNIS_FACET_YAW_ELEV[1]))
    assert max(cmc_angles().values()) > 10.0


def encoder_pin_problems(b):
    """エンコーダの足と脚の穴が図と同じ。足跡の座標（KiCad の y 下向き）の y を反転すると部品の局所（+y が面を見て左）。"""
    bad = []
    at = {}
    for n, x, y in b["ENC1"]["pad_at"]:
        at.setdefault(n, []).append((x, -y))
    if not all(len(at.get(n, [])) == 1 for n in "ABC"):
        return [f"足の数: {at}"]
    (bx, by), = at["B"]
    want = {"A": [(bx, by + DRAWING_PIN_P)], "C": [(bx, by - DRAWING_PIN_P)],
            "MP": [(bx + DRAWING_LUG_BEHIND, by - DRAWING_LUG_PITCH / 2),
                   (bx + DRAWING_LUG_BEHIND, by + DRAWING_LUG_PITCH / 2)]}
    for n, w in want.items():
        got = sorted((round(x, 3), round(y, 3)) for x, y in at.get(n, []))
        if got != sorted((round(x, 3), round(y, 3)) for x, y in w):
            bad.append(f"{n}: {got} / 図 {w}")
    drills = re.findall(r'\(pad "([ABC]|MP)"[^\n]*\n[\s\S]*?\(drill (oval )?([\d.]+)(?: ([\d.]+))?\)', b["ENC1"]["blk"])
    for n, oval, d1, d2 in drills:
        got = (float(d1), float(d2)) if oval else float(d1)
        if got != (DRAWING_LUG_HOLE if n == "MP" else DRAWING_PIN_DRILL):
            bad.append(f"{n} の穴 {got}")
    if len(drills) != 5:
        bad.append(f"穴の数 {len(drills)}")
    return bad


def test_the_encoder_pins_and_lugs_match_the_catalog_drawing(board):
    """足 3 本と脚の穴 2 つが図の位置・大きさ。脚をはんだ付けすれば、ホイールを押す力（中クリック）を基板が受ける。"""
    assert encoder_pin_problems(board) == []


def test_the_encoder_check_notices_a_mirrored_footprint(board):
    b = copy.deepcopy(board)
    b["ENC1"]["pad_at"] = [(n, x, -y) for n, x, y in b["ENC1"]["pad_at"]]
    assert len(encoder_pin_problems(b)) >= 2


def test_the_wheel_top_is_level_with_the_key_caps():
    """ホイールの軸の高さ = 基板の上面 ＋ 図の取付の高さ 9.0。ホイールの上端 = キーキャップの上面（親指が段差なしに
    クリックからホイールへ滑る）。切り欠きはホイールの幅と、基板の上面で切ったホイールの弦より広い。"""
    assert pg.wheel_axis_z() == pytest.approx(pg.PCB_TOP + DRAWING_MOUNT_H)
    assert pg.wheel_axis_z() + pg.wheel_r() == pytest.approx(S.KEYCAP_Z[1])
    x0, y0, x1, y1 = pg.wheel_cut()
    chord = math.sqrt(pg.wheel_r() ** 2 - (pg.wheel_axis_z() - pg.PCB_TOP) ** 2)
    assert x1 - x0 >= S.WHEEL_W + 0.6 and y1 - y0 >= 2 * chord + 0.6


def mouth_direction(b):
    """J_POD の口の向き（面の座標の単位ベクトル）。JST の図: 固定の金具（MP）が口の側、信号の足はその反対。
    ファイルの足跡の座標（裏に返した後）で、信号の足の中心 → 金具の中心 を KiCad の回し方で回す。"""
    j = b["J_POD"]
    sig = [(x, y) for n, x, y in j["pad_at"] if n.isdigit()]
    mp = [(x, y) for n, x, y in j["pad_at"] if n == "MP"]
    dx = sum(x for x, _ in mp) / len(mp) - sum(x for x, _ in sig) / len(sig)
    dy = sum(y for _, y in mp) / len(mp) - sum(y for _, y in sig) / len(sig)
    t = math.radians(j["rot"])
    kx, ky = dx * math.cos(t) + dy * math.sin(t), -dx * math.sin(t) + dy * math.cos(t)
    n = math.hypot(kx, ky)
    return kx / n, -ky / n


def test_the_connector_mouth_faces_away_from_the_thumb(board):
    """口は面の +y（付け根と反対・ケースの線の道 gen_case.cable_route の向き）。裏に返した部品の回し方を間違えると
    口が板の内へ向き、差せない。"""
    assert board["J_POD"]["layer"] == "B.Cu"
    assert mouth_direction(board)[1] == pytest.approx(1.0, abs=1e-6)


def test_the_mouth_check_notices_a_turned_connector(board):
    b = copy.deepcopy(board)
    b["J_POD"]["rot"] = (b["J_POD"]["rot"] + 180) % 360
    assert mouth_direction(b)[1] == pytest.approx(-1.0, abs=1e-6)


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


def test_the_plug_dimensions_are_the_jst_drawing():
    """JST の eSH.pdf: SM07B-SRSS-TB は B 9.0・奥行 4.25・高さ 2.9。SHR-07V-S-B は幅 10.0・長さ 5・厚み 2.8。"""
    assert S.SH_HEADER == (9.0, 4.25, 2.9) and S.SH_PLUG == (10.0, 5.0, 2.8)


def test_the_fixed_connector_table_is_what_the_firmware_reads():
    """この検査が独立に持つ口の並び（CONNECTOR）と、ファームが読む spec.POD_PINS が同じ。片方だけ直すと、
    基板は正しくてもクリックが別の端子で読まれる。"""
    assert {k: v for k, v in CONNECTOR.items() if k not in ("1", "3")} == {str(n): v for n, v in S.POD_PINS.items()}


def test_the_daughterboard_port_reaches_the_firmware_pins():
    """子基板の J_ACC の 2・4〜7 番 → 板の配線 → XIAO のパッド → nRF の端子 が spec.ACC_PORT（ファームが読む表）と同じ。
    左はこの表でホイールとクリックを読むので、ここがずれると押したのと別のクリックが出る。"""
    import test_hhkb_tented_sensor as ts
    db = ts.daughterboard()
    mcu = dict(db["U_MCU"]["pads"])
    for n, net in db["J_ACC"]["pads"]:
        if n.isdigit() and int(n) in S.ACC_PORT:
            net = ts.behind_series(db, net)
            pads = {p for p, pn in mcu.items() if pn == net and p in ts.XIAO_PAD_GPIO}
            assert {ts.XIAO_PAD_GPIO[p] for p in pads} == {S.ACC_PORT[int(n)]}, (n, net, pads)


def test_the_port_trace_notices_a_swap(monkeypatch):
    port = dict(S.ACC_PORT)
    port[6], port[7] = port[7], port[6]
    monkeypatch.setattr(S, "ACC_PORT", port)
    with pytest.raises(AssertionError):
        test_the_daughterboard_port_reaches_the_firmware_pins()
