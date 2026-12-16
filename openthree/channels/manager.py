"""多频道管理器：按配置建实例、各开一条线程跑、出错只影响自己。

一条原则：**频道之间互不拖累**。扫码失败、token 过期、网络掉线 —— 都只让
`Status` 里那一行变红，别的频道照常收消息，控制台也照常可用。

`run()` 是阻塞的，所以每个频道一条守护线程；`stop()` 里逐个请求退出并等它收尾。
"""
from __future__ import annotations

import importlib
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, List, Optional, Sequence

from .base import Channel
from .config import ChannelConfig, ChannelsConfig, config_path, spec_for


class ChannelManagerError(RuntimeError):
    """没有任何可用频道 / 频道实现导入失败等「起不来」的情形。"""


@dataclass
class Status:
    """一个频道的运行时状态（`channel list` 与启动摘要都读它）。"""

    config: ChannelConfig
    channel: Optional[Channel] = None
    thread: Optional[threading.Thread] = None
    error: str = ""
    started_at: float = 0.0

    @property
    def alive(self) -> bool:
        return bool(self.thread and self.thread.is_alive())

    @property
    def state(self) -> str:
        if self.error:
            return f"✗ {self.error}"
        if self.thread is None:
            return "未启动"
        return "运行中" if self.alive else "已停止"

    def line(self) -> str:
        label = self.config.spec.label if self.config.spec else self.config.type
        return f"  {self.config.name:<16} {label:<18} {self.state}"


def instantiate(cfg: ChannelConfig, *, on_message, workspace_dir: Optional[Path],
                logger: Any = None) -> Channel:
    """按配置里的 `target` 字符串真去 import 并实例化频道。

    延迟 import 的好处：`openthree channel list` 不因为某个频道模块的 import
    失败而整条命令挂掉。
    """
    spec = spec_for(cfg.type)
    if spec is None:
        raise ChannelManagerError(f"频道 {cfg.name!r} 的类型 {cfg.type!r} 不受支持")
    module_name, _, class_name = spec.target.partition(":")
    module = importlib.import_module(module_name)
    cls = getattr(module, class_name, None)
    if not isinstance(cls, type) or not issubclass(cls, Channel):
        raise ChannelManagerError(f"{spec.target} 不是 Channel 子类")
    return cls(cfg.name, dict(cfg.options), on_message=on_message,
               logger=logger, workspace_dir=workspace_dir)


