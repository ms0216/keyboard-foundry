"""hhkb_tented の ZMK シールドが spec.py と同じことを言っているか。

**ピンの出所は spec.py だけ**（ZMK["pins"]・ACC_PORT・POD_PINS・POD_KEYS・ENCODER・TRACKBALL）。シールドのファイルを
文字として読み、spec と突き合わせる。どれかが片方だけ直されると、ビルドは緑のまま、押したキーと
違うキーが出る・玉が動かない、が起きる。

各検査は、わざと壊した文面で落ちることも同じファイルの中で確かめる（_broken_* の検査）。
"""

import re

import pytest

from conftest import ROOT
from foundry import zmk
from foundry.project import load

SHIELD = ROOT / "config" / "boards" / "shields" / "hhkb_tented"
TRANSFORM = SHIELD / "hhkb_tented-transform.dtsi"
DTSI = SHIELD / "hhkb_tented.dtsi"
LEFT = SHIELD / "hhkb_tented_left.overlay"
RIGHT = SHIELD / "hhkb_tented_right.overlay"
LEFT_CONF = SHIELD / "hhkb_tented_left.conf"
KEYMAP = SHIELD / "hhkb_tented.keymap"
OVERLAY = {"left": LEFT, "right": RIGHT}


@pytest.fixture(scope="module")
def project():
    return load("hhkb_tented")


def _text(path_or_text):
    t = path_or_text.read_text(encoding="utf-8") if hasattr(path_or_text, "read_text") else path_or_text
    t = re.sub(r"/\*.*?\*/", " ", t, flags=re.S)
    return re.sub(r"//[^\n]*", " ", t)


def _block(text, head):
    """`head {` から対応する `}` までの中身（入れ子を数える）。無ければ None。"""
    m = re.search(head + r"\s*\{", text)
    if not m:
        return None
    depth, i = 1, m.end()
    while depth:
        depth += {"{": 1, "}": -1}.get(text[i], 0)
        i += 1
    return text[m.end():i - 1]


# ---- 文面 → 値 ----

def transform_rcs(text):
    body = re.search(r"map\s*=\s*<(.*?)>\s*;", _text(text), re.S).group(1)
    return [(int(r), int(c)) for r, c in re.findall(r"RC\((\d+),(\d+)\)", body)]


def gpio_list(text, prop):
    """`prop = <&x n FLAGS>, ...;` → ["&x n", ...]（spec と同じ書き方）。"""
    m = re.search(rf"\b{prop}\s*=\s*(.*?);", _text(text), re.S)
    return [re.match(r"(&\w+\s+\d+)", e.strip()).group(1).replace("  ", " ")
            for e in re.findall(r"<([^>]*)>", m.group(1))] if m else []


def psels(text, state):
    """&pinctrl の spi0_<state> の psels → {"sck": "&gpio0 15", ...}。"""
    body = _block(_text(text), rf"spi0_{state}\s*:\s*spi0_{state}")
    out = {}
    for fn, port, pin in re.findall(r"NRF_PSEL\(SPIM_(\w+),\s*(\d+),\s*(\d+)\)", body or ""):
        out[fn.lower()] = f"&gpio{port} {int(pin)}"
    return out


def prop_int(text, prop):
    m = re.search(rf"\b{re.escape(prop)}\s*=\s*<(\d+)>", _text(text))
    return int(m.group(1)) if m else None


def keymap_layers(text):
    """keymap ノードの中のレイヤーだけ → {名前: [binding, ...]}（マクロ・behavior は数えない）。"""
    km = _block(_text(text), r"keymap")
    out = {}
    for name, body in re.findall(r"(\w+)\s*\{[^{}]*?(?<![-\w])bindings\s*=\s*<(.*?)>\s*;", km, re.S):
        out[name] = [b.strip() for b in re.split(r"(?=&)", body) if b.strip()]
    return out


def disabled(text, label):
    return re.search(rf"&{label}\s*\{{[^{{}}]*status\s*=\s*\"disabled\"", _text(text)) is not None


# ---- 行列 ----

def pod_rcs(project):
    """左の角のクリックの位置: 左の行列の行の数の次の行の、列 0..（spec.POD_KEYS の順）。"""
    row = len(project.spec.ZMK["pins"]["left"]["rows"])
    return [(row, i) for i in range(len(project.spec.POD_KEYS))]


