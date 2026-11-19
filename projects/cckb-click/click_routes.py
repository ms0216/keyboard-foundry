"""cckb-click の行列の配線を決まった形で引く計画。**寸法は持たない**（spec.py・click_layout.py から読む）。

    表 F.Cu  スイッチのランドどうし（同じ番号の 2 つ・空きランド）を本体の下で結ぶ横線（奥の列 = 列の網・手前の列 = スイッチとダイオードの間）
             手前右のランド → ダイオードのアノード（真下へ縦の 1 本）
             ダイオードのカソード → 行のバス（キーの中心から ROW_BUS_DY の高さの横一直線・段ごとに 1 本）
             奥右のランド → 列を裏へ落とすビア（COL_VIA・幅の広いキーは COL_VIA_WIDE）
    裏 B.Cu  列: 上の段のビア → 下へ → 段の境目で横に渡り → 下の段のビアへ（裏には部品が無い）

**板の上のパッドの実際の位置から引く**（pcbnew が回転まで解いた世界座標。tools/route_pcb.py が板を読んで渡す）。
線と板の物（パッド・穴・ねじの頭の禁止域・外形）の間隔は、CCKB の matrix_routes.Obstacles で自分で確かめる（近ければ落とす）。
XIAO から行のバスまでも決まった形で引く（spec.XIAO_ESCAPE）。最後の判定は KiCad の DRC。
595 から列までも決まった形で引く（fanout）。電池の＋（VBAT_IN）も決まった形（vbat_in_run）。
XIAO と 595 の角（corner_run）・拡張キット（kit_run）も決まった形。自動配線は使わない（2026-11-19・docs/kits-study.md §8.1）。

KiCad の Python（3.9）からも読むので標準ライブラリだけ。座標は CAD（Y 上向き・mm）。
"""

import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
for _p in (str(ROOT), str(HERE), str(ROOT / "projects" / "cckb")):
    if _p not in sys.path:
        sys.path.append(_p)

import click_layout                                # noqa: E402
import matrix_routes as mr                         # noqa: E402  （CCKB の物を**道具として**借りる: Obstacles・clashes・距離）
from foundry.layout import UNIT                    # noqa: E402

F, B = "F.Cu", "B.Cu"
# ランドどうしを結ぶ線が部品（595）に当たるとき: 595 の本体の下（2 列のピンの間）を通す。ランドの列から、キーの中心線の側へ
# spec.LINK_UNDER 寄せる。縦の脚は、ランドの中心から LINK_LEG（ランドの端から 0.625）。
# **595 を線で囲まない**（外を回すと、595 のピンから表で出る道が無くなり、Freerouting が列を繋げなかった）
LINK_LEG = 2.0
# 行のバスの左端を LEFT へ伸ばした所にビアを置き、XIAO からの裏の線を受ける
ROW_VIA_DX = 2.0
# 列が段の境目を横に渡る高さを、境目からずらす候補（近い順）。境目の真上は、表の柱の下で、裏には何も無い
CROSS_OFFSETS = (0.0, 0.6, -0.6, 1.2, -1.2, 1.8, -1.8, 2.4, -2.4)


def _r(p):
    return (round(p[0], 4), round(p[1], 4))


