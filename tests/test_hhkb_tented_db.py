"""hhkb_tented の左右共通の子基板（projects/hhkb_tented/pcb/db.kicad_pcb・同じ板を 2 枚組む）の検査。

突き合わせる外の事実:
  - HHKB の子基板（発注済み・実機で動いている）から抜いた tests/fixtures/hhkb_daughterboard.json
  - Seeed の XIAO nRF52840 Plus の端子表（projects/hhkb_tented/lib/README.md に出典。下の PLUS_PAD に写した）と
    Zephyr の seeed_xiao_plus_connector.dtsi（D 番号 → P 番号）
  - センサー基板 siderakb pmw3610-pcb rev2.1 の J1 の並び（reference/siderakb_pmw3610/）
  - Seeed の Plus の基板の ANT1 の位置（lib/README.md）
**生成器の定数とは比べない**（同じ間違いが両方に入る）。各検査の下に「故意に壊すと落ちる」検査を置く。
"""

import copy
import json
import re
import shutil

import pytest

from conftest import FIXTURES, require
from foundry import paths
from foundry.board_dump import AT, LAYER, REF, _balanced, pads
from foundry.boardhash import _blocks
from foundry.project import load

BOARD = paths.PROJECTS / "hhkb_tented" / "pcb" / "db.kicad_pcb"
SPEC = load("hhkb_tented").spec
HHKB = json.loads((FIXTURES / "hhkb_daughterboard.json").read_text())["parts"]

# Seeed の Plus の SMD 足跡のパッド番号 → 端子名（lib/README.md の表・Seeed の基板のネットで確かめた）
PLUS_PAD = {"1": "D0", "2": "D1", "3": "D2", "4": "D3", "5": "D4", "6": "D5", "7": "D6",
            "8": "D7", "9": "D8", "10": "D9", "11": "D10", "12": "3V3", "13": "GND", "14": "5V",
            "15": "D11", "16": "D12", "17": "D13", "18": "D14", "19": "D15", "20": "D16",
            "21": "D17", "22": "D18", "23": "D19"}
# Zephyr の seeed_xiao_plus_connector.dtsi（D 番号 → gpio）。spec.TRACKBALL は gpio で書いてある
PLUS_GPIO = {"D4": "&gpio0 4", "D11": "&gpio0 15", "D12": "&gpio0 19", "D13": "&gpio1 1",
             "D17": "&gpio1 3", "D18": "&gpio1 5", "D19": "&gpio1 7"}
# 付属品の口 J_ACC のピン → XIAO の端子（**固定**。決定記録 2026-12-14-daughterboard。左右の付属品の基板がこれに合わせる）。
# 2 番は D4 に直結、D12 は R_SDIO（2.2kΩ）を通して。3 番の GND が 2 番（SDIO）と 4 番（SCLK）の間の盾
ACC_PINS = {"1": "3V3", "2": "D4", "3": "GND", "4": "D11", "5": "D13", "6": "D19", "7": "D18"}
ACC_VIA_R = ("2", "D12")
# 4・5・7 番は XIAO の端子から直列の 1kΩ を通して口へ（右のファームを左に焼いたときの短絡よけ・spec.ACC_SERIES_OHM）
ACC_SERIES = {"4": "R_ACC4", "5": "R_ACC5", "7": "R_ACC7"}


def series_r(b, pin, xiao_net, j_net):
    """口の pin 番が XIAO のネットから抵抗 1 本を通って来ているか。違えば理由の文字列。"""
    ref = ACC_SERIES[pin]
    r = b.get(ref)
    if r is None:
        return f"{ref} が無い"
    if sorted(r["pads"].values()) != sorted([xiao_net, j_net]) or xiao_net == j_net:
        return f"{ref} {r['pads']} が XIAO の {xiao_net!r} と口の {pin} 番 {j_net!r} の間に無い"
    return None
# センサー基板の J1（1 VIN・2 SDIO・3 GND・4 SCLK・5 nCS・6 MOTION・7 nRESET。siderakb rev2.1 から 2 と 3 を入れ替えた）
SENSOR_J1 = {"1": "vin", "2": "sdio", "3": "gnd", "4": "sclk", "5": "ncs", "6": "motion", "7": "nreset"}
# Seeed の Plus の基板の ANT1: モジュールの中心から (−9.40, −1.80)、チップ 1.6 × 3.2（lib/README.md）
ANT_CENTER, ANT_HALF = (-9.40, -1.80), (0.8, 1.6)


def parts(text):
    out = {}
    for name, blk in _blocks(text):
        a = AT.search(blk)
        out[REF.search(blk).group(1)] = dict(
            fp=name.split(":")[-1], x=float(a.group(1)), y=float(a.group(2)),
            rot=float(a.group(3) or 0) % 360, layer=LAYER.search(blk).group(1),
            pads={n: net for n, net in pads(blk) if n})
    return out


