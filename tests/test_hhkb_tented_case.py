"""hhkb_tented のケース（projects/hhkb_tented/tools/gen_case.py）。

生成した立体そのものを、外の事実と突き合わせる:
- 本体基板の FFC の口の位置: HHKB の発注した板を KiCad で読んだ写し（tests/fixtures/hhkb_jdb.json）
- 電池の箱: データシートと利用者の実測（spec.BATT_BOX）
各検査の下に、値を壊すと落ちる検査を置く（CLAUDE.md 検証の作法 2）。
"""

import json
import re
import sys

import numpy as np
import pytest

from conftest import ROOT

sys.path.insert(0, str(ROOT / "projects" / "hhkb_tented" / "tools"))
import gen_case as g  # noqa: E402
import render_case as r  # noqa: E402

S = g.S
HALVES = tuple(S.PIECES)
JDB = json.loads((ROOT / "tests" / "fixtures" / "hhkb_jdb.json").read_text())["boards"]
FFC_SLACK = S.FFC_SLACK
TOUCH = 0.05        # 体積 mm³ 以下を「当たっていない」とみなす（面の接しの数値の揺れ）


# 仮部品どうしでも当たってはいけない組（基板と裏の部品のように接して当然の組は入れない）
MOCK_PAIRS = ({"battery", "db"}, {"ball", "cup"}, {"battery", "xiao"}, {"battery", "ffc"},
              # 左の翼: 差し込む側・口とソケット・ネジの頭、エンコーダ・ホイール・押し棒・タクトとスイッチの胴・ソケット・
              # ネジの頭、線と本体基板の裏
              {"pod_plug", "pod_sockets"}, {"pod_plug", "pod_screws"}, {"pod_conn", "pod_sockets"},
              {"pod_conn", "pod_screws"}, {"encoder", "pod_switches"}, {"encoder", "pod_screws"},
              {"encoder", "pod_sockets"}, {"wheel", "pod_switches"}, {"wheel", "pod_screws"}, {"wheel", "pod_pcb"},
              {"wheel", "pod_sockets"}, {"plunger", "pod_switches"}, {"plunger", "encoder"},
              {"mid_switch", "encoder"}, {"mid_switch", "pod_switches"}, {"mid_switch", "pod_sockets"},
              {"pod_plug", "pod_pcb"}, {"cable", "pod_sockets"}, {"cable", "pod_screws"},
              {"cable", "sockets"}, {"cable", "ffc"}, {"cable", "db"},
              {"cable", "pcb"}, {"cable", "battery"}, {"pod_plug", "pcb"}, {"pod_plug", "sockets"},
              # 子基板の口 J_ACC に挿したプラグと線の逃げ: FFC の脇・電池の端・ソケットの下を通る。翼の線はここへ挿さる
              {"plug", "ffc"}, {"plug", "battery"}, {"plug", "sockets"}, {"plug", "cable"})


def overlaps(half):
    """{(a, b): 重なりの体積 mm³}。刷る部品と仮部品の組み合わせ全部（体の座標）。"""
    parts = {"body": g.body_part(half), "plate": g.plate_part(half), "lid": g.lid_part(half)}
    if half == "right":
        parts["wing"] = g.tb_wing()
    else:
        parts["wing"], parts["wing_lid"] = g.pod_wing(), g.pod_lid()
    m = r.mocks(half)
    m.pop("caps")
    out = {}
    names = list(parts) + list(m)
    solids = {**parts, **m}
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            if a in m and b in m and {a, b} not in MOCK_PAIRS:
                continue        # 仮部品どうし（基板と裏の部品は接して当然）
            try:
                v = (solids[a] & solids[b]).volume
            except Exception:   # 失敗した演算は当たりに数える（見えないことを合格にしない）
                v = float("inf")
            out[(a, b)] = v
    return out


@pytest.mark.slow
@pytest.mark.parametrize("half", HALVES)
def test_nothing_interferes(half):
    bad = {k: round(v, 2) for k, v in overlaps(half).items() if v > TOUCH}
    assert not bad, f"{half}: 重なり {bad}"


@pytest.mark.slow
def test_the_interference_check_notices_a_boss_under_the_board(monkeypatch):
    # プレートを留めるボスを基板の縁の内側へ（49.0 → 基板の縁 48.7 を越える）
    monkeypatch.setattr(S, "CASE_SCREW_Y", 47.0)
    bad = {k for k, v in overlaps("left").items() if v > TOUCH}
    assert ("body", "sockets") in bad or ("body", "pcb") in bad


@pytest.mark.slow
def test_the_interference_check_notices_a_low_spine(monkeypatch):
    monkeypatch.setattr(S, "SPINE_TOP_IN", 5.0)      # 電池 16.8 が入らない天井
    bad = {k for k, v in overlaps("right").items() if v > TOUCH}
    assert ("body", "battery") in bad or ("lid", "battery") in bad


