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
# XIAO は左右とも Plus に替える（決定記録 2026-12-14-daughterboard）。D0〜D10 の役目は HHKB と同じ。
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

# 子基板の 7 ピンの口（JST SH・SM07B-SRSS-TB）。**左右で同じ子基板**を使い、口の 3〜7 番がどの XIAO の端子かも
# 同じ（決定記録 docs/decisions/2026-12-14-daughterboard.md）。1 = 電源のレール（電池 2 本をショットキー経由・
# 1.8〜3.2V）・2 = GND。3 番には D4 が直結し、D12 も 1kΩ（R_SDIO）を通してつながる（右のセンサーの送信用。
# 左では D12 を使わない＝入力のまま。1kΩ の先で浮いているだけ）。
# 番号 → XIAO の端子（Zephyr の gpio の書き方。D 番号との対応は右の overlay の冒頭）
ACC_PORT = {3: "&gpio0 4",   # D4（P0.04）
            4: "&gpio0 15",  # D11（P0.15）
            5: "&gpio1 1",   # D13（P1.01）
            6: "&gpio1 7",   # D19（P1.07）
            7: "&gpio1 5"}   # D18（P1.05）

# 左の親指の島の基板（tools/gen_pod.py）。口の番号の役目。クリック 3 つは**XIAO の端子に直結**（行列にも
# ダイオードにも通さない）。押すと GND に落ち、XIAO の内蔵のプルアップで引く（押していない間は電流 0）。
# 以前は本体基板の行列の空きマス (4,2)(4,4)(4,5) へ手で配線していた（はんだ 9 本・宙に浮いた部品 5 個・
# ソケットのはんだを温め直す。2026-12-14 の監査で致命として取り下げた）。
# 押す手と動かす手を分ける: 玉は右手、クリックは左手（玉を転がしながら押さない＝押した瞬間に
# カーソルがずれない・ドラッグが楽。MacKenzie 1991: トラックボールはドラッグが特に苦手）。
POD_PINS = {3: "ENC_A", 4: "ENC_B", 5: "ENC_PUSH", 6: "CLICK_L", 7: "CLICK_R"}
# キーマップの 62〜64 個目の順（transform の最後の 3 つ・row 5 の col 0..2）
POD_KEYS = (("左クリック", "CLICK_L"), ("右クリック", "CLICK_R"), ("中クリック（ダイヤルの押し込み）", "ENC_PUSH"))

# 左のダイヤル。読み方は**止まっている間に電流を流さない方式**（firmware/drivers/encoder_gated.c・
# HHKB の実機で動いた B 案）: A 相はクリックで止まった位置で必ず開いている相で、内蔵のプルアップで引く。
# B 相は読む瞬間だけドライバが引く（**B 相に外付けのプルアップを付けない**——付けると、B が閉じた位置で
# 止まったとき約 29µA 流れ続ける）。steps は 1 回転のクリックの数（秋月 105770 = EC12PL・24 クリック / 24 パルス）。
ENCODER = {"a": ACC_PORT[3], "b": ACC_PORT[4], "steps": 24, "triggers_per_rotation": 24}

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
    "sck": ACC_PORT[4],      # D11（P0.15）・口の 4 番
    "mosi": "&gpio0 19",     # D12（P0.19）→ R_SDIO 1kΩ → SDIO
    "miso": ACC_PORT[3],     # D4 （P0.04）── SDIO・口の 3 番
    "ncs": ACC_PORT[5],      # D13（P1.01）・口の 5 番
    "motion": ACC_PORT[6],   # D19（P1.07）・口の 6 番。動いたら Low（ドライバに必須）
    "nreset": ACC_PORT[7],   # D18（P1.05）・口の 7 番。固まったときにやり直せるように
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
CASE_SCREW_X = {"left": (-55.0, 0.0, 55.0), "right": (-45.0, 0.0, 70.0)}            # 手前の縁
# 右の手前の −45 は、センサーの線が手前の帯を x −55（カップの線の溝）から内側の壁ぎわの溝まで通るのを避ける
# （−70 だとボス φ5.2 が帯の幅 3.35 を塞いだ。2026-12-14。test_the_sensor_cable_has_a_clear_route）。カップの線の溝（−60〜−50）にも当たらない
# 奥の縁は FFC（本体基板の口から奥の子基板へ・幅 6.5）を避ける。手前と同じ x だと左 55・右 −70 のボスが FFC に
# かかった（FFC の仮部品を入れた干渉の検査で見つけた。2026-12-14）
# 2026-12-14: 共通の子基板の J_ACC（付属品の口）のプラグと線も避ける（左 45・右 −85 のボスがプラグに当たった。
# test_the_accessory_plug_has_room）。左は 40（プラグの左端 46.3 からボスの縁まで 3.7）、右は FFC の右へ −65（FFC から 2.9）
CASE_SCREW_X_BACK = {"left": (-55.0, 0.0, 40.0), "right": (-65.0, 0.0, 70.0)}
M2_INSERT_D = 3.2            # 熱圧入インサートの下穴（HHKB で刷って決めた値）
M2_CLEAR_D = 2.4             # M2 のバカ穴
CASE_BOSS_D = 5.2            # プレートを受けるボス（上の CASE_SCREW_Y の注記）
PCB_POST_D = 4.0             # プレート裏の柱（基板を下からネジで締める。HHKB の PCB_POST_D）
PCB_POST_PILOT_D = 1.6       # 柱の下穴（M2 のタッピング。HHKB の PCB_POST_PILOT_D）
# 奥のコブ（電池と子基板）。子基板（左右共通・pcb/db.kicad_pcb）は USB を奥へ向けて縦に置く。**子基板の外形・
# FFC の口・XIAO・穴・アンテナの禁止域は板のファイルから読む**（gen_case.db_board。ここに写さない）
DB_USB_OUT = 2.0             # XIAO の USB の口が子基板の奥の縁から出る量（コブの奥の壁の内面まで）
SPINE_FRONT_ROOM = 1.0       # 子基板の手前の縁とコブの手前の壁の間。コブの奥行 = 子基板の長さ＋DB_USB_OUT＋これ
SPINE_TOP_IN = 8.5           # コブの天井の内面の高さ。いちばん背が高いのは電池の箱（コブの床 −9.5 ＋ 16.8 = +7.3）。
                             # 箱の公差と蓋の撓みに 1.2。XIAO は左右とも面実装になり頂は +0.1（子基板の上面 −4.4 ＋ 板 1.2 ＋ USB 3.3）。
                             # 以前の 12.0 は左の XIAO をソケットで浮かせていた（頂 +10.6）ため
