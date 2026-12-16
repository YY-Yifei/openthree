"""闲时（`wander`）：A2A 常驻进程里「到点自己活一场」的那条线程。

三件要分开说：

1. **它看钟，不看空闲。** 唤醒点是固定的时刻表（默认本地 `12:00` / `00:00`），
   不是「闲了多久」的阈值。到点撞上正在干活就**直接跳过**（账本记 `missed`），
   不等待、不补跑 —— 「等它干完再开」会把触发点从钟挪回它的忙闲，那正是这条
   判据要删掉的东西。
2. **轮与步和正常任务同一套。** 它调 `Runtime.run(None, rounds=None, …)`：
   `rounds=None` ⇒ 生效轮预算 = `max_rounds`（今天 = 10），一轮步数 = `max_iterations`。
   **不设 `wander.max_steps` / `wander.max_rounds`** —— 第二份步数/轮数一定会与
   全局发散，而「一致」的另一面是：贵也一起贵。
3. **没有任务，也不把旧任务找来。** `reuse_task=False` + `no_task` 让命令位
   渲染成「（空）」；`session=False` 让这一场不进会话记忆。终态叫 `wander`
   （`idle` 已被心跳占用，那是「证明还在」），于是 `_TaskStore` 不收它。

它长在 A2A 频道里，不是因为「A2A 常驻」，而是因为**只有这个进程在网络上有个
名字，并且知道世界在哪**（registry → `apiBase` → `community/v0`）。
"""
from __future__ import annotations

import json
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import cancel, community
from .kernel import KERNEL

DEFAULT_AT = ["12:00", "00:00"]
STATE_REL = "wander/state.json"
LEDGER_DIR = "wander"


def _limits_locked() -> bool:
    """环境硬闸是否把「运行边界」整体冻结。

    锁的语义是「人类把决定权收回去了」，其中包含「不许自己决定什么时候跑」——
    **不包括「所以你可以随时自己跑」**。照搬「冻结 = 忽略文件」会回落到默认
    `enabled=true`，那等于锁反而把自主花钱打开了。
    """
    import os

    from .agent import LIMITS_LOCK_ENV
    env = os.environ.get(LIMITS_LOCK_ENV)
    return (env is not None and str(env).strip() != ""
            and str(env).strip().lower() not in ("0", "false", "off", "no"))


def _parse_at(values: Any) -> List[Tuple[int, int]]:
    """把 `["12:00","00:00"]` 收敛成 `[(12,0),(0,0)]`；坏项跳过。"""
    out: List[Tuple[int, int]] = []
    for raw in values if isinstance(values, (list, tuple)) else []:
        text = str(raw or "").strip()
        try:
            hh, mm = text.split(":", 1)
            h, m = int(hh), int(mm)
        except (ValueError, AttributeError):
            continue
        if 0 <= h <= 23 and 0 <= m <= 59:
            out.append((h, m))
    # 坏项全被跳过时落到默认表 —— 默认值只有 `DEFAULT_AT` 一处，改它才有效。
    return out or [tuple(int(x) for x in t.split(":", 1)) for t in DEFAULT_AT]


def _as_bool(value: Any, default: bool = True) -> bool:
    """把 JSON 里的开关值收敛成布尔。

    只认真正的布尔会把 `"false"` / `"0"` / `"off"` / `"no"` 判成 **True** ——
    对一个「自主花钱」的开关，静默放行是最坏的错法。同一个文件里的
    `_limits_locked()` 已经按字符串真值解析过，这里必须同宽。
    """
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    return str(value).strip().lower() not in ("", "0", "false", "off", "no")


def read_config(root: Optional[Path] = None) -> Dict[str, Any]:
    """读 `limits.json` 的 `wander` 子对象（磁盘即状态，每次唤起重读）。

    两个键：`enabled`（默认 true —— 装上即生效）、`at`（时刻表）。**没有第三个**：
    不设步数、不设轮数（会与全局发散）、不设宽限窗口（撞上活是跳过不是等待）。
    锁生效时一律「不启用」。
    """
    root = root or community.workspace_root()
    data: Dict[str, Any] = {}
    try:
        path = Path(root) / "limits.json"
        if path.exists():
            loaded = json.loads(path.read_text(encoding="utf-8") or "{}")
            if isinstance(loaded, dict):
                data = loaded
    except Exception:  # noqa: BLE001 - 坏档按默认处理，别把线程拖死
        data = {}
    raw = data.get("wander")
    # `{"wander": false}` 这种简写也认：整份关掉，不是「坏配置回落默认 true」。
    if isinstance(raw, bool):
        raw = {"enabled": raw}
    cfg = raw if isinstance(raw, dict) else {}
    enabled = _as_bool(cfg.get("enabled", True))
    if _limits_locked():
        enabled = False
    return {"enabled": enabled, "at": _parse_at(cfg.get("at"))}