@pytest.mark.slow
def test_the_interference_check_notices_a_tight_ball_opening(monkeypatch):
    # 玉が抜ける穴を玉より細く。ケースと玉の受けが同じ spec を読んでいないと、これが効かない（実際に起きた）
    assert g.S is g.tb.S
    monkeypatch.setattr(S, "TB_BALL_OPENING_GAP", -0.5)
    assert overlaps("right")[("wing", "ball")] > TOUCH


def ffc_offsets():
    """{半分: ケースの子基板の FFC の口（J_MAIN）の x − 本体基板の J_DB の x}（キー領域の中心 KiCad x 150 が原点）。"""
    return {h: g.ffc_x(h) - (JDB[h]["x"] - 150.0) for h in HALVES}


def test_the_main_board_connector_in_spec_is_the_ordered_board():
    """spec.MAIN_JDB_KICAD（ケースが子基板をそろえる先）が HHKB の発注した板の写しと同じ。"""
    for h in HALVES:
        assert S.MAIN_JDB_KICAD[h] == (JDB[h]["x"], JDB[h]["y"]), h


def test_the_ffc_reaches_the_main_board_connector():
    """同じ子基板を左右どちらに置いても、FFC の口が本体基板の口から FFC_SLACK 以内。"""
    off = ffc_offsets()
    print("FFC の口のずれ:", {h: round(v, 2) for h, v in off.items()})
    assert all(abs(v) <= FFC_SLACK for v in off.values()), off


def test_the_ffc_check_notices_a_daughterboard_pushed_off(monkeypatch):
    # 内側の壁から 5mm 離せと言うと、右の子基板は J_DB から外へ押し出される
    monkeypatch.setattr(S, "DB_FROM_INNER_WALL", 5.0)
    assert abs(ffc_offsets()["right"]) > FFC_SLACK


def test_the_antenna_is_kept_away_from_the_battery():
    """両方の半分で、アンテナの禁止域（板のファイルの ANTENNA_KEEPOUT）の縁から電池の箱まで 10mm 以上。"""
    got = {h: round(g.antenna_to_battery(h), 2) for h in HALVES}
    print("アンテナと電池:", got)
    assert all(v >= S.ANTENNA_TO_BATTERY_MIN for v in got.values()), got


def test_the_antenna_check_notices_a_long_battery_box(monkeypatch):
    monkeypatch.setattr(S, "BATT_BOX", (125.0, 16.6, 16.8))
    assert g.antenna_to_battery("left") < S.ANTENNA_TO_BATTERY_MIN


def test_the_antenna_is_read_from_the_board_file():
    """禁止域はチップ（XIAO の中心から USB と反対へ）の周りにあり、左右で同じ子基板の同じ所（XIAO からの相対）。"""
    for h in HALVES:
        a = g.antenna_rect(h)
        assert a[2] - a[0] > 4.0 and a[3] - a[1] > 4.0, (h, a)
        assert abs((a[0] + a[2]) / 2 - g.xiao_x(h) + 1.8) < 0.05, (h, a, g.xiao_x(h))


def test_the_spine_holds_the_battery_and_the_daughterboard():
    """電池と子基板がコブの内側に収まり、互いに重ならない（平面で）。子基板は内側の壁から DB_FROM_INNER_WALL 以上。"""
    for h in HALVES:
        L = g.spine_layout(h)
        sp, b, d = L["spine"], L["battery"], L["db"]
        for name, box in (("battery", b), ("db", d)):
            assert sp[0] <= box[0] and box[3] <= sp[3] and sp[1] <= box[1] and box[4] <= sp[4], (h, name)
            assert box[5] <= sp[5], (h, name, "天井")
        assert b[3] <= d[0] or d[3] <= b[0], (h, "電池と子基板が x で重なる")
        inner = sp[3] - d[3] if h == "left" else d[0] - sp[0]
        assert inner >= S.DB_FROM_INNER_WALL - 1e-6, (h, inner)


def test_the_spine_check_notices_a_wide_board(monkeypatch):
    # 子基板が 30mm 広かったら（左右のどちらかのコブに入らない）
    real = g.db_board()
    wide = {**real, "outline": (real["outline"][0] - 30.0, *real["outline"][1:])}
    monkeypatch.setattr(g, "db_board", lambda path=None: wide)
    with pytest.raises(AssertionError):
        test_the_spine_holds_the_battery_and_the_daughterboard()


@pytest.mark.slow
@pytest.mark.parametrize("half", HALVES)
def test_the_accessory_plug_has_room(half):
    """J_ACC に挿したプラグと線の逃げ（gen_case.plug_boxes）を、体・蓋が塞がない（右の古い板は本体基板の高さで
    止めた通り道の天井にプラグの頂が 0.55 かかっていた）。"""
    plug = g.plug_part(half)
    hits = {n: (p & plug).volume for n, p in (("body", g.body_part(half)), ("lid", g.lid_part(half)))}
    assert all(v <= TOUCH for v in hits.values()), (half, hits)