def fanout(lay, by, col_vias, segs, lay_seg, put_via):
    """595（U1 = 列 0〜7・U2 = 列 8〜14）から列へ。表の、段 FANOUT_ROW のすぐ奥の帯を横の束で走る（spec の FANOUT_*）。

    奥の列のピン（Q1〜Q7）: ピンから奥へ上がり、束の中の自分の高さで右へ走り、行き先の x で手前へ下りる。行き先は
      - その列の段 FANOUT_ROW のキーの「列を裏へ落とすビア」（もうある。そこへ表の線で下りる）
      - U のいるキー自身の列（列 1）は、右の空きランドの奥左のランド
      - 段 FANOUT_ROW にキーの無い列（列 12）は、その列の裏の縦線の上に新しいビア
    手前の列の Q0（U1 = 列 0・U2 = 列 8）: ピンの手前のビアで裏へ落ち、595 の下を奥へ抜けて、束の中のビアで表へ戻る。
      列 0 は左へ走り、左 Ctrl のビアの真下で裏へ落ちて上がる。列 8 は束のいちばん奥を右へ走り、列 8 の裏の縦線の上のビアで終わる。
    高さの順: U1 の線（行き先が近い順に手前から）→ 列 0 → U2 の線（同じ順）→ 列 8。**ピンから上がる線が、ほかの線をまたがない**
    （ピンは右ほど行き先が近い = 低い。U2 は U1 の左にあり、U2 の線は U1 の線より奥）。またぎは最後に clashes が見る。"""
    s = lay.s
    row_y = lay.rows()[s.FANOUT_ROW]
    y0 = row_y + s.FANOUT_Y0
    host = next(k for k in lay.keys if k.r == s.FANOUT_ROW and lay.hole(k)[0] < s.PART_AT["U1"][0] < lay.hole(k)[2])
    row_via = {net: v for net, lst in col_vias.items() for r, v, i in lst if r == s.FANOUT_ROW}

    def bottom_vertical(net, y, skip_x=None):
        xs = [a[0] for n, layer, a, b in segs if n == net and layer == B and a[0] == b[0] and a[0] != skip_x
              and min(a[1], b[1]) <= y <= max(a[1], b[1])]
        if len(xs) != 1:
            raise ValueError(f"{net}: 高さ {y} を通る裏の縦線が {len(xs)} 本")
        return xs[0]

    def pins(ref):
        north, south = [], None
        for (r, num), ps in by.items():
            if r != ref or not re.fullmatch(r"COL\d+", ps[0]["net"]):
                continue
            (north.append(ps[0]) if ps[0]["y"] > s.PART_AT[ref][1] else None)
            if ps[0]["y"] < s.PART_AT[ref][1]:
                south = ps[0]
        if south is None or len(north) < 6:
            raise ValueError(f"{ref}: 奥の列の出力 {len(north)} 本・手前の列の出力 {south}")
        return sorted(north, key=lambda p: -p["x"]), south          # 右のピンから

    level = 0.0
    done = {}
    for ref in ("U1", "U2"):
        north, q0 = pins(ref)
        targets = []
        for p in north:
            net = p["net"]
            if net == f"COL{host.c}":
                pad = min(by[(f"SWB{host.i}", "1")], key=lambda q: q["x"])      # 自分のキー: 右の空きランドの奥左
                targets.append((pad["x"], p, (pad["x"], pad["y"]), False))
            elif net in row_via:
                targets.append((row_via[net][0], p, row_via[net], False))
            else:
                targets.append((None, p, None, True))
        for i, (tx, p, end, new_via) in enumerate(targets):
            if tx is None:
                targets[i] = (bottom_vertical(p["net"], y0 + 2.0), p, None, True)
        order = sorted(targets, key=lambda t: t[0])
        if [t[1]["num"] for t in order] != [p["num"] for p in north]:
            raise ValueError(f"{ref}: 行き先の近い順 {[t[1]['net'] for t in order]} とピンの右からの順 {[p['net'] for p in north]} が違う"
                             "（ピンから上がる線がほかの線をまたぐ）")
        for tx, p, end, new_via in order:
            y = round(y0 + level, 4)
            net = p["net"]
            if new_via:
                # 新しいビア: 線の端から手前へ 0.3 下りた所（奥の隣の線から 0.7）。手前の線はもう終わっている
                v = (tx, round(y - 0.3, 4))
                lay_seg(net, F, [(p["x"], p["y"]), (p["x"], y), (tx, y), v], f"{ref}→{net}")
                put_via(net, v)
            else:
                lay_seg(net, F, [(p["x"], p["y"]), (p["x"], y), (tx, y), end], f"{ref}→{net}")
            done[net] = y
            level += s.FANOUT_PITCH
        # Q0: 手前のビア → 裏で奥へ → 束の中のビア
        level += s.FANOUT_VIA_GAP - s.FANOUT_PITCH
        y = round(y0 + level, 4)
        net = q0["net"]
        va = (q0["x"], round(s.PART_AT[ref][1] - s.FANOUT_HOP_DY, 4))
        vb = (q0["x"], y)
        lay_seg(net, F, [(q0["x"], q0["y"]), va], f"{ref}→{net}（手前のビア）")
        put_via(net, va)
        lay_seg(net, B, [va, vb], f"{ref}→{net}（595 の下）")
        put_via(net, vb)
        if ref == "U1":
            # 列 0: 左へ。いちばん下のキー（左 Ctrl）のビアの真下で裏へ落ち、そのビアまで上がる
            r, v, i = max(col_vias[net])
            vc = (v[0], y)
            lay_seg(net, F, [vb, vc], f"{ref}→{net}（左へ）")
            put_via(net, vc)
            lay_seg(net, B, [vc, v], f"{ref}→{net}（SW{i} のビアへ）")
        else:
            tx = bottom_vertical(net, y, skip_x=_r(vb)[0])
            lay_seg(net, F, [vb, (tx, y)], f"{ref}→{net}（右へ）")
            put_via(net, (tx, y))
        done[net] = y
        level += s.FANOUT_VIA_GAP
    if len(done) != 15:
        raise ValueError(f"595 から引いた列が {len(done)} 本（15 本のはず）: {sorted(done)}")
    return done


