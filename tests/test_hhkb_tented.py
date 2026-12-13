"""hhkb_tented: 発注済みの HHKB の本体基板を変えずに使う、という前提の検査。

本体基板にかかわる値（配列・余白・基板の内側・ネジ・行列）が、HHKB の再現用の値
（tests/fixtures/hhkb_ref/spec.py。test_regression_hhkb.py が発注した基板の事実と
突き合わせている）と一致すること。**一致しなければ、手元の基板とケースが合わない。**
"""

import json

import pytest

from conftest import FIXTURES, ROOT
from foundry.layout import centered
from foundry.project import load

PROJECT = ROOT / "projects" / "hhkb_tented"
BOARD_VALUES = ("PLATE_MARGIN_X", "PLATE_MARGIN_Y", "CORNER_R", "PCB_INSET_X", "PCB_INSET_Y",
                "MOUNTS", "MATRIX_COLUMNS", "MATRIX_OVERRIDE", "SWITCH", "PIECES")


@pytest.fixture(scope="module")
def ours():
    return load(PROJECT)


@pytest.fixture(scope="module")
def ref(hhkb_ref):
    return load(hhkb_ref)


def test_the_layout_is_the_ordered_boards_layout(hhkb_ref):
    assert (PROJECT / "layout.json").read_bytes() == (hhkb_ref / "layout.json").read_bytes()


@pytest.mark.parametrize("name", BOARD_VALUES)
def test_board_values_are_the_hhkb_values(ours, ref, name):
    assert getattr(ours.spec, name) == getattr(ref.spec, name)


@pytest.mark.parametrize("piece", ["left", "right"])
def test_the_matrix_matches_the_ordered_board(ours, piece):
    """キーの位置と (row, col) を、発注した基板から抜き出した事実と比べる（外の事実）。"""
    real = json.loads((FIXTURES / "hhkb_boards.json").read_text())[piece]
    keys, rc = ours.matrix(piece)
    pos, _ = centered(keys)
    sw = {r: v for r, v in real.items() if r.startswith("SW") and r[2:].isdigit()}
    assert len(sw) == len(keys) >= 27
    for i, (x, y) in enumerate(pos):
        part = sw[f"SW{i + 1}"]
        # 基板の座標は Y 下向き。キー中心は Y 上向き
        assert abs(part["x"] - x) < 1e-3 and abs(part["y"] + y) < 1e-3, f"SW{i + 1}"
        r, c = rc[i]
        assert part["pads"]["1"] == f"COL{c}", f"SW{i + 1} の列"