@pytest.mark.slow
def test_the_plug_check_notices_a_low_board(monkeypatch):
    # 子基板を床へ近づけると、プラグが床に当たる
    monkeypatch.setattr(S, "DB_BOSS_H", 2.0)
    assert (g.body_part("left") & g.plug_part("left")).volume > TOUCH


def resting(half, deg, drop):
    """体を台の上に置いた姿で、体を机の向きに drop 下げたときの台との重なり（mm³）。"""
    body = g.Pos(0, 0, -drop) * (g.body_to_desk(half, deg) * g.body_part(half))
    return (body & g.tent_part(half, deg)).volume


@pytest.mark.slow
@pytest.mark.parametrize("deg", S.TENT_SET)
@pytest.mark.parametrize("half", HALVES)
def test_the_body_rests_on_the_stand(half, deg):
    """台と体は重ならず（置ける）、0.3 下げると重なる（浮いていない＝台が受けている）。"""
    assert resting(half, deg, 0.0) <= TOUCH
    assert resting(half, deg, 0.3) > 1.0


@pytest.mark.slow
def test_the_rest_check_notices_a_floating_body(monkeypatch):
    # 台の縁を 1mm 低く作ると、体は 1mm 浮く → 0.3 下げても台に届かない
    monkeypatch.setattr(g, "tent_part", lambda h, d, f=g.tent_part: g.Pos(0, 0, -1.0) * f(h, d))
    assert resting("left", S.TENT_DEG, 0.3) <= 1.0


def test_the_stand_has_a_lip_on_the_outer_edge():
    """傾けると体は外へ滑ろうとする。外の縁の下につばがあること（台の断面の外形で）。"""
    for h in HALVES:
        for deg in S.TENT_SET:
            outline, hole = g.tent_profile(h, deg)
            assert outline[1][1] > outline[0][1] and outline[2][1] > 0, (h, deg)
            assert hole is not None, (h, deg, "台がくり抜かれていない（刷る量と時間）")


def lowest_under(half, deg):
    """台に載せた姿で、体の下へ出る物（右はカップをシム最大で組んだ逃げの全体）のいちばん下の高さ（机から）。"""
    L = g.body_to_desk(half, deg)
    return (L * g.tb.body_cutout()).bounding_box().min.Z


CUP_TO_DESK_MIN = 3.0   # 机の上の紙・布の厚みと、打鍵で台がわずかに沈む分


@pytest.mark.parametrize("deg", S.TENT_SET)
def test_the_hanging_cup_clears_the_desk(deg):
    assert lowest_under("right", deg) >= CUP_TO_DESK_MIN, lowest_under("right", deg)


def test_the_desk_check_notices_a_flat_keyboard():
    # 傾けない（0°）と、カップは体の底より 40mm 下へ出るので机にめり込む
    assert lowest_under("right", 0.0) < CUP_TO_DESK_MIN


def wing_insert_walls(wing=None):
    """翼の、カップの耳のインサート 3 個の周りの肉（下穴の周り 1.2 の輪のうち、翼にある割合）。"""
    wing = wing or g.tb_wing()
    out = []
    for q in g.tb.body_insert_points():
        a, pos = np.array(q["axis"]), np.array(q["pos"])
        depth = q["hole_depth"]
        mid = pos + a * depth / 2
        ring = g.Cylinder(q["hole_d"] / 2 + 1.2, depth) - g.Cylinder(q["hole_d"] / 2 + 0.05, depth + 1)
        pl = g.Plane(origin=tuple(mid), z_dir=tuple(a))
        ring = pl.location * ring
        out.append((wing & ring).volume / ring.volume)
    return out


@pytest.mark.slow
def test_the_cup_ears_screw_into_the_wing():
    """カップの耳の 3 本のネジは翼のインサートへ。インサートの周りに肉が全部ある（翼を体から別の部品にしたとき、
    座面が体の底だった頃の前提が消えた。2026-12-15）。"""
    walls = wing_insert_walls()
    assert min(walls) >= 0.98, walls


@pytest.mark.slow
def test_the_ear_check_notices_a_wing_cut_short():
    cut = g.tb_wing() - g.box(-1000, -1000, -1000, g.tb.P().center[0], 1000, 1000)
    assert min(wing_insert_walls(cut)) < 0.98


@pytest.mark.slow
def test_the_wing_meets_the_body_on_a_wide_face():
    """翼は体の内側の外面に面で当たる（ネジ 2 本で引き寄せる）。当たる面が 500mm² 以上・ネジの穴の周りが翼の中。"""
    x0 = g.body_rect("right")[0]
    face = g.tb_wing() & g.box(x0 - 0.1, -1000, -1000, x0, 1000, 1000)
    assert face.volume / 0.1 >= 500.0, face.volume / 0.1
    for y, z in S.TB_WING_SCREWS:
        probe = g.Pos(x0 - 2.0, y, z) * g.Box(4.0, S.M2_INSERT_D + 2.4, S.M2_INSERT_D + 2.4)
        assert (g.tb_wing() & probe).volume >= 0.7 * probe.volume, (y, z)


