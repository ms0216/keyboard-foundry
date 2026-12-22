"""hhkb_tented の右手のトラックボール（直径 55mm）の受け: カップ・センサー基板の取付け・体へ留める耳。

    .venv/bin/python3 projects/hhkb_tented/tools/gen_trackball.py           # STL と絵
    .venv/bin/python3 projects/hhkb_tented/tools/gen_trackball.py --no-stl  # 数字だけ

方式（docs/trackball.md）: 窒化ケイ素の球 3 個で静的に 3 点支持。カップは 1 個の印刷物で、
底にセンサー基板（siderakb pmw3610-pcb v2.1 から起こした自前の pcb/tb_sensor）を M2×4 本で下から留める。レンズと球の距離は
基板とカップの底の間のシムの厚みで合わせる（既定 1.0・0〜2.0）。カップは耳 3 つで体の
M2 熱圧入インサートへ**下から**留める。球は上へ抜ける（掃除）。

座標は 2 つ:
  カップの座標 … 球の中心が原点・露出の向き（軸）が +z。**刷る向きもこれ**（底が下・縁が上）。
  体の座標     … x 右・y 奥・z はプレートの法線で上。原点はプレート上面のキー領域の中心。
                  カップの座標の +z（軸）を手前の斜面の外向きの法線へ向け、球の中心へ移す（どちらも hand.corner:
                  スペースの段の手前の斜面・決定記録 2026-12-23-thumb-front）。

親（体の生成器）が呼ぶもの:
  body_cutout()        … 体から引く立体（体の座標）。カップの外形＋隙・球の抜ける筒・インサートの下穴
  body_insert_points() … 体のインサートの位置・軸・下穴（体の座標）
  to_body(shape)       … カップの座標の立体を体の座標へ

寸法は spec.py の「トラックボールの受け」の節。センサー基板の外形・穴・パッド・光学中心は
基板の実物（spec.TB_SENSOR_PCB）から読む。build123d の落とし穴（HHKB の gen_case.py 冒頭）:
形どうしをちょうど接する位置に置かない。ここでは代数の書き方（a + b・a − b）だけを使う。
"""

import argparse
import dataclasses
import functools
import math
import re
import sys
from pathlib import Path

from build123d import Box, Cylinder, Location, Plane, Polygon, Pos, Rot, Sphere, export_stl, extrude

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from foundry.paths import BUILD              # noqa: E402
from foundry.project import load             # noqa: E402

PROJ = load("hhkb_tented")
S = PROJ.spec
sys.path.insert(0, str(Path(__file__).resolve().parent))
import hand                                  # noqa: E402  親指の付け根と届く所（球の位置はここから）
hand.share(PROJ)
OUT = BUILD / "hhkb_tented" / "trackball"
EPS = 0.01


# ---------------------------------------------------------------------------
# センサー基板の事実（実物の .kicad_pcb から読む）
# ---------------------------------------------------------------------------
_FP = re.compile(r'\n\t\(footprint "([^"]+)"')


def _blocks(text):
    starts = [m.start() for m in _FP.finditer(text)] + [len(text)]
    return [text[a:b] for a, b in zip(starts, starts[1:])]


def _fp_to_board(at, local):
    """足跡の中の座標 → 基板の座標（KiCad: y 下向き・角度は画面で反時計回り）。"""
    x0, y0, rot = at
    t = math.radians(rot)
    x, y = local
    return (x0 + x * math.cos(t) + y * math.sin(t), y0 - x * math.sin(t) + y * math.cos(t))


@dataclasses.dataclass
class Board:
    """基板の座標（KiCad・mm・y 下向き）のままの事実。"""
    outline: tuple          # (xmin, ymin, xmax, ymax)
    corner_r: float
    thickness: float
    holes: list             # [(x, y, 径)]
    optical: tuple          # 光学中心（U1 の Cmts.User の十字の中心）
    cutout: tuple           # U1 の Edge.Cuts（基板の切り欠き）の (xmin, ymin, xmax, ymax)
    back_items: dict        # 球の側（裏 B）に出るもの: 名前 → [(x, y, 半幅)]  THT の足と B 面のパッド


