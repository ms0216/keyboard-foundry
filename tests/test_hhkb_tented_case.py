"""hhkb_tented のケース（projects/hhkb_tented/tools/gen_case.py・1 つの塊の体）。

生成した立体そのものを、外の事実と突き合わせる:
- 本体基板の FFC の口の位置: HHKB の発注した板を KiCad で読んだ写し（tests/fixtures/hhkb_jdb.json）
- 子基板の外形・穴・口・アンテナの禁止域: 発注する板のファイル（pcb/db.kicad_pcb）
- 電池の箱: Keystone のカタログの図（spec.BATT_BOX）
傾きは刷って試す組（SHELL_DEGS）の全部で見る。各検査の下に、値を壊すと落ちる検査を置く（CLAUDE.md 検証の作法 2）。
"""

import json
import math
import re
import sys

import numpy as np
import pytest
import trimesh
from build123d import Box, Cylinder, Location, Plane, Pos, Rot, export_stl

from conftest import ROOT

sys.path.insert(0, str(ROOT / "projects" / "hhkb_tented" / "tools"))
import gen_case as g  # noqa: E402
import render_case as r  # noqa: E402

S = g.S
HALVES = tuple(S.PIECES)
DEGS = tuple(S.SHELL_DEGS)
JDB = json.loads((ROOT / "tests" / "fixtures" / "hhkb_jdb.json").read_text())["boards"]
TOUCH = 0.05        # 体積 mm³ 以下を「当たっていない」とみなす（面の接しの数値の揺れ）

# 仮部品どうしでも当たってはいけない組（基板と裏の部品・トレイと載る物のように接して当然の組は入れない）
MOCK_PAIRS = (*({"db_under", k} for k in ("tray", "pwr_sw", "standoffs", "battery", "cable", "sockets", "pcb")),
              {"battery", "db"}, {"ball", "cup"}, {"ball", "battery"}, {"battery", "xiao"}, {"battery", "ffc"}, {"battery", "plug"},
              {"ffc", "plug"}, {"tray", "plug"}, {"tray", "ffc"}, {"tray", "xiao"},
              # FFC と子基板・XIAO・子基板の裏の部品（口に入る所は口の外形の手前で止めてある）。本体基板の裏のソケットとは
              # 組まない: 右の J_DB の口の 0.5 奥から SOCKET_ENVELOPE（大きい側の見込み）が始まるが、本物のソケットは
              # 3.9 奥（HHKB の記録）で、FFC は口の FFC_DIVE 奥で下へ折れる
              {"ffc", "db"}, {"ffc", "xiao"}, {"ffc", "db_under"},
              {"battery", "sockets"}, {"xiao", "sockets"}, {"db", "sockets"}, {"tray", "sockets"}, {"plug", "sockets"},
              {"cup", "pcb"}, {"cup", "sockets"}, {"cup", "battery"}, {"cup", "tray"}, {"cup", "db"}, {"cup", "plug"},
              {"ball", "pcb"}, {"ball", "sockets"}, {"ball", "caps"}, {"cup", "caps"},
              # 線（角の部品・玉）が通る所と、そのそばの物
              *({"cable", k} for k in ("battery", "tray", "db", "pcb", "sockets", "xiao", "ffc", "cup", "sensor",
                                       "pod_pcb", "pod_sockets", "encoder", "pod_switches", "pod_screws")),
              {"sensor", "pcb"}, {"sensor", "sockets"}, {"sensor", "battery"}, {"sensor", "tray"}, {"sensor", "db"},
              # 左の角の部品と本体の基板・電池・トレイ
              *({a, k} for a in ("pod_pcb", "pod_sockets", "pod_screws", "encoder", "pod_plug", "pod_conn")
                for k in ("pcb", "sockets", "battery", "tray", "db")),
              # 電源スイッチ（トレイの受けに入る・隙 PWR_SW_FIT）とトレイを吊るスペーサー
              *({"pwr_sw", k} for k in ("tray", "db", "xiao", "plug", "ffc", "battery", "sockets", "cable", "standoffs")),
              *({"standoffs", k} for k in ("db", "xiao", "plug", "ffc", "battery", "cable", "cup", "sensor",
                                           "pod_pcb", "pod_sockets", "pod_screws", "encoder", "pod_plug", "pod_conn")))


def overlaps(half, deg):
    """{(a, b): 重なりの体積 mm³}。刷る部品と仮部品の組み合わせ全部（机の座標）。"""
    parts = {"body": g.body_part(half, deg), "base": g.base_part(half, deg), "door": g.door_part(half, deg),
             "plate": g.to_desk(half, deg) * g.plate_part(half)}
    m = r.mocks(half, deg)
    out = {}
    solids = {**parts, **m}
    names = list(solids)
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            if a in m and b in m and {a, b} not in MOCK_PAIRS:
                continue
            if "caps" in (a, b) and {a, b} not in MOCK_PAIRS and "body" not in (a, b):
                continue        # キーキャップはプレートの上（プレートとは接して当然・殻とは見る）
            try:
                x = solids[a] & solids[b]
                v = 0.0 if x is None else x.volume
            except Exception:   # 失敗した演算は当たりに数える（見えないことを合格にしない）
                v = float("inf")
            out[(a, b)] = v
    return out


@pytest.mark.slow
@pytest.mark.parametrize("deg", DEGS)
@pytest.mark.parametrize("half", HALVES)
def test_nothing_interferes(half, deg):
    bad = {k: round(v, 2) for k, v in overlaps(half, deg).items() if v > TOUCH}
    assert not bad, f"{half} {deg:g}°: 重なり {bad}"


@pytest.mark.slow
def test_the_interference_check_notices_a_boss_under_the_board(monkeypatch):
    # プレートを留めるボスを基板の縁の内側へ（内端 49.0 → 基板の縁 48.7 を越える）
    monkeypatch.setattr(S, "CASE_SCREW_Y", 47.0)
    bad = {k for k, v in overlaps("left", 35.0).items() if v > TOUCH}
    assert ("body", "sockets") in bad or ("body", "pcb") in bad


@pytest.mark.slow
def test_the_interference_check_notices_short_standoffs(monkeypatch):
    monkeypatch.setattr(S, "TRAY_STANDOFF_L", 11.0)      # トレイの上面が子基板の下のプラグ（2.95）の高さに入る
    bad = {frozenset(k) for k, v in overlaps("right", 35.0).items() if v > TOUCH}
    assert {frozenset(("tray", "ffc")), frozenset(("tray", "plug")), frozenset(("tray", "db"))} & bad, bad


@pytest.mark.slow
def test_the_interference_check_notices_deep_parts_under_the_daughterboard(monkeypatch):
    monkeypatch.setattr(S, "DB_UNDER_H", 10.0)      # 子基板の裏の部品を電源スイッチの受け（子基板の下 7.5）より深く
    bad = {frozenset(k) for k, v in overlaps("left", 28.0).items() if v > TOUCH}
    assert {frozenset(("db_under", "tray")), frozenset(("db_under", "pwr_sw"))} & bad, bad


def _ball_way_out(deg):
    """玉を軸に沿って 60 外へ抜くときに通る所（机の座標）: 玉の通る筒（球の中心から外へ）と抜けた先の玉。"""
    p = g.tb.P(deg=deg)
    way = Cylinder(p.r, 60.0) + g.Pos(0, 0, 30.0) * g.tb.Sphere(p.r)
    loc = Location(Plane(origin=p.center, z_dir=p.axis))
    return g.to_desk("right", deg) * (loc * (g.Pos(0, 0, 30.0) * way))


@pytest.mark.slow
@pytest.mark.parametrize("deg", DEGS)
def test_the_ball_lifts_out_of_the_front(deg):
    """玉は斜面の窓から軸に沿って外へ抜ける（掃除）。殻に当たらない。"""
    x = g.body_part("right", deg) & _ball_way_out(deg)
    assert x is None or x.volume < TOUCH, (deg, x.volume)


