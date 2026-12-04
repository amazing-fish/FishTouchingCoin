import sys

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows-only")


def test_interpret_session_lock():
    from fishcoin.infra.windows import (
        WTS_SESSIONSTATE_LOCK,
        WTS_SESSIONSTATE_UNLOCK,
        WTSActive,
        interpret_session_lock,
    )

    assert interpret_session_lock(WTSActive, WTS_SESSIONSTATE_LOCK) is True
    assert interpret_session_lock(WTSActive, WTS_SESSIONSTATE_UNLOCK) is False
    assert interpret_session_lock(WTSActive, -1) is None
    # 非活跃会话（如 WTSDisconnected=4，远程桌面断开/切换用户）一律视为离开
    assert interpret_session_lock(4, WTS_SESSIONSTATE_UNLOCK) is True
    assert interpret_session_lock(4, -1) is True
