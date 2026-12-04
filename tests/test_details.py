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


def test_details_draw_includes_app_version():
    from datetime import date

    from fishcoin import APP_VERSION
    from fishcoin.domain.ledger import Ledger
    from fishcoin.domain.meter import Status
    from fishcoin.domain.settings import Settings
    from fishcoin.ui.details import DetailsWindow, Snapshot

    texts: list[tuple[float, float, str]] = []

    class FakeCanvas:
        def delete(self, *args):
            pass

        def create_polygon(self, *args, **kw):
            pass

        def create_rectangle(self, *args, **kw):
            pass

        def create_oval(self, *args, **kw):
            pass

        def create_line(self, *args, **kw):
            pass

        def create_text(self, x, y, *, text="", **kw):
            texts.append((x, y, text))

    class FakeFont:
        def measure(self, text):
            return len(text) * 8

    win = DetailsWindow.__new__(DetailsWindow)
    win.k = 1.0
    win.canvas = FakeCanvas()
    win.f = {k: FakeFont() for k in ("small", "body", "title", "hero", "stat", "bar")}

    lg = Ledger()
    today = date(2026, 4, 15)
    lg.add(today, 123.45)
    win._draw(Snapshot(today=today, status=Status.ACTIVE, settings=Settings(), ledger=lg))

    ver_items = [(x, y, t) for x, y, t in texts if t == APP_VERSION]
    assert len(ver_items) == 1
    x, y, _ = ver_items[0]
    assert 0 < x < DetailsWindow.W
    assert 0 < y < DetailsWindow.H
    assert all("时薪" not in t and "/小时" not in t for _, _, t in texts)

    # 周末保留无薪资信息的倍率提示，同样不暴露时薪
    texts.clear()
    sat = date(2026, 4, 18)
    win._draw(Snapshot(today=sat, status=Status.ACTIVE, settings=Settings(), ledger=lg))
    assert any("周末 ×2" in t for _, _, t in texts)
    assert all("时薪" not in t and "/小时" not in t for _, _, t in texts)
