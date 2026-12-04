from datetime import date, datetime, time, timedelta

import pytest

from fishcoin.domain.ledger import DayRecord, Ledger
from fishcoin.domain.meter import MAX_DELTA_S, Meter, Sample, Status
from fishcoin.domain.schedule import Phase, phase_at, rate_on
from fishcoin.domain.settings import Settings, parse_hhmm

S = Settings()  # 默认：09:00-18:00，午休 12:00-14:00，阈值 3s，锁屏 30min，周末 x2
MON = date(2026, 4, 13)
SAT = date(2026, 4, 18)


def at(day: date, hh: int, mm: int = 0, ss: int = 0) -> datetime:
    return datetime.combine(day, time(hh, mm, ss))


def run(meter: Meter, day: date, hh: int, mm: int, seconds: int, *, idle=10.0, locked=False, paused=False,
        mono0=1000.0):
    """从 hh:mm 开始每秒一个 tick，共 seconds 秒；返回最后状态。"""
    status = None
    start = at(day, hh, mm)
    for i in range(seconds + 1):
        now = start + timedelta(seconds=i)
        status = meter.tick(Sample(now=now, mono=mono0 + i, idle_s=idle, locked=locked, paused=paused))
    return status


# ---------- settings ----------

def test_base_rate():
    assert S.base_rate == pytest.approx(20000 / 21.75 / (8 * 3600))


def test_settings_roundtrip_and_defaults_for_missing_keys():
    s = Settings(monthly_salary=30000, work_end=time(19, 30))
    assert Settings.from_dict(s.to_dict()) == s
    assert Settings.from_dict({"monthly_salary": 1}) == Settings(monthly_salary=1.0)


@pytest.mark.parametrize("patch, msg", [
    ({"monthly_salary": 0}, "月薪"),
    ({"lunch_start": "14:00", "lunch_end": "12:00"}, "午休开始必须早于"),
    ({"work_end": "13:00"}, "午休结束"),
    ({"lunch_start": "08:00"}, "上班"),
    ({"idle_grace_min": -1}, "空闲带薪上限"),
    ({"weekend_multiplier": "abc"}, "不是数字"),
])
def test_settings_validation(patch, msg):
    with pytest.raises(ValueError, match=msg):
        Settings.from_dict(patch)


@pytest.mark.parametrize("text", ["9:00x", "24:00", "12:60", "1200", "12:5"])
def test_parse_hhmm_rejects(text):
    with pytest.raises(ValueError):
        parse_hhmm(text)


# ---------- schedule ----------

@pytest.mark.parametrize("hh, mm, phase", [
    (8, 59, Phase.BEFORE_WORK),
    (9, 0, Phase.WORKING),
    (11, 59, Phase.WORKING),
    (12, 0, Phase.LUNCH),
    (13, 59, Phase.LUNCH),
    (14, 0, Phase.WORKING),
    (17, 59, Phase.WORKING),
    (18, 0, Phase.OFF_WORK),
    (23, 59, Phase.OFF_WORK),
])
def test_phase_boundaries(hh, mm, phase):
    assert phase_at(S, at(MON, hh, mm)) is phase


def test_weekend_rate():
    assert rate_on(S, SAT) == pytest.approx(S.base_rate * 2)
    assert rate_on(S, MON) == pytest.approx(S.base_rate)


# ---------- meter ----------

def test_idle_earns_active_does_not():
    m = Meter(S, Ledger())
    assert run(m, MON, 10, 0, 100, idle=10) is Status.IDLE_EARNING
    assert m.ledger.get(MON).money == pytest.approx(S.base_rate * 100)
    before = m.ledger.get(MON).money
    assert run(m, MON, 10, 5, 50, idle=0, mono0=2000) is Status.ACTIVE
    # 跨 mono0 的第一个 tick 被 MAX_DELTA_S 钳制，但 ACTIVE 不计费
    assert m.ledger.get(MON).money == pytest.approx(before)


def test_delta_is_clamped_after_sleep():
    m = Meter(S, Ledger())
    m.tick(Sample(at(MON, 10), 0.0, 10, False))
    m.tick(Sample(at(MON, 11), 3600.0, 10, False))  # 休眠一小时
    assert m.ledger.get(MON).money == pytest.approx(S.base_rate * MAX_DELTA_S)


def test_no_earning_outside_working_hours():
    for hh, status in [(8, Status.BEFORE_WORK), (12, Status.LUNCH), (19, Status.OFF_WORK)]:
        m = Meter(S, Ledger())
        assert run(m, MON, hh, 30, 60) is status
        assert m.ledger.get(MON).money == 0


