"""hhkb_tented のトラックボールのセンサー基板（projects/hhkb_tented/pcb/tb_sensor.kicad_pcb）の検査。

突き合わせる外の事実（**生成器の定数とは比べない**）:
  - siderakb pmw3610-pcb v2.1.0 の .kicad_pcb（projects/hhkb_tented/reference/siderakb_pmw3610/・上流と同じバイト列）。
    結線・センサーの位置・穴の位置はこれと同じであるべき（VDDIO を VIN へ直結した点と、消した部品だけ違う）
  - 右の子基板（projects/hhkb_tented/pcb/db*.kicad_pcb）の J_TB。1 番どうしをまっすぐつなぐ SH のケーブルで
    つながるので、ピンの役目が 1 番から 7 番まで同じであるべき
  - PMW3610DM-SUDU のデータシート Figure 5（光学中心は 1 番の足から列に沿って 3.18・列から 5.35）
  - JST SH のカタログ（eSH.pdf）の SM07B-SRSS-TB の高さ 2.95
各検査の下に「故意に壊すと落ちる」ことを確かめる検査を置く。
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
from foundry.project import load

PROJ = paths.PROJECTS / "hhkb_tented"
BOARD = PROJ / "pcb" / "tb_sensor.kicad_pcb"
SIDERAKB = PROJ / "reference" / "siderakb_pmw3610" / "pmw3610_pcb.kicad_pcb"
SPEC = load("hhkb_tented").spec

sys.path.insert(0, str(ROOT / "projects" / "hhkb_tented" / "tools"))
import gen_trackball as tb  # noqa: E402

# 消した部品（FPC の口 J2・その nRESET のジャンパ JP2・電圧のジャンパ JP1・未実装の C10）
REMOVED = {"J2", "JP2", "JP1", "C10"}
# PMW3610 の足の名前（siderakb の回路図のネット名 = データシートの端子名）→ 役目。VDDIO は VIN へ直結した
U1_ROLE = {"2": "sdio", "3": "sclk", "5": "ncs", "6": "vin", "7": "nreset", "8": "motion", "11": "gnd"}
# 右の子基板の J_TB のネット → 役目（そのネットが XIAO のどの端子へ行くかは test_hhkb_tented_db が見る）
# XIAO nRF52840 Plus の SMD の足跡のパッド番号 → nRF の端子（Seeed の Plus v1.1 の基板。gen_db.XIAO_NETS の注記と同じ:
# 5 = D4・15 = D11・16 = D12・17 = D13・22 = D18・23 = D19。D → P は右の overlay の冒頭の出典）
XIAO_PAD_GPIO = {"5": "&gpio0 4", "15": "&gpio0 15", "16": "&gpio0 19", "17": "&gpio1 1", "22": "&gpio1 5",
                 "23": "&gpio1 7"}
# ファームの役目（spec.TRACKBALL の鍵）→ センサーの足の役目
FW_ROLE = {"miso": "sdio", "sck": "sclk", "ncs": "ncs", "motion": "motion", "nreset": "nreset"}
DS_OPT_ALONG, DS_OPT_ACROSS = 3.18, 5.35      # PMW3610 データシート Figure 5
JST_SH_H = 2.95                               # JST eSH.pdf: SM□B-SRSS-TB の高さ


def parts(text):
    out = {}
    for name, blk in _blocks(text):
        a = AT.search(blk)
        drills = re.findall(r"\(drill ([\d.]+)", blk)
        out[REF.search(blk).group(1)] = dict(
            fp=name.split(":")[-1], x=float(a.group(1)), y=float(a.group(2)),
            rot=float(a.group(3) or 0) % 360, layer=LAYER.search(blk).group(1),
            pads=[(n, net) for n, net in pads(blk)], drill=[float(d) for d in drills],
            excluded="exclude_from_bom" in blk, lcsc=(re.search(r'\(property "LCSC" "([^"]*)"', blk) or [0, ""])[1],
            text=blk)
    return out


@pytest.fixture(scope="module")
def ours():
    return parts(BOARD.read_text())


@pytest.fixture(scope="module")
def theirs():
    return parts(SIDERAKB.read_text())


def daughterboard():
    """子基板（左右共通・pcb/db*.kicad_pcb から付属品の口 J_ACC を持つ板を探す）。"""
    found = [f for f in sorted((PROJ / "pcb").glob("db*.kicad_pcb")) if '"J_ACC"' in f.read_text()]
    assert len(found) == 1, found
    return parts(found[0].read_text())


# ---------------------------------------------------------------------------
# 1. J1 のピンの役目が、右の子基板の J_TB と 1 番から 7 番まで同じ
# ---------------------------------------------------------------------------
def j1_roles(b):
    """J1 のピン番号 → 役目（そのピンのネットにつながる U1 の足の名前で決める）。"""
    u1 = dict(b["U1"]["pads"])
    by_net = {}
    for pin, role in U1_ROLE.items():
        by_net.setdefault(u1.get(pin, ""), set()).add(role)
    return {n: "/".join(sorted(by_net.get(net, {"?"}))) for n, net in b["J1"]["pads"] if n.isdigit()}


def behind_series(db, net):
    """口のネット → XIAO の側のネット。4・5・7 番は直列の 1kΩ（R_ACC4・R_ACC5・R_ACC7・spec.ACC_SERIES_OHM）を 1 本通る。"""
    for ref, p in db.items():
        nets = [pn for _, pn in p["pads"]]
        if re.fullmatch(r"R_ACC\d", ref) and net in nets:
            return next(x for x in nets if x != net)
    return net


def db_roles(db):
    """子基板の J_ACC のピン → 役目。**板の配線 → XIAO のパッド → nRF の端子 → ファームの設定**とたどって決める
    （名前ではなく、ファームがその端子を何として使うかで）。"""
    gpio_role = {SPEC.TRACKBALL[k]: r for k, r in FW_ROLE.items()}
    mcu = dict(db["U_MCU"]["pads"])
    out = {}
    for n, net in db["J_ACC"]["pads"]:
        if not n.isdigit():
            continue
        if net in ("V3V3", "GND"):
            out[n] = {"V3V3": "vin", "GND": "gnd"}[net]
            continue
        net = behind_series(db, net)
        roles = {gpio_role.get(XIAO_PAD_GPIO.get(pad), "?") for pad, pnet in mcu.items() if pnet == net}
        out[n] = "/".join(sorted(roles)) if roles else "?"
    return out


def test_the_connector_pins_are_the_daughterboards_one_to_one(ours):
    mine, theirs_ = j1_roles(ours), db_roles(daughterboard())
    assert sorted(mine) == [str(i) for i in range(1, 8)]
    assert mine == theirs_, (mine, theirs_)
    assert mine == {"1": "vin", "2": "sdio", "3": "gnd", "4": "sclk", "5": "ncs", "6": "motion", "7": "nreset"}


def test_the_pin_check_notices_a_swap(ours):
    b = copy.deepcopy(ours)
    p = dict(b["J1"]["pads"])
    p["4"], p["5"] = p["5"], p["4"]
    b["J1"]["pads"] = list(p.items())
    assert j1_roles(b) != db_roles(daughterboard())


def test_the_connector_is_the_ordered_part_and_its_mouth_faces_the_wire_slot(ours):
    """J1 は SM07B-SRSS-TB（LCSC C160406）で表 F。口（足跡の +y）は −x の縁 = カップの座標の +y（線の溝の側）。"""
    j = ours["J1"]
    assert j["fp"] == "JST_SH_SM07B-SRSS-TB_1x07-1MP_P1.00mm_Horizontal" and j["layer"] == "F.Cu"
    assert j["lcsc"] == "C160406"
    t = math.radians(j["rot"])
    mouth = (math.sin(t), math.cos(t))             # 足跡の (0, 1) → 基板（KiCad: x' = x cos + y sin, y' = −x sin + y cos）
    assert mouth[0] == pytest.approx(-1.0)
    p, b = tb.P(), tb.read_board()
    o = tb.board_to_cup(p, b, (b.optical[0] + mouth[0], b.optical[1] + mouth[1]))
    assert o[1] == pytest.approx(1.0) and abs(o[0]) < 1e-9, o
    assert JST_SH_H < SPEC.TB_UNDER_ROOM


def test_the_mouth_check_notices_a_turned_connector(ours):
    t = math.radians((ours["J1"]["rot"] + 180) % 360)
    assert math.sin(t) != pytest.approx(-1.0)


# ---------------------------------------------------------------------------
# 2. 結線が siderakb v2.1 と同じ（VDDIO を VIN へ寄せ、消した部品を除く）
# ---------------------------------------------------------------------------
# J1 の 2 番と 3 番は siderakb と入れ替えた（GND を SDIO と SCLK の間に・2026-12-17）。siderakb の 2 番 → この板の 3 番
J1_SWAP = {"2": "3", "3": "2"}


def netlist(b, merge_vddio=False, j1_swap=None):
    """{ネット名: {(参照名, 足)}}。消した部品・固定の金具 MP・1 つしか残らないネットは除く。j1_swap で J1 の足の番号を読み替える。"""
    nets = {}
    for ref, p in b.items():
        if ref in REMOVED:
            continue
        for n, net in p["pads"]:
            if not net or net.startswith("unconnected-") or n == "MP":
                continue
            if ref == "J1" and j1_swap:
                n = j1_swap.get(n, n)
            if merge_vddio and net == "VDDIO":
                net = "VIN"
            nets.setdefault(net, set()).add((ref, n))
    return {k: frozenset(v) for k, v in nets.items() if len(v) > 1}


def same_connections(a, b):
    """ネットの名前は比べず、どの足どうしがつながっているかの分け方を比べる。違いを返す。"""
    sa, sb = set(a.values()), set(b.values())
    return sorted(map(sorted, sa - sb)), sorted(map(sorted, sb - sa))


def test_every_pin_is_wired_as_in_siderakb(ours, theirs):
    only_ours, only_theirs = same_connections(netlist(ours), netlist(theirs, merge_vddio=True, j1_swap=J1_SWAP))
    assert only_ours == [] and only_theirs == [], (only_ours, only_theirs)
    # 入れ替えは J1 の 2・3 番だけ（読み替えないと違いはちょうどその 2 本）
    a, b = same_connections(netlist(ours), netlist(theirs, merge_vddio=True))
    assert {p for net in a + b for p in net if p[0] == "J1"} == {("J1", "2"), ("J1", "3")}
    # 母数: U1 の 16 本のうち NC の 4 番以外の 15 本がどこかのネットに入っている
    covered = {pin for net in netlist(ours).values() for ref, pin in net if ref == "U1"}
    assert covered == {str(i) for i in range(1, 17)} - {"4"}


def test_the_wiring_check_notices_a_swapped_cap_and_an_unmerged_vddio(ours, theirs):
    b = copy.deepcopy(ours)
    b["C4"]["pads"] = [(n, {"CP": "CN", "CN": "CP"}.get(net, net)) for n, net in b["C4"]["pads"]]
    b["C5"]["pads"] = [(n, "VCP" if net == "+VCSEL" else net) for n, net in b["C5"]["pads"]]
    assert same_connections(netlist(b), netlist(theirs, merge_vddio=True, j1_swap=J1_SWAP)) != ([], [])
    assert same_connections(netlist(ours), netlist(theirs, merge_vddio=False, j1_swap=J1_SWAP)) != ([], [])


def vddio_is_vin(b):
    u1, j1, u2 = dict(b["U1"]["pads"]), dict(b["J1"]["pads"]), dict(b["U2"]["pads"])
    return u1["6"] != "" and u1["6"] == j1["1"] == u2["1"] == u2["3"]


def test_vddio_is_tied_to_vin_in_copper_and_there_is_no_jumper(ours):
    """VDDIO（U1 の 6 番）は J1 の VIN・LDO の入力と同じネット。電圧を選ぶジャンパは板に無い。"""
    assert vddio_is_vin(ours)
    assert not [r for r in ours if re.fullmatch(r"JP\d*", r)]
    assert dict(ours["U2"]["pads"])["5"] == dict(ours["U1"]["pads"])["14"]      # VDD（14 番）は LDO の出力


def test_the_vddio_check_notices_a_separate_vddio(ours):
    b = copy.deepcopy(ours)
    b["U1"]["pads"] = [(n, "VDDIO" if n == "6" else net) for n, net in b["U1"]["pads"]]
    assert not vddio_is_vin(b)


def test_the_parts_values_and_lcsc_numbers_are_siderakbs(ours, theirs):
    """JLC に組ませる部品の LCSC の番号が siderakb の BOM（JLCPCB Part #）と同じ。J1 だけ別の品。"""
    for ref, p in ours.items():
        if ref in ("U1", "J1") or re.fullmatch(r"(H|TP)\d", ref):
            continue
        want = re.search(r'\(property "JLCPCB Part #" "([^"]*)"', theirs[ref]["text"]).group(1)
        assert p["lcsc"] == want, (ref, p["lcsc"], want)


