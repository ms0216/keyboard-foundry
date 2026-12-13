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

# 右のトラックボール: PMW3610（自前のセンサー基板 pcb/tb_sensor・VDDIO は銅で VIN＝子基板の 3V3 に直結）。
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

# --- ケース（projects/hhkb_tented/tools/gen_case.py）-------------------------------------------
# 座標: x 右・y 奥・z はプレートの法線で上。原点はプレート上面のキー領域の中心（layout.centered と同じ）。
# 決定記録: docs/decisions/2026-12-14-case-architecture.md（前後 0°・テントは差し替えの台・電池と子基板は奥のコブ）
#
# 高さの積み上げは HHKB の実測（../2608042258_HHKB_devided/tools/envelopes.py）から導く。数字を写して持たない
# ものは導く: ソケットの下端 = −(プレート 1.5 + プレート下面→基板上面 3.5 + 基板 1.6 + ソケットの出 3.2)
PLATE_TO_PCB_TOP = 5.0       # プレート上面 → 基板上面（MX の規格。プレート 1.5 ＋ 3.5）
PCB_T = 1.6                  # 本体基板の厚み（発注した板）
SOCKET_DROP = 3.2            # [暫定] Kailh のソケットが基板の下へ出る量（HHKB envelopes の値。まだ測っていない）
FLOOR_CLEAR = 1.0            # ソケットの下端と床の上面の間（FFC がここを通る。0.1mm）
FLOOR_T = 2.0                # 床の厚み（0.4 ノズル 10 層）
CASE_WALL = 2.4              # 外壁（HHKB と同じ。0.4 ノズル 6 周）
CASE_GAP = 0.2               # プレートの縁と壁の内面の隙（HHKB の CLEARANCE）
LEDGE_W = 2.2                # プレートの縁を受ける棚の幅。基板の縁（プレートの縁から 3.0）まで 0.8 空く
CASE_SCREW_Y = 51.6          # プレートを体へ留める M2 の y（±）。キー領域の縁 47.6 と基板の縁 48.7 の外で、
                             # ボス φ5.2 の内端が 49.0（基板の縁まで 0.3）
CASE_SCREW_X = {"left": (-55.0, 0.0, 55.0), "right": (-70.0, 0.0, 70.0)}            # 手前の縁
# 奥の縁は FFC（本体基板の口から奥の子基板へ・幅 6.5）を避ける。手前と同じ x だと左 55・右 −70 のボスが FFC に
# かかった（FFC の仮部品を入れた干渉の検査で見つけた。2026-12-14）
CASE_SCREW_X_BACK = {"left": (-55.0, 0.0, 45.0), "right": (-85.0, 0.0, 70.0)}
M2_INSERT_D = 3.2            # 熱圧入インサートの下穴（HHKB で刷って決めた値）
M2_CLEAR_D = 2.4             # M2 のバカ穴
CASE_BOSS_D = 5.2            # プレートを受けるボス（上の CASE_SCREW_Y の注記）
PCB_POST_D = 4.0             # プレート裏の柱（基板を下からネジで締める。HHKB の PCB_POST_D）
PCB_POST_PILOT_D = 1.6       # 柱の下穴（M2 のタッピング。HHKB の PCB_POST_PILOT_D）
# 奥のコブ（電池と子基板）。子基板は USB を奥へ向けて縦（長さ 32）に置く
SPINE_D = 35.0               # コブの内側の奥行: 子基板 32 ＋ USB の出 2.0 ＋ 手前 1.0
SPINE_TOP_IN = 12.0          # コブの天井の内面の高さ。左の XIAO（HHKB と同じくソケットで浮かせる: 板の上 8.5＋ヘッダ 2.0
                             # ＋XIAO と USB 4.5）の頂が +10.6（render_case の仮部品 xiao）。10.5 だと当たり、USB の穴の上に 0.1 の皮が残った
