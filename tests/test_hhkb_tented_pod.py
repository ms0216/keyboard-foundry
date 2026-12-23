"""hhkb_tented の左の角の基板（projects/hhkb_tented/pcb/pod.kicad_pcb）の検査。左クリックとホイールを上の段・
右クリックを左クリックの真下に置いた、左の手前の斜面の板（面の座標: z は斜面の外向きの法線・+x は体の外側・+y は斜面の下。gen_case.pod_location）。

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


def kicad_to_face(x, y):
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
# 位置: 上の段（左クリック・ホイール）はキーの手前の縁と平行、右クリックは左クリックの真下（ケースの柱と窓と同じ pod_geom）
# ---------------------------------------------------------------------------

def row_problems(deg):
    """並びが体の x（キーの段）と平行・口が斜面の下（机に近い方）・左クリックがホイールより内側で同じ段・
    右クリックが左クリックの真下・面の外向きが上と手前（利用者が 2026-12-24 に選んだ並び）。"""
    from build123d import Pos

    loc = gc.pod_location(deg)

    def at(*p):
        return tuple((loc * Pos(*p)).position)
    o, x, y, z = (at(*p) for p in ((0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1)))
    d = [[b - a for a, b in zip(o, v)] for v in (x, y, z)]
    bad = []
    if abs(abs(d[0][0]) - 1) > 1e-9:
        bad.append(f"並びがキーの段と平行でない {d[0]}")
    if not (d[1][2] < 0 and d[1][1] < 0):
        bad.append(f"口が斜面の下を向かない {d[1]}")
    if not (d[2][1] < 0 and d[2][2] > 0):
        bad.append(f"面が手前の上を向かない {d[2]}")
    left, wheel, right = (at(*pg.place(n)[:2], 0) for n in ("left_click", "wheel", "right_click"))
    if not (left[0] > wheel[0] and abs(left[2] - wheel[2]) < 1e-9):
        bad.append("左クリックがホイールの内側の同じ段でない")
    if not (abs(left[0] - right[0]) < 1e-9 and right[2] < left[2]):
        bad.append("右クリックが左クリックの真下でない")
    return bad


def placement_problems(b):
    """3 つの中心がケースの見込み（pod_geom.place）と同じ・回していない・外形の中に全部の部品。"""
    bad = []
    for ref, name in (("SW_CLICK_L", "left_click"), ("ENC1", "wheel"), ("SW_CLICK_R", "right_click")):
        x, y = kicad_to_face(b[ref]["x"], b[ref]["y"])
        px, py, pr = pg.place(name)
        if math.hypot(x - px, y - py) > 1e-3:
            bad.append(f"{ref} の位置 ({x:.3f}, {y:.3f}) / ケース ({px:.3f}, {py:.3f})")
        if abs((b[ref]["rot"] - pr + 180) % 360 - 180) > 1e-3:
            bad.append(f"{ref} の向き {b[ref]['rot']}")
    poly = pg.outline()
    for ref, p in b.items():
        if not pg.inside(poly, *kicad_to_face(p["x"], p["y"])):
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


def test_the_row_runs_along_the_keys_at_every_tilt():
    assert {deg: row_problems(deg) for deg in S.SHELL_DEGS if row_problems(deg)} == {}


def test_the_row_check_notices_a_swapped_wheel_and_click(monkeypatch):
    at = S.POD_AT
    monkeypatch.setattr(S, "POD_AT", {**at, "wheel": at["right_click"], "right_click": at["wheel"]})
    assert len(row_problems(28.0)) == 2


def test_the_row_check_notices_a_turned_pod(monkeypatch):
    from build123d import Rot

    loc = gc.pod_location
    monkeypatch.setattr(gc, "pod_location", lambda deg: loc(deg) * Rot(0, 0, 180))
    assert len(row_problems(28.0)) == 3          # 口の向きと、2 つの並び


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


def test_the_connector_mouth_faces_down_the_slope(board):
    """口は面の +y（斜面の下・ケースの線の道 gen_case.cable_route の向き）。裏に返した部品の回し方を間違えると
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


