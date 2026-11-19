"""ピン名 → パッド番号と、ピンの電気的種別。**ここが唯一の出どころ。**

なぜ要るか
----------
**2026-08-12 に、この対応表が無かったせいで発注寸前の基板が死んでいた。**

`circuit.py` はピンを名前で宣言する（`VCC` / `MR` / `SH_CP` / `A` / `K`）。
一方フットプリントのパッドは番号（`1`..`16`）。`gen_pcb._place_electronics` は

    pad = fp.FindPadByNumber(pin)   # "VCC" では見つからない → None
    if pad is not None:             # ← ここが黙って握り潰していた
        pad.SetNet(net(netname))

としていたので、**74LVC595 の 16 パッド全部と、ショットキー D_PWR の
2 パッドにネットが 1 つも付いていなかった。**列を駆動する回路と電源経路が
基板上に存在しないまま、DRC 0 件・未配線 0 件で緑になっていた
（ネットの無いパッドは「未配線」に数えられない）。

**この表を通さずにパッドを引かないこと。**引けなかったら落とす
（`resolve` が KeyError を投げる）。黙って飛ばす経路をもう作らない。

電気的種別は何のためか
----------------------
KiCad の ERC は種別を見て「電源入力がどこからも駆動されていない」
「出力どうしがぶつかっている」を検出する。**種別を書かないと ERC は
ただ通るだけの飾りになる。**

出どころ
--------
外の事実で裏を取ったものだけを書く。自分の生成物は根拠にしない。

  74LVC595   TI SN74LVC595A データシート SCASE93A（2025-10 改訂）
             「4 Pin Configuration and Functions」Table 4-1（PW/TSSOP-16）
  diode      KiCad 標準 Diode_SMD:D_SOD-123。2 端子ダイオードは
  schottky   パッド 1 = カソード、パッド 2 = アノード
"""

# --- 電気的種別（KiCad の名前をそのまま使う） ---
PASSIVE = "passive"
POWER_IN = "power_in"
POWER_OUT = "power_out"
INPUT = "input"
OUTPUT = "output"
TRISTATE = "tri_state"
BIDI = "bidirectional"


def _numbered(n, etype=PASSIVE):
    """パッド番号がそのままピン名の部品（コンデンサ・抵抗・コネクタなど）。"""
    return {str(i): (str(i), etype) for i in range(1, n + 1)}