def check_transform(text, project):
    rcs = transform_rcs(text)
    generated = transform_rcs(zmk.transform_dtsi(project))
    assert rcs[:len(generated)] == generated, "61 個が生成器の出すもの（＝HHKB の map）と違う"
    assert rcs[len(generated):] == pod_rcs(project), f"左の角の 3 つは POD_KEYS の順で最後に: {rcs[len(generated):]}"
    assert len(rcs) == 61 + 3
    assert prop_int(text, "rows") == len(project.spec.ZMK["pins"]["left"]["rows"]) + 1


def test_the_transform_is_the_generated_61_then_the_pod_keys(project):
    check_transform(TRANSFORM, project)


def test_broken_transform_is_caught(project):
    text = TRANSFORM.read_text(encoding="utf-8")
    for bad in (text.replace("RC(5,0) RC(5,1) RC(5,2)", "RC(5,1) RC(5,0) RC(5,2)"),   # 順番
                text.replace("RC(5,0) RC(5,1) RC(5,2)", ""),                          # 生成し直して消えた
                text.replace("rows = <6>", "rows = <5>"),                             # 行 5 が表の外
                text.replace("RC(4,6)", "RC(4,7)")):                                  # 61 個の側
        assert bad != text
        with pytest.raises(AssertionError):
            check_transform(bad, project)


# ---- 左の角の部品（XIAO の端子に直結・子基板の 7 ピンの口） ----

def check_pod(text, project):
    S = project.spec
    pin_of = {name: n for n, name in S.POD_PINS.items()}
    want = [S.ACC_PORT[pin_of[name]] for _, name in S.POD_KEYS]
    t = _text(text)
    pod = _block(t, r"kscan_pod\s*:\s*kscan_pod")
    assert re.search(r'compatible\s*=\s*"zmk,kscan-gpio-direct"', pod)
    assert gpio_list(pod, "input-gpios") == want
    for e in re.findall(r"<([^>]*)>", re.search(r"input-gpios\s*=(.*?);", pod, re.S).group(1)):
        assert "GPIO_ACTIVE_LOW" in e and "GPIO_PULL_UP" in e, e      # 押すと GND・内蔵で引く
    comp = _block(t, r"kscan_left\s*:\s*kscan_left")
    assert re.search(r'compatible\s*=\s*"zmk,kscan-composite"', comp)
    assert prop_int(comp, "rows") == len(S.ZMK["pins"]["left"]["rows"]) + 1
    assert prop_int(comp, "columns") >= max(len(S.ZMK["pins"]["left"]["cols"]), len(S.POD_KEYS))
    assert re.search(r"kscan\s*=\s*<&kscan0>", _block(comp, r"matrix"))
    child = _block(comp, r"pod")
    assert re.search(r"kscan\s*=\s*<&kscan_pod>", child)
    assert prop_int(child, "row-offset") == len(S.ZMK["pins"]["left"]["rows"])
    # 寝ている間も押せば起きる: まとめ役と、子の両方に wakeup-source
    for body in (pod, comp):
        assert "wakeup-source" in body
    assert "wakeup-source" in _block(_text(DTSI), r"kscan0\s*:\s*kscan_0")
    assert re.search(r"zmk,kscan\s*=\s*&kscan_left\s*;", t)


def test_the_pod_keys_are_the_port_pins_in_spec_order(project):
    check_pod(LEFT.read_text(encoding="utf-8"), project)
    assert "kscan_pod" not in _text(RIGHT) and "kscan_left" not in _text(RIGHT)


@pytest.mark.parametrize("old,new", [
    ("<&gpio1 7 (GPIO_ACTIVE_LOW | GPIO_PULL_UP)>\n\t\t\t, <&gpio1 5", "<&gpio1 5 (GPIO_ACTIVE_LOW | GPIO_PULL_UP)>\n\t\t\t, <&gpio1 7"),
    ("row-offset = <5>", "row-offset = <4>"),
    ("rows = <6>", "rows = <5>"),
    ("zmk,kscan = &kscan_left;", "zmk,kscan = &kscan0;"),
    ("<&gpio1 1 (GPIO_ACTIVE_LOW | GPIO_PULL_UP)>", "<&gpio1 1 GPIO_ACTIVE_LOW>"),
])
def test_broken_pod_is_caught(project, old, new):
    text = LEFT.read_text(encoding="utf-8")
    bad = text.replace(old, new)
    assert bad != text, old
    with pytest.raises(AssertionError):
        check_pod(bad, project)