@pytest.fixture(scope="module")
def board():
    return parts(BOARD.read_text())


def pad_names(p):
    """XIAO の端子名 → ネット（HHKB は端子名がパッド番号、Plus は数字なので PLUS_PAD で引く）。"""
    return {PLUS_PAD.get(n, n): net for n, net in p["pads"].items()}


# ---------------------------------------------------------------------------
# HHKB の子基板と同じであるべきもの（FFC の向き・電源部・XIAO の D0〜D10）
# ---------------------------------------------------------------------------

def check_same_as_hhkb(b):
    bad = []
    j, h = b["J_MAIN"], HHKB["J_MAIN"]
    for k in ("fp", "x", "y", "rot", "layer"):
        if j[k] != h[k] % 360 if k == "rot" else j[k] != h[k]:
            bad.append(f"J_MAIN の {k}: {j[k]} / HHKB {h[k]}")
    for n, net in h["pads"].items():
        want = "" if n == "7" else net          # 7 番（HHKB の SPARE = D4）だけはつながない
        if n != "MP" and j["pads"].get(n, "") != want:
            bad.append(f"J_MAIN {n}: {j['pads'].get(n)} / 期待 {want}")
    for ref in ("D_PWR", "R_HI", "R_LO", "BT1_-", "SW_PWR_1"):
        for k in ("fp", "x", "y", "rot", "layer", "pads"):
            want = HHKB[ref][k] % 360 if k == "rot" else HHKB[ref][k]
            if b[ref][k] != want:
                bad.append(f"{ref} の {k}: {b[ref][k]} / HHKB {want}")
    mine, theirs = pad_names(b["U_MCU"]), HHKB["U_MCU"]["pads"]
    for pin, net in theirs.items():
        if pin in ("D4", "5V"):
            continue
        if mine.get(pin, "") != net:
            bad.append(f"XIAO {pin}: {mine.get(pin)} / HHKB {net}")
    return bad


def test_the_ffc_power_and_xiao_pins_are_the_same_as_the_working_hhkb_board(board):
    """FFC の口の位置・向き・ピンの並び（どの芯がどのピンに来るか）、電源部、XIAO の D0〜D10 が HHKB と同じ。"""
    assert check_same_as_hhkb(board) == []


def test_the_hhkb_comparison_catches_a_swapped_ffc_pin(board):
    b = copy.deepcopy(board)
    b["J_MAIN"]["pads"]["3"], b["J_MAIN"]["pads"]["4"] = b["J_MAIN"]["pads"]["4"], b["J_MAIN"]["pads"]["3"]
    assert any("J_MAIN 3" in s for s in check_same_as_hhkb(b))
    b = copy.deepcopy(board)
    b["J_MAIN"]["rot"] = 0.0
    assert any("rot" in s for s in check_same_as_hhkb(b))


# ---------------------------------------------------------------------------
# 付属品の口: ピン → XIAO の端子が固定の表のとおり（左右どちらの付属品にも同じ）
# ---------------------------------------------------------------------------

def accessory_port(b):
    bad = []
    j = b["J_ACC"]["pads"]
    xiao = pad_names(b["U_MCU"])
    for pin, want in ACC_PINS.items():
        if pin in ACC_SERIES:
            why = j.get(pin, "") and series_r(b, pin, xiao.get(want), j.get(pin))
            if why is None:
                continue
            bad.append(f"J_ACC {pin}: {why or '空'}")
        elif j.get(pin, "") == "" or xiao.get(want) != j.get(pin):
            bad.append(f"J_ACC {pin}: ネット {j.get(pin)!r} / XIAO {want} のネット {xiao.get(want)!r}")
    pin, via = ACC_VIA_R
    r = b["R_SDIO"]["pads"]
    if sorted(r.values()) != sorted([j.get(pin), xiao.get(via)]) or j.get(pin) == xiao.get(via):
        bad.append(f"{via} が R_SDIO {r} を通って J_ACC の {pin} 番へ来ない")
    nets = [n for k, n in j.items() if k in ACC_PINS]
    if len(set(nets)) != len(nets):
        bad.append(f"J_ACC の 2 本が同じネット: {j}")
    return bad


def test_the_accessory_port_is_the_fixed_pin_table(board):
    assert accessory_port(board) == []