def test_paused_does_not_earn():
    m = Meter(S, Ledger())
    assert run(m, MON, 10, 0, 60, paused=True) is Status.PAUSED
    assert m.ledger.get(MON).money == 0


def test_lock_grace_then_over():
    m = Meter(S, Ledger())
    grace = int(S.lock_grace_s)
    assert run(m, MON, 10, 0, grace, locked=True) is Status.LOCK_EARNING
    assert m.ledger.get(MON).money == pytest.approx(S.base_rate * grace)
    assert run(m, MON, 10, 30, 600, locked=True, mono0=1000 + grace + 1) is Status.LOCK_OVER
    # 超时后不再计费：总额恰为 grace 秒
    assert m.ledger.get(MON).money == pytest.approx(S.base_rate * grace)


def test_lock_timer_spans_lunch():
    """11:50 锁屏到午休后，14:00 不应重新获得 30 分钟带薪。"""
    m = Meter(S, Ledger())
    run(m, MON, 11, 50, 600, locked=True)  # 11:50-12:00 带薪
    # 午休 2 小时仍锁屏（mono 连续）
    run(m, MON, 12, 0, 7199, locked=True, mono0=1601)
    assert run(m, MON, 14, 0, 10, locked=True, mono0=8801) is Status.LOCK_OVER


def test_unlock_resets_lock_timer():
    m = Meter(S, Ledger())
    run(m, MON, 10, 0, 3600, locked=True)
    run(m, MON, 11, 0, 1, locked=False, mono0=4601)
    assert run(m, MON, 11, 1, 10, locked=True, mono0=4700) is Status.LOCK_EARNING


def test_unknown_lock_falls_back_to_idle():
    m = Meter(S, Ledger())
    assert run(m, MON, 10, 0, 10, idle=10, locked=None) is Status.UNKNOWN_EARNING
    assert run(m, MON, 10, 1, 10, idle=0, locked=None, mono0=2000) is Status.ACTIVE


def test_unlocked_idle_caps_at_one_hour():
    """未锁屏但长时间无人操作，超过空闲带薪上限（默认 1 小时）后停止计费。"""
    m = Meter(S, Ledger())
    idle_cap = int(S.idle_grace_s)
    assert idle_cap == 3600
    start = at(MON, 10, 0)
    # 0s..idle_cap：从阈值开始计费；超过 1 小时后进入 LOCK_OVER 不再计费
    for i in range(idle_cap + 600 + 1):
        status = m.tick(Sample(now=start + timedelta(seconds=i), mono=1000.0 + i, idle_s=float(i), locked=False))
    assert status is Status.LOCK_OVER
    expected_s = idle_cap - int(S.idle_threshold_s) + 1
    assert m.ledger.get(MON).money == pytest.approx(S.base_rate * expected_s)


@pytest.mark.parametrize("locked", [False, None, True])
def test_unattended_sunday_earns_nothing(locked):
    """周日人不在（前一天起已连续无操作超过 1 小时），无论锁屏/未锁屏/未知，全天都不应计费。"""
    sun = date(2026, 4, 19)
    m = Meter(S, Ledger())
    # 模拟上午 09:00 与下午 14:00 各采样若干分钟，idle_s 均已远超 1 小时
    assert run(m, sun, 9, 0, 120, idle=36000.0, locked=locked, mono0=1000.0) is Status.LOCK_OVER
    assert run(m, sun, 14, 0, 120, idle=54000.0, locked=locked, mono0=19000.0) is Status.LOCK_OVER
    assert m.ledger.get(sun).money == 0.0


def test_unknown_lock_caps_at_one_hour():
    m = Meter(S, Ledger())
    assert run(m, MON, 10, 0, 10, idle=S.idle_grace_s, locked=None) is Status.UNKNOWN_EARNING
    assert run(m, MON, 10, 1, 60, idle=S.idle_grace_s + 1, locked=None, mono0=2000.0) is Status.LOCK_OVER


def test_transient_unknown_does_not_reset_lock_timer():
    """锁屏期间偶发查询返回 None，不应清空已累计的锁屏计时（仍按 30 分钟止损）。"""
    m = Meter(S, Ledger())
    run(m, MON, 10, 0, 1200, idle=10, locked=True, mono0=1000.0)  # 锁屏 20min
    run(m, MON, 10, 20, 5, idle=10, locked=None, mono0=2201.0)  # 短暂未知 5s
    assert run(m, MON, 10, 20, 900, idle=10, locked=True, mono0=2207.0) is Status.LOCK_OVER