@pytest.mark.slow
def test_the_lift_check_notices_a_tight_ball_opening(monkeypatch):
    # 玉が抜ける穴を玉より細く。ケースと玉の受けが同じ spec を読んでいないと、これが効かない（実際に起きた）
    assert g.S is g.tb.S
    monkeypatch.setattr(S, "TB_BALL_OPENING_GAP", -0.5)
    with pytest.raises(AssertionError):
        test_the_ball_lifts_out_of_the_front(35.0)


# ---------------------------------------------------------------------------
# 体の中: 子基板・電池・トレイが殻の内に入る。FFC・アンテナ
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("deg", DEGS)
@pytest.mark.parametrize("half", HALVES)
def test_the_inside_fits_in_the_shell(half, deg):
    """子基板（XIAO の頂まで）・トレイの隅が、どの傾きでも殻の内面（底は底板の上面）の内。トレイは TRAY_TO_WALL。
    電池の箱は test_the_battery_lies_on_the_base_plate と battery の置き場の探し方が見る。"""
    m = g.interior_margin(half, deg)
    assert m["db"] >= 0.5 and m["tray"] >= S.TRAY_TO_WALL - 1e-6, (half, deg, m)


def test_the_fit_check_notices_a_shallow_shell(monkeypatch):
    # 内側の壁をキーの面に直角に保つ深さを、中の部品から決めずに浅くする。縁の高さは先に決める（壊した後に決めさせると、
    # 縁が上がって浅い壁を埋め合わせ、その値が使い回しに残る）
    g.h_low("right", 50.0)
    reach = g.front_out(50.0)[1]
    monkeypatch.setattr(g, "front_out", lambda deg: (8.0, reach))
    assert min(g.interior_margin("right", 50.0).values()) < 0.5


@pytest.mark.parametrize("deg", DEGS)
@pytest.mark.parametrize("half", HALVES)
def test_the_outer_rim_is_as_low_as_the_inside_allows(half, deg):
    """外側の縁の高さ h_low は、中の物が入る最低の高さ（1 刻み下げると入らない）。手が机から上がらないように。"""
    h = g.h_low(half, deg)
    assert g.fits_at(half, deg, h), (half, deg, h)
    assert not g.fits_at(half, deg, h - S.H_LOW_STEP), (half, deg, h)


def test_the_rim_check_notices_deeper_sockets(monkeypatch):
    """ソケットの下端の見方が効いている: 50° はソケットで決まるので、ソケットを 2 mm 深くすると同じ高さでは入らない。"""
    h = g.h_low("right", 50.0)
    monkeypatch.setattr(g, "SOCKET_BOTTOM", g.SOCKET_BOTTOM - 2.0)
    assert not g.fits_at("right", 50.0, h)


def ffc_offsets():
    """{半分: ケースの子基板の FFC の口（J_MAIN）の x − 本体基板の J_DB の x}（キー領域の中心 KiCad x 150 が原点）。"""
    return {h: g.ffc_x(h) - (JDB[h]["x"] - 150.0) for h in HALVES}


def test_the_main_board_connector_in_spec_is_the_ordered_board():
    """spec.MAIN_JDB_KICAD（ケースが子基板をそろえる先）が HHKB の発注した板の写しと同じ。"""
    for h in HALVES:
        assert S.MAIN_JDB_KICAD[h] == (JDB[h]["x"], JDB[h]["y"]), h


def test_the_ffc_reaches_the_main_board_connector():
    """同じ子基板を左右どちらに置いても、FFC の口が本体基板の口から x で FFC_SLACK 以内で、道が FFC より短い。"""
    off = ffc_offsets()
    print("FFC の口のずれ:", {h: round(v, 2) for h, v in off.items()}, "道:", {h: round(g.ffc_length(h), 1) for h in HALVES})
    assert all(abs(v) <= S.FFC_SLACK for v in off.values()), off
    assert all(g.ffc_length(h) <= S.FFC_L for h in HALVES)


def test_the_ffc_check_notices_a_daughterboard_pushed_off(monkeypatch):
    # 内側の壁から 5mm 離せと言うと、右の子基板は J_DB から外へ押し出される
    monkeypatch.setattr(S, "DB_FROM_INNER_WALL", 5.0)
    assert abs(ffc_offsets()["right"]) > S.FFC_SLACK


def test_the_ffc_check_notices_a_short_cable(monkeypatch):
    monkeypatch.setattr(S, "FFC_L", 20.0)
    assert any(g.ffc_length(h) > S.FFC_L for h in HALVES)


def fh12(text, ref):
    """板のファイルの FH12 の足跡: (層, 向き°, 口の縁の y（足跡の座標・B.Fab の最小）, パッドの y)。"""
    for _, blk in g._blocks(text):
        if g.REF.search(blk).group(1) == ref:
            fab = [float(y) for m in re.finditer(r"\(fp_line\b", blk) for b in [g._balanced(blk, m.start())]
                   if '"B.Fab"' in b for y in re.findall(r"\((?:start|end) [-\d.]+ ([-\d.]+)\)", b)]
            pads = {float(y) for y in re.findall(r'\(pad "\d+" smd \w+\s*\(at [-\d.]+ ([-\d.]+)', blk)}
            a = g.AT.search(blk)
            return re.search(r'\(layer "([^"]+)"\)', blk).group(1), float(a.group(3) or 0), min(fab), pads


def test_the_ffc_path_matches_the_connectors_on_both_boards():
    """ffc_path の S 字の前提を、板のファイル（外の事実）と突き合わせる: 本体基板の J_DB は裏・向き 0（口は KiCad の −y＝体の
    奥。HHKB の発注した板の写し）、子基板の J_MAIN は裏・向き 180（口は体の手前）、口の縁は足跡の B.Fab で FH12_MOUTH、
    パッドは口の反対側。"""
    for h in HALVES:
        assert (JDB[h]["layer"], JDB[h]["rot"]) == ("B.Cu", 0.0), h
    layer, rot, mouth, pads = fh12(g.DB_FILE.read_text(), "J_MAIN")
    assert (layer, rot) == ("B.Cu", 180.0)
    assert mouth == -S.FH12_MOUTH and min(pads) > 0, (mouth, pads)


def test_the_ffc_connector_check_notices_a_turned_connector():
    text = g.DB_FILE.read_text().replace("(at 150 111 180)", "(at 150 111 0)", 1)
    assert fh12(text, "J_MAIN")[1] == 0.0


@pytest.mark.parametrize("half", HALVES)
def test_the_ffc_slack_is_folded_in_front_away_from_the_antenna(half):
    """FFC の余りは子基板の手前の縁より前に U 字に畳み、XIAO のアンテナの禁止域（奥）へは出さない。"""
    p = g.ffc_path(half)
    d = g.interior(half)["db"]
    print(half, "道", round(p["length"], 1), "余り", round(S.FFC_L - p["length"], 1), "畳みの前の端", round(p["fold_y"], 1))
    assert p["fold_y"] < d[1]
    assert max(b[4] for b in p["boxes"]) < g.antenna_rect(half)[1], "FFC がアンテナの禁止域に入る"


def test_the_ffc_antenna_check_notices_a_cable_going_back(monkeypatch):
    monkeypatch.setattr(S, "FFC_DIVE", 15.0)
    with pytest.raises(AssertionError):
        test_the_ffc_slack_is_folded_in_front_away_from_the_antenna("left")


@pytest.mark.parametrize("deg", DEGS)
@pytest.mark.parametrize("half", HALVES)
def test_the_antenna_is_kept_away_from_the_battery(half, deg):
    """アンテナの禁止域（板のファイルの ANTENNA_KEEPOUT）の縁から電池の箱まで 10mm 以上（机の座標で）。"""
    assert g.antenna_to_battery(half, deg) >= S.ANTENNA_TO_BATTERY_MIN


def test_the_antenna_check_notices_a_battery_next_to_the_board(monkeypatch):
    a = g.antenna_rect("right")
    z = g.interior("right")["db"][5]
    p = g.desk_point("right", 28.0, (a[0], a[1], z))
    monkeypatch.setattr(g, "battery", lambda h, d: (p[0], p[1], p[2] - 5, p[0] + 10, p[1] + 10, p[2] - 1))
    assert g.antenna_to_battery("right", 28.0) < S.ANTENNA_TO_BATTERY_MIN