BATT_BOX = (109.0, 16.6, 16.8)   # 単3×2 の箱 BH-325-1A150（L は利用者の実測。W・H はデータシート）
BATT_WIRE_ROOM = 2.0         # 箱の端と壁の間（リード線。HHKB で利用者が実測 1.5 → 2.0）
DB_SIZE = {"left": (21.0, 32.0), "right": (32.4, 32.0)}   # 子基板（左は HHKB のまま・右は新しい板）
# 子基板の内側の縁から XIAO の中心（＝ FFC の口 J_MAIN の中心）まで。右の板は内側（板の左端 x 135）から 15.0
DB_XIAO_FROM_INNER = {"left": 10.5, "right": 15.0}
# 子基板の左上の角（KiCad・USB の端）。ケースでは USB を奥（+y）へ向け、裏返さずに置く
DB_CORNER_KICAD = {"left": (139.5, 84.0), "right": (135.0, 84.0)}
# 左の子基板（HHKB のまま）の M2 の穴（KiCad）。HHKB の発注した板から読んだ（tests/fixtures/hhkb_daughterboard.json と
# 検査が突き合わせる）。右の板の穴は gen_case が pcb/db_right.kicad_pcb から読む
DB_HOLES_LEFT_KICAD = ((142.0, 113.5), (158.0, 113.5))
DB_BOSS_H = 3.5              # 子基板の下の部品の逃げ（右の JST SH の口が高さ 2.95・FFC の口 2.0）
DB_FROM_INNER_WALL = 0.8     # HHKB の値（内側の角丸に当たらない）
ANTENNA_TO_BATTERY_MIN = 10.0   # XIAO のアンテナと電池の箱の間（HHKB で決めた要件）
# テント（差し替えの台）。角度は利用者が試して決める（判断材料: build/hhkb_tented/tent_tradeoff.png）
TENT_DEG = 28.0              # [暫定] 既定。前腕のねじれ 45°（手首の管の圧が最小）に届くのが約 24°。自分で選んだ角度の平均は左 27.8・右 32.8
TENT_SET = (22.0, 28.0, 35.0)   # 刷る台の組（Marklin 1999 の自分で選んだ範囲 19〜42° の中）。右のカップの下端と机の隙は
                                # 22° で 7.0・20° で 2.8・15° で −7.6（めり込む）。test_the_hanging_cup_clears_the_desk（3 以上）
TENT_EDGE_H = 4.0            # 外側の縁の下に残す台の厚み
TENT_LIP = (3.0, 5.0)        # 外側の縁を受けるつば（厚み・高さ）。傾けると体は外へ滑ろうとする。その力を受ける
TENT_WALL = 3.0              # 台の壁
MAGNET = (6.0, 2.0)          # [暫定] 体と台を合わせる磁石（径・厚み）。買う品で確かめる
# 手のひらの台（机に置くだけの別の部品・角度ごと）。28° でホーム段が机から 51〜60mm 上がり、手のひらを机に置くと
# 手首が反る。上面は、体の外側の縁に x を合わせたときにプレートの面の延長＋PALM_RISE に来る。手前後は利用者が滑らせて決める
PALM_RISE = 0.0              # [暫定] プレートの面からの上げ下げ（mm）。キートップはプレート +10 前後。使って決める
PALM_D = 100.0               # 奥行。奥の内側の角を玉の受け・親指の島のぶん欠くので、欠いたあとも内側に 30 以上残る長さ
PALM_PAST_HAND = 30.0        # [暫定] 外側の縁から手の中心（ホーム段の中心）を越えて内側へ伸ばす長さ。親指の付け根は内側で動かす
# 左手の親指の島（クリック 2 個とダイヤル）。体の手前・内側へ張り出す
THUMB_POD = {"left": dict(rect=(14.0, -80.0, 76.0, -54.0),
                          keys={"dial": (26.0, -67.0), "left_click": (46.0, -67.0), "right_click": (65.0, -67.0)})}
