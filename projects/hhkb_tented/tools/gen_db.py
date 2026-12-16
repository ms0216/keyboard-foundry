"""左右共通の子基板（XIAO nRF52840 Plus・付属品の口 J_ACC）を作る。**KiCad の Python。**同じ板を 2 枚組んで、左右に 1 枚ずつ。

    "$KICAD_PYTHON" projects/hhkb_tented/tools/gen_db.py
    .venv/bin/python3 -m foundry.drc projects/hhkb_tented/pcb/db.kicad_pcb

決定記録: docs/decisions/2026-12-14-daughterboard.md。

**HHKB の子基板（../2608042258_HHKB_devided の pcb/hhkb_split_daughterboard.kicad_pcb・2026-09-03 に発注し
実機で動いている）と同じにするもの**:
  - FFC の口 J_MAIN の型番・位置・向き・ピンの並び（左右の本体基板の J_DB と 1 本のまっすぐなケーブルでつながる。
    左右の本体基板の J_DB のピンの並びは同じ: tests/fixtures/hhkb_jdb.json）。
    ただし 7 番（HHKB の SPARE = D4）は**つながない**（D4 は付属品の口へ。本体側の線は露出ビアで終わるだけ）
  - 電源部（電池の − の受け・スイッチの戻り・ショットキー B5819W・分圧 1MΩ+1MΩ → D0）の部品・結線・位置
変えるもの:
  - XIAO を **Plus を面実装**（増えた端子は縁の半穴だけで、ソケットでは届かない。Seeed の SMD の足跡）
  - 付属品の口 J_ACC（JST SH 7 ピン・横向き）。**並びは固定**（右はトラックボールのセンサー基板 siderakb rev2.1 の
    J1 と同じ・左は角の基板が同じ並びに合わせる）:
      1 V3V3・2 D4 直結と D12 を R_SDIO 2.2kΩ 経由（JP_SDIO で短絡できる）・3 GND（2 と 4 の間の盾）・4 D11・5 D13・6 D19・7 D18。
      4・5・7 は 1kΩ（R_ACC4・R_ACC5・R_ACC7）を直列に通す（右のファームを左に焼いても出力が GND に直接ぶつからない・
      spec.ACC_SERIES_OHM）
  - アンテナのチップ（Seeed の Plus の基板から位置を読んだ）の周り 2.0mm は、両面とも線・ビア・ベタを置かない。
    縁には GND ビアを 1.2mm おきに 4 辺とも（HHKB と同じ作法・docs/knowledge/rf-antenna.md）
  - 外形・穴。**左右の体のどちらにも入る大きさ**（gen_case.db_board が板のファイルから外形・口・穴を読む）

**寸法・規則は持たない**ものは foundry から読む（JLC の規則・ORIGIN）。この板だけの配置はここに置く。
"""

import json
import math
import re
import subprocess
import sys
import zipfile
from pathlib import Path

import pcbnew

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from foundry import fab_fields, paths                  # noqa: E402
from foundry.pcb import _apply_rules, thicken_silk   # noqa: E402
from foundry.pcb_rules import JLC, NPTH_EDGE_MIN, sync_project_rules        # noqa: E402
from foundry.project import load                        # noqa: E402

SPEC = load("hhkb_tented").spec

PROJ = ROOT / "projects" / "hhkb_tented"
OUT = PROJ / "pcb" / "db.kicad_pcb"
WORK = paths.BUILD / "hhkb_tented" / "db_route"
FP = paths.KICAD_FOOTPRINTS
XIAO_LIB = PROJ / "lib" / "hhkb_tented.pretty"           # Seeed の XIAO-nRF52840-Plus-SMD（出どころは lib の README）
MM = pcbnew.FromMM