class ChannelManager:
    """一组频道 + 一个桥。"""

    def __init__(self, config: ChannelsConfig, *, bridge: Any,
                 workspace_dir: Optional[Path] = None,
                 echo: bool = True, only: Optional[List[str]] = None) -> None:
        self.config = config
        self.bridge = bridge
        self.workspace_dir = Path(workspace_dir) if workspace_dir else None
        self.echo = echo
        self.only = [n for n in (only or []) if n]
        self.statuses: List[Status] = []
        self.skipped: List[str] = []
        # 装配期要说给用户听的话（例如「命令行换掉了配置里的频道」）——
        # 由命令行打印，manager 自己不 print。
        self.notes: List[str] = []

    # --- 装配 ---------------------------------------------------------
    def build(self) -> "ChannelManager":
        """按配置实例化频道；缺字段 / 未知类型 / 导入失败 → 进 `skipped`。"""
        self.statuses = []
        self.skipped = []
        for cfg in self.config.channels:
            if self.only and cfg.name not in self.only:
                # 不静默跳过：`--only` 与「命令行明确要求某个频道」是可能冲突的，
                # 而冲突时最糟的结果是「服务看起来起来了，其实那个频道没起」。
                # 记进 skipped，调用方（cli 的 -A2A）据此报错。
                self.skipped.append(f"{cfg.name}：被 --only 排除")
                continue
            if not cfg.enabled:
                self.skipped.append(f"{cfg.name}：已停用（enabled: false）")
                continue
            missing = cfg.missing()
            if missing:
                self.skipped.append(f"{cfg.name}：缺 {', '.join(missing)}")
                continue
            channel = instantiate(
                cfg,
                on_message=self._make_handler(cfg),
                workspace_dir=self.workspace_dir,
            )
            self.statuses.append(Status(config=cfg, channel=channel))
        return self

    def _make_handler(self, cfg: ChannelConfig):
        """频道每收到一条消息，就排进桥的队列（立即返回，不阻塞收消息线程）。"""
        def handler(msg) -> None:
            channel = next((s.channel for s in self.statuses if s.config.name == cfg.name), None)
            if channel is None:
                return
            # 有消息进来 ⇒ 闲时在下一个步边界让位。挂在这个入口（而不是某个频道
            # 的 RPC 路径）是因为所有频道共用同一把 `_run_lock`：只挂 A2A，
            # 微信 / 钉钉来的消息就得等整场闲时跑完。
            wander = getattr(self, "wander", None)
            if wander is not None:
                wander.request_yield("有入站消息")
            self.bridge.submit(msg, channel.send_text)
        return handler

    def attach_wander(self, loop: Any) -> None:
        """挂上闲时线程的引用（只用来「有消息 ⇒ 让位」，不参与调度）。"""
        self.wander = loop

    # --- 启停 ---------------------------------------------------------
    def start(self) -> int:
        """开跑；返回真正启动的频道数。"""
        if not self.statuses:
            raise ChannelManagerError(self.skip_summary())
        for st in self.statuses:
            thread = threading.Thread(target=self._run_one, args=(st,),
                                      name=f"channel-{st.config.name}", daemon=True)
            st.thread = thread
            st.started_at = time.time()
            thread.start()
        if hasattr(self.bridge, "start"):
            self.bridge.start()
        return len(self.statuses)

    def _run_one(self, st: Status) -> None:
        try:
            st.channel.run()                     # 阻塞，直到 stop() 或不可恢复的错误
        except Exception as exc:  # noqa: BLE001 - 一个频道炸掉不该带走别的频道
            st.error = str(exc) or type(exc).__name__
            print(f"[频道:{st.config.name}] 已停止：{st.error}", flush=True)

    def stop(self) -> None:
        for st in self.statuses:
            if st.channel is not None:
                try:
                    st.channel.stop()
                except Exception:  # noqa: BLE001
                    pass
        for st in self.statuses:
            if st.thread is not None:
                st.thread.join(timeout=5.0)
        if hasattr(self.bridge, "stop"):
            try:
                self.bridge.stop()
            except Exception:  # noqa: BLE001
                pass

    def wait(self, *, poll: float = 0.3) -> str:
        """阻塞到所有频道线程结束；返回第一个出错的说明（没有则空串）。"""
        while True:
            if not any(st.alive for st in self.statuses):
                break
            time.sleep(poll)
        return next((st.error for st in self.statuses if st.error), "")

    # --- 观测 ---------------------------------------------------------
    def skip_summary(self) -> str:
        if not self.skipped:
            return "没有可启动的频道"
        return "没有可启动的频道：\n" + "\n".join(f"  - {s}" for s in self.skipped)

    def summary(self) -> str:
        lines = [f"频道 {len(self.statuses)} 个（配置 {self.config.path}）"]
        lines.extend(st.line() for st in self.statuses)
        if self.skipped:
            lines.append("未启动：")
            lines.extend(f"  - {s}" for s in self.skipped)
        return "\n".join(lines)

    @property
    def active(self) -> List[str]:
        return [st.config.name for st in self.statuses]

    # --- 便捷构造 -----------------------------------------------------
    @classmethod
    def from_workspace(cls, ws: Any, bridge: Any, *, only: Optional[List[str]] = None,
                       echo: bool = True,
                       extra: Sequence[ChannelConfig] = ()) -> "ChannelManager":
        """读工作区里的 `channels.yaml` 并装配（不启动）。

        `extra` 是**本进程的**注入（`openthree -A2A` 就是这么来的）：它只改内存里的
        这份配置，一个字节都不落盘。同一进程里两个 a2a 频道会各自抢一个端口、各自
        把自己注册成一条记录 —— 同一份任务入口被注册成两条，比报错更难查 ——
        所以注入项**替换**同类型的条目，而不是追加。
        """
        cfg = ChannelsConfig.load(config_path(ws.dir))
        notes = apply_extra(cfg, extra)
        mgr = cls(cfg, bridge=bridge, workspace_dir=ws.dir, echo=echo, only=only)
        mgr.notes = notes
        mgr.build()
        return mgr