def power_run(lay, by, segs, obs):
    """電源の長い線（spec.POWER_RUN・表・太さ POWER_TRACK_W）。[(net, layer, a, b)]。
    frm のランドから、段 row のバスの POWER_RUN_BELOW 手前を右へ走り、to のパッドの左 jog で手前へ下りてパッドへ入る。
    板の物との間隔は太い線の半幅で、ほかの決まった線との間隔も見る。近ければ落とす。"""
    s = lay.s
    how = s.POWER_RUN
    net = how["net"]
    a = by[tuple(how["frm"])][0]
    b = by[tuple(how["to"])][0]
    if a["net"] != net or b["net"] != net:
        raise ValueError(f"{net}: 端のパッドの網が {a['net']}・{b['net']}")
    y = round(lay.rows()[how["row"]] + s.ROW_BUS_DY - s.POWER_RUN_BELOW, 4)
    if abs(a["y"] - y) > 1e-3:
        raise ValueError(f"{net}: {how['frm']} の高さ {a['y']} が線の高さ {y} でない（spec.TP_VSW_AT）")
    xj = round(b["x"] - how["jog"], 4)
    pts = [(a["x"], y), (xj, y), (xj, b["y"]), (b["x"], b["y"])]
    half = s.POWER_TRACK_W / 2
    out = []
    for p, q in zip(pts, pts[1:]):
        bad = obs.problems(net, F, p, q, half=half)
        bad += [(m, c, d) for m, layer, c, d in segs
                if layer == F and m != net and mr.seg_seg_dist(p, q, c, d) < mr.CLEAR + half + mr.HALF_W - 1e-9]
        if bad:
            raise ValueError(f"{net} {p}->{q} が近い: {bad[:3]}")
        out.append((net, F, _r(p), _r(q)))
    return out


def sense_run(lay, by, vpad, lay_seg, put_via):
    """電池電圧の線（spec.SENSE_RUN）。XIAO のパッド内ビア → 裏を左の縁へ寄せて上がる → ビア → 表で分圧の中点の 2 つのパッドへ。"""
    how = lay.s.SENSE_RUN
    net = how["net"]
    if net not in vpad:
        raise ValueError(f"{net}: XIAO のパッド内ビアが無い")
    x0, y0 = vpad[net]
    a = by[tuple(how["to"])][0]
    b = by[tuple(how["link"])][0]
    if a["net"] != net or b["net"] != net:
        raise ValueError(f"{net}: 端のパッドの網が {a['net']}・{b['net']}")
    v = (how["lane_x"], how["via_y"])
    lay_seg(net, B, [(x0, y0), (x0, how["turn_y"]), (how["lane_x"], how["turn_y"]), v], "XIAO→分圧")
    put_via(net, v)
    lay_seg(net, F, [v, (a["x"], how["via_y"]), (a["x"], a["y"])], "分圧の中点へ")
    if abs(a["y"] - b["y"]) > 1e-3:
        raise ValueError(f"{net}: 分圧の 2 つのパッドの高さが違う")
    lay_seg(net, F, [(a["x"], a["y"]), (b["x"], b["y"])], "分圧の中点どうし")


def cap_land_run(lay, by, wide, segs, obs):
    """載せないコンデンサのランド C_BAT の 1 番（VBAT_SW）を、電源の長い線の縦の区間へ横にまっすぐ繋ぐ（表・電源の太さ）。"""
    s = lay.s
    net = s.POWER_RUN["net"]
    p = by[("C_BAT", "1")][0]
    if p["net"] != net:
        raise ValueError(f"C_BAT.1 の網が {p['net']}")
    vert = [(a, b) for m, layer, a, b in wide if m == net and a[0] == b[0] and min(a[1], b[1]) <= p["y"] <= max(a[1], b[1])]
    if len(vert) != 1:
        raise ValueError(f"C_BAT.1 の高さ {p['y']} を通る {net} の縦の区間が {len(vert)} 本")
    a, b = (p["x"], p["y"]), (vert[0][0][0], p["y"])
    half = s.POWER_TRACK_W / 2
    bad = obs.problems(net, F, a, b, half=half)
    bad += [(m, c, d) for m, layer, c, d in segs
            if layer == F and m != net and mr.seg_seg_dist(a, b, c, d) < mr.CLEAR + half + mr.HALF_W - 1e-9]
    if bad:
        raise ValueError(f"{net} {a}->{b} が近い: {bad[:3]}")
    return [(net, F, _r(a), _r(b))]