# ---------------------------------------------------------------------------
# 3. センサーの位置・光学中心・穴
# ---------------------------------------------------------------------------
def optical(b):
    u1 = {n: (float(x), float(y)) for n, x, y in _pad_xy(b["U1"])}
    p1, p8 = u1["1"], u1["8"]
    along = ((p8[0] - p1[0]) / math.dist(p1, p8), (p8[1] - p1[1]) / math.dist(p1, p8))
    o9 = u1["9"]
    # 1 番から 9〜16 番の列へ向かう向き（列に直交）
    v = (o9[0] - p1[0], o9[1] - p1[1])
    d = v[0] * along[0] + v[1] * along[1]
    across = (v[0] - d * along[0], v[1] - d * along[1])
    n = math.hypot(*across)
    return (p1[0] + DS_OPT_ALONG * along[0] + DS_OPT_ACROSS * across[0] / n,
            p1[1] + DS_OPT_ALONG * along[1] + DS_OPT_ACROSS * across[1] / n)


def _pad_xy(p):
    """足の番号と基板の座標（足跡の at と角度から）。"""
    t = math.radians(p["rot"])
    for m in re.finditer(r'\(pad "(\d+)" thru_hole \w+\s*\(at ([-\d.]+) ([-\d.]+)', p["text"]):
        lx, ly = float(m.group(2)), float(m.group(3))
        yield m.group(1), p["x"] + lx * math.cos(t) + ly * math.sin(t), p["y"] - lx * math.sin(t) + ly * math.cos(t)


