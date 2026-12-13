"""hhkb_tented の設計値。**寸法・部品・行列の決定はここに集める。**

HHKB 分割機（../2608042258_HHKB_devided）の**発注済みの左右の本体基板を一切変えずに**、
内側を持ち上げて立てた（テント）ケース・右手のトラックボール・左手のダイヤルとクリックを
足した派生機。基板は e7a35cd（2026-09-03）の pcb/hhkb_split_{left,right}.kicad_pcb で、
左は 2026-09-03・右は 2026-09-13 に発注し、到着して動いている。

**本体基板にかかわる値（余白・基板の内側・ネジ・行列）は HHKB の値そのもの。**ここで
変えると、手元の基板と合わなくなる。tests/test_hhkb_tented.py が HHKB の再現用の値
（tests/fixtures/hhkb_ref/spec.py）と、発注した基板から抜き出した事実
（tests/fixtures/hhkb_boards.json）の両方と突き合わせる。

値ごとに**なぜその値か**をコメントで残す。推定で置いた値には `[暫定]` を
代入の行に付け、docs/provisional-values.md に同じ数値で載せる（検査が突き合わせる）。
読まれなくなった値は消すか `[記録のみ]` と書く（検査が見る）。
"""

from foundry import parts as _parts

NAME = "HHKB-TENTED"         # [記録のみ] 本体基板は発注済み（シルクは HHKB の板のまま）。新しく起こす板の名札に使う
LAYOUT = "layout.json"       # KLE。回転・ISO キーは未対応（読むと止まる）
PIECES = ('left', 'right')             # 配列の島を左から。一体型なら ("main",)
SWITCH = "mx_hotswap"        # foundry/mech.py の SWITCHES のどれか（mx_hotswap / choc_v1 / choc_v2）

# キー領域からプレート外形までの余白（片側）。実機を再現するなら実機の外形から出す
PLATE_MARGIN_X = 3.125       # HHKB の interface.PLATE_MARGIN_X（#51 で両半分とも詰めた値）
PLATE_MARGIN_Y = 6.375       # HHKB の interface.PLATE_MARGIN_Y
CORNER_R = 3.0
# プレート外形から基板外形まで（片側）。ケースの壁の内側に収める
PCB_INSET_X = 3.0            # 発注した基板の外形（HHKB interface.PCB_INSET）
PCB_INSET_Y = 5.3            # 同（HHKB interface.PCB_INSET_Y）

# 取付ネジ（プレートと基板で共有・CAD 座標＝キー領域の中心が原点・Y 上向き・mm）。
# 置き場所の 5 条件（縁から 1.0 以上・キーとプレート開口・部品・コートヤード・配線）を
# **同時に**満たすこと（HHKB で別々に確かめて 3 往復した）
# 発注した基板に開いている M2 の穴（HHKB interface.pcb_mount_positions）。動かせない
MOUNTS = {
    "left": [(2.5, -9.0), (-65.0, 27.0), (64.0, -30.0), (-41.5, -38.0),
             (35.5, 28.0), (-21.5, 28.0)],
    "right": [(0.0, 28.0), (76.0, -29.0), (-82.4, 26.5), (81.0, 28.0),
              (-81.0, -38.0), (-6.0, -38.0), (38.0, 28.0), (-38.0, 28.0)],
}

# プレートの開口（キー以外）。(中心 x, 中心 y, 幅, 奥行)。基板の表に背の高い部品を立てる所
PLATE_OPENINGS = {p: [] for p in PIECES}

# 行列。"physical"（物理の x で列を決める）か "ordinal"（段の中で左から何番目か）。
# 個別に直すなら MATRIX_OVERRIDE = {部品: {キーマップ上の番号: (row, col)}}
# 発注した基板の行列（HHKB open-gaps #46・利用者の決定: 段の中の順番＝列番号。最下段だけ例外）
MATRIX_COLUMNS = "ordinal"
MATRIX_OVERRIDE = {"left": {26: (4, 3)}, "right": {32: (4, 3), 33: (4, 4)}}

# ZMK。**本体基板の行・列は HHKB のシールド（hhkb_split_{left,right}.overlay）と同じ。**
# 行の並び順が行番号（1 本目が行 0）。左右で FFC の向きが違うので並びも違う（HHKB #41）。
# 右の XIAO は Plus に替える（決定記録 2026-12-13-right-daughterboard）。D0〜D10 の役目は HHKB と同じ。
ZMK = {
    "shield": "hhkb_tented",
    "board": "xiao_ble//zmk",   # ZMK に Plus のボード定義が無い（Zephyr 本体に入ったのは v4.5 の後）。中身は同じ nRF52840
    "pins": {
        "left": {"rows": ["&xiao_d 3", "&xiao_d 1", "&xiao_d 2", "&xiao_d 6", "&xiao_d 5"],
                 "cols": [f"&shifter {i}" for i in range(6)]},
        "right": {"rows": ["&xiao_d 3", "&xiao_d 5", "&xiao_d 6", "&xiao_d 2", "&xiao_d 1"],
                  "cols": [f"&shifter {i}" for i in range(9)]},
    },
}