def test_the_battery_placement_keeps_the_antenna_rule(monkeypatch):
    """電池の置き場を探すときにアンテナとの距離を見ている: 要件を 1 m にすると置けない。"""
    monkeypatch.setattr(S, "ANTENNA_TO_BATTERY_MIN", 1000.0)
    assert g.battery("right", 28.0) is None


def test_the_antenna_is_read_from_the_board_file():
    """禁止域はチップ（XIAO の中心から USB と反対へ）の周りにあり、左右で同じ子基板の同じ所（XIAO からの相対）。"""
    for h in HALVES:
        a = g.antenna_rect(h)
        assert a[2] - a[0] > 4.0 and a[3] - a[1] > 4.0, (h, a)
        assert abs((a[0] + a[2]) / 2 - g.xiao_x(h) + 1.8) < 0.05, (h, a, g.xiao_x(h))


def test_the_daughterboard_sits_under_the_ceiling():
    """子基板は内側の壁から DB_FROM_INNER_WALL 以上・XIAO の頂が天井（ソケットの下 FLOOR_CLEAR）の下。"""
    for h in HALVES:
        d = g.interior(h)["db"]
        wi = g.plate_dims(h)[0] / 2 + S.CASE_GAP
        inner = wi - d[3] if h == "left" else d[0] + wi
        assert inner >= S.DB_FROM_INNER_WALL - 1e-6, (h, inner)
        assert d[5] + S.XIAO_H <= g.CEIL + 1e-6, h


@pytest.mark.parametrize("deg", DEGS)
@pytest.mark.parametrize("half", HALVES)
def test_the_battery_lies_on_the_base_plate(half, deg):
    """電池の箱は底板の台（BATT_PLAT_T）の上に平らに載り、受けの中にあり、底板の外形の内。"""
    b = g.battery(half, deg)
    assert b is not None and b[2] == pytest.approx(S.BATT_PLAT_T), (half, deg, b)
    fp = np.array(g.footprint(half, deg))
    assert fp[:, 0].min() < b[0] and b[3] < fp[:, 0].max() and fp[:, 1].min() < b[1] and b[4] < fp[:, 1].max()


@pytest.mark.slow
@pytest.mark.parametrize("deg", DEGS)
@pytest.mark.parametrize("half", HALVES)
def test_the_battery_door_opens_without_removing_the_base(half, deg):
    """電池のふた（open-gaps #42）: 箱の縁は窓の外で台に載り（窓は箱より小さい）、ふたは底板と当たらずに沈みに入って底面より
    出ず、閉じた所から下へ 0.5 動かすと爪が溝の天井に当たり（留まる）、ねじの側へ slide だけ滑らせると爪が抜けて下へ外せ、
    沈みと爪の溝のまわりに底板の肉が 1.0 以上あり、皿ねじはインサートを抜けきって下穴の底に当たらない。"""
    base, door = g.base_part(half, deg), g.door_part(half, deg)
    D, b = g.battery_door(half, deg), g.battery(half, deg)
    w, d, hk = D["window"], D["door"], D["hook"]
    assert b[0] < w[0] and w[2] < b[3] and b[1] < w[1] and w[3] < b[4], (half, deg, "窓が箱より大きい")
    short, long_ = sorted((w[2] - w[0], w[3] - w[1]))
    assert short >= 2 * S.AA_MAX[0] + 1.0 and long_ >= S.AA_MAX[1] + 1.0, (half, deg, "電池が窓を通らない", short, long_)
    x = base & door
    assert x is None or x.volume < TOUCH, (half, deg, "ふたが底板に当たる", x.volume)
    assert door.bounding_box().min.Z >= -1e-6, (half, deg, "ふたが底面より出る")
    down = base & (Pos(0, 0, -0.2) * door)       # 爪の上下の遊びは 0.2 未満（電池の重さで爪の側が垂れて底面から出ない）
    assert down is not None and down.volume > 0.02, (half, deg, "閉じたふたが爪で留まらない")
    sl = D["slide"]
    for dz in (0.0, -0.5, -3.0):
        x = base & (Pos(sl[0], sl[1], dz) * door)
        assert x is None or x.volume < TOUCH, (half, deg, "滑らせたふたが外せない", dz, x.volume)
    d = D["rebate"]
    dt = S.BATT_REBATE_D
    ring = g.box(d[0] - 1.0, d[1] - 1.0, S.PLATE_TOP_CHAMFER + 0.05, d[2] + 1.0, d[3] + 1.0, dt - 0.2) - g.box(*d[:2], 0.0, *d[2:], dt) \
        - g.box(hk[0] - 0.4, hk[1] - 0.4, 0.0, hk[2] + 0.4, hk[3] + 0.4, dt + 2)
    c = min(S.BATT_DOOR_LIP, S.BATT_PLAT_T - dt - 0.4)        # 窓の縁の 45° の絞りの分は天井から除く
    roof = g.box(hk[0] - 1.0, hk[1] - 1.0, dt + 0.05, hk[2] + 1.0, hk[3] + 1.0, dt + 1.0) \
        - g.box(w[0] - c - 0.1, w[1] - c - 0.1, 0, w[2] + c + 0.1, w[3] + c + 0.1, 10)         # 爪の溝の天井
    for name, solid in (("沈みのまわり", ring), ("爪の溝の天井", roof)):
        miss = solid - base
        assert miss is None or miss.volume < 0.5, (half, deg, name + "の肉が欠ける", miss.volume)
    sx, sy = D["screw"]
    tip = door.bounding_box().min.Z + S.BATT_DOOR_SCREW_L    # 皿ねじの頭はふたの外の面と面一
    rod = g.cyl(sx, sy, dt + 0.05, tip, 1.2)
    hit = base & rod
    assert hit is None or hit.volume < TOUCH, (half, deg, "ふたのねじの先が下穴の底に当たる")
    assert tip - dt >= S.TB_INSERT_L, (half, deg, "ふたのねじがインサートを抜けきらない")


@pytest.mark.slow
@pytest.mark.parametrize("name,value", [("BATT_WINDOW_IN", -1.0), ("BATT_WINDOW_IN", 2.0), ("BATT_DOOR_WALL", 0.3),
                                        ("BATT_DOOR_SCREW_L", 8.0)])
def test_the_battery_door_check_notices_a_bad_door(monkeypatch, name, value):
    monkeypatch.setattr(S, name, value)
    with pytest.raises(AssertionError):
        test_the_battery_door_opens_without_removing_the_base("right", 35.0)


@pytest.mark.parametrize("half", HALVES)
def test_the_plate_top_edge_is_chamfered_for_the_first_layer(half):
    """プレートの上面（刷るときベッドに着く面）は外形より各辺 PLATE_TOP_CHAMFER − 0.05 以上内（象の足で体の口に当たらない・#56）。"""
    w, h = g.plate_dims(half)
    top = g.plate_part(half) & g.box(-w, -h, -0.02, w, h, 0.0)
    bb = top.bounding_box()
    assert bb.max.X - bb.min.X <= w - 2 * (S.PLATE_TOP_CHAMFER - 0.05), (half, bb)
    assert bb.max.Y - bb.min.Y <= h - 2 * (S.PLATE_TOP_CHAMFER - 0.05), (half, bb)


def test_the_chamfer_check_notices_a_sharp_edge(monkeypatch):
    monkeypatch.setattr(S, "PLATE_TOP_CHAMFER", 0.0001)
    w, h = g.plate_dims("left")
    bb = (g.plate_part("left") & g.box(-w, -h, -0.02, w, h, 0.0)).bounding_box()
    assert bb.max.X - bb.min.X > w - 2 * (0.4 - 0.05)


@pytest.mark.slow
def test_the_door_check_notices_a_door_that_cannot_come_out(monkeypatch):
    """沈みをねじの側へ延ばさないと、ふたは滑らせられず外せない。"""
    real = g.battery_door

    def stuck(half, deg):
        D = dict(real(half, deg))
        D["rebate"] = D["door"]
        return D
    monkeypatch.setattr(g, "battery_door", stuck)
    with pytest.raises(AssertionError, match="外せない"):
        test_the_battery_door_opens_without_removing_the_base("right", 35.0)


