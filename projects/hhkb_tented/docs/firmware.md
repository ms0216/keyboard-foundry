# ファーム（ZMK）

左右の本体基板・左の子基板は HHKB 分割機のまま。だから**キーの読み取り・電池・眠り方・BLE の設定は
HHKB の `hhkb_split` シールドを写した**（HHKB で実機確認済み）。足したのは、左のダイヤルとクリック 3 つ、
右のトラックボール（XIAO nRF52840 **Plus** の増えた端子）、それを左でマウスとして出す仕組み。

**ピンの出所は `projects/hhkb_tented/spec.py` だけ**（`ZMK["pins"]`・`EXTRA_KEYS`・`ENCODER`・
`TRACKBALL`）。シールドの文面と食い違うと `tests/test_hhkb_tented_zmk.py` が赤になる。

## ファイル（`config/boards/shields/hhkb_tented/`）

| ファイル | 中身 |
|---|---|
| `Kconfig.shield` | シールド名 `hhkb_tented_left` / `hhkb_tented_right` |
| `hhkb_tented-transform.dtsi` | 行列表。**61 個は生成物（`python -m foundry.zmk hhkb_tented` と 1 字違わない＝HHKB の map と同じ）＋最後に手配線の 3 個**（下の「注意」） |
| `hhkb_tented.dtsi` | 左右共通: キーの行列（595 を spi2 で駆動・4MHz）、電池（`foundry,battery-alkaline`・D0）、ダイヤルの定義（左だけ okay）、右→左の `zmk,input-split` と左の `zmk,input-listener`（既定は止めておく） |
| `hhkb_tented_left.overlay` | 左（セントラル）: 行・列のピン、ダイヤルを okay、listener を okay、D9 を spi2 の MISO から外す、i2c1 を止める |
| `hhkb_tented_right.overlay` | 右（ペリフェラル）: 行・列のピン、595 を 2 個（16 出力）、`col-offset = 6`、**spi0 とトラックボール（`pixart,pmw3610`）**、input-split にセンサーをつなぐ、i2c1 を止める |
| `hhkb_tented_left.conf` / `_right.conf` | HHKB の .conf ＋ `CONFIG_ZMK_POINTING`・ダイヤル（左） |
| `hhkb_tented.keymap` | HHKB のキーマップ（Mac / Windows / Fn / SYS / ペアリング / 低速）＋手配線 3 つ＋SCROLL 層。末尾で listener の層ごとの上書き |
| `hhkb_tented-behaviors.dtsi` | キーマップだけが読む自前の behavior とマクロ（ダイヤルのホイール・ペアリング・右クリック兼スクロール） |

## ピン

D 番号 ↔ P 番号は、D0〜D10 が zmkfirmware/zephyr v4.1.0+zmk-fixes の
`boards/seeed/xiao_ble/seeed_xiao_connector.dtsi`、D11 以降が Zephyr 本体の
`boards/seeed/xiao_nrf52840_plus/seeed_xiao_plus_connector.dtsi`（commit 8fab581）で確かめた。

| 端子 | 左（XIAO nRF52840） | 右（XIAO nRF52840 Plus） |
|---|---|---|
| D0（P0.02） | 電池電圧 | 電池電圧 |
| D1・D2・D3・D5・D6 | 行（行 0..4 = D3, D1, D2, D6, D5） | 行（行 0..4 = D3, D5, D6, D2, D1） |
| D4（P0.04） | ダイヤル A 相（外付け 100kΩ） | トラックボール MISO（SDIO に直接）。FFC へは出さない |
| D7 / D8 / D10 | 595 の CS / SCK / MOSI（spi2） | 同じ |
| D9（P1.14） | ダイヤル B 相（spi2 の MISO から外す） | 使わない（HHKB の SPARE2。spi2 の MISO のまま） |
| D11（P0.15） | — | トラックボール SCK（spi0） |
| D12（P0.19） | — | トラックボール MOSI（1kΩ → SDIO） |
| D13（P1.01） | — | トラックボール NCS |
| D18（P1.05） | — | トラックボール NRESET（Low で初期化） |
| D19（P1.07） | — | トラックボール MOTION（動くと Low・内蔵プルアップ） |
| 列 | 595 の出力 0..5 | 595 ×2 の出力 0..8 |
| 手配線 | (4,2) 左クリック・(4,4) 右クリック・(4,5) 中クリック（ダイヤルの押し込み） | — |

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
- **i2c1（xiao_i2c）を左右とも止める。**ボード定義の i2c1 の pinctrl が P0.04・P0.05 を掴む（左はダイヤル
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
- **ダイヤル**は HHKB の encoder-trial のまま（回す＝ホイール、Fn＋回す＝Ctrl＋ホイール、Mac の面は 1 刻み 4 段）
- **外したもの**: 右のスティック関係（押し込み・中心の取り直し・左 Ctrl の低速）。この機種にスティックは無い。
  HHKB の「広告名に登録先の番号を付ける」（`CONFIG_HHKB_PROFILE_NAME`）は foundry の firmware/ に移していない