EC11_HOLE_D = 7.2            # [暫定] EC11 のねじ M7 の通し穴（秋月 105770 の図面で確かめる）
POD_TOP_T = 1.5              # 島の天板（MX の爪が掛かる厚み。プレートと同じ）

# --- トラックボールのセンサー基板（projects/hhkb_tented/tools/gen_tb_sensor.py が作る pcb/tb_sensor.kicad_pcb）---
# siderakb pmw3610-pcb v2.1（CERN-OHL-P-2.0）から起こした自前の板。何を変えたかとその理由は docs/trackball.md §8。
# 参照名は siderakb と同じ（U1・U2・C1〜C9・R1・J1・TP1〜3）。部品の値と LCSC の番号は siderakb の .kicad_pcb の
# 「MFR. Part #」「JLCPCB Part #」の写し。区分・在庫・単価は 2026-12-14 に foundry.jlcpcb_lookup で取り直した
TB_SENSOR_FAB_KINDS = {"U1": "pmw3610", "U2": "ldo_tlv74318", "C1": "cap_3u3_0805", r"C[234]": "cap_100n_0603",
                       r"C[57]": "cap_10n_0603", "C6": "cap_10u_0805", r"C[89]": "cap_1u_0603",
                       "R1": "res_10k_0603", "J1": "jst_sh_7p", r"TP\d": "wire_pads"}
TB_SENSOR_PARTS = {
    # センサーは足の通る DIP-16。JLC の在庫 0（Extended・$0.99）なので実装させず、手ではんだ付けする（BOM に出さない）
    "pmw3610": {"lcsc": "C42442560", "desc": "PixArt PMW3610DM-SUDU（手ではんだ付け・レンズ LM18-LSI は別に買う）"},
    # 1.8V の LDO。Extended・在庫 1,514・$0.061。TI SBVS310C: 入力 1.4〜5.5V・1.8V 品の落差は 300mA で最大 270mV（85°C）
    "ldo_tlv74318": {"lcsc": "C485152", "desc": "TI TLV74318PDBVR 1.8V 300mA LDO SOT-23-5"},
    "cap_3u3_0805": {"lcsc": "C7393948", "desc": "3.3uF X7R 0805 (TCC0805X7R335K250FT)"},   # Extended・在庫 76,583
    "cap_100n_0603": {"lcsc": "C14663", "desc": "100nF X7R 0603 (CC0603KRX7R9BB104)"},     # Basic・在庫 3,734 万
    "cap_10n_0603": {"lcsc": "C57112", "desc": "10nF X7R 0603 (0603B103K500NT)"},          # Basic・在庫 430 万
    "cap_10u_0805": {"lcsc": "C15850", "desc": "10uF X5R 0805 (CL21A106KAYNNNE)"},          # Basic・在庫 936 万
    "cap_1u_0603": {"lcsc": "C15849", "desc": "1uF X5R 0603 (CL10A105KB8NNNC)"},            # Basic・在庫 1,501 万
    "res_10k_0603": {"lcsc": "C25804", "desc": "10kOhm 0603 1% (0603WAF1002T5E)"},              # Basic・在庫 4,562 万
}
TB_SENSOR_NOT_ASSEMBLED = {"pmw3610"}

# --- 右の新しい子基板（projects/hhkb_tented/tools/gen_db_right.py が作る pcb/db_right.kicad_pcb）---
# 参照名 → 部品の種類（foundry/fab_fields.py が発注の道具に LCSC の番号を焼き込む）。fullmatch
FAB_KINDS = {"U_MCU": "xiao_nrf52840_plus", "J_MAIN": "ffc_12p", "J_TB": "jst_sh_7p",
             "R_SDIO": "res_1k", "JP_SDIO": "solder_jumper", "D_PWR": "schottky",
             r"R_(HI|LO)": "res_1M", r"BT1_-|SW_PWR_1": "wire_pads", **TB_SENSOR_FAB_KINDS}
