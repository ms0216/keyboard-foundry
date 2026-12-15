"""1 つの塊の体（決定記録 docs/decisions/2026-12-15-monolith.md）。**机の座標**で作る（傾きごとに形が違う）。

    .venv/bin/python3 projects/hhkb_tented/tools/gen_shell.py [傾き ...]

座標:
  - 体の座標（gen_case と同じ）: キー領域の中心が原点・プレートの上面が z 0・+y が奥。傾ける前
  - 机の座標: 机が z 0。体の座標を、外側の上の縁（キーの面の外側の縁）が高さ H_LOW に来るように傾ける
体の外形: 上の縁の 4 隅・角の面の八角形の枠と、それらを机へ真下に落とした点の凸包（Omnis と同じ凹みの無い塊）を、
角の面で切る。殻は外形の面をどれも壁の厚みだけ内へ寄せてくり抜く（底は開けて底板で閉じる）。
角の面と玉の中心は Omnis の値をキーの面の座標で写す（spec の OMNIS_*・hand.arc の親指の休む所から）。
"""

import math
import sys
from pathlib import Path

import numpy as np
from build123d import Box, Face, Plane, Pos, Rot, Shell, Solid, Vector, Wire, export_stl
from scipy.spatial import ConvexHull, HalfspaceIntersection

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gen_case as g      # noqa: E402
import hand               # noqa: E402

S = g.S
OUT = g.BUILD / "hhkb_tented" / "shell"


def rim(half):
    """体の上の縁（キーの面の外形＝プレート＋隙＋壁）(x0, y0, x1, y1)（体の座標）。"""
    w, h = g.plate_dims(half)
    o = S.CASE_GAP + S.CASE_WALL
    return -w / 2 - o, -h / 2 - o, w / 2 + o, h / 2 + o


def to_desk(half, deg):
    """体の座標 → 机の座標の Location。外側の上の縁を机の上 H_LOW に置き、内側を deg 上げる。"""
    x0, _, x1, _ = rim(half)
    if half == "left":
        return Pos(x0, 0, S.H_LOW) * Rot(0, -deg, 0) * Pos(-x0, 0, 0)
    return Pos(x1, 0, S.H_LOW) * Rot(0, deg, 0) * Pos(-x1, 0, 0)


def desk_point(half, deg, p):
    return np.array(tuple((to_desk(half, deg) * Pos(*p)).position))


def desk_dir(half, deg, v):
    return desk_point(half, deg, v) - desk_point(half, deg, (0, 0, 0))


def facet(half, deg):
    """角の面 (面の上の点, 外向きの法線) と玉の中心（机の座標）。左は右と左右対称の所（ホイールとクリック）。"""
    s = g.inner_sign(half)
    tx, ty = hand.arc(half, 0.0)
    du, dv, dw = S.OMNIS_BALL_FROM_THUMB
    c = desk_point(half, deg, (tx + s * du, ty + dv, dw - S.BALL_SINK))
    nu, nv, nw = S.OMNIS_FACET_N
    n = desk_dir(half, deg, (s * nu, nv, nw))
    n = n / np.linalg.norm(n)
    return c + n * (S.TB_BALL_D / 2 - S.TB_BALL_PROTRUDE), n, c


def frame(half, deg):
    """角の面の八角形の枠（机の座標の 8 点）。面の中で水平に近い向き u と、それに直角な v。"""
    q, n, _ = facet(half, deg)
    u = np.cross((0.0, 0.0, 1.0), n)
    u /= np.linalg.norm(u)
    v = np.cross(n, u)
    return [q + S.FACET_FRAME_R * (math.cos(a) * u + math.sin(a) * v)
            for a in (math.pi / 8 + k * math.pi / 4 for k in range(8))]


def hull_points(half, deg):
    """体の外形の凸包の点: 上の縁の 4 隅・その真下の机の 4 点・角の面の枠・その真下の机の点（Omnis のスカートを鉛直に）。"""
    x0, y0, x1, y1 = rim(half)
    top = [desk_point(half, deg, (x, y, 0.0)) for x in (x0, x1) for y in (y0, y1)]
    fr = frame(half, deg)
    pts = top + fr
    return np.array(pts + [p * (1, 1, 0) for p in pts])


def planes(half, deg):
    """外形の面（凸包の面の方程式 a·x + d <= 0 を中とする）に、角の面そのものを足した組。"""
    h = ConvexHull(hull_points(half, deg))
    eq = [tuple(e) for e in h.equations]
    q, n, _ = facet(half, deg)
    eq.append((*n, -float(n @ q)))
    return np.array(eq)


def solid_from_planes(eq, inside):
    """面の組の中（凸）を Solid に。inside は中の 1 点。"""
    hs = HalfspaceIntersection(eq, inside)
    h = ConvexHull(hs.intersections)
    faces = []
    for simplex in h.simplices:
        pts = [Vector(*hs.intersections[i]) for i in simplex]
        faces.append(Face(Wire.make_polygon(pts, close=True)))
    return Solid(Shell(faces))


def inside_point(half, deg):
    x0, y0, x1, y1 = rim(half)
    return desk_point(half, deg, ((x0 + x1) / 2, (y0 + y1) / 2, -20.0))


def outer(half, deg):
    return solid_from_planes(planes(half, deg), inside_point(half, deg))


def shell(half, deg):
    """殻: 外形の面をどれも壁 CASE_WALL だけ内へ寄せた形でくり抜く。底（机の面）は寄せずに下へ抜く（底板で閉じる）。
    上はプレートの穴（棚 LEDGE_W を残す）。"""
    W = S.CASE_WALL
    eq = planes(half, deg).copy()
    bottom = np.isclose(eq[:, 2], -1.0) & np.isclose(eq[:, 3], 0.0, atol=1e-6)
    eq[:, 3] += np.where(bottom, -5.0, W)        # 机の面は 5 下へ（抜く）・ほかは W 内へ
    body = outer(half, deg) - solid_from_planes(eq, inside_point(half, deg))
    w, h = g.plate_dims(half)
    wi, hi_ = w / 2 + S.CASE_GAP, h / 2 + S.CASE_GAP
    L = to_desk(half, deg)
    body = body - L * g.box(-wi, -hi_, g.PLATE_BOTTOM, wi, hi_, 1.0)
    body = body - L * g.box(-wi + S.LEDGE_W, -hi_ + S.LEDGE_W, -60, wi - S.LEDGE_W, hi_ - S.LEDGE_W, g.PLATE_BOTTOM + g.EPS)
    return body


def main():
    degs = [float(a) for a in sys.argv[1:]] or list(S.SHELL_DEGS)
    OUT.mkdir(parents=True, exist_ok=True)
    for deg in degs:
        for half in S.PIECES:
            b = shell(half, deg)
            p = OUT / f"shell_{half}_{deg:g}.stl"
            export_stl(b, str(p))
            bb = b.bounding_box()
            print(f"{half} {deg:g}°: 体積 {b.volume / 1000:.1f} cm³・高さ {bb.max.Z:.1f}・幅 {bb.max.X - bb.min.X:.1f}", p)


if __name__ == "__main__":
    main()
