"""监控引擎：比对快照 → 生成变更事件。"""
from __future__ import annotations

import time
from typing import Any


def _diff_sets(old: set[str], new: set[str]) -> tuple[list[str], list[str], list[str]]:
    added = [x for x in new if x not in old]
    removed = [x for x in old if x not in new]
    kept = [x for x in new if x in old]
    return added, removed, kept


def watch_netease(store, target: dict, data: dict,
                  anomalies: list[str] | None = None) -> list[dict]:
    """歌单增删比对 + 关注/粉丝数比对。返回事件列表。

    anomalies: 传入列表时，采集降级（空列表/空歌单集合）的原因会追加进去，
    由调用方写进 run_log 的 message 并标 warn。不传则静默忽略。

    为什么要有降级判定
    ----------------
    上游风控/未登录时，曲目接口常常不报错、直接返回空数组。旧逻辑会认为
    "101 首全被删了"，一次性写出上百条 track_removed 并覆盖基线；下一轮
    恢复后又全部变成 track_added —— 这就是历史上有过的「假事件风暴」。
    现在的约定：**旧基线非空而本轮为空** → 视为采集异常，不生成事件、
    也不覆盖基线（基线只在本轮真的拿到数据时才前进）。
    """
    target_key = f"netease:{target['id']}"
    opts = target.get("options") or {}
    watch = opts.get("watch_playlists", "all")
    ignore_empty = opts.get("ignore_empty", True)
    notes = anomalies if anomalies is not None else []

    events: list[dict] = []
    playlists = data.get("playlists") or []
    seen_playlist_ids = {p["id"] for p in playlists}

    # 关注数 / 粉丝数：对方设隐私时列表读不到，但数字仍然可读，
    # 所以走数值型比对，和微博/抖音一致。
    events.extend(watch_counts(store, target, data,
                               metrics=["followers", "following"]))
    # 记录真实人数，报告里展示（隐私用户也能看到正确数字）。
    # 只有真的读到数字才落快照：旧代码用 `or 0`，一次读取失败就会写入 0，
    # 卡片上闪一下 0 再弹回去，看起来像"粉丝清零"。
    account_detail = {"nickname": data.get("nickname")}
    if data.get("avatar"):
        account_detail["avatar"] = data["avatar"]
    if data.get("following") is not None:
        store.add_snapshot(target_key, "netease", "__account__", "following_total",
                           int(data.get("following") or 0), account_detail)
    if data.get("followers") is not None:
        store.add_snapshot(target_key, "netease", "__account__", "followers_total",
                           int(data.get("followers") or 0), account_detail)

    # 歌单本身的增删
    known = store.last_snapshot(target_key, "__playlist_set__", "count")
    old_set = set((known or {}).get("detail", {}).get("ids", [])) if known else None

    for p in playlists:
        pid = p["id"]
        if watch != "all" and pid not in watch:
            continue
        ids = p.get("track_ids") or []
        if p.get("degraded"):
            # 采集器已自行标记本轮数据不可信（如接口 code!=200 被兜成空），
            # 一律不动基线、不出事件。
            notes.append(f"《{p.get('name') or pid}》{p.get('error') or '采集不完整'}")
            continue

        prev = store.last_snapshot(target_key, pid, "tracks")
        prev_ids = set(prev["detail"].get("track_ids", [])) if prev else None

        track_detail = {"name": p["name"], "track_ids": ids, "songs": p.get("songs") or {}}
        if p.get("cover"):
            track_detail["cover"] = p["cover"]

        if prev_ids is None:
            # 首次采集，只建基线，不产生事件
            store.add_snapshot(target_key, "netease", pid, "tracks", len(ids), track_detail)
            continue

        if ignore_empty and not ids and prev_ids:
            # 旧基线非空、本轮为空 → 采集降级。不生成 removed、不覆盖基线。
            notes.append(f"《{p.get('name') or pid}》曲目列表返回为空（疑似采集降级），已保留基线")
            continue

        if prev_ids != set(ids):
            added, removed, _ = _diff_sets(prev_ids, set(ids))
            songs = p.get("songs") or {}
            for sid in added:
                s = songs.get(sid, {})
                events.append({
                    "target_key": target_key, "platform": "netease", "scope": pid,
                    "scope_name": p["name"], "event_type": "track_added",
                    "item_type": "song", "item_id": sid, "item_name": s.get("name"),
                    "item_extra": {"artists": s.get("artists"), "album": s.get("album")},
                })
            for sid in removed:
                s = songs.get(sid) or (prev["detail"].get("songs") or {}).get(sid) or {}
                events.append({
                    "target_key": target_key, "platform": "netease", "scope": pid,
                    "scope_name": p["name"], "event_type": "track_removed",
                    "item_type": "song", "item_id": sid, "item_name": s.get("name"),
                    "item_extra": {"artists": s.get("artists"), "album": s.get("album")},
                })
        # 歌曲变了没变都更新快照，保证歌单里的歌曲列表始终是最新的。
        # 注意：只有走到这里（数据可信）才写，降级分支在上面已 continue。
        store.add_snapshot(target_key, "netease", pid, "tracks", len(ids), track_detail)

    # 歌单集合增删
    if old_set is not None and old_set and not seen_playlist_ids:
        # 整个歌单列表返回空：多半是登录态/风控导致接口降级，
        # 既不能判"所有歌单都被删"，也不能拿空集合覆盖基线。
        notes.append(f"歌单列表返回为空（原有 {len(old_set)} 个），已保留基线")
    else:
        if old_set is not None:
            new_set = seen_playlist_ids
            names = {p["id"]: p["name"] for p in playlists}
            for pid in [x for x in new_set if x not in old_set]:
                events.append({
                    "target_key": target_key, "platform": "netease", "scope": "__playlist_set__",
                    "event_type": "playlist_added", "item_type": "playlist",
                    "item_id": pid, "item_name": names.get(pid),
                })
            for pid in [x for x in old_set if x not in new_set]:
                events.append({
                    "target_key": target_key, "platform": "netease", "scope": "__playlist_set__",
                    "event_type": "playlist_removed", "item_type": "playlist",
                    "item_id": pid, "item_name": None,
                })
        store.add_snapshot(target_key, "netease", "__playlist_set__", "count",
                           len(seen_playlist_ids),
                           {"ids": sorted(seen_playlist_ids),
                            "names": {p["id"]: p["name"] for p in playlists}})
    return events