# JLC に実装させない物: 利用者が面実装する XIAO Plus・はんだで閉じるジャンパ（部品ではない）・線を付けるパッド
NOT_ASSEMBLED = {"xiao_nrf52840_plus", "solder_jumper", "wire_pads", *TB_SENSOR_NOT_ASSEMBLED}
PARTS = {
    **_parts.PARTS,
    **TB_SENSOR_PARTS,
    # 1kΩ 0805 1%。Basic（段取り費 $0）・在庫 3,400 万（2026-12-13 tools/kb の API）
    "res_1k": {"lcsc": "C17513", "desc": "1kOhm 0805 1% (0805W8F1001T5E)"},
    # JST SH 7 ピン横向き。Extended・在庫 20,863・$0.32（2026-12-13）。もう 1 つの番号 C20089329 と
    # C5306076 は在庫 0。センサー基板（pcb/tb_sensor）の J1 と同じ品・同じ並びで、1 番どうしの SH のケーブル 1 本で繋ぐ
    "jst_sh_7p": {"lcsc": "C160406", "desc": "JST SM07B-SRSS-TB(LF)(SN) 1.0mm 7P 横"},
    "xiao_nrf52840_plus": {"lcsc": "", "desc": "Seeed XIAO nRF52840 Plus（利用者が面実装・BOM に出さない）"},
    "solder_jumper": {"lcsc": "", "desc": "はんだジャンパ（部品ではない）"},
}

# --- トラックボールの受け（gen_trackball.py）---
# 方式の比較・買う物・組み立て・調整は docs/trackball.md。座標は「体の座標」（上の節と同じ）。
# カップの中の寸法は**球の中心が原点・露出の向き（軸）が +z** の「カップの座標」で書く（刷る向きもこれ）。
TB_BALL_CENTER = (-55.0, -84.0, -11.8)   # 球の中心（体の座標）。z はカップの縁（耳の上面＝中心 −1.0）が体の底 −12.8 に揃う値:
                                         # 体の底が 1 枚の平面になり、ベッドに伏せて刷れる（−13.5 だと耳の座面が 1.7 下に出た）。
                                         # 頂上はプレート上面 +15.7（Omnis は 15 出す）。x・y は手で試して決める（利用者の判断）
TB_BALL_D = 55.0             # Perixx PERIPRO-304 の公称（説明書 2.17 インチ / 55mm・Kensington Expert Mouse と同じ規格）
TB_BALL_D_TOL = 0.5          # [暫定] 直径の公差は Perixx も Kensington も公表していない。±0.5 を見込み、シムで吸収できることを検査する
TB_TILT_DEG = 0.0            # 軸を内側（−x）へ倒す角。0 = プレートの法線
TB_SUPPORT_D = 3.0           # 支持球（窒化ケイ素 Si3N4・ベアリング用の精密球）の直径
TB_SUPPORT_HOLE_D = 3.0      # [暫定] 支持球の圧入穴。FDM の穴は細る。刷って 2.9 / 3.0 / 3.1 を比べる（緩ければ瞬間接着剤）
TB_SUPPORT_POLAR_DEG = 45.0  # 支持点の向き（真下から測る角）。赤道（90）より下で、抜く向きに何も無い
TB_SUPPORT_AZ_DEG = (0.0, 120.0, 240.0)   # 支持点の方位（カップの座標の +x から反時計回り）。1 点を +x（右の体の外側＝傾けたときの
                                          # 下り側）に向ける。(90, 210, 330) だと 28° で 1 点の受け持ちが 2.6%・35° で負（玉が
                                          # カップの内面に寄りかかる）だった。いまは 22〜35° で最小 10〜20%（test の受け持ちの検査）