# 外形（KiCad の座標・mm・Y 下向き）。上端 84.0 は HHKB の子基板と同じ（USB の端をそろえる）。
# **左右のコブの両方に入る幅**（決定記録 2026-12-14-daughterboard の「入れ物」）: J_MAIN（x 150）から左へ L・右へ R。
#   右のコブ: 内側の壁 −89.05・本体の J_DB −75.15 → L ≤ 13.9 − 0.8（壁ぎわ）＋ 2.0（FFC の振れ）= 15.1
#   左のコブ: 内側の壁 +72.38・本体の J_DB +59.88 → R ≤ 12.5 − 0.8 ＋ 2.0 = 13.7
# J_ACC と J_MAIN を手前の縁に横に並べると L ≥ 16.9（コートヤード 12.18 ＋ 10.84 の半分ずつ）で入らない。
# だから J_ACC は J_MAIN の**手前**（y を 6.4 ずらしてコートヤードが重ならない）、FFC の通り道（J_MAIN の中心 ±3.25）の
# 左に置く。L = 14.5（右の FFC のずれ 1.4）・R = 11.5（左のずれ 0）。長さは 38.4（HHKB の 32 から 6.4 長い）
X0, X1, Y0, Y1 = 135.5, 161.5, 84.0, 122.4
XIAO_AT = (150.0, 94.478)       # 中心。USB の端（局所 +x）を上へ。モジュール長 20.955 の半分だけ上端から下げる
XIAO_ROT = 90
# アンテナのチップ（足跡の座標・mm）。**Seeed の XIAO nRF52840 Plus v1.1 の基板の ANT1 から読んだ**
# （モジュールの原点 (148.498, 105.01)・ANT1 (139.095, 103.205)・Fab の外形 ±0.8 × ±1.6）。
# HHKB が XIAO nRF52840 を実測した「中心線から TX（D6）側へ 1.9mm」と 0.1mm で合う
ANTENNA_CENTER = (-9.40, -1.80)
ANTENNA_HALF = (0.8, 1.6)
ANTENNA_CLEAR = 2.0             # HHKB の ANTENNA_CLEAR_KEEPOUT（4 方向同時に取れた上限 2.2 から 0.2 引いた・実測）
RING_PITCH = 1.2                # 禁止域の縁の GND ビアの間隔（docs/knowledge/rf-antenna.md・4 辺とも）
GND_CLEAR = 0.3
# ベタへサーマル（スポーク）でつなぐ GND のパッドの隙と太さ。JLC の最小の線 0.1 より十分太く、0603 のパッドの幅 0.9 の半分以下
THERMAL_GAP = 0.3
THERMAL_SPOKE = 0.4
TRACK_W = 0.25
PWR_W = 0.4
# Freerouting の最大の回数。**結果は障害物の小さな違いで変わり、ログが「全部引けた」と言っても KiCad で
# 見ると繋がっていない・片面にしか繋がらないビアが残る回があった**（2026-12-14）。だから回ごとに
# KiCad の接続で確かめ、駄目なら回数を変えてやり直す。どの回数で通ったかは db_route.json に残す
PASSES_TRIED = (100, 150, 200, 60, 80, 120, 250, 300)
# J_MAIN は HHKB と同じ位置・向き（裏・180°・口が手前の縁）。後ろ（XIAO の側）へ寄せると 1・2 番のパッドが
# アンテナの禁止域（y 101.1〜106.7）に入る（2026-12-14 に右の板で試して引けなかった）
J_MAIN_AT = (150.0, 111.0, 180, "B")
# J_ACC は口を手前の縁へ（線はプラグの前から、本体基板の奥の縁と棚の間の隙を通る。gen_case.tb_route_points・pod_geom.route_points）。x は右のコートヤードの端が FFC の通り道
# （150 − 3.25）から 0.3 離れる所、y は後ろのコートヤードの端が J_MAIN のコートヤードの手前の端 115.92 を越える所。
# 横（左右の縁）に口を向ける案は、右のコブで内側の壁まで 0.8mm しかなくプラグが入らない（2026-12-14）
J_ACC_AT = (141.0, 119.3, 180, "B")
HEAD_R = 2.3                    # M2 なべ頭 φ3.8 の半径 1.9 + 0.4

# HHKB の子基板と同じ位置・向き（参照名 → (x, y, 角度, 面)）。上端が同じ 84.0 なので座標もそのまま
POWER = {
    "D_PWR": (151.51, 90.45, 180, "B"),
    "R_HI": (147.99, 85.32, 180, "B"),
    "R_LO": (144.65, 86.2325, -90, "B"),
    "BT1_-": (154.375, 86.45, 180, "B"),
    "SW_PWR_1": (149.32, 87.8, 180, "B"),
}

# XIAO Plus の SMD の足跡のパッド番号 → ネット（Seeed の XIAO nRF52840 Plus v1.1 の基板で裏を取った:
# 1..7 = D0..D6、8..14 = D7・D8・D9・D10・3V3・GND・5V、15..20 = D11..D16、21..23 = D17..D19）
XIAO_NETS = {
    "1": "VBATT_SENSE",  # D0 (P0.02)
    "2": "ROW_E",        # D1
    "3": "ROW_D",        # D2
    "4": "ROW_C",        # D3
    "5": "ACC_2",        # D4 (P0.04) ── 口の 2 番に直結
    "6": "ROW_A",        # D5
    "7": "ROW_B",        # D6
    "8": "CS",           # D7
    "9": "SPI_SCK",      # D8
    "10": "SPARE2",      # D9
    "11": "SPI_MOSI",    # D10
    "12": "V3V3",
    "13": "GND",
    "15": "ACC_4_X",     # D11 (P0.15) → R_ACC4 → 口の 4 番
    "16": "ACC_2_R",     # D12 (P0.19) → R_SDIO → 口の 2 番
    "17": "ACC_5_X",     # D13 (P1.01) → R_ACC5 → 口の 5 番
    "22": "ACC_7_X",     # D18 (P1.05) → R_ACC7 → 口の 7 番
    "23": "ACC_6",       # D19 (P1.07)
}
# 14 = 5V・18/19 = NFC・20 = 電池の分圧（XIAO の中）・21 = D17（アンテナの上）・24〜27 = SWD/RESET・28/29 = BAT は
# つながない（ネット無し）。**数を検査が数える**（tests/test_hhkb_tented_db.py）

# HHKB の J_MAIN（子基板の番号）。7 番だけ空ける
J_MAIN_NETS = {"1": "GND", "2": "V3V3", "3": "SPI_MOSI", "4": "CS", "5": "SPI_SCK", "6": "SPARE2",
               "8": "ROW_A", "9": "ROW_B", "10": "ROW_C", "11": "ROW_D", "12": "ROW_E"}
