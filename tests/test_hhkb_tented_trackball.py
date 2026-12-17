"""hhkb_tented の右手のトラックボールの受け（projects/hhkb_tented/tools/gen_trackball.py）の検査。

**生成器の定数どうしで比べない。**比べる相手は外の事実:
  - PMW3610DM-SUDU のデータシート（PixArt。Table 2 の Z・Figure 5 の光学中心）
  - センサー基板の実物（siderakb pmw3610-pcb rev2.1 から起こした pcb/tb_sensor.kicad_pcb。この検査が**自分で**読む。
    siderakb の実物との突き合わせは tests/test_hhkb_tented_sensor.py）
  - Perixx PERIPRO-304 の説明書の直径 55mm
そして生成した**カップの形そのもの**（STL を光線で突いて、穴の底・カップの底・穴の深さを測る）。

各検査の下に「故意に壊すと落ちる」ことを確かめる検査を置く（lessons A: 壊して気づけない検査は無いのと同じ）。
"""

import itertools
import math
import re
import sys

import numpy as np
import pytest
import trimesh
from build123d import Box, Cylinder, Pos, Rot, Sphere, export_stl

from conftest import ROOT
from foundry.project import load

sys.path.insert(0, str(ROOT / "projects" / "hhkb_tented" / "tools"))
import gen_trackball as g  # noqa: E402

S = load("hhkb_tented").spec
BOARD_FILE = ROOT / "projects" / "hhkb_tented" / S.TB_SENSOR_PCB

# --- 外の事実（出典を書く。生成器はこれを読まない）---
# PMW3610DM-SUDU データシート Table 2 "Distance from lens reference plane to surface" Z: 最小・典型・最大
DS_Z = (2.2, 2.4, 2.6)
# 同 Figure 5 "Recommended PCB mechanical cutouts and spacing": 光学中心は 1 番の足から列に沿って 3.18、
# 足の列から 5.35（列の間 10.70 のちょうど半分）
DS_OPT_ALONG, DS_OPT_ACROSS, DS_ROW_PITCH = 3.18, 5.35, 10.70
BALL_D = 55.0                     # Perixx PERIPRO-304 の説明書（2.17 インチ / 55mm）
LENS_H_UNCERTAINTY = 0.5          # TB_LENS_H は [暫定]（データシートに無い）。この幅のずれもシムで吸収できること
OVERHANG_COS = math.cos(math.radians(45))
BRIDGE_MAX = 5.0                  # 支え無しで渡せる水平の天井の幅（この検査で許す上限・小さい穴の天井とざぐり）


# ---------------------------------------------------------------------------
# センサー基板の実物を自分で読む（生成器の正規表現とは別の読み方: S 式を木にする）
# ---------------------------------------------------------------------------
def _sexp(text):
    stack = [[]]
    for t in re.findall(r'\(|\)|"(?:[^"\\]|\\.)*"|[^\s()]+', text):
        if t == "(":
            stack.append([])
        elif t == ")":
            x = stack.pop()
            stack[-1].append(x)
        else:
            stack[-1].append(t[1:-1] if t.startswith('"') else t)
    return stack[0][0]


def _kids(node, key):
    return [c for c in node if isinstance(c, list) and c and c[0] == key]


def _one(node, key):
    k = _kids(node, key)
    return k[0] if k else None


def _to_board(at, xy):
    """足跡の座標 → 基板の座標。KiCad は y 下向きで、足跡の角度 θ は z = at + local·e^{-iθ}。"""
    x0, y0 = float(at[1]), float(at[2])
    th = math.radians(float(at[3])) if len(at) > 3 else 0.0
    z = complex(*xy) * complex(math.cos(-th), math.sin(-th))
    return (x0 + z.real, y0 + z.imag)


