# hhkb_tented の足跡

## hhkb_tented.pretty/XIAO-nRF52840-Plus-SMD.kicad_mod

出典: Seeed Studio 公式 <https://files.seeedstudio.com/wiki/XIAO-KiCad-Library/New_XIAO_Series_Footprints.zip>
（2026-12-13 取得・**無改変**）。

パッド番号 → 端子は、Seeed の XIAO nRF52840 Plus v1.1 の基板
（<https://files.seeedstudio.com/wiki/XIAO-BLE/Seeed_Studio_XIAO_nRF52840_Plus_SCH_PCB_v1.1.zip>）の
ネットと突き合わせて確かめた（2026-12-13）:

| パッド | 位置（足跡の原点から） | 端子 |
|---|---|---|
| 1〜7 | y −8.255・x +7.62 → −7.62 | D0〜D6 |
| 8〜14 | y +8.255・x −7.62 → +7.62 | D7・D8・D9・D10・3V3・GND・5V |
| 15〜20 | y −8.655・x +6.35 → −6.35 | D11 (P0.15)・D12 (P0.19)・D13 (P1.01)・D14 (P0.09 NFC1)・D15 (P0.10 NFC2)・D16 (P0.31 電池の分圧) |
| 21〜23 | y +8.655・x −6.35 → −1.27 | D17 (P1.03)・D18 (P1.05)・D19 (P1.07) |
| 24〜29 | 裏の丸パッド | SWD・RESET・GND・BAT |

USB は足跡の +x、アンテナは −x の端。