# 付属品の口（並びは固定。右: センサー基板の J1 = 1 VIN・2 SDIO・3 GND・4 SCLK・5 nCS・6 MOTION・7 nRESET。
# 左: 1 電源・2 ENC_A・3 GND・4 ENC_B・5 ENC_PUSH・6 CLICK_L・7 CLICK_R。GND を 2 と 4 の間に挟む: spec.ACC_PORT）。ネットは役目でなくピンの番号で呼ぶ
J_ACC_NETS = {"1": "V3V3", "2": "ACC_2", "3": "GND", "4": "ACC_4", "5": "ACC_5", "6": "ACC_6", "7": "ACC_7"}

PARTS = [
    # (参照名, (ライブラリ, 名前), (x, y, 角度, 面), {パッド: ネット}, 値)。LCSC の番号は spec.PARTS から
    # fab_fields が焼き込む（番号を 2 か所に書かない）
    ("U_MCU", (XIAO_LIB, "XIAO-nRF52840-Plus-SMD"), (*XIAO_AT, XIAO_ROT, "F"), XIAO_NETS,
     "XIAO nRF52840 Plus"),
    # **HHKB と同じ位置・向き**（裏・180°・1 番が右・口が下端）。XIAO の USB の端との関係も同じなので、
    # HHKB で動いている FFC の向き（どの芯がどのピンに来るか）がそのまま成り立つ
    ("J_MAIN", (FP / "Connector_FFC-FPC.pretty", "Hirose_FH12-12S-0.5SH_1x12-1MP_P0.50mm_Horizontal"),
     J_MAIN_AT, J_MAIN_NETS, "FFC 12P 0.5mm"),
    # 裏・口が下端。JLC で組む部品を全部裏に揃える（片面実装）
    ("J_ACC", (FP / "Connector_JST.pretty", "JST_SH_SM07B-SRSS-TB_1x07-1MP_P1.00mm_Horizontal"),
     J_ACC_AT, J_ACC_NETS, "SM07B-SRSS-TB"),
    # R_SDIO と JP_SDIO の位置は、口の並びを変えた（2 SDIO・3 GND・2026-12-17）あと 5 通りを Freerouting で引いて比べた:
    # 入れ替えた今の位置が、線が最も短く（GND 以外 487 mm・ビア 27）、板の上でも SDIO と SCLK が隣り合わない（中心の間
    # 1.1 未満の長さ 0。元の位置のままでは引ききれず、ほかの置き方は 0〜10.6 mm 隣り合った）。左右の縁の帯
    # （TAB_EDGE_KEEP）を足して引き直した今の板は 463 mm・ビア 27・隣り合う長さ 0
    ("R_SDIO", (FP / "Resistor_SMD.pretty", "R_0805_2012Metric"), (148.0, 97.5, 90, "B"),
     {"1": "ACC_2_R", "2": "ACC_2"}, f"{SPEC.TRACKBALL['r_sdio_ohm'] / 1000:g}k"),
    ("JP_SDIO", (FP / "Jumper.pretty", "SolderJumper-2_P1.3mm_Open_RoundedPad1.0x1.5mm"),
     (145.0, 97.5, 90, "B"), {"1": "ACC_2_R", "2": "ACC_2"}, "ACC2_SHORT"),
    # 口の 4・5・7 番の直列の 1kΩ（spec.ACC_SERIES_OHM）。XIAO の下の裏（XIAO は表）で、それぞれの端子の側・アンテナの
    # 禁止域の外。5 通りの置き方を Freerouting で引いて比べ（2026-12-17）、線が最も短い組の 1 つでビアが最も少なく、
    # 口へ 1 束で下りるものを選んだ（線の長さ 465 mm・ビア 24。抵抗の無い板は 416 mm・25）
    *((f"R_ACC{n}", (FP / "Resistor_SMD.pretty", "R_0805_2012Metric"), at, {"1": f"ACC_{n}_X", "2": f"ACC_{n}"},
       f"{SPEC.ACC_SERIES_OHM / 1000:g}k")
      for n, at in ((4, (140.4, 99.0, 90, "B")), (5, (138.2, 99.0, 90, "B")), (7, (156.0, 100.0, 90, "B")))),
    ("D_PWR", (FP / "Diode_SMD.pretty", "D_SOD-123"), POWER["D_PWR"], {"1": "V3V3", "2": "VBATT_SW"},
     "B5819W"),
    ("R_HI", (FP / "Resistor_SMD.pretty", "R_0805_2012Metric"), POWER["R_HI"],
     {"1": "VBATT_SW", "2": "VBATT_SENSE"}, "1M"),
    ("R_LO", (FP / "Resistor_SMD.pretty", "R_0805_2012Metric"), POWER["R_LO"],
     {"1": "VBATT_SENSE", "2": "GND"}, "1M"),
    ("BT1_-", (FP / "TestPoint.pretty", "TestPoint_Pad_2.0x2.0mm"), POWER["BT1_-"], {"1": "GND"}, "BAT-"),
    ("SW_PWR_1", (FP / "TestPoint.pretty", "TestPoint_Pad_2.0x2.0mm"), POWER["SW_PWR_1"], {"1": "VBATT_SW"},
     "SW"),
    # 穴は XIAO の外（面実装の XIAO の下には開けられない）。左の縁の後ろ（USB の抜き差しの力を受ける）・左の縁の
    # 中ほど（J_MAIN と J_ACC の間の空き）・右手前（FFC の通り道 150±3.25 の右。ボス φ5.6 が通り道から 1.9 離れる）
    ("H1", (FP / "MountingHole.pretty", "MountingHole_2.2mm_M2"), (138.0, 86.6, 0, "F"), {}, "M2"),
    ("H2", (FP / "MountingHole.pretty", "MountingHole_2.2mm_M2"), (138.5, 110.5, 0, "F"), {}, "M2"),
    ("H3", (FP / "MountingHole.pretty", "MountingHole_2.2mm_M2"), (158.0, 119.0, 0, "F"), {}, "M2"),
]
POWER_NETS = {"V3V3", "GND", "VBATT_SW"}


