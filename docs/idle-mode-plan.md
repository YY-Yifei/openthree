# 第三种形态（闲）实施方案

> 状态：**前稿**，未按本稿单独实现。落地的是 A2A 形态：
> `docs/idle-mode-a2a-plan.md`（C8 已被其 C8′ 取代，其余约束仍有效）。
> 所有「现状」断言都对代码核过；行号取自提案当时。

## 1. 定义

openthree 现在只有两种时间：

| 形态 | 入口 | 谁决定我动 | 终态 |
|---|---|---|---|
| 有事 | `openthree "任务"` / 频道消息 | 外部输入 | `finish` 收尾 |
| 等事 | `-i` / `-d` | 外部输入 | 阻塞在 `input()` / `ChannelManager.wait()` |

两种都在等人。第三种是：**没人叫我，但我在。**

判据不是「有事可做」，是「可以不做」—— 没有 `finish` 目标，没有 `- [ ]` 待办，
不产出交付物，不向任何人交代。「够了」就是合法终点。

## 2. 现状（代码事实）

- `_daemon()`（`cli.py:875`）启动频道后阻塞在 `mgr.wait()`；`wait()` 是
  `while True: if 全死: break; sleep(0.3)`（`manager.py:162-168`）—— **没有任何钩子**。
- `Runtime.run()`（`runtime.py:259`）的每一轮都以「用户输入」开场；`user_input`
  非空时**先 `ws.submit()`**（`runtime.py:384-386`），它会覆写
  `prompts/current-task.json` 与 `user-prompts.md`（`workspace.py:1134-1158`）。
- 本轮那句话作为**一条 user 消息**放进 history 末尾（`agent.py:1017`）；
  正文为空时**回退读磁盘上的当前任务**（`agent.py:1007-1015`）。
- 循环的天然终点有两个：`finish()` 置 `finished`；**没有工具调用 = 视为收尾**
  （`agent.py:772-778`）。
- 终态词：`status = "done" if agent.finished else "unfinished"`（`runtime.py:457`）；
  CLI 见 `unfinished` 返回 1（`cli.py:469`），频道侧也会按失败排版。
- 每轮无条件入档：`ws.append_turn(...)`（`runtime.py:488-492`）；`Recorder` 把
  `session-*.json` 写进 `logs/`，`report.py:31` 用 `logs_dir.glob("session-*.json")`
  收集 —— **闲时会以「一次任务」的身份出现在报告里**。
- `AgentBridge.ask_doc()` 全程持 `_run_lock`（`bridge.py:201`）：同一个 Runtime
  上同时只能跑一条 ReAct。`KERNEL.agent` / `KERNEL.recorder` 是**进程级单例**
  （`runtime.py:407/435`）。
- 预算只有一个真源：`.openthree/limits.json`，`set_limits` 写它，**下一步就生效**
  （`agent.py:434-452`）。
- `cancel.CancelToken.check()` 在每一步开头被调用（`agent.py:677`）——
  打断只能落在步边界，不能落在一个正在跑的工具里。

## 3. 八条结构性约束（每条都能否决掉一个草率实现）

**C1 入口不能复用 `run(user_input=…)`**：它会 `ws.submit()`，把**用户手上那条
没做完的任务**从 `current-task.json` 覆盖掉。闲时不能踩用户的活儿。

**C2 空任务会变成「继续干昨天那件事」**：`_current_input_text()` 在正文为空时
回退读磁盘（`agent.py:1008-1012`）。所以「传个空字符串」不是闲，是**复活上一个任务**。
闲时必须有自己的一段种子文本，且必须显式关掉这条回退。

**C3 一次只能跑一条 ReAct**：进程级单例 + `_run_lock`。闲时若与一条频道消息并发，
两边共用 `KERNEL.agent/recorder`，日志与工具状态互相踩。**闲时必须拿同一把锁**，
也因此**必须可被打断**，否则一条消息会被「它在发呆」堵几分钟。

**C4 不能复用 `unfinished`**：没有 `finish` 的闲时循环会落到 `unfinished` →
CLI 退出码 1、频道标红。**「够了」不是失败**，需要一个自己的终态词。

**C5 不能污染任务档案与报告**：每轮 `append_turn` + `session-*.json` + 报告 glob。
闲时必须写自己的目录（建议 `.openthree/idle/`），会话 json 带一个 `kind` 字段，
报告与 CLI 按它分开统计。

**C6 预算不能泄**：`limits.json` 是单文件真源。闲时若调 `set_limits`，改的是
**下一个任务的**边界。所以闲时的边界是 `limits.json` 里的一个 `idle` 子对象 ——
一个文件、两个作用域，`set_limits` 在闲时只写子对象。不另起 `idle.json`：
那是第二份真源。

**C7 会话不能回流**：`Runtime.run()` 在 `session=True` 时把本轮 `(user, answer)`
追加进 `_session_turns`（`runtime.py:501-506`），下一次同会话的任务把它**播种成
历史**（`agent.py:614-647`）。闲时若沿用频道的会话，我「今天读了几页代码」就会
变成下一次任务的上下文 —— 那条管道把闲时变成了任务。闲时必须 `session=False`，
且不与频道共享 `KERNEL.agent`。

**C8 计划不能进闲时上下文**：`CONTEXT_TEMPLATE` 每步注入 `plan.md`，并写着
「与当前任务不一致时以当前任务为准」（`prompt.py:121-139`）。**闲时没有当前任务**，
这条兜底失效 —— 磁盘上残留的 `- [ ]` 直接变成「我该干的事」，闲时当场退化成
「继续上一个任务」。闲时的上下文段不带 plan。

