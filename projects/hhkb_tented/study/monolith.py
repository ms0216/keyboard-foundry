"""一体の体（Omnis の作り方）を HHKB の基板の大きさで作ってみる構想の模型。検査ではなく、形を見るための道具。

    .venv/bin/python3 projects/hhkb_tented/study/monolith.py [角度 ...]   → build/hhkb_tented/monolith/<角度>/*.stl・facts.json

作り方（Omnis case/a の A-5.3 以降と同じ考え方）:
  1. 体は凹みの無い 1 つの塊: キーの面（プレートの外形＋壁）を角度だけ傾け、その 4 隅と、それを机へ真下に落とした 4 点の凸包
  2. 手前の内側の角を 1 枚の平らな面（角の面）で切り落とす。面は**右の玉の軸に直角**で、玉が面から TB_BALL_PROTRUDE 出る所。
     玉の中心と軸は親指の型から決めた値（gen_trackball.P・hand.py）をそのまま使う
  3. 左は右の玉の置き場を、手の付け根（CMC）に対して鏡に写した所に同じ面を作り、ホイールとクリックを載せる
"""

import json
import math
import sys
from pathlib import Path

import numpy as np
import trimesh
from build123d import Pos

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import gen_case as g          # noqa: E402
import hand                    # noqa: E402
import render_case as rc       # noqa: E402

S = g.S
OUT = g.BUILD / "hhkb_tented" / "monolith"


def to_desk(half, deg):
    """体の座標 → 机の座標の 4×4（gen_case.body_to_desk と同じ）。"""
    loc = g.body_to_desk(half, deg)
    o = np.array(tuple((loc * Pos(0, 0, 0)).position))
    m = np.eye(4)
    for i, e in enumerate(np.eye(3)):
        m[:3, i] = np.array(tuple((loc * Pos(*e)).position)) - o
    m[:3, 3] = o
    return m


def tmesh(part):
    p = OUT / "_tmp.stl"
    from build123d import export_stl
    export_stl(part, str(p))
    return trimesh.load(str(p))


# Omnis（e-sp9/omnis-keyboard・case/a/omnis_a/params.py・A-5.7.5）の右の玉を、キーの面の座標（傾ける前・内側が +u・
# 奥が +v・キーの面の法線が +w）に直した値。親指の主キー（Enter・enter_at (64, -25.5)）からの差。
# 出し方: 玉の中心（机）(76.5, -18, 43.5)・傾き 50°（shell.posture）・机の上の高さ base_height ≈ h_low 14（README の高さ 83.4 から
# 逆算して合う）。面の法線（机）yaw 35°・elev 15° も同じ回転でキーの面の座標へ。**試し刷りで手で確かめた配置（2026-12-12）**
OMNIS_BALL_FROM_THUMB = (-3.0, 7.5, -39.6)        # (内側へ・奥へ・キーの面から上へ) mm。±0.7（base_height の幅）
OMNIS_FACET_N = (0.707, -0.554, -0.440)           # (内側・奥・上) の単位ベクトル
BALL_SINK = 2.5     # [構想] Omnis の位置からキーの面の奥へ足す量。HHKB の本体基板（ソケットの下まで）とカップの外の間を
                    # 1.4 mm 空ける（0 だと 1.1 mm 重なる・2.0 で 0.9・2.5 で 1.4。肉の下限 TB_MIN_WALL 1.2 を越える所）
CUP_R = S.TB_BALL_D / 2 + S.TB_CUP_GAP + S.TB_CUP_WALL   # カップの外の半径
LEFT_DEPTH = (22.0, 10.0)   # [構想] 左の部品（エンコーダ・クリックのスイッチ）が面の奥に要る球の半径と、その中心の面からの深さ


def place(half, deg):
    """親指の休む所（hand.arc(half, 0)・スペースの上）から Omnis と同じ差の所に玉の中心。(面の点, 法線, 中心)（机の座標）。"""
    M = to_desk(half, deg)
    s = g.inner_sign(half)
    tx, ty = hand.arc(half, 0.0)
    du, dv, dw = OMNIS_BALL_FROM_THUMB
    c = (M @ (tx + s * du, ty + dv, dw - BALL_SINK, 1))[:3]
    nu, nv, nw = OMNIS_FACET_N
    n = M[:3, :3] @ np.array((s * nu, nv, nw))
    return c + n * (S.TB_BALL_D / 2 - S.TB_BALL_PROTRUDE), n, c


def keep_out(half, deg):
    """角の部品が入ってはいけない所の点（机の座標）: 本体基板からソケットの下まで・キーキャップ。"""
    M = to_desk(half, deg)
    ms = rc.mocks(half)
    w, h = g.plate_dims(half)
    xs, ys = np.linspace(-w / 2, w / 2, 60), np.linspace(-h / 2, h / 2, 40)
    pts = [(x, y, z, 1) for x in xs for y in ys for z in (g.SOCKET_BOTTOM, 0.0)]
    under = (np.array(pts) @ M.T)[:, :3]
    caps = trimesh.sample.sample_surface(tmesh(ms["caps"]).apply_transform(M), 20000, seed=1)[0]
    return under, caps