def _net(board, name):
    n = board.FindNet(name)
    if n is None:
        n = pcbnew.NETINFO_ITEM(board, name)
        board.Add(n)
    return n


def _outline(board):
    pts = [(X0, Y0), (X1, Y0), (X1, Y1), (X0, Y1)]
    for a, b in zip(pts, pts[1:] + pts[:1]):
        seg = pcbnew.PCB_SHAPE(board, pcbnew.SHAPE_T_SEGMENT)
        seg.SetStart(pcbnew.VECTOR2I_MM(*a))
        seg.SetEnd(pcbnew.VECTOR2I_MM(*b))
        seg.SetLayer(pcbnew.Edge_Cuts)
        seg.SetWidth(MM(0.1))
        board.Add(seg)


def _rect_zone(board, x0, y0, x1, y1):
    z = pcbnew.ZONE(board)
    pts = pcbnew.VECTOR_VECTOR2I()
    for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)):
        pts.append(pcbnew.VECTOR2I_MM(x, y))
    z.AddPolygon(pts)
    return z


def to_board(lx, ly):
    """XIAO の足跡の座標 → 基板の座標（XIAO_ROT = 90: 足跡の +x が基板の −y）。"""
    assert XIAO_ROT == 90
    return XIAO_AT[0] + ly, XIAO_AT[1] - lx


def antenna_keepout():
    """アンテナの禁止域 (x0, y0, x1, y1)（基板の座標）。チップに ANTENNA_CLEAR を 4 方向に足す。"""
    (cx, cy), (hx, hy) = ANTENNA_CENTER, ANTENNA_HALF
    a = to_board(cx - hx - ANTENNA_CLEAR, cy - hy - ANTENNA_CLEAR)
    b = to_board(cx + hx + ANTENNA_CLEAR, cy + hy + ANTENNA_CLEAR)
    return min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1])


def _keepout(board):
    z = _rect_zone(board, *antenna_keepout())
    z.SetIsRuleArea(True)
    z.SetZoneName("ANTENNA_KEEPOUT")
    ls = pcbnew.LSET()
    ls.AddLayer(pcbnew.F_Cu)
    ls.AddLayer(pcbnew.B_Cu)
    z.SetLayerSet(ls)
    z.SetDoNotAllowTracks(True)
    z.SetDoNotAllowVias(True)
    z.SetDoNotAllowZoneFills(True)
    z.SetDoNotAllowPads(False)      # XIAO 自身のパッドはそこにある
    z.SetDoNotAllowFootprints(False)
    board.Add(z)


# 面付け（tools/panelize.py）の桟は板の左右の縁に付き、ミシン目の穴（φ0.5・縁から 0.25 内へずらす）が板へ 0.5 食い込む。
# 穴と銅の隙 0.25 を足して、左右の縁から 0.8 の帯に線を通さない（2026-12-17: 口の並びを変えて引き直したら、右の縁に沿った
# SPI_MOSI が面付けで穴に 0.197 まで寄った。桟の位置は隣の板の高さで変わるので、帯は縁の全長）
TAB_EDGE_KEEP = 0.25 + 0.5 / 2 + 0.25 + 0.05


def _tab_edge_keepouts(board):
    for x0, x1 in ((X0, X0 + TAB_EDGE_KEEP), (X1 - TAB_EDGE_KEEP, X1)):
        z = _rect_zone(board, x0, Y0, x1, Y1)
        z.SetIsRuleArea(True)
        z.SetZoneName("TAB_EDGE_KEEPOUT")
        ls = pcbnew.LSET()
        ls.AddLayer(pcbnew.F_Cu)
        ls.AddLayer(pcbnew.B_Cu)
        z.SetLayerSet(ls)
        z.SetDoNotAllowTracks(True)
        z.SetDoNotAllowVias(False)      # アンテナの縁の GND ビアがある（ビアと穴は DRC の hole_to_hole が見る）
        z.SetDoNotAllowZoneFills(False)
        z.SetDoNotAllowPads(False)
        z.SetDoNotAllowFootprints(False)
        board.Add(z)


