"""巡检执行器：CLI、Web、调度器共用同一套逻辑。

把原来 cli.cmd_check 里的流程抽出来，返回结构化结果，
便于 Web 端渲染成 JSON，而不是解析终端输出。

并发模型（2026-12 加固）
-----------------------
以前只有一把阻塞锁：手动巡检和定时巡检撞车时，后来者会**排队等待**，
前一轮跑完紧接着再跑一整轮 —— 用户看到的是「点了立即巡检半天没反应，
然后连着跑两轮」，还会重复打上游、抬高风控风险。

现在改成「非阻塞抢占」：
- `run_check(..., wait=False)`（调度器 / 网页手动触发）抢不到锁立刻返回
  `{"ok": False, "busy": True, "busy_reason": ...}`，不排队、不假装在跑。
- `run_check(..., wait=True)`（CLI 单次执行）保留阻塞语义，交互上更直观。
- `current()` 统一暴露「谁在跑、跑了多久」，供 /api/state 与日志共用，
  避免 web / scheduler 各自维护一份 running 状态而互相打架。
"""
from __future__ import annotations

import threading
import time
from pathlib import Path

from .core.store import Store
from . import notify
from .platforms import browser as platforms

# 全局锁：调度器与手动触发可能同时到来，浏览器 profile 不能并发使用
_check_lock = threading.Lock()

#: 当前持锁的那一轮巡检的描述。只在持锁期间有意义。
_current: dict = {"channel": None, "started_at": 0, "target": None}
_current_lock = threading.Lock()


def need_browser(targets: list[dict]) -> bool:
    for t in targets:
        if t["platform"] != "netease":
            return True
        if "followers" in ((t.get("options") or {}).get("people") or []):
            return True
    return False


def _fmt_age(sec: float) -> str:
    sec = max(0, int(sec))
    if sec < 60:
        return f"{sec} 秒"
    if sec < 3600:
        return f"{sec // 60} 分钟"
    return f"{sec // 3600} 小时 {sec % 3600 // 60} 分"


def current() -> dict:
    """当前巡检状态快照（只读，无副作用）。"""
    with _current_lock:
        ch = _current.get("channel")
        started = int(_current.get("started_at") or 0)
        tgt = _current.get("target")
    running = _check_lock.locked()
    age = (time.time() - started) if (running and started) else 0
    return {
        "running": running,
        "channel": ch if running else None,
        "started_at": started if running else 0,
        "elapsed_seconds": int(age),
        "busy_reason": (f"已有一轮巡检在运行（{ch or '未知来源'}，已运行 {_fmt_age(age)}）"
                        if running else ""),
        "target": tgt,
    }


def busy_result(reason: str) -> dict:
    """抢不到锁时的统一返回。键名与成功结果并行，前端可只读 ok/busy。"""
    return {
        "ok": False,
        "busy": True,
        "skipped": True,
        "busy_reason": reason,
        "finished_at": int(time.time()),
        "duration_ms": 0,
        "total_events": 0,
        "results": [],
        "notify": {"skipped": True, "reason": "busy"},
    }


def run_check(cfg: dict, store: Store, target_filter: str | None = None,
              browser_factory=None, wait: bool = True, channel: str = "manual") -> dict:
    """跑一轮巡检。

    target_filter: 只跑名字或 id 匹配的目标
    browser_factory: 返回 Browser 上下文的工厂，默认用 cli.make_browser
    wait: 抢不到锁时是否等待。True=排队（CLI），False=直接返回 busy
    channel: 记入状态，用于 busy_reason 与日志（manual / scheduler / cli）
    """
    if browser_factory is None:
        from . import cli
        browser_factory = cli.make_browser

    targets = [t for t in (cfg.get("targets") or []) if t.get("enabled")]
    if target_filter:
        # 支持按 name / id / 精确 key（platform:id）过滤
        def _match(t):
            key = f"{t.get('platform')}:{t.get('id')}"
            return target_filter in (t.get("name"), t.get("id"), key)
        targets = [t for t in targets if _match(t)]

    started = time.time()
    if wait:
        _check_lock.acquire()
    elif not _check_lock.acquire(blocking=False):
        # 关键：不排队。让调用方明确知道「没跑」，而不是静默等待后连跑两轮。
        st = current()
        return busy_result(st.get("busy_reason") or "已有一轮巡检在运行")

    results: list[dict] = []
    total_events = 0
    with _current_lock:
        _current.update({
            "channel": channel,
            "started_at": int(started),
            "target": target_filter or None,
        })
    try:
        box: dict = {}
        try:
            if need_browser(targets):
                box["browser"] = browser_factory(
                    headless=cfg.get("browser_headless", True)).__enter__()
            for t in targets:
                from .cli import check_one
                status, msg, events = check_one(store, t, box)
                total_events += len(events)
                results.append({
                    "target": t.get("name") or t["id"],
                    "platform": t["platform"],
                    "id": t["id"],
                    "status": status,
                    "message": msg,
                    "events": events,
                })
        finally:
            if "browser" in box:
                try:
                    box["browser"].__exit__(None, None, None)
                except Exception:  # noqa: BLE001
                    pass
    finally:
        with _current_lock:
            _current.update({"channel": None, "started_at": 0, "target": None})
        _check_lock.release()

    result = {
        "ok": True,
        "busy": False,
        "finished_at": int(time.time()),
        "duration_ms": int((time.time() - started) * 1000),
        "total_events": total_events,
        "results": results,
    }
    # 通知失败不能影响巡检结果，dispatch 内部已吞掉所有异常。
    # 放在这里而不是调度器里，定时巡检、网页手动巡检都会自动推送。
    result["notify"] = notify.dispatch(cfg, results)
    return result


def check_is_running() -> bool:
    return _check_lock.locked()