def vbat_in_run(lay, by, segs, obs_f, obs_b, put_via):
    """電池の＋（spec.VBAT_IN_RUN）。クリップの左右の＋のランドを電池の下の裏で結び、右のランドから電源スイッチの共通の端子へ。
    [(net, layer, a, b)]（電源の太さ）。"""
    s = lay.s
    how = s.VBAT_IN_RUN
    net = how["net"]
    plus = sorted(by[(how["clip"], "1")], key=lambda q: q["x"])
    t = by[tuple(how["to"])][0]
    if len(plus) != 2 or any(q["net"] != net for q in plus + [t]):
        raise ValueError(f"{net}: クリップの＋のランド {len(plus)} 個・網 {[q['net'] for q in plus + [t]]}")
    le, ri = plus
    if abs(le["y"] - ri["y"]) > 1e-3 or not (ri["x"] < how["riser_x"] < t["x"]) or not (how["under_y"] < ri["y"] < t["y"]):
        raise ValueError(f"{net}: ランドと端子の並びが想定と違う（左 {le['x'], le['y']}・右 {ri['x'], ri['y']}・端子 {t['x'], t['y']}）")
    va = (round(le["x"] - how["left_via_dx"], 4), le["y"])
    vb = (how["right_via_x"], how["under_y"])
    runs = ((F, obs_f, (le["x"], le["y"]), va), (B, obs_b, va, (va[0], vb[1])), (B, obs_b, (va[0], vb[1]), vb),
            (F, obs_f, vb, (ri["x"], vb[1])), (F, obs_f, (ri["x"], vb[1]), (ri["x"], ri["y"])),
            (F, obs_f, (ri["x"], ri["y"]), (how["riser_x"], ri["y"])), (F, obs_f, (how["riser_x"], ri["y"]), (how["riser_x"], t["y"])),
            (F, obs_f, (how["riser_x"], t["y"]), (t["x"], t["y"])))
    half = s.POWER_TRACK_W / 2
    out = []
    for layer, obs, p, q in runs:
        bad = obs.problems(net, layer, p, q, half=half)
        bad += [(m, c, d) for m, lyr, c, d in segs
                if lyr == layer and m != net and mr.seg_seg_dist(p, q, c, d) < mr.CLEAR + half + mr.HALF_W - 1e-9]
        if bad:
            raise ValueError(f"{net} {layer} {p}->{q} が近い: {bad[:3]}")
        out.append((net, layer, _r(p), _r(q)))
    put_via(net, va)
    put_via(net, vb)
    return out


def _runner(by, segs, obs_f, obs_b, tag):
    """決まった線を足す道具: (pad, pth, run, thin, wide)。run は縦横の線だけを置き、板の物・ほかの決まった線との間隔を見る
    （近ければ落とす）。太さが細い線より太ければ wide へ。"""
    thin, wide = [], []

    def pad(ref, num, net):
        """表のランド（貫通の双子があればランドの方）。網を確かめる。"""
        ps = by[(ref, num)]
        q = ([p for p in ps if not (p["front"] and p["back"])] or ps)[0]
        if q["net"] != net:
            raise ValueError(f"{tag}: {ref}.{num} の網が {q['net']}（{net} のはず）")
        return q

    def pth(ref, num, net):
        """貫通のパッド（XIAO の足跡の中のビア）。"""
        q = next(p for p in by[(ref, num)] if p["front"] and p["back"])
        if q["net"] != net:
            raise ValueError(f"{tag}: {ref}.{num} の網が {q['net']}（{net} のはず）")
        return q

    def run(net, layer, pts, w):
        obs = obs_f if layer == F else obs_b
        half = w / 2
        for p, q in zip(pts, pts[1:]):
            if p == q:
                continue
            if abs(p[0] - q[0]) > 1e-9 and abs(p[1] - q[1]) > 1e-9:
                raise ValueError(f"{tag} {net}: 斜めの線 {p}->{q}")
            bad = obs.problems(net, layer, p, q, half=half)
            bad += [(m, x, y) for m, lyr, x, y in segs + thin + wide
                    if lyr == layer and m != net and mr.seg_seg_dist(p, q, x, y) < mr.CLEAR + half + mr.HALF_W - 1e-9]
            if bad:
                raise ValueError(f"{tag} {net} {layer} {p}->{q} が近い: {bad[:3]}")
            (wide if w > 2 * mr.HALF_W + 1e-9 else thin).append((net, layer, _r(p), _r(q)))

    return pad, pth, run, thin, wide


def kit_run(lay, by, segs, obs_f, obs_b, put_via):
    """拡張キットの線（spec.KIT_RUN・docs/kits-study.md §8.1）。([細い線], [太い線])。
      束     XIAO の手前の列の東 5 本から裏で東へ（XIAO の下は under の高さ）→ アンテナの禁止域の東で climb_x を奥へ上がり band_y を
             band_end まで。そこから先と、TCA・引き上げ・1nF・上り口は paths（点の並び。"部品.ピン" はパッドの中心で、網を確かめる）"""
    k = lay.s.KIT_RUN
    pad, pth, run, thin, wide = _runner(by, segs, obs_f, obs_b, "キット")
    width = {"s": 2 * mr.HALF_W, "p": lay.s.POWER_TRACK_W}
    for net, (pin, lane_y) in k["under"].items():
        q = pth("U_MCU", pin, net)
        cx, yb = k["climb_x"][net], k["band_y"][net]
        run(net, B, [(q["x"], q["y"]), (q["x"], lane_y), (cx, lane_y), (cx, yb), (k["band_end"][net], yb)], width["s"])

    def point(net, p):
        if isinstance(p, str):
            ref, num = p.split(".")
            q = pad(ref, num, net)
            return (q["x"], q["y"])
        return p

    for net, w, steps in k["paths"]:
        for step in steps:
            if step[0] == "V":
                put_via(net, step[1])
            else:
                run(net, F if step[0] == "F" else B, [point(net, p) for p in step[1]], width[w])
    return thin, wide


