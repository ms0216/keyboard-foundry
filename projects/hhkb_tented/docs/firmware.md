# ファーム（ZMK）

左右の本体基板は HHKB 分割機のまま。だから**キーの読み取り・電池・眠り方・BLE の設定は
HHKB の `hhkb_split` シールドを写した**（HHKB で実機確認済み）。子基板は左右共通の新しい板（XIAO nRF52840
**Plus**・7 ピンの口）。足したのは、左の角の部品（ホイールとクリック 3 つ・XIAO の端子に直結）、
右のトラックボール、それを左でマウスとして出す仕組み。

**ピンの出所は `projects/hhkb_tented/spec.py` だけ**（`ZMK["pins"]`・`ACC_PORT`・`POD_PINS`・
`POD_KEYS`・`ENCODER`・`TRACKBALL`）。シールドの文面と食い違うと `tests/test_hhkb_tented_zmk.py` が赤になる。

## ファイル（`config/boards/shields/hhkb_tented/`）

| ファイル | 中身 |
|---|---|
| `Kconfig.shield` | シールド名 `hhkb_tented_left` / `hhkb_tented_right` |
| `hhkb_tented-transform.dtsi` | 行列表。**61 個は生成物（`python -m foundry.zmk hhkb_tented` と 1 字違わない＝HHKB の map と同じ）＋最後に左の角のクリックの 3 個（行 5）**（下の「注意」） |
| `hhkb_tented.dtsi` | 左右共通: キーの行列（595 を spi2 で駆動・4MHz）、電池（`foundry,battery-alkaline`・D0）、ホイールの定義（ZMK 標準の `alps,ec11`・左だけ okay）、右→左の `zmk,input-split` と左の `zmk,input-listener`（既定は止めておく） |
| `hhkb_tented_left.overlay` | 左（セントラル）: 行・列のピン、角のクリック 3 つ（`zmk,kscan-gpio-direct`）と行列を `zmk,kscan-composite` でまとめる、ホイールを okay、listener を okay、i2c1 を止める |
| `hhkb_tented_right.overlay` | 右（ペリフェラル）: 行・列のピン、595 を 2 個（16 出力）、`col-offset = 6`、**spi0 とトラックボール（`pixart,pmw3610`）**、input-split にセンサーをつなぐ、i2c1 を止める |
| `hhkb_tented_left.conf` / `_right.conf` | HHKB の .conf ＋ `CONFIG_ZMK_POINTING`（左は ＋ `CONFIG_EC11`） |
| `hhkb_tented.keymap` | HHKB のキーマップ（Mac / Windows / Fn / SYS / ペアリング / 低速）＋角のクリック 3 つ＋SCROLL 層。末尾で listener の層ごとの上書き |
| `hhkb_tented-behaviors.dtsi` | キーマップだけが読む自前の behavior とマクロ（ホイール・ペアリング・右クリック兼スクロール） |

## ピン

D 番号 ↔ P 番号は、D0〜D10 が zmkfirmware/zephyr v4.1.0+zmk-fixes の
`boards/seeed/xiao_ble/seeed_xiao_connector.dtsi`、D11 以降が Zephyr 本体の
`boards/seeed/xiao_nrf52840_plus/seeed_xiao_plus_connector.dtsi`（commit 8fab581）で確かめた。

| 端子 | 左（XIAO nRF52840 Plus） | 右（XIAO nRF52840 Plus） |
|---|---|---|
| D0（P0.02） | 電池電圧 | 電池電圧 |
| D1・D2・D3・D5・D6 | 行（行 0..4 = D3, D1, D2, D6, D5） | 行（行 0..4 = D3, D5, D6, D2, D1） |
| D4（P0.04）・口 3 | ホイール A 相（角の基板の 1MΩ で引き上げ） | トラックボール MISO（SDIO に直接）。FFC へは出さない |
| D7 / D8 / D10 | 595 の CS / SCK / MOSI（spi2） | 同じ |
| D9（P1.14） | 使わない（HHKB の SPARE2。spi2 の MISO のまま） | 同じ |
| D11（P0.15）・口 4 | ホイール B 相（角の基板の 1MΩ で引き上げ） | トラックボール SCK（spi0） |
| D12（P0.19） | 使わない（入力のまま。口 2 と 2.2kΩ でつながる） | トラックボール MOSI（2.2kΩ → SDIO） |
| D13（P1.01）・口 5 | 中クリック（ホイールの押し込み） | トラックボール NCS |
| D18（P1.05）・口 7 | 右クリック | トラックボール NRESET（Low で初期化） |
| D19（P1.07）・口 6 | 左クリック | トラックボール MOTION（動くと Low・内蔵プルアップ） |
| 列 | 595 の出力 0..5 | 595 ×2 の出力 0..8 |
| 左の角の部品 | 行 5 の列 0..2 = 左・右・中クリック（`zmk,kscan-gpio-direct`・内蔵プルアップ・押すと GND） | — |

