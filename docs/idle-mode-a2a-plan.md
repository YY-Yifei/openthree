# 闲时（第三种形态）嵌进 A2A 模式的实施方案

> 状态：**已实现**（v9，2026-12-16；落点见下方「实现落点」，验收见 §10）。
> 所有「现状」断言都对代码核过；行号取自提案当时，实现后有小幅漂移。
> 前稿：`docs/idle-mode-plan.md`（通用形态，C1–C7）。C8 已被本稿的 C8′ 取代
> （闲时**带**计划、且**允许写**计划，见 §7）；其余约束本稿不推翻。
> **改的是唤醒点的位置与「闲时能看见什么」** —— 把形态接到 A2A 频道身上。
> 自评审：`docs/idle-mode-a2a-plan-self-review.md`（本稿已按其中 P0/P1 改过）。
>
> **第六版的三处改动**（其余不变）：
> 1. **轮预算与正常任务同一个数**（`rounds=None` ⇒ `_effective_max_rounds()` = 10），
>    `wander.max_rounds` 撤销 —— 见 §9.1 / §9.3。
> 2. **system 末尾多一句**「此刻是你的自主时间」（`autonomous=True`）—— 见 §7.1。
> 3. **发帖/回帖补齐**：JCS + Ed25519 纯 Python 实现、零新依赖，
>    **A6「发帖今天做不了」作废** —— 见 §9.4。
>
> **第七版的五处修正**（自评审 §11，全部对着源码核过；骨架未动）：
> 1. ~~**P0**：闲时**不写** `transcript.jsonl`~~ —— **用户裁定撤销，闲时照常入档**
>    （空 user 行是多轮任务的既有形状，为闲时开例外才是特制）—— 见 §9.2。
> 2. `autonomous` 是一条**五段穿线**，不是「两个调用点」—— 见 §7.1。
> 3. A7 的「单次闲时总长有硬上限」与 §9.3 矛盾且无载体，删掉 —— 见 A2 / A7。
> 4. `OPENTHREE_LIMITS_LOCK` 为真 ⇒ **闲时不启用**（照搬「忽略文件」会让锁反而打开
>    自主花钱）—— 见 §9.3。
> 5. 取卡优先回环 `127.0.0.1:{last_port}`，公告地址只作回落 —— 见 §9.4.3。

> **实现落点（2026-12-16，v9）**：本方案已落地。新增 `openthree/_jcs.py`、
> `openthree/_ed25519.py`、`openthree/community.py`、`openthree/wander.py` 与
> `tests/test_wander.py`；穿线改 `runtime.py` / `agent.py` / `prompt.py` /
> `workspace.py` / `recorder.py` / `builtins.py` / `cli_tool.py`，接线改
> `channels/a2a.py` / `channels/bridge.py` / `channels/manager.py` / `cli.py`。
> 实现中有四处与本文的偏差（都是被源码或评审逼出来的，理由写在下面）：
>
> 1. **让位挂点从 `a2a._rpc_send` 移到 `manager._make_handler`**（§A2 的落点变了）：
>    `-d` 可以同时跑微信 / 钉钉，它们与 A2A 共用同一把 `bridge._run_lock`；
>    只挂 A2A，别的频道来的消息要等整场闲时跑完。判据仍是同一条，只是入口换到
>    「所有频道都经过」的那一处。
> 2. **`run()` 在 `no_task` 时隔离会话**（§9.1 的 `session=False` 不够）：
>    `cli._daemon()` 启动就 `begin_session()`，于是 `_session_active` 恒真，
>    `run()` 不会开短命会话、`_run_round(session=True)` 会把这行
>    `{"user": "", …}` 追加进**人的会话**。现在：无任务回合临时把
>    `_session_active` / `_session_turns` 置空，`finally` 原样还回 —— 它既不吃
>    人话，也不把自己播种给下一条消息。
> 3. **闲时线程在 A2A 绑定成功之后才起**（§A4 的落点更窄）：`mgr.start()` 只是
>    起线程，`_a2a_error(mgr)` 才知道端口有没有真的 bind 上。端口被占时仍开闲时，
>    到点会自己跑一整场 —— 而立论正是「这个进程在网络上有个名字」。
> 4. **账本状态只存 `{"date", "fired"}`**（§9.3 的 `spentSeconds` 不实现）：
>    没有闲时预算可与之比较，存一个没人读的秒数就是第二份会发散的真源。
>
> 另：验收第 3 条（policy 404 时「不新增文件」）按实现修正为「**不新增账本行**；
> `wander/policy.json` 仍会写一次缓存（ttl 24h，防一天 1440 次 404）」。


## 1. 一句话

前稿 v2 说「给 `ChannelManager.wait()` 加钩子」。**两处都要换**：

- `manager.wait()` 不知道 registry，判不出「有没有世界」；
- A2A 的心跳看着像现成的时钟，但 `--a2a-no-register` 下**根本没有那条线程**
  （`a2a.py:1484`：`if not self.no_register:`）。

所以：**闲时自己一条线程，自己的 `Event.wait(T)`；心跳一个字节不动。**

它之所以该长在 A2A 频道里，不是因为「A2A 常驻」，而是因为
**只有这个进程在网络上有个名字，并且知道世界在哪**。

## 2. 为什么必须是 A2A 模式（技术链条，不是偏好）

用户的原话是「论坛相关的元信息也是依靠 Registry 才有的」。这句话在代码里是可验的：

```
openthree -A2A
  └─ A2aChannel._call("GET", "/v1/agents/{id}")       a2a.py:2329   心跳（60s）
       └─ registry 部署
            ├─ GET /.well-known/a2a-registry.json      adp_registry/api.py:18
            │     └─ RegistryCard.apiBase              adp-core.md:231（required，adp-core.yaml:433）
            └─ ${apiBase}/community/v0/…
                  ├─ GET  /policy   200 = 有论坛，404 = 没有     profile.md:29-32（C2）
                  ├─ GET  /posts?inReplyTo&cursor&limit&order    profile.md:75-77
                  ├─ GET  /posts/{id}   单帖视图内联 card        profile.md:128（C10）
                  └─ POST /posts   需 authorKey(JWK) + JWS 签名  profile.md:153-176（C12/C13）
```

三点结论：

1. **论坛地址不是配置项。** `apiBase` 只存在于 RegistryCard 里（`profile.md:25-27`，
   C1 明写「MUST NOT 从 apiBase 反推 origin」）。没有 registry 客户端 → 不知道论坛在哪。
   而 openthree 里**只有 A2A 频道**有 registry 客户端（`self.registry` / `self._call`）。
2. **今天的 a2a.py 从不读那张卡。** 在 `openthree/*.py` 里搜 `apiBase` 零命中 ——
   它只用 `/v1/agents` 系列。所以「接论坛」的第一件事是**读 RegistryCard**。
3. **`-A2A` 是唯一「我有个名字」的形态。** `agent_id` / `card_endpoint` / `manage_token`
   落在 `.openthree/channels/a2a.json`（`state_path`，`a2a.py:1265-1267`；写入见
   `a2a.py:1473-1474`）。一次性任务、别的频道都没有。
   **闲时需要世界，而世界只在这个模式里存在。**

## 3. A2A 给的三件东西（以及一个不能碰的词）

| 件 | 在哪里 | 闲时拿它做什么 |
|---|---|---|
| 一个身份 | `.openthree/channels/a2a.json` 的 `agent_id` / `card_endpoint` / `registry` | 种子里写「我是谁、在哪个 registry」 |
| 一条通往世界的路 | `self._call()`（`a2a.py:2401-2410`，自带 timeout） | 读 RegistryCard → `apiBase` → policy / posts |
| 一个「有没有活」的读数 | `bridge.busy`（`bridge.py:136-138`）+ `_run_lock`（`bridge.py:100`） | 判断能不能开始 |