ACC_PLUG_OUT = 1.5           # [暫定] 子基板の J_ACC（JST SH）に挿したプラグが口から出る長さ。現物で測る
ACC_CABLE_BEND = 4.5         # [暫定] プラグの先で線（7 本）を床へ曲げるのに要る長さ。線を付けて測る
BATT_BOX = (109.0, 16.6, 16.8)   # 単3×2 の箱 BH-325-1A150（L は利用者の実測。W・H はデータシート）
BATT_WIRE_ROOM = 2.0         # 箱の端と壁の間（リード線。HHKB で利用者が実測 1.5 → 2.0）
# 本体基板の J_DB（子基板への FFC の口）の KiCad の座標。HHKB の発注した板（e7a35cd）から読んだ値で、
# tests/fixtures/hhkb_jdb.json と検査が突き合わせる。子基板はこの x に J_MAIN をそろえて置く（gen_case.spine_layout）
MAIN_JDB_KICAD = {"left": (209.88125, 83.525), "right": (74.849999, 88.46)}
FFC_SLACK = 2.0              # FFC（80mm）の口どうしの x のずれの上限。撓んで届く（HHKB の左が 1.2 ずれて組めている）
DB_BOSS_H = 3.5              # 子基板の下の部品の逃げ（JST SH の口が高さ 2.95・FFC の口 2.0）
DB_FROM_INNER_WALL = 0.8     # 子基板と内側の壁の間の下限（HHKB の値。刷った壁の太りと角に当たらない）
ANTENNA_TO_BATTERY_MIN = 10.0   # XIAO のアンテナ（禁止域の縁＝チップ＋2.0）と電池の箱の間（HHKB で決めた要件）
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
# 左手の親指の島（クリック 2 個とダイヤル）。体の手前・内側へ張り出す。キーの位置は動かさない。
# 外形は島の基板（下の節）の取付穴の柱が入るように前へ 6mm（−80 → −86）、右クリックのソケットが基板に載るように
# 内側へ 1mm（76 → 77）広げた（2026-12-14・決定記録 2026-12-14-thumb-pod）
THUMB_POD = {"left": dict(rect=(14.0, -86.0, 77.0, -54.0),
                          keys={"dial": (26.0, -67.0), "left_click": (46.0, -67.0), "right_click": (65.0, -67.0)})}
POD_TOP_T = 1.5              # 島の天板（MX の爪が掛かる厚み。プレートと同じ）。**プレートと 1 枚で刷る**（下の節）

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