def test_the_accessory_check_catches_a_swapped_pin(board):
    b = copy.deepcopy(board)
    p = b["J_ACC"]["pads"]
    p["6"], p["7"] = p["7"], p["6"]
    assert len(accessory_port(b)) == 2
    b = copy.deepcopy(board)
    b["R_SDIO"]["pads"] = {"1": "GND", "2": b["R_SDIO"]["pads"]["2"]}
    assert any("R_SDIO" in s for s in accessory_port(b))
    b = copy.deepcopy(board)                            # 直列の抵抗を飛ばして XIAO から直結
    xiao_d11 = pad_names(b["U_MCU"])["D11"]
    b["J_ACC"]["pads"]["4"] = xiao_d11
    assert any("R_ACC4" in s for s in accessory_port(b))
    b = copy.deepcopy(board)
    del b["R_ACC7"]
    assert any("R_ACC7" in s for s in accessory_port(b))


def test_the_series_resistors_are_on_the_back(board):
    """JLC の Economic は片面だけ組むので、ほかの部品と同じ裏に。"""
    for ref in ACC_SERIES.values():
        assert board[ref]["layer"] == "B.Cu", ref


# ---------------------------------------------------------------------------
# トラックボール（右）: spec の gpio → Plus の端子 → 板のネット → J_ACC のピン → センサー基板の J1
# ---------------------------------------------------------------------------

def trackball_trace(b):
    """{センサーの端子: [(XIAO の端子, 経路)]} を板から読む。"""
    jtb = b["J_ACC"]["pads"]
    by_net = {}
    for n, net in jtb.items():
        if n in SENSOR_J1:
            by_net.setdefault(net, []).append(SENSOR_J1[n])
    xiao = pad_names(b["U_MCU"])
    r = b["R_SDIO"]["pads"]
    # 直列の抵抗の XIAO 側のネット → 口の側のネット（抵抗があることは accessory_port が見る）
    through = {}
    for pin, ref in ACC_SERIES.items():
        if ref in b:
            p = list(b[ref]["pads"].values())
            for a, c in ((p[0], p[1]), (p[1], p[0])):
                if c == jtb.get(pin):
                    through[a] = c
    bad = []
    tb = SPEC.TRACKBALL
    gpio_to_pin = {g: d for d, g in PLUS_GPIO.items()}
    for role, sensor in (("sck", "sclk"), ("ncs", "ncs"), ("motion", "motion"), ("nreset", "nreset"),
                         ("miso", "sdio")):
        pin = gpio_to_pin.get(tb[role])
        net = xiao.get(pin, "")
        net = through.get(net, net)
        if sensor not in by_net.get(net, []):
            bad.append(f"{role}: {tb[role]} = {pin} のネット {net!r} が J_ACC の {sensor} に来ない")
    # MOSI は R_SDIO を通って SDIO へ（直結ではない）
    pin = gpio_to_pin.get(tb["mosi"])
    net = xiao.get(pin, "")
    sdio = next((nt for nt, roles in by_net.items() if "sdio" in roles), None)
    if sorted(r.values()) != sorted([net, sdio]) or net == sdio:
        bad.append(f"mosi: {pin} のネット {net!r} から R_SDIO {r} を通って SDIO {sdio!r} へ来ない")
    if sorted(b["JP_SDIO"]["pads"].values()) != sorted(r.values()):
        bad.append("JP_SDIO が R_SDIO と並列でない")
    if "vin" not in by_net.get("V3V3", []):
        bad.append("J_ACC の VIN が V3V3 でない")
    if "gnd" not in by_net.get("GND", []):
        bad.append("J_ACC の GND が GND でない")
    if b["R_SDIO"]["layer"] != "B.Cu" or b["J_ACC"]["layer"] != "B.Cu":
        bad.append("JLC で組む部品が裏に揃っていない")
    return bad


def test_every_trackball_pin_reaches_the_sensor_connector_as_the_firmware_expects(board):
    assert trackball_trace(board) == []


def test_the_trackball_trace_catches_a_wrong_pin(board):
    b = copy.deepcopy(board)
    p = b["J_ACC"]["pads"]
    p["4"], p["5"] = p["5"], p["4"]                      # SCLK と nCS の入れ替え
    assert len(trackball_trace(b)) == 2
    b = copy.deepcopy(board)
    for n, net in b["U_MCU"]["pads"].items():           # D4 の直結を外す
        if PLUS_PAD.get(n) == "D4":
            b["U_MCU"]["pads"][n] = "TB_MISO"
    assert any(s.startswith("miso") for s in trackball_trace(b))


# ---------------------------------------------------------------------------
# アンテナ: 禁止域がチップ＋2.0mm を覆い、その中に GND 以外の線・ビアが無い
# ---------------------------------------------------------------------------

def zone_rect(text, name):
    i = text.index(f'(name "{name}")')
    j = text.index("(polygon", i)
    pts = [(float(x), float(y)) for x, y in re.findall(r"\(xy ([-\d.]+) ([-\d.]+)\)", _balanced(text, j))]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