def _hole_keepouts(board):
    """ねじの頭（M2 なべ φ3.8）と座金が載る円の中に線・ビアを通さない（両面。ベタの GND はよい）。"""
    for ref, _, (x, y, _r, _s), _n, _v in PARTS:
        if not re.fullmatch(r"H\d", ref):
            continue
        z = pcbnew.ZONE(board)
        pts = pcbnew.VECTOR_VECTOR2I()
        # 8 角形（外接）。24 角形の円では Freerouting が「全部引けた」と言いながら線を落とした（2026-12-14）
        rr = HEAD_R / math.cos(math.pi / 8)
        for i in range(8):
            a = 2 * math.pi * (i + 0.5) / 8
            pts.append(pcbnew.VECTOR2I_MM(x + rr * math.cos(a), y + rr * math.sin(a)))
        z.AddPolygon(pts)
        z.SetIsRuleArea(True)
        z.SetZoneName(f"HEAD_{ref}")
        ls = pcbnew.LSET()
        ls.AddLayer(pcbnew.F_Cu)
        ls.AddLayer(pcbnew.B_Cu)
        z.SetLayerSet(ls)
        z.SetDoNotAllowTracks(True)
        z.SetDoNotAllowVias(True)
        z.SetDoNotAllowZoneFills(False)
        z.SetDoNotAllowPads(False)
        z.SetDoNotAllowFootprints(False)
        board.Add(z)


def place(board):
    for ref, (lib, name), (x, y, rot, side), nets, value in PARTS:
        fp = pcbnew.FootprintLoad(str(lib), name)
        if fp is None:
            raise SystemExit(f"足跡を読めない: {lib} / {name}")
        fp.SetReference(ref)
        fp.SetValue(value)
        board.Add(fp)
        if side == "B":
            fp.Flip(fp.GetPosition(), pcbnew.FLIP_DIRECTION_LEFT_RIGHT)
        fp.SetOrientationDegrees(rot)
        fp.SetPosition(pcbnew.VECTOR2I_MM(x, y))
        names = set()
        for pad in fp.Pads():
            num = pad.GetNumber()
            if num in nets:
                pad.SetNet(_net(board, nets[num]))
                names.add(num)
            elif num in ("MP",) and ref.startswith("J_"):
                pad.SetNet(_net(board, "GND"))   # コネクタの固定用の金具は GND に落とす（浮いた銅を作らない）
        missing = set(nets) - names
        if missing:
            raise SystemExit(f"{ref}: 足跡に無いパッド {sorted(missing)}")


def freeroute(board, passes, work=WORK, stem="db"):
    jar = paths.FREEROUTING_JAR
    if not jar.exists():
        raise SystemExit(f"Freerouting が無い: {jar}")
    with zipfile.ZipFile(jar) as z:
        rev = [l for l in z.read("META-INF/MANIFEST.MF").decode().splitlines() if l.startswith("Build-Revision")]
    work.mkdir(parents=True, exist_ok=True)
    dsn, ses, log = work / f"{stem}.dsn", work / f"{stem}.ses", work / "freerouting.log"
    for f in (dsn, ses):
        if f.exists():
            f.unlink()
    if not pcbnew.ExportSpecctraDSN(board, str(dsn)):
        raise SystemExit("DSN の書き出しに失敗")
    java = next((j for j in paths.JAVA_CANDIDATES if Path(j).exists()), "java")
    with log.open("w") as fh:
        r = subprocess.run([java, "-jar", str(jar), "-de", str(dsn), "-do", str(ses), "-mp", str(passes),
                            "--gui.enabled=false"], stdout=fh, stderr=subprocess.STDOUT, timeout=1800)
    out = log.read_text()
    if r.returncode != 0 or not ses.exists():
        raise SystemExit(f"Freerouting が失敗（{r.returncode}）:\n{out[-2000:]}")
    m = re.findall(r"\((\d+) unrouted and", out)
    before = {f.GetReference(): (f.GetPosition(), f.GetOrientationDegrees()) for f in board.GetFootprints()}
    if not pcbnew.ImportSpecctraSES(board, str(ses)):
        raise SystemExit("SES の取り込みに失敗")
    for f in board.GetFootprints():          # 配線器に部品を動かさせない
        pos, deg = before[f.GetReference()]
        f.SetOrientationDegrees(deg)
        f.SetPosition(pos)
    return {"freerouting": rev, "log_unrouted": int(m[-1]) if m else None}


def power_class(board):
    """電源の網を太く（PWR_W）引かせる。**配線の前に**決める（後から太らせると隙間が足りなくなった）。"""
    ns = board.GetDesignSettings().m_NetSettings
    nc = pcbnew.NETCLASS("PWR")
    nc.SetTrackWidth(MM(PWR_W))
    ns.SetNetclass("PWR", nc)
    for n in sorted(POWER_NETS):
        ns.SetNetclassPatternAssignment(n, "PWR")
    board.SynchronizeNetsAndNetClasses(True)


def thermal_pads(board):
    """GND のパッドのうち、ベタへスポークでつなぐもの（ほかは直結）。2026-12-17 の基板の見直しで、3 枚とも直結だった:
      - 手ではんだ付けする部品（spec.NOT_ASSEMBLED の種類）の GND: 直結だと両面のベタに熱が逃げてこてで温まらない。
        センサーの 11 番は 260°C・7 秒まで（データシート）なので特に
      - JLC が付ける 2 端子の部品（R・C）の GND の側: 片側だけ直結だと熱の差で立ち上がる（JLC の DFM の注意・cckb と同じ）
    {参照名: [パッド番号]} を返す。"""
    out = {}
    for fp in board.GetFootprints():
        ref = fp.GetReference()
        kind = next((k for pat, k in SPEC.FAB_KINDS.items() if re.fullmatch(pat, ref)), None)
        if kind is None:
            continue
        pads = list(fp.Pads())
        if kind not in SPEC.NOT_ASSEMBLED and not (re.fullmatch(r"(R|C)_?\w*", ref) and len(pads) == 2):
            continue
        for p in pads:
            if p.GetNetname() == "GND":
                p.SetLocalZoneConnection(pcbnew.ZONE_CONNECTION_THERMAL)
                out.setdefault(ref, []).append(p.GetNumber())
    return out