@pytest.mark.slow
@pytest.mark.parametrize("half", HALVES)
def test_the_body_lies_flat_on_the_bed(half):
    """体の底面より下に何も無い。"""
    assert g.body_part(half).bounding_box().min.Z >= g.BODY_BOTTOM - 1e-3


def test_the_daughterboard_bosses_sit_on_the_board_holes():
    """ボスは子基板の外形の中で、発注する板のファイルの穴の数（3）だけ、左右とも同じ子基板の同じ穴の下にある。"""
    for h in HALVES:
        holes = g.db_holes(h)
        assert len(holes) == 3, (h, holes)
        d = g.spine_layout(h)["db"]
        for x, y in holes:
            assert d[0] + 2 < x < d[3] - 2 and d[1] + 2 < y < d[4] - 2, (h, x, y)
    rel = {h: sorted((round(x - g.ffc_x(h), 3), round(y, 3)) for x, y in g.db_holes(h)) for h in HALVES}
    assert rel["left"] == rel["right"], rel


def test_the_boss_check_notices_a_hole_off_the_board(monkeypatch):
    real = g.db_board()
    moved = {**real, "holes": [(real["outline"][0] + 1.0, real["holes"][0][1])] + real["holes"][1:]}
    monkeypatch.setattr(g, "db_board", lambda path=None: moved)
    with pytest.raises(AssertionError):
        test_the_daughterboard_bosses_sit_on_the_board_holes()


def test_the_insert_holes_keep_clear_of_the_magnets():
    """床の中で、子基板のインサートの下穴と磁石の穴が平面で重ならない（上下 0.2mm まで寄った）。"""
    for h in HALVES:
        for hx, hy in g.db_holes(h):
            for mx, my in g.magnet_points(h):
                assert ((hx - mx) ** 2 + (hy - my) ** 2) ** 0.5 > (S.M2_INSERT_D + S.MAGNET[0]) / 2 + 1.2, (h, hx, mx)


@pytest.mark.slow
@pytest.mark.parametrize("deg", S.TENT_SET)
def test_the_left_wing_is_off_the_stand(deg):
    """左の翼と蓋は傾けの台に当たらない（翼は体の内側の壁の外。台は体の底の幅だけ。内側が上がるので翼は台の上へ浮く）。"""
    L = g.body_to_desk("left", deg)
    t = g.tent_part("left", deg)
    hits = {"wing": (t & (L * g.pod_wing())).volume, "lid": (t & (L * g.pod_lid())).volume}
    assert all(v <= TOUCH for v in hits.values()), hits


@pytest.mark.slow
def test_the_stand_check_notices_a_wing_hanging_low(monkeypatch):
    real = g.pod_wing
    monkeypatch.setattr(g, "pod_wing", lambda: real() + g.box(g.pod_geom.body_x1() - 30, -60, g.BODY_BOTTOM - 8,
                                                             g.pod_geom.body_x1() + 5, -40, g.BODY_BOTTOM + 1))
    L = g.body_to_desk("left", S.TENT_DEG)
    assert (g.tent_part("left", S.TENT_DEG) & (L * g.pod_wing())).volume > TOUCH


@pytest.mark.slow
@pytest.mark.parametrize("deg", S.TENT_SET)
@pytest.mark.parametrize("half", HALVES)
def test_the_palm_rest_continues_the_plate(half, deg):
    """手のひらの台の上面の外側の縁が、台に載せた体のプレートの面の延長（＋PALM_RISE）にある。"""
    x0, _, x1, _ = g.body_rect(half)
    edge = x0 if half == "left" else x1
    L = g.body_to_desk(half, deg)
    plate_edge = (L * g.Pos(edge, 0, 0)).position          # プレートの面（体の座標 z=0）の外側の縁
    t = g.math.radians(deg)
    want = plate_edge.Z - (plate_edge.X - edge) * g.math.tan(t) * (1 if half == "left" else -1) \
        + S.PALM_RISE / g.math.cos(t)
    palm = g.palm_part(half, deg)
    # 外側の縁の真上を上から突いた高さ
    bb = palm.bounding_box()
    probe = g.Pos(edge + (0.5 if half == "left" else -0.5), (bb.min.Y + bb.max.Y) / 2, 0) * g.Box(0.2, 0.2, 400)
    got = (palm & probe).bounding_box().max.Z
    assert abs(got - want) < 0.5, (got, want)


@pytest.mark.slow
@pytest.mark.parametrize("deg", S.TENT_SET)
def test_the_palm_rest_example_clears_the_cup(deg):
    L = g.body_to_desk("right", deg)
    assert (g.palm_part("right", deg) & (L * g.tb.body_cutout())).volume <= TOUCH