def read_board(path=None):
    text = Path(path or (PROJ.root / S.TB_SENSOR_PCB)).read_text()
    thickness = float(re.search(r"\(general\s*\(thickness ([\d.]+)\)", text).group(1))
    # 外形: 基板直下の Edge.Cuts の線と弧
    pts, radii = [], []
    for kind, body in re.findall(r"\n\t\((gr_line|gr_arc)(.*?)\n\t\)", text, re.S):
        if '(layer "Edge.Cuts")' not in body:
            continue
        p = {k: tuple(map(float, v.split())) for k, v in re.findall(r"\((start|mid|end) ([-\d. ]+)\)", body)}
        pts += [p["start"], p["end"]]
        if kind == "gr_arc":
            (x1, y1), (x2, y2) = p["start"], p["end"]
            radii.append(abs(x2 - x1))           # 90° の角丸
    xs, ys = [q[0] for q in pts], [q[1] for q in pts]
    holes, back, optical, cutout = [], {}, None, None
    for blk in _blocks(text):
        name = re.match(r'\n\t\(footprint "([^"]+)"', blk).group(1)
        ref = re.search(r'\(property "Reference" "([^"]+)"', blk).group(1)
        layer = re.search(r'\n\t\t\(layer "([^"]+)"\)', blk).group(1)
        a = re.search(r"\n\t\t\(at ([-\d.]+) ([-\d.]+)(?: ([-\d.]+))?\)", blk)
        at = (float(a.group(1)), float(a.group(2)), float(a.group(3) or 0))
        pads = re.findall(r'\(pad "([^"]*)" (\w+) \w+\s*\(at ([-\d. ]+)\)\s*\(size ([-\d.]+) ([-\d.]+)\)'
                          r'(?:\s*\(drill ([-\d.]+))?', blk)
        if name.startswith("MountingHole"):
            holes.append((at[0], at[1], float(pads[0][5])))
            continue
        items = []
        for _num, kind, pat, w, h, _drill in pads:
            if kind == "thru_hole" or layer == "B.Cu":
                lx, ly = map(float, pat.split()[:2])
                bx, by = _fp_to_board(at, (lx, ly))
                items.append((bx, by, max(float(w), float(h)) / 2))
        if items:
            back[ref] = items
        if ref == "U1":
            c = re.search(r'\(fp_circle\s*\(center ([-\d.]+) ([-\d.]+)\)(?:(?!\(fp_).)*?\(layer "Cmts.User"\)',
                          blk, re.S)
            optical = _fp_to_board(at, (float(c.group(1)), float(c.group(2))))
            r = re.search(r'\(fp_rect\s*\(start ([-\d.]+) ([-\d.]+)\)\s*\(end ([-\d.]+) ([-\d.]+)\)'
                          r'(?:(?!\(fp_).)*?\(layer "Edge.Cuts"\)', blk, re.S)
            c1 = _fp_to_board(at, (float(r.group(1)), float(r.group(2))))
            c2 = _fp_to_board(at, (float(r.group(3)), float(r.group(4))))
            cutout = (min(c1[0], c2[0]), min(c1[1], c2[1]), max(c1[0], c2[0]), max(c1[1], c2[1]))
    return Board((min(xs), min(ys), max(xs), max(ys)), max(radii), thickness, holes, optical, cutout, back)


# ---------------------------------------------------------------------------
# 値（spec から。検査が壊した値で作り直せるように 1 つの入れ物に）
# ---------------------------------------------------------------------------
@dataclasses.dataclass(frozen=True)
class P:
    deg: float = S.TENT_DEG     # 体の傾き（球の中心は体の座標で、向きは机の座標で決まるので、体の座標の軸は傾きで変わる）
    ball_d: float = S.TB_BALL_D
    sup_d: float = S.TB_SUPPORT_D
    sup_hole_d: float = S.TB_SUPPORT_HOLE_D
    sup_polar: tuple = S.TB_SUPPORT_POLAR_DEG
    sup_az: tuple = S.TB_SUPPORT_AZ_DEG
    gap: float = S.TB_CUP_GAP
    wall: float = S.TB_CUP_WALL
    rim: float = S.TB_CUP_RIM
    lens_gap: float = S.TB_LENS_GAP
    lens_h: float = S.TB_LENS_H
    shim: float = S.TB_SHIM_NOM
    yaw: float = S.TB_SENSOR_YAW_DEG
    insert_d: float = S.M2_INSERT_D
    clear_d: float = S.M2_CLEAR_D
    insert_l: float = S.TB_INSERT_L
    insert_extra: float = S.TB_INSERT_EXTRA
    flange_t: float = S.TB_FLANGE_T
    flange_az: tuple = S.TB_FLANGE_AZ_DEG
    ear_w: float = S.TB_EAR_W
    ear_reach: float = S.TB_EAR_REACH
    cbore_d: float = S.TB_CBORE_D
    pocket_margin: float = S.TB_POCKET_MARGIN
    pocket_depth: float = S.TB_POCKET_DEPTH

    # 導いた値（カップの座標の z）
    @property
    def r(self):
        return self.ball_d / 2

    @property
    def r_in(self):
        return self.r + self.gap

    @property
    def r_out(self):
        return self.r_in + self.wall

    @property
    def z_lens(self):          # レンズ基準面
        return -(self.r + self.lens_gap)

    @property
    def z_pcb_back(self):      # 基板の球側の面（裏 B）
        return self.z_lens - self.lens_h

    @property
    def z_bottom(self):        # カップの底面（シムが当たる面・刷るときの床）
        return self.z_pcb_back + self.shim

    @property
    def axis(self):            # 球の軸（体の座標・単位ベクトル）= 手前の斜面の外向きの法線（hand.corner）
        return hand.corner("right", self.deg)[1]

    @property
    def center(self):          # 球の中心（体の座標）。手前の斜面の内側（hand.corner）
        return hand.corner("right", self.deg)[2]

    @property
    def r_base(self):          # カップの底の円柱の半径: 外の球を真下から 45° まで（刷るとき支え無し）
        return self.r_out * math.sqrt(0.5)

    @property
    def top(self):             # 軸の頂（球の面で軸が通る点）
        return tuple(c + self.r * a for c, a in zip(self.center, self.axis))

    @property
    def r_ear(self):           # 耳の穴の中心の半径
        return self.r_out + self.ear_reach