def pour_zone_thermal(z):
    z.SetThermalReliefGap(MM(THERMAL_GAP))
    z.SetThermalReliefSpokeWidth(MM(THERMAL_SPOKE))


def pour(board):
    thermal_pads(board)
    gnd = board.FindNet("GND")
    for layer in (pcbnew.F_Cu, pcbnew.B_Cu):
        z = _rect_zone(board, X0, Y0, X1, Y1)
        z.SetNet(gnd)
        z.SetLayer(layer)
        z.SetZoneName(f"GND_{'F' if layer == pcbnew.F_Cu else 'B'}")
        z.SetLocalClearance(MM(GND_CLEAR))
        z.SetMinThickness(MM(0.25))
        z.SetPadConnection(pcbnew.ZONE_CONNECTION_FULL)
        pour_zone_thermal(z)
        z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
        board.Add(z)
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    board.BuildConnectivity()


def _ring():
    """禁止域の 4 辺に沿って RING_PITCH ごとの点（縁から 0.6mm 外）。"""
    x0, y0, x1, y1 = antenna_keepout()
    x0, y0, x1, y1 = x0 - 0.6, y0 - 0.6, x1 + 0.6, y1 + 0.6
    pts = []
    for a, b in (((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)), ((x1, y1), (x0, y1)), ((x0, y1), (x0, y0))):
        n = max(1, round(((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2) ** 0.5 / RING_PITCH))
        pts += [(a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n) for i in range(n)]
    return pts


def _grid():
    x0, y0, x1, y1 = antenna_keepout()
    pts = []
    y = Y0 + 1.2
    while y < Y1 - 1.0:
        x = X0 + 1.2
        while x < X1 - 1.0:
            if not (x0 - 1.5 < x < x1 + 1.5 and y0 - 1.5 < y < y1 + 1.5):
                pts.append((x, y))
            x += 2.0
        y += 2.0
    return pts


def stitch(board, pts):
    """両面の GND をつなぐ φ0.6 のビアを pts に置く（部品・線にぶつかる所は飛ばす）。置けた数を返す。"""
    gnd = board.FindNet("GND")
    placed = 0
    for x, y in pts:
        v = pcbnew.PCB_VIA(board)
        v.SetPosition(pcbnew.VECTOR2I_MM(x, y))
        v.SetWidth(MM(0.6))
        v.SetDrill(MM(0.3))
        v.SetNet(gnd)
        board.Add(v)
        if _collides(board, v):
            board.Remove(v)
        else:
            placed += 1
    return placed


def _collides(board, via):
    pos = via.GetPosition()
    r = via.GetWidth(pcbnew.F_Cu) / 2 + MM(0.3)
    for fp in board.GetFootprints():
        if fp.GetReference().startswith("H"):
            if (fp.GetPosition() - pos).EuclideanNorm() < MM(3.2):
                return True
        for pad in fp.Pads():
            bb = pad.GetBoundingBox()
            bb.Inflate(int(r))
            if bb.Contains(pos):
                return True
    for t in board.GetTracks():
        # 自分自身は UUID で除く。`t is via` は KiCad の Python が毎回別の包みを返すので常に偽になり、
        # 新しいビアが自分と衝突して全部消えていた（縁 0 / 26・格子 0。2026-12-14 に気づいた）
        if t.m_Uuid.AsString() == via.m_Uuid.AsString():
            continue
        if isinstance(t, pcbnew.PCB_VIA):       # GND どうしでも穴の間隔は要る（hole_to_hole）
            if (t.GetPosition() - pos).EuclideanNorm() < t.GetWidth(pcbnew.F_Cu) / 2 + r:
                return True
        elif t.GetNetname() == "GND":
            continue
        elif t.HitTest(pos, int(r + t.GetWidth() / 2)):
            return True
    return False


def _via_sides(board, v):
    """ビアに線かパッドで繋がっている銅の層。"""
    pos, r = v.GetPosition(), v.GetWidth(pcbnew.F_Cu) / 2
    sides = set()
    for t in board.GetTracks():
        if t is v or isinstance(t, pcbnew.PCB_VIA) or t.GetNetCode() != v.GetNetCode():
            continue
        if min((t.GetStart() - pos).EuclideanNorm(), (t.GetEnd() - pos).EuclideanNorm()) <= r:
            sides.add(t.GetLayer())
    for fp in board.GetFootprints():
        for pad in fp.Pads():
            if pad.GetNetCode() == v.GetNetCode() and pad.HitTest(pos):
                sides.update(l for l in (pcbnew.F_Cu, pcbnew.B_Cu) if pad.IsOnLayer(l))
    return sides


def drop_one_sided_vias(board):
    """片面にしか繋がっていないビア（Freerouting が層を替えずに置く）を消す。ビアの中で終わっている線の端を
    ビアの中心へ寄せてから消すので、線どうしは同じ点で会い、切れない。消した位置を返す。"""
    gone = []
    for v in [t for t in board.GetTracks() if isinstance(t, pcbnew.PCB_VIA)]:
        if v.GetNetname() == "GND" or len(_via_sides(board, v)) >= 2:
            continue
        pos, r = v.GetPosition(), v.GetWidth(pcbnew.F_Cu) / 2
        for t in board.GetTracks():
            if isinstance(t, pcbnew.PCB_VIA) or t.GetNetCode() != v.GetNetCode():
                continue
            if (t.GetStart() - pos).EuclideanNorm() <= r:
                t.SetStart(pos)
            if (t.GetEnd() - pos).EuclideanNorm() <= r:
                t.SetEnd(pos)
        gone.append((round(pcbnew.ToMM(pos.x), 2), round(pcbnew.ToMM(pos.y), 2), v.GetNetname()))
        board.Remove(v)
    for t in [t for t in board.GetTracks() if not isinstance(t, pcbnew.PCB_VIA)]:
        if t.GetStart() == t.GetEnd():          # 端を寄せて長さ 0 になった線
            board.Remove(t)
    return gone


def one_sided_vias(board):
    """片面にしか繋がっていないビアの位置（GND はベタが受けるので見ない）。"""
    return [(round(pcbnew.ToMM(v.GetPosition().x), 2), round(pcbnew.ToMM(v.GetPosition().y), 2), v.GetNetname())
            for v in board.GetTracks()
            if isinstance(v, pcbnew.PCB_VIA) and v.GetNetname() != "GND" and len(_via_sides(board, v)) < 2]


# J_MAIN の 2 番（V3V3）の引き出し。両隣（1 番 GND・3 番）とのピッチ 0.5 の間を、Freerouting は電源の太さ（0.4）では
# 抜けられず、どの回数でも 1 本残った（J_ACC を J_MAIN の左手前に移した 2026-12-14）。パッドの間だけ 0.25 で手前へ出し、
# 口の金具（MP）との間を 0.4 で下ろしてビアで表へ渡す（表の FFC の口の前は空いている）。配線器には動かさせない（固定）
PREWIRE = {"net": "V3V3", "tracks": [((152.25, 109.15), (152.25, 110.4), TRACK_W, "B"),
                                      ((152.25, 110.4), (153.0, 111.15), PWR_W, "B"),
                                      ((153.0, 111.15), (153.0, 114.4), PWR_W, "B"),
                                      ((153.0, 114.4), (153.0, 116.4), PWR_W, "F")],
           "via": (153.0, 114.4)}


def prewire(board):
    net = board.FindNet(PREWIRE["net"])
    for (a, b, w, side) in PREWIRE["tracks"]:
        t = pcbnew.PCB_TRACK(board)
        t.SetStart(pcbnew.VECTOR2I_MM(*a))
        t.SetEnd(pcbnew.VECTOR2I_MM(*b))
        t.SetWidth(MM(w))
        t.SetLayer(pcbnew.B_Cu if side == "B" else pcbnew.F_Cu)
        t.SetNet(net)
        t.SetLocked(True)
        board.Add(t)
    v = pcbnew.PCB_VIA(board)
    v.SetPosition(pcbnew.VECTOR2I_MM(*PREWIRE["via"]))
    v.SetWidth(MM(0.6))
    v.SetDrill(MM(0.3))
    v.SetNet(net)
    v.SetLocked(True)
    board.Add(v)


def trim_prewire(board):
    """引き出しの表の短い線（配線器がつなぐ先の目印）が、配線のあとどこにもつながっていなければ消す
    （配線器がビアに直接つないだ回に、先が宙に浮いた線が DRC の警告に出た）。消した数を返す。"""
    gone = 0
    for t in list(board.GetTracks()):
        if isinstance(t, pcbnew.PCB_VIA) or not t.IsLocked() or t.GetLayer() != pcbnew.F_Cu:
            continue
        end = t.GetEnd()
        touching = [u for u in board.GetTracks() if u.m_Uuid.AsString() != t.m_Uuid.AsString()
                    and not isinstance(u, pcbnew.PCB_VIA) and u.GetLayer() == t.GetLayer()
                    and u.GetNetCode() == t.GetNetCode() and (u.GetStart() == end or u.GetEnd() == end
                                                               or u.HitTest(end, 1))]
        if not touching:
            board.Remove(t)
            gone += 1
    return gone


def _routed_board(passes):
    board = pcbnew.CreateEmptyBoard()
    board.SetCopperLayerCount(2)
    _apply_rules(board)
    nc = board.GetDesignSettings().m_NetSettings.GetDefaultNetclass()
    nc.SetTrackWidth(MM(TRACK_W))
    _outline(board)
    place(board)
    _keepout(board)
    _tab_edge_keepouts(board)
    _hole_keepouts(board)
    power_class(board)
    prewire(board)
    ring = stitch(board, _ring())          # アンテナの縁は配線より先に（配線に場所を取られないように）
    info = freeroute(board, passes)
    info["prewire_trimmed"] = trim_prewire(board)
    info["one_sided_vias_dropped"] = drop_one_sided_vias(board)
    info["one_sided_vias_left"] = one_sided_vias(board)
    board.BuildConnectivity()
    info.update(passes=passes, ring=ring,
                unconnected_after_route=board.GetConnectivity().GetUnconnectedCount(True))
    return board, info


# 手ではんだ付けするパッドにだけ文字を残す（参照名は隠す。CPL と BOM に載る）。位置は空いている所（DRC で確かめた）
HAND_LABELS = {"BAT-": (154.4, 88.6), "SW": (146.6, 87.8)}


def tidy_silk(board):
    """シルクの警告 54 件（2026-12-14）を消す。HHKB の子基板は 0 件だった:
    - 参照名を全部隠す（板の端からはみ出し、互いに重なっていた）
    - Seeed の XIAO の足跡の外形の線を消す（パッドと板の端にかかる。置き場所はパッドで分かる）
    - 電池の − と電源スイッチのパッドにだけ短い文字を裏に置く"""
    for fp in board.GetFootprints():
        for f in fp.GetFields():
            if f.IsReference():
                f.SetVisible(False)
        if fp.GetReference() == "U_MCU":
            for g in list(fp.GraphicalItems()):
                if g.GetLayer() == pcbnew.F_SilkS:
                    fp.Remove(g)
    h = JLC["text_height_min"]
    for text, (x, y) in HAND_LABELS.items():
        t = pcbnew.PCB_TEXT(board)
        t.SetText(text)
        t.SetLayer(pcbnew.B_SilkS)
        t.SetMirrored(True)
        t.SetPosition(pcbnew.VECTOR2I_MM(x, y))
        t.SetTextSize(pcbnew.VECTOR2I_MM(h, h))
        t.SetTextThickness(pcbnew.FromMM(0.15))
        board.Add(t)


def main():
    tries = []
    for passes in PASSES_TRIED:
        board, info = _routed_board(passes)
        tries.append({k: info[k] for k in ("passes", "log_unrouted", "unconnected_after_route")})
        print("  試行", tries[-1])
        if info["log_unrouted"] == 0 and info["unconnected_after_route"] == 0 and not info["one_sided_vias_left"]:
            break
    else:
        raise SystemExit(f"どの回数でも引ききれなかった: {tries}")
    info["tries"] = tries
    ring = info.pop("ring")
    info["gnd_vias"] = {"ring": ring, "ring_spots": len(_ring()), "grid": stitch(board, _grid())}
    have = {(round(pcbnew.ToMM(v.GetPosition().x), 2), round(pcbnew.ToMM(v.GetPosition().y), 2))
            for v in board.GetTracks() if isinstance(v, pcbnew.PCB_VIA) and v.GetNetname() == "GND"}
    info["ring_skipped"] = [(round(x, 2), round(y, 2)) for x, y in _ring() if (round(x, 2), round(y, 2)) not in have]
    info["ring_points"] = [(round(x, 2), round(y, 2)) for x, y in _ring() if (round(x, 2), round(y, 2)) in have]
    pour(board)
    thicken_silk(board)
    # 参照名は JLC の文字の下限（1.0mm）まで縮める。HHKB の子基板は 0.8 にしていたが、JLC の下限を割っていた
    h = JLC["text_height_min"]
    for fp in board.GetFootprints():
        texts = [fp.Reference()] + [t for t in fp.GraphicalItems() if isinstance(t, pcbnew.PCB_TEXT)]
        for t in texts:
            if t.GetLayer() in (pcbnew.F_SilkS, pcbnew.B_SilkS):
                t.SetTextSize(pcbnew.VECTOR2I_MM(h, h))
    tidy_silk(board)
    n, unknown = fab_fields.stamp(board, SPEC)
    if unknown:
        raise SystemExit(f"種類の決まっていない部品（spec.FAB_KINDS）: {unknown}")
    info["fab_fields"] = n
    # foundry の npth_too_close_to_edge は ORIGIN を中心とした板を仮定する。この板は中心がずれているので、
    # 同じ判定（穴の縁から外形まで NPTH_EDGE_MIN）をこの外形で行う
    bad = []
    for fp in board.GetFootprints():
        for pad in fp.Pads():
            if pad.GetAttribute() != pcbnew.PAD_ATTRIB_NPTH:
                continue
            x, y = pcbnew.ToMM(pad.GetPosition().x), pcbnew.ToMM(pad.GetPosition().y)
            gap = min(x - X0, X1 - x, y - Y0, Y1 - y) - pcbnew.ToMM(pad.GetDrillSize().x) / 2
            if gap < NPTH_EDGE_MIN:
                bad.append(f"{fp.GetReference()} が外形まで {gap:.2f}mm")
    if bad:
        raise SystemExit("穴が外形に近すぎる: " + "; ".join(bad))
    info["unconnected"] = board.GetConnectivity().GetUnconnectedCount(True)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    pcbnew.SaveBoard(str(OUT), board)
    sync_project_rules(OUT)
    (PROJ / "pcb" / "db_route.json").write_text(json.dumps(info, ensure_ascii=False, indent=1) + "\n")
    print("OK" if info["unconnected"] == 0 and info["log_unrouted"] == 0 else "NG", OUT, info)


if __name__ == "__main__":
    main()