def test_the_optical_centre_is_siderakbs_and_is_the_cups_axis(ours, theirs):
    mine, ref = optical(ours), optical(theirs)
    assert mine == pytest.approx(ref, abs=0.01) and mine == pytest.approx((150.0, 100.0), abs=0.05)
    b = tb.read_board()
    assert b.optical == pytest.approx(mine, abs=0.05)                  # カップの生成器はこの板から読む
    assert tb.board_to_cup(tb.P(), b, mine) == pytest.approx((0.0, 0.0), abs=0.05)
    assert (ours["U1"]["x"], ours["U1"]["y"], ours["U1"]["rot"]) == (theirs["U1"]["x"], theirs["U1"]["y"],
                                                                      theirs["U1"]["rot"])


def test_the_optical_check_notices_a_moved_sensor(ours):
    b = copy.deepcopy(ours)
    b["U1"]["x"] += 0.5
    assert optical(b) != pytest.approx((150.0, 100.0), abs=0.05)


def holes(b):
    return sorted((p["x"], p["y"], p["drill"][0]) for r, p in b.items() if re.fullmatch(r"H\d", r))


def check_holes(b, ref):
    bad = []
    if [h[:2] for h in holes(b)] != [h[:2] for h in holes(ref)]:
        bad.append(f"穴の位置 {holes(b)} / siderakb {holes(ref)}")
    for x, y, d in holes(b):
        if not 2.0 < d <= SPEC.M2_CLEAR_D:          # M2 が通り、ずれは 0.4 以下
            bad.append(f"穴 ({x}, {y}) の径 {d}")
    return bad