@pytest.fixture(scope="module")
def facts():
    tree = _sexp(BOARD_FILE.read_text())
    thickness = float(_one(_one(tree, "general"), "thickness")[1])
    edge = []
    for kind in ("gr_line", "gr_arc"):
        for n in _kids(tree, kind):
            if _one(n, "layer")[1] == "Edge.Cuts":
                edge += [tuple(map(float, _one(n, k)[1:3])) for k in ("start", "end")]
    fps = {}
    for fp in _kids(tree, "footprint"):
        ref = next(c[2] for c in _kids(fp, "property") if c[1] == "Reference")
        at = _one(fp, "at")
        pads = []
        for pd in _kids(fp, "pad"):
            pat = _one(pd, "at")
            size = _one(pd, "size")
            pads.append({"num": pd[1], "kind": pd[2], "xy": _to_board(at, (float(pat[1]), float(pat[2]))),
                         "r": max(float(size[1]), float(size[2])) / 2,
                         "drill": float(_one(pd, "drill")[1]) if _one(pd, "drill") else None})
        fps[ref] = {"layer": _one(fp, "layer")[1], "lib": fp[1], "at": at, "pads": pads}
    u1 = {p["num"]: np.array(p["xy"]) for p in fps["U1"]["pads"]}
    along = (u1["8"] - u1["1"]) / np.linalg.norm(u1["8"] - u1["1"])
    other = np.mean([u1[str(i)] for i in range(9, 17)], axis=0)
    across_v = (other - u1["1"]) - np.dot(other - u1["1"], along) * along
    row_pitch = float(np.linalg.norm(across_v))
    optical = u1["1"] + DS_OPT_ALONG * along + DS_OPT_ACROSS * across_v / row_pitch
    holes = sorted((*fp["pads"][0]["xy"], fp["pads"][0]["drill"]) for r, fp in fps.items()
                   if fp["lib"].startswith("MountingHole"))
    back = [(p["xy"], p["r"], r) for r, fp in fps.items() for p in fp["pads"]
            if p["kind"] == "thru_hole" or (fp["layer"] == "B.Cu" and p["kind"] == "smd")]   # 取付穴は出っ張らない
    front_smd = [(p["xy"], p["r"], r) for r, fp in fps.items() for p in fp["pads"]
                 if fp["layer"] == "F.Cu" and p["kind"] == "smd"]
    xs, ys = [e[0] for e in edge], [e[1] for e in edge]
    return {"thickness": thickness, "outline": (min(xs), min(ys), max(xs), max(ys)), "optical": tuple(optical),
            "row_pitch": row_pitch, "holes": holes, "back": back, "front_smd": front_smd,
            "j1_pins": len([p for p in fps["J1"]["pads"] if p["num"].isdigit()])}


# ---------------------------------------------------------------------------
# 作る（モジュールで 1 回）・光線で突く
# ---------------------------------------------------------------------------
@pytest.fixture(scope="module")
def board():
    return g.read_board()


def _mesh(shape, tmp_path_factory, name):
    f = tmp_path_factory.mktemp("tb") / f"{name}.stl"
    export_stl(shape, str(f))
    return trimesh.load(str(f))


@pytest.fixture(scope="module")
def built(board, tmp_path_factory):
    p = g.P()
    c = g.cup(p, board)
    return {"p": p, "cup": c, "mesh": _mesh(c, tmp_path_factory, "cup"), "mocks": g.mocks(p, board)}


def first_hit(mesh, origin, direction):
    """origin から direction へ進んで最初に当たる点までの距離（当たらなければ inf）。"""
    d = np.asarray(direction, float)
    d /= np.linalg.norm(d)
    loc, idx, _ = mesh.ray.intersects_location([origin], [d], multiple_hits=True)
    if not len(loc):
        return math.inf
    dist = (loc - np.asarray(origin, float)) @ d
    dist = dist[dist > 1e-6]
    return float(dist.min()) if len(dist) else math.inf


def measure(mesh, board, p=g.P()):
    """カップの形から測る: 支持球の中心 3 つ・カップの底（シムの当たる面）の z・インサートの下穴の深さ。
    支持点の向きと基板の穴の位置は**意図**（spec と基板の実物）から取り、そこに形があるかを突く。"""
    sup = []
    for polar, az in zip(S.TB_SUPPORT_POLAR_DEG, S.TB_SUPPORT_AZ_DEG, strict=True):
        u = np.array(g.unit(polar, az))
        t = first_hit(mesh, (0, 0, 0), u)                      # 穴の底（空洞から穴を通って）
        sup.append(u * (t - S.TB_SUPPORT_D / 2))
    bottoms, depths = [], []
    for x, y, _d in g.holes_cup(p, board):
        r = math.hypot(x, y)
        ox, oy = x + 2.1 * x / r, y + 2.1 * y / r              # 穴の外側（シムの当たる輪）
        bottoms.append(-100 + first_hit(mesh, (ox, oy, -100), (0, 0, 1)))
        depths.append(-100 + first_hit(mesh, (x, y, -100), (0, 0, 1)))
    zb = float(np.mean(bottoms))
    return {"sup": sup, "bottoms": bottoms, "z_bottom": zb, "insert_depths": [d - zb for d in depths]}


def rest_center(sup, ball_d):
    """3 つの支持球（直径 TB_SUPPORT_D）に載った直径 ball_d の球の中心（上側の解）。"""
    a, b, c = (np.asarray(s, float) for s in sup)
    n = np.cross(b - a, c - a)
    n /= np.linalg.norm(n)
    # 外接円の中心
    ab, ac = b - a, c - a
    cc = a + (np.dot(ac, ac) * np.cross(np.cross(ab, ac), ab) + np.dot(ab, ab) * np.cross(ac, np.cross(ab, ac))) \
        / (2 * np.dot(np.cross(ab, ac), np.cross(ab, ac)))
    rho = np.linalg.norm(a - cc)
    reach = ball_d / 2 + S.TB_SUPPORT_D / 2
    h = math.sqrt(reach ** 2 - rho ** 2)
    if n[2] < 0:
        n = -n
    return cc + h * n