def test_the_battery_check_notices_a_box_that_does_not_fit(monkeypatch):
    monkeypatch.setattr(S, "BATT_BOX", (300.0, 300.0, 16.0))
    assert g.battery("right", 28.0) is None


def test_the_fit_check_notices_a_board_through_the_back_wall(monkeypatch):
    # 子基板を奥の壁へ 5 mm 押し込むと、殻の内に入らない
    monkeypatch.setattr(S, "DB_USB_OUT", -5.0)
    with pytest.raises(AssertionError):
        test_the_inside_fits_in_the_shell("right", 28.0)

def pieces(solid, tmp_path):
    """刷る形を STL にして、つながった塊のうち体積 1 mm³ を超えるものの数（面積 0 の破片は数えない）。repair=False:
    穴埋めは networkx を使い、CI（Linux）の三角形分割で閉じていない塊が出ると落ちた（2026-12-17）。数えるのに埋めは要らない。"""
    f = tmp_path / "piece.stl"
    export_stl(solid, str(f))
    return sum(1 for p in trimesh.load(str(f)).split(only_watertight=False, repair=False) if abs(p.volume) > 1.0)


@pytest.mark.slow
@pytest.mark.parametrize("deg", DEGS)
@pytest.mark.parametrize("half", HALVES)
def test_every_printed_body_is_one_piece(half, deg, tmp_path):
    """体が 1 つにつながっている（宙に浮いた島は刷れず、何も留めない）。2026-12-17 まで底板の外側のボス 2 本が壁から
    約 6 mm 離れて浮いていた（独立の見直し）。"""
    assert pieces(g.body_part(half, deg), tmp_path) == 1


@pytest.mark.slow
@pytest.mark.parametrize("half", HALVES)
@pytest.mark.parametrize("what,deg", [*((w, d) for w in ("base", "door") for d in DEGS), ("plate", None), ("tray", None)])
def test_every_other_printed_part_is_one_piece(half, what, deg, tmp_path):
    """底板・電池のふた・プレート・トレイも 1 つの塊。2026-12-17 まで電池のふたの爪が本体から 0.2 離れて浮いていた
    （独立の見直し。体しか見ていなかった）。"""
    part = {"base": lambda: g.base_part(half, deg), "door": lambda: g.door_part(half, deg),
            "plate": lambda: g.plate_part(half), "tray": lambda: g.tray_part(half)}[what]()
    assert pieces(part, tmp_path) == 1


@pytest.mark.slow
@pytest.mark.parametrize("half", HALVES)
@pytest.mark.parametrize("deg", DEGS)
def test_the_base_screw_pads_keep_wall_around_the_hole_and_under_the_head(half, deg):
    """底板のねじの台: バカ穴のまわりに TB_MIN_WALL の肉が全周あり、なべ頭（φ3.8）の座面を台が全部受ける。台を殻の内面で
    切ったら、壁ぎわのねじで肉が 0.05〜0.2 になり穴が横に開いた（2026-12-17 の独立の見直し）。"""
    base = g.base_part(half, deg)
    for x, y in g.base_screws(half, deg):
        ring = g.cyl(x, y, S.BASE_HEAD_SINK + 0.05, S.BASE_PAD[1] - 0.05, S.M2_CLEAR_D + 2 * S.TB_MIN_WALL) \
            - g.cyl(x, y, 0, 10, S.M2_CLEAR_D)
        miss = ring - base
        assert miss is None or miss.volume < 0.05, (half, deg, (round(x, 1), round(y, 1)), "穴のまわりの肉", miss.volume)
        seat = g.cyl(x, y, S.BASE_HEAD_SINK + 0.05, S.BASE_HEAD_SINK + 0.3, 3.8) - g.cyl(x, y, 0, 10, S.M2_CLEAR_D)
        miss = seat - base
        assert miss is None or miss.volume < 0.05, (half, deg, (round(x, 1), round(y, 1)), "頭の座面", miss.volume)


@pytest.mark.slow
@pytest.mark.parametrize("half", HALVES)
@pytest.mark.parametrize("deg", DEGS)
def test_the_outer_wall_is_whole_at_the_base_screws(half, deg):
    """底板のねじのまわりで、殻の外面と内面の間（外壁）が欠けていない。底板のねじの台の逃げを外壁まで削っていて、
    外壁が 0.3 mm になっていた（2026-12-17 の独立の見直し）。"""
    body = g.body_part(half, deg)
    z0, z1 = S.BASE_T + 0.1, S.BASE_PAD[1] + 0.5
    inner = None
    for z in (z0, z1):
        c = Pos(0, 0, -1) * g._prism(g.inner_footprint(half, deg, z), z1 + 2)
        inner = c if inner is None else inner + c
    for x, y in g.base_screws(half, deg):
        wall = (g.outer(half, deg) & g.cyl(x, y, z0, z1, S.BASE_PAD[0] + 4)) - inner
        miss = wall - body
        assert miss is None or miss.volume < 0.5, (half, deg, (round(x, 1), round(y, 1)), miss.volume)


def test_the_piece_check_notices_a_floating_boss(tmp_path):
    assert pieces(g.box(0, 0, 0, 10, 10, 10) + g.box(20, 0, 0, 25, 5, 5), tmp_path) == 2


def _missing(body, solid):
    """solid のうち body に無い体積（mm³）。"""
    x = solid - body
    return 0.0 if x is None else x.volume


def _plate_bosses(half, deg):
    L = g.to_desk(half, deg)
    ins = S.TB_INSERT_L + S.TB_INSERT_EXTRA
    e = 0.05       # 面の接しの揺れを避けて 4 辺を少し内へ
    w, d = S.CASE_BOSS_W / 2 - e, S.CASE_BOSS_D / 2 - e
    return [L * (g.box(x - w, y - d, g.SOCKET_BOTTOM + 0.2, x + w, y + d, g.PLATE_BOTTOM - 0.2)
                 - g.cyl(x, y, g.PLATE_BOTTOM - ins - 0.5, g.PLATE_BOTTOM, S.M2_INSERT_D + 0.2))
            for x, y in g.case_screws(half)]


@pytest.mark.slow
@pytest.mark.parametrize("deg", DEGS)
@pytest.mark.parametrize("half", HALVES)
def test_every_plate_boss_and_base_boss_is_whole(half, deg):
    """プレートを留めるボス（インサートの下穴のまわり）と底板を留めるボスが、カップの逃げや壁で欠けずに全部ある。"""
    body = g.body_part(half, deg)
    bad = [i for i, b in enumerate(_plate_bosses(half, deg)) if _missing(body, b) > 0.5]
    assert not bad, (half, deg, "プレートのボス", bad)
    ins = S.TB_INSERT_L + S.TB_INSERT_EXTRA
    for x, y in g.base_screws(half, deg):
        ring = g.cyl(x, y, S.BASE_PAD[1] + 0.2, S.BASE_PAD[1] + ins + 0.5, S.CASE_BOSS_D - 0.4) \
            - g.cyl(x, y, S.BASE_PAD[1], S.BASE_PAD[1] + ins + 1, S.M2_INSERT_D + 0.2)
        assert _missing(body, ring) < 0.5, (half, deg, "底板のボス", (x, y))
        hole = g.cyl(x, y, S.BASE_PAD[1] + 0.1, S.BASE_PAD[1] + ins - 0.1, S.M2_INSERT_D - 0.2)
        assert (body & hole) is None or (body & hole).volume < TOUCH, (half, deg, "下穴が塞がる", (x, y))