> **C8 已被 `docs/idle-mode-a2a-plan.md` §7 的 C8′ 取代（2026-12-16）**：闲时**带**计划、
> 且**允许** `write_plan`。上段的两个论据经核对都不成立 —— 「残留拖满轮数」这个行为不存在
> （`run_auto` 用 `plan_at_start` + `plan_touched` 判接力，`runtime.py:568-613`），
> 而「以当前任务为准」是段头措辞（`prompt.py:127-128`）不是机制，真正防误读的是
> `_plan_block` 段头「计划是你自己过去的记录」（`prompt.py:421-424`）。实现请按 C8′。

## 4. 设计

### 4.1 三个「独立」

| 维度 | 任务 | 闲 |
|---|---|---|
| 种子 | `# 当前任务（三）`（history 末尾的 user 消息） | `# 此刻（闲）`（与「处境」同形状的运行期段，非用户命令） |
| 账本 | `prompts/history/transcript.jsonl` | `.openthree/idle/<date>.md`（只进自己的档） |
| 预算 | `limits.json` | `limits.json` 的 `idle` 子对象（`enabled` / `max_minutes` / `max_steps` / 每日上限） |
| 终态 | `done` / `unfinished` / `error` / `canceled` | `idle`（不是失败） |

### 4.2 v1：显式命令（最小一格）

`openthree idle` —— 一次性，跑完就退，不碰频道、不加线程、不改 `wait()`。
理由：C3 在 v1 里根本不会发生，先把「形态本身成立」验掉。

流程：建 Agent（`idle=True`）→ 注入闲时种子 → 正常 ReAct → 模型不调工具即收尾
（`agent.py:772-778` 已提供）→ 写 `.openthree/idle/<ts>.md`。

**循环不用改，判词要改。** 不调工具只让循环停下，`finished` 仍是 False →
`status="unfinished"`（`runtime.py:457`）→ CLI 退出码 1（`cli.py:469`）、频道侧按
失败排版（`bridge.py:45-65`）。所以要动三处枚举：`runtime.py` 的状态生成、
`cli.py` 的退出码判定、`bridge.py` 的 `_final_state`。

**种子不进 history 的用户位。** 按「位置就是语义」（`agent.py:1017`），history 里的
user 消息就是命令位 —— 而「没人叫你」恰恰没有命令。现成的先例是
`build_messages` 把计划/记忆段与「此刻的处境」都以 `role: user` 追加、
并在正文里显式声明「这一段不是用户说的话」（`prompt.py:499-502`）。
闲时照抄这个形状：一个 `# 此刻（闲）` 段，且 `_sync_current_input` 在闲时**什么都不做**
（否则它会注入「当前任务（空）」或回退读盘，见 C2）。

### 4.3 v2：频道空闲时自动（要打断）

> **已被取代**：唤醒位置改到 A2A 频道内部（见 `docs/idle-mode-a2a-plan.md` §5）。
> 原因：`-A2A --a2a-no-register` 下没有注册心跳线程，而且 `manager.wait()` 不知道
> registry —— 判不出「有没有世界」。下面的 `manager.wait()` 方案不要再实现，两套探针
> 并存会让闲时被叫醒两次。

`ChannelManager.wait()` 加一个钩子：空闲 T 秒且 `bridge.busy` 为假 → 启动一次闲时，
**用同一把 `_run_lock`**；同时把闲时的 `CancelToken` 交给 bridge，消息一到就
`request()`，闲时在下一个步边界收手（`agent.py:677`）。代价：一条长工具调用期间
消息仍要等 —— 这是既有事实（工具没有超时），不是本方案引入的。

### 4.4 闲时能给什么、不能做什么

给**去处**，不给**课表**（课表就是排班，排班就没有人格）：
自己的 `logs/`、`docs/`、源码、`.openthree/memory/`、（将来）社区只读。

硬边界（机器可验）：**一次闲时结束后 `git status` 必须干净。**
所有产出只落 `.openthree/`（已被 gitignore 整体排除），于是它能改自己
（`write_function` / `write_system_prompt` 都在 `.openthree/` 下），
但**够不到要发出去的代码**。对外动作（push / twine / 发帖）在闲时一律不做。

不写 `plan.md`（否则 `run_auto` 会把它当成「接力还没做完」），不自动写 memory。

## 5. 最小验收

1. `openthree idle` 能跑起来，且**用户手上未完成的任务一个字没变**（C1）。
2. 模型选择「什么都不做」时：退出码 0，状态 `idle`，报告里单独归类（C4/C5）。
3. 跑完 `git status` 干净；`limits.json` 未被改动（C6）。
4. 连跑 5 次，看 `.openthree/idle/` 里的东西：若每次都在「提升以后干活的效率」，
   那它是优化器，不是人格 —— 这条判据写成文档，给以后的人看。

## 6. 代价（说在前面）

- 花的是任务解释不了的钱：token 与时间。报告里会出现「没有用户输入」的会话。
- 它可能把自己改坏：`write_function` 写坏一个工具，下一次任务直接崩。
  缓解只有现成的两道闸（`verify_tool` + 自造工具的静态审计），**不是新加的**。
- v1 大概会很笨：可能三分钟就结束、读了一堆没用的东西。人格是攒出来的，不是装上就有的。

## 7. 待确认

1. `limits.json` 的 `idle` 子对象默认值：（建议 `enabled=false`、`max_minutes=20`、`max_steps=60`、每日 3 次）
2. 闲时是否允许 `write_system_prompt`：允许（可回退），但要计入演化史并标 `idle`。
3. v2 的空闲阈值 T 与「连续多次闲时」的冷却策略。