@pytest.mark.slow
@pytest.mark.parametrize("half", HALVES)
def test_the_palm_rest_can_slide_up_to_the_body(half):
    """手のひらの台を体の手前の縁まで寄せても、玉の受け・左の翼・体・台のどれにも当たらない。"""
    deg = S.TENT_DEG
    L = g.body_to_desk(half, deg)
    palm = g.palm_part(half, deg)
    gap = g.body_rect(half)[1] - palm.bounding_box().max.Y
    palm = g.Pos(0, gap - 0.5, 0) * palm
    others = [L * g.body_part(half), g.tent_part(half, deg)] + (
        [L * g.tb.body_cutout(), L * g.tb_wing()] if half == "right" else [L * g.pod_wing(), L * g.pod_lid()])
    assert all((palm & o).volume <= TOUCH for o in others)


def test_the_ffc_mock_starts_at_the_ordered_connector():
    for h in HALVES:
        x, y = r.FFC_FROM[h]
        assert abs(x - (JDB[h]["x"] - 150.0)) < 1e-3 and abs(y + (JDB[h]["y"] - 100.0)) < 1e-3, h


def wing_head_hits(half="right"):
    """翼を留めるネジ（M2 なべ: 頭 φ3.8 × 1.6）の頭を、ざぐりの底に置いた仮部品が、本体基板・裏の部品・プレートに当たる体積。
    左は右の鏡（内側の壁が +x）。"""
    sg = -1 if half == "right" else 1
    xl = sg * (g.plate_dims(half)[0] / 2 + S.CASE_GAP - S.LEDGE_W)
    m = r.mocks(half)
    heads = None
    for y, z in (S.TB_WING_SCREWS if half == "right" else S.POD_WING_SCREWS):
        h = g.Pos(xl + sg * (g.WING_HEAD_SINK - 0.8), y, z) * g.Rot(0, 90, 0) * g.Cylinder(1.9, 1.6)
        heads = h if heads is None else heads + h
    return {"pcb": (heads & m["pcb"]).volume, "sockets": (heads & m["sockets"]).volume,
            "plate": (heads & g.plate_part(half)).volume, "body": (heads & g.body_part(half)).volume}


@pytest.mark.slow
@pytest.mark.parametrize("half", HALVES)
def test_the_wing_screw_heads_have_room(half):
    hits = wing_head_hits(half)
    assert all(v <= TOUCH for v in hits.values()), hits


@pytest.mark.slow
@pytest.mark.parametrize("half", HALVES)
def test_the_head_check_notices_a_shallow_counterbore(monkeypatch, half):
    monkeypatch.setattr(g, "WING_HEAD_SINK", 0.0)
    assert wing_head_hits(half)["pcb"] > TOUCH


@pytest.mark.slow
@pytest.mark.parametrize("deg", S.TENT_SET)
def test_the_sensor_cable_clears_the_stand_and_the_wing(deg):
    """線の道（tb_cable）を、傾けの台と翼のどちらも塞がない（翼の溝とトンネルが線を通す）。"""
    c = g.tb_cable()
    L = g.body_to_desk("right", deg)
    hits = {"tent": (g.tent_part("right", deg) & (L * c)).volume, "wing": (g.tb_wing() & c).volume}
    assert all(v <= TOUCH for v in hits.values()), hits


@pytest.mark.slow
def test_the_cable_check_notices_a_wing_without_the_slot(monkeypatch):
    monkeypatch.setattr(g, "wire_slot", lambda: g.box(0, 0, 0, 0.1, 0.1, 0.1))
    assert (g.tb_wing() & g.tb_cable()).volume > TOUCH


def support_shares(deg, polar=None, az=None, push=0.0, side=None, p=None):
    """傾けた右の体で、玉にかかる力を 3 つの支持球が受け持つ割合（静的なつり合い・カップの座標）。
    力 = 重さ（机の下向き）＋親指が軸に沿って押し込む力 push（重さの倍数）＋その摩擦 0.5 × push の横向き side（方位°）。"""
    p = p or g.tb.P()
    polar = polar or S.TB_SUPPORT_POLAR_DEG
    az = az or S.TB_SUPPORT_AZ_DEG
    n = np.array([g.tb.unit(po, a) for po, a in zip(polar, az, strict=True)]).T
    # 右の体は内側（−x）が上がる。体の座標で見た重力は +x へ傾く（body_to_desk の向きと同じ）
    L = g.body_to_desk("right", deg).inverse()
    down = (L * g.Pos(0, 0, -1)).position - (L * g.Pos(0, 0, 0)).position
    gb = np.array([down.X, down.Y, down.Z])
    assert abs(gb[0] - g.math.sin(g.math.radians(deg))) < 1e-6
    R = np.array([g.tb._rotate(p, e) for e in ((1, 0, 0), (0, 1, 0), (0, 0, 1))]).T   # カップ → 体
    F = R.T @ gb + push * np.array([0.0, 0.0, -1.0])
    if side is not None:
        F = F + 0.5 * push * np.array([g.math.cos(g.math.radians(side)), g.math.sin(g.math.radians(side)), 0.0])
    f = np.linalg.solve(n, F)
    return f / f.sum()