def lens_gap(m, ball_d=BALL_D, shim=S.TB_SHIM_NOM, lens_h=S.TB_LENS_H):
    c = rest_center(m["sup"], ball_d)
    lens_plane = m["z_bottom"] - shim + lens_h
    return (c[2] - ball_d / 2) - lens_plane


# ---------------------------------------------------------------------------
# 0. 基板の読み方（生成器）が、実物とデータシートから導いたものと合う
# ---------------------------------------------------------------------------
def test_the_board_facts_match_the_file_and_the_datasheet(board, facts):
    assert abs(facts["row_pitch"] - DS_ROW_PITCH) < 0.02          # 足跡がデータシートの足の配置どおり
    assert np.allclose(board.optical, facts["optical"], atol=0.05), (board.optical, facts["optical"])
    assert sorted(board.holes) == pytest.approx(facts["holes"])
    assert board.outline == pytest.approx(facts["outline"])
    assert board.thickness == facts["thickness"] == 1.6
    assert len(board.holes) == 4 and facts["j1_pins"] == 7            # J1 は JST SH 7 ピン（固定の金具 MP は数えない）
    n_back = sum(len(v) for v in board.back_items.values())
    assert n_back == len(facts["back"]) == 16                        # 球の側に出るのは U1 の足 16 本だけ（J1 は表 F の面実装）


# ---------------------------------------------------------------------------
# 1. レンズ基準面と球の面の距離（データシートの Z）
# ---------------------------------------------------------------------------
def _check_gap(m):
    gap = lens_gap(m)
    assert DS_Z[0] <= gap <= DS_Z[2], f"レンズと球の距離 {gap:.3f}（データシート {DS_Z[0]}〜{DS_Z[2]}）"
    assert abs(gap - DS_Z[1]) < 0.05, f"既定のシムで典型値 {DS_Z[1]} から {gap - DS_Z[1]:+.3f}"
    assert max(m["bottoms"]) - min(m["bottoms"]) < 0.01, f"カップの底が 4 か所で揃っていない {m['bottoms']}"
    return gap


def test_lens_to_ball_distance_is_the_datasheet_z(built, board):
    _check_gap(measure(built["mesh"], board))


@pytest.mark.parametrize("broken", [dict(lens_gap=3.0), dict(sup_d=3.8), dict(shim=0.3)],
                         ids=["seat_too_low", "sockets_too_deep", "seat_for_another_shim"])
def test_the_gap_check_notices_a_wrong_cup(board, tmp_path_factory, broken):
    m = measure(_mesh(g.cup(g.P(**broken), board), tmp_path_factory, "bad"), board)
    with pytest.raises(AssertionError):
        _check_gap(m)


# ---------------------------------------------------------------------------
# 2. シムで ±0.5 以上動かせる・球の直径とレンズの高さのばらつきを吸収できる・ネジが届く
# ---------------------------------------------------------------------------
def _check_adjustment(m, shim_max=S.TB_SHIM_MAX, screw_l=S.TB_SCREW_L, thickness=1.6):
    assert S.TB_SHIM_NOM >= 0.5 and shim_max - S.TB_SHIM_NOM >= 0.5, "既定のシムから ±0.5 動かせない"
    steps = np.arange(0.0, shim_max + 1e-9, 0.1)                     # 金属のシム 0.1 刻み
    for d in (BALL_D - S.TB_BALL_D_TOL, BALL_D + S.TB_BALL_D_TOL):
        for lh in (S.TB_LENS_H - LENS_H_UNCERTAINTY, S.TB_LENS_H + LENS_H_UNCERTAINTY):
            best = min(abs(lens_gap(m, d, s, lh) - DS_Z[1]) for s in steps)
            assert best <= 0.1, f"球 {d}・レンズ {lh} で典型値に寄せられない（最良 {best:.2f}）"
    wt = S.TB_WASHER[1]
    for s in (0.0, shim_max):
        into = screw_l - wt - thickness - s
        assert min(into, S.TB_INSERT_L) >= S.TB_MIN_ENGAGE, f"シム {s}: インサートに {into:.2f} しかかからない"
        assert into < min(m["insert_depths"]) - 0.1, f"シム {s}: ネジの先 {into:.2f} が下穴の底 {min(m['insert_depths']):.2f} に当たる"


def test_the_shims_cover_the_tolerances_and_the_screws_reach(built, board, facts):
    _check_adjustment(measure(built["mesh"], board), thickness=facts["thickness"])


@pytest.mark.parametrize("broken", [dict(shim_max=1.2), dict(screw_l=8.0), dict(screw_l=4.0)])
def test_the_adjustment_check_notices_too_little_range(built, board, broken):
    with pytest.raises(AssertionError):
        _check_adjustment(measure(built["mesh"], board), **broken)