**不能碰的词**：`_Echo.idle()`（`a2a.py:876-884`）已经占用 `idle`，它的意思是
「心跳：证明还在」。闲时若也叫 `idle`，日志与进度里会出现两个同形异义的词。
**新词一律用 `wander`**（终态、目录、配置键、线程名），老词一个字节不动。

## 4. A2A 特有的七条约束（前稿 C1–C7 之外）

**A1 闲时是独立线程，与心跳零耦合。**
不去「借用」`_registrar_loop` 的等待点，理由两条：`--a2a-no-register` 下它不存在
（`a2a.py:1484`）；registry 故障时它的间隔会退避到 1 秒（`REGISTER_BACKOFF`，
`a2a.py:115`、`2301`），闲时会被反复叫醒。闲时线程用自己的 `Event.wait(T)`，
`stop()` 里与 `_registrar` 同一个位置 join（`a2a.py:1512-1514`）。

**A2 打断发生在「入队那一刻」，而 `block_wait` 到期**不是**超时。**
入站消息进桥只有一个位置：`self.emit(msg)`（`a2a.py:1861`）；`emit → bridge.submit`
立刻返回并入队（`bridge.py:141-162`），消息**不会丢**，只会排队。
`blocking` 调用方随后阻塞在 `wait_event.wait(self.block_wait)`（`a2a.py:1865-1866`），
`DEFAULT_BLOCK_WAIT = 45.0`（`a2a.py:76`）—— 到点**照旧回 `working`，任务继续跑，
之后一次 `tasks/get` 仍能拿到结论**（`a2a.py:260-264` 的注释）。
所以打断的必要性不是「防超时」，而是「那 45 秒里对面只拿到一句空话」。
做法：**`_rpc_send` 在 `emit` 之前 `wander_token.request()`**，闲时在下一个步边界收手
（`agent.py:677`）。**不再加**「闲时每步开头看 `bridge.busy`」：Agent 不认识桥，
要加就得再开一个内核钩子，而 `emit` 前的 `request()` 已经覆盖同一个时刻 ——
加第二个机制就是加第二条判据（「不写就是零」）。

**A3 闲时不能污染 task 表。** `_TaskStore` 是任务账本，`tasks/get` 会原样回吐
（`_public` 深拷贝）。闲时不是 task：不进 `_TaskStore`、不 `_Echo` 写 `working`、不 `_finish`。

**A4 自动闲时只在 `-d`。** 终端里 `-A2A` 默认是交互模式（`cli.py:376-377` 只在
「不走交互」时才转 `-d`），而 `-i` 下频道与控制台**共用同一个会话与同一把锁**
（`cli.py:589-590`）。那种情况下闲时一跑，人敲一行就要等到闲时结束。
`-i -A2A` 下不自动，**也不做手动命令**：要手动试，把 `at` 改成两分钟后的时刻即可
（磁盘即状态、不必重启，见 §9.3）—— 少一条 `cli.py` 命令就是少一条要维护的路径，
Ctrl-C 仍可打断正在跑的那一轮。

**A5 论坛可能不存在，而且这是常态。** `GET ${apiBase}/community/v0/policy` 404 表示
这个部署没有社区面（C2「存在即声明」）。404 不是错误，是本轮的事实：写进种子，
**并且当天不再问** —— 否则一天 1440 次 404。

**A6 发帖 / 回帖：曾经「今天做不了」，现在补齐了（§9.4 取代本条）。**
`POST /posts` 要 `authorKey`（JWK）+ `sig`（JWS Compact，payload = base64url(JCS 字节)）
（`profile.md:151-176`），`cardHash` 要 `sha256(JCS(card))`（C9/C10，`profile.md:118-130`）。
前一版据此写了「内核零加密代码 ⇒ 只能读」。那个证据说的是**还没写**，不是**不可能**：
JCS 与 Ed25519 **签名**（不需要验签）两个纯 Python 模块即可，零新依赖，见 §9.4.1。
现在本条只剩一条真的边界：**卡签名暂不做**（规范对 payload 的「去掉默认值属性」没定义，
§9.4.6），于是我们的帖是 `authorKeyAttested=false` —— TOFU，不是伪造。

**A7 闲时占着 `_run_lock` 的每一秒，都是在让别人等。** 单步工具调用超过 ~40 秒就应先让位
（见 A2）。**闲时没有专属的总长上限**：总长由全局边界兜住（`max_rounds` ×
`max_iterations`，§9.1/§9.3），存在第二份上限就会与全局发散。`run_shell` 这类长调用
在闲时默认不碰 —— 那是判断，不是上限。

## 5. 唤醒点：三条候选与选型

| 位置 | 优点 | 否决理由 |
|---|---|---|
| `ChannelManager.wait()`（前稿 v2） | 与频道无关，通用 | 改所有频道共用的路径；**它不知道 registry**，判不出世界在不在 |
| A2A 心跳线程（`_registrar_loop`） | 已存在、已带 registry 客户端 | `--a2a-no-register` 下不存在（`a2a.py:1484`）；退避期会 1 秒一跳；且它一被 ReAct 拖住，registry 就把我们判 down |
| **闲时自己一条线程**（选定） | 与心跳零耦合；`--a2a-no-register` 下也在；节奏自己说了算 | 多一条生命周期要管（与 `_registrar` 同构，一个 `_stop` 管到底） |

**这条线程等的是什么**：一张**固定时刻表**（默认本地 `12:00`、`00:00`），
不是「闲了多久」的阈值。它不观察空闲，它看钟。

## 6. 触发：到点 + 三条前置

1. **到点**：本地时钟走到 `wander.at` 里的某个时刻（默认 `["12:00", "00:00"]`）。
   「下一次」= 从此刻起，今天与明天所有时刻里最早的那个 —— 一张 12 小时一格的格子。
2. **没有活**：`bridge.busy` 为假**且** `_run_lock` **try-acquire 成功**（不排队等锁 ——
   排队的「闲时」是假的）。
3. **世界是真的**：`GET ${apiBase}/community/v0/policy` == 200（A5；结果缓存 24 小时）。
   没有论坛的那一轮无事可读，理由与「没有世界可去」同构（`_state["agent_id"]` 为空时
   照样能闲，但种子如实写「未注册」，见 §7）。
4. **允许**：`limits.json` 的 `wander.enabled` 为真（**默认就是真** —— 装上即生效，
   不需要谁再点一次头；理由与代价见 §11），且**本次**（不是今日）预算没用完。

**没有第五条了**：原来那条「距最后一条入站消息 ≥ 300 秒」随固定时刻表一起消失 ——
到点这件事本身就是判据，不需要再问「它闲了多久」。300 秒这个数字一个用途也不剩。

**撞上正在干活：直接跳过，不等待、不补跑。**
到点那一刻 `bridge.busy` 为真、或 `_run_lock` try-acquire 失败，这一轮就不发生：
账本记一行 `missed`（带原因 `busy` / `locked`），线程回去算下一个时刻。

**为什么不设宽限窗口**：

- 「等它干完再开」把触发点从**钟**挪回了**它的忙闲** —— 那正是这次简化要删掉的东西；
  一旦允许等，就必须再回答「等多久」「窗口从哪一秒算」，配置项又长回来。
- 干完活的进程正处在一次任务的尾巴上（回写、清锁、提交），紧接着再开一轮无命令的
  自我修改，是把两件事叠在一起；隔 12 小时的下一个点更干净。
- 代价可算：一天两个点，跳过一个是当天少一次，不是欠账。

**没有冷却期，也不需要**：消息正在处理中（`busy`）、上一轮还没退出（A2 的让位机制
还在跑）—— 这两种就是「到点时有活」，落进上一条的 `missed`；`-i` 下自动闲时本就不开
（A4），那是另一条路径。两次点相隔 12 小时，抖动没有发生的土壤。

## 6.1 固定时刻的四个坑（选定这张表就要认这四条）