def test_four_m2_holes_where_siderakbs_m3_holes_were(ours, theirs):
    assert len(holes(ours)) == 4
    assert check_holes(ours, theirs) == []
    assert tb.read_board().holes and all(d == pytest.approx(2.2) for *_xy, d in tb.read_board().holes)


def test_the_hole_check_notices_m3_holes(ours, theirs):
    assert check_holes(theirs, theirs) != []          # siderakb の φ3.2 は落ちる


def test_jlc_assembles_one_side_and_the_sensor_is_hand_soldered(ours):
    """JLC に組ませる部品は全部表 F。センサー（在庫 0 の DIP）と測る所は BOM・CPL から外れている。"""
    kinds = SPEC.FAB_KINDS
    for ref, p in ours.items():
        if re.fullmatch(r"H\d", ref):
            continue
        assert any(re.fullmatch(k, ref) for k in kinds), ref
        if ref == "U1" or re.fullmatch(r"TP\d", ref):
            assert p["excluded"], ref
        else:
            assert not p["excluded"] and p["lcsc"] and p["layer"] == "F.Cu", ref


def test_the_licence_notice_is_on_the_board():
    assert "CERN-OHL-P-2.0" in BOARD.read_text() and "siderakb" in BOARD.read_text()


# ---------------------------------------------------------------------------
# 4. DRC: 違反 0・未配線 0。記録（tb_sensor.drc.json）がいまの板と同じ
# ---------------------------------------------------------------------------
KNOWN_WARNINGS = {"silk_edge_clearance", "silk_overlap", "silk_over_copper"}   # 刷れずに欠ける・読みにくいだけ