# --- 左右共通の子基板（projects/hhkb_tented/tools/gen_db.py が作る pcb/db.kicad_pcb・2 枚組む）---
# 参照名 → 部品の種類（foundry/fab_fields.py が発注の道具に LCSC の番号を焼き込む）。fullmatch
FAB_KINDS = {"U_MCU": "xiao_nrf52840_plus", "J_MAIN": "ffc_12p", "J_ACC": "jst_sh_7p",
             "R_SDIO": "res_1k", "JP_SDIO": "solder_jumper", "D_PWR": "schottky",
             r"R_(HI|LO)": "res_1M", r"BT1_-|SW_PWR_1": "wire_pads",
             # 親指の島の基板（gen_pod.py）
             r"SW_CLICK_[LR]": "keyswitch", "ENC1": "encoder_ec12pl", "J_POD": "jst_sh_7p",
             "R_ENC_A": "res_100k", "R_ENC_B": "res_100k_dnp", **TB_SENSOR_FAB_KINDS}
# JLC に実装させない物: XIAO Plus（表。ほかの部品は全部裏で、JLC の Economic は片面だけ。表も組ませるなら
# Standard の両面＝段取り費とステンシルが倍。利用者の判断: open-gaps #25）・はんだで閉じるジャンパ・線を付けるパッド
# 島の基板: エンコーダは利用者の手持ち（秋月 105770）を手ではんだ。R_ENC_B は既定で付けない（HHKB の B 案）
NOT_ASSEMBLED = {"xiao_nrf52840_plus", "solder_jumper", "wire_pads", "encoder_ec12pl", "res_100k_dnp",
                 *TB_SENSOR_NOT_ASSEMBLED}
PARTS = {
    **_parts.PARTS,
    **TB_SENSOR_PARTS,
    # 1kΩ 0805 1%。Basic（段取り費 $0）・在庫 3,400 万（2026-12-13 tools/kb の API）
    "res_1k": {"lcsc": "C17513", "desc": "1kOhm 0805 1% (0805W8F1001T5E)"},
    # JST SH 7 ピン横向き。Extended・在庫 20,863・$0.32（2026-12-13）。もう 1 つの番号 C20089329 と
    # C5306076 は在庫 0。センサー基板（pcb/tb_sensor）の J1 と同じ品・同じ並びで、1 番どうしの SH のケーブル 1 本で繋ぐ
    "jst_sh_7p": {"lcsc": "C160406", "desc": "JST SM07B-SRSS-TB(LF)(SN) 1.0mm 7P 横"},
    # Seeed 102010672（Seeed の商品ページの SKU）。JLC にある: C48405120・Extended・在庫 161・$11.25（2026-12-14 の API。
    # 部品名 "Seeed Studio XIAO nRF52840 Plus"）。いまは NOT_ASSEMBLED（上の注記）なので BOM に出ない
    "xiao_nrf52840_plus": {"lcsc": "C48405120", "desc": "Seeed XIAO nRF52840 Plus 102010672"},
    "solder_jumper": {"lcsc": "", "desc": "はんだジャンパ（部品ではない）"},
    # 100kΩ 0805 1%。Basic・在庫 315 万（2026-12-14 tools/kb の API）。エンコーダの A 相のプルアップ（HHKB の B 案）
    "res_100k": {"lcsc": "C149504", "desc": "100kOhm 0805 1% (0805W8F1003T5E)"},
    "res_100k_dnp": {"lcsc": "", "desc": "100kOhm 0805（B 相。既定は付けない・HHKB の B 案）"},
    "encoder_ec12pl": {"lcsc": "", "desc": "秋月 105770 TOP-UP EC12PL（利用者の手持ち・手ではんだ）"},
}