# 本体基板の行列で**キーの付いていないマス**に、手で配線して足すスイッチ（HHKB の EncPush と同じ方法:
# そのマスの列のキーのソケットのパッド → スイッチ → ダイオード → 行のピン）。
# 左の最下段は列 0/1/3 にキーがあり、2/4/5 が空いている。**3 マスで打ち止め**（左の 595 の空き出力
# Q6/Q7 は 0.65mm ピッチの足に線をはんだ付けしないと使えないので使わない）。
# 押す手と動かす手を分ける: 玉は右手、クリックは左手（玉を転がしながら押さない＝押した瞬間に
# カーソルがずれない・ドラッグが楽。MacKenzie 1991: トラックボールはドラッグが特に苦手）。
EXTRA_KEYS = {
    "left": {(4, 2): "左クリック", (4, 4): "右クリック", (4, 5): "中クリック（ダイヤルの押し込み）"},
}

# 左のダイヤル: HHKB で買った秋月 105770（スイッチ付ロータリーエンコーダ・24 クリック / 24 パルス）。
# A 相 = D4・B 相 = D9（HHKB の SPARE / SPARE2。左の子基板は HHKB のまま）。外付けプルアップ 100kΩ ×2
# （止まっているとき B 相が閉じたままになりうる。内蔵 13kΩ だと約 0.19mA 流れ続ける・HHKB の記録）。
ENCODER = {"a": "&xiao_d 4", "b": "&xiao_d 9", "steps": 96, "triggers_per_rotation": 24}

# 右のトラックボール: PMW3610（siderakb rev2.1 の基板・3.3V の論理で使う・ジャンパ JP1）。
# **専用の SPI**（キーの読み取りの 595 と線を共有しない）。XIAO Plus の増えた端子だけで足りる。
# センサーの送受信は 1 本の線（SDIO）。**送信の線は 1kΩ を通して、受信の線は直接**つなぐ
# （Zephyr のドライバは読み出しの間も送信の線を動かすので、2 本を 1 つのピンにまとめる配線は
# nRF52840 の資料で裏付けが無い。抵抗を挟めば、ぶつかっても電流は 3.3mA で済み、受信は正しい）。
# 子基板の R_SDIO の横に短絡用のはんだジャンパを置く（1 本にまとめる方式も実機で試せる）。
# 暫定の値は辞書の外に出す（tests/test_meta の [暫定] の走査は代入の行しか見ない）
TB_SPI_HZ = 1000000          # [暫定] データシートの上限は 2MHz。抵抗 1kΩ と SDIO の負荷（上限 100pF）の時定数 0.1µs に余裕を見た
TB_CPI = 800                 # [暫定] 200〜3200。玉の大きさと好みで決める（ファームの設定だけで変えられる）
TRACKBALL = {
    "sensor": "PMW3610DM-SUDU",
    # **アンテナ（USB と反対の端から 7mm）の真上の D16・D17 は使わない。**速い 3 本（SCK・MOSI・MISO）は
    # アンテナから遠い P0 のピンに置く（nRF52840 の P1 の一部に「低い周波数だけ」の制約があるかを
    # データシートで確かめきれていないので、確かめなくて済む側に倒した）。遅い 3 本は P1 に。
    # D4 は HHKB では FFC の 7 番（SPARE）だったが、右の新しい子基板では FFC へ出さない（線の先の
    # 本体基板は露出ビアで終わるだけ）。
    "sck": "&gpio0 15",      # D11（P0.15）
    "mosi": "&gpio0 19",     # D12（P0.19）→ R_SDIO 1kΩ → SDIO
    "miso": "&gpio0 4",      # D4 （P0.04）── SDIO
    "ncs": "&gpio1 1",       # D13（P1.01）
    "motion": "&gpio1 7",    # D19（P1.07）動いたら Low（ドライバに必須）
    "nreset": "&gpio1 5",    # D18（P1.05）固まったときにやり直せるように
    "spi_hz": TB_SPI_HZ,
    "cpi": TB_CPI,
    "r_sdio_ohm": 1000,
}

# --- 右の新しい子基板（projects/hhkb_tented/tools/gen_db_right.py が作る pcb/db_right.kicad_pcb）---
# 参照名 → 部品の種類（foundry/fab_fields.py が発注の道具に LCSC の番号を焼き込む）。fullmatch
FAB_KINDS = {"U_MCU": "xiao_nrf52840_plus", "J_MAIN": "ffc_12p", "J_TB": "jst_sh_7p",
             "R_SDIO": "res_1k", "JP_SDIO": "solder_jumper", "D_PWR": "schottky",
             r"R_(HI|LO)": "res_1M", r"BT1_-|SW_PWR_1": "wire_pads"}
# JLC に実装させない物: 利用者が面実装する XIAO Plus・はんだで閉じるジャンパ（部品ではない）・線を付けるパッド
NOT_ASSEMBLED = {"xiao_nrf52840_plus", "solder_jumper", "wire_pads"}
PARTS = {
    **_parts.PARTS,
    # 1kΩ 0805 1%。Basic（段取り費 $0）・在庫 3,400 万（2026-12-13 tools/kb の API）
    "res_1k": {"lcsc": "C17513", "desc": "1kOhm 0805 1% (0805W8F1001T5E)"},
    # JST SH 7 ピン横向き。Extended・在庫 20,863・$0.32（2026-12-13）。もう 1 つの番号 C20089329 と
    # C5306076 は在庫 0。センサー基板（siderakb rev2.1）の J1 と同じ並びで、片側だけ SH のケーブルで繋ぐ
    "jst_sh_7p": {"lcsc": "C160406", "desc": "JST SM07B-SRSS-TB(LF)(SN) 1.0mm 7P 横"},
    "xiao_nrf52840_plus": {"lcsc": "", "desc": "Seeed XIAO nRF52840 Plus（利用者が面実装・BOM に出さない）"},
    "solder_jumper": {"lcsc": "", "desc": "はんだジャンパ（部品ではない）"},
}