def _drc(tmp_path_factory, text=None):
    from foundry import drc

    require(paths.KICAD_CLI, "DRC")
    d = tmp_path_factory.mktemp("drc")
    shutil.copy(BOARD.with_suffix(".kicad_pro"), d / BOARD.with_suffix(".kicad_pro").name)
    (d / BOARD.name).write_text(text if text is not None else BOARD.read_text())
    return drc.run(d / BOARD.name)


@pytest.fixture(scope="module")
def drc_record(tmp_path_factory):
    return _drc(tmp_path_factory)


def test_the_board_has_no_drc_violation_and_nothing_unrouted(drc_record):
    print("DRC 警告の内訳:", drc_record["warning_kinds"])
    assert drc_record["violations"] == 0, drc_record["details"]
    assert drc_record["unconnected"] == 0
    assert set(drc_record["warning_kinds"]) <= KNOWN_WARNINGS


def test_the_committed_drc_record_is_what_the_drc_says_now(drc_record):
    from foundry import drc

    assert json.loads(drc.report_path(BOARD).read_text()) == drc_record


@pytest.mark.slow
def test_the_drc_notices_a_connector_pushed_onto_the_sensor(tmp_path_factory, ours):
    j = ours["J1"]
    text = BOARD.read_text().replace(f"(at {j['x']:g} {j['y']:g} {j['rot'] - 360 if j['rot'] > 180 else j['rot']:g})",
                                     f"(at 143.5 {j['y']:g} {j['rot'] - 360 if j['rot'] > 180 else j['rot']:g})", 1)
    assert text != BOARD.read_text()
    r = _drc(tmp_path_factory, text)
    assert r["violations"] > 0