# ---------------------------------------------------------------------------
# 親指から届く（3D・open-gaps #43・決定記録 2026-12-23-thumb-front）
# ---------------------------------------------------------------------------
CMC_HS = (15.0, 25.0, 35.0)   # 付け根の高さ THUMB_CMC_H は外の事実が無い（[暫定]）ので、この幅の手で全部見る
NEAR_MIN = 75.0               # 付け根から押す所までの下限。楽に押せる帯（THUMB_BAND・文献）は 87 からで、ホイールは帯より
                              # 近い（親指を曲げて押す）。体を小さく・形を素直に保つための釣り合いで許した量（open-gaps #63）
TIP_MAX = 62.0                # 休めた先から、いちばん遠い部品まで（右クリック 60.2。角の面の右クリック 81・ホイール 66 を通さない）


def pod_tops(deg):
    """3 つの部品（左クリック・ホイール・右クリック）の押す所: 面の座標の中心の、キーキャップの上面の高さ（体の座標）。"""
    from build123d import Pos

    return {n: tuple((gc.pod_location(deg) * Pos(*pg.place(n)[:2], S.KEYCAP_Z[1])).position) for n in S.POD_AT}


def reach_problems(tops):
    """手を動かさずに届く（休めた親指の長さより近い）・曲げすぎない・休めた親指と THUMB_CLEAR 離れる・左クリックが最も近い。"""
    import numpy as np

    bad = []
    cx, cy = hand.cmc("left")
    tx, ty = hand.arc("left", 0.0)
    cmc = np.array((cx, cy, S.KEYCAP_Z[1] + S.THUMB_CMC_H))
    tip = np.array((tx, ty, S.KEYCAP_Z[1]))
    a, b = cmc, tip + np.array((0.0, 0.0, S.THUMB_SKIN))
    dist = {}
    for n, p in tops.items():
        p = np.array(p)
        d, dist[n] = float(np.linalg.norm(p - cmc)), float(np.linalg.norm(p - tip))
        if d < NEAR_MIN:
            bad.append(f"{n}: 付け根に近すぎる {d:.1f}")
        if d > hand.reach():
            bad.append(f"{n}: 届かない {d:.1f} > {hand.reach():.1f}")
        if dist[n] > TIP_MAX:
            bad.append(f"{n}: 休めた先から遠い {dist[n]:.1f}")
        t = np.clip(np.dot(p - a, b - a) / np.dot(b - a, b - a), 0.0, 1.0)
        gap = float(np.linalg.norm(p - (a + t * (b - a)))) - S.THUMB_SKIN
        if gap < S.THUMB_CLEAR:
            bad.append(f"{n}: 休めた親指との隙 {gap:.1f}")
    if min(dist, key=dist.get) != "left_click":
        bad.append(f"いちばん近いのが {min(dist, key=dist.get)}（{dist}）")
    return bad


@pytest.mark.parametrize("cmc_h", CMC_HS)
@pytest.mark.parametrize("deg", S.SHELL_DEGS)
def test_the_thumb_reaches_the_clicks_and_the_wheel_from_home(deg, cmc_h, monkeypatch):
    """ホームに指を置いたまま 3 つとも届き、打鍵中の親指に触れない（決定記録 2026-12-23-thumb-front・open-gaps #43）。
    部品は spec の手で置いた所に固定し、手だけを替える。"""
    tops = pod_tops(deg)
    monkeypatch.setattr(S, "THUMB_CMC_H", cmc_h)
    assert reach_problems(tops) == []


@pytest.mark.parametrize("at, word", [((-40.0, 15.5), "遠い"), ((40.0, 15.5), "届かない"), ((-13.5, 45.0), "遠い")])
def test_the_reach_check_notices_a_pod_in_a_wrong_place(monkeypatch, at, word):
    # 故意に壊す: 外側へ寄せすぎ・内側へ離しすぎ・斜面の下へ寄せすぎ
    monkeypatch.setattr(S, "FRONT_AT", {**S.FRONT_AT, "left": at})
    assert any(word in b for b in reach_problems(pod_tops(28.0))), reach_problems(pod_tops(28.0))


def test_the_reach_check_notices_a_part_too_close_to_the_thumb_base():
    cx, cy = hand.cmc("left")
    assert any("近すぎる" in b for b in reach_problems({**pod_tops(28.0), "wheel": (cx, cy + 60.0, 0.0)}))


def test_the_reach_check_notices_a_part_under_the_resting_thumb():
    tops = pod_tops(28.0)
    tx, ty = hand.arc("left", 0.0)
    assert any("隙" in b for b in reach_problems({**tops, "left_click": (tx, ty - 5.0, S.KEYCAP_Z[1])}))