def chip_rect(b, clear):
    u = b["U_MCU"]
    assert u["rot"] == 90.0               # 足跡の +x（USB）が板の −y
    (cx, cy), (hx, hy) = ANT_CENTER, ANT_HALF
    x, y = u["x"] + cy, u["y"] - cx
    return x - hy - clear, y - hx - clear, x + hy + clear, y + hx + clear


def copper_in(text, rect):
    x0, y0, x1, y1 = rect
    hits = []
    for m in re.finditer(r'\((segment|via)\s+(?:\(at ([-\d.]+) ([-\d.]+)\)|\(start ([-\d.]+) ([-\d.]+)\)\s*'
                         r'\(end ([-\d.]+) ([-\d.]+)\))[\s\S]*?\(net (?:\d+ )?"?([^")]*)"?\)', text):
        kind = m.group(1)
        net = m.group(8)
        if net == "GND":
            continue
        pts = [(float(m.group(2)), float(m.group(3)))] if kind == "via" else \
            [(float(m.group(4)) + (float(m.group(6)) - float(m.group(4))) * t / 20,
              float(m.group(5)) + (float(m.group(7)) - float(m.group(5))) * t / 20) for t in range(21)]
        if any(x0 <= px <= x1 and y0 <= py <= y1 for px, py in pts):
            hits.append((kind, net))
    return hits


def test_the_antenna_keepout_covers_the_chip_plus_2mm_and_holds_no_signal(board):
    text = BOARD.read_text()
    k = zone_rect(text, "ANTENNA_KEEPOUT")
    c = chip_rect(board, 2.0)
    assert k[0] <= c[0] + 1e-3 and k[1] <= c[1] + 1e-3 and k[2] >= c[2] - 1e-3 and k[3] >= c[3] - 1e-3, (k, c)
    assert copper_in(text, k) == []


def test_the_copper_scan_sees_tracks():
    """対照: 線の多い所（J_MAIN の前）を同じ大きさで数えると 0 でない（0 しか返さない検査器ではない）。"""
    assert copper_in(BOARD.read_text(), (140.0, 104.0, 156.0, 111.0))


# ---------------------------------------------------------------------------
# DRC: 違反 0・未配線 0。記録（db.drc.json）がいまの板と同じ
# ---------------------------------------------------------------------------

KNOWN_WARNINGS = {"silk_edge_clearance", "silk_overlap", "silk_over_copper"}   # 刷れずに欠ける・読みにくいだけ


@pytest.fixture(scope="module")
def drc_record(tmp_path_factory):
    from foundry import drc

    require(paths.KICAD_CLI, "DRC")
    d = tmp_path_factory.mktemp("drc")
    for suf in (".kicad_pcb", ".kicad_pro"):
        shutil.copy(BOARD.with_suffix(suf), d / BOARD.with_suffix(suf).name)
    return drc.run(d / BOARD.name)


def test_the_board_has_no_drc_violation_and_nothing_unrouted(drc_record):
    print("DRC 警告の内訳:", drc_record["warning_kinds"])
    assert drc_record["violations"] == 0, drc_record["details"]
    assert drc_record["unconnected"] == 0
    assert set(drc_record["warning_kinds"]) <= KNOWN_WARNINGS


def test_the_committed_drc_record_is_what_the_drc_says_now(drc_record):
    from foundry import drc

    assert json.loads(drc.report_path(BOARD).read_text()) == drc_record


def test_every_part_has_a_kind_for_ordering(board):
    """発注の道具が読む種類が全部品に決まっている（取付穴を除く）。fullmatch。"""
    kinds = SPEC.FAB_KINDS
    left = [r for r in board if not re.fullmatch(r"H\d+", r)
            and not any(re.fullmatch(p, r) for p in kinds)]
    assert left == []



def test_the_antenna_ring_and_the_stitching_vias_are_on_the_board():
    """アンテナの禁止域の縁と板全体に GND のビアが実際にある。生成器の衝突判定が自分自身を数えて
    0 個になっていたのを、記録（db_route.json）も板も 0 のまま誰も気づかなかった（2026-12-14）。
    記録の縁の点に、板のファイルのビアが本当にあるかを見る。"""
    pcb = paths.PROJECTS / "hhkb_tented" / "pcb"
    vias = {(round(float(x), 2), round(float(y), 2))
            for x, y in re.findall(r"\(via\s*\(at ([\d.]+) ([\d.]+)\)", (pcb / "db.kicad_pcb").read_text())}
    route = json.loads((pcb / "db_route.json").read_text())
    ring = {tuple(p) for p in route["ring_points"]}
    assert len(ring) >= 0.75 * route["gnd_vias"]["ring_spots"], (len(ring), route["gnd_vias"])
    assert ring <= vias, sorted(ring - vias)
    assert len(vias) >= 60, len(vias)