# ---------------------------------------------------------------------------
# 3. 支持点: 3 つ・赤道より下・互いに 120° 前後・球の中心の真下が三角の中
# ---------------------------------------------------------------------------
def _sockets(mesh):
    """空洞の内面を方位 1°・真下からの角 1° 刻みで突き、**光線に正対する底**に当たる向き（＝支持の穴）を拾う。
    窓の側壁は光線に正対しないので拾わない。光線はまとめて投げる。"""
    dirs = np.array([g.unit(po, az) for po in np.arange(2, 120, 2.0) for az in np.arange(0, 360, 2.0)])
    keys = [(po, az) for po in np.arange(2, 120, 2.0) for az in np.arange(0, 360, 2.0)]
    loc, ray, tri = mesh.ray.intersects_location(np.zeros_like(dirs), dirs, multiple_hits=False)
    found = []
    r_in = BALL_D / 2 + S.TB_CUP_GAP
    for p_, r, t in zip(loc, ray, tri, strict=True):
        if np.linalg.norm(p_) > r_in + 1.0 and np.dot(mesh.face_normals[t], dirs[r]) < -0.99:
            found.append(keys[r])
    return found


def _check_supports(sockets):
    groups = []
    for po, az in sorted(sockets, key=lambda t: t[1]):
        for gr in groups:
            if min(abs((az - a + 180) % 360 - 180) for _, a in gr) <= 5:
                gr.append((po, az))
                break
        else:
            groups.append([(po, az)])
    assert len(groups) == 3, f"支持の穴が {len(groups)} 個"
    azs = sorted(np.degrees(math.atan2(np.mean(np.sin(np.radians([a for _, a in gr]))),
                                       np.mean(np.cos(np.radians([a for _, a in gr]))))) % 360 for gr in groups)
    seps = [(azs[(i + 1) % 3] - azs[i]) % 360 for i in range(3)]
    assert min(seps) >= 80, f"支持点の方位の間隔 {seps}"
    # 向きは形から（穴の群れの平均）。意図の値は使わない
    centers = [(float(np.mean([po for po, _ in gr])), azs[i]) for i, gr in enumerate(
        sorted(groups, key=lambda gr: np.degrees(math.atan2(np.mean(np.sin(np.radians([a for _, a in gr]))),
                                                             np.mean(np.cos(np.radians([a for _, a in gr]))))) % 360))]
    for polar, az in centers:
        assert polar < 84, f"方位 {az:.0f}° の支持点が赤道に近すぎる・上（真下から {polar:.1f}°）"
    return centers


@pytest.fixture(scope="module")
def sockets(built):
    return _sockets(built["mesh"])


def test_three_supports_below_the_equator_spread_out(sockets):
    _check_supports(sockets)


def gravity(deg):
    """カップの座標で見た玉の重さの向き（単位）。台は体の +z を向くので、傾き deg で真下から deg・方位 270°（台の中の下）。"""
    x, y, z = (np.array(v) for v in g.hand.cup_frame("right", deg))
    down = np.array(g.hand.desk_to_body("right", deg, (0.0, 0.0, -1.0)))
    return np.array([down @ x, down @ y, down @ z])


def support_shares(centers, deg, push=0.0, side=None):
    """玉にかかる力を 3 つの支持球が受け持つ割合（静的なつり合い・カップの座標）。
    力 = 重さ（gravity(deg)）＋親指が軸に沿って押し込む力 push（重さの倍数）＋その摩擦 0.5 × push の横向き side（方位°）。"""
    F = gravity(deg) + push * np.array([0.0, 0.0, -1.0])
    if side is not None:
        F = F + 0.5 * push * np.array([math.cos(math.radians(side)), math.sin(math.radians(side)), 0.0])
    n = np.array([g.unit(po, az) for po, az in centers]).T
    f = np.linalg.solve(n, F)
    return f / f.sum()


def test_gravity_tilts_off_the_axis_by_the_tent_angle():
    """台はキーの面と同じ向きなので、カップの座標で重さは真下から傾きの角だけ、台の中の下（−y）へ傾く。"""
    for deg in S.SHELL_DEGS:
        t = math.radians(deg)
        assert gravity(deg) == pytest.approx([0.0, -math.sin(t), -math.cos(t)], abs=1e-9)


def test_every_support_carries_the_ball(sockets):
    """刷った形の支持の穴の向きで、3 点とも玉を受ける（1 点が浮くと玉が内面に寄りかかり、レンズとの距離が押し方で変わる）。
    どの傾きでも、重さだけで 8%・親指で軸に沿って重さの 1〜2 倍押し、摩擦（0.5）で横へ引いても（どの向きでも）5%。"""
    c = _check_supports(sockets)
    for deg in S.SHELL_DEGS:
        assert min(support_shares(c, deg)) >= 0.08, (deg, support_shares(c, deg))
        worst = min(min(support_shares(c, deg, push=k, side=a)) for k in (1.0, 2.0) for a in range(0, 360, 15))
        assert worst >= 0.05, (deg, worst)