def ledge_gaps(half, deg, body):
    """プレートを受ける棚と殻の外形の間で、中身が抜けている体積（mm³）。外側の縁と、親指の部品・口の無い手前の縁の一部で見る。"""
    wi, hi = (v / 2 + S.CASE_GAP for v in g.plate_dims(half))
    s = -1.0 if half == "left" else 1.0          # 外側の向き
    z0, z1 = g.SOCKET_BOTTOM + 0.2, g.PLATE_BOTTOM - 0.2
    side = sorted((s * (wi - S.LEDGE_W + 0.2), s * (wi + 20.0)))
    front = sorted((s * 30.0, s * 50.0))
    # 殻は底板の上面（BASE_T）より下に無い（そこは底板。外側の縁は低いので棚の下端が届く）
    L, shell = g.to_desk(half, deg), g.outer(half, deg) - g.box(-500, -500, -1, 500, 500, S.BASE_T)
    return [_missing(body, (L * g.box(*b)) & shell) for b in (
        (side[0], -30.0, z0, side[1], 30.0, z1),
        (front[0], -hi - 20.0, z0, front[1], -hi + S.LEDGE_W - 0.2, z1))]


@pytest.mark.slow
@pytest.mark.parametrize("deg", DEGS)
@pytest.mark.parametrize("half", HALVES)
def test_the_plate_ledge_is_solid_out_to_the_wall(half, deg):
    """プレートを受ける棚が、斜めに離れていく外の壁まで詰まっている（溝があると、棚とねじのボスが根元の薄い所だけで持つ）。"""
    gaps = ledge_gaps(half, deg, g.body_part(half, deg))
    assert max(gaps) < 0.5, (half, deg, gaps)


@pytest.mark.slow
def test_the_ledge_check_notices_a_slit():
    body = g.body_part("left", 28.0)
    wi, hi = (v / 2 + S.CASE_GAP for v in g.plate_dims("left"))
    L = g.to_desk("left", 28.0)
    for i, b in enumerate(((-wi - 1.5, -30.0, -8.0, -wi - 1.0, 30.0, -4.0), (-50.0, -hi - 1.5, -8.0, -30.0, -hi - 1.0, -4.0))):
        assert ledge_gaps("left", 28.0, body - L * g.box(*b))[i] > 5.0


@pytest.mark.slow
def test_the_boss_check_notices_a_boss_in_the_cup_cutout(monkeypatch):
    # 右の玉を斜面に沿って 17 上げる: プレートの手前のボスが、玉のカップを入れる逃げに削られる
    g.h_low("right", 28.0)     # 縁の高さは壊す前に決める（使い回しに壊した値を残さない）
    monkeypatch.setattr(S, "FRONT_AT", {**S.FRONT_AT, "right": (-17.25, 20.0)})
    with pytest.raises(AssertionError, match="プレートのボス"):
        test_every_plate_boss_and_base_boss_is_whole("right", 28.0)


@pytest.mark.parametrize("deg", DEGS)
@pytest.mark.parametrize("half", HALVES)
def test_the_base_screws_go_through_the_base_into_the_bosses(half, deg):
    """底板の穴（バカ穴とざぐり）が、殻の底のボスの真下にあり、底板の外形の内。"""
    poly = g.footprint(half, deg)
    for x, y in g.base_screws(half, deg):
        assert _inside_by(poly, (x, y)) >= S.TB_CBORE_D / 2 + 0.5, (half, deg, (x, y))


@pytest.mark.slow
@pytest.mark.parametrize("deg", DEGS)
@pytest.mark.parametrize("half", HALVES)
def test_the_screws_we_buy_fit_the_printed_holes(half, deg):
    """買うねじの長さが刷る形の穴に収まり、十分かかる（open-gaps #52）。底板のねじ BASE_SCREW_L は、ざぐりの座から先端まで
    底板にも体にも当たらず、インサート（TB_INSERT_L）を抜けきる。スペーサーの雄ねじ TRAY_STANDOFF_THREAD は、本体基板を
    抜けてプレートの柱の下穴の中で止まり、2.0 以上かかる。"""
    body, base = g.body_part(half, deg), g.base_part(half, deg)
    for x, y in g.base_screws(half, deg):
        tip = S.BASE_HEAD_SINK + S.BASE_SCREW_L
        rod = g.cyl(x, y, S.BASE_HEAD_SINK + 0.05, tip, 1.2)
        for name, solid in (("体", body), ("底板", base)):
            hit = solid & rod
            assert hit is None or hit.volume < TOUCH, (half, deg, "底板のねじの先が" + name + "に当たる", (x, y))
        assert tip - S.BASE_PAD[1] >= S.TB_INSERT_L, (half, deg, "底板のねじがインサートを抜けきらない")
    plate = g.plate_part(half)
    for x, y in S.MOUNTS[half]:
        tip = g.PCB_BOTTOM + S.TRAY_STANDOFF_THREAD
        hit = plate & g.cyl(x, y, g.PCB_TOP, tip, 1.2)
        assert hit is None or hit.volume < TOUCH, (half, "スペーサーの雄ねじがプレートの柱の下穴の底に当たる", (x, y))
        assert tip - g.PCB_TOP >= 2.0, (half, "スペーサーの雄ねじのかかりが 2.0 未満")


@pytest.mark.slow
@pytest.mark.parametrize("name,value", [("BASE_SCREW_L", 6.0), ("TRAY_STANDOFF_THREAD", 6.0), ("TRAY_STANDOFF_THREAD", 3.0)])
def test_the_screw_length_check_notices_a_wrong_screw(monkeypatch, name, value):
    monkeypatch.setattr(S, name, value)
    with pytest.raises(AssertionError):
        test_the_screws_we_buy_fit_the_printed_holes("left", 35.0)


def _inside_by(poly, pt):
    """凸の多角形（反時計回り）の内へ、点が縁から離れている最小の距離（外なら負）。"""
    out = []
    for i, a in enumerate(poly):
        b = poly[(i + 1) % len(poly)]
        ex, ey = b[0] - a[0], b[1] - a[1]
        out.append((ex * (pt[1] - a[1]) - ey * (pt[0] - a[0])) / np.hypot(ex, ey))
    return min(out)


def test_the_base_screw_check_notices_a_screw_off_the_base(monkeypatch):
    real = g.base_screws
    monkeypatch.setattr(g, "base_screws", lambda half, deg: [(x - 200.0, y) for x, y in real(half, deg)])
    with pytest.raises(AssertionError):
        test_the_base_screws_go_through_the_base_into_the_bosses("left", 35.0)


# ---------------------------------------------------------------------------
# 玉のカップ: 耳のインサートが座の肉に入る・カップの下が底板に当たらない
# ---------------------------------------------------------------------------
@pytest.mark.slow
@pytest.mark.parametrize("deg", DEGS)
def test_the_cup_ears_screw_into_the_seat(deg):
    """カップの耳の M2 のインサート（体の側）の下穴のまわり 1.0 が、殻の座に全部ある。"""
    body = g.body_part("right", deg)
    L = g.to_desk("right", deg)
    p = g.tb.P(deg=deg)
    for q in g.tb.body_insert_points(p):
        pos, ax = np.array(q["pos"]), np.array(q["axis"])
        mid = pos + ax * q["hole_depth"] / 2
        loc = Location(Plane(origin=tuple(mid), z_dir=tuple(ax)))
        ring = L * (loc * (Cylinder(q["hole_d"] / 2 + 1.0, q["hole_depth"]) - Cylinder(q["hole_d"] / 2 + 0.1, q["hole_depth"] + 1)))
        assert _missing(body, ring) < 1.0, (deg, q["pos"], _missing(body, ring))


@pytest.mark.slow
def test_the_ear_check_notices_a_missing_seat(monkeypatch):
    monkeypatch.setattr(g, "cup_seat", lambda deg: g.box(0, 0, 200, 0.1, 0.1, 200.1))
    with pytest.raises(AssertionError):
        test_the_cup_ears_screw_into_the_seat(35.0)


# ---------------------------------------------------------------------------
# 奥の壁の口: XIAO の USB と電源スイッチ
# ---------------------------------------------------------------------------
@pytest.mark.slow
@pytest.mark.parametrize("half", HALVES)
def test_the_usb_plug_reaches_the_xiao(half):
    """XIAO の USB の口の前（差し込む側の胴 12.0 × 6.0）が、奥の壁を抜けて外まで開いている。"""
    deg = S.TENT_DEG
    body = g.body_part(half, deg)
    d = g.interior(half)["db"]
    x, z = g.xiao_x(half), d[5] + S.XIAO_H / 2
    hi = g.plate_dims(half)[1] / 2 + S.CASE_GAP
    path = g.to_desk(half, deg) * g.box(x - 6.0, d[4] + S.DB_USB_OUT, z - 3.0, x + 6.0, hi + S.CASE_WALL + 2, z + 3.0)
    x_ = body & path
    assert x_ is None or x_.volume < TOUCH, (half, x_.volume)


