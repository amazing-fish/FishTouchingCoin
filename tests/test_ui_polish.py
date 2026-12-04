from types import SimpleNamespace

import pytest

from fishcoin.domain.meter import Status
from fishcoin.ui.menu import PopupMenu
from fishcoin.ui.overlay import Overlay


def _make_fake_overlay():
    scheduled: dict[str, tuple[int, object]] = {}
    alphas: list[float] = []
    texts: dict[str, str] = {}
    seq = 0

    class FakeRoot:
        def after(self, ms, cb):
            nonlocal seq
            seq += 1
            job = f"job-{seq}"
            scheduled[job] = (ms, cb)
            return job

        def after_cancel(self, job):
            scheduled.pop(job, None)

        def attributes(self, name, value):
            if name == "-alpha":
                alphas.append(value)

        def geometry(self, geom):
            pass

        def winfo_x(self):
            return 100

        def winfo_y(self):
            return 100

        def winfo_width(self):
            return 60

        def winfo_height(self):
            return 24

        def winfo_containing(self, x, y):
            return ov.canvas

        def withdraw(self):
            pass

    class FakeCanvas:
        def coords(self, *args):
            pass

        def itemconfigure(self, item, **kw):
            if "text" in kw:
                texts[item] = kw["text"]

    class FakeFont:
        def measure(self, text):
            return len(text) * 7

    ov = Overlay.__new__(Overlay)
    ov.root = FakeRoot()
    ov.canvas = FakeCanvas()
    ov.k = 1.0
    ov.f_label = FakeFont()
    ov.f_amount = FakeFont()
    ov.dot = "dot"
    ov.label = "label"
    ov.amount = "amount"
    ov.visible = True
    ov._hover = False
    ov._peek = False
    ov._state = None
    ov._last = None
    ov._size = None
    ov._right = 200
    ov._bottom = 200
    ov._drag = None
    ov._peek_job = None
    ov._hover_job = None
    return ov, scheduled, alphas, texts


def test_overlay_rest_peek_expand_and_leave_transitions():
    ov, scheduled, alphas, texts = _make_fake_overlay()
    ov.render(Status.IDLE_EARNING, 12.3456)
    assert alphas[-1] == pytest.approx(Overlay.REST_ALPHA)
    assert Overlay.REST_ALPHA < 0.5
    assert texts["label"] == ""

    # 进入窗口：同时挂起 0.4s 轻响应与 3s 展开计时器
    ov._on_enter(SimpleNamespace())
    delays = sorted(ms for ms, _ in scheduled.values())
    assert delays == [Overlay.HOVER_PEEK_DELAY_MS, Overlay.HOVER_DELAY_MS]

    # 满 0.4s：仅微提透明度（PEEK_ALPHA），不展开状态文字与 4 位小数
    peek_cb = scheduled.pop(ov._peek_job)[1]
    peek_cb()
    assert alphas[-1] == pytest.approx(Overlay.PEEK_ALPHA)
    assert not ov._hover
    assert texts["label"] == ""

    # 满 3s：展开状态文字，透明度升至 1.0
    hover_cb = scheduled.pop(ov._hover_job)[1]
    hover_cb()
    assert ov._hover
    assert alphas[-1] == pytest.approx(1.0)
    assert texts["label"] == "摸鱼中"

    # 移开：立即收起并恢复常态低透明度
    ov._on_leave(SimpleNamespace())
    assert not ov._hover and not ov._peek
    assert alphas[-1] == pytest.approx(Overlay.REST_ALPHA)
    assert texts["label"] == ""


def test_overlay_press_cancels_peek_and_release_restarts():
    ov, scheduled, alphas, _ = _make_fake_overlay()
    ov.render(Status.ACTIVE, 1.0)
    ov._on_enter(SimpleNamespace())
    scheduled.pop(ov._peek_job)[1]()
    assert alphas[-1] == pytest.approx(Overlay.PEEK_ALPHA)

    # 按下准备拖动：取消剩余悬停计时并回落至常态透明度
    ov._press(SimpleNamespace(x_root=110, y_root=110))
    assert not scheduled
    assert not ov._peek
    assert alphas[-1] == pytest.approx(Overlay.REST_ALPHA)

    # 松开且指针仍在窗口上：重新挂起两个计时器
    ov._release(SimpleNamespace(x_root=110, y_root=110))
    delays = sorted(ms for ms, _ in scheduled.values())
    assert delays == [Overlay.HOVER_PEEK_DELAY_MS, Overlay.HOVER_DELAY_MS]


def test_popup_menu_compact_dimensions():
    assert PopupMenu.WIDTH <= 140
    assert PopupMenu.ROW_H <= 26
    assert PopupMenu.PAD <= 4