# 各平台"发布内容数"指标：即使 config 的 metrics 没配，也自动采集，
# 这样卡片能直接显示发了多少条内容，且不产生额外的上游接口请求。
_CONTENT_METRIC = {"weibo": "posts", "douyin": "works", "xiaohongshu": "notes"}
# 内容数指标只做数值快照，不产生 count_up/down 事件（避免污染粉丝变动统计）。
_CONTENT_METRICS = set(_CONTENT_METRIC.values())


def watch_counts(store, target: dict, data: dict, metrics: list[str] | None = None) -> list[dict]:
    """粉丝/关注等数值型指标比对，适用于微博/抖音/小红书。"""
    platform = data["kind"]
    target_key = f"{platform}:{target['id']}"
    metrics = metrics or (target.get("options") or {}).get("metrics") or ["followers", "following"]

    # 自动补充发布内容数（ posts / works / notes ），不改动用户 config
    content_metric = _CONTENT_METRIC.get(platform)
    if content_metric and content_metric not in metrics and data.get(content_metric) is not None:
        metrics = list(metrics) + [content_metric]

    events: list[dict] = []
    account_detail = {"nickname": data.get("nickname")}
    if data.get("avatar"):
        account_detail["avatar"] = data["avatar"]
    # 最近发布内容的完整结构（正文/配图/评论/互动数）。
    # 只写进「内容数」那一条快照：原先 followers/following/posts 三条都带
    # 同一份 recent_posts，一轮采集就把同一份 4KB 数据重复落库 3 遍。
    recent = data.get("recent_posts")
    content_metric = _CONTENT_METRIC.get(platform)
    detailed_metric = content_metric if (content_metric and recent) else None
    for metric in metrics:
        val = data.get(metric)
        if val is None:
            continue
        prev = store.last_snapshot(target_key, "__account__", metric)
        detail = account_detail
        if recent and (metric == detailed_metric or
                       (detailed_metric is None and metric == metrics[0])):
            detail = {**account_detail, "recent_posts": recent}
        store.add_snapshot(target_key, platform, "__account__", metric, int(val), detail)

        # 内容数不生成变更事件，避免和粉丝/关注变动混在一起
        if metric in _CONTENT_METRICS:
            continue
        if prev is None:
            continue
        delta = int(val) - int(prev["value"])
        if delta == 0:
            continue
        events.append({
            "target_key": target_key, "platform": platform, "scope": "__account__",
            "scope_name": data.get("nickname"),
            "event_type": "count_up" if delta > 0 else "count_down",
            "item_type": "count", "item_id": metric, "item_name": _metric_label(metric),
            "item_extra": {"before": prev["value"], "after": int(val)},
            "delta": delta,
        })
    return events


def watch_people(store, target: dict, kind: str, data: dict) -> list[dict]:
    """关注/粉丝列表比对 —— 精确到人。

    kind: "following"（该账号关注了谁）或 "followers"（谁关注了该账号）
    data: {"users": [{"id":..., "name":...}], "note":..., "complete":...}
    """
    platform = target["platform"]
    target_key = f"{platform}:{target['id']}"
    scope = "__following__" if kind == "following" else "__followers__"
    events: list[dict] = []

    prev = store.last_snapshot(target_key, scope, "people")
    old = {u["id"]: u.get("name") for u in (prev or {}).get("detail", {}).get("users", [])}
    new = {u["id"]: u.get("name") for u in data["users"]}

    added = [uid for uid in new if uid not in old]
    removed = [uid for uid in old if uid not in new]

    if prev is None:
        # 首次只建基线
        store.add_snapshot(target_key, platform, scope, "people", len(new),
                           {"users": data["users"], "note": data.get("note"),
                            "complete": data.get("complete")})
        return []

    for uid in added:
        events.append({
            "target_key": target_key, "platform": platform, "scope": scope,
            "scope_name": data.get("nickname"),
            "event_type": "person_follow_added" if kind == "following" else "person_fan_added",
            "item_type": "person", "item_id": uid, "item_name": new[uid],
            "item_extra": {"direction": kind, "note": data.get("note")},
        })
    for uid in removed:
        events.append({
            "target_key": target_key, "platform": platform, "scope": scope,
            "scope_name": data.get("nickname"),
            "event_type": "person_follow_removed" if kind == "following" else "person_fan_removed",
            "item_type": "person", "item_id": uid, "item_name": old[uid],
            "item_extra": {"direction": kind, "note": data.get("note")},
        })

    store.add_snapshot(target_key, platform, scope, "people", len(new),
                       {"users": data["users"], "note": data.get("note"),
                        "complete": data.get("complete")})
    return events


_METRIC_LABELS = {
    "followers": "粉丝数", "following": "关注数",
    "posts": "微博数", "works": "作品数", "likes": "获赞数", "notes": "笔记数",
}


def _metric_label(m: str) -> str:
    return _METRIC_LABELS.get(m, m)