@pytest.mark.slow
def test_the_usb_check_notices_a_small_hole(monkeypatch):
    monkeypatch.setattr(S, "USB_HOLE", (8.0, 4.0))
    with pytest.raises(AssertionError):
        test_the_usb_plug_reaches_the_xiao("left")


@pytest.mark.parametrize("half", HALVES)
def test_the_power_switch_knob_reaches_outside(half):
    """電源スイッチのつまみが奥の壁の外面から 1.0 以上出る（HHKB の要求）。"""
    b = g.pwr_switch(half)
    hi = g.plate_dims(half)[1] / 2 + S.CASE_GAP
    out = b[4] + S.PWR_SW_KNOB[1] - (hi + S.CASE_WALL)
    assert out >= 1.0, (half, round(out, 2))


def test_the_knob_check_notices_a_switch_far_from_the_wall(monkeypatch):
    monkeypatch.setattr(S, "PWR_SW_TO_WALL", 1.0)
    with pytest.raises(AssertionError):
        test_the_power_switch_knob_reaches_outside("left")


def slide_hits(half, deg, step=1.5):
    """トレイ（子基板・XIAO・電源スイッチ・J_ACC のプラグごと）を手前へ PWR_SW_SLIDE ずらした所から奥へ滑らせて付けるあいだ、
    動かない物（体・本体基板・裏の部品・スペーサー・玉や角の部品）に当たる体積 {(ずらし, 相手): mm³}。FFC と線は撓むので、
    電池は底板と一緒に後から入るので見ない。"""
    m = r.mocks(half, deg)
    moving = ("tray", "db", "db_under", "xiao", "pwr_sw", "plug")
    still = {"body": g.body_part(half, deg)}
    still.update({k: v for k, v in m.items() if k not in moving + ("ffc", "cable", "battery", "caps")})
    unit = None
    for k in moving:      # 体の座標へ戻さずに、机の座標での体の −y の向きへずらす
        unit = m[k] if unit is None else unit + m[k]
    dy = np.array(g.desk_dir(half, deg, (0.0, -1.0, 0.0)))
    out = {}
    s = step
    while s <= S.PWR_SW_SLIDE + 1e-9:
        moved = Location(tuple(dy * s)) * unit
        for k, v in still.items():
            try:
                x = moved & v
                vol = 0.0 if x is None else x.volume
            except Exception:
                vol = float("inf")
            if vol > TOUCH:
                out[(round(s, 1), k)] = round(vol, 2)
        s += step
    return out


@pytest.mark.slow
@pytest.mark.parametrize("deg", DEGS)
@pytest.mark.parametrize("half", HALVES)
def test_the_tray_slides_in_with_the_power_switch(half, deg):
    """トレイは、電源スイッチのつまみの先が奥の壁の内面より手前にある所（PWR_SW_SLIDE 手前）から、何にも当たらずに奥へ
    滑らせて付けられる（下から上げる途中でつまみが壁に当たらない）。外すときは逆。"""
    b = g.pwr_switch(half)
    hi = g.plate_dims(half)[1] / 2 + S.CASE_GAP
    assert b[4] + S.PWR_SW_KNOB[1] - S.PWR_SW_SLIDE < hi - 0.5, "滑らせる長さが足りない（つまみが壁の内面に掛かる）"
    hits = slide_hits(half, deg)
    assert not hits, f"{half} {deg:g}°: {hits}"


@pytest.mark.slow
@pytest.mark.parametrize("deg", DEGS)
@pytest.mark.parametrize("half", HALVES)
def test_the_tray_hook_stops_the_tray_turning(half, deg):
    """トレイの舌は、付けた位置から上へも下へも隙（TRAY_HOOK_FIT）＋ 0.15 動かすと体（奥の壁のトンネル）に当たる。
    つまりトレイはスペーサー 2 本の線のまわりに回れず、USB を抜き差しする力を電源スイッチのつまみが受けない。"""
    body = g.body_part(half, deg)
    L = g.to_desk(half, deg)
    k = g.tray_hook(half)
    e = S.TRAY_HOOK_FIT + 0.15
    for dz in (e, -e):
        x0, y0, z0, x1, y1, z1 = k["tongue"]
        x = body & (L * g.box(x0, y0, z0 + dz, x1, y1, z1 + dz))
        assert x is not None and x.volume > 0.05, (half, deg, dz)


@pytest.mark.slow
def test_the_hook_check_notices_a_missing_tunnel(monkeypatch):
    monkeypatch.setattr(g, "tray_hook_block", lambda half: g.box(0, 0, 0, 0.1, 0.1, 0.1))
    with pytest.raises(AssertionError):
        test_the_tray_hook_stops_the_tray_turning("left", S.TENT_DEG)


def rise_hits(half, deg, step=2.0, firsts=(0.0, S.TRAY_LIFT, 6.0, 10.0)):
    """組む順の最初: 空の体に、トレイ（子基板・XIAO・電源スイッチ・J_ACC のプラグごと）を、滑らせる前の位置（PWR_SW_SLIDE
    手前）から抜く道を探す。道は 2 段: まずキーの面に直角に firsts のどれかだけ下げ、そこから机へ真っすぐ下ろす。どれかの道で
    体と、先に入れた玉の受け・センサー基板・角の部品に当たらなければ {}、どれも当たるなら最初の道で当たる体積
    {(段, 長さ): mm³}。本体基板とスペーサーはトレイを奥へ差したあとに入れる（handover の組む順。玉の受けと角の部品は
    ねじに工具が届くよう本体基板より先: open-gaps #53）。"""
    m = r.mocks(half, deg)
    unit = None
    for k in ("tray", "db", "db_under", "xiao", "pwr_sw", "plug"):
        unit = m[k] if unit is None else unit + m[k]
    dy = np.array(g.desk_dir(half, deg, (0.0, -1.0, 0.0)))
    dz = np.array(g.desk_dir(half, deg, (0.0, 0.0, -1.0)))
    unit = Location(tuple(dy * S.PWR_SW_SLIDE)) * unit
    body = g.body_part(half, deg)
    for k in ("cup", "sensor", "pod_pcb", "pod_sockets", "pod_switches", "pod_screws", "encoder", "pod_plug", "pod_conn"):
        if k in m:
            body = body + m[k]

    def hit(v):
        x = body & (Location(tuple(v)) * unit)
        return 0.0 if x is None else x.volume

    first = None
    for d1 in firsts:
        out = {}
        s = step
        while s < d1 + step / 2:
            v = hit(dz * min(s, d1))
            if v > TOUCH:
                out[("直角", round(s, 1))] = round(v, 2)
            s += step
        top = (Location(tuple(dz * d1)) * unit).bounding_box().max.Z
        s = step
        while s <= top + step and not out:
            v = hit(dz * d1 + np.array((0, 0, -s)))
            if v > TOUCH:
                out[("机へ", round(s, 1))] = round(v, 2)
            s += step
        if not out:
            return {}
        first = out if first is None else first
    return first


@pytest.mark.slow
@pytest.mark.parametrize("deg", DEGS)
@pytest.mark.parametrize("half", HALVES)
def test_the_tray_comes_up_from_below(half, deg):
    """トレイは底の口から、机に垂直に上げてキーの面に直角に少し上げる道で、滑らせる前の位置まで体に当たらずに入る（独立の
    見直し A: スペーサーが先に付いていると左 50° は入らなかった → 組む順をトレイが先にした）。"""
    hits = rise_hits(half, deg)
    assert not hits, f"{half} {deg:g}°: {hits}"


@pytest.mark.slow
def test_the_rise_check_notices_the_knob_through_the_wall(monkeypatch):
    monkeypatch.setattr(S, "PWR_SW_SLIDE", 0.0)      # 滑らせずに下ろす: つまみが奥の壁を貫いたまま
    assert rise_hits("left", S.TENT_DEG)