TB_CUP_GAP = 1.0             # 球とカップの内面の隙 = 支持球が内面から出る量（支持球の中心は内面より 0.5 奥＝半分以上が穴の中）
TB_CUP_WALL = 2.4            # カップの壁（0.4 ノズル 6 周）
TB_CUP_RIM = -1.0            # カップの縁の高さ（球の中心から軸に沿って）。赤道より下なので球は上へ抜ける
TB_LENS_GAP = 2.4            # レンズ基準面から球の面まで（PMW3610 データシート Table 2 の Z の典型値。下限 2.2・上限 2.6）
TB_LENS_H = 3.4              # [暫定] センサー基板の球側の面からレンズ基準面まで。データシートに無い。Omnis（e-sp9）の値。シムで逃がす
TB_SHIM_NOM = 1.0            # 基板とカップの底の間のシムの既定の厚み。0〜TB_SHIM_MAX で動かせる（既定から −1.0 / +1.0）
TB_SHIM_MAX = 2.0            # シムを積める上限（M2×6 がインサートに 1.5 以上かかる範囲。検査が見る）
TB_SHIM_OD = 5.0             # [暫定] M2 用のシム（薄い座金）の外径。買う品の図面で確かめる
TB_SENSOR_YAW_DEG = -90.0    # センサー基板の向き。J1（JST SH の口）を奥（+y・子基板の側）へ向ける
TB_SENSOR_PCB = "pcb/tb_sensor.kicad_pcb"   # 外形・穴・パッド・光学中心はこの板（gen_tb_sensor.py が作る）から読む
TB_LENS_FLANGE = (8.25, 12.90)   # [暫定] LM18-LSI のつばの外形。Omnis の README の値。向きが分からないので窓は縦横どちらでも入る形にする
TB_UNDER_ROOM = 6.0          # [暫定] 基板の下（センサー本体・J1 に差したプラグ）の逃げ。J1 は高さ 2.95。センサー本体は測る
TB_POCKET_MARGIN = 0.4       # 基板の球側に出るもの（センサーの足のはんだ）を逃がす窪みの余白（パッドの銅から片側）。
                             # 0.8 だと U1 の 16 番の窪みとインサートの下穴の間が 0.7 になった（1.2 以上を検査が見る）
TB_LENS_MARGIN = 0.5         # レンズのつば・基板の切り欠きを逃がす窓の余白（片側）
TB_MIN_WALL = 1.2            # インサートの下穴とほかの穴・窪みの間の肉の下限（0.4 ノズル 3 周。φ5.6 のボスの 0.46 は割れた）
TB_POCKET_DEPTH = 1.5        # その窪みの深さ（シム 0 でも 1.5 空く）
TB_INSERT_L = 3.0            # [暫定] M2 熱圧入インサートの長さ（カップの底と体の両方。買う品で確かめる）
TB_INSERT_EXTRA = 1.5        # 下穴をインサートより深くする量（knowledge/case-and-print: 1.0〜1.5）
TB_SCREW_L = 6.0             # センサー基板とフランジの M2 ネジの長さ（両方 M2×6）
TB_SCREW_HEAD = (3.8, 2.0)   # M2 の頭（径・高さ。ISO 7380 / JIS 六角穴付き）
TB_WASHER = (4.5, 0.3)       # [暫定] M2 の平座金（外径・厚み。JIS 小形丸）。穴が φ2.2 になり頭 3.8 だけでも座は足りるが、締めて表 F のレジストを削らないよう残す
TB_MIN_ENGAGE = 1.5          # ネジがインサートにかかる長さの下限（ピッチ 0.4 の約 4 山）
TB_FLANGE_T = 3.0            # フランジ（耳）の厚み
TB_FLANGE_AZ_DEG = (30.0, 150.0, 270.0)   # 耳の方位（支持点と同じ数え方。1 つを手前 −y に）
TB_EAR_W = 7.0               # 耳の幅
TB_EAR_REACH = 3.2           # 耳の穴の中心がカップの外面から出る量（ざぐり φ4.6 が外面に掛からない）
TB_CBORE_D = 4.6             # 耳の下のざぐり（ネジの頭 3.8 ＋ 0.8）
TB_BODY_GAP = 0.3            # 体の切り欠きとカップの隙（片側）
TB_BALL_OPENING_GAP = 1.0    # 体の開口と球の隙（片側）。ほこりが落ちる・指が挟まらない