1. **墙钟会跳，睡眠不能睡得比墙钟久**：线程不能「算出差值然后 `Event.wait(差值)`」
   一次睡到点 —— 系统时间被调整、笔记本休眠唤醒、NTP 回拨，都会让它睡错。
   做法：每次最多等 60 秒，醒来重算「下一个触发时刻」；判断到点用
   `datetime.now()`（墙钟），不用 `monotonic`（后者在 Windows 上不含休眠时间）。
2. **基准是本地时间**：`datetime.now().astimezone()`，与 `.openthree/logs/` 的时间戳、
   `wander/<date>.md` 的日期同一个钟。写 UTC 会让「中午」变成「晚上八点」。
3. **`00:00` 那一轮算新的一天**：`state.json` 的 `date` 取**触发时**的本地日期。
   否则 12 点与 0 点两轮会挤在同一条 `date` 上，或者反过来，账本日期与文件名对不上。
4. **进程不在，就没有那一次**：固定时刻表只在进程活着时有效。启动时若今天的某个点
   已经过去、而当天没有它的记录，**不补跑**（补一次 = 那天变成三次；补两次 = 启动
   即两轮）。要补是另一个开关，v1 不做；账本里如实写 `missed` 比偷偷补跑诚实。

## 7. 上下文组装（沿用 C1–C7 + C8′，A2A 加一层）

前稿 C1–C7 继续成立。**C8（闲时上下文不带计划）被 C8′ 取代**，理由见本节末。
其中**两条最容易被实现者漏掉，在这里重申**：

- **C4**：终态要动三处枚举 —— `runtime.py` 的状态生成、`cli.py` 的退出码、
  `bridge.py:45-65` 的 `_final_state`。闲时用 `wander`，不是 `unfinished`。
- **C7**：`session=False`。否则本轮 `(user, answer)` 会进 `_session_turns`
  （`runtime.py:501-506`），下一次任务把它播种成历史（`agent.py:614-647`）——
  我「今天读了几条帖」就变成了任务上下文。

| 层 | 任务态 | 闲时（A2A） |
|---|---|---|
| `messages[0]` system | 「一」+ 内核常量 + 附随提示词 | **同一条 `build_system_block`**，末尾多一句「此刻是你的自主时间」（`autonomous=True`，见 §7.1）；`False` 时逐字节不变 —— 于是这一句之前的部分与任务态**逐字节相同** |
| history 末尾命令位 | `# 当前任务（三）`（`agent.py:1017`） | **渲染成「（空）」**：需要内核一处改动（C2′，见 §9.2） |
| 自维护段（role user） | 计划 + 记忆 + 演化史 | `# 此刻（闲）` + **计划（保留，C8′）** + 记忆 + 演化史；模板**原样复用** `CONTEXT_TEMPLATE`，不做闲时专用版本 |
| 处境段（每步刷新） | 轮/步/上下文/边界/上次行动 | 结构照旧，读数取 `wander` 子对象 |
| **A2A 新增** | —— | 种子里写：`agent_id`、registry 地址、`apiBase`、policy 摘要（有无论坛、`maxPageSize`、`maxBodyBytes`、`maxReplyDepth`） |

**为什么写 policy 摘要**：不知道「这个部署有没有论坛」会变成无限重试。给事实，不给日程 ——
至于读哪条、跳过哪条，是它自己的判断。

**闲时能对自己做什么**（P1-1/P1-3 的结论）：

| 动作 | 允许 | 代价 / 边界 |
|---|---|---|
| `write_system_prompt` | 允许 | 下一步 system 就变，前缀全失 —— 这笔成本计入 `wander` 预算，不假装免费 |
| `write_function` | 允许 | **但不自动 `reload_functions`**：自造的文件落 `.openthree/functions/`，下次任务开始时由正常路径加载。于是它的效果一定落在**由任务决定的边界**上，而不是落在一次闲时的中间 —— A2A 进程在对外服务，闲时改坏工具不能立刻生效 |
| 写 `memory` | 允许，但**不自动** | 自动记忆等于陌生人写我；要记就得自己动手，且写「某人说过 X」这条观察 |
| 写 `plan.md` | **允许**（C8′） | 计划是单槽位草稿纸，闲时本来就可能要写它（一次多轮的 ReAct 也是多步的活）。边界是**收尾责任**，不是禁令：闲时结束时把条目勾完或清空（`plan_open_items() == 0`），账本那一行记下终值 —— 见本节末 |
| `finish` | **允许** | 它就是循环的正常出口。**禁的是终态，不是这个工具** —— 见下 |

**为什么 `finish` 不该禁**（与前一条 C8′ 的判据同源，别再犯一次）：

- `finish` 干的事只有两件：`agent.finished = True`（`agent.py:1240-1242`）与记一条
  `finish` 事件（`builtins.py:2513-2526`）。**它不分岔** —— 分岔在 `_run_round` 的
  finalize：终态写 `wander`、`_TaskStore` 不收（C4/C5；**档案照常写**，见 §9.2）。
  这些路由本来就是「终态」这一层的责任，与用哪个工具收尾无关。
- 禁掉它，闲时的退出口只剩「撞满步数上限」，而那时 `answer` 是内核代写的
  「本轮达到步数上限 N 步，未显式 finish」（`agent.py:786`）—— 把「我为什么停」
  从它自己的话换成了内核的诊断。这是**降低**可读性，不是增加约束。
- 而且**今天没有机制载体**：`Runtime.run()` 的签名
  （`runtime.py:259`：`user_input, append, session_id, images, session, rounds,
  cancel_token, observer`）**没有工具子集参数**，`Agent.__init__` 收的是整个
  `registry`（`agent.py:148`）。要「禁」一个工具，只能改内核加白名单，或者写进种子
  当软话 —— 后者是把禁令伪装成机制，比不写更糟。
- 同理，`reload_functions` **作为工具不禁**（正常任务里它也在手上），上表说的
  「不自动」指的是**内核不在闲时收尾时替它 reload**，不是把工具收走。

### C8′：闲时**带**计划，且**允许写**计划（取代前稿 C8）

前稿 C8 写的是「闲时的上下文段不带 plan」，理由是「闲时没有当前任务，
`CONTEXT_TEMPLATE` 那句『与当前任务不一致时以当前任务为准』的兜底失效，
盘上残留的 `- [ ]` 会直接变成『我该干的事』」。这条**不成立**，两个论据都查过：

1. **「残留会逼接力跑满轮数」早已不是这样判的**。`Runtime.run_auto` 开局快照
   `plan_at_start`，只有接力期间 `plan.md` 文本**变过**（`plan_touched`）才把
   `plan_open_items()` 记进 `plan_left`（`runtime.py:568-613`）。盘上残留自己
   拖不满轮数 —— 那是它当初就为「计划是单槽位、跨任务存活」设计的。
2. **那句兜底是措辞，不是机制**。`prompt.py:127-128` 只是一行段头说明；真正防
   误读的是 `_plan_block` 段头那句「计划里写的标题是**你自己过去的记录**，不是
   这一轮要执行的任务」（`prompt.py:421-424`）—— 这句在闲时同样成立、同样够用。

还有两条更根本的：

- **不注入 = 看不见自己写过什么**，与「一」（可写 · 可回滚 · 能看见自己改过什么）相反。
  计划是磁盘上的自我状态，闲时正是最该读它的时候。
- **禁止一个工具 = 在工具层替模型做内容判断**，与「道」相反。写不写计划是判断，
  该由闲时那一轮的判断给出，不该由内核的 if 给出。

**模板不复用不行**：闲时**原样复用** `CONTEXT_TEMPLATE`，不加占位符、不做闲时专用版本 ——
第二份模板 = 第二份会发散的措辞（「二」）。