def test_the_share_check_notices_the_old_directions():
    # 以前の方位（10・170°）は、親指で押して横へ引くと 1 点が浮きかける（3.9%）
    assert min(min(support_shares([(82.0, 270.0), (56.0, 10.0), (56.0, 170.0)], deg, push=k, side=a))
               for deg in S.SHELL_DEGS for k in (1.0, 2.0) for a in range(0, 360, 15)) < 0.05


@pytest.mark.parametrize("broken", [dict(sup_az=(90.0, 150.0, 330.0)), dict(sup_polar=(85.0, 65.0, 65.0))],
                         ids=["bunched", "above_equator"])
def test_the_support_check_notices_bad_supports(board, tmp_path_factory, broken):
    mesh = _mesh(g.cup(g.P(**broken), board), tmp_path_factory, "bad")
    with pytest.raises(AssertionError, match="方位の間隔" if "sup_az" in broken else "赤道"):
        _check_supports(_sockets(mesh))


# ---------------------------------------------------------------------------
# 4. 食い込まない（体積）。触れているだけの組は 0、意図して重ねる組は名指しで外す
# ---------------------------------------------------------------------------
# 外す組と理由。**ここに無い組は全部見る。**
ALLOWED = {
    ("lens", "lens_turned"): "レンズの向きが分からないので 2 通りを置いている（同じ物）",
    **{("screw%d" % i, "under"): "下の逃げはネジの頭も含む予約の箱" for i in range(4)},
    **{("under", "washer%d" % i): "同上（座金）" for i in range(4)},
}
CONTACT = ("ball", "support")       # 球と支持球は接する（体積 0・距離 0 を別に見る）


def _overlaps(parts, tol=1e-3):
    bad = []
    names = sorted(parts)
    for a, b in itertools.combinations(names, 2):
        if (a, b) in ALLOWED:
            continue
        ba, bb = parts[a].bounding_box(), parts[b].bounding_box()
        if ba.max.X < bb.min.X or bb.max.X < ba.min.X or ba.max.Y < bb.min.Y or bb.max.Y < ba.min.Y \
                or ba.max.Z < bb.min.Z or bb.max.Z < ba.min.Z:
            continue
        v = (parts[a] & parts[b]).volume                       # 例外は握り潰さない（落ちれば赤）
        if v > tol:
            bad.append(f"{a} × {b}: {v:.3f} mm3")
    return bad, len(names)


def test_nothing_overlaps(built):
    parts = {"cup": built["cup"], **built["mocks"]}
    bad, n = _overlaps(parts)
    assert n == 1 + 1 + 3 + 1 + 2 + 1 + 4 * 3 + 3, f"部品の数 {n}（数え直す: 増えたら式も直す）"
    assert not bad, "\n".join(bad)
    # 球と支持球は接している（離れていれば支持していない・食い込めば位置が違う）
    for i in range(3):
        d = built["mocks"]["ball"].distance_to(built["mocks"][f"support{i}"])
        assert d < 1e-3, f"球と支持球 {i} が {d:.3f} 離れている"


def test_the_overlap_check_notices_a_sunken_ball(built):
    parts = {"cup": built["cup"], **built["mocks"]}
    parts["ball"] = Pos(0, 0, -1.5) * parts["ball"]
    bad, _ = _overlaps(parts)
    assert any("ball × cup" in b for b in bad) and any("ball × support" in b for b in bad)


# ---------------------------------------------------------------------------
# 5. 球が上へ抜ける（掃除）。体の切り欠きも抜け道をふさがない
# ---------------------------------------------------------------------------
def _sweep_up(r, height=80.0):
    return Sphere(r) + Pos(0, 0, height / 2) * Cylinder(r, height) + Pos(0, 0, height) * Sphere(r)


def _check_lift(cup, cutout_body, p=g.P()):
    sweep = _sweep_up(BALL_D / 2)
    v = (sweep & cup).volume
    assert v < 1e-3, f"球を上へ抜く道にカップが {v:.2f} mm3"
    top = BALL_D / 2 + 40                       # 体の上面はこれより低い（球の頂上 +40）
    above = sweep & (Pos(0, 0, (p.rim + top) / 2) * Box(200, 200, top - p.rim))
    left = (g.to_body(above, p) - cutout_body).volume
    assert left < 1e-2, f"体の切り欠きが球の抜け道を {left:.2f} mm3 ふさぐ"


def test_the_ball_lifts_out_upward(built):
    _check_lift(built["cup"], g.body_cutout(built["p"]))


@pytest.mark.parametrize("which", ["rim_above_the_ball", "narrow_opening"])
def test_the_lift_check_notices_a_trapped_ball(built, board, which):
    if which == "rim_above_the_ball":
        p = g.P(rim=9.0)
        with pytest.raises(AssertionError):
            _check_lift(g.cup(p, board), g.body_cutout(p))
    else:
        narrow = g.to_body(Pos(0, 0, 40) * Cylinder(BALL_D / 2 - 2, 80))
        with pytest.raises(AssertionError):
            _check_lift(built["cup"], narrow)