def corner_run(lay, by, segs, obs_f, obs_b, put_via):
    """XIAO と 2 つの 595 の角（spec.CORNER・docs/kits-study.md §8.1・build/cckb-click/kits/corner_plan.png）。
    **表は縦・裏は横**に役割を分け、どの線もほかの線とまたがない。([細い線], [太い線])。
      SPI    XIAO の奥の列のランドから、真上の U2 のピンへ表をまっすぐ（ランドのすぐ奥で横に寄せる）
      3V3    XIAO の 3V3 → 表を奥へ v3_y → 東へ U2 の 10 番の真下 → 10 番。D_PWR の 3V3 の端子もこの横に繋ぐ。
             10 番と 16 番は 595 の本体の下（ピンの内端とランドどうしの線の間）で結び、16 番 → パスコンの 1 番
      U1 へ  3V3・SCK・CS・595 どうし（U2 の 9 番）は、U2 の手前のビアから裏の横の線 lanes で東へ。U1 の手前で、西で曲がる線ほど
             奥（またがない並び）。曲がった先のビアは高さを互い違いに（隣のピンの線との間を空ける）
      C_3V3  U1 のパスコンの 1 番 → 表を手前へ c3v3_y → 東へ → 載せないランドの 1 番
      VBAT_SW  試験用のランドの手前のビア → 裏を西へ → D_PWR の手前で奥へ上がってビア → 表で D_PWR のアノード（R_HI の 1 番と隣り合う）"""
    s = lay.s
    c = s.CORNER
    pad, _, run, thin, wide = _runner(by, segs, obs_f, obs_b, "角")
    pw = s.POWER_TRACK_W
    sw = 2 * mr.HALF_W
    u2 = {n: pad("U2", n, net) for n, net in (("9", "U2_U1"), ("10", "V3V3"), ("11", "SPI_SCK"), ("12", "CS"), ("14", "SPI_MOSI"), ("16", "V3V3"))}
    u1 = {n: pad("U1", n, net) for n, net in (("10", "V3V3"), ("11", "SPI_SCK"), ("12", "CS"), ("14", "U2_U1"), ("16", "V3V3"))}
    lead = lambda q: (q["x"], q["box"][1])          # 595 の手前の列のピンの外端（手前）
    inner = lambda q: (q["x"], q["box"][3])         # 内端（本体の側）
    # SPI（表・縦）
    for net, num, pin in (("SPI_SCK", "11", "D9"), ("CS", "12", "D18"), ("SPI_MOSI", "14", "D8")):
        x = pad("U_MCU", pin, net)
        top = lead(u2[num])
        run(net, F, [(x["x"], x["y"]), (x["x"], c["jog_y"]), (top[0], c["jog_y"]), top], sw)
    # 3V3: XIAO → U2 の 10 番。D_PWR の 3V3
    v = pad("U_MCU", "3V3", "V3V3")
    p10 = lead(u2["10"])
    run("V3V3", F, [(v["x"], v["y"]), (v["x"], c["v3_y"]), (p10[0], c["v3_y"]), p10], pw)
    k = pad("D_PWR", "1", "V3V3")
    run("V3V3", F, [(k["x"], k["y"]), (k["x"], c["v3_y"])], pw)
    # 本体の下で 10 番 ↔ 16 番・16 番 → パスコン（U2・U1）
    for ref, u in (("U2", u2), ("U1", u1)):
        a, b = inner(u["10"]), inner(u["16"])
        run("V3V3", F, [a, (a[0], c["under_y"]), (b[0], c["under_y"]), b], pw)
        cp = pad(f"C_{ref}", "1", "V3V3")
        t = lead(u["16"])
        run("V3V3", F, [t, (t[0], c["cap_y"]), (cp["x"], c["cap_y"]), (cp["x"], cp["box"][3])], pw)
    # 13 番（OE・GND）→ 真下のビア。両隣のピンの縦線から 0.25（ピンの間隔 0.65 で決まる最大。網の間隔 0.2 は満たす）。
    # GND のファンアウト（CCKB の道具・間隔 0.25 ちょうどが境）に任せると、座標の丸めで U1 だけ落ちた（2026-11-19）
    for ref in ("U2", "U1"):
        q = pad(ref, "13", "GND")
        g = (q["x"], round(lead(q)[1] - c["oe_via_dy"], 4))
        run("GND", F, [(q["x"], q["y"]), g], pw)              # パッドの中心から（GND のつながりを端の一致で数える道具がある）
        put_via("GND", g)
    # U2 の 9 番 → ビア（裏へ）
    t9 = lead(u2["9"])
    cv = (round(t9[0] + c["chain_via_dx"], 4), c["chain_via_y"])
    run("U2_U1", F, [t9, (t9[0], cv[1]), cv], sw)
    put_via("U2_U1", cv)
    # 裏の横の線（U2 の手前 → U1 の手前）
    start = {"V3V3": (p10[0], c["lanes"]["V3V3"]), "SPI_SCK": (lead(u2["11"])[0], c["lanes"]["SPI_SCK"]),
             "CS": (lead(u2["12"])[0], c["lanes"]["CS"]), "U2_U1": (cv[0], c["lanes"]["U2_U1"])}
    for net, num in (("V3V3", "10"), ("SPI_SCK", "11"), ("CS", "12"), ("U2_U1", "14")):
        w = pw if net == "V3V3" else sw
        y = c["lanes"][net]
        x0 = start[net]
        t = lead(u1[num])
        vu = (t[0], c["u1_via_y"][net])
        if net == "U2_U1":
            run(net, B, [cv, x0], w)
        else:
            put_via(net, x0)
        run(net, B, [x0, (t[0], y), vu], w)
        put_via(net, vu)
        run(net, F, [vu, t], w)
    # C_U1 → C_3V3（表）
    a = pad("C_U1", "1", "V3V3")
    b = pad("C_3V3", "1", "V3V3")
    run("V3V3", F, [(a["x"], a["box"][1]), (a["x"], c["c3v3_y"]), (b["x"], c["c3v3_y"]), (b["x"], b["box"][1])], pw)
    # VBAT_SW: 試験用のランド → 裏を西へ → D_PWR のアノード
    tp = pad("TP_VSW", "1", "VBAT_SW")
    an = pad("D_PWR", "2", "VBAT_SW")
    v1 = (tp["x"], c["vbat_y"])
    v2 = (c["vbat_x"], c["vbat_via_y"])
    run("VBAT_SW", F, [(tp["x"], tp["y"]), v1], pw)
    put_via("VBAT_SW", v1)
    run("VBAT_SW", B, [v1, (v2[0], v1[1]), v2], pw)
    put_via("VBAT_SW", v2)
    run("VBAT_SW", F, [v2, (an["x"], v2[1]), (an["x"], an["y"])], pw)
    rh = pad("R_HI", "1", "VBAT_SW")
    if abs(rh["x"] - an["x"]) > 1e-3:
        raise ValueError(f"角: D_PWR のアノード x {an['x']} が R_HI の 1 番 x {rh['x']} の真下でない（spec.PART_AT）")
    run("VBAT_SW", F, [(an["x"], an["y"]), (an["x"], rh["y"])], pw)
    return thin, wide