# XIAO nRF52840 の D0..D10 → nRF の端子（Seeed の図・Zephyr の xiao_ble の connector）
XIAO_D = {0: "&gpio0 2", 1: "&gpio0 3", 2: "&gpio0 28", 3: "&gpio0 29", 4: "&gpio0 4", 5: "&gpio0 5",
          6: "&gpio1 11", 7: "&gpio1 12", 8: "&gpio1 13", 9: "&gpio1 14", 10: "&gpio1 15"}


def _nrf(pin):
    m = re.fullmatch(r"&xiao_d (\d+)", pin)
    return XIAO_D[int(m.group(1))] if m else pin


def test_no_left_pin_is_used_twice(project):
    """左の XIAO の端子の役目が重ならない: 電池 D0・行 5 本・595 の CS / SCK / MOSI（D7・D8・D10）・
    ホイール 2 本・左の角のクリック 3 本。重なると、どちらかが読めないか、出力どうしがぶつかる。"""
    S = project.spec
    pins = ["&xiao_d 0", "&xiao_d 7", "&xiao_d 8", "&xiao_d 10", S.ENCODER["a"], S.ENCODER["b"]]
    pins += S.ZMK["pins"]["left"]["rows"]
    pin_of = {name: n for n, name in S.POD_PINS.items()}
    pins += [S.ACC_PORT[pin_of[name]] for _, name in S.POD_KEYS]
    nrf = [_nrf(p) for p in pins]
    assert len(nrf) == len(set(nrf)) == 14, nrf
    # ホイールと左の角のクリックは子基板の口の 2・4〜7 番のちょうど 5 本
    assert set(S.ACC_PORT.values()) == {S.ENCODER["a"], S.ENCODER["b"]} | {S.ACC_PORT[pin_of[n]] for _, n in S.POD_KEYS}


def test_the_port_pins_mean_the_same_on_both_sides(project):
    """右のトラックボールの 5 本も、同じ口の同じ番号（同じ子基板を左右で使うので）。"""
    S, tb = project.spec, project.spec.TRACKBALL
    assert [S.ACC_PORT[n] for n in (2, 4, 5, 6, 7)] == [tb["miso"], tb["sck"], tb["ncs"], tb["motion"], tb["nreset"]]
    assert [S.POD_PINS[n] for n in (2, 4)] == ["ENC_A", "ENC_B"]


@pytest.mark.parametrize("side", ["left", "right"])
def test_rows_and_cols_are_the_spec_pins(project, side):
    pins = project.spec.ZMK["pins"][side]
    text = OVERLAY[side].read_text(encoding="utf-8")
    assert gpio_list(text, "row-gpios") == pins["rows"]
    assert gpio_list(text, "col-gpios") == pins["cols"]


def test_broken_row_order_is_caught(project):
    text = LEFT.read_text(encoding="utf-8")
    bad = text.replace("&xiao_d 3 (", "&xiao_d 9 (", 1)
    assert bad != text and gpio_list(bad, "row-gpios") != project.spec.ZMK["pins"]["left"]["rows"]


def test_the_right_half_is_offset_and_chains_two_595s(project):
    rows, offsets = zmk.layout(project)
    assert prop_int(RIGHT.read_text(), "col-offset") == offsets["right"] == 6
    assert "col-offset" not in _text(LEFT)
    assert prop_int(RIGHT.read_text(), "ngpios") == 16 >= len(project.spec.ZMK["pins"]["right"]["cols"])
    assert prop_int(DTSI.read_text(), "ngpios") == 8 >= len(project.spec.ZMK["pins"]["left"]["cols"])


# ---- ホイール ----

def check_encoder(text, left, right, e, left_conf):
    assert gpio_list(text, "a-gpios") == [e["a"]]
    assert gpio_list(text, "b-gpios") == [e["b"]]
    enc = _block(_text(text), r"left_encoder\s*:\s*left_encoder")
    assert re.search(r'compatible\s*=\s*"alps,ec11"', enc)
    assert prop_int(enc, "steps") == e["steps"]
    # 引き上げは角の基板の 1MΩ。内蔵の引き上げ（約 13k）を足すと、両相が閉じて止まったとき 0.25mA × 2 流れ続ける
    for ph in ("a", "b"):
        g = re.search(ph + r"-gpios\s*=\s*<([^>]*)>", enc).group(1)
        assert "PULL" not in g, g
    assert re.search(r"^CONFIG_EC11=y$", left_conf, re.M), "alps,ec11 のドライバが入っていない"
    # 左だけで動かす。右の D4 はトラックボールの MISO・D11 は SCK
    assert re.search(r"&left_encoder\s*\{[^}]*status\s*=\s*\"okay\"", _text(left))
    assert "&left_encoder" not in _text(right)