# 種類 → {ピン名: (パッド番号, 電気的種別)}
PINS = {
    # SN74LVC595A PW（TSSOP-16）。SCASE93A Table 4-1。
    #
    #   1 QB   2 QC   3 QD   4 QE   5 QF   6 QG   7 QH   8 GND
    #   9 QH'  10 SRCLR  11 SRCLK  12 RCLK  13 OE  14 SER  15 QA  16 VCC
    #
    # circuit.py は NXP 系の名前（MR / SH_CP / ST_CP / DS / Q7S）を使う。
    # TI の名前との対応を右に書く。**名前が 2 系統あることが、そもそも
    # この取り違えの温床だった。**
    "74LVC595": {
        "Q0":    ("15", TRISTATE),   # QA
        "Q1":    ("1",  TRISTATE),   # QB
        "Q2":    ("2",  TRISTATE),   # QC
        "Q3":    ("3",  TRISTATE),   # QD
        "Q4":    ("4",  TRISTATE),   # QE
        "Q5":    ("5",  TRISTATE),   # QF
        "Q6":    ("6",  TRISTATE),   # QG
        "Q7":    ("7",  TRISTATE),   # QH
        "GND":   ("8",  POWER_IN),
        "Q7S":   ("9",  OUTPUT),     # QH'。**3 ステートではない**（数珠つなぎ用）
        "MR":    ("10", INPUT),      # SRCLR
        "SH_CP": ("11", INPUT),      # SRCLK
        "ST_CP": ("12", INPUT),      # RCLK
        "OE":    ("13", INPUT),
        "DS":    ("14", INPUT),      # SER
        "VCC":   ("16", POWER_IN),
    },

    # 2 端子ダイオード。KiCad の Diode_SMD:D_SOD-123 は
    # **パッド 1 がカソード**（シルクの帯が付く側）。
    "diode":    {"K": ("1", PASSIVE), "A": ("2", PASSIVE)},
    "schottky": {"K": ("1", PASSIVE), "A": ("2", PASSIVE)},

    # 番号がそのままピン名のもの
    "cap_100n":  _numbered(2),
    "res_1M":    _numbered(2),
    "keyswitch": _numbered(2),
    "ffc_12p":   _numbered(12),
    "cap_land":  _numbered(2),           # 部品を載せないコンデンサのランド（あとから手はんだで足す場所。cckb-click）
    "testpoint": _numbered(1),           # 試験用のランド（KiCad の TestPoint_Pad_*。部品は載らない）

    # ケースの中で配線し、基板側はランド 2 個で受ける部品。
    # **基板上では 2 つのフットプリントに分かれる**（circuit.board_refs）。
    # 回路の宣言としては 1 部品 2 端子。
    "wire_pads":      {"1": ("1", PASSIVE), "2": ("1", PASSIVE)},
    "battery_holder": {"+": ("1", POWER_OUT), "-": ("1", POWER_OUT)},

    # 上の 2 つを、**基板と同じ「ランド 1 個」の姿に割ったもの**。
    # 回路図はこちらを使う（gen_sch._expand）。
    #
    # **1 部品 2 ピンのまま回路図に出すと、両ピンが同じパッド番号 1 に
    # なり、ERC が duplicate_pins で落ちる**（実際に落ちた。BT1 の
    # ピン 1 が VBATT_RAW と GND の両方に繋がっている、と正しく指摘された）。
    # 基板では最初から 2 つのフットプリントなので、回路図もそう描くのが
    # 実物に忠実で、突き合わせも 1 対 1 になる。
    "wire_land":    {"1": ("1", PASSIVE)},
    "battery_land": {"1": ("1", POWER_OUT)},

    # CR1632 ホルダ MYOUNG BS-16-B4AK003（LCSC C964732）。図面 MY-CP-0085
    # （<https://wmsc.lcsc.com/wmsc/upload/file/pdf/v2/lcsc/2012181808_MYOUNG-BS-16-B4AK003_C964732.pdf>）
    # の PCB Layout Diagram は「＋」の印を片方のランドの脇に描く。LCSC（EasyEDA）の
    # フットプリント BAT-SMD_BS-16-B4AK005 は**その側のパッドを 1** にし、シルクの「＋」を
    # そこに置いている。lib/cckb.pretty/BAT_BS-16-B4AK003 も同じ（1 = ＋・2 = −）
    "coin_holder_bs16": {"+": ("1", POWER_OUT), "-": ("2", PASSIVE)},

    # スルーホールのスライドスイッチ SS-12D00G3（XIAMEN JINBEILI・秋月電子 115707）。図面
    # （<https://akizukidenshi.com/goodsaffix/AKIZUKI-SS-12D00G3.pdf> 5 ページ目）の足 3 本・2.5 間隔、
    # 回路図は真ん中が共通（1P2T・ノンショーティング）。**図面に端子の番号は無い**ので番号は
    # こちらで付けた: lib/cckb.pretty/SW_SS-12D00G3 のパッド 1 / 2 / 3 が足の並び順で、2 が真ん中（共通）
    "slide_ss12d00": {"1": ("1", PASSIVE), "2": ("2", PASSIVE), "3": ("3", PASSIVE)},

    # CR1632 の電池クリップ MYOUNG MY-1632-03-R（LCSC C20606805）。クリップそのものが ＋（図面 MY-CP-0247 の部品表
    # 「TERMINAL(+)」・ランド 2 つ）。−は電池が基板の裸の銅に直に当たる。lib/cckb-click.pretty/BAT_MY-1632-03-R: 1 = ＋・2 = −
    "coin_clip_my1632": {"+": ("1", POWER_OUT), "-": ("2", PASSIVE)},

    # 横向きのつまみのスライドスイッチ SHOU HAN MSK12C02（LCSC C431540）。図面（承認書 2024-12-14）の端子 1・2・3 と枠 4。
    # 2 が共通（1P2T）。枠は図面の回路図でアースに落ちている。lib/cckb-click.pretty/SW_MSK12C02（番号は LCSC の足跡と同じ）
    "slide_msk12c02": {"1": ("1", PASSIVE), "2": ("2", PASSIVE), "3": ("3", PASSIVE), "SHELL": ("4", PASSIVE)},

    # XIAO nRF52840。**フットプリントのパッドは名前が付いている**ので
    # 対応は恒等。3V3 を power_out にしてあるのは、USB を挿すと
    # XIAO 側のレギュレータがレールを駆動するため（実際にそうなる）。
    # BAT は**フットプリントにパッドが無い**。電池を BAT に繋がない設計
    # （test_the_battery_never_reaches_the_bat_pin が見張っている）なので、
    # 回路図には出すが基板には出ない。**pad を None にして区別する。**
    "xiao_nrf52840": {
        "GND": ("GND", POWER_IN),
        "3V3": ("3V3", POWER_OUT),
        "5V":  ("5V",  POWER_OUT),
        "BAT": (None,  PASSIVE),
        **{f"D{i}": (f"D{i}", BIDI) for i in range(11)},
    },

    # XIAO nRF52840 Plus（cckb-click の拡張キット）。D0〜D10 は無印と同じ。増えた半穴 D11〜D19 のうち、
    # lib/xiao.pretty/XIAO_nRF52840_Plus_SMD がランドを持つのは使う 6 本（D11〜D13・D17〜D19）だけ。
    # 使わない D14〜D16 はパッドが無い（BAT と同じく None）。位置は Seeed の足跡 MOUDLE23P-XIAO-HALF-HOLE（kits-study §5）
    "xiao_nrf52840_plus": {
        "GND": ("GND", POWER_IN),
        "3V3": ("3V3", POWER_OUT),
        "5V":  ("5V",  POWER_OUT),
        "BAT": (None,  PASSIVE),
        **{f"D{i}": (f"D{i}", BIDI) for i in (*range(14), 17, 18, 19)},
        **{f"D{i}": (None, BIDI) for i in (14, 15, 16)},
    },

    # TI TCA9546APWR（TSSOP-16）。SCPS205B「Pin Functions」:
    #   1 A0  2 A1  3 RESET  4 SD0  5 SC0  6 SD1  7 SC1  8 GND  9 SD2  10 SC2  11 SD3  12 SC3  13 A2  14 SCL  15 SDA  16 VCC
    "tca9546a": {
        "A0": ("1", INPUT), "A1": ("2", INPUT), "RESET": ("3", INPUT),
        "SD0": ("4", BIDI), "SC0": ("5", BIDI), "SD1": ("6", BIDI), "SC1": ("7", BIDI),
        "GND": ("8", POWER_IN),
        "SD2": ("9", BIDI), "SC2": ("10", BIDI), "SD3": ("11", BIDI), "SC3": ("12", BIDI),
        "A2": ("13", INPUT), "SCL": ("14", BIDI), "SDA": ("15", BIDI), "VCC": ("16", POWER_IN),
    },

    # TI TPD4E05U06DQAR（USON-10・KiCad の Package_SON:USON-10_2.5x1.0mm_P0.5mm）。SLVSAN6 系の Table 4-2:
    #   1 D1+  2 D1−  3 GND  4 D2+  5 D2−  6〜7・9〜10 NC（素通しの配線用・浮かせてよい）  8 GND
    "tvs_4ch_dqa": {
        "D1P": ("1", PASSIVE), "D1N": ("2", PASSIVE), "GND": ("3", PASSIVE), "D2P": ("4", PASSIVE),
        "D2N": ("5", PASSIVE), "NC6": ("6", PASSIVE), "NC7": ("7", PASSIVE), "GND2": ("8", PASSIVE),
        "NC9": ("9", PASSIVE), "NC10": ("10", PASSIVE),
    },

    # 拡張キットの口（柯睿 KZF04P03UFT1-R・lib/cckb-click.pretty/KZF04P03UFT1-R）。4 極の受け。
    # 番号は足跡が付けた並び（図面に番号は無い）: 1 = GND・2 = SDA・3 = SCL・4 = INT
    "kit_port": {"GND": ("1", PASSIVE), "SDA": ("2", BIDI), "SCL": ("3", BIDI), "INT": ("4", BIDI)},

    # 拡張キットの抵抗・コンデンサ（0402）
    "res_10k":    _numbered(2),
    "res_1k":     _numbered(2),
    "res_100":    _numbered(2),
    "res_1M_0402": _numbered(2),
    "cap_1n":     _numbered(2),
    "cap_100n_0402": _numbered(2),
}


def resolve(kind, pin):
    """ピン名 → パッド番号。**引けなければ落ちる。**

    基板に無いピン（XIAO の BAT）は None を返す。「表に無い」と
    「基板に出ない」は別物なので、KeyError と None で区別する。
    """
    try:
        return PINS[kind][pin][0]
    except KeyError:
        raise KeyError(
            f"{kind} のピン {pin!r} が pinmap.PINS に無い。"
            "circuit.py に足したなら pinmap.py にも足すこと。"
            "**黙って飛ばすと、そのピンはネットの無いパッドになる**"
            "（2026-08-12 に 74LVC595 と D_PWR で実際に起きた）") from None


def etype(kind, pin):
    """ピン名 → 電気的種別（ERC 用）。"""
    return PINS[kind][pin][1]