def apply_extra(cfg: ChannelsConfig,
                extra: Sequence[ChannelConfig]) -> List[str]:
    """把注入的频道并进配置，返回要说给用户听的话（不落盘）。

    替换的是**条目**，字段级则是「命令行给了的覆盖、没给的沿用配置」：配置文件是
    持久真源，它写过的 `registry` / `host` 不该因为这次 `-A2A` 没重复说一遍就消失；
    而 `-A2A` 说过的值必须是这次的值。
    """
    notes: List[str] = []
    for item in extra:
        same = [c for c in cfg.channels if c.type == item.type]
        if same:
            existing = same[0]
            merged = dict(existing.options)
            merged.update(item.options)
            cfg.add(ChannelConfig(name=existing.name, type=item.type, enabled=True,
                                  options=merged), replace=True)
            if len(same) > 1:
                # 同一类型两个频道会各占一个端口、各注册一条记录 —— 那正是
                # `from_workspace` 要去掉的失败形态。只替换第一个，剩下的照样启动，
                # 等于「注入了 A2A，同时又多起了一个 A2A」。
                for dup in same[1:]:
                    cfg.remove(dup.name)
                notes.append(f"配置里有 {len(same)} 个 {item.type} 频道，"
                             f"只保留 {existing.name!r} 一个")
            notes.append(f"命令行替换了配置里的频道 {existing.name!r}（{item.type}），未落盘")
            continue
        name = item.name
        if cfg.get(name) is not None:      # 同名但不同类型：别顶掉别人的频道
            name = cfg.unique_name(name)
            notes.append(f"频道名 {item.name!r} 已被占用，本次注入改用 {name!r}")
        cfg.add(ChannelConfig(name=name, type=item.type, enabled=True,
                              options=dict(item.options)))
    return notes


def load_manager(ws: Any, bridge: Any, *, only: Optional[List[str]] = None,
                 echo: bool = True,
                 extra: Sequence[ChannelConfig] = ()) -> ChannelManager:
    """`ChannelManager.from_workspace` 的函数式别名（cli 里读起来短一点）。"""
    return ChannelManager.from_workspace(ws, bridge, only=only, echo=echo, extra=extra)


def has_configured_channels(ws: Any) -> bool:
    """工作区里是否至少有一个「启用且就绪」的频道 —— 决定要不要自动起。"""
    try:
        cfg = ChannelsConfig.load(config_path(ws.dir))
    except Exception:  # noqa: BLE001 - 配置坏了由附带启动路径去报，这里只回答「有没有」
        return False
    return bool(cfg.ready())


# 能把文件随答复送回去的频道类型。新增一个这样的频道时，在这里加一行 ——
# 它决定 `attach_file` 在不在工具集里（注册期定初始集，见 `installed_builtins`），
# **不**决定文件发不发得出去：那由频道自己的 `outbound_roots` 决定，工具调用时
# 会老实回一句「这次答复发不出文件」。
FILE_CAPABLE_TYPES = frozenset({"a2a", "wechat"})


def declares_files(ws: Any) -> bool:
    """工作区里是否声明了一个启用的、能把文件送回去的频道。

    判「会起」而不是「已起」：装配工具集时频道还没装配（`cli` 之后才把配置交给
    manager）。精确到「已起」就得让工具集在进程中途变化，system 前缀每步都变 ——
    代价远高于「`--only wechat` 时工具在却没有承载者」，而后者只让工具调用时老实回
    一句「这次发不出文件」。
    """
    try:
        cfg = ChannelsConfig.load(config_path(ws.dir))
    except Exception:  # noqa: BLE001 - 配置坏了由启动路径去报，这里只回答「有没有」
        return False
    return any(c.type in FILE_CAPABLE_TYPES and c.enabled for c in cfg.channels)


def describe_config(ws: Any) -> str:  # pragma: no cover - 仅调试用
    cfg = ChannelsConfig.load(config_path(ws.dir))
    return "\n".join(c.describe() for c in cfg.channels) or "（还没有频道）"


__all__ = [
    "ChannelManager", "ChannelManagerError", "Status", "instantiate",
    "load_manager", "has_configured_channels", "declares_files",
    "describe_config", "apply_extra",
]