## 決めたこと（理由と、何で確かめたか）

- **トラックボールは spi0。**nRF52840 は SPI と I2C が同じ器を取り合う（spi0↔i2c0、spi1↔i2c1）。spi2 は
  595、spi1 は i2c1（ボード定義で okay）と同じ器、spi3 の既定のピンは QSPI フラッシュと同じ。spi0 と組の
  i2c0 はボード定義で有効になっていない。確かめた先: zmkfirmware/zephyr v4.1.0+zmk-fixes の
  `boards/seeed/xiao_ble/xiao_ble_common.dtsi`・`xiao_ble-pinctrl.dtsi`・`dts/arm/nordic/nrf52840.dtsi`
  （spi0 の既定は `nordic,nrf-spim`・上限 8MHz）と、ZMK main（603bc3c）の
  `app/boards/seeed/xiao_ble/xiao_ble_zmk.dts`（foundry/upstream の写しと差分なし）
- **センサーのドライバは Zephyr 本体の `pixart,pmw3610`**（west.yml を変えない）。プロパティは
  `dts/bindings/input/pixart,pmw3610.yaml`（motion-gpios 必須・reset-gpios・zephyr,axis-x/y 必須・res-cpi
  200〜3200）。SPI のモード 3 はドライバ（`drivers/input/input_pmw3610.c` の PMW3610_SPI_MODE）が決める
- **i2c1（xiao_i2c）を左右とも止める。**ボード定義の i2c1 の pinctrl が P0.04・P0.05 を掴む（左はホイール
  A 相と行、右は MISO と行）
- **右→左は ZMK の決まった書き方**（ZMK main の `docs/docs/hardware-integration/pointing.mdx` の
  「Split Peripheral」・`app/dts/bindings/zmk,input-split.yaml`・`zmk,input-listener.yaml`）。
  `CONFIG_ZMK_POINTING` は左右とも要る（右も Zephyr の入力の仕組みを使う。`app/src/pointing/Kconfig`）
- **SCROLL 層**は listener の層ごとの上書き（`docs/docs/keymaps/input-processors/usage.md`）で、
  Y を反転 → 1/20 → `zip_xy_to_scroll_mapper`（`app/dts/input/processors/code_mapper.dtsi`）。
  反転は「玉の上面を手前へ＝下へスクロール」（`pointing.h` で SCRL_UP がホイールの正）
- **SCROLL 層の入口は右クリックのキーを押したまま**（hold-tap・200ms）。玉は右手なので入口は左手。
  左クリック（ドラッグ）・中クリック（Blender の視点操作など）は押したままに意味があり、右ドラッグが
  いちばん使われない。代わりに、右クリックは 200ms より短く押す必要があり、右ドラッグはできない
- **自動でマウス層に入る仕組み（temp-layer）は入れない。**クリックに専用のキーがあり層を替える必要が無い。
  入れると、玉に触れた直後の打鍵が別の層で解釈される危険だけが増える
- **ホイール**の割り当ては HHKB の encoder-trial のまま（回す＝ホイール、Fn＋回す＝Ctrl＋ホイール、Mac の面は 1 刻み 4 段）
- **ホイールの読み方は ZMK 標準の `alps,ec11`・引き上げは角の基板の 1MΩ（2026-12-15）。**部品を秋月 105770
  （24 クリック / 24 パルス・止まった所で必ず片相が開く）から ALPS EC10E1220501（24 クリック / 12 パルス）に替えた。
  12 パルスだと止まった所で**両相とも閉じている**ことがあり、片相だけ引く `foundry,encoder-gated` の前提が崩れる。
  内蔵の引き上げ（約 13k）だと閉じて止まった間 0.25mA × 2 流れ続けるので、外の 1MΩ で引き上げる（3.3µA × 2）。
  1nF（雑音よけ）との立ち上がり（0.7VDD まで約 1.2ms）は毎秒 10 回転（端の間隔 約 2ms）まで間に合う。
  `steps = 48`（12 パルス × 4 端）・`triggers-per-rotation = 24`（クリックの数）。ZMK の文書
  （zmk.dev の docs/config/encoders・hardware-integration/encoders）: `CONFIG_EC11` と、読む処理の場所
  （`CONFIG_EC11_TRIGGER_GLOBAL_THREAD`）を 1 つ選ぶ
- **角のクリックは XIAO の端子に直結**（行列・ダイオードなし。子基板の上で中クリックと右クリックの線は直列の 1kΩ を通る・open-gaps #49）。押していない間は電流 0（内蔵のプルアップは
  開いた接点では流れない）。`zmk,kscan-composite` は寝かせるときに子の wakeup を入れ替える（ZMK main の
  `app/module/drivers/kscan/kscan_composite.c`）ので、まとめ役と子の両方に `wakeup-source` を付けた