# --- 左手の親指の島の基板（projects/hhkb_tented/tools/gen_pod.py が作る pcb/pod.kicad_pcb）---
# 決定記録 docs/decisions/2026-12-14-thumb-pod.md。座標は体の座標（ケースの節と同じ）。
# 島の天板はプレートから続く舌（plate_part が足す）。基板は舌の柱から M2 で吊る（本体基板とプレートと同じ
# 高さの関係: 天板の上面 → 基板の上面 PLATE_TO_PCB_TOP）。子基板とは JST SH 7 ピンの線 1 本でつなぐ。
POD_PCB = (17.0, -83.2, 74.2, -57.0)   # 基板の外形 (x0, y0, x1, y1)。島の内側の壁から 0.4 内。奥の端は体の手前の壁の外面の 0.4 前
# 取付穴（M2・舌の柱の熱圧入インサートへ下からネジ）。前の 2 つは前の帯、3 つ目はダイヤルと左クリックの間
# （エンコーダの本体の縁 32.2 と左クリックのスイッチの胴 39.0 の間に柱 φ5.6 が 0.8・0.4 空いて入る。
# 35.6 だと穴とエンコーダのコートヤードが重なった）
POD_HOLES = ((20.0, -79.5), (70.0, -79.5), (35.8, -70.5))
POD_POST_D = 5.6             # 柱の径（インサート φ3.2 の周りに 1.2。HHKB の DB_BOSS_D と同じ考え）
POD_INSERT_DEPTH = 4.0       # 柱の下穴の深さ（インサート 3.0 ＋ 1.0）。天板の上面まで 1.0 残る（柱 3.5 ＋ 天板 1.5 − 4.0）
POD_SCREW_L = 5.0            # 基板 → 柱の M2 の長さ（板 1.6 を抜けてインサートに 3.4・下穴 4.0 に収まる）
POD_LAP = 1.0                # 舌が島の壁に載る幅（壁の内側を天板の厚みだけ下げた段）
# スイッチの向き（KiCad の角度）。右クリックは 180°: ソケットを手前へ回し、奥の端を子基板への口 J_POD に空ける
POD_SWITCH_ROT = {"left_click": 0, "right_click": 180}
POD_CONN_X = 67.0            # J_POD（裏・口を奥 +y へ）の中心の x。差し込む側（幅 10.0）が体の内側の壁の内面 72.38 の 0.38 内に収まる
# エンコーダ: 秋月 105770 = TOP-UP EC12PLBGSDVF-D-25K-24-24C-31/07-6H。値は同系列の図面 EC12PSD-010
# （秋月 g105771 の図面・../2608042258_HHKB_devided/build/joystick/reference/akizuki_g105771_EC12PL_drawing.pdf）
ENC_BODY = (12.4, 13.2, 7.0)  # 本体（左右・前後・取付面からの高さ）
ENC_BUSH = (6.8, 5.0)        # 軸受け（ねじ無し）の径・高さ（本体の上から）
ENC_SHAFT = (6.0, 25.0)      # 軸の径・軸の先（取付面から）
ENC_PIN_LEN = 2.9            # 足と爪が取付面の下へ出る長さ（図面は板厚 1.5 で描いてある）
ENC_OPEN_GAP = 0.5           # 天板の窓と本体の隙（片側）
KNOB = (15.0, 13.0)          # 付属のつまみ（径・高さ。秋月の品名 P-15X13）
KNOB_OVER_SHAFT = 1.0        # [暫定] つまみの上面が軸の先より上に出る量。内側の深さが図面に無い（HHKB の推定と同じ）
KEYCAP_Z = (6.2, 13.8)       # [暫定] キーキャップの下面・上面（プレートの上面から）。HHKB の CAP_LIFT 6.2 ＋ DSA 7.6
# JST SH（JST の eSH.pdf）: 口 SM07B-SRSS-TB は幅 B 9.0・奥行 4.25・高さ 2.9。差し込む側 SHR-07V-S-B は幅 10.0
# （突起あり）・長さ 5・厚み 2.8。線は被覆 0.4〜0.8（AWG 32〜28）
SH_HEADER = (9.0, 4.25, 2.9)
SH_PLUG = (10.0, 5.0, 2.8)
POD_PLUG_ROOM = 6.0          # 口の前に空ける長さ: 差し込む側の長さ 5 ＋ 線の根元 1（抜き差しは基板を体に入れる前に、外でする）
POD_SLOT_W = 12.0            # 島から体の中へ線を通す溝の幅（差し込む側 10.0 ＋ 片側 1.0。組むとき差し込む側ごと上から落とす）
POD_CHANNEL_W = 3.0          # 体の内側の壁ぎわの線の溝の幅（本体基板の縁の隙 1.0 ＋ 棚を 2.0 削る）
POD_CHANNEL_H = (1.8, 4.0)   # 溝の高さ（壁ぎわ・棚の内側の縁）。天井を 45° にして支え無しで刷れるようにする
# 線の長さ。道の長さ（検査が測る）＋余り 20 以上の、売っている長さ。JST 純正の両端ハウジングの線
# A07SR07SR30K○○○B（末尾 B = 1 番どうし。A は逆並び）の長さは 51・152・203・254・305mm（Digi-Key の品名。
# 203 は 2026-12-14 に Digi-Key の A07SR07SR30K203B で確かめて足した——それまでの一覧から漏れていた）
POD_CABLE_L = 203.0          # 島 → 左の子基板。道 135（FFC の上を越える道・2026-12-14）＋余り 20 = 155 > 152 なので 203。
                             # 余る約 68mm は溝の中で折り返して収める（収まるかは形で見ていない。open-gaps #26）
TB_CABLE_L = 254.0           # 右のセンサー → 右の子基板（gen_case.tb_cable_length が測る）
TB_CABLE_IN_CUP = 25.0       # [暫定] カップの中で、センサー基板の J1 から線の溝のいちばん下まで（基板の半分 16 ＋曲げ）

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
