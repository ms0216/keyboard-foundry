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

# ZMK。pins を書くまでシールドは #error で止まる（空の kscan で黙ってビルドさせない）
ZMK = {
    "shield": "hhkb_tented",
    "board": "xiao_ble//zmk",
    # "pins": {"left": {"rows": ["&xiao_d 1", ...], "cols": ["&shifter 0", ...]}},
}
