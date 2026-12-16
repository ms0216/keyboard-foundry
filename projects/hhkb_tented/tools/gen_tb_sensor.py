"""右手のトラックボールのセンサー基板（PMW3610）を作る。**KiCad の Python。**

    "$KICAD_PYTHON" projects/hhkb_tented/tools/gen_tb_sensor.py
    .venv/bin/python3 -m foundry.drc projects/hhkb_tented/pcb/tb_sensor.kicad_pcb

**出どころと許諾。**この板は siderakb の pmw3610-pcb v2.1.0（https://github.com/siderakb/pmw3610-pcb・
Copyright SideraKB・CERN-OHL-P-2.0）から起こした派生物。写しは projects/hhkb_tented/reference/siderakb_pmw3610/
（.kicad_pcb は v2.1.0 と同じバイト列・LICENSE 同梱）。CERN-OHL-P は改変と再配布を許し、許諾の文面と
著作権の表示を残すことを求める。板のシルクと docs/trackball.md にも書いてある。

siderakb v2.1 と**同じにするもの**（どれも siderakb の実物から写した。検査が実物と突き合わせる）:
  - センサー U1 の足跡（siderakb の "PMW3610DM-SUDU 16Pin" をそのまま読む）・位置・向き → 光学中心 (150, 100)
  - 4 つの取付穴の**位置**、外形の上・下・右の辺と角の R3
  - センサーの足 16 本の結線（VDDIO を VIN へ直結した点だけ違う）、部品の値と LCSC の番号（U2・C1〜C9・R1）
  - 部品を全部 表 F（センサー本体の側・球と反対）に置く。裏 B（球の側）に出るのは U1 の足のはんだだけ
変えるもの（理由は docs/trackball.md §8）:
  - 取付穴 φ3.2（M3）→ **φ2.2（M2）**。M2 で留めるので 0.6 ずれていた
  - J1: 2.54mm の穴（線を手ではんだ付け）→ **JST SH 7 ピン横 SM07B-SRSS-TB**（子基板の J_ACC と同じ品・
    同じ並び。まっすぐな SH のケーブルでつながる）。siderakb とは 2 番と 3 番を入れ替えた（GND を SDIO と SCLK の間に）。口は −x の縁（カップの座標の +y＝線の溝の側）
  - 外形の左の辺を 1.75 外へ（138.25 → 136.5）。J1 の固定の金具と外形の間を 0.4 以上、J1 の信号のパッドと
    U1 の足の間を 1.55 取るため
  - JP1（電圧の切り替えのジャンパ）を消し、**VDDIO を VIN へ銅で直結**（siderakb の「3.3V Logic」[1-2 3] と同じ結線）。
    2–3 を誤って閉じると VDDIO が 1.8V になり、約 3V で動く XIAO の出力がセンサーへ流れ込む
  - FPC の口 J2・JP2・未実装の C10 を消す（使わない）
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
from foundry.pcb_rules import JLC, sync_project_rules  # noqa: E402
from foundry.project import load                        # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parent))
import gen_db as db                                     # noqa: E402  ベタへのサーマルの決め方を子基板と共有する

SPEC = load("hhkb_tented").spec

PROJ = ROOT / "projects" / "hhkb_tented"
OUT = PROJ / "pcb" / "tb_sensor.kicad_pcb"
WORK = paths.BUILD / "hhkb_tented" / "tb_sensor_route"
FP = paths.KICAD_FOOTPRINTS
SIDERAKB = PROJ / "reference" / "siderakb_pmw3610"     # U1 の足跡はここから読む（写さない）
MM = pcbnew.FromMM

# 外形（KiCad の座標・mm・Y 下向き）。上 84.25・下 115.75・右 161.75・角 R3 は siderakb v2.1 と同じ。
# 左だけ 138.25 → 136.5（J1 を置くため）
X0, X1, Y0, Y1 = 136.5, 161.75, 84.25, 115.75
CORNER_R = 3.0
TRACK_W = 0.25
PWR_W = 0.4
GND_CLEAR = 0.3
POWER_NETS = {"VIN", "GND", "+1V8"}
# チャージポンプとレーザーの線。データシート（図 6 の注記）は CP・CN・VCP を 20mil（0.508mm）より太く 3mm 未満で、と書く。
# siderakb の .kicad_pcb はこの 3 本と −VCSEL を 0.5、+VCSEL を 0.3〜0.5 で引いている。レーザーの ±VCSEL も同じ組に入れる
# （2026-12-17 の基板の見直し・それまではどれも 0.25）
PUMP_W = 0.51
PUMP_NETS = {"CP", "CN", "VCP", "+VCSEL", "-VCSEL"}
# ねじの頭・座金（F）とシム（B）が載る円に線・ビアを通さない（両面）。半径は spec の外径から導く
HEAD_R = max(SPEC.TB_WASHER[0], SPEC.TB_SHIM_OD, SPEC.TB_SCREW_HEAD[0]) / 2 + 0.4
PASSES_TRIED = (100, 150, 200, 60, 80, 120, 250, 300)

# U1 の足 → ネット。**siderakb v2.1 の .kicad_pcb と同じ**（VDDIO の 6 番だけ VIN）。4 番は NC
U1_NETS = {"1": "+VCSEL", "2": "SDIO", "3": "SCLK", "5": "nCS", "6": "VIN", "7": "nRESET", "8": "MOTION",
           "9": "VCP", "10": "+VCSEL", "11": "GND", "12": "CP", "13": "CN", "14": "+1V8",
           "15": "-VCSEL", "16": "-VCSEL"}
# J1 の並びは子基板の J_ACC と 1:1（1 VIN・2 SDIO・3 GND・4 SCLK・5 nCS・6 MOTION・7 nRESET）。
# siderakb の J1（2.54mm・1 VIN・2 GND・3 SDIO）から 2 と 3 を入れ替えた: GND を SDIO と SCLK の間の盾に（spec.ACC_PORT）
J1_NETS = {"1": "VIN", "2": "SDIO", "3": "GND", "4": "SCLK", "5": "nCS", "6": "MOTION", "7": "nRESET",
           "MP": "GND"}

R0603 = (FP / "Resistor_SMD.pretty", "R_0603_1608Metric")
C0603 = (FP / "Capacitor_SMD.pretty", "C_0603_1608Metric")
C0805 = (FP / "Capacitor_SMD.pretty", "C_0805_2012Metric")
HOLE = (FP / "MountingHole.pretty", "MountingHole_2.2mm_M2")
TP = (FP / "TestPoint.pretty", "TestPoint_Pad_D1.5mm")

PARTS = [
    # (参照名, (ライブラリ, 名前), (x, y, 角度, 面), {パッド: ネット}, 値)。LCSC は spec.PARTS から fab_fields が焼く
    ("U1", (SIDERAKB, "PMW3610DM-SUDU 16Pin"), (150.0, 102.988, 90, "F"), U1_NETS, "PMW3610DM-SUDU"),
    # 口（足跡の +y）を −x の縁へ。体の前の面が x 137.125（外形から 0.625 内）、固定の金具の外の端が 136.925（0.425 内）。
    # J1 の信号のパッドと U1 の足の間は 1.55（7 本が上下に入れ替わりながら通る。1.0 では MOTION が引けなかった）
    ("J1", (FP / "Connector_JST.pretty", "JST_SH_SM07B-SRSS-TB_1x07-1MP_P1.00mm_Horizontal"),
     (139.7, 100.0, -90, "F"), J1_NETS, "SM07B-SRSS-TB"),
    # LDO の組（U2・C8・C9）は siderakb では下の縁（切り欠きと縁の間 4.5）にあったが、穴の頭の円に左右を
    # 塞がれて袋小路になり、引ききれなかった（2026-12-14）。J2 を消して空いた上の縁へ移した
    ("U2", (FP / "Package_TO_SOT_SMD.pretty", "SOT-23-5_HandSoldering"), (150.0, 88.0, 0, "F"),
     {"1": "VIN", "2": "GND", "3": "VIN", "5": "+1V8"}, "TLV74318PDBVR"),      # 4 は NC（siderakb は未実装の C10）
    # 以下、位置は siderakb と同じ。C3・C5・R1 は J1 に場所を譲って、C8・C9 は U2 と一緒に動かした
    ("C1", C0805, (159.459, 100.25, 90, "F"), {"1": "+1V8", "2": "GND"}, "3.3uF"),
    ("C2", C0603, (157.5, 100.25, 90, "F"), {"1": "+1V8", "2": "GND"}, "100nF"),
    ("C3", C0603, (141.3, 106.5, 180, "F"), {"1": "VIN", "2": "GND"}, "100nF"),       # VDDIO（6 番）の脇。GND を縁へ
    ("C4", C0603, (157.5, 104.0, 90, "F"), {"1": "CP", "2": "CN"}, "100nF"),
    ("C5", C0603, (142.4, 92.8, 90, "F"), {"1": "+VCSEL", "2": "GND"}, "10nF"),       # 1 番の上
    ("C6", C0805, (159.459, 107.811, 90, "F"), {"1": "VCP", "2": "GND"}, "10uF"),
    ("C7", C0603, (157.5, 108.0, 90, "F"), {"1": "VCP", "2": "GND"}, "10nF"),
    # C8 は横向き（VIN を U2 の側・GND を外の側）。縦だと U2 の 1 番と 3 番（どちらも VIN）をつなぐ線が C8 の GND の
    # パッドを三方から囲み、ベタが細い隙間 1 か所からしか届かなかった（2026-12-17・スポークが 1 本の DRC で見つけた）
    ("C8", C0603, (146.0, 88.0, 180, "F"), {"1": "VIN", "2": "GND"}, "1uF"),
    # C9 も同じ理由で横向き（+1V8 を U2 の側・GND を外へ）。縦では GND のパッドが線に囲まれ、つながりはパッドに重なった
    # ビアだけだった（ビアをパッドに載せないようにしたら島になった・2026-12-17）
    ("C9", C0603, (154.0, 88.0, 0, "F"), {"1": "+1V8", "2": "GND"}, "1uF"),
    ("R1", R0603, (141.3, 108.25, 180, "F"), {"1": "VIN", "2": "nRESET"}, "10k"),    # nRESET の引き上げ。VIN を U1 の側へ
    # 測る所（siderakb と同じ 3 つ・同じ位置）。手で当てるだけで部品ではない
    ("TP1", TP, (160.35, 91.25, 0, "F"), {"1": "GND"}, "GND"),
    ("TP2", TP, (160.35, 93.95, 0, "F"), {"1": "VIN"}, "VIN"),
    ("TP3", TP, (160.35, 96.65, 0, "F"), {"1": "+1V8"}, "1V8"),
    # 位置は siderakb と同じ・穴を M2 に
    ("H1", HOLE, (141.25, 112.75, 0, "F"), {}, "M2"),
    ("H2", HOLE, (141.25, 87.25, 0, "F"), {}, "M2"),
    ("H3", HOLE, (158.75, 87.25, 0, "F"), {}, "M2"),
    ("H4", HOLE, (158.75, 112.75, 0, "F"), {}, "M2"),
]

# 裏 B（球の側・部品が無い）の上の空きに置く文字。CERN-OHL-P の出どころの表示。レンズのつば（光学中心から
# 長い方の半分 6.45 → y 93.55）より上に収める
SILK = [("TB SENSOR", (150.0, 85.8)),
        ("from siderakb", (150.0, 87.6)),
        ("pmw3610-pcb v2.1", (150.0, 89.4)),
        ("CERN-OHL-P-2.0", (150.0, 91.2))]


def _net(board, name):
    n = board.FindNet(name)
    if n is None:
        n = pcbnew.NETINFO_ITEM(board, name)
        board.Add(n)
    return n


def _edge(board, kind, *pts):
    s = pcbnew.PCB_SHAPE(board, kind)
    if kind == pcbnew.SHAPE_T_SEGMENT:
        s.SetStart(pcbnew.VECTOR2I_MM(*pts[0]))
        s.SetEnd(pcbnew.VECTOR2I_MM(*pts[1]))
    else:
        s.SetArcGeometry(*(pcbnew.VECTOR2I_MM(*p) for p in pts))
    s.SetLayer(pcbnew.Edge_Cuts)
    s.SetWidth(MM(0.05))
    board.Add(s)


def _outline(board):
    r = CORNER_R
    _edge(board, pcbnew.SHAPE_T_SEGMENT, (X0 + r, Y0), (X1 - r, Y0))
    _edge(board, pcbnew.SHAPE_T_SEGMENT, (X1, Y0 + r), (X1, Y1 - r))
    _edge(board, pcbnew.SHAPE_T_SEGMENT, (X1 - r, Y1), (X0 + r, Y1))
    _edge(board, pcbnew.SHAPE_T_SEGMENT, (X0, Y1 - r), (X0, Y0 + r))
    k = r * (1 - math.sqrt(0.5))
    _edge(board, pcbnew.SHAPE_T_ARC, (X0, Y0 + r), (X0 + k, Y0 + k), (X0 + r, Y0))
    _edge(board, pcbnew.SHAPE_T_ARC, (X1 - r, Y0), (X1 - k, Y0 + k), (X1, Y0 + r))
    _edge(board, pcbnew.SHAPE_T_ARC, (X1, Y1 - r), (X1 - k, Y1 - k), (X1 - r, Y1))
    _edge(board, pcbnew.SHAPE_T_ARC, (X0 + r, Y1), (X0 + k, Y1 - k), (X0, Y1 - r))


def _poly_zone(board, pts):
    z = pcbnew.ZONE(board)
    v = pcbnew.VECTOR_VECTOR2I()
    for x, y in pts:
        v.append(pcbnew.VECTOR2I_MM(x, y))
    z.AddPolygon(v)
    return z


def holes():
    return [(x, y) for ref, _, (x, y, _r, _s), _n, _v in PARTS if re.fullmatch(r"H\d", ref)]


def _hole_keepouts(board):
    """ねじの頭・座金・シムの載る円（8 角形・外接）に線とビアを通さない。ベタの GND はよい。"""
    rr = HEAD_R / math.cos(math.pi / 8)
    for i, (x, y) in enumerate(holes()):
        z = _poly_zone(board, [(x + rr * math.cos(2 * math.pi * (k + 0.5) / 8),
                                y + rr * math.sin(2 * math.pi * (k + 0.5) / 8)) for k in range(8)])
        z.SetIsRuleArea(True)
        z.SetZoneName(f"HEAD_H{i + 1}")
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


def _cutout_keepout(board):
    """U1 の切り欠きの周りに線・ビアを通さない（両面）。Freerouting は足跡の中の Edge.Cuts を知らず、
    切り欠きの縁に線を引いた（DRC の copper_edge_clearance・2026-12-14）。"""
    x0, y0, x1, y1 = _cutout(board)
    m = JLC["edge_clearance"] + 0.05
    z = _poly_zone(board, [(x0 - m, y0 - m), (x1 + m, y0 - m), (x1 + m, y1 + m), (x0 - m, y1 + m)])
    z.SetIsRuleArea(True)
    z.SetZoneName("U1_CUTOUT")
    ls = pcbnew.LSET()
    ls.AddLayer(pcbnew.F_Cu)
    ls.AddLayer(pcbnew.B_Cu)
    z.SetLayerSet(ls)
    z.SetDoNotAllowTracks(True)
    z.SetDoNotAllowVias(True)
    z.SetDoNotAllowZoneFills(False)      # ベタは切り欠きの縁から自分で離れる
    z.SetDoNotAllowPads(False)
    z.SetDoNotAllowFootprints(False)
    board.Add(z)


# 表 F の J1 の後ろ（口の側）と左の縁に線を通さない（ベタとビアはよい）。ここを VIN の線が回り込むと、J1 の 2 番
# （GND）と C3 の GND のベタが線に囲まれて島になった（2026-12-14）。J1 の信号は全部 U1 の側（+x）へ出る
EDGE_STRIP = (X0, 94.6, 140.85, 107.3)      # 下の端は C3 の下まで（R1 の nRESET のパッドは外す）


def _edge_strip_keepout(board):
    z = _poly_zone(board, [(EDGE_STRIP[0], EDGE_STRIP[1]), (EDGE_STRIP[2], EDGE_STRIP[1]),
                           (EDGE_STRIP[2], EDGE_STRIP[3]), (EDGE_STRIP[0], EDGE_STRIP[3])])
    z.SetIsRuleArea(True)
    z.SetZoneName("J1_BACK")
    z.SetLayer(pcbnew.F_Cu)
    z.SetDoNotAllowTracks(True)
    z.SetDoNotAllowVias(False)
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
        if re.fullmatch(r"H\d", ref):
            # 取付穴の足跡のコートヤード（φ4.9）は U1 の広いコートヤード（足の外 1.5）に重なる。穴の位置は
            # siderakb のまま動かさない。重なっても物は当たらない: 頭・座金（F）とシム（B）が載る円は
            # _hole_keepouts が線から守り、座金とパッドの距離は検査（test_washers_clear_...）が見る
            for g in list(fp.GraphicalItems()):
                if g.GetLayer() in (pcbnew.F_CrtYd, pcbnew.B_CrtYd):
                    fp.Remove(g)
        missing = set(nets) - names
        if missing:
            raise SystemExit(f"{ref}: 足跡に無いパッド {sorted(missing)}")


# --- 配線・ビアの後始末: gen_db.py と同じ手順（3 枚目で共通になった。foundry へ抜き出すのは open-gaps に残す）---
def freeroute(board, passes):
    jar = paths.FREEROUTING_JAR
    if not jar.exists():
        raise SystemExit(f"Freerouting が無い: {jar}")
    with zipfile.ZipFile(jar) as z:
        rev = [l for l in z.read("META-INF/MANIFEST.MF").decode().splitlines() if l.startswith("Build-Revision")]
    WORK.mkdir(parents=True, exist_ok=True)
    dsn, ses, log = WORK / "tb_sensor.dsn", WORK / "tb_sensor.ses", WORK / "freerouting.log"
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
    ns = board.GetDesignSettings().m_NetSettings
    nc = pcbnew.NETCLASS("PWR")
    nc.SetTrackWidth(MM(PWR_W))
    ns.SetNetclass("PWR", nc)
    for n in sorted(POWER_NETS):
        ns.SetNetclassPatternAssignment(n, "PWR")
    pump = pcbnew.NETCLASS("PUMP")
    pump.SetTrackWidth(MM(PUMP_W))
    ns.SetNetclass("PUMP", pump)
    for n in sorted(PUMP_NETS):
        ns.SetNetclassPatternAssignment(n, "PUMP")
    board.SynchronizeNetsAndNetClasses(True)


def _via_sides(board, v):
    pos, r = v.GetPosition(), v.GetWidth(pcbnew.F_Cu) / 2
    sides = set()
    for t in board.GetTracks():
        if isinstance(t, pcbnew.PCB_VIA) or t.GetNetCode() != v.GetNetCode():
            continue
        if min((t.GetStart() - pos).EuclideanNorm(), (t.GetEnd() - pos).EuclideanNorm()) <= r:
            sides.add(t.GetLayer())
    for fp in board.GetFootprints():
        for pad in fp.Pads():
            if pad.GetNetCode() == v.GetNetCode() and pad.HitTest(pos):
                sides.update(l for l in (pcbnew.F_Cu, pcbnew.B_Cu) if pad.IsOnLayer(l))
    return sides


def drop_one_sided_vias(board):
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
        if t.GetStart() == t.GetEnd():
            board.Remove(t)
    return gone


def one_sided_vias(board):
    return [(round(pcbnew.ToMM(v.GetPosition().x), 2), round(pcbnew.ToMM(v.GetPosition().y), 2), v.GetNetname())
            for v in board.GetTracks()
            if isinstance(v, pcbnew.PCB_VIA) and v.GetNetname() != "GND" and len(_via_sides(board, v)) < 2]


def _cutout(board):
    """U1 の足跡の Edge.Cuts（基板の切り欠き）の外接矩形。ビアを打たない所。"""
    u1 = next(f for f in board.GetFootprints() if f.GetReference() == "U1")
    bb = [g.GetBoundingBox() for g in u1.GraphicalItems() if g.GetLayer() == pcbnew.Edge_Cuts][0]
    return tuple(pcbnew.ToMM(v) for v in (bb.GetX(), bb.GetY(), bb.GetRight(), bb.GetBottom()))


def _grid(board):
    cx0, cy0, cx1, cy1 = _cutout(board)
    pts = []
    y = Y0 + 1.2
    while y < Y1 - 1.0:
        x = X0 + 1.2
        while x < X1 - 1.0:
            in_cut = cx0 - 0.8 < x < cx1 + 0.8 and cy0 - 0.8 < y < cy1 + 0.8
            if not in_cut and _via_spot_ok(x, y):
                pts.append((x, y))
            x += 2.0
        y += 2.0
    return pts


def _collides(board, via):
    pos = via.GetPosition()
    r = via.GetWidth(pcbnew.F_Cu) / 2 + MM(0.3)
    for fp in board.GetFootprints():
        for pad in fp.Pads():
            bb = pad.GetBoundingBox()
            if pad.GetNetname() == "GND" and pad.GetAttribute() == pcbnew.PAD_ATTRIB_SMD:
                # GND の面実装のパッドの脇に GND のビアを打つのはよいが、パッドに載せない（0.1 離す）。以前は載ってよいことに
                # なっていて、C6・C8・C9 の GND にビアが重なった: スポークを飛ばして裏のベタへ直結し、穴にはんだが吸われる
                # （2026-12-17 の独立の見直し）
                bb.Inflate(int(via.GetWidth(pcbnew.F_Cu) / 2 + MM(0.1)))
            else:
                bb.Inflate(int(r))
            if bb.Contains(pos):
                return True
    for t in board.GetTracks():
        if t.m_Uuid.AsString() == via.m_Uuid.AsString():
            continue
        if isinstance(t, pcbnew.PCB_VIA):
            if (t.GetPosition() - pos).EuclideanNorm() < t.GetWidth(pcbnew.F_Cu) / 2 + r:
                return True
        elif t.GetNetname() == "GND":
            continue
        elif t.HitTest(pos, int(r + t.GetWidth() / 2)):
            return True
    return False


def stitch(board, pts):
    gnd = board.FindNet("GND")
    placed = []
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
            placed.append((round(x, 2), round(y, 2)))
    return placed


def gnd_fanout(board):
    """**配線のあと**、表 F の GND の面実装のパッドごとに脇（パッドの端から 0.45 外の円の上）へ GND のビアを 1 つ打つ。
    パッドの周りのベタが線に囲まれて島になっても裏のベタへ抜ける（C3・C9・J1 の 2 番が島になった・2026-12-14）。
    配線の前に打つと Freerouting が消した。打てたパッド → 位置を返す（打てなかったパッドは名前だけ・値 None）。"""
    out = {}
    for fp in board.GetFootprints():
        for i, pad in enumerate(fp.Pads()):
            if pad.GetNetname() != "GND" or pad.GetAttribute() != pcbnew.PAD_ATTRIB_SMD:
                continue
            key = f"{fp.GetReference()}.{pad.GetNumber()}.{i}"
            c = pad.GetPosition()
            d = pcbnew.ToMM(max(pad.GetSize().x, pad.GetSize().y)) / 2 + 0.45
            cx, cy = pcbnew.ToMM(c.x), pcbnew.ToMM(c.y)
            out[key] = None
            for k in range(16):
                x, y = cx + d * math.cos(2 * math.pi * k / 16), cy + d * math.sin(2 * math.pi * k / 16)
                if not _via_spot_ok(x, y):
                    continue
                if stitch(board, [(x, y)]):
                    out[key] = (round(x, 2), round(y, 2))
                    break
    return out


def _via_spot_ok(x, y):
    """外形の内側（角の R を含めて縁から 0.8）で、ねじの円の外。"""
    if not (X0 + 0.8 < x < X1 - 0.8 and Y0 + 0.8 < y < Y1 - 0.8):
        return False
    ccx = min(max(x, X0 + CORNER_R), X1 - CORNER_R)
    ccy = min(max(y, Y0 + CORNER_R), Y1 - CORNER_R)
    if math.hypot(x - ccx, y - ccy) > CORNER_R - 0.8:
        return False
    return not any(math.hypot(x - hx, y - hy) < HEAD_R + 0.5 for hx, hy in holes())


def pour(board):
    db.thermal_pads(board)
    gnd = board.FindNet("GND")
    for layer in (pcbnew.F_Cu, pcbnew.B_Cu):
        z = _poly_zone(board, [(X0, Y0), (X1, Y0), (X1, Y1), (X0, Y1)])
        z.SetNet(gnd)
        z.SetLayer(layer)
        z.SetZoneName(f"GND_{'F' if layer == pcbnew.F_Cu else 'B'}")
        z.SetLocalClearance(MM(GND_CLEAR))
        z.SetMinThickness(MM(0.25))
        z.SetPadConnection(pcbnew.ZONE_CONNECTION_FULL)
        db.pour_zone_thermal(z)
        z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
        board.Add(z)
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    board.BuildConnectivity()


def _routed_board(passes):
    """置いて引く。**GND は Freerouting に引かせない**（両面のベタと格子のビアでつなぐ）。GND も引かせると
    どの回数でも 1〜3 本が残った（2026-12-14）。パッドの脇に先に打ったビアは Freerouting が消した。GND がつながったかはベタを流したあとの未接続の数で見る。"""
    board = pcbnew.CreateEmptyBoard()
    board.SetCopperLayerCount(2)
    _apply_rules(board)
    board.GetDesignSettings().m_NetSettings.GetDefaultNetclass().SetTrackWidth(MM(TRACK_W))
    _outline(board)
    place(board)
    _hole_keepouts(board)
    _cutout_keepout(board)
    _edge_strip_keepout(board)
    power_class(board)
    gnd = board.FindNet("GND")
    gnd_pads = [p for f in board.GetFootprints() for p in f.Pads() if p.GetNetCode() == gnd.GetNetCode()]
    for p in gnd_pads:
        p.SetNetCode(0)
    info = freeroute(board, passes)
    for p in gnd_pads:
        p.SetNet(gnd)
    info["one_sided_vias_dropped"] = drop_one_sided_vias(board)
    info["one_sided_vias_left"] = one_sided_vias(board)
    info["gnd_fanout"] = gnd_fanout(board)
    info["gnd_vias"] = stitch(board, _grid(board))
    pour(board)
    info.update(passes=passes, unconnected_after_route=board.GetConnectivity().GetUnconnectedCount(True))
    return board, info


def tidy_silk(board):
    """参照名は隠す（小さい板で互いに重なる）。値も隠す。出どころの文字だけ裏 B に置く。"""
    for fp in board.GetFootprints():
        for f in fp.GetFields():
            if f.IsReference() or f.IsValue():
                f.SetVisible(False)
    h = JLC["text_height_min"]
    for text, (x, y) in SILK:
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
    thicken_silk(board)
    tidy_silk(board)
    n, unknown = fab_fields.stamp(board, SPEC)
    if unknown:
        raise SystemExit(f"種類の決まっていない部品（spec.FAB_KINDS）: {unknown}")
    info["fab_fields"] = n
    info["unconnected"] = board.GetConnectivity().GetUnconnectedCount(True)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    pcbnew.SaveBoard(str(OUT), board)
    sync_project_rules(OUT)
    (PROJ / "pcb" / "tb_sensor_route.json").write_text(json.dumps(info, ensure_ascii=False, indent=1) + "\n")
    print("OK" if info["unconnected"] == 0 and info["log_unrouted"] == 0 else "NG", OUT, info)


if __name__ == "__main__":
    main()