def plan(project, pads, edge=None, head_keepouts=None):
    """(細い線 [(net, layer, a, b)], ビア [(net, (x, y))], 太い線 [(net, layer, a, b)])。pads は板から読んだパッド（projects/cckb/tools/board_geometry.dump の書式）。"""
    lay = click_layout.Layout(project)
    s = lay.s
    edge = lay.pcb if edge is None else edge
    heads = [(c, r) for _, c, r in lay.screw_head_keepouts()] if head_keepouts is None else head_keepouts
    obs_f = mr.Obstacles(pads, [], edge)
    obs_b = mr.Obstacles(pads, [], edge, heads)          # ねじの頭の禁止域は裏だけ
    by = {}
    for p in pads:
        if p["num"]:
            by.setdefault((p["ref"], p["num"]), []).append(p)
    segs, vias = [], []

    def lay_seg(net, layer, pts, why):
        obs = obs_f if layer == F else obs_b
        for a, b in zip(pts, pts[1:]):
            if a == b:
                continue
            if abs(a[0] - b[0]) > 1e-9 and abs(a[1] - b[1]) > 1e-9:
                raise ValueError(f"{net}（{why}）: 斜めの線")
            bad = obs.problems(net, layer, a, b)
            if bad:
                raise ValueError(f"{net}（{why}）{layer} {a}->{b} が板の物に近い: {bad[:3]}")
            segs.append((net, layer, _r(a), _r(b)))

    def ok(net, layer, pts):
        obs = obs_f if layer == F else obs_b
        return not any(obs.problems(net, layer, a, b) for a, b in zip(pts, pts[1:]) if a != b)

    def put_via(net, p):
        for layer, obs in ((F, obs_f), (B, obs_b)):
            bad = obs.problems(net, layer, p, p, half=mr.VIA_R)
            if bad:
                raise ValueError(f"{net} のビア {p} が板の物に近い: {bad[:3]}")
        vias.append((net, _r(p)))

    col_vias = {}
    rows = {}
    for k in lay.keys:
        sites = [f"SW{k.i}"] + ([f"SWA{k.i}", f"SWB{k.i}"] if lay.side_offset(k) is not None else [])
        for num in ("1", "2"):
            ps = sorted((p for ref in sites for p in by[(ref, num)]), key=lambda p: p["x"])
            nets = {p["net"] for p in ps}
            ys = {round(p["y"], 4) for p in ps}
            if len(nets) != 1 or len(ys) != 1:
                raise ValueError(f"SW{k.i} のパッド {num}: 網 {nets}・高さ {ys}（1 つずつのはず）")
            sgn = 1 if num == "1" else -1
            for pa, pb in zip(ps, ps[1:]):
                # まっすぐ結ぶ。あいだに部品（595）がある所は、その本体の下を通す
                a0, b0 = (pa["x"], pa["y"]), (pb["x"], pb["y"])
                yu = a0[1] - sgn * s.LINK_UNDER
                under = [a0, (a0[0] + LINK_LEG, a0[1]), (a0[0] + LINK_LEG, yu), (b0[0] - LINK_LEG, yu), (b0[0] - LINK_LEG, b0[1]), b0]
                path = next((c for c in ([a0, b0], under) if ok(pa["net"], F, c)), None)
                if path is None:
                    raise ValueError(f"SW{k.i} のランド {num}: {a0}→{b0} を結ぶ道が無い")
                lay_seg(pa["net"], F, path, f"SW{k.i} のランド {num}")
        # 手前のランド（アノードの真上にある物。ふつうは真ん中のスイッチの手前右）→ アノード
        a = by[(f"D{k.i}", "2")][0]
        kk = by[(f"D{k.i}", "1")][0]
        p2 = min((p for ref in sites for p in by[(ref, "2")]), key=lambda p: abs(p["x"] - a["x"]))
        if p2["net"] != a["net"] or not re.fullmatch(r"ROW\d+", kk["net"]):
            raise ValueError(f"SW{k.i}/D{k.i} の網が行列の形でない: {p2['net']} {a['net']} {kk['net']}")
        if abs(p2["x"] - a["x"]) > 1e-3:
            raise ValueError(f"D{k.i} のアノード x {a['x']} が手前のランド x {p2['x']} の真下でない")
        lay_seg(a["net"], F, [(p2["x"], p2["y"]), (a["x"], a["y"])], f"SW{k.i}→D{k.i}")
        bus_y = round(k.y + s.ROW_BUS_DY, 4)
        lay_seg(kk["net"], F, [(kk["x"], kk["y"]), (kk["x"], bus_y)], f"D{k.i}→バス")
        rows.setdefault(kk["net"], []).append((kk["x"], bus_y))
        # 奥右のランド → ビア
        p1 = max(by[(f"SWB{k.i}" if k.i in s.COL_VIA_RIGHT_SIDE else f"SW{k.i}", "1")], key=lambda p: p["x"])
        v = lay.col_via(k)
        if abs(v[0] - p1["x"]) < 1e-3:                    # 板の座標は 0.1µm に丸まっている。軸をランドに合わせる
            v = (p1["x"], v[1])
        elif abs(v[1] - p1["y"]) < 1e-3:
            v = (v[0], p1["y"])
        else:
            raise ValueError(f"SW{k.i}: ビア {v} が奥右のランド {(p1['x'], p1['y'])} の真横・真上でない")
        lay_seg(p1["net"], F, [(p1["x"], p1["y"]), v], f"SW{k.i}→ビア")
        put_via(p1["net"], v)
        col_vias.setdefault(p1["net"], []).append((k.r, v, k.i))

    # 行のバス（表）
    for net, pts in sorted(rows.items()):
        ys = {y for _, y in pts}
        if len(ys) != 1:
            raise ValueError(f"{net}: バスの高さが揃わない {ys}")
        xs = sorted(x for x, _ in pts)
        y = ys.pop()
        dx = s.ROW_BUS_DETOUR.get(net)
        if dx is None:
            lay_seg(net, F, [(xs[0], y), (xs[-1], y)], "バス")
        else:                                           # 区間 [x0, x1] だけ奥の yd へ逃げる（その区間にダイオードがあれば落とす）
            x0, x1, yd = dx
            if any(x0 <= x <= x1 for x in xs):
                raise ValueError(f"{net}: バスの逃げ {dx} の中にダイオード {[x for x in xs if x0 <= x <= x1]}")
            lay_seg(net, F, [(xs[0], y), (x0, y), (x0, yd), (x1, yd), (x1, y), (xs[-1], y)], "バス")

    # XIAO → 行のバス（spec.XIAO_ESCAPE）。**裏を通す**（XIAO の下の表は銅の禁止。裏には部品が無い）
    #   行 0〜2  ビアから turn_y まで上がり、左の縁の通り道 lane_x へ寄って、そのバスの高さまで上がり、右へバスの左端のビアへ。
    #            turn_y は行 0 がいちばん手前・lane_x は行 0 がいちばん左（裏の線どうしがまたがない）
    #   行 3     front: 奥の列のランドから表をまっすぐバスの高さへ上がり、バスを西へ伸ばして受ける
    #   行 4     run_y まで下り（奥の列の貫通から）、アンテナの禁止域の奥を右へ、バスの左端のビアの真上で手前へ下りる
    vpad = {p_["net"]: (p_["x"], p_["y"]) for p_ in pads
            if p_["ref"] == "U_MCU" and not p_["npth"] and p_["front"] and p_["back"] and p_["net"]}
    vpad_all = dict(vpad)
    for net, pts in sorted(rows.items()):
        how = s.XIAO_ESCAPE[net]
        if how.get("front"):
            # 奥の列のランドから表をまっすぐ奥へ上がり、バスを西へ伸ばして受ける（ビアなし）
            q = next(p_ for p_ in pads if p_["ref"] == "U_MCU" and p_["net"] == net and p_["front"] and not p_["back"])
            y = pts[0][1]
            xb = min(x for x, _ in pts)
            lay_seg(net, F, [(q["x"], q["y"]), (q["x"], y), (xb, y)], "XIAO→バス（表）")
            continue
        if net not in vpad:
            raise ValueError(f"{net}: XIAO のパッド内ビアが無い")
        x0, y0 = vpad[net]
        y = pts[0][1]
        xb = min(x for x, _ in pts)
        vx = round(how.get("via_x", xb - ROW_VIA_DX), 4)
        lay_seg(net, F, [(vx, y), (xb, y)], "バスの左端")
        put_via(net, (vx, y))
        if "lane_x" in how:
            path = [(x0, y0), (x0, how["turn_y"]), (how["lane_x"], how["turn_y"]), (how["lane_x"], y), (vx, y)]
        elif "run_y" in how:
            path = [(x0, y0), (x0, how["run_y"]), (vx, how["run_y"]), (vx, y)]
        else:
            path = [(x0, y0), (x0, y), (vx, y)]
        lay_seg(net, B, path, "XIAO→バス")
    if set(s.XIAO_ESCAPE) != set(rows):
        raise ValueError(f"spec.XIAO_ESCAPE {sorted(s.XIAO_ESCAPE)} と行の網 {sorted(rows)} が違う")

    # 列（裏）
    for net, ks in sorted(col_vias.items()):
        ks.sort()
        for (ru, vu, iu), (rl, vl, il) in zip(ks, ks[1:]):
            yb = lay.rows()[ru] - UNIT / 2
            path = None
            first = getattr(s, "COL_CROSS_OFFSET", {}).get(rl - 1)
            for off in ((first,) if first is not None else ()) + CROSS_OFFSETS:
                yj = round(yb - (rl - ru - 1) * UNIT + off, 4)       # 段を飛ばすときは、下のキーのすぐ上の境目で渡る
                cand = [vu, (vu[0], yj), (vl[0], yj), vl]
                if ok(net, B, cand):
                    path = cand
                    break
            if path is None:
                raise ValueError(f"{net}: SW{iu}→SW{il} の裏の道が無い")
            lay_seg(net, B, path, f"SW{iu}→SW{il}")

    fanout(lay, by, col_vias, segs, lay_seg, put_via)
    sense_run(lay, by, vpad_all, lay_seg, put_via)
    for x in s.IC_BAND_VIA_X:                           # 595 の本体の下の GND の帯のビア（spec.IC_BAND）
        put_via("GND", (x, s.PART_AT["U1"][1]))
    wide = power_run(lay, by, segs, obs_f)
    wide += cap_land_run(lay, by, wide, segs, obs_f)
    wide += vbat_in_run(lay, by, segs + wide, obs_f, obs_b, put_via)
    thin_c, wide_c = corner_run(lay, by, segs + wide, obs_f, obs_b, put_via)
    segs += thin_c
    wide += wide_c
    thin_k, wide_k = kit_run(lay, by, segs + wide, obs_f, obs_b, put_via)
    segs += thin_k
    wide += wide_k

    bad = mr.clashes(segs)
    bad += [f"ビア {n} {p} が {m} {a}->{b} に近い" for n, p in vias for m, _, a, b in segs
            if m != n and mr.seg_seg_dist(p, p, a, b) < mr.VIA_R + mr.CLEAR + mr.HALF_W - 1e-9]
    if bad:
        raise ValueError("行列の配線の計画が自分とぶつかる:\n  " + "\n  ".join(bad[:10]))
    return segs, vias, wide