## 確かめたこと

| 何を | どうやって | 結果 |
|---|---|---|
| シールドと spec の一致（行・列・col-offset・595 の本数・ダイヤルのピンと steps・手配線の 3 マスと順番・トラックボールの 6 本・周波数・CPI・input-split・listener・SCROLL 層・復旧キー） | `tests/test_hhkb_tented_zmk.py`（23 件） | 緑。**シールドの文面を 17 通りに 1 か所ずつ壊して、17 通りとも赤になる**ことを確かめた（写しを戻した後に __pycache__ を消して再実行して緑） |
| キーマップの各レイヤーの数＝transform の数（64） | `python -m foundry.check_zmk_config` と上の検査 | 問題なし。`foundry.zmk` で transform を作り直す（手配線の 3 つが消える）と、両方が赤になることを確かめた |
| devicetree として正しいか | ローカルで、ZMK のボード `xiao_ble//zmk` の dts ＋ overlay ＋ keymap を Zephyr と同じ順で前処理し、Zephyr の edtlib（v4.1.0+zmk-fixes）で zephyr・zmk・foundry の bindings に照らして読んだ（左右とも） | 通った（未宣言のプロパティ・型の違い・無いラベルが無い）。わざと `cpi` という無いプロパティを足すと edtlib が止まることも確かめた |
| ピンの取り合い | 上の結果から、有効なノードの pinctrl と gpio を全部数えた | 左右とも重なり 0。右の `&xiao_i2c` の停止を消すと P0.04・P0.05 の重なりが出ることを確かめた |

## まだ確かめていないこと

- **CI のビルド（.uf2 ができるか）はまだ。**push していない。devicetree の段まではローカルで通したが、
  C のコンパイル・Kconfig・リンクは CI で初めて分かる
- **実機は何も試していない。**特に:
  - PMW3610 が SDIO を「送信は 1kΩ 経由・受信は直接」の配線で読めるか（ドライバは読み出しの間も MOSI を
    動かす。spec の注記どおり抵抗で電流は抑えられる想定）
  - 1MHz で読めるか（ドライバはアドレスと読み出しの間に待ちを入れない。データシートの待ち時間との関係は未確認）
  - MOTION のプルアップ（センサー側の出力の形式をデータシートで確かめていない。安全側で付けた）
  - 玉の向き（X/Y の反転・入れ替え）。取り付けが決まったら右の overlay の invert-x / invert-y で合わせる
  - スクロールの量（1/20）・右クリックの 200ms・カーソルの速さ（CPI 800）
- 右の子基板（Plus）の電池の分圧が D0 に 1MΩ + 1MΩ で付いていること（HHKB の左右と同じ前提で書いた）
- 広告名 `SSKB-T` は仮（HHKB が商標を避けて SSKB にしたのに倣った）。利用者の確認待ち
- Plus を `xiao_ble//zmk` として焼いたとき、ボード定義の pwm0（P0.17）・LED（P0.26/P0.30/P0.06）が Plus の
  同じピンで害が無いか（LED は Zephyr の Plus のボード定義と同じピン。P0.17 は使われない限り動かない）

## 注意: transform の最後の 3 つ

生成器（`foundry/zmk.py`）は `EXTRA_KEYS` をまだ読まない。`python -m foundry.zmk hhkb_tented` を走らせると
transform が 61 個に戻る。そのときは検査が赤になるので、`hhkb_tented-transform.dtsi` の最後の行
`RC(4,2) RC(4,4) RC(4,5)` を戻す。直すなら生成器に「EXTRA_KEYS を最後に足す」を入れる（核の変更なので
HHKB の再現検査も通す）。

## 注意: foundry の検査器のずれ

`foundry/check_zmk_config.py` の `count_bindings` は、キーマップ中の `bindings = <…>` を（マクロや behavior の
ものも）全部レイヤーとして数える。HHKB の版は `"zmk,keymap"` より前を数えなかったが、foundry に移したときに
その行が落ちた。だからこの機種はマクロを `hhkb_tented-behaviors.dtsi` に分けた。