# ---------------------------------------------------------------------------
# 6. 刷る向き（カップの座標のまま・底が床）で 45° を超える張り出しは、小さい橋だけ
# ---------------------------------------------------------------------------
def overhangs(mesh):
    """床より上で、下を向いて 45° を超える面を、つながりごとに [(水平か, 短い辺, 面積)]。"""
    zmin = mesh.bounds[0][2]
    n = mesh.face_normals
    cz = mesh.triangles_center[:, 2]
    sel = np.where((n[:, 2] < -OVERHANG_COS - 0.01) & (cz > zmin + 0.05))[0]
    if not len(sel):
        return []
    # つながり（辺を共有する面）ごとに。networkx を使わない union-find
    parent = {int(i): int(i) for i in sel}

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    for a, b in mesh.face_adjacency:
        if int(a) in parent and int(b) in parent:
            parent[root(int(a))] = root(int(b))
    comps = {}
    for i in parent:
        comps.setdefault(root(i), []).append(i)
    out = []
    for faces in comps.values():
        tri = mesh.triangles[faces]
        lo, hi = tri.reshape(-1, 3).min(axis=0), tri.reshape(-1, 3).max(axis=0)
        flat = bool(np.all(n[faces, 2] < -0.999))
        out.append((flat, float(min(hi[0] - lo[0], hi[1] - lo[1])), float(mesh.area_faces[faces].sum())))
    return out


def _check_print(mesh):
    bad = [o for o in overhangs(mesh) if not (o[0] and o[1] <= BRIDGE_MAX)]
    assert not bad, f"支えの要る張り出し（水平か・短い辺・面積）: {bad}"


def test_the_cup_prints_without_supports(built):
    assert built["mesh"].is_watertight
    _check_print(built["mesh"])


def test_the_overhang_check_notices_an_upside_down_cup(built, tmp_path_factory):
    flipped = _mesh(Rot(180, 0, 0) * built["cup"], tmp_path_factory, "flip")
    with pytest.raises(AssertionError):
        _check_print(flipped)


# ---------------------------------------------------------------------------
# 7. ネジ穴とインサート
# ---------------------------------------------------------------------------
def _check_insert_walls(p, board):
    tools = g.cut_tools(p, board)
    inserts = {k: v for k, v in tools.items() if re.fullmatch(r"insert\d", k)}
    assert len(inserts) == 4
    others = {k: v for k, v in tools.items() if k not in inserts}
    for k, v in inserts.items():
        for o, w in others.items():
            d = v.distance_to(w)
            assert d >= S.TB_MIN_WALL - 1e-6, f"{k} と {o} の間の肉 {d:.2f}"
        d = v.distance_to(Sphere(p.r_in))
        assert d >= S.TB_MIN_WALL, f"{k} と球の空洞の間の肉 {d:.2f}"
        d = v.distance_to(g.support_sockets(p))
        assert d >= S.TB_MIN_WALL, f"{k} と支持球の穴の間の肉 {d:.2f}"


def test_sensor_inserts_have_walls_and_depth(built, board, facts):
    _check_insert_walls(built["p"], board)
    m = measure(built["mesh"], board)
    for dep in m["insert_depths"]:
        assert S.TB_INSERT_L + 1.0 <= dep <= S.TB_INSERT_L + 1.5 + 0.01, f"下穴の深さ {dep:.2f}"
    # 下穴の径: 穴の中心から横へ突く
    mesh = built["mesh"]
    for x, y, _d in g.holes_cup(built["p"], board):
        z = m["z_bottom"] + 1.0
        r = first_hit(mesh, (x, y, z), (1, 0, 0))
        assert abs(2 * r - S.M2_INSERT_D) < 0.05, f"下穴の径 {2 * r:.2f}"


def test_the_wall_check_notices_a_thin_wall(board):
    with pytest.raises(AssertionError):
        _check_insert_walls(g.P(pocket_margin=0.8), board)


def test_washers_clear_the_parts_on_the_bottom_of_the_sensor_board(facts):
    """座金（と頭）が基板の表 F の部品のパッドに乗らない（基板の実物で）。"""
    wr = S.TB_WASHER[0] / 2
    for hx, hy, _d in facts["holes"]:
        for (px, py), pr, ref in facts["front_smd"]:
            d = math.hypot(px - hx, py - hy) - pr - wr
            assert d > 0.2, f"穴 ({hx}, {hy}) の座金が {ref} のパッドに {d:.2f}"