def test_the_pin_trace_notices_a_firmware_swap(ours, monkeypatch):
    """ファームの SCK と NCS を入れ替えると、板 → XIAO → ファームのたどりで食い違いが出る。"""
    tb = dict(SPEC.TRACKBALL)
    tb["sck"], tb["ncs"] = tb["ncs"], tb["sck"]
    monkeypatch.setattr(SPEC, "TRACKBALL", tb)
    assert j1_roles(ours) != db_roles(daughterboard())


# ---------------------------------------------------------------------------
# GND のベタへの繋ぎ方（未発注の 3 枚・2026-12-17 の基板の見直し）
# ---------------------------------------------------------------------------

UNORDERED = ("tb_sensor", "db", "pod")
# 手ではんだ付けする GND の足（見直しで名指しした物）。規則の式が変わってもこれは必ずサーマル
HAND_GND = {"tb_sensor": {("U1", "11")}, "db": {("U_MCU", "13"), ("BT1_-", "1")},
            "pod": {("ENC1", "C"), ("ENC1", "MP"), ("SW_MID", "2")}}


def gnd_pads(text):
    """{(参照名, パッド番号): サーマルか} を GND のパッドについて。パッドの塊の (zone_connect 1) を読む。"""
    out = {}
    for _, blk in _blocks(text):
        ref = REF.search(blk).group(1)
        for p in re.split(r"\n\s*\(pad ", blk)[1:]:
            if re.search(r'\(net (?:\d+ )?"GND"\)', p):
                n = re.match(r'"([^"]*)"', p).group(1)
                out[(ref, n)] = out.get((ref, n), False) or "(zone_connect 1)" in p
    return out


def thermal_wanted(text):
    """手ではんだの部品（spec.NOT_ASSEMBLED の種類）の GND と、JLC が付ける 2 端子の R・C の GND の側。"""
    want = set()
    for _, blk in _blocks(text):
        ref = REF.search(blk).group(1)
        kind = next((k for pat, k in SPEC.FAB_KINDS.items() if re.fullmatch(pat, ref)), None)
        two = re.fullmatch(r"[RC]\w*", ref) and len(re.findall(r"\n\s*\(pad ", blk)) == 2
        if kind and (kind in SPEC.NOT_ASSEMBLED or two):
            want |= {(ref, n) for n, net in pads(blk) if net == "GND"}
    return want


def check_thermal(name, text):
    got = gnd_pads(text)
    want = thermal_wanted(text)
    bad = [k for k, th in got.items() if th != (k in want)]
    missing = HAND_GND[name] - {k for k, th in got.items() if th}
    return bad, missing


@pytest.mark.parametrize("name", UNORDERED)
def test_hand_soldered_and_two_pin_gnd_pads_are_thermal_and_the_rest_solid(name):
    """手ではんだの GND はスポークで（両面のベタに熱が逃げてこてで温まらない。センサーは 260°C・7 秒まで）、
    JLC の 2 端子の部品の GND もスポークで（片側だけ直結だと立ち上がる）。ほかは直結（GND の戻りを細くしない）。"""
    text = (PROJ / "pcb" / f"{name}.kicad_pcb").read_text()
    bad, missing = check_thermal(name, text)
    assert not bad and not missing, (bad, missing)


def test_the_thermal_check_notices_a_solid_hand_pad():
    text = (PROJ / "pcb" / "tb_sensor.kicad_pcb").read_text()
    blk = next(b for _, b in _blocks(text) if REF.search(b).group(1) == "U1")
    assert "(zone_connect 1)" in blk
    broken = text.replace(blk, blk.replace("(zone_connect 1)", ""))
    assert check_thermal("tb_sensor", broken) != ([], set())


PUMP = {"CP", "CN", "VCP", "+VCSEL", "-VCSEL"}