def test_lock_keeps_30min_and_total_no_input_caps_at_one_hour():
    """锁屏保留 30 分钟独立上限；先空闲 50 分钟再自动锁屏，连续无操作满 1 小时也停止计费。"""
    m = Meter(S, Ledger())
    start = at(MON, 9, 0)
    for i in range(3000):  # 0..2999s（50min）未锁屏空闲
        m.tick(Sample(now=start + timedelta(seconds=i), mono=1000.0 + i, idle_s=float(i), locked=False))
    for i in range(3000, 4200):  # 50min 起锁屏，满 60min（3600s）即超总上限
        status = m.tick(Sample(now=start + timedelta(seconds=i), mono=1000.0 + i, idle_s=float(i), locked=True))
    assert status is Status.LOCK_OVER
    expected_s = int(S.idle_grace_s) - int(S.idle_threshold_s) + 1
    assert m.ledger.get(MON).money == pytest.approx(S.base_rate * expected_s)


def test_zero_grace_caps_respect_each_limit():
    s_no_lock = Settings(lock_grace_min=0.0, idle_grace_min=60.0)
    m = Meter(s_no_lock, Ledger())
    assert run(m, MON, 10, 0, 60, idle=0.0, locked=True) is Status.LOCK_OVER
    assert m.ledger.get(MON).money == 0.0
    assert run(m, MON, 10, 2, 10, idle=10.0, locked=False, mono0=2000.0) is Status.IDLE_EARNING

    s_no_idle = Settings(lock_grace_min=30.0, idle_grace_min=0.0)
    m2 = Meter(s_no_idle, Ledger())
    assert run(m2, MON, 10, 0, 60, idle=10.0, locked=False) is Status.LOCK_OVER
    assert m2.ledger.get(MON).money == 0.0
    assert run(m2, MON, 10, 2, 10, idle=0.0, locked=True, mono0=2000.0) is Status.LOCK_EARNING


def test_weekend_multiplier_applies():
    m = Meter(S, Ledger())
    run(m, SAT, 10, 0, 100)
    assert m.ledger.get(SAT).money == pytest.approx(S.base_rate * 2 * 100)


def test_midnight_rollover_books_to_new_day():
    m = Meter(S, Ledger())
    m.ledger.add(MON, 5.0)
    tue = date(2026, 4, 14)
    m.tick(Sample(at(MON, 23, 59, 59), 0.0, 0, False))
    m.tick(Sample(at(tue, 0, 0, 0), 1.0, 0, False))
    assert m.ledger.get(MON).money == 5.0
    assert m.ledger.get(tue).money == 0.0


def test_after_work_usage_recorded_only_when_active():
    m = Meter(S, Ledger())
    run(m, MON, 20, 15, 1, idle=0)
    assert m.ledger.get(MON).last_after_work == "20:15"
    run(m, MON, 21, 0, 1, idle=10, mono0=5000)  # 空闲不更新
    run(m, MON, 21, 30, 1, idle=0, locked=True, mono0=6000)  # 锁屏不更新
    assert m.ledger.get(MON).last_after_work == "20:15"


def test_reset_today_after_work_end_is_consistent():
    """旧版问题：18:00 日结后重置，历史仍是旧值。新模型只有一份数据。"""
    m = Meter(S, Ledger())
    run(m, MON, 17, 58, 60)
    m.ledger.reset(MON)
    assert m.ledger.get(MON).money == 0
    assert m.ledger.to_dict()["days"][MON.isoformat()]["money"] == 0


# ---------- ledger ----------

def test_ledger_roundtrip_recent_prune():
    lg = Ledger({MON: DayRecord(1.5, "19:02"), SAT: DayRecord(2.0)})
    assert Ledger.from_dict(lg.to_dict()).to_dict() == lg.to_dict()
    recent = lg.recent(SAT, 7)
    assert [d for d, _ in recent][0] == date(2026, 4, 12) and recent[-1][0] == SAT
    assert lg.total(MON, SAT) == pytest.approx(3.5)
    lg.prune(SAT, 3)
    assert lg.get(MON).money == 0 and lg.get(SAT).money == 2.0


def test_ledger_rejects_unknown_schema():
    with pytest.raises(ValueError):
        Ledger.from_dict({"schema": 99, "days": {}})