@pytest.mark.slow
def test_the_slide_check_notices_a_small_knob_hole(monkeypatch):
    monkeypatch.setattr(S, "PWR_SWITCH_HOLE", (1.0, 1.0))
    assert any(k == "body" for _, k in slide_hits("left", S.TENT_DEG))


# ---------------------------------------------------------------------------
# 刷る向き: 殻はキーの面を下に置ける（プレートの縁の環がベッドに面で載る）
# ---------------------------------------------------------------------------
@pytest.mark.slow
@pytest.mark.parametrize("half", HALVES)
def test_the_shell_lies_flat_on_the_bed(half, tmp_path):
    deg = S.TENT_DEG
    part = g.print_pose("body", g.body_part(half, deg), half, deg)
    p = tmp_path / "b.stl"
    export_stl(part, str(p))
    m = trimesh.load(str(p))
    down = (m.face_normals[:, 2] < -0.999) & (m.triangles_center[:, 2] < 0.01)
    area = m.area_faces[down].sum()
    assert area > 500.0, (half, area)



BOSS_SLOPE = 40.0   # 刷る向きで鉛直から 50° を越える下向きの面（法線の z < −cos 40°）はサポートが要る


def boss_overhangs(half, deg):
    """底板を留める殻のボスのうち、殻の空洞に出ている所の、刷る向きで 50° を越えて下を向く面の面積（ボスごと・mm²）。"""
    cavity = g.solid_from_planes(g.inner_planes(half, deg), g.inside_point(half, deg))
    P = Rot(180, 0, 0) * g.to_desk(half, deg).inverse()        # print_pose("body") と同じ回し方（上げる分は向きに効かない）
    out = []
    for i in range(len(g.base_screws(half, deg))):
        b = P * (g.base_boss(half, deg, i, 300.0) & cavity)
        out.append(sum(f.area for f in b.faces() if f.normal_at(f.center()).Z < -math.cos(math.radians(BOSS_SLOPE)) - 1e-6))
    return out


@pytest.mark.slow
@pytest.mark.parametrize("deg", DEGS)
@pytest.mark.parametrize("half", HALVES)
def test_the_base_bosses_print_without_support(half, deg):
    """殻はキーの面を下に刷るので、底板を留めるボスは刷る向きで上から下へ伸びる柱になる。どの面も 50° を越えて下を向かない
    （以前の机の向きの円錐の頭は、24 本とも宙から刷り始めていた・2026-12-17 の独立の見直し・open-gaps #62）。"""
    assert max(boss_overhangs(half, deg)) < 0.01, (half, deg, boss_overhangs(half, deg))


@pytest.mark.slow
def test_the_boss_overhang_check_notices_a_flat_top(monkeypatch):
    flat = lambda half, deg, screw: Pos(0, 0, S.BASE_PAD[1] + S.BASE_BOSS_H - 100) * Box(400, 400, 200)   # 机に平らな頭
    monkeypatch.setattr(g, "base_boss_cut", flat)
    assert max(boss_overhangs("left", 28.0)) > 10.0


BODY_STRAY_MAX = 150.0  # 座の外の下向きの面の上限（mm²）。2026-12-17 に 105〜108（USB・スイッチの口とインサートの下穴の天井。
                        # 幅 3〜13 の橋）。ボス 4 本が宙に浮くと 1 体で 100〜290 増える


def body_stray_overhang(half, deg, tmp_path):
    """刷る向きの体で、ベッドから 3 より上の、50° を越えて下を向く面のうち、サポートを付けると決めた所（右: 玉のカップの耳の
    座・左: 角の基板の柱と窪み。どれも組むと部品が当たる面・open-gaps #62）の外にある面積（mm²）。"""
    R = Rot(180, 0, 0) * g.to_desk(half, deg).inverse()
    body = R * g.body_part(half, deg)
    dz = -body.bounding_box().min.Z
    f = tmp_path / f"{half}{deg:g}.stl"
    export_stl(Pos(0, 0, dz) * body, str(f))
    m = trimesh.load(str(f))
    L = g.to_desk(half, deg)
    seat = g.cup_seat(deg) if half == "right" else L * (g.pod_location(deg) * (g.pod_posts() + g.pod_cuts()))
    bb = (R * seat).bounding_box()
    lo = np.array((bb.min.X, bb.min.Y, bb.min.Z + dz)) - 1.0
    hi = np.array((bb.max.X, bb.max.Y, bb.max.Z + dz)) + 1.0
    c = m.triangles_center
    down = (m.face_normals[:, 2] < -math.cos(math.radians(BOSS_SLOPE)) - 1e-6) & (c[:, 2] > 3.0)
    inside = ((c >= lo) & (c <= hi)).all(axis=1)
    return float(m.area_faces[down & ~inside].sum())


@pytest.mark.slow
@pytest.mark.parametrize("deg", DEGS)
@pytest.mark.parametrize("half", HALVES)
def test_the_body_needs_support_only_at_the_known_seats(half, deg, tmp_path):
    """体（キーの面を下に刷る）で宙から始まる所は、プレートの棚（ベッドから 3 以内）と台の下の座（玉のカップの耳の座・角の基板の柱の端）だけ。ほかは橋だけ。
    ボスの頭が宙に浮いていたのを形の検査が見ていなかった（2026-12-17・#62）ので、体の全体で見る。"""
    a = body_stray_overhang(half, deg, tmp_path)
    assert a < BODY_STRAY_MAX, (half, deg, a)


@pytest.mark.slow
def test_the_body_support_check_notices_floating_bosses(monkeypatch, tmp_path):
    flat = lambda half, deg, screw: Pos(0, 0, S.BASE_PAD[1] + S.BASE_BOSS_H - 100) * Box(400, 400, 200)
    monkeypatch.setattr(g, "base_boss_cut", flat)
    assert body_stray_overhang("left", 28.0, tmp_path) > BODY_STRAY_MAX


# 工具の道: 玉の受けの耳と角の基板のねじを、体の下の口から先の丸い六角レンチで回せる（open-gaps #53）
TOOL_TILT_MAX = 25.0      # 先の丸い六角レンチ（対辺 1.5）を傾けて回せる上限（°。Klein BLM15・Teng 3908015BL・Bondhus の製品ページ）
TOOL_ROOM = 2.0           # レンチの軸の芯から殻の内面までの下限（対辺 1.5 の軸の半径 0.9 ＋ 余裕）


def tool_tilts(half, deg):
    """ねじごとの、頭から体の下の口まで殻の内面に TOOL_ROOM 以上離れて真っすぐ通せる、ねじの軸からの最小の傾き（°・無ければ inf）。
    殻は凸なので、両端（頭と口）が離れていれば途中も離れている。"""
    eq, desk = g.inner_planes(half, deg), g._is_desk(g.planes(half, deg))
    assert desk.any()
    walls = eq[~desk]
    n = np.array(g.hand.corner(half, deg)[1])
    if half == "right":
        heads = [np.array(i["pos"]) - n * S.TB_FLANGE_T for i in g.tb.body_insert_points(g.tb.P(deg=deg))]
    else:
        heads = [np.array(tuple((g.pod_location(deg) * Pos(x, y, g.pg.PCB_TOP - S.PCB_T)).position)) for x, y in g.pg.holes()]
    axis = -np.array(g.desk_dir(half, deg, tuple(n)))
    u = np.cross(axis, (1.0, 0.0, 0.0))
    u /= np.linalg.norm(u)
    v = np.cross(axis, u)
    out = []
    for h in heads:
        p, best = np.array(g.desk_point(half, deg, tuple(h))), math.inf
        for t in range(0, 61):
            for f in range(0, 360, 10):
                a, b = math.radians(t), math.radians(f)
                d = math.cos(a) * axis + math.sin(a) * (math.cos(b) * u + math.sin(b) * v)
                if d[2] < -0.05 and -(walls[:, :3] @ (p + d * (p[2] - S.BASE_T) / -d[2]) + walls[:, 3]).max() >= TOOL_ROOM:
                    best = min(best, t)
            if best < math.inf:
                break
        out.append(best)
    return out