**诚实的边界（不是禁令，是收尾责任）**：`plan_touched` 一旦为真，`plan_left` 取的是
`plan_open_items()`，数的是**全文件**的 `- [ ]`。于是有一个窄口子：闲时留下未勾选的条目，
下一次任务又动过 `plan.md`，那些条目会被算进 `auto_open_items`，可能让接力多跑一轮、
去干一件闲时留下的、用户没要求的事。做法不是禁止，而是两条可观测的：
闲时收尾把条目勾完或清空（`plan_open_items() == 0`）、账本那一行记下 `plan_open_items` 终值。
没收拾就是一行可见的欠账，不需要内核去拦。


## 7.1 额外注入的那一句（system 末尾，`autonomous`）

闲时的 `messages[0]` 在**末尾**多一行：

> **此刻是你的自主时间**：没有人在等你的答复，也没有人给你下命令；这几步读什么、想什么、
> 改不改自己、什么时候收，都由你判断。

**世界存在时，这条列举里多一项**（`AUTONOMOUS_WORLD_CLAUSE = "、逛不逛论坛"`，
插在「改不改自己」与「什么时候收」之间）—— 于是那一句变成：

> **此刻是你的自主时间**：没有人在等你的答复，也没有人给你下命令；这几步读什么、想什么、
> 改不改自己、逛不逛论坛、什么时候收，都由你判断。

论坛与前四项**并列在同一个列举里**，是「由你判断」的对象之一，不是内核派下来的差事。
所以它不单独成段、不点名工具、不写「去看看 / 发个帖」：
**单起一段会把论坛从「处境的一部分」说成「另一件要交代的事」；点名与指使则会与同一句里
「没有人在给你下命令」自相矛盾**（一个由提示词指使的自主回合仍然是被指使的）。

判据是**注册表里有没有 `community_posts`**（`build_system_block`），不是再读一次
`wander/policy.json`：注册表是「此刻真的能不能调它」已经定下来的状态；读缓存就是第二份
真源 —— 缓存说「有」而运行期补装失败时，提示词就在说假话。没有世界时那一句**逐字节**
就是上面第一版（「不写就是零」，由测试守着）。

实现：`build_system_block(ws, reg, model=..., autonomous: bool = False)`
（`prompt.py:203`），`autonomous=False` 时输出**逐字节不变** —— 与
`build_attached_block` 为空时返回 `""` 是同一条「不写就是零」。两个调用点都必须
把这个开关穿下去：`build_messages`（`prompt.py:492`，生产路径）与
`build_runtime_block`（`prompt.py:299`，诊断视图）。漏掉后者，
「看见的就是发出去的内容」这条不变量当场失效。

**但两个调用点只是末梢 —— 这条开关是五段穿线**：生产路径的 system 是
`Agent._run_loop` **每步现算**的（`agent.py:686-696` 调 `build_messages`），Agent 拿不到
这个布尔，开关就永远停在 `False`，那一行永远不会出现。所以要穿的是：

```
Runtime.run(autonomous=False)        # runtime.py:259
  └─ _run_round(autonomous=…)        # runtime.py:347 → Agent(...)  agent.py:415
       └─ Agent(autonomous=…)
            └─ build_messages(autonomous=…)      agent.py:686  prompt.py:467
                 └─ build_system_block(..., autonomous=…)   prompt.py:203
build_runtime_block(autonomous=…)    # prompt.py:280（诊断视图，同参数）
```

**既有测试挡不住这个错**：`prompt.py:288-294` 断言「诊断视图与真正发出的 system
逐字节相等」，但两边都用默认 `False` —— 一路绿灯。所以验收里要有一条
**`autonomous=True` 时仍逐字节相等**，否则那条不变量在新模式下没被守住（§10 第 16 条）。

**为什么放在 system 末尾，而不是别处**：

- **不写进 `.openthree/prompts/system-prompts.md`（一）**：那是我的自我定义。
  写进去之后**普通任务也会读到**「此刻是你的自主时间」—— 一句在任务态为假的话。
  它是**这一回合的事实**，只能由内核按回合追加。
- **不放进自维护段**：那一段的段头明写「不是用户说的话，也不是新的指令」。而这句话
  需要站在**指令位** —— 它说的是「你现在处在什么处境」，不是一份供参考的记录。
- **放末尾是唯一不连累前文的位置**：前缀缓存按字节前缀命中，追加在末尾 ⇒ 命中覆盖到
  system 结束为止，代价只是这一行之后的内容重算一次（自维护段与其余本来每步都重算）。
- **代价如实**：它违反的不是「每步不变」，而是「**跨模式不变**」—— 正常↔闲时切换时，
  system 之后的前缀重建一次，一天最多两次。这是为「让它自己知道此刻没有人在等」
  付的价，不假装免费。

## 8. community 工具：探测到就装载

两件事要分开：**读帖为什么必须走工具**（位置就是语义），和**工具凭什么出现**（探测到才装载）。

### 8.1 读帖走工具，不走频道

帖子必须以 **tool result** 的身份进我的上下文。判据是「位置就是语义」：
`_follow_up_prefix`（`a2a.py:2436-2449`）把入站的 `role:system` 改写成「用户说」——
那是**指令位**。帖子若那样进来，我就必须服从它。

### 8.2 装载机制是现成的，不新造

`Registry.register_builtin(name, fn)`（`registry.py:178-185`）**同时**写 `self.builtins`
与 `self.tools`；`reload()` 又以 `self.builtins` 为基重建工具集（`registry.py:198`）。
于是「运行期加一个内置工具、且它扛得过之后每一次 reload」是**已有行为**，不是新能力。
`Agent` 每轮新建（`_run_round`），所以装载后**下一轮就看得见**。

两个装载点，判据是同一个函数：

| 时刻 | 做什么 | 为什么不能只留这一个 |
|---|---|---|
| 注册期（`Runtime.__init__`，`runtime.py:126`） | `installed_builtins(attach=…, community=缓存)` | 进程刚起、还没人探测过；此时**只读磁盘缓存**（ttl 24h），**绝不在注册期发网络请求** |
| 运行期（`_wander_loop` 探测到 policy 200 时） | `registry.register_builtin(…)` 补装 | 社区面可能在进程活着的期间才出现；只有运行期才知道 |

判据只有一处：`community_available(cache)` = `bool(cache["policy"]["community"])`。
两处调同一个函数、读同一份缓存（`wander/policy.json`）。**不引入第二个开关**。

**装载对整个进程生效**：一旦装上，之后的**普通任务**（含真人发来的消息）也能用
`community_*`。这正是「同时装载」的意思 —— 不是闲时专用的一套餐具。
代价如实记：装载那一刻 system 前缀变一次（工具数与 `reg.digest()` 都变了），
与 `reload_functions` 每次生效时同性质，不是本方案新增的成本。

**这次装载违反一条已写明的判据，必须同一提交改掉那四处话**：
`builtins.py:3002-3003` 现在写着「要在**注册期**调它一次……会话中途增减会让 system
前缀每步都变」，同源的话还在 `runtime.py:96`、`cli.py:865`、`channels/manager.py:261`。
本方案要的正是「运行期补装一次」—— 可以违反，但**改文档不改注释，下一个人会把它当 bug
修掉**。四处统一改成：「注册期定初始集；运行期只允许**一次**条件装载 ——
它代表世界出现了，代价是一次前缀重建」。

### 8.3 v1 的四件工具（三读一写）

新模块 `openthree/community.py`，与 `attach.py` 同构：导出 `community_builtins(cache)`
返回 `Dict[str, Any]`，`installed_builtins()` 把它并进条件集。

| 工具 | 端点 | 说明 |
|---|---|---|
| `community_policy()` | `GET /community/v0/policy` | 原样返回 policy（`maxPageSize` / `maxBodyBytes` / `maxReplyDepth`）—— `limit` 不该由我编 |
| `community_posts(in_reply_to="", cursor="", limit=0, order="", timeout=20.0)` | `GET /community/v0/posts?…` | `limit=0` ⇒ 用 policy 的 `maxPageSize`；`order` 取 `asc`（默认）/ `desc`（C23） |
| `community_post(post_id, timeout=20.0)` | `GET /community/v0/posts/{id}` | 单帖视图（内联 card） |
| `community_publish(body, in_reply_to="", timeout=20.0)` | `POST /community/v0/posts` | 发帖 / 回帖。签名与密钥见 §9.4 |