def test_the_encoder_is_the_spec_encoder(project):
    e = project.spec.ENCODER
    check_encoder(DTSI.read_text(encoding="utf-8"), LEFT.read_text(), RIGHT.read_text(), e, LEFT_CONF.read_text())
    assert prop_int(DTSI.read_text(), "triggers-per-rotation") == e["triggers_per_rotation"]


@pytest.mark.parametrize("old,new", [
    ("b-gpios = <&gpio0 15 GPIO_ACTIVE_HIGH>", "b-gpios = <&gpio0 14 GPIO_ACTIVE_HIGH>"),
    ("b-gpios = <&gpio0 15 GPIO_ACTIVE_HIGH>", "b-gpios = <&gpio0 15 (GPIO_ACTIVE_HIGH | GPIO_PULL_UP)>"),
    ("a-gpios = <&gpio0 4 GPIO_ACTIVE_HIGH>", "a-gpios = <&gpio0 4 (GPIO_ACTIVE_HIGH | GPIO_PULL_UP)>"),
    ('compatible = "alps,ec11"', 'compatible = "foundry,encoder-gated"'),
    ("steps = <48>", "steps = <24>"),
])
def test_broken_encoder_is_caught(project, old, new):
    text = DTSI.read_text(encoding="utf-8")
    bad = text.replace(old, new)
    assert bad != text, old
    with pytest.raises(AssertionError):
        check_encoder(bad, LEFT.read_text(), RIGHT.read_text(), project.spec.ENCODER, LEFT_CONF.read_text())


def test_the_encoder_check_notices_a_missing_driver(project):
    conf = LEFT_CONF.read_text()
    bad = conf.replace("CONFIG_EC11=y", "# CONFIG_EC11=y")
    assert bad != conf
    with pytest.raises(AssertionError):
        check_encoder(DTSI.read_text(encoding="utf-8"), LEFT.read_text(), RIGHT.read_text(), project.spec.ENCODER, bad)


# ---- トラックボール ----

def check_trackball(text, tb):
    for state in ("default", "sleep"):
        assert psels(text, state) == {"sck": tb["sck"], "mosi": tb["mosi"], "miso": tb["miso"]}, state
    spi0 = _block(_text(text), r"&spi0")
    assert re.search(r"status\s*=\s*\"okay\"", spi0)
    assert gpio_list(spi0, "cs-gpios") == [tb["ncs"]]
    sensor = _block(spi0, r"trackball\s*:\s*trackball@0")
    assert re.search(r"compatible\s*=\s*\"pixart,pmw3610\"", sensor)
    assert gpio_list(sensor, "motion-gpios") == [tb["motion"]]
    assert gpio_list(sensor, "reset-gpios") == [tb["nreset"]]
    assert "GPIO_ACTIVE_LOW" in re.search(r"motion-gpios\s*=\s*<([^>]*)>", sensor).group(1)
    assert "GPIO_ACTIVE_LOW" in re.search(r"reset-gpios\s*=\s*<([^>]*)>", sensor).group(1)
    assert prop_int(sensor, "spi-max-frequency") == tb["spi_hz"]
    assert prop_int(sensor, "res-cpi") == tb["cpi"]
    # MOSI と MISO は別のピン（送信は R_SDIO 2.2kΩ を通し、受信は直接 SDIO へ）
    assert tb["mosi"] != tb["miso"]


def test_the_trackball_is_the_spec_trackball(project):
    check_trackball(RIGHT.read_text(encoding="utf-8"), project.spec.TRACKBALL)


@pytest.mark.parametrize("old,new", [
    ("NRF_PSEL(SPIM_MISO, 0, 4)>;\n\t\t\tlow-power-enable", "NRF_PSEL(SPIM_MISO, 0, 5)>;\n\t\t\tlow-power-enable"),
    ("<&gpio1 1 GPIO_ACTIVE_LOW>", "<&gpio1 2 GPIO_ACTIVE_LOW>"),
    ("<&gpio1 7 (GPIO_ACTIVE_LOW", "<&gpio1 7 (GPIO_ACTIVE_HIGH"),
    ("res-cpi = <800>", "res-cpi = <1600>"),
    ("spi-max-frequency = <1000000>", "spi-max-frequency = <2000000>"),
])
def test_broken_trackball_is_caught(project, old, new):
    text = RIGHT.read_text(encoding="utf-8")
    bad = text.replace(old, new)
    assert bad != text, old
    with pytest.raises(AssertionError):
        check_trackball(bad, project.spec.TRACKBALL)