def test_the_flange_and_the_body_inserts(built):
    p = built["p"]
    pts = g.body_insert_points(p)
    assert len(pts) == 3
    mesh = built["mesh"]
    for q, az in zip(pts, p.flange_az, strict=True):
        assert math.isclose(np.linalg.norm(q["axis"]), 1.0)
        assert q["hole_depth"] >= q["insert_l"] + 1.0 and q["hole_d"] == S.M2_INSERT_D
        # 耳の穴: 上から縦に突いて、耳を素通りする（バカ穴が開いている）
        a = math.radians(az)
        x, y = p.r_ear * math.cos(a), p.r_ear * math.sin(a)
        assert first_hit(mesh, (x, y, p.rim + 5), (0, 0, -1)) == math.inf
        off = first_hit(mesh, (x + (S.M2_CLEAR_D / 2 + 0.2) * math.cos(a), y + (S.M2_CLEAR_D / 2 + 0.2) * math.sin(a),
                               p.rim + 5), (0, 0, -1))
        assert abs(off - 5) < 0.01, "耳の上面が縁と同じ高さに無い"
        # 体の座標の位置 = 耳の穴の中心を体へ移したもの
        assert np.allclose(q["pos"], g._vec_to_body(p, (x, y, p.rim)))
        engage = S.TB_SCREW_L - p.flange_t
        assert S.TB_MIN_ENGAGE <= min(engage, q["insert_l"]) and engage < q["hole_depth"]
    assert S.TB_CBORE_D >= S.TB_SCREW_HEAD[0] + 0.6


# ---------------------------------------------------------------------------
# 8. 体の座標: 球の頂上と耳の座面・体の切り欠きが組んだ物を全部含む
# ---------------------------------------------------------------------------
def test_the_ball_and_the_flange_seat_sit_where_the_body_expects(built):
    """球はスペースの段の手前の台にある（決定記録 2026-12-17-thumb-deck・hand.corner）: 軸は台の外向きの法線で、
    球は台から TB_BALL_PROTRUDE 出る。耳の座面は軸に垂直な 1 枚の面。親指から届くかは下の 3D の検査。"""
    p = built["p"]
    ball = g.to_body(built["mocks"]["ball"])
    c = ball.bounding_box().center()
    assert (c.X, c.Y, c.Z) == pytest.approx(p.center, abs=0.01)
    top = np.array(p.center) + BALL_D / 2 * np.array(p.axis)
    assert top == pytest.approx(np.array(p.top), abs=0.01)
    q, n, _ = g.hand.corner("right", p.deg)
    assert np.allclose(p.axis, n)
    assert float(np.dot(top - np.array(q), n)) == pytest.approx(S.TB_BALL_PROTRUDE, abs=0.01)
    _check_seat(g.body_insert_points(p))


H = g.hand.S          # 手の模型が読む spec（このファイルの S とは別に読み込まれている。書き換えはこちらへ）
CMC_HS = (15.0, 25.0, 35.0)   # 付け根の高さ THUMB_CMC_H は外の事実が無い（[暫定]）ので、この幅の手で全部見る


def thumb_points():
    """付け根（CMC・キーの上面の上 THUMB_CMC_H）と、休めた親指の先（スペースのキーの上面）。体の座標。"""
    cx, cy = g.hand.cmc("right")
    tx, ty = g.hand.arc("right", 0.0)
    return np.array((cx, cy, H.KEYCAP_Z[1] + H.THUMB_CMC_H)), np.array((tx, ty, H.KEYCAP_Z[1]))


def ball(deg):
    """刷る玉の (軸, 中心)（体の座標）。spec の手（THUMB_CMC_H の既定）で置いた所。付け根の高さを振る検査は、これを
    先に取ってから手だけを替える（替えた手で置き直すと「どの手でも同じ距離」が作りから当たり前になる）。"""
    _, n, c = g.hand.corner("right", deg)
    return np.array(n), np.array(c)


def exposed_ball(n, c, protrude=None):
    """台から外へ出た玉の面（帽子・半角は TB_BALL_PROTRUDE から）の点（体の座標・N×3）。"""
    R = BALL_D / 2
    cap = math.acos((R - (H.TB_BALL_PROTRUDE if protrude is None else protrude)) / R)
    u = np.cross(n, (1.0, 0.0, 0.0) if abs(n[0]) < 0.9 else (0.0, 1.0, 0.0))
    u /= np.linalg.norm(u)
    v = np.cross(n, u)
    return np.array([c + R * (math.cos(t) * n + math.sin(t) * (math.cos(f) * u + math.sin(f) * v))
                     for t in np.linspace(0, cap, 40) for f in np.linspace(0, 2 * math.pi, 72)])


def touch(n, c, protrude=None):
    """親指が下りて触る点（外へ出た玉の面のうち、休めた親指の先に最も近い点）の (付け根から, 先から) の 3D 距離（mm）。"""
    cmc, tip = thumb_points()
    pts = exposed_ball(n, c, protrude)
    d = np.linalg.norm(pts - tip, axis=1)
    p = pts[int(d.argmin())]
    return float(np.linalg.norm(p - cmc)), float(d.min())