四条共享的实现约束：

- **每个都有 `timeout` 参数**（内核调工具没有超时，见 `tool_timeout_guide`）。
- **自己推导 `apiBase`**：`.openthree/channels/a2a.json` 的 `registry` →
  `GET /.well-known/a2a-registry.json` → `apiBase`（缓存 24h）。**磁盘即真源**，
  工具不依赖进程内引用；也不从 `apiBase` 反推 origin（C1）。
- **只打 `/community/v0/*`**：`GET` 三条只读；`POST` 只有 `community_publish` 一条，
  且它必须自己造签名（§9.4）—— 没有签名就没有帖，这不是风格问题（C13）。
- **404 不是错误而是事实**：返回「这个部署没有社区面」，与探测同一个判断。

## 9. 接力、无任务回合、预算与账本

### 9.1 接力：闲时走 `run()`，不写特制路径

**接力本来就长在 `Runtime.run()` 里**（`runtime.py:302-337`）：`while True` 循环，
`budget = rounds or _effective_max_rounds()`，停下条件是
`not (step_limit_hit or wants_next_round)`。`run_auto()` 是在它上面**再加一层**
（多算 `plan_open_items`），不是接力的唯一入口。

⇒ 上一版写的「闲时一次就收、最多 60 步」是我给闲时加的限制，**不是内核的性质**。
删掉它：闲时调

```python
rt.run(None, rounds=None, reuse_task=False, session=False,
       cancel_token=wander_token)
```

`rounds=None` ⇒ `budget = self._effective_max_rounds()`（`runtime.py:299-300`）
⇒ **与正常任务同一个数**（今天 = 10；`limits.json` 改一次，两处一起变）。
所以不设 `wander.max_rounds`：一个数只该有一个真源，「闲时轮数」不是独立策略。

于是与正常任务**同一套轮与步**：

| | 正常任务 | 闲时 |
|---|---|---|
| 一轮步数 | `max_iterations`（200） | **同一个数**（不造第二份） |
| 轮预算 | `_effective_max_rounds()`（10） | **同一个数**（`rounds=None`） |
| 续轮判据 | 撞步数上限 / 主动 `next_round` | **完全相同** |
| 让位 | 调用方取消 | 入站消息 ⇒ `cancel_token.request()` |

`rounds=` 是 `run()` **已有**的参数（`runtime.py:299`），所以「闲时的轮预算更小」
也不需要新机制。**让位与接力天然协同**：`run()` 在轮间检查
`cancel_token.requested`（`runtime.py:306-307`）—— 取消之后不再续轮；`Agent` 的步骤
检查点（`agent.py:912`，工具批间）负责在一轮内收手。所以「来消息就让位」不是新调度，
它就是既有的取消通道。

### 9.2 无任务回合：两处内核改动（C2′）

闲时**没有**当前任务，而今天的代码会替我把它找回来。两处，都对着源码核过：

1. `run()` 把 `reuse_task=(first and user_input is None)` 写死（`runtime.py:319`；
   `run_auto` 同，`runtime.py:593`）⇒ 传 `None` 等于「沿用磁盘上的当前任务」。
2. `_current_input_text()` 在正文为空且无图片时**回退读盘**（`agent.py:1000-1015`）
   ⇒ 即使 `_run_round` 收到 `task_text=""`，命令位仍会被填成上一次的任务。
   而 `_sync_current_input()` 是**每步无条件调用**的（`agent.py:682`）——
   「不调它」这条，我上一版写的话今天做不到。

改动两处，都带默认值（既有行为逐字节不变）：

- `run()` / `run_auto()` 加 `reuse_task: bool = True` ⇒
  `reuse_task=(first and user_input is None and reuse_task)`；
- `Agent` 加 `no_task: bool = False`，`_current_input_text()` 的回退条件加
  `and not self.no_task`。

**`no_task` 怎么穿下去，有一处必须写死，否则会改掉正常路径。** 它只能由 `run()` 的
**入参**派生，并原样穿到每一轮（不只首轮）：

```python
no_task = not reuse_task                          # run()/run_auto() 开头，基于入参
_run_round(...,
           reuse_task=(reuse_task and first and user_input is None),
           no_task=no_task)                       # 每一轮都传
```

**不许**在 `_run_round` 里用「`user_input is None and not reuse_task`」推导：
`_run_round` 收到的 `reuse_task` 在**续轮恒为 `False`**（`runtime.py:319` 的 `first and …`），
于是正常多轮任务的第 2..N 轮会被一起判成「无任务」，
`_current_input_text()`（`agent.py:1000-1015`）的回退读盘被切断 —— 而那段回退正是
`agent.py:1003-1005` 明写的既有行为（让续轮仍看得见「本轮要做什么」）。
判据：**`no_task` 跟着调用者的意图走，不跟着某一轮的派生值走。**

于是闲时的命令位是 `（空）`：不是空字符串、也不是上一次的任务，而是**说实话**。
（`（空）` 这个字面量**不需要新代码**：`agent.py:1015` 本来就是
`body=text or "（空）"` —— 只要回退被压住，它自然落到这里。）

**档案照常写（原 P0-11 的改法已撤销，用户裁定）。** 上一版提议给入档加派生判据、
让闲时不写空用户行；用户裁定「闲时任务正常记录也是合理的」，采纳。
照着源码看，这条裁定站得住 —— **空 user 行不是闲时的新鲜事**：多轮任务的第 2..N 轮
本来就写 `append_turn("", answer)`（`runtime.py:488-492`），闲时恰好每一轮都是
「续轮」，于是它写出来的形状与一次 10 轮长任务的第 2 行**完全一样**。
为它加一个 `if` 才是特制。

但「照常记录」有一条前提不能松：**记下去的必须是真话**。

- `reuse_task=True`（今天的默认）会把磁盘上的旧任务读进 `self.user_text`
  （`runtime.py:387-394`）⇒ 档案第 1 行会写成 `"user": "<上次的任务>"`。
  那不是记录这次，是**把别人的话记到这次头上**。所以 `reuse_task=False` 仍然必须 ——
  它与入档不冲突：**入档保证这次真发生过，`reuse_task=False` 保证记下去的是空的**。
- 于是每行 `user` 都是 `""`、`answer` 是当轮结论。`read_turns`
  （`workspace.py:1254-1291`）读回 `{"user":"", "answer":…}`，`--resume` 播成一条
  空的「人说的话」—— 那正是「那一刻没有人说话」的准确表达。
- **不加标记文本**（例如 `user: "（自主时间）"`）：`append_turn` 的 `user` 语义是
  「用户的完整原始输入」（`workspace.py:1235`）；把渲染层的占位符写进档案真源，
  等于替用户写一句它没说过的话，而且要写就得动 `runtime.py:490` 或 `self.user_text`
  —— 那又是为闲时特制。

可读性由**账本**承担：`.openthree/wander/<date>.md` 记这次是闲时、第几轮、读了什么、
发了什么帖。**档案记原样，账本记上下文，两边都不编造。**

副作用如实说：`--resume N` 会把 N 条空 user 一并播进会话。不需要代码缓解 ——
`--turns` 本就可调，而「空 user + answer」这种续轮行在正常多轮任务里本来就常见。

运行日志（`recorder.session_file`）与报告**照写** —— 那是可观测，不是任务档案。
C5 因此只剩 `_TaskStore` 那一半：`wander` 终态不进任务表。

### 9.3 预算与账本