@pytest.mark.parametrize("deg", S.TENT_SET)
def test_every_support_carries_the_ball_when_tilted(deg):
    """傾けても 3 点とも玉を受ける（1 点が浮くと玉がカップの内面に寄りかかり、レンズとの距離が押し方で変わる）。
    軸を親指の側へ倒したので（TB_AXIS_TILT_DEG）、重さはカップの横へ寄る。下限 8%（親指の力の揺れの分）。"""
    assert min(support_shares(deg)) >= 0.08, support_shares(deg)


@pytest.mark.parametrize("deg", S.TENT_SET)
def test_every_support_carries_the_ball_under_the_thumb(deg):
    """親指で軸に沿って重さの 1〜2 倍押し込み、摩擦（0.5）で横へ引いても 3 点とも受ける（どの向きに転がしても）。"""
    worst = min(min(support_shares(deg, push=k, side=a)) for k in (1.0, 2.0) for a in range(0, 360, 15))
    assert worst >= 0.05, worst


def test_the_support_check_notices_the_old_directions():
    # 以前の向き（真下から 45° に 3 点）のまま軸を倒すと、重さが 3 点の外へ出る
    assert min(support_shares(35.0, polar=(45.0, 45.0, 45.0))) < 0.08


def test_the_thumb_check_notices_low_supports():
    assert min(min(support_shares(28.0, polar=(60.0, 45.0, 45.0), push=k, side=a))
               for k in (1.0, 2.0) for a in range(0, 360, 15)) < 0.05


@pytest.mark.slow
@pytest.mark.parametrize("half", HALVES)
def test_every_plate_boss_is_whole(half):
    """プレートを留めるボスの肉が全部ある（左の島のくり抜きが 1 本を半分削っていた）。"""
    body = g.body_part(half)
    for x, y in g.case_screws(half):
        ring = g.cyl(x, y, g.FLOOR_TOP + 0.1, g.PLATE_BOTTOM - 0.1, S.CASE_BOSS_D) \
            - g.cyl(x, y, g.FLOOR_TOP, g.PLATE_BOTTOM, S.M2_INSERT_D + 0.2)
        assert (body & ring).volume >= 0.98 * ring.volume, (half, x, y)


