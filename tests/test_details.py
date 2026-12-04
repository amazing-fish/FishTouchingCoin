import pytest

from fishcoin.ui.details import bar_height, format_bar_label


def test_bar_height_is_strictly_proportional():
    max_h = 100.0
    max_v = 1000.0
    assert bar_height(1000.0, max_v, max_h) == pytest.approx(100.0)
    assert bar_height(500.0, max_v, max_h) == pytest.approx(50.0)
    assert bar_height(250.0, max_v, max_h) == pytest.approx(25.0)
    assert bar_height(100.0, max_v, max_h) == pytest.approx(10.0)
    assert bar_height(50.0, max_v, max_h) == pytest.approx(5.0)
    # 数值翻倍，柱高精确翻倍（不再被 bar_w=26 抬平）
    assert bar_height(200.0, max_v, max_h) == pytest.approx(2 * bar_height(100.0, max_v, max_h))


def test_bar_height_edges_and_visibility_floor():
    assert bar_height(0.0, 1000.0, 100.0) == 0.0
    assert bar_height(-5.0, 1000.0, 100.0) == 0.0
    assert bar_height(10.0, 0.0, 100.0) == 0.0
    assert bar_height(10.0, 100.0, 0.0) == 0.0
    # 极小正值保底 min_height 保持可见，而非放大到 43%
    assert bar_height(1.0, 1000.0, 100.0, min_height=2.0) == pytest.approx(2.0)


def test_format_bar_label():
    assert format_bar_label(1234.6) == "1,235"
    assert format_bar_label(1.0) == "1"
    assert format_bar_label(0.35) == "0.35"
    assert format_bar_label(0.004) == "<0.01"