def clear(half, deg, ko):
    """角の部品が基板（ソケットの下まで）・キャップに当たらない余り（mm・負なら当たる）。"""
    q, n, c = place(half, deg)
    under, caps = ko
    if half == "right":
        return dict(pcb=round(float(np.linalg.norm(under - c, axis=1).min() - CUP_R), 1),
                    caps=round(float(np.linalg.norm(caps - c, axis=1).min() - S.TB_BALL_D / 2), 1))
    r, dep = LEFT_DEPTH
    return dict(pcb=round(float(np.linalg.norm(under - (q - n * dep), axis=1).min() - r), 1))


def body(half, deg):
    """凸包の体（机の座標）から角を切り落とす。"""
    w, h = g.plate_dims(half)
    o = S.CASE_GAP + S.CASE_WALL
    x0, x1, y0, y1 = -w / 2 - o, w / 2 + o, -h / 2 - o, h / 2 + o
    M = to_desk(half, deg)
    top = np.array([(x, y, 0.0, 1.0) for x in (x0, x1) for y in (y0, y1)]) @ M.T
    pts = np.vstack([top[:, :3], top[:, :3] * (1, 1, 0)])
    m = trimesh.convex.convex_hull(pts)
    q, n, _ = place(half, deg)
    return cut(m, q, n), q, n


def cut(m, q, n):
    """凸の m を、面 (q, n) の外（n の側）を捨てて切る。凸なので、残る頂点と、面を横切る辺の交点の凸包。"""
    s = (m.vertices - q) @ n
    pts = [m.vertices[s <= 0]]
    for i, j in m.edges_unique:
        if s[i] * s[j] < 0:
            t = s[i] / (s[i] - s[j])
            pts.append([m.vertices[i] + t * (m.vertices[j] - m.vertices[i])])
    return trimesh.convex.convex_hull(np.vstack(pts))


def devices(half, deg):
    """角の面に載せる物（机の座標）。右は玉、左はホイール 1 つとクリック 2 つの仮の形。"""
    q, n, c = place(half, deg)
    out = {}
    if half == "right":
        b = trimesh.creation.icosphere(subdivisions=4, radius=S.TB_BALL_D / 2)
        b.apply_translation(c)
        out["ball"] = b
    else:
        # 面の上の 2 軸（u: 面の中で水平に近い向き・v: それに直角）
        u = np.cross((0, 0, 1), n)
        u /= np.linalg.norm(u)
        v = np.cross(n, u)
        frame = np.eye(4)
        frame[:3, 0], frame[:3, 1], frame[:3, 2], frame[:3, 3] = u, v, n, q
        wheel = trimesh.creation.cylinder(radius=9.8, height=7.0, sections=48)
        wheel.apply_transform(trimesh.transformations.rotation_matrix(math.pi / 2, (0, 1, 0)))
        wheel.apply_translation((0, 9.0, 4.0))
        caps = [trimesh.creation.box((18.0, 18.0, 6.0)) for _ in range(2)]
        caps[0].apply_translation((-11.0, -11.0, 5.0))
        caps[1].apply_translation((11.0, -11.0, 5.0))
        for k, m in (("wheel", wheel), ("pod_caps", trimesh.util.concatenate(caps))):
            m.apply_transform(frame)
            out[k] = m
    return out


def main():
    degs = [float(a) for a in sys.argv[1:]] or [28.0, 35.0, 50.0]
    facts = {}
    for deg in degs:
        d = OUT / f"{deg:g}"
        d.mkdir(parents=True, exist_ok=True)
        for f in d.glob("*.stl"):
            f.unlink()
        gap = 160.0
        style = {}
        for half in S.PIECES:
            M = to_desk(half, deg)
            x0, _, x1, _ = g.body_rect(half)
            shift = np.eye(4)
            shift[0, 3] = (-x1 - gap / 2) if half == "left" else (-x0 + gap / 2)
            b, q, n = body(half, deg)
            ms = rc.mocks(half)
            parts = {"body": b, **devices(half, deg),
                     **{k: tmesh(ms[k]).apply_transform(M) for k in ("caps", "pcb")}}
            parts["plate"] = tmesh(g.plate_part(half)).apply_transform(M)
            for k, m in parts.items():
                m.apply_transform(shift)
                m.export(d / f"{half}_{k}.stl")
                style[f"{half}_{k}"] = [rc.COLORS.get(k, {"pod_caps": "#e8e4dc"}.get(k, "#888888")), 1.0]
            c = place(half, deg)[2]
            facts[f"{deg:g}_{half}"] = dict(
                clear=clear(half, deg, keep_out(half, deg)), height=round(float(b.bounds[1][2]), 1),
                width=round(float(b.extents[0]), 1), depth=round(float(b.extents[1]), 1),
                ball_center_z=round(float(c[2]), 1) if half == "right" else None,
                pcb_beyond_facet_mm=round(float(((parts["pcb"].vertices - (q + shift[:3, 3])) @ n).max()), 1))
        (d / "style.json").write_text(json.dumps(style))
    (OUT / "facts.json").write_text(json.dumps(facts, ensure_ascii=False, indent=1))
    print(json.dumps(facts, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