def thin_pump_traces(text):
    """CP・CN・VCP・±VCSEL の線のうち 0.508 より細いもの。5 本とも線があることも見る。"""
    segs = re.findall(r'\(segment\s*\(start [\d. -]+\)\s*\(end [\d. -]+\)\s*\(width ([\d.]+)\)\s*\(layer "[^"]+"\)\s*'
                      r'\(net "([^"]+)"\)', text)
    assert len(segs) > 20
    pump = [(float(w), n) for w, n in segs if n in PUMP]
    assert {n for _, n in pump} == PUMP
    return [(w, n) for w, n in pump if w < 0.508]


def test_the_charge_pump_and_laser_traces_are_wide():
    """データシートの図 6: CP・CN・VCP は 20mil（0.508mm）より太く。±VCSEL も同じ（siderakb は 0.5）。"""
    assert thin_pump_traces(BOARD.read_text()) == []


def test_the_width_check_notices_a_thin_pump_trace():
    text = BOARD.read_text()
    m = re.search(r'\(width ([\d.]+)\)(\s*\(layer "[^"]+"\)\s*\(net "CP"\))', text)
    broken = text[:m.start()] + "(width 0.25)" + m.group(2) + text[m.end():]
    assert thin_pump_traces(broken)


def vias_on_smd_pads(text, gap=0.0):
    """面実装のパッド（回した長方形）に、ビアの円が gap より近い組 [(参照名, パッド, ビアの位置)]。パッドに載ったビアは
    スポークを飛ばして裏のベタへ直結し、穴にはんだが吸われる（2026-12-17 の独立の見直しで C6・C8・C9 に見つかった）。"""
    vias = [(float(x), float(y), float(d)) for x, y, d in
            re.findall(r'\(via\s*\(at ([-\d.]+) ([-\d.]+)\)\s*\(size ([\d.]+)\)', text)]
    out = []
    for _, blk in _blocks(text):
        ref = REF.search(blk).group(1)
        a = AT.search(blk)
        fx, fy, fr = float(a.group(1)), float(a.group(2)), math.radians(float(a.group(3) or 0))
        for p in re.split(r"\n\s*\(pad ", blk)[1:]:
            m = re.match(r'"([^"]*)" smd \w+\s*\(at ([-\d.]+) ([-\d.]+)(?: ([-\d.]+))?\)\s*\(size ([\d.]+) ([\d.]+)\)', p)
            if not m:
                continue
            px, py = float(m.group(2)), float(m.group(3))
            pr = math.radians(float(m.group(4) or 0))
            cx = fx + px * math.cos(fr) + py * math.sin(fr)
            cy = fy - px * math.sin(fr) + py * math.cos(fr)
            hw, hh = float(m.group(5)) / 2, float(m.group(6)) / 2
            for vx, vy, d in vias:
                dx, dy = vx - cx, vy - cy
                u = dx * math.cos(pr) - dy * math.sin(pr)
                v = dx * math.sin(pr) + dy * math.cos(pr)
                ex, ey = max(abs(u) - hw, 0), max(abs(v) - hh, 0)
                if math.hypot(ex, ey) < d / 2 + gap:
                    out.append((ref, m.group(1), (vx, vy)))
    return out


@pytest.mark.parametrize("name", UNORDERED)
def test_no_via_sits_on_a_surface_pad(name):
    assert vias_on_smd_pads((PROJ / "pcb" / f"{name}.kicad_pcb").read_text()) == []


def test_the_via_check_notices_a_via_on_a_pad():
    text = BOARD.read_text()
    blk = next(b for _, b in _blocks(text) if REF.search(b).group(1) == "C9")
    a = AT.search(blk)
    assert float(a.group(3) or 0) == 0                  # 横向き: GND の 2 番は +x へ 0.775
    via = f'\t(via\n\t\t(at {float(a.group(1)) + 0.775:g} {a.group(2)})\n\t\t(size 0.6)\n'
    i = text.index("\t(via\n")
    assert vias_on_smd_pads(text[:i] + via + text[i:])