def unit(polar_from_down, az):
    """真下から polar・方位 az（度）の単位ベクトル。"""
    t, a = math.radians(polar_from_down), math.radians(az)
    return (math.sin(t) * math.cos(a), math.sin(t) * math.sin(a), -math.cos(t))


def board_to_cup(p, b, xy):
    """基板の座標 → カップの座標の (x, y)。基板は表 F を下（球と反対）へ向けて裏返し、光学中心を軸に。
    裏返しは x 軸まわり（KiCad の y 下向きがそのまま上から見た +y になる）、そのあと yaw だけ回す。"""
    x, y = xy[0] - b.optical[0], xy[1] - b.optical[1]
    t = math.radians(p.yaw)
    return (x * math.cos(t) - y * math.sin(t), x * math.sin(t) + y * math.cos(t))


def _box(x0, y0, x1, y1, z0, z1):
    return Pos((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2) * Box(x1 - x0, y1 - y0, z1 - z0)


def _cyl(x, y, z0, z1, d):
    return Pos(x, y, (z0 + z1) / 2) * Cylinder(d / 2, z1 - z0)


def _bbox_cup(p, b, pts_r):
    """基板の座標の [(x, y, 半幅)] を、カップの座標の外接矩形に。"""
    q = [(*board_to_cup(p, b, (x, y)), h) for x, y, h in pts_r]
    return (min(x - h for x, _, h in q), min(y - h for _, y, h in q),
            max(x + h for x, _, h in q), max(y + h for _, y, h in q))


def pockets(p, b):
    """カップの底に開ける窓と窪み（カップの座標）。[(名前, (x0, y0, x1, y1), 空洞まで抜くか)]。
      - 窓（抜く）: 基板の切り欠き＋レンズのつば（向きが分からないので縦横の両方）。光の通り道
      - 窪み（浅い）: 球の側に出るもの 1 つずつ（センサーの足のはんだ）。
        1 つの外接矩形にまとめると、U1 の端の足とインサートの下穴の間が 0.5 になった"""
    out = []
    lm, m = S.TB_LENS_MARGIN, p.pocket_margin
    x0, y0, x1, y1 = b.cutout
    out.append(("cutout", _grow(_bbox_cup(p, b, [(x0, y0, 0), (x1, y1, 0)]), lm), True))
    lw, ll = S.TB_LENS_FLANGE
    ox, oy = b.optical
    for w, h in ((lw, ll), (ll, lw)):
        out.append((f"lens{w:g}x{h:g}", _grow(_bbox_cup(p, b, [(ox - w / 2, oy - h / 2, 0), (ox + w / 2, oy + h / 2, 0)]), lm),
                    True))
    for ref, items in b.back_items.items():
        for i, it in enumerate(items):
            out.append((f"{ref}.{i + 1}", _grow(_bbox_cup(p, b, [it]), m), False))
    return out


def _grow(r, m):
    return (r[0] - m, r[1] - m, r[2] + m, r[3] + m)


def holes_cup(p, b):
    """センサー基板の取付穴（カップの座標の x, y, 径）。"""
    return [(*board_to_cup(p, b, (x, y)), d) for x, y, d in b.holes]


# ---------------------------------------------------------------------------
# カップ（刷る物）
# ---------------------------------------------------------------------------
def ears(p):
    """耳（フランジ）。上面がカップの縁と同じ高さ。下に 45° の三角の控え（刷るとき支え不要）。"""
    out = None
    top, bot = p.rim, p.rim - p.flange_t
    r0, r1 = p.r_out - 3.0, p.r_ear + p.ear_w / 2     # 外の球に 3.0 食い込ませる（控えの下の端が球に掛かる）
    for az in p.flange_az:
        ear = _box(r0, -p.ear_w / 2, r1, p.ear_w / 2, bot, top)
        drop = r1 - r0                      # 45°
        prof = Polygon((r0, bot + EPS), (r1, bot + EPS), (r0, bot - drop), align=None)
        g = Rot(90, 0, 0) * extrude(prof, p.ear_w)     # 押し出しの向きは確かめて中央へ寄せる（一度 7 横へずれた）
        gb = g.bounding_box()
        gusset = Pos(0, -(gb.min.Y + gb.max.Y) / 2, 0) * g
        part = Rot(0, 0, az) * (ear + gusset)
        out = part if out is None else out + part
    return out


def ear_holes(p):
    """耳の M2 のバカ穴と下のざぐり（カップの座標）。"""
    out = None
    for az in p.flange_az:
        a = math.radians(az)
        x, y = p.r_ear * math.cos(a), p.r_ear * math.sin(a)
        h = _cyl(x, y, p.rim - p.flange_t - 1, p.rim + 1, p.clear_d)
        h += _cyl(x, y, p.z_bottom - 20, p.rim - p.flange_t, p.cbore_d)
        out = h if out is None else out + h
    return out


def support_sockets(p):
    """支持球の圧入穴。軸は球の中心を向き、底は球の面から支持球 1 個ぶん外（＝止まった球の中心が原点）。"""
    out = None
    for polar, az in zip(p.sup_polar, p.sup_az, strict=True):
        u = unit(polar, az)
        depth_end = p.r + p.sup_d              # 穴の底（中心から）
        start = p.r_in - 2.0                   # 空洞の中から
        length = depth_end - start
        mid = (start + depth_end) / 2
        c = Cylinder(p.sup_hole_d / 2, length)
        # +z の円柱を u へ向ける: y 軸まわりに (180 − polar)、z 軸まわりに az
        h = Pos(u[0] * mid, u[1] * mid, u[2] * mid) * Rot(0, 0, az) * Rot(0, 180 - polar, 0) * c
        if polar > TEARDROP_FROM:
            # 横に近い穴は上側をしずく形に（45° の屋根。刷る向きの上 = カップの +z）
            r = p.sup_hole_d / 2
            up = [0.0 - u[2] * k for k in u]
            up[2] += 1.0
            n = math.sqrt(sum(v * v for v in up))
            up = [v / n for v in up]
            xd = (up[1] * u[2] - up[2] * u[1], up[2] * u[0] - up[0] * u[2], up[0] * u[1] - up[1] * u[0])
            pl = Plane(origin=(u[0] * mid, u[1] * mid, u[2] * mid), x_dir=xd, z_dir=u)
            h += pl.location * Pos(0, r / math.sqrt(2), 0) * Rot(0, 0, 45) * Box(r, r, length)
        out = h if out is None else out + h
    return out


TEARDROP_FROM = 50.0   # 真下からこの角より横の支持の穴は上側をしずく形にする（それより下向きの穴は支え無しで刷れる）


def cup(p=P(), board=None):
    """外は球（半径 r_out・縁の面まで）と、底の円柱（r_base。外の球が真下から 45° より下を向く所を受ける）。"""
    b = board or read_board()
    body = (Sphere(p.r_out) & _cyl(0, 0, -p.r_out - 1, p.rim, 2 * p.r_out + 2)) \
        + _cyl(0, 0, p.z_bottom, -p.r_base + EPS, 2 * p.r_base) + ears(p)
    body -= Sphere(p.r_in)
    body -= ear_holes(p)
    body -= support_sockets(p)
    for t in cut_tools(p, b).values():
        body -= t
    return body


def cut_tools(p=P(), board=None):
    """カップの底から引く立体（名前 → 立体）。窓・窪み・センサー基板のインサートの下穴。"""
    b = board or read_board()
    out = {}
    for name, (x0, y0, x1, y1), through in pockets(p, b):
        out[name] = _box(x0, y0, x1, y1, p.z_bottom - 1, 0.0 if through else p.z_bottom + p.pocket_depth)
    for i, (x, y, _d) in enumerate(holes_cup(p, b)):
        out[f"insert{i}"] = _cyl(x, y, p.z_bottom - 1, p.z_bottom + p.insert_l + p.insert_extra, p.insert_d)
    return out


# ---------------------------------------------------------------------------
# 仮部品（刷らない・買う物と基板）。カップの座標
# ---------------------------------------------------------------------------
def rounded_rect(x0, y0, x1, y1, r, z0, z1):
    out = _box(x0 + r, y0, x1 - r, y1, z0, z1) + _box(x0, y0 + r, x1, y1 - r, z0, z1)
    for x in (x0 + r, x1 - r):
        for y in (y0 + r, y1 - r):
            out += _cyl(x, y, z0, z1, 2 * r)
    return out


def mocks(p=P(), board=None, shim=None):
    """名前 → 立体。shim を渡すとその厚みで組む（既定は p.shim）。"""
    b = board or read_board()
    s = p.shim if shim is None else shim
    zb = p.z_bottom - s                       # 基板の裏 B（球の側）
    zf = zb - b.thickness                     # 基板の表 F
    out = {"ball": Sphere(p.r)}
    for i, (polar, az) in enumerate(zip(p.sup_polar, p.sup_az, strict=True)):
        u = unit(polar, az)
        d = p.r + p.sup_d / 2
        out[f"support{i}"] = Pos(u[0] * d, u[1] * d, u[2] * d) * Sphere(p.sup_d / 2)
    # 基板: 外形は角丸の矩形（4 隅を写す）、穴と U1 の切り欠きを抜く
    x0, y0, x1, y1 = b.outline
    corners = [board_to_cup(p, b, q) for q in ((x0, y0), (x1, y1))]
    cx0, cx1 = sorted(c[0] for c in corners)
    cy0, cy1 = sorted(c[1] for c in corners)
    pcb = rounded_rect(cx0, cy0, cx1, cy1, b.corner_r, zf, zb)
    for x, y, d in holes_cup(p, b):
        pcb -= _cyl(x, y, zf - 1, zb + 1, d)
    ux0, uy0, ux1, uy1 = _bbox_cup(p, b, [(b.cutout[0], b.cutout[1], 0), (b.cutout[2], b.cutout[3], 0)])
    pcb -= _box(ux0, uy0, ux1, uy1, zf - 1, zb + 1)
    out["pcb"] = pcb
    # レンズ: つば（足の列の間に入る向き）を基板の裏からレンズ基準面まで
    lw, ll = S.TB_LENS_FLANGE        # 向きが分からない: 長い辺が基板の x・y の 2 通りを置く（検査は両方を見る）
    out["lens"] = Rot(0, 0, p.yaw) * _box(-lw / 2, -ll / 2, lw / 2, ll / 2, zb, zb + p.lens_h)
    out["lens_turned"] = Rot(0, 0, p.yaw) * _box(-ll / 2, -lw / 2, ll / 2, lw / 2, zb, zb + p.lens_h)
    out["under"] = rounded_rect(cx0, cy0, cx1, cy1, b.corner_r, zf - S.TB_UNDER_ROOM, zf - EPS)
    wd, wt = S.TB_WASHER
    hd, hh = S.TB_SCREW_HEAD
    for i, (x, y, _d) in enumerate(holes_cup(p, b)):
        if s > 0:
            out[f"shim{i}"] = _cyl(x, y, zb, zb + s, S.TB_SHIM_OD) - _cyl(x, y, zb - 1, zb + s + 1, p.clear_d)
        out[f"washer{i}"] = _cyl(x, y, zf - wt, zf, wd) - _cyl(x, y, zf - wt - 1, zf + 1, p.clear_d)
        seat = zf - wt
        out[f"screw{i}"] = _cyl(x, y, seat - hh, seat, hd) + _cyl(x, y, seat - EPS, seat + S.TB_SCREW_L, 2.0)
    for i, az in enumerate(p.flange_az):
        a = math.radians(az)
        x, y = p.r_ear * math.cos(a), p.r_ear * math.sin(a)
        seat = p.rim - p.flange_t
        out[f"flange_screw{i}"] = _cyl(x, y, seat - hh, seat, hd) + _cyl(x, y, seat - EPS, seat + S.TB_SCREW_L, 2.0)
    return out


@functools.lru_cache(maxsize=None)
def envelope(p):
    """組んだカップ（耳と控え・底・シムを最大に積んだセンサー基板とその下の逃げ）を包む点（カップの座標）。
    体の座標での置き方（hand.corner）が、これを本体基板に当てないように球を沈める。"""
    b = read_board()
    out = [(p.r_out * math.sin(math.radians(t)) * math.cos(math.radians(a)),
            p.r_out * math.sin(math.radians(t)) * math.sin(math.radians(a)), -p.r_out * math.cos(math.radians(t)))
           for t in range(45, 91, 5) for a in range(0, 360, 10)]
    out += [(p.r_base * math.cos(math.radians(a)), p.r_base * math.sin(math.radians(a)), p.z_bottom)
            for a in range(0, 360, 10)]
    x0, y0, x1, y1 = b.outline
    corners = [board_to_cup(p, b, q) for q in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]
    out += [(x, y, z) for x, y in corners for z in (p.z_bottom, lowest_z(p, b))]
    r0, r1 = p.r_out - 3.0, p.r_ear + p.ear_w / 2
    for az in p.flange_az:
        a = math.radians(az)
        for r, w, z in ((r1, p.ear_w / 2, p.rim), (r1, -p.ear_w / 2, p.rim), (r0, p.ear_w / 2, p.rim - p.flange_t - (r1 - r0)),
                        (r0, -p.ear_w / 2, p.rim - p.flange_t - (r1 - r0))):
            out.append((r * math.cos(a) - w * math.sin(a), r * math.sin(a) + w * math.cos(a), z))
    return tuple(out)


def screw_engagement(p=P(), shim=None):
    """センサー基板の M2×L がカップの底のインサートにかかる長さと、先端が下穴の底まで残す長さ。"""
    s = p.shim if shim is None else shim
    _wd, wt = S.TB_WASHER
    into_cup = S.TB_SCREW_L - wt - read_board().thickness - s
    return min(into_cup, p.insert_l), p.insert_l + p.insert_extra - into_cup


# ---------------------------------------------------------------------------
# 体の座標へ・親が呼ぶもの
# ---------------------------------------------------------------------------
def _rotate(p, v):
    """カップの座標の向き → 体の座標の向き（hand.cup_frame の 3 軸）。"""
    ex, ey, ez = hand.cup_frame("right", p.deg)
    return tuple(v[0] * a + v[1] * b + v[2] * c for a, b, c in zip(ex, ey, ez))


def body_location(p=P()):
    ex, _, ez = hand.cup_frame("right", p.deg)
    return Location(Plane(origin=p.center, x_dir=ex, z_dir=ez))


def to_body(shape, p=P()):
    return body_location(p) * shape


def _vec_to_body(p, v, point=True):
    x, y, z = _rotate(p, v)
    if point:
        return (x + p.center[0], y + p.center[1], z + p.center[2])
    return (x, y, z)


def lowest_z(p=P(), board=None):
    """組んだもの（シム最大）のいちばん下（カップの座標）。"""
    b = board or read_board()
    return p.z_bottom - S.TB_SHIM_MAX - b.thickness - S.TB_UNDER_ROOM


def body_cutout(p=P(), down=None, board=None):
    """**体から引く立体（体の座標）。**
      - カップの外形＋TB_BODY_GAP（球の外の面・底の筒・耳と控え・底の下のセンサー基板）: 縁から下へ down（既定はシム最大で組んだときの
        いちばん下＋1）。カップは空の殻の中から入れるので、形どおりに逃げる（縁の太さのまま筒を伸ばすと、傾けた体の
        内側の壁を切る・2026-12-23）。中から窓へ入る道は検査 test_the_cup_goes_in_from_inside が見る
      - 球が上へ抜ける筒（半径 r＋TB_BALL_OPENING_GAP、縁から球の頂上より 60 上まで）
      - 体の側のインサートの下穴（耳の穴の真上、深さ TB_INSERT_L＋TB_INSERT_EXTRA）
    """
    b = board or read_board()
    g = S.TB_BODY_GAP
    z_low = p.rim - (down if down is not None else p.rim - lowest_z(p, b) + 1.0)
    ro, rb = p.r_out + g, p.r_base + g
    below = _box(-3 * ro, -3 * ro, 3 * ro, 3 * ro, z_low, p.rim + EPS)
    env = Sphere(ro)
    if z_low < -math.sqrt(ro * ro - rb * rb):
        env += _cyl(0, 0, max(z_low, p.z_bottom - g), -math.sqrt(ro * ro - rb * rb), 2 * rb)
    if z_low < p.z_bottom - g:      # カップの底より下はセンサー基板（と線の逃げ）だけ。底の筒を下まで伸ばすと 50° で内側の壁を抜けた
        x0, y0, x1, y1 = b.outline
        cs = [board_to_cup(p, b, q) for q in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]
        mx, my = sum(c[0] for c in cs) / 4, sum(c[1] for c in cs) / 4
        k = 1 + 2 * g / min(x1 - x0, y1 - y0)      # 各辺を g 以上外へ
        cs = [(mx + (x - mx) * k, my + (y - my) * k) for x, y in cs]
        env += Pos(0, 0, z_low) * extrude(Polygon(*cs, align=None), p.z_bottom - z_low, dir=(0, 0, 1))
    env = env & below
    r0, r1 = p.r_out - 3.0, p.r_ear + p.ear_w / 2
    foot = p.rim - p.flange_t - (r1 - r0)        # 耳の控えの下の端（envelope と同じ）
    for az in p.flange_az:
        # 耳と 45° の控えの形のまま（四角で切ると、50° で内側の壁を抜けた・2026-12-23）
        side = Polygon((r0, p.rim + EPS), (r1 + g, p.rim + EPS), (r1 + g, p.rim - p.flange_t - 0.42 * g),
                       (r0, foot - 1.42 * g), align=None)
        env += (Rot(0, 0, az) * extrude(Plane.XZ * side, p.ear_w / 2 + g, both=True)) & below
    env += _cyl(0, 0, p.rim - EPS, p.r + 60, 2 * (p.r + S.TB_BALL_OPENING_GAP))
    for az in p.flange_az:
        a = math.radians(az)
        env += _cyl(p.r_ear * math.cos(a), p.r_ear * math.sin(a), p.rim - EPS,
                    p.rim + p.insert_l + p.insert_extra, p.insert_d)
    return to_body(env, p)


def body_insert_points(p=P()):
    """体の側の M2 熱圧入インサート 3 個（体の座標）。
    pos は耳の上面（体の座面）の穴の中心、axis はネジが進む向き（体の中へ・単位ベクトル）。"""
    out = []
    axis = _vec_to_body(p, (0.0, 0.0, 1.0), point=False)
    for az in p.flange_az:
        a = math.radians(az)
        pos = _vec_to_body(p, (p.r_ear * math.cos(a), p.r_ear * math.sin(a), p.rim))
        out.append({"pos": pos, "axis": axis, "hole_d": p.insert_d,
                    "hole_depth": p.insert_l + p.insert_extra, "insert_l": p.insert_l,
                    "screw": f"M2x{S.TB_SCREW_L:g}（耳の下から）"})
    return out


# ---------------------------------------------------------------------------
# 絵
# ---------------------------------------------------------------------------
COLORS = {"cup": "#9fb6d4", "ball": "#f2c14e", "support": "#d1495b", "pcb": "#2a9d8f", "lens": "#8338ec",
          "under": "#cccccc", "shim": "#e76f51", "washer": "#555555", "screw": "#333333",
          "flange_screw": "#333333"}


def _color(name):
    return COLORS.get(re.sub(r"\d+$", "", name), "#999999")


def _font(plt):
    import matplotlib.font_manager as fm
    names = {x.name for x in fm.fontManager.ttflist}
    for f in ("Hiragino Sans", "Hiragino Kaku Gothic ProN", "Noto Sans CJK JP"):
        if f in names:
            plt.rcParams["font.family"] = f
            return


def render(parts, out_png, p=P()):
    """断面図: カップの座標の x=0（支持点の 1 つを通る）と y=0、体の座標の x=球の中心（プレートの前縁と並べて）。"""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import trimesh
    from matplotlib.collections import LineCollection
    from matplotlib.patches import Polygon as MPoly

    from foundry.verify import to_mesh

    _font(plt)
    meshes = {n: to_mesh(s, OUT / "_mesh" / f"{n}.stl")[0] for n, s in parts.items()}
    body = {n: to_mesh(to_body(s, p), OUT / "_mesh" / f"body_{n}.stl")[0] for n, s in parts.items()}
    fig, axes = plt.subplots(1, 3, figsize=(21, 8), dpi=110)
    planes = [((0, 0, 0), (1, 0, 0), (1, 2), "カップの座標 x=0 の断面（横軸 y・縦軸 z）", meshes),
              ((0, 0, 0), (0, 1, 0), (0, 2), "カップの座標 y=0 の断面（横軸 x・縦軸 z）", meshes),
              ((p.center[0], 0, 0), (1, 0, 0), (1, 2), f"体の座標 x={p.center[0]} の断面（横軸 y・縦軸 z）", body)]
    for ax, (org, nrm, (i, j), title, ms) in zip(axes, planes, strict=True):
        for n, m in ms.items():
            seg = trimesh.intersections.mesh_plane(m, plane_normal=nrm, plane_origin=org)   # networkx 不要
            if len(seg):
                ax.add_collection(LineCollection(seg[:, :, [i, j]], colors=_color(n), linewidths=1.6))
        ax.set_aspect("equal")
        ax.autoscale_view()
        ax.grid(True, linewidth=0.3)
        ax.set_title(title, fontsize=10)
    axes[2].add_patch(MPoly([(-54, 0), (54, 0), (54, -1.5), (-54, -1.5)], closed=True, facecolor="#666", alpha=0.6))
    axes[2].set_xlim(-125, -40)
    axes[2].text(-53.5, 0.8, "プレート（上面 z=0・前縁 y=-54）", fontsize=8)
    for ax in axes[:2]:
        ax.axhline(p.z_lens, color="#8338ec", linewidth=0.5, linestyle="--")
        ax.text(ax.get_xlim()[0] + 1, p.z_lens + 0.4,
                f"レンズ基準面 z={p.z_lens:.2f}（球の底 {-p.r:.2f}・差 {p.lens_gap}）", fontsize=8)
    handles = [plt.Line2D([], [], color=c, linewidth=3, label=n) for n, c in COLORS.items() if n != "flange_screw"]
    axes[1].legend(handles=handles, fontsize=7, loc="upper right")
    fig.tight_layout()
    fig.savefig(out_png)
    plt.close(fig)
    return out_png


def render_top(parts, out_png, p=P()):
    """上から（体の座標）: プレートの外形・右半分のキー・球・カップ・耳・体のインサート・センサー基板。"""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Circle, Rectangle

    from foundry.layout import centered
    from foundry.plate import plate_size

    _font(plt)
    keys = PROJ.pieces()["right"]
    pos, _ = centered(keys)
    pw, ph = plate_size(S, keys)
    fig, ax = plt.subplots(figsize=(12, 9), dpi=110)
    ax.add_patch(Rectangle((-pw / 2, -ph / 2), pw, ph, fill=False, edgecolor="#666", linewidth=1.2))
    for (x, y), k in zip(pos, keys, strict=True):
        w, h = 19.05 * k.w_u, 19.05 * k.h_u
        ax.add_patch(Rectangle((x - w / 2 + 0.5, y - h / 2 + 0.5), w - 1, h - 1, fill=False, edgecolor="#aaa"))
    bb = {n: to_body(s, p).bounding_box() for n, s in parts.items()}
    for n in ("pcb", "under"):
        b_ = bb[n]
        ax.add_patch(Rectangle((b_.min.X, b_.min.Y), b_.size.X, b_.size.Y, fill=False, edgecolor=_color(n),
                               linestyle="--", label=n))
    cx, cy = p.center[0], p.center[1]
    ax.add_patch(Circle((cx, cy), p.r_out, fill=False, edgecolor=COLORS["cup"], linewidth=2, label="カップの外形"))
    ax.add_patch(Circle((cx, cy), p.r, fill=False, edgecolor=COLORS["ball"], linewidth=2, label="球（55）"))
    for q in body_insert_points(p):
        ax.add_patch(Circle(q["pos"][:2], p.insert_d / 2, color="k"))
        ax.add_patch(Circle(q["pos"][:2], p.ear_w / 2, fill=False, edgecolor="k", linewidth=0.6))
    for i, (polar, az) in enumerate(zip(p.sup_polar, p.sup_az, strict=True)):
        u = _rotate(p, unit(polar, az))
        d = p.r + p.sup_d / 2
        ax.add_patch(Circle((cx + u[0] * d, cy + u[1] * d), p.sup_d / 2, color=COLORS["support"],
                            label="支持球" if i == 0 else None))
    ax.set_aspect("equal")
    ax.set_xlim(-pw / 2 - 5, pw / 2 + 5)
    ax.set_ylim(cy - p.r_ear - 8, ph / 2 + 5)
    ax.grid(True, linewidth=0.3)
    ax.legend(fontsize=8, loc="upper right")
    ax.set_title(f"上から（体の座標・体の傾き {p.deg:g}°）: 黒丸 = 体の M2 インサート・破線 = センサー基板と下の逃げ", fontsize=10)
    fig.tight_layout()
    fig.savefig(out_png)
    plt.close(fig)
    return out_png


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-stl", action="store_true")
    a = ap.parse_args()
    p, b = P(), read_board()
    c = cup(p, b)
    m = mocks(p, b)
    eng, spare = screw_engagement(p)
    print(f"カップ: 体積 {c.volume / 1000:.1f} cm3・高さ {p.rim - p.z_bottom:.1f}・外径 {2 * p.r_out:.1f}"
          f"・耳の穴の半径 {p.r_ear:.1f}")
    print(f"レンズ基準面 z={p.z_lens:.2f}・基板の裏 {p.z_pcb_back:.2f}・カップの底 {p.z_bottom:.2f}（シム {p.shim}）")
    print(f"センサーのネジ: インサートにかかる {eng:.2f}・下穴の底まで {spare:.2f}")
    print(f"いちばん下（カップの座標）{lowest_z(p, b):.2f} → 体の座標 z={p.center[2] + lowest_z(p, b):.2f}（軸が傾いていないとき）")
    for q in body_insert_points(p):
        print("体のインサート", tuple(round(v, 2) for v in q["pos"]), "軸", tuple(round(v, 3) for v in q["axis"]))
    if a.no_stl:
        return
    OUT.mkdir(parents=True, exist_ok=True)
    export_stl(c, str(OUT / "tb_cup.stl"))                        # 刷る向き（カップの座標）
    export_stl(to_body(c, p), str(OUT / "tb_cup_body.stl"))      # 体の座標（組み立ての確認用）
    for n, s in m.items():
        export_stl(to_body(s, p), str(OUT / f"_mock_{n}.stl"))
    export_stl(body_cutout(p, board=b), str(OUT / "_body_cutout.stl"))
    parts = {"cup": c, **m}
    print(render(parts, OUT / "tb_section.png", p))
    print(render_top(parts, OUT / "tb_top.png", p))
    from foundry.verify import render_3d, to_mesh
    # 刷る向き（上から斜め・下から斜め・横）。耳の下の 45° の控えと底の窓・窪みを見る
    print(render_3d(to_mesh(c, OUT / "_mesh" / "cup.stl")[0], OUT / "tb_cup_3d.png",
                    views=((30, -60), (-35, -60), (0, -90))))


if __name__ == "__main__":
    main()
