"""cckb-click の JLC の部品を、発注の直前に確かめ直す: 在庫・区分・単価（JLC の検索 API）と、実装の種類（部品ページの PCBA Type）。

    .venv/bin/python3 projects/cckb-click/tools/parts_check.py

`tools/kb cckb-click parts`（foundry.jlcpcb_lookup）は在庫・区分・単価まで。**Economic で載るか**は検索 API に無いので、
部品ページ https://jlcpcb.com/partdetail/<C 番号> の「PCBA Type」を読む。各行の頭に OK / NG。出力を捨てない。
読めなかったら NG（「たぶん大丈夫」にしない）。それでも最後は注文画面で見る（docs/order-steps.md）。
"""

import re
import subprocess
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))

from foundry.jlcpcb_lookup import classify, price_at, search  # noqa: E402
from foundry.project import load  # noqa: E402

BOARD = HERE.parent / "pcb" / "cckb-click_main.kicad_pcb"
BOARDS = 2                                     # JLC の実装は最小 2 枚


def quantities(board=BOARD):
    """1 枚ぶんの {LCSC の番号: 個数}。**発注する板に焼いてある番号を数える**（数をここに書くと、部品を足したとき古くなる）。"""
    return Counter(re.findall(r'\(property "LCSC[^"]*" "(C\d+)"', board.read_text()))


def pcba_type(code):
    for _ in range(3):                         # 頁は時々、中身の無いまま返る（2026-12-24 に見た）。3 回とも読めなければ None = NG
        r = subprocess.run(["curl", "-s", "-m", "60", "-A", "Mozilla/5.0", f"https://jlcpcb.com/partdetail/{code}"],
                           capture_output=True, text=True)
        m = re.search(r"PCBA Type(?:<[^>]*>|\s)*([A-Za-z ]+?)\s*<", r.stdout)
        if m:
            return m.group(1).strip()
    return None


def check(code, kind, n):
    """(よいか, 1 行の報告)。単価が読めないときも NG。"""
    rows = [c for c in search(code, 5) if c.get("componentCode") == code]
    if not rows:
        return False, f"NG {code}（{kind}）: 検索に出ない"
    c = rows[0]
    stock, price, pcba = c.get("stockCount") or 0, price_at(c, n), pcba_type(code)
    ok = stock >= n * 3 and price is not None and pcba is not None and "Economic" in pcba
    cost = f"${price} × {n} = ${price * n:.2f}" if price is not None else "単価が読めない"
    return ok, f"{'OK' if ok else 'NG'} {code} {c.get('componentModelEn')}（{kind}）: {classify(c)}・在庫 {stock:,}・{n} 個で {cost}・PCBA Type: {pcba}"


def main():
    spec = load(HERE.parent).spec
    names = {}
    for kind, part in sorted(spec.PARTS.items()):
        names.setdefault(part["lcsc"], kind)
    qty = quantities()
    if set(qty) != set(names):
        print(f"NG 板と spec.PARTS の品番が違う: {sorted(set(qty) ^ set(names))}")
        return 1
    with ThreadPoolExecutor(4) as ex:
        out = list(ex.map(lambda c: check(c, names[c], qty[c] * BOARDS), sorted(qty)))
    for _, line in out:
        print(line)
    bad = sum(not ok for ok, _ in out)
    print("NG" if bad else "OK", f"問題 {bad} 件（在庫が要る数の 3 倍未満・Economic で載らない・単価や種類が読めない）")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