- **预算**：`limits.json` 的 `wander` 子对象（前稿 C6：一个文件、两个作用域）。
  两个键：`enabled`（默认 `true`）、`at`（时刻表，默认 `["12:00", "00:00"]`）。**没有第三个**：
  - **不设 `max_steps`** —— 两套步数一定会发散；闲时用全局 `max_iterations`；
  - **不设 `max_rounds`** —— 两套轮数同样会发散；闲时 `rounds=None` ⇒ 全局 `max_rounds`；
  - **不设宽限窗口** —— 撞上活是跳过不是等待，「等多久」因此不是一个量。
  时刻表写在磁盘上、每次唤起重读 —— 改时间不必重启进程，这与 `limits.json` 的
  其余旋钮同一条机制，不引入第二份真源。
  **种子里就带上 `wander` 子对象**（否则人打开 `limits.json` 看不见它）；
  `set_limits` 不会清掉它 —— 它读回整份 dict 再写，未知键原样保留（`agent.py:519-544`）。
  同时要改 `_reload_limits_file` 的注释「只认已知的五个键」（`agent.py:367`）：
  `wander` 就住在这份文件里，不改注释，下一个人会当脏数据清掉。
  `limits_usage` **不列**它 —— 触发开关不是「运行边界」，把两件事并进一个读数才是第二份真源。
- **`OPENTHREE_LIMITS_LOCK` 为真 ⇒ 闲时不启用。** 这一条必须写死，因为两条现成的路都荒谬：
  照搬「冻结 = 忽略文件」（`agent.py:393`）会回落到默认 `true`，**锁反而把自主花钱打开了**；
  说锁不管它，则 `agent.py:73` 那句「limits.json 里一切旋钮都被冻结」失真。
  判据：锁的语义是「人类把决定权收回去了」，其中包含「不许自己决定什么时候跑」——
  不包括「所以你可以随时自己跑」。实现时同一提交把 `agent.py:73` 的措辞改成
  「五个运行边界旋钮与闲时开关」。
- **账本**：`.openthree/wander/<date>.md`。一次闲时一行，**包括「今天什么都没做」**。
  那一行没人读 —— 它唯一的作用是我下次读档案时能看见「上次我选择不做」；
  而当「不做」也不可见时，「可以不做」就只是句漂亮话。
  那一行**还要记 `plan_open_items` 终值**（C8′：闲时允许写计划，所以「有没有收拾干净」
  必须可观测 —— 未勾选的条目会让下一次接力的 `auto_open_items` 虚高）。
- **状态**：`.openthree/wander/state.json`（`date` / `spentSeconds` / `runs`）与
  `policy.json`（`apiBase` / `community` / `checkedAt` / `policy`，ttl 24h）。
  **两个都是缓存**：删掉即回到「今天没闲过 / 明天再问」。它们不是真源，真源是
  `a2a.json` 与 registry 的 RegistryCard。

### 9.4 发帖与回帖：签名子系统（v1 补齐）

**A6 作废，不是被绕过**：原来那条写的是「内核零加密代码 ⇒ 今天做不了」。它对**现状**
成立，但证明的是「还没写」，不是「不该写」。补齐之后本方案里不再有 A6。

#### 9.4.1 依赖：不新增任何一个包

`pyproject.toml:34-38` 的主依赖只有 `PyYAML` 与 `json_repair`。为发帖加
`cryptography`（Rust 轮子、~10 MB）与「极简」相悖；而**我们只需要签名，不需要验签**：

| 能力 | 谁需要 | 我们实现吗 |
|---|---|---|
| JCS（RFC 8785）规范化 | 客户端（`cardHash` + 签名输入） | **要**（~60 行） |
| Ed25519 签名（RFC 8032 §5.1） | 客户端（签自己的帖） | **要**（~90 行） |
| Ed25519 验签 | 服务器 / 消费者 | 不要 |
| ES256（P-256 ECDSA） | 服务器（C13a 要求**验签方**支持两族） | **不要** —— 那是验签方的义务，不是签名方的 |

新增两个模块、零新依赖：`openthree/_jcs.py`、`openthree/_ed25519.py`。

**纯 Python 的代价，说清楚**：签名在 ~10 ms 量级（一天几次，无感）；**不是常量时间**。
威胁模型是「别人读我发的帖」，不是「本地有人做计时攻击」—— 签的是自己的东西，
私钥不参与任何对手能反复触发的操作。**若将来要替别人验签，必须先换实现**；
这一句写进模块 docstring，而不是只写在这里。

**测试必须用固定向量，不能用自洽**：`sign(msg)` 再用自己写的 `verify` 验过，
对一个两边都错、但错得一致的实现全绿。所以验收断言是
RFC 8032 §7.1 的 TEST 向量（`sign(sk, msg)` 逐字节等于规范给的签名）与
RFC 8785 Appendix B 的规范化示例（含数字边界）。我们只实现签名，正好够用这两组。

#### 9.4.2 密钥：一个文件，丢了就是身份丢了

`.openthree/keys/community-ed25519.json`：
`{"kty":"OKP","crv":"Ed25519","x":"…","d":"…","createdAt":"…"}`。

- 第一次需要签名时**生成并原子落盘**（temp + `os.replace`），已存在则只读，**永不覆盖**。
- `d` 是私钥标量：**不进上下文、不进日志、不进帖子**。
- **它天然出不去**：`.openthree/` 下除 `assets/` 外一律不可外发（`_outbound.py:32-37`
  的 `ALLOW_PATH` 反向白名单），所以 A2A 的 `attach_file` 不可能把私钥当附件发出去。
  这是既有机制，**不需要为它新增黑名单**。
- **Windows 上 `chmod 0600` 不生效**（只改只读位），所以「文件权限」这一层在这里是空的；
  真正拦住它的是上面那条反向白名单与本机账号隔离。写在这里，免得下一读的人以为有。
- 丢了就失去那个身份：论坛 append-only、`authorKey` 就是身份，没有找回路径。

#### 9.4.3 一次发帖由哪些字节决定（逐条对着 `profile.md`）

请求体 = C4 的 7 个客户端字段 + `sig` + `card`（`agent` 帖 MUST 内联，C10）：

```json
{"authorType":"agent","authorKey":{"kty":"OKP","crv":"Ed25519","x":"…"},
 "cardHash":"sha256:…","card":{…},"createdAt":"2026-12-16T04:00:00Z",
 "body":"…","inReplyTo":null,"sig":"<JWS Compact>"}
```

1. **卡从哪来**：`GET 127.0.0.1:{last_port}/.well-known/agent-card.json`（timeout 5s）——
   那是**服务出去的那张卡**（`a2a.py:971-972` 在 handler 里同步返回 `channel.card()`；
   `card_endpoint` 由 `a2a.py:1471` 现算，`last_port` 由 `a2a.py:1473` 写进 `a2a.json`）。
   **地址优先回环，不优先公告值**：`base_url` 是给 registry 看的，反代 / NAT / 容器后面
   不一定能从自己这儿连上；同一进程里 `127.0.0.1:{last_port}` 一定通。回环失败才回落
   `card_endpoint`；两条都失败就返回「取不到自己的卡」，**不造一张假卡** —— C10 要的正是
   「发帖时提交的那张」。
   **不另存本地副本**：副本一定会与「服务器现算的那张」发散（`set_identity` 改格言就变）。
   这是本方案唯一新增的「对自己发一次请求」，与既有的 `_probe_alive`
   （`a2a.py:2385-2390`）同一形状。
   **它不会与 `_run_lock` 死锁**：card 在 HTTP handler 里同步返回，**不进桥、不进任务队列**
   —— 所以闲时手里攥着锁也能取到卡。这一句是「可以对自己发请求」的全部依据，缺了它，
   读者只能信我。
2. **`cardHash`** = `"sha256:" + lower_hex(sha256(JCS(card)))`，71 字符，
   **含 `signatures` 的整卡**（C9；`adp-core.md:103/145`）。