@pytest.mark.parametrize("half, deg", [(h, d) if (h, d) != ("right", 50.0) else pytest.param(
    h, d, marks=pytest.mark.xfail(strict=True, reason="右 50° は 1 本が上限を越える（open-gaps #53）"))
    for h in HALVES for d in DEGS])
def test_a_ball_end_key_reaches_the_thumb_part_screws(half, deg):
    tilts = tool_tilts(half, deg)
    assert len(tilts) == 3 and max(tilts) <= TOOL_TILT_MAX, (half, deg, tilts)


def test_the_tool_check_notices_a_part_against_the_wall(monkeypatch):
    # 故意に壊す: 殻はそのまま、玉だけ内側の壁へ 32 mm 寄せる
    g.h_low("right", 28.0)
    pl, inn = g.planes("right", 28.0), g.inner_planes("right", 28.0)
    monkeypatch.setattr(g, "planes", lambda *_: pl)
    monkeypatch.setattr(g, "inner_planes", lambda *_: inn)
    monkeypatch.setattr(S, "FRONT_AT", {**S.FRONT_AT, "right": (S.FRONT_AT["right"][0] + 32.0, S.FRONT_AT["right"][1])})
    assert max(tool_tilts("right", 28.0)) > TOOL_TILT_MAX


# ---------------------------------------------------------------------------
# 線の長さ: 道（gen_case.cable_route）＋余り 20 が、買う線の長さに収まる
# ---------------------------------------------------------------------------

CABLE_SPARE = 20.0      # 挿し抜きと組むときに引き出す分


def cable_problems():
    out = []
    for half, have in (("left", S.POD_CABLE_L), ("right", S.TB_CABLE_L)):
        for deg in S.SHELL_DEGS:
            need = g.cable_length(half, deg) + CABLE_SPARE
            if need > have:
                out.append(f"{half} {deg:g}°: 要る {need:.1f} > 線 {have:g}")
    return out


def test_the_cables_reach():
    assert not cable_problems()


def test_the_cable_check_notices_a_short_cable(monkeypatch):
    monkeypatch.setattr(S, "POD_CABLE_L", 60.0)
    assert any(p.startswith("left") for p in cable_problems())



# ---------------------------------------------------------------------------
# 角の基板のねじ: 板を抜けてインサートに掛かり、下穴の底に当たらない。下穴は面の外へ抜けない
# ---------------------------------------------------------------------------

def pod_screw_problems():
    import pod_geom as pg

    bad = []
    bite = S.POD_SCREW_L - S.PCB_T                 # インサートに入る長さ
    post = (-S.POD_TOP_T + 0.5) - pg.PCB_TOP       # 柱の高さ（面の壁の内面から基板の上面まで・gen_case.pod_posts）
    if bite < 2.0:
        bad.append(f"インサートに {bite:.1f} しか掛からない")
    if bite > S.POD_INSERT_DEPTH - 0.3:
        bad.append(f"ねじの先 {bite:.1f} が下穴 {S.POD_INSERT_DEPTH} の底に当たる")
    if S.POD_INSERT_DEPTH > post + S.POD_TOP_T - 0.8:
        bad.append(f"下穴 {S.POD_INSERT_DEPTH} が面の外面まで 0.8 残らない（柱 {post:.1f}＋壁 {S.POD_TOP_T}）")
    if S.POD_INSERT_DEPTH < S.TB_INSERT_L:
        bad.append("下穴がインサートより浅い")
    return bad


def test_the_pod_screws_bite_and_stay_inside():
    assert not pod_screw_problems()


def test_the_pod_screw_check_notices_a_long_screw(monkeypatch):
    monkeypatch.setattr(S, "POD_SCREW_L", 8.0)
    assert pod_screw_problems()


# ---------------------------------------------------------------------------
# 斜面の下の部品が殻の中に収まる（決定記録 2026-12-23-thumb-front）
# ---------------------------------------------------------------------------

def wall_left(half, deg):
    """斜面の下の親指の部品を通す逃げ（右はカップの形・左は角の基板の窓）から、殻の外の面（斜面と机のほか）までの最短の距離
    ＝残る肉の厚み（mm）。外形が部品を包まないと、横や前の壁に穴が開く（2026-12-17 に最初の 3D の絵で見つけた。干渉の検査は
    穴を見ない）。以前は抜けた所の斜面からの深さで見ていて、50° の横の壁の 4×11 mm の穴に気づかなかった（2026-12-23）。"""
    _, n, _ = g.hand.corner(half, deg)
    slope = np.array(g.desk_dir(half, deg, n))
    cut = g.to_desk(half, deg) * (g.tb.body_cutout(g.tb.P(deg=deg)) if half == "right" else g.pod_location(deg) * g.pod_cuts())
    faces = [(f, np.array(tuple(f.normal_at()))) for f in g.outer(half, deg).faces()]
    walls = [f for f, m in faces if m @ slope < 0.9999 and m[2] > -0.9999]
    assert len(walls) <= len(faces) - 2, (half, deg, "斜面か机の面が見つからない")
    return min(f.distance_to(cut) for f in walls)


@pytest.mark.slow
@pytest.mark.parametrize("half", HALVES)
@pytest.mark.parametrize("deg", DEGS)
def test_the_thumb_parts_open_the_shell_only_at_the_front(half, deg):
    """逃げが殻を抜けるのは手前の斜面の窓だけで、ほかの壁には厚み CASE_WALL が丸ごと残る。"""
    t = wall_left(half, deg)
    assert t >= S.CASE_WALL - 0.05, f"{half} {deg}°: 斜面のほかの壁に残る肉 {t:.2f} mm"


@pytest.mark.slow
def test_the_window_check_notices_parts_outside_the_shell(monkeypatch):
    # 故意に壊す: 内側の壁の深さと手前の壁を部品から決めないと、右のカップの逃げが壁を抜ける
    monkeypatch.setattr(g, "front_out", lambda deg: (34.0, 20.0))
    monkeypatch.setattr(g, "_h_cache", {})       # 外の縁の高さの記憶を、壊した形で汚さない
    assert wall_left("right", 50.0) < S.TB_MIN_WALL


@pytest.mark.slow
def test_the_wall_check_notices_a_corner_cut_too_deep(monkeypatch):
    g.h_low("right", 28.0)
    monkeypatch.setattr(S, "FRONT_CORNER", S.FRONT_CORNER + 5.0)     # 角を落とす面が玉のカップへ食い込む
    assert wall_left("right", 28.0) < S.CASE_WALL - 0.05


CUP_DOWN = (0.3, 1.0, 2.0, 4.0, 8.0, 15.0, 30.0, 50.0, 70.0)      # カップを体の底から出す途中の位置（机へ真下・mm）


def cup_path_hits(deg):
    """空の殻からカップ（センサー基板なし）を真下へ抜く途中の、殻との重なり（mm³）の最大。最後は殻の底を出た所まで。"""
    p = g.tb.P(deg=deg)
    cup = g.to_desk("right", deg) * g.tb.to_body(g.tb.cup(p), p)
    body = g.body_part("right", deg)
    out = 0.0
    for t in (*CUP_DOWN, cup.bounding_box().max.Z):
        x = body & (g.Pos(0, 0, -t) * cup)
        out = max(out, 0.0 if x is None else sum(s.volume for s in x.solids()))
    return out


@pytest.mark.slow
@pytest.mark.parametrize("deg", DEGS)
def test_the_cup_goes_in_from_inside(deg):
    assert cup_path_hits(deg) < TOUCH


@pytest.mark.slow
def test_the_cup_path_check_notices_a_blocked_way(monkeypatch):
    body = g.body_part("right", 28.0)
    p = g.tb.P(deg=28.0)
    cup = (g.to_desk("right", 28.0) * g.tb.to_body(g.tb.cup(p), p)).bounding_box()
    stop = g.Pos(cup.center().X, cup.center().Y, cup.min.Z - 3.0) * Cylinder(10.0, 2.0)
    monkeypatch.setattr(g, "body_part", lambda half, deg: body + stop)      # カップの下に張り出し
    assert cup_path_hits(28.0) > TOUCH
