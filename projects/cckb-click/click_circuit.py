"""cckb-click の回路を**データとして**宣言する。**ここが回路の唯一の出どころ。**

    PART = (参照名, 種類, {ピン名: ネット名})      種類は foundry/pinmap.py の PINS のキー

**電気の設計は CCKB と同じ**（projects/cckb/circuit.py）。違うのは部品と、XIAO のピンの割り当て（2026-11-19・基板の上の行き先の向きで選んだ）と、拡張キット（kits）:

    CR1632 ＋（クリップ）→ 電源スイッチ MSK12C02（2 共通 → 3）→ VBAT_SW ┬ 1MΩ → VBAT_SENSE（D0）→ 1MΩ → GND
                                                                      └ D_PWR（BAT46W）A→K → V3V3（XIAO の 3V3）
    CR1632 − → 基板の裸の銅 → GND。**XIAO の BAT には何も繋がない**
    載せないコンデンサのランド: C_BAT（VBAT_SW–GND）・C_3V3（V3V3–GND）。JLC は実装しない
    行 5 本 ROW0..4 → XIAO D1・D12・D2・D17・D19。列 15 本 ← 74LVC595 ×2（SPI: SCK=D9・MOSI=D8・CS=D18。MOSI → U2 → U1）
    キーごとに BAT46W（col2row: COL → スイッチ → A→K → ROW）
    幅の広いキー 11 個は、真ん中のスイッチと**並列の空きランド**が左右にある（SWA{i}・SWB{i}。JLC は実装しない）
    電源スイッチの枠（4）は GND（図面の回路図）

- ピンは**名前で**書き、パッド番号は pinmap.resolve で引く（引けなければ落ちる）
- **繋がないピンは "NC" と書く**
- 基板（pcb_extra.py）はここを読んでネットを張り、tests/test_cckb_click_pcb.py は**配線して塗った板**のパッドのネットを
  ここと端から端まで突き合わせる

KiCad の Python（3.9）からも読むので標準ライブラリだけ。
"""

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
for _p in (str(ROOT), str(HERE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

NC = "NC"

# XIAO のピン → ネット。**overlay（config/boards/shields/cckb_click/cckb_click.overlay）と同じ**（2026-11-19 に行き先の向きで割り当て直した。CCKB とは違う）
XIAO_PINS = {
    "GND": "GND", "3V3": "V3V3", "5V": NC, "BAT": NC,
    # ピンは**行き先の向き**で割り当てる（2026-11-19・docs/kits-study.md §8.1・build/cckb-click/kits/corner_plan.png）。
    # 手前の列（西から D0・D11・D1・D12・D2・D13・D3・D4・D5・D6）: 西の 5 本は裏で左の縁を奥へ（電池の電圧・左の INT・行 0〜2）、
    # 東の 5 本は裏で手前の縁を東へ束で走る（右の INT・リセット・I2C・手前の INT。並びは spec.KIT_RUN）。束に入るピンは全部、奥へ行くピンより東にあるので、
    # 裏の線どうしがまたがない。I2C は nRF52840 の「速い I/O」（Nordic の表で low frequency と書かれていない P0.04・P0.05 = D4・D5）。
    # 奥の列（西から 3V3・D10・D19・D9・D18・D8・D17・D7）: SPI の 3 本は真上の 595 のピンへ表をまっすぐ（SCK = D9 → 11 番・
    # CS = D18 → 12 番・MOSI = D8 → 14 番）。行 3 は D17 から表を上がってバス（y −26.45）へ。行 4 は D19 の貫通から XIAO の下を
    # 裏で手前へ下り、束の**いちばん奥**を走って、アンテナの禁止域のすぐ東で奥のバスへ上がる（束から裏で曲がって抜ける線は、
    # いちばん奥でないとほかの線をまたぐ。ほかの束の線はビアで表へ抜けるので、並びを選ばない）。
    # Zephyr の xiao_nrf52840_plus: D0 P0.02・D1 P0.03・D2 P0.28・D3 P0.29・D4 P0.04・D5 P0.05・D6 P1.11・D7 P1.12・D8 P1.13・
    # D9 P1.14・D10 P1.15・D11 P0.15・D12 P0.19・D13 P1.01・D17 P1.03・D18 P1.05・D19 P1.07
    # ⚠️ D17 と D19 の名前は Seeed の資料どうしで逆（wiki と KiCad は D17 = P1.03・Arduino の variant.cpp は D17 = P1.07）。**位置と P 番号が正**:
    # D7 と D8 の間の半穴 = P1.03（行 3）・D9 と D10 の間 = P1.07（行 4）。名前だけ見て入れ替えない
    "D0": "VBAT_SENSE", "D11": "INT_L", "D1": "ROW0", "D12": "ROW1", "D2": "ROW2",
    "D13": "INT_R", "D3": "KIT_RST", "D4": "I2C_SDA", "D5": "I2C_SCL", "D6": "INT_F",
    "D10": NC, "D19": "ROW4", "D9": "SPI_SCK", "D18": "CS", "D8": "SPI_MOSI", "D17": "ROW3", "D7": NC,
    "D14": NC, "D15": NC, "D16": NC,
}

# 拡張キットの口: L = 左・F = 手前・R = 右 → TCA9546A のチャネル。**基板の上の向きで選んだ**（2026-11-19・docs/kits-study.md §8.1）:
# TCA（90°）の手前の列の ch0・ch1 は手前の束へ（手前の口・右の口）。奥の列の真ん中の ch3 はビアで裏へ落として東の上り口から奥の通り道を西へ（左の口）。
# 使わない ch2（奥の列の東の端）は真上に引き上げを並べる（TI の E2E: 使わない口も弱い引き上げで VCC へ。3V3 は表、左の口は裏なのでまたがない）
PORTS = {"L": 3, "F": 0, "R": 1}
UNUSED_CH = 2

_Q = ["Q0", "Q1", "Q2", "Q3", "Q4", "Q5", "Q6", "Q7"]     # QA..QH（pinmap の NXP 名）


def _595(ref, first_col, n_cols, ds, q7s):
    pins = {"VCC": "V3V3", "GND": "GND",
            "MR": "V3V3",          # マスタリセット（Low で消える）。浮かせない
            "OE": "GND",           # 出力許可（Low で有効）。浮かせると全列が High-Z
            "DS": ds, "SH_CP": "SPI_SCK", "ST_CP": "CS", "Q7S": q7s}
    for i, q in enumerate(_Q):
        pins[q] = f"COL{first_col + i}" if i < n_cols else NC
    return (ref, "74LVC595", pins)


def electronics():
    """キー以外の部品。[(参照名, 種類, {ピン: ネット})]。"""
    return [
        ("U_MCU", "xiao_nrf52840_plus", dict(XIAO_PINS)),
        # 数珠つなぎは MOSI → U2 → U1（2026-11-19 に逆にした: MOSI は XIAO から真上の U2 へ入り、U2 の 9 番〔西の端〕から
        # 裏の横の線で U1 の 14 番へ。docs/kits-study.md §8.1）。列の割り当て（U1 = 列 0〜7）は同じ
        _595("U1", 0, 8, "U2_U1", NC),
        _595("U2", 8, 7, "SPI_MOSI", "U2_U1"),
        ("C_U1", "cap_100n", {"1": "V3V3", "2": "GND"}),
        ("C_U2", "cap_100n", {"1": "V3V3", "2": "GND"}),
        ("BT1", "coin_clip_my1632", {"+": "VBAT_IN", "-": "GND"}),
        # 2 が共通。3 は奥（+y）の端子で入、1（手前）は空き。つまみのある側の端子が共通とつながる（図面の回路図）ので、
        # つまみを奥へ寄せると入（spec.PSW_ON・枠の刻印）。**図の読み。基板が届いたらテスターで確かめる**
        ("SW_PWR", "slide_msk12c02", {"1": NC, "2": "VBAT_IN", "3": "VBAT_SW", "SHELL": "GND"}),
        ("R_HI", "res_1M", {"1": "VBAT_SW", "2": "VBAT_SENSE"}),
        ("R_LO", "res_1M", {"1": "VBAT_SENSE", "2": "GND"}),
        ("D_PWR", "schottky", {"A": "VBAT_SW", "K": "V3V3"}),
        ("TP_VSW", "testpoint", {"1": "VBAT_SW"}),      # 試験用のランド（電源スイッチの後ろの電圧を測る。CCKB には無い）
        # 部品を載せないコンデンサのランド（CCKB には無い。1 回目の監査 A 重要 1・D 重要 1）。起動の試験（open-gaps #32）の結果で
        # 利用者が容量を足す場所: 電池の側（スイッチで切れる・D_PWR の手前）と、レールの側（D_PWR の後ろ）
        ("C_BAT", "cap_land", {"1": "VBAT_SW", "2": "GND"}),
        ("C_3V3", "cap_land", {"1": "V3V3", "2": "GND"}),
    ] + kits()


def kits():
    """拡張キットの口（docs/kits-study.md・決定 2026-11-17-kits）。

        XIAO D4/D5 ─ I2C_SDA/SCL（10k で引き上げ）─ TCA9546A ─ 100Ω ─ 静電気対策 ─ 口（GND・SDA・SCL・INT）× 3
        XIAO D11/D6/D13（左・手前・右）─ INT_x（1M で引き上げ・XIAO の近くで 1nF）─ 口のそばで 1k ─ 静電気対策 ─ 口の INT
        XIAO D3 ─ KIT_RST（10k で引き上げ）─ TCA の RESET。使わない ch2（SD2・SC2）は 10k で引き上げ。A0〜A2 は GND（番地 0x70）
    口に電源は出さない（キットは自分の電池）。各口の SDA・SCL の引き上げはキットの側（キットの電池・付いているときだけ）。"""
    tca = {"A0": "GND", "A1": "GND", "A2": "GND", "RESET": "KIT_RST", "GND": "GND", "VCC": "V3V3",
           "SDA": "I2C_SDA", "SCL": "I2C_SCL", f"SD{UNUSED_CH}": f"TCA_SD{UNUSED_CH}", f"SC{UNUSED_CH}": f"TCA_SC{UNUSED_CH}"}
    for x, ch in PORTS.items():
        tca[f"SD{ch}"], tca[f"SC{ch}"] = f"TCA_SDA_{x}", f"TCA_SCL_{x}"
    out = [("U_TCA", "tca9546a", tca),
           ("C_TCA", "cap_100n_0402", {"1": "V3V3", "2": "GND"}),
           ("R_SDA", "res_10k", {"1": "V3V3", "2": "I2C_SDA"}),
           ("R_SCL", "res_10k", {"1": "V3V3", "2": "I2C_SCL"}),
           ("R_RST", "res_10k", {"1": "V3V3", "2": "KIT_RST"}),
           (f"R_SD{UNUSED_CH}", "res_10k", {"1": "V3V3", "2": f"TCA_SD{UNUSED_CH}"}),
           (f"R_SC{UNUSED_CH}", "res_10k", {"1": "V3V3", "2": f"TCA_SC{UNUSED_CH}"})]
    for x in PORTS:
        out += [
            ("J_" + x, "kit_port", {"GND": "GND", "SDA": f"PORT_SDA_{x}", "SCL": f"PORT_SCL_{x}", "INT": f"PORT_INT_{x}"}),
            # 静電気対策は**流し通し**で引く: 向かいの空きピン（10↔1・9↔2・7↔4）に同じ網を当て、線をパッドの上で一直線に通す
            # （TI SLVSBO7O 表 4-2: NC は「まっすぐ通す配線に使ってよい・浮かせても GND でもよい」）
            ("U_ESD_" + x, "tvs_4ch_dqa", {"D1P": f"PORT_SDA_{x}", "D1N": f"PORT_SCL_{x}", "D2P": f"PORT_INT_{x}", "D2N": NC,
                                           "GND": "GND", "GND2": "GND", "NC6": NC, "NC7": f"PORT_INT_{x}", "NC9": f"PORT_SCL_{x}",
                                           "NC10": f"PORT_SDA_{x}"}),
            # 付けるときの接点の順番（GND より先に信号が触れうる）と静電気の後の電流を抑える直列（見直し 4 回目）
            ("R_SDA_" + x, "res_100", {"1": f"TCA_SDA_{x}", "2": f"PORT_SDA_{x}"}),
            ("R_SCL_" + x, "res_100", {"1": f"TCA_SCL_{x}", "2": f"PORT_SCL_{x}"}),
            # INT: 口のそばで直列 1k（入口で絞る）・XIAO の側で GND への 1nF（右と手前は XIAO から線で 27・21 mm。左は XIAO のまわりに置ける穴が無く、左の縁の線の途中・XIAO から 37.5 mm。長い高インピーダンスの線の雑音と静電気。見直し 3 回目 重要 2・
            # 利用者と確かめた置き方 2026-11-19）。引き上げ 1M（10k だと接点がまたがれた間ずっと 0.24 mA。kits-study §8）
            ("R_INT_" + x, "res_1k", {"1": f"INT_{x}", "2": f"PORT_INT_{x}"}),
            ("C_INT_" + x, "cap_1n", {"1": f"INT_{x}", "2": "GND"}),
            ("R_INTP_" + x, "res_1M_0402", {"1": "V3V3", "2": f"INT_{x}"}),
        ]
    return out


def _layout(project=None):
    import click_layout
    return click_layout.Layout(project)


def matrix(project=None):
    """キーのスイッチ・ダイオードと、幅の広いキーの空きランド。**行列は foundry.matrix（ファームと同じ出どころ）から。**"""
    lay = _layout(project)
    out = []
    for k in lay.keys:
        pins = {"1": f"COL{k.c}", "2": f"SW{k.i}_D"}
        out.append((f"SW{k.i}", "keyswitch", dict(pins)))
        out.append((f"D{k.i}", "diode", {"A": f"SW{k.i}_D", "K": f"ROW{k.r}"}))
        if lay.side_offset(k) is not None:
            out.append((f"SWA{k.i}", "keyswitch", dict(pins)))
            out.append((f"SWB{k.i}", "keyswitch", dict(pins)))
    return out


def netlist(project=None):
    return electronics() + matrix(project)


def mechanical_refs(project=None):
    """基板に載るが回路に入らないもの（ねじの穴）。**名前を列挙する**（接頭辞で除外しない）。"""
    return {ref for ref, _, _ in _layout(project).screws()}


def expected_pad_nets(project=None):
    """{参照名: {パッド番号: ネット名（NC は ""）}}。pinmap を通して引く（引けなければ落ちる）。"""
    from foundry import pinmap

    out = {}
    for ref, kind, pins in netlist(project):
        if set(pins) != set(pinmap.PINS[kind]):
            raise ValueError(f"{ref}（{kind}）の宣言が pinmap と違う: "
                             f"無い {sorted(set(pinmap.PINS[kind]) - set(pins))} / "
                             f"余分 {sorted(set(pins) - set(pinmap.PINS[kind]))}")
        pads = {}
        for pin, net in pins.items():
            num = pinmap.resolve(kind, pin)
            if num is None:
                continue
            if num in pads:
                raise ValueError(f"{ref} のパッド {num} に 2 つのピン")
            pads[num] = "" if net == NC else net
        out[ref] = pads
    return out


# 太く引くネット（pcb_extra.py がネットクラス POWER にする）
POWER_NETS = ("GND", "V3V3", "VBAT_IN", "VBAT_SW")