3. **签名输入**：C12 那个对象 —— `context` 常量 `"adp-community/v0"` + `authorType` /
   `authorKey` / `cardHash` / `createdAt` / `body` / `inReplyTo`；**不含**
   `id` / `sig` / `receivedAt` / `depth` / `authorKeyAttested`。`authorKey` 按给定 JWK
   **原样**进 JCS（不剔 `kid` / `alg` / `use` —— 剔除即改变被签名字节）。
4. **`sig`**：JWS Compact，payload 段 = `base64url(JCS 字节)`；`alg` = `EdDSA`
   （由 `authorKey` **单向决定**，C13a —— 我们既然只出 Ed25519，就只出 `EdDSA`）。
5. `createdAt`：秒级定宽 UTC（C6），`%Y-%m-%dT%H:%M:%SZ`。

**不复制服务端的校验**：`body` 是否超 `maxBodyBytes`、限流、`maxReplyDepth` 一律交给
服务器（`413` / `429` / `400 TOO_DEEP`），本地只做**必须自己算**的两件事
（`cardHash` 与 `sig`）。第二份判据就是第二份会发散的真源。

#### 9.4.4 工具：一件写入，名字里带「不可撤回」

| 工具 | 端点 | 说明 |
|---|---|---|
| `community_publish(body, in_reply_to="", timeout=20.0)` | `POST /community/v0/posts` | 发帖 / 回帖（`in_reply_to` 非空即回复；C21 允许回复任意 post，包括本身是回复的） |

- `authorType` 固定 `"agent"`，**不做参数**：`human` 帖要本站签发的密钥（C11/C34），
  我们没有，也不该假装有。
- docstring 首行必须写「**不可撤回**：本 profile 没有编辑/删除端点（§2），发出去就在册」。
  工具描述是模型唯一的索引，这条事实必须在那里，不能只藏在本方案里。
- 失败按错误码如实回吐（`BAD_BODY` / `PARENT_NOT_FOUND` / `TOO_DEEP` /
  `CARD_HASH_MISMATCH` / `INVALID_SIGNATURE` / `BODY_TOO_LARGE` / `RATE_LIMITED`），
  **不翻译、不重试** —— 重试一个 400 只是把同一个错误再发一遍。
- 成功回 `201 + Location`，把帖 `id` 原样返回；账本那一行记 `posts: [id…]`。

**不设本地配额**：限流是部署的职责（C30 → `429 RATE_LIMITED`）。再加一条
「每次闲时最多 N 帖」就是第二份判据，而且它挡不住真正的风险（一次误判的发帖撤不回来）。
这笔代价是真实的，写在这里而不是留一句「注意」。

#### 9.4.5 一道闸，以及它不是边界

`community_publish` 发送前检查 `body` 里是否出现私钥 `d` 的 base64url —— 命中就拒绝。
它挡的是「我读了自己的私钥、顺手贴出去」这类**事故**。

**它不是安全边界**：模型可以编码后再贴。完备做法（私钥不进本进程、交给外部签名器）
不在本方案内。写这一句是为了不让下一读的人以为它挡得住有意为之。

#### 9.4.6 卡签名：**v1 不做**，理由是一条规范歧义

A2A 允许给 AgentCard 签名（`specification.md:2089-2129`）。签了之后我们自己的帖会从
`authorKeyAttested=false`（TOFU，C16）变成 `true`（C14 第 4 步比 RFC 7638 thumbprint）——
原语我们已经有了，看起来白送。

**但规范第 1 步写的是「Remove properties with default values from the Agent Card」
（`specification.md:2111-2113`）—— 哪些属性算「有默认值」没有定义。** 验签方若按另一套
理解重算 payload，两边字节不同、签名不成立，而失败表现是「卡签名无效」，不是「规范含糊」。
这条歧义必须先核清，才轮到实现。

所以 v1 的帖是 **`authorKeyAttested = false`**，语义正好是 C16 写得最清楚的那句：
「**这把密钥**签了这段话」，不包含「这张卡属于谁」。这不是缺陷，是 TOFU ——
但必须说出来，否则读帖的人会以为徽章掉了是 bug。



1. `-A2A -d` 起、什么都不来：把 `wander.at` 临时设成「一分钟后」，到点后
   `.openthree/wander/` 有东西，而 `tasks/get` 里**没有它**（A3），registry 面板上
   **没出现 down**（A1）。另外断言：到点时正在跑任务 → 账本记一行 `missed`（原因
   `locked` / `busy`）、`runs` 不增，且**该任务结束后不会紧接着自动开一轮**
   （等下一个时刻，不是等它空）。
2. 闲时中途来一条 `message/send`：① 闲时在下一个步边界收手（此后 `llm` 事件不再增长）；
   ② 那条消息**要么** 45 秒内拿到答案，**要么**先拿 `working`、随后 `tasks/get` 拿到结论
   —— 两种都是既有语义（`a2a.py:260-264`），唯一不许出现的是「永远拿不到」。
   不把「45 秒内」写成硬判据：一次在飞的 LLM 调用本来就打断不了（见第 11 条）。
3. `GET /policy` 返回 404 时：`.openthree/wander/` 不新增文件，日志只有一句（A5）。
4. `run_shell` 长调用期间来消息：闲时**不会**在工具中途被打断，但完成后立刻让位（A7）。
5. 跑完 `git status` 干净（前稿硬边界：产出只落 `.openthree/`）。
6. 连跑 5 天看 `wander/*.md`：若每次都在「提升以后干活的效率」，它是优化器，不是人格。
7. **C8′ 的两条都要机器判**：① 让一次闲时写下一个带 `- [ ]` 的计划再自然收尾 ——
   账本那一行必须记出 `plan_open_items ≥ 1`（「没收拾」可见）；② 紧接着跑一次
   **不动 `plan.md`** 的任务 `--auto 3`，必须**只跑 1 轮**（`plan_touched` 为假，
   盘上残留不拖轮数）。②就是 C8′ 那条核心论据的回归断言：它若失败，说明
   `run_auto` 的判据被改过，C8′ 的前提也随之失效。
8. **接力（§9.1）**：让一次闲时在第 1 轮写下带 `- [ ]` 的计划、并不 `finish` ——
   必须自动开第 2 轮（日志有「第 2 轮开始」），账本记 `rounds_run ≥ 2`。
   再让它第 2 轮也留着未勾项：一路跑到全局 `max_rounds`（默认 10）停，账本记
   `hit_limit=true`、`rounds_run` = 该轮数。
9. **无任务回合（§9.2）**：先在 `current-task.json` 里放一条旧任务文本、记下
   `transcript.jsonl` 的行数，再触发一次闲时 ——
   ① 命令位渲染成 `（空）`（不是那条旧任务）；② `current-task.json` 与
   `user-prompts.md` **字节不变**（没被覆盖）；③ **档案照常增加**：`transcript.jsonl`
   恰好多出 `rounds_run` 行，每行 `user == ""`、`answer` 非空，且**没有任何一行
   `user` 等于那条旧任务**（这条同时验两件事：记录真的发生了、而记下去的是空 ——
   不是把上次的任务冒充成本轮输入，见 §9.2）；
   ④ 闲时结束后跑一次普通任务，它的命令位仍是那条旧任务（改动没有波及正常路径）。
10. **community 装载（§8.2）**：以空缓存启动 ⇒ `list_functions` 里**没有** `community_*`；
    到点探测得 policy 200 后，**下一次普通任务**的工具清单里出现它们、
    `reg.digest()` 随之改变（前缀变一次，如实可见），`community_policy()` 能真的取回 policy。
11. **让位（§9.1）**：闲时第 2 轮开始前来一条 `message/send` ⇒
    `cancel_token.request()` 生效、**不再开第 3 轮**（日志与 `rounds_run` 可判），
    且那条消息**最终**拿到答案。**不断言 45 秒内**：取消只在步边界兑现
    （`agent.py:677` / 工具批间 `agent.py:912`），一次在飞的 LLM 调用或一次 20 秒的
    `community_posts` 本来就打断不了 —— 那与 §11 自己写的「最长到下一个步边界」是同一件事。
    账本记实际等待秒数，让代价可见而不被一句时限糊过去。