TIP_TO_TOUCH_MAX = 25.0   # 休めた先から触る点までの上限（台の案で 22.8。角の面の 40〜42 を通さない）


@pytest.mark.parametrize("cmc_h", CMC_HS)
@pytest.mark.parametrize("deg", S.SHELL_DEGS)
def test_the_thumb_reaches_the_ball_from_home(deg, cmc_h, monkeypatch):
    """ホームに指を置いたまま、親指が外へ出た玉の面に届く（3D・open-gaps #43）: 親指が下りて触る点が、付け根から楽に
    押せる帯（THUMB_BAND の下限）より遠く、休めた親指の長さ（hand.reach）より近く、休めた先から TIP_TO_TOUCH_MAX 以内。"""
    n, c = ball(deg)
    monkeypatch.setattr(H, "THUMB_CMC_H", cmc_h)
    d, t = touch(n, c)
    assert S.THUMB_BAND[0] <= d <= g.hand.reach(), f"{deg}°: 付け根から触る点まで {d:.1f} mm・休めた親指は {g.hand.reach():.1f} mm"
    assert t <= TIP_TO_TOUCH_MAX, f"{deg}°: 休めた先から触る点まで {t:.1f} mm"


def resting_thumb_problems(c):
    """打鍵中（親指をスペースに休めて押す）に玉へ触れない: 休めた親指の骨の線（付け根 → 先の上 THUMB_SKIN）から球まで
    THUMB_SKIN ＋ THUMB_CLEAR 以上、球の頂がキーキャップの上面より BALL_TOP_BELOW_KEYS 以上下（1e-6 は浮動小数の誤差）。"""
    bad = []
    cmc, tip = thumb_points()
    a, b = cmc, tip + np.array((0.0, 0.0, H.THUMB_SKIN))
    t = np.clip(np.dot(c - a, b - a) / np.dot(b - a, b - a), 0.0, 1.0)
    gap = float(np.linalg.norm(c - (a + t * (b - a)))) - BALL_D / 2 - H.THUMB_SKIN
    if gap < H.THUMB_CLEAR:
        bad.append(f"休めた親指と玉の隙 {gap:.1f} mm")
    if c[2] + BALL_D / 2 > H.KEYCAP_Z[1] - H.BALL_TOP_BELOW_KEYS + 1e-6:
        bad.append(f"玉の頂 {c[2] + BALL_D / 2:.2f}")
    return bad


@pytest.mark.parametrize("cmc_h", CMC_HS)
@pytest.mark.parametrize("deg", S.SHELL_DEGS)
def test_the_resting_thumb_does_not_touch_the_ball(deg, cmc_h, monkeypatch):
    _, c = ball(deg)
    monkeypatch.setattr(H, "THUMB_CMC_H", cmc_h)
    assert resting_thumb_problems(c) == []


def test_the_reach_check_notices_the_old_corner_ball():
    # 故意に壊す: 2026-12-15 の角の面の玉（28°・体の座標の軸と中心・出る量 15）は届かない（触る点が付け根から 118 mm）
    d, _ = touch(np.array((-0.82, -0.55, -0.14)), np.array((-76.1, -38.3, -41.6)), protrude=15.0)
    assert d > g.hand.reach()


def test_the_touch_check_notices_a_ball_under_the_thumb():
    # 故意に壊す: 玉を 5 mm 上げると、休めた親指との隙が THUMB_CLEAR を割り、頂がキーの上面より 3 下を越える
    _, c = ball(28.0)
    bad = resting_thumb_problems(c + np.array((0.0, 0.0, 5.0)))
    assert any("隙" in b for b in bad) and any("頂" in b for b in bad), bad


def _check_seat(points, p=None):
    """耳の座面（インサートの穴の中心）が、球の中心から軸に沿って TB_CUP_RIM の面に揃う。"""
    p = p or g.P()
    seat = {round(float(np.dot(np.array(q["pos"]) - np.array(p.center), np.array(p.axis))), 3) for q in points}
    assert seat == {round(S.TB_CUP_RIM, 3)}, f"耳の座面 {seat}"


def test_the_seat_check_notices_a_moved_rim():
    with pytest.raises(AssertionError):
        _check_seat(g.body_insert_points(g.P(rim=-2.0)))


def _check_cutout_contains(parts, cutout):
    for n, s in parts.items():
        left = (g.to_body(s) - cutout).volume
        assert left < 1e-2, f"{n} が体の切り欠きから {left:.2f} mm3 はみ出す"


def test_the_body_cutout_contains_everything_below_the_rim(built):
    parts = {"cup": built["cup"], **{k: v for k, v in built["mocks"].items() if k != "ball"}}
    _check_cutout_contains(parts, g.body_cutout(built["p"]))


def test_the_cutout_check_notices_a_shallow_cutout(built):
    with pytest.raises(AssertionError):
        _check_cutout_contains({"pcb": built["mocks"]["pcb"]}, g.body_cutout(built["p"], down=10))