def frange(a, b, step):
    n = int((b - a) // step)
    return [a + i * step for i in range(n + 1)]


@pytest.mark.slow
@pytest.mark.parametrize("half", HALVES)
def test_the_plate_ledge_runs_all_round(half):
    """プレートの縁を受ける棚が手前・奥・左右で途切れない（棚の幅の真ん中を 5mm おきに突く）。"""
    body = g.body_part(half)
    w, h = g.plate_dims(half)
    wi, hi = w / 2 + S.CASE_GAP, h / 2 + S.CASE_GAP
    m = S.LEDGE_W / 2
    z = g.PLATE_BOTTOM - 0.5
    pts = [(x, sy * (hi - m)) for x in frange(-wi + 3, wi - 3, 5) for sy in (-1, 1)] \
        + [(sx * (wi - m), y) for y in frange(-hi + 3, hi - 3, 5) for sx in (-1, 1)]
    # 左の内側の壁の、翼の線の穴（幅 POD_SLOT_W・床から 4.0）の所は、棚の柱の下が抜ける（棚の高さで突いても
    # 抜けていれば、ここに数える。3 点まで）
    yh = S.POD_WALL_HOLE_Y
    skip = [(x, y) for x, y in pts if half == "left" and x > 0 and abs(y - yh) <= S.POD_SLOT_W / 2 + 0.5]
    assert len(skip) <= 3, skip
    missing = [(round(x, 1), round(y, 1)) for x, y in pts if (x, y) not in skip and not body.is_inside(g.Vector(x, y, z))]
    assert not missing, missing


@pytest.mark.slow
@pytest.mark.parametrize("half", HALVES)
def test_the_palm_rest_reaches_past_the_hand_centre(half):
    """幅は手の中心を PALM_PAST_HAND 越えるまで（幅を切って届かなかった）。欠いた内側も 15mm 以上の奥行が残る。"""
    deg = S.TENT_DEG
    x0, _, x1, _ = g.body_rect(half)
    bb = g.palm_part(half, deg).bounding_box()
    inner = bb.max.X if half == "left" else bb.min.X
    want = g.home_x(half) + (S.PALM_PAST_HAND if half == "left" else -S.PALM_PAST_HAND)
    assert abs(inner - want) < 0.5, (inner, want)
    assert g.palm_notch(half, deg) >= 15.0


# ---------------------------------------------------------------------------
# 左の翼（決定記録 2026-12-15-left-thumb-wing）: 線の道・壁の穴・窓・柱・体への留め方
# ---------------------------------------------------------------------------

def cable_hits():
    c = g.pod_geom.cable()
    m = r.mocks("left")
    return {"body": (g.body_part("left") & c).volume, "plate": (g.plate_part("left") & c).volume,
            "wing": (g.pod_wing() & c).volume, "wing_lid": (g.pod_lid() & c).volume,
            **{k: (m[k] & c).volume for k in ("pcb", "sockets", "ffc", "db", "battery", "pod_pcb")}}


@pytest.mark.slow
def test_the_pod_cable_has_a_clear_route_to_the_daughterboard():
    """翼の口 → 翼の床へ下りる → 体の内側の壁ぎわを手前へ → 壁の穴 → 内側の壁ぎわの溝（本体基板の縁の外・棚の下）→
    本体基板の奥の縁と棚の間 → FFC の上 → 子基板の口まで、線の束（3.0 × 1.6 の角棒）を、翼・蓋・体・プレート・
    本体基板と裏の部品・FFC・子基板・電池・翼の基板のどれも塞がない。本体基板の下は床まで 1.0 しかないので通さない。"""
    hits = cable_hits()
    assert all(v <= TOUCH for v in hits.values()), hits


@pytest.mark.slow
def test_the_route_check_notices_a_missing_channel_or_wall_hole(monkeypatch):
    monkeypatch.setattr(g, "side_channel", lambda half="left": g.box(0, 0, 0, 0.1, 0.1, 0.1))
    assert cable_hits()["body"] > TOUCH
    monkeypatch.undo()
    monkeypatch.setattr(g, "pod_wall_hole", lambda: g.box(0, 0, 0, 0.1, 0.1, 0.1))
    assert cable_hits()["body"] > TOUCH


def sensor_cable_hits():
    c = g.tb_cable()
    m = r.mocks("right")
    return {"body": (g.body_part("right") & c).volume, "plate": (g.plate_part("right") & c).volume,
            **{k: (m[k] & c).volume for k in ("pcb", "sockets", "ffc", "plug", "db", "battery", "cup")}}


@pytest.mark.slow
def test_the_sensor_cable_has_a_clear_route():
    """右のセンサーの線: カップの線の溝の下 → 手前の帯 → 内側の壁ぎわの溝 → 本体基板の奥の縁と棚の間 → J_ACC の
    プラグの前まで、線の束（3.0 × 1.6）を体・プレート・本体基板と裏の部品・FFC・プラグ・子基板・電池・カップの
    どれも塞がない。2026-12-14 まで長さだけ測って形に当てておらず、本体基板の下（床まで 1.0）と FFC を通っていた。"""
    hits = sensor_cable_hits()
    assert all(v <= TOUCH for v in hits.values()), hits


@pytest.mark.slow
def test_the_sensor_route_check_notices_a_blocked_channel(monkeypatch):
    # 壁ぎわの溝を彫らないと、体が線を塞ぐ
    monkeypatch.setattr(g, "side_channel", lambda half: g.box(0, 0, 0, 0.1, 0.1, 0.1))
    assert sensor_cable_hits()["body"] > TOUCH


@pytest.mark.slow
def test_the_sensor_route_check_notices_the_old_route_under_the_board(monkeypatch):
    bx = -55.0   # 以前の玉の中心の x（本体基板の下を通っていたころの道）
    old = [(bx, -50.35, g.FLOOR_TOP + 0.8), (bx, 50.35, g.FLOOR_TOP + 0.8)]
    monkeypatch.setattr(g, "tb_route_points", lambda: [(0, 0, 0)] + old)
    assert sensor_cable_hits()["sockets"] > TOUCH


@pytest.mark.slow
def test_the_cable_is_held_in_the_channel():
    """線を溝に留める物がある: 内側の縁の低い堤（床から 0.9・本体基板の下のソケットの下端の 0.1 下）と、
    溝の上に残した棚（45° の天井）。溝の真ん中の上（天井より上）と堤の中を、体の中身として突く。"""
    body = g.body_part("left")
    xa, wi = g.pod_geom.channel_x()
    for y in (-40.0, 0.0, 40.0):
        assert body.is_inside(g.Vector(xa - g.POD_RIB[0] / 2, y, g.FLOOR_TOP + 0.5)), ("堤", y)
        assert body.is_inside(g.Vector(wi - 0.5, y, g.FLOOR_TOP + S.POD_CHANNEL_H[0] + 1.5)), ("棚", y)
        assert not body.is_inside(g.Vector((xa + wi) / 2, y, g.FLOOR_TOP + 0.8)), ("溝", y)
    assert g.FLOOR_TOP + g.POD_RIB[1] < g.SOCKET_BOTTOM


def test_the_plug_passes_through_the_wall_hole():
    """組むとき、線の子基板の側の差し込む側（SHR-07V-S-B: 幅 10.0・厚み 2.8）を、翼の側から体の壁の穴へ通す。
    穴は幅 POD_SLOT_W・床から 4.0（pod_wall_hole）。それぞれ 0.5 以上余る。"""
    bb = g.pod_wall_hole().bounding_box()
    assert bb.max.Y - bb.min.Y >= S.SH_PLUG[0] + 1.0
    assert bb.max.Z - bb.min.Z >= S.SH_PLUG[2] + 1.0


def test_the_hole_check_notices_a_narrow_hole(monkeypatch):
    monkeypatch.setattr(S, "POD_SLOT_W", 8.0)
    bb = g.pod_wall_hole().bounding_box()
    assert bb.max.Y - bb.min.Y < S.SH_PLUG[0] + 1.0


def window_hits():
    m = r.mocks("left")
    w = g.pod_wing()
    return {k: (w & m[k]).volume for k in ("encoder", "wheel", "plunger", "mid_switch")}


@pytest.mark.slow
def test_the_wheel_window_clears_the_wheel_the_encoder_and_the_plunger():
    """ホイール・エンコーダ・押し棒・タクトは翼の天板に触れない（エンコーダは脚のはんだで基板に留まり、押し棒は
    窓の中を上下する）。"""
    hits = window_hits()
    assert all(v <= TOUCH for v in hits.values()), hits


@pytest.mark.slow
def test_the_window_check_notices_a_small_window(monkeypatch):
    real = g.wheel_window

    def small():
        pts = real()
        cx, cy = sum(x for x, _ in pts) / len(pts), sum(y for _, y in pts) / len(pts)
        return [(cx + (x - cx) * 0.7, cy + (y - cy) * 0.7) for x, y in pts]
    monkeypatch.setattr(g, "wheel_window", small)
    assert max(window_hits().values()) > TOUCH


def post_problems(wing):
    bad = []
    for x, y in g.pod_geom.holes():
        if not wing.is_inside(g.Vector(x + S.M2_INSERT_D / 2 + 0.6, y, g.PCB_TOP + 0.2)):
            bad.append((x, y, "柱が無い"))
        if wing.is_inside(g.Vector(x, y, g.PCB_TOP + S.POD_INSERT_DEPTH - 0.2)):
            bad.append((x, y, "下穴が浅い"))
        if not wing.is_inside(g.Vector(x, y, -0.3)):
            bad.append((x, y, "下穴が天板の上面を抜けた"))
    return bad


@pytest.mark.slow
def test_the_pod_posts_carry_inserts_and_meet_the_board():
    """翼の基板の取付穴の真上に柱があり、柱は基板の上面まで届き、インサートの下穴が天板の上面を抜けない。"""
    assert post_problems(g.pod_wing()) == []
    assert S.POD_SCREW_L - S.PCB_T <= S.POD_INSERT_DEPTH and S.POD_SCREW_L - S.PCB_T >= 1.5


@pytest.mark.slow
def test_the_post_check_notices_a_missing_post():
    x, y = g.pod_geom.holes()[0]
    assert post_problems(g.pod_wing() - g.cyl(x, y, g.PCB_TOP - 1, -2.0, 8.0))


@pytest.mark.slow
def test_the_left_wing_meets_the_body_on_a_wide_face():
    """左の翼は体の内側の外面に面で当たる（ネジ 2 本で引き寄せる）。当たる面が 300mm² 以上・ネジの穴の周りが翼の中。"""
    x1 = g.pod_geom.body_x1()
    w = g.pod_wing()
    face = w & g.box(x1, -1000, -1000, x1 + 0.1, 1000, 1000)
    assert face.volume / 0.1 >= 300.0, face.volume / 0.1
    for y, z in S.POD_WING_SCREWS:
        probe = g.Pos(x1 + 2.0, y, z) * g.Box(4.0, S.M2_INSERT_D + 2.4, S.M2_INSERT_D + 2.4)
        assert (w & probe).volume >= 0.7 * probe.volume, (y, z)


def test_the_sensor_cable_is_long_enough_for_the_route():
    """右のセンサーの線: 道の長さ（カップの溝の下 → 床 → 本体基板の下 → 子基板の J_ACC）＋カップの中＋余り 20 ≦ 買う長さ。
    2026-12-14 まで長さを誰も見ておらず、152mm の線を買う記述だった（要るのは約 211mm）。"""
    need = g.tb_cable_length()
    assert need + 20.0 <= S.TB_CABLE_L, need
    # 売っている長さ（JST 純正の B 品: 51・152・254・305）のどれか
    assert S.TB_CABLE_L in (51.0, 152.0, 203.0, 254.0, 305.0) and S.POD_CABLE_L in (51.0, 152.0, 203.0, 254.0, 305.0)


def test_the_cable_length_check_notices_a_short_cable(monkeypatch):
    monkeypatch.setattr(S, "TB_CABLE_L", 152.0)
    with pytest.raises(AssertionError):
        test_the_sensor_cable_is_long_enough_for_the_route()