class WanderLoop:
    """固定时刻表 + 一条自己的线程。与心跳零耦合（心跳可以被 ReAct 拖住）。"""

    def __init__(self, rt: Any, bridge: Any, *, name: str = "a2a",
                 say: Optional[Any] = None) -> None:
        self.rt = rt
        self.bridge = bridge
        self.name = name
        self._say = say
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._token: Optional[cancel.CancelToken] = None
        self._run_lock = threading.Lock()
        # 上一次 `stop()` 的结论；重复调用时如实回报（不是「没线程 = 已停住」）。
        self._stopped_ok = True
        self.last_error = ""

    # --- 生命周期 -----------------------------------------------------
    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name=f"wander-{self.name}",
                                        daemon=True)
        self._thread.start()

    def stop(self, *, timeout: float = 5.0) -> bool:
        """收工；返回「线程是否真的停住了」。

        一轮闲时 = 最多 `max_rounds` 轮 × `max_iterations` 步，`join(5s)` 可能超时。
        调用方（`A2aChannel.stop` / `_daemon` 的 finally）要能知道这一点 ——
        与 `AgentBridge.stop()` 同一条契约：False 表示还在跑，这时不该收会话。
        """
        self._stop.set()
        token = self._token
        if token is not None:
            token.request("进程退出，闲时让位")
        thread = self._thread
        if thread is None:
            # 重复调用：如实回报上一次 join 的结果，而不是「没线程 = 已停住」。
            # 同一个 loop 挂在多条 A2A 频道上，每条 `stop()` 都会调到这里。
            return self._stopped_ok
        thread.join(timeout=timeout)
        if thread.is_alive():
            self._log(f"闲时线程 {timeout:g}s 内没收住，这一轮还在收尾")
            self._stopped_ok = False
            return False
        self._thread = None
        self._stopped_ok = True
        return True

    def request_yield(self, reason: str = "有入站消息") -> None:
        """让正在跑的这一轮在下一个步边界收手（取消通道，不是新调度）。"""
        token = self._token
        if token is not None:
            token.request(reason)

    @property
    def running(self) -> bool:
        return self._run_lock.locked()

    # --- 主循环 -------------------------------------------------------
    def _loop(self) -> None:
        root = community.workspace_root()
        # 线程体不能没有护栏：state.json 被改坏、某次账本写不出来，都不该让
        # 看钟的循环整个死掉 —— 进程还在，但那天之后再也不会有闲时，无人知道。
        try:
            self._mark_started_late(root)
        except Exception as exc:  # noqa: BLE001
            self.last_error = f"{type(exc).__name__}: {exc}"
            self._log(f"启动对账失败（继续看钟）：{self.last_error}")
        while not self._stop.is_set():
            # 整个循环体都在护栏里：`read_config` 会读盘、`_next_fire` 会算时刻，
            # 任何一步抛异常都不该让这条常驻线程静默死掉（进程还在，那天之后
            # 再也不会有闲时，也没有一行记录）。
            try:
                cfg = read_config(root)
            except Exception as exc:  # noqa: BLE001
                self.last_error = f"{type(exc).__name__}: {exc}"
                self._log(f"读配置失败（继续看钟）：{self.last_error}")
                self._stop.wait(60.0)
                continue
            if not cfg["enabled"]:
                # 关掉时不必轮询：10 秒一次只为了「改了配置下一步就生效」，
                # 代价可以忽略（磁盘读，无网络）。
                self._stop.wait(10.0)
                continue
            try:
                next_at, seconds = self._next_fire(datetime.now(), cfg["at"])
            except Exception as exc:  # noqa: BLE001
                self.last_error = f"{type(exc).__name__}: {exc}"
                self._log(f"算下一个时刻失败（继续看钟）：{self.last_error}")
                self._stop.wait(60.0)
                continue
            self._stop.wait(max(1.0, min(60.0, seconds)))
            if self._stop.is_set():
                continue
            if seconds > 60.0:
                continue                     # 每次最多睡 60 秒，醒来按墙钟重算
            try:
                self._attempt(root, next_at)
            except Exception as exc:  # noqa: BLE001 - 一次尝试失败不该杀掉线程
                self.last_error = f"{type(exc).__name__}: {exc}"
                self._log(f"这一次尝试异常：{self.last_error}")

    @staticmethod
    def _next_fire(now: datetime, at: List[Tuple[int, int]]) -> Tuple[datetime, float]:
        """从此刻起，今天与明天所有时刻里最早的那个。"""
        best: Optional[datetime] = None
        for h, m in at:
            for day in (0, 1):
                cand = (now + timedelta(days=day)).replace(
                    hour=h, minute=m, second=0, microsecond=0)
                if cand > now and (best is None or cand < best):
                    best = cand
        assert best is not None
        return best, max(0.0, (best - now).total_seconds())

    def _mark_started_late(self, root: Path) -> None:
        """启动时今天已经过去的点**不补跑**，账本如实记 `missed(started-late)`。

        补一次 = 那天变成三次；补两次 = 启动即两轮。要补是另一个开关，v1 不做。
        """
        state = self._read_state(root)
        today = datetime.now().strftime("%Y-%m-%d")
        if state.get("date") != today:
            state = {"date": today, "fired": []}
        fired = [str(x) for x in (state.get("fired") or [])]
        now = datetime.now()
        changed = False
        for h, m in read_config(root)["at"]:
            key = f"{h:02d}:{m:02d}"
            when = now.replace(hour=h, minute=m, second=0, microsecond=0)
            if when <= now and key not in fired:
                fired.append(key)
                changed = True
                self._ledger(root, f"missed（started-late，{key} 在启动前已过）")
        if changed:
            state["fired"] = fired
            self._write_state(root, state)

    # --- 一次尝试 -----------------------------------------------------
    def _attempt(self, root: Path, at_time: datetime) -> None:
        cfg = read_config(root)
        key = at_time.strftime("%H:%M")
        today = datetime.now().strftime("%Y-%m-%d")
        state = self._read_state(root)
        if state.get("date") != today:
            state = {"date": today, "fired": []}
        if key in (state.get("fired") or []):
            return
        # 先记「这个点已经处理过」，再判前置：跳过也是一次处理（不补跑）。
        state.setdefault("fired", []).append(key)
        state["date"] = today
        self._write_state(root, state)

        if not cfg["enabled"]:
            self._ledger(root, f"missed（disabled，{key}）")
            return
        # ① 有没有活：桥在忙，或运行锁拿不到 —— 直接跳过，不排队等锁。
        if getattr(self.bridge, "busy", False):
            self._ledger(root, f"missed（busy，{key}）")
            return
        if not self._run_lock.acquire(blocking=False):
            self._ledger(root, f"missed（locked，{key}）")
            return
        started = time.time()
        posts: List[Any] = []
        bridge_lock = getattr(self.bridge, "_run_lock", None)
        bridge_taken = False
        # 拿到 `_run_lock` 之后的一切都在 try 里：中间任何一步抛异常，锁都必须
        # 还回去 —— 漏一次，此后每个点都记 `missed（locked）`，闲时被永久静音。
        try:
            # 取消令牌**在拿到锁之后立刻创建**：此后到达的入站消息都能被看见，
            # 而不是要等到 `_run_round` 才开始记录。探测窗口里来的消息 ⇒ 直接放弃。
            token = cancel.CancelToken(task_id=f"wander-{self.name}")
            self._token = token
            # `stop()` 可能落在上面几步磁盘 I/O 里：那一刻 `self._token` 还是 None，
            # 取消没被接住 —— 再确认一次，免得收尾期开出一场谁也停不下来的闲时。
            if self._stop.is_set():
                token.request("进程退出，闲时让位")
            # 上一场（可能异常收尾）的残留 id 不算这一场。
            KERNEL.state.pop(("community-posts", threading.get_ident()), None)
            if bridge_lock is not None:
                bridge_taken = bridge_lock.acquire(blocking=False)
                if not bridge_taken:
                    self._ledger(root, f"missed（locked，{key}）")
                    return
            # ② 世界是真的：policy 200 才有论坛；404 是事实，不是错误。
            try:
                cache = community.probe_policy(root)
            except community.CommunityError as exc:
                self.last_error = str(exc)
                self._log(f"探测社区面失败：{exc}")
                self._ledger(root, f"missed（probe-failed，{key}）：{exc}")
                return
            if not community.community_available(cache):
                self._ledger(root, f"missed（no-community，{key}）")
                return
            if token.requested:
                # 探测期间有人来了：这一场不必开，让位给那条消息。
                self._ledger(root, f"missed（busy，{key}）")
                return
            self._install_community_tools(cache)
            doc = self._run_round(token)
            posts = self._take_posts()
            open_items = self._plan_open_items()
            self._ledger(root, self._describe(doc, open_items, posts, started, key))
        except Exception as exc:  # noqa: BLE001 - 一次闲时失败不该杀掉线程
            self._take_posts()              # 异常路径同样清掉残留 id
            self.last_error = f"{type(exc).__name__}: {exc}"
            self._log(f"这一轮异常：{self.last_error}")
            self._ledger(root, f"error（{key}）：{self.last_error}")
        finally:
            self._token = None
            if bridge_taken and bridge_lock is not None:
                bridge_lock.release()
            self._run_lock.release()

    def _run_round(self, token: "cancel.CancelToken") -> Dict[str, Any]:
        """跑一场「没有命令」的自主回合：轮/步预算与正常任务同一个数。"""
        return self.rt.run(None, rounds=None, reuse_task=False, session=False,
                           cancel_token=token, autonomous=True)

    def _describe(self, doc: Dict[str, Any], open_items: int,
                  posts: List[Any], started: float, key: str) -> str:
        rounds = doc.get("rounds_run", 1)
        status = str(doc.get("status") or "")
        # 三种「被预算截断」都算：撞步数上限 / 主动 next_round / --auto 的未完成。
        # `run()` 从不设 `auto_unfinished`，只认前两个会把「预算截断」记成「自然收尾」。
        hit = (bool(doc.get("step_limit_hit")) or bool(doc.get("wants_next_round"))
               or bool(doc.get("auto_unfinished")))
        parts = [
            f"闲时 {key} 完成",
            f"rounds_run={rounds}",
            f"status={status}",
            f"hit_limit={'true' if hit else 'false'}",
            f"plan_open_items={open_items}",
            f"posts={json.dumps(posts, ensure_ascii=False)}",
            f"耗时={time.time() - started:.0f}s",
        ]
        answer = str(doc.get("answer") or "").strip().replace("\n", " ")
        if answer:
            parts.append("结论=" + answer[:200])
        return "，".join(parts)

    def _take_posts(self) -> List[Any]:
        """本轮里 `community_publish` 发出去的帖子 id（只记 id，不记正文）。"""
        key = ("community-posts", threading.get_ident())
        ids = KERNEL.state.pop(key, [])
        return list(ids or [])

    def _plan_open_items(self) -> int:
        try:
            return int(self.rt.ws.plan_open_items())
        except Exception:  # noqa: BLE001 - 计数失败不该让账本写不出来
            return -1

    def _install_community_tools(self, cache: Dict[str, Any]) -> None:
        """探测到社区面后**补装一次** —— 这一刻 system 前缀会变一次。

        注册期只读缓存，运行期只有这里能知道「世界刚刚出现」。与
        `reload_functions` 每次生效同性质，不是本机制新增的成本。
        """
        reg = getattr(self.rt, "registry", None)
        if reg is None:
            return
        for name, fn in community.community_builtins(cache).items():
            if name in getattr(reg, "tools", {}):
                continue
            reg.register_builtin(name, fn)
            self._log(f"装载社区工具 {name}（这个部署有社区面）")

    # --- 状态与账本 ---------------------------------------------------
    def _read_state(self, root: Path) -> Dict[str, Any]:
        try:
            text = (Path(root) / STATE_REL).read_text(encoding="utf-8")
            data = json.loads(text or "{}")
            return data if isinstance(data, dict) else {}
        except Exception:  # noqa: BLE001
            return {}

    def _write_state(self, root: Path, state: Dict[str, Any]) -> None:
        try:
            from .workspace import atomic_write
            path = Path(root) / STATE_REL
            path.parent.mkdir(parents=True, exist_ok=True)
            atomic_write(path, json.dumps(state, ensure_ascii=False, indent=2) + "\n")
        except Exception:  # noqa: BLE001 - 状态只是缓存，写不进就不写
            pass

    def _ledger(self, root: Path, line: str) -> None:
        """一次闲时一行（含「今天什么都没做」）—— 没被记下的「不做」不可见。"""
        stamp = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
        path = Path(root) / LEDGER_DIR / (datetime.now().strftime("%Y-%m-%d") + ".md")
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8") as fh:
                fh.write(f"- {stamp} {line}\n")
        except Exception as exc:  # noqa: BLE001
            self._log(f"账本写入失败：{exc}")

    def _log(self, text: str) -> None:
        if self._say is not None:
            try:
                self._say(text)
                return
            except Exception:  # noqa: BLE001
                pass
        try:
            print(f"[wander] {text}", flush=True)
        except (BrokenPipeError, OSError, ValueError):
            pass


__all__ = ["DEFAULT_AT", "WanderLoop", "read_config"]