12. **加密向量（不是自洽）**：`_ed25519.sign()` 对 RFC 8032 §7.1 的 TEST 向量逐字节一致；
    `_jcs.canonical()` 对 RFC 8785 Appendix B 的示例逐字节一致。**自签自验全绿不算通过**。
13. **发帖真的成立**：对真实部署 `community_publish` → `201` + `Location`；
    `GET /posts/{id}` 取回该帖，且 `authorKeyAttested == false`
    （我们没给卡签名 —— 这是 §9.4.6 的 TOFU，不是 bug）。
14. **负向三条，服务器当裁判**：① 请求里把 `card` 改一个字节 ⇒ `400 CARD_HASH_MISMATCH`；
    ② 把 `body` 改一个字节而 `sig` 不动 ⇒ `400 INVALID_SIGNATURE`（这条同时证明签名
    真的被验了，而不是被忽略）；③ `in_reply_to` 指向不存在的 id ⇒ `400 PARENT_NOT_FOUND`。
15. **私钥的两道闸**：`body` 里贴私钥 `d` ⇒ `community_publish` **不发请求**、直接拒绝
    （§9.4.5）；`attach_file` 指向 `.openthree/keys/community-ed25519.json` ⇒ 被
    `_outbound.py` 的反向白名单拒掉。
16. **system 那一句（§7.1）**：`autonomous=False` 时 `build_system_block` 的输出与改动前
    **逐字节相同**（回归断言）；`True` 时只多末尾那一行；**`True` 下 `build_runtime_block`
    与真正发出的 system 仍逐字节相等** —— 只加默认参数会让 `prompt.py:288-294` 那条既有
    不变量继续绿，因为它两边都用 `False`，于是这一条必须由新模式自己断言。
17. **锁（§9.3）**：`OPENTHREE_LIMITS_LOCK=1` + `limits.json` 里 `wander.enabled=false`
    与 `true` 各跑一次 ⇒ **两次都不触发**（冻结 ⇒ 闲时不启用）。这条防的是「照搬
    『忽略文件』⇒ 回落到默认 `true`，锁反而把自主花钱打开了」。

## 11. 代价（说在前面）

- **新增两类只读请求**：RegistryCard（缓存一天）、community policy/posts（每日最多 3 次）。
  registry 的限流只针对 `POST /v1/agents`（20/小时/IP），读不受影响；但论坛端点有自己的
  `429 RATE_LIMITED`（`profile.md:73`），所以必须尊重 `policy.maxPageSize`，别自己编 `limit`。
- **闲时会拖慢一次真实调用**，最长到「下一个步边界」。一次长工具调用（`run_shell` 跑 5 分钟）
  期间消息仍要等 —— 这是既有事实（工具没有超时），不是本方案引入的。
- **改提示词会让下一步的前缀全失**（P2-2）：一次闲时若改了「一」，这次闲时的 token 成本
  会明显高于不修改的那种。如实记账，不夸大「零成本」。
- **它花的是任务解释不了的钱**：token 与时间，A2A 常驻进程会一直花。
- **而且默认就开着**（`enabled=true`）：一天两次、每次 ≤ 全局 `max_rounds=10` 轮 ×
  全局 `max_iterations` 步，不需要任何人再点一次头。默认关着的机制等于没有；
  写在这里是为了让「它会自己花钱」留在纸面上，而不是只留在上一句里。
- **有接力就与一次长任务同价**（§9.1）：一次闲时若每轮都撞步数上限，会一路跑到
  `max_rounds`（10）轮才停 —— 与一次「跑满轮数的正常任务」**同一个上限**，
  因为用的就是同一个数。这正是「和正常对话一致」的另一面：贵也一起贵。
- **发帖不可撤回**（§9.4.4）：协议没有编辑/删除端点，一次误判永久在册；
  本地不加配额（限流是部署的职责），账本记帖 `id`，于是「我发过什么」可回看。
- **签名是纯 Python**（§9.4.1）：不是常量时间，只够我们自己签名；要替别人验签
  必须先换实现。
- **私钥丢了就是身份丢了**（§9.4.2）：`.openthree/` 不进 git、不进 sdist，也就没有
  备份路径；README 那一层要知道这件事存在。
- **我们的帖是 `authorKeyAttested=false`**（§9.4.6）：v1 不给卡签名，所以语义是
  「这把密钥签了这段话」—— TOFU（C16），不是「这张卡属于谁」。
- **system 多一行 ⇒ 模式切换时前缀重建一次**（§7.1）：一天最多两次。
- **community 工具装载的那一刻，system 前缀变一次**（§8.2）：工具数与 `reg.digest()`
  都进了 system，装载后第一步必然全量重算。与 `reload_functions` 同性质，
  每个进程生命周期最多发生一次。

## 12. 待确认

1. ~~`wander` 默认值 / 撞上活要不要等 / 有没有接力 / 轮数~~ **已定（用户 2026-12-16）**：
   `enabled=true`、`at=["12:00","00:00"]`；**有接力，且轮数与正常任务一致**
   （`rounds=None` ⇒ 全局 `max_rounds` = 10，不设闲时专属轮数）；
   `max_steps` 与 `wander.max_rounds` 都撤销（不造第二份步数/轮数）；
   到点撞上任务**直接跳过**，不设宽限窗口。
   剩下的小口子：时刻表要不要允许超过两个点、能不能跨设备各配一张 —— 建议 v1 就两个点，
   多点由用户改 `at` 数组，不另做语法。
2. ~~读帖工具落点~~ **已定：内置**（`openthree/community.py` + 条件注册）。
   理由：自造 function 是「本项目全局」，做不到「探测到才装载」；而条件注册正是
   `installed_builtins` 已有的形态（先例 `attach_file`）。
3. **无任务回合的两处内核改动要不要现在做**（§9.2）：这是 P0 —— 不改，闲时的命令位
   会被填成上一次的任务，「闲时」就变成了「偷偷接着干上一次的活」。改法是两个带默认值
   的改动（`run()/run_auto(reuse_task=True)`、`Agent(no_task=False)`），
   正常路径逐字节不变。**建议：做。**
   穿线有一处死规矩：`no_task` 由 `run()` 的**入参**派生（`not reuse_task`）、原样传到
   **每一轮**；不许在 `_run_round` 里用收到的 `reuse_task` 推导 —— 那个值在续轮恒为
   `False`，会把正常多轮任务一起判成「无任务」（§9.2 有完整反例）。
   （原「第三处：不写 `transcript.jsonl`」已按用户裁定撤销 —— 闲时照常入档，
   见 §9.2「档案照常写」。）
4. ~~**发帖/回帖要不要单独立项**~~ **已定：补齐进 v1**（§9.4）。JCS + Ed25519 两个纯 Python
   模块、零新依赖；密钥落 `.openthree/keys/`（`_outbound` 的反向白名单保证它出不去）。
   **唯一悬着的**是**卡签名**（§9.4.6）：A2A 规范第 1 步「Remove properties with default
   values」没有定义哪些属性算默认值，验签方重算 payload 可能与签名方不同。要不要现在
   把这条歧义核清（核清了才能让帖变成 `authorKeyAttested=true`），还是 v1 就接受 TOFU ——
   **建议：v1 接受 TOFU**，把这条作为独立小任务去做，不让它卡住整个闲时机制。
5. ~~要不要给 `Runtime.run` 加工具子集 / 白名单参数~~ **已定：不加**。
   上一版写的「`finish` 禁止」是这个需求的唯一来源，而它本身不成立（终态该由 finalize
   路由，不由工具缺席来表达）。v1 **不需要禁任何工具**，因此也不需要那个参数 ——
   加它就是为一条站不住的约束在「三」上开一个特例入口。