- **外したもの**: 右のスティック関係（押し込み・中心の取り直し・左 Ctrl の低速）。この機種にスティックは無い。
  HHKB の「広告名に登録先の番号を付ける」（`CONFIG_HHKB_PROFILE_NAME`）は foundry の firmware/ に移していない

## 確かめたこと

| 何を | どうやって | 結果 |
|---|---|---|
| シールドと spec の一致（行・列・col-offset・595 の本数・ホイールのピンと読み方・角のクリックの 3 本と順番と composite・左の端子の重なり 0・口の番号が左右で同じ・トラックボールの 6 本・周波数・CPI・input-split・listener・SCROLL 層・復旧キー） | `tests/test_hhkb_tented_zmk.py`（34 件。2026-12-14 に角のクリックの直結へ、2026-12-15 にホイールの読み方を `alps,ec11` へ書き換えた。ホイールは 5 通りの壊し方と .conf の欠けを検査の中に持つ） | 緑。**シールドの文面を 17 通りに 1 か所ずつ壊して、17 通りとも赤になる**ことを確かめた（写しを戻した後に __pycache__ を消して再実行して緑） |
| キーマップの各レイヤーの数＝transform の数（64） | `python -m foundry.check_zmk_config` と上の検査 | 問題なし。`foundry.zmk` で transform を作り直す（角のクリックの 3 つが消える）と、両方が赤になることを確かめた（手配線の頃に確かめた。直結に替えた後は検査の側で同じ壊し方を持っている） |
| devicetree として正しいか | ローカルで、ZMK のボード `xiao_ble//zmk` の dts ＋ overlay ＋ keymap を Zephyr と同じ順で前処理し、Zephyr の edtlib（v4.1.0+zmk-fixes）で zephyr・zmk・foundry の bindings に照らして読んだ（左右とも） | 通った（未宣言のプロパティ・型の違い・無いラベルが無い）。わざと `cpi` という無いプロパティを足すと edtlib が止まることも確かめた |
| ピンの取り合い | 上の結果から、有効なノードの pinctrl と gpio を全部数えた | 左右とも重なり 0。右の `&xiao_i2c` の停止を消すと P0.04・P0.05 の重なりが出ることを確かめた |

## まだ確かめていないこと

- CI のビルドは左右とも成功している（Build ZMK firmware・最後は 2026-12-15）。実機に焼いてはいない
- **見込みの問題（open-gaps #47〜#49）**: 玉を速く転がしたときに動きが捨てられるか、30 分眠ったあと玉で起きない、
  左右の XIAO の取り違え、SDIO の抵抗の最悪値（2026-12-17 に 2.2kΩ へ）、電池はアルカリかニッケル水素だけ（リチウム乾電池はセンサーの絶対最大に達する）
- **実機は何も試していない。**特に:
  - PMW3610 が SDIO を「送信は 2.2kΩ 経由・受信は直接」の配線で読めるか（ドライバは読み出しの間も MOSI を
    動かす。spec の注記どおり抵抗で電流は抑えられる想定）
  - 1MHz で読めるか（ドライバはアドレスと読み出しの間に待ちを入れない。データシートの待ち時間との関係は未確認）
  - MOTION のプルアップ（センサー側の出力の形式をデータシートで確かめていない。安全側で付けた）
  - 玉の向き（X/Y の反転・入れ替え）。取り付けが決まったら右の overlay の invert-x / invert-y で合わせる
  - スクロールの量（1/20）・右クリックの 200ms・カーソルの速さ（CPI 800）
  - ホイールの回す向き（A・B の入れ替えで逆になる。逆なら dtsi の a-gpios と b-gpios を入れ替える）と、速く回したときに
    取りこぼさないか（1MΩ と 1nF の立ち上がり）
- 広告名 `SSKB-T` は仮（HHKB が商標を避けて SSKB にしたのに倣った）。利用者の確認待ち
- Plus を `xiao_ble//zmk` として焼いたとき、ボード定義の pwm0（P0.17）・LED（P0.26/P0.30/P0.06）が Plus の
  同じピンで害が無いか（LED は Zephyr の Plus のボード定義と同じピン。P0.17 は使われない限り動かない）

## 注意: transform の最後の 3 つ

生成器（`foundry/zmk.py`）は角のクリック（`POD_KEYS`）をまだ読まない。`python -m foundry.zmk hhkb_tented` を走らせると
transform が 61 個・5 行に戻る。そのときは検査が赤になるので、`hhkb_tented-transform.dtsi` の `rows = <6>` と
最後の行 `RC(5,0) RC(5,1) RC(5,2)` を戻す。

## 注意: foundry の検査器のずれ

`foundry/check_zmk_config.py` の `count_bindings` は、キーマップ中の `bindings = <…>` を（マクロや behavior の
ものも）全部レイヤーとして数える。HHKB の版は `"zmk,keymap"` より前を数えなかったが、foundry に移したときに
その行が落ちた。だからこの機種はマクロを `hhkb_tented-behaviors.dtsi` に分けた。