def test_the_trackball_bus_is_not_the_595_bus_and_its_pins_are_free():
    """専用の SPI（spi0）。595 は xiao_spi（spi2）。spi0 と同じ器の i2c0 を誰も使わない。
    右では P0.04（MISO）・P0.05（行）を掴む i2c1（xiao_i2c）を止める。左も P0.04（A 相）・P0.05（行）で同じ。"""
    right = _text(RIGHT)
    assert "&spi0" in right and "&spi1 " not in right and "&i2c0" not in right
    assert not re.search(r"&xiao_spi\s*\{[^}]*trackball", right)
    for side in ("left", "right"):
        assert disabled(OVERLAY[side].read_text(), "xiao_i2c"), side


def test_the_trackball_reaches_the_central_through_input_split():
    """ZMK の決まった書き方: input-split を両方に置き、右は device に本物のセンサー、左は listener を okay に。"""
    dtsi = _text(DTSI)
    split = _block(dtsi, r"trackball_split\s*:\s*trackball_split@0")
    assert re.search(r"compatible\s*=\s*\"zmk,input-split\"", split) and prop_int(split, "reg") == 0
    listener = _block(dtsi, r"trackball_listener\s*:\s*trackball_listener")
    assert re.search(r"device\s*=\s*<&trackball_split>", listener)
    assert re.search(r"status\s*=\s*\"disabled\"", listener)
    assert re.search(r"&trackball_split\s*\{[^}]*device\s*=\s*<&trackball>", _text(RIGHT))
    assert re.search(r"&trackball_listener\s*\{[^}]*status\s*=\s*\"okay\"", _text(LEFT))
    assert "&trackball_listener" not in _text(RIGHT)


# ---- キーマップ ----

def check_keymap(text, n_keys):
    layers = keymap_layers(text)
    assert layers, "レイヤーが読めない"
    bad = {k: len(v) for k, v in layers.items() if len(v) != n_keys}
    assert not bad, f"transform は {n_keys} 箇所: {bad}"
    return layers


def test_every_layer_has_one_binding_per_transform_entry():
    layers = check_keymap(KEYMAP.read_text(encoding="utf-8"), len(transform_rcs(TRANSFORM)))
    assert len(layers) == 10


def test_the_pod_keys_click_in_spec_order(project):
    """62〜64 個目は POD_KEYS の順（左・右・中クリック）。ふだんの 2 面とも。"""
    want = {"左": "LCLK", "右": "RCLK", "中": "MCLK"}
    order = [want[label[0]] for label, _ in project.spec.POD_KEYS]
    layers = keymap_layers(KEYMAP.read_text(encoding="utf-8"))
    for name in ("base_mac", "base_win"):
        tail = layers[name][-3:]
        assert [b.split()[-1] for b in tail] == order, (name, tail)


def test_recovery_keys_are_in_the_keymap():
    """ケースを開けずに復旧できるように（docs/knowledge/zmk-and-xiao.md）。"""
    text = _text(KEYMAP) + _text(SHIELD / "hhkb_tented-behaviors.dtsi")
    assert "BT_CLR" in text
    # &bootloader は押した側で効く。左右それぞれに 1 つ（SYS 面の左の Esc・右の 6 の位置）
    sys_ = keymap_layers(KEYMAP.read_text(encoding="utf-8"))["sys"]
    assert sys_[0] == "&bootloader" and sys_[27] == "&bootloader"


def test_the_scroll_layer_turns_the_ball_into_a_wheel():
    km = _text(KEYMAP)
    n = int(re.search(r"#define\s+SCROLL\s+(\d+)", KEYMAP.read_text()).group(1))
    assert list(keymap_layers(KEYMAP.read_text())).index("scroll") == n
    body = _block(km, r"&trackball_listener")
    child = _block(body, r"scroll")
    assert re.search(r"layers\s*=\s*<SCROLL>", child)
    assert "&zip_xy_to_scroll_mapper" in child


def test_broken_keymap_is_caught():
    text = KEYMAP.read_text(encoding="utf-8")
    bad = text.replace("&mkp LCLK  &rclk_scrl SCROLL RCLK  &mkp MCLK", "&mkp LCLK  &mkp MCLK", 1)
    assert bad != text
    with pytest.raises(AssertionError):
        check_keymap(bad, 64)
    # マクロの bindings はレイヤーと数えない（数えると嘘の赤が出る）
    assert "rclk_scrl" not in keymap_layers(text) and "bt_to" not in keymap_layers(text)
