# openthree 做成 LinkML + OWL 原生：自举 · 存量 · 原生

> 2026-12-28。**只落文档，未改代码。** 凡标「实测」的在这台机器上跑过（命令与读数见 §2.3 / §3.1）；
> 标「待实测」的是我**不凭记忆断言**的条目，列在 §8，装上 linkml 后必须逐条验。
> 上一份：`docs/owl-linkml-fusion-proposal.md`（融合的四道判据 C1–C4、三条硬规矩仍有效；
> **一条被本文 supersede**，见 §3.3）。

## 结论

1. **三个目标是同一条链的三个刻度，不是三件事**：
   **G1 自举**（一份 schema + 一个通用 runner，在 275 场真实记录上证明「能抓出真问题、且约束来自
   schema 而非硬编码」）→ **G2 存量**（`.openthree/` 每个**真源**的形状收进 `openthree/ontology/`）
   → **G3 原生**（本体成为和 `limits.json` / `system-prompts.md` 同级的对象：seed 进工作区、
   每步在处境里有一行、可写可回滚、**写路径按 schema 校验**）。**顺序不可颠倒**：先证明一次，
   再谈全库，最后才动内核。
2. **「原生」= 本体是磁盘上的一等状态，不是提示词里的一段话。**
   把本体全文塞进 system prompt 会让 prompt 字节随本体变（缓存前缀失守）——**不做**。
   做法与 `plan.md` 同构：磁盘即状态、每步重读、处境里有一行、需要时 `read_ontology` 调出来。
3. **分工不变**：**闭合投影（JSON Schema）管写入闸门**（毫秒级、闭合世界），
   **OWL 管一致性复核**（秒级、开放世界、要 JVM）。**写路径上永远不用 OWL** ——
   开放世界判不了「这个 JSON 合不合规」，这是上一份 §五 已经写死的。
4. **两个硬约束必须摆到台面上**（都已在 §九 拍板，实测见 §八）：
   - **linkml 装不上，G1 就不成立**（当时实测 `pip install linkml --dry-run` **>300 s 解析未完成**；
     换镜像后几十秒装完，见 §八 第 7 条）。
   - **`jsonschema` 当时不在 `pyproject.toml` 的 dependencies 里** —— 已拍板进（§九-2），
     现在是 dependencies 里的一行。
5. **一条既有决策要改（谁改谁写清）**：上一份 §4-3 是「生成物不入库、不直接改」。
   G2/G3 要求**没有 linkml 也能校验**（写路径不可能每次起一个 venv），所以投影**必须随包分发**。
   改法不是放弃规矩，而是把它变强：**投影可以入库，但必须能重新生成且逐字节一致**，
   由 `python -m openthree.ontology.build --check` 判红，并挂进 `release_verify` 与 `self_test`（§3.3）。

---

## 一、三个目标各自「做完」长什么样（可判的定义）

| | 目标 | 「做完」的判据（**可反驳**，不是形容词） |
|---|---|---|
| **G1 自举** | `ontology_audit` 的每条检查都来自 schema / axioms，工具本身**零 per-field 逻辑** | ① **正例**：275 场 `session-*.json` 全绿；② **反例**：5 种注入故障各被抓住（未声明字段 / 枚举越界 / 缺必填 / 跨字段冲突 / 类型错）；③ **反证**：从 schema 删掉一条约束 → 对应故障**必须漏过**（证明检查真的由 schema 驱动，不是另一个 handler 层偷偷硬编码） |
| **G2 存量** | `.openthree/` 每个**真源**都有 schema；`ontology_audit` 一次跑完整个工作区 | ① 存量地图（§3.1）里每个 ✅ 行有 schema 且能跑；② 未覆盖的进**白名单**（数据文件，每条带 `reason` + 日期，报告打印条目数）；③ 白名单之外无遗漏 |
| **G3 原生** | 本体是工作区一等状态 | ① 新工作区 `Workspace.init()` 就带本体（seed）；② 改本体后下一步处境显示新版本号；③ 写坏 state 的调用**被拒并指名 slot**；④ `write_ontology` 有 history、可读回、可回滚 |

按这个看：**G1 是 G2 的缩小版**（一个域），**G3 是 G2 接进内核**（把校验从「事后审计」搬到「写前闸门」）。

> 上一份里写的「274 场全绿 = 收益 0 = 停」在 G2 的语境下要改口：全绿**不等于**失败
> （存量目标本来就是「让形状显式」）。但 **G1 的证明必须含故障注入与反证**——
> 只有正例全绿不叫证明，叫「什么都没查出来」。

---

## 二、G1 自举：怎么做

### 2.1 形态：一个 runner + 一份 schema + 两档

```
.openthree/functions/ontology_audit.py     ← 通用 runner（不含一条 per-field 逻辑）
openthree/ontology/o3-session.yaml         ← 形状（LinkML，唯一真源）
openthree/ontology/axioms.ttl              ← 定义（OWL，只放 LinkML 表达不了的）
openthree/ontology/targets.yaml            ← 归属表：哪个 schema 管哪类文件（**数据，不是代码**）
```

runner 的四步（每步都可单独失败，末行必须三态结论）：

1. **读 `targets.yaml`**（工作区本体目录里的归属表）找到「这类文件归哪份 schema 管」——
   **runner 里不许出现「文件名 → schema」的 if**（那正是「道：无硬编码智能」要拦的东西）。
2. **schema 自检**：交给 linkml 的 lint（引用完整性 / `is_a` 环 / `identifier` / 枚举取值）。
   **没有 linkml → 报 `无法判定 —— 缺 linkml`，不自己写一套**（自己写＝第二份校验实现，
   与下面的「删约束反证」直接冲突）。
3. **生成投影**：子进程调独立 venv 里的 linkml `gen-json-schema` → JSON Schema；
   有**入库投影**且未过期则直接用（过期的判据见 §3.3）。
4. **C3 数据闭合校验**：`jsonschema` 跑数据 → 未声明字段 / 取值越界 / 缺必填 / 类型错。
5. **`--dl` 档**：`gen-owl` → 并上 `axioms.ttl` → owlready2 + HermiT → C2（IRI 对齐 + 并集无矛盾）/ C4（两条 golden test）。
   **必须传 `timeout`**（内核调工具没有超时）。

**跨字段约束**（实测过的那条：`ended_at` 为 null 的 4 场**全部** `status=running`）在 LinkML 里怎么写，
是 §8-6 的待实测项；写不出来就进白名单，**不许静默**。

### 2.2 自举的三道证明（这就是「可行性」）

| | 做什么 | 期望 |
|---|---|---|
| **正例** | 拿 `session-*.json` 全量（现 275 个）跑一遍 | 全绿；若有红，逐条定性（是数据错还是 schema 错） |
| **反例** | 5 份注入故障的夹具：多一个未声明字段 / `status: "zzz"` / 删掉 `session_id` / `ended_at=null` 且 `status=done` / `steps` 写成字符串 | **5/5 被抓住**，报错指名 slot |
| **反证** | 从 YAML 删掉 `status` 的枚举约束（或删掉 `pattern`），重新生成投影，再跑同一份故障夹具 | 对应那条故障**必须漏过** |

**反证是这条链上最关键的一步**：没有它，「由 linkml 驱动」只是一句自我描述；
有了它，检查的来源被钉死在 schema 上——**删掉约束，检查就真的消失**。

### 2.3 闸门：linkml 装不上（实测）

| 读数 | 命令 | 说明 |
|---|---|---|
| wheel 568 kB，**瞬时**（缓存命中） | `pip download linkml --no-deps` | 网络不是问题；`linkml-1.12.2-py3-none-any.whl` |
| **>300 s 解析未完成**（被超时强杀） | `pip install linkml --dry-run --report …` | 卡在**依赖解析**，不是下载 |
| venv 里 900 s 未装完；`owlready2` 300 s 超时 | 上一轮实测 | 依赖树大 |

**三条路，按代价排**：

- **a. 长超时后台装**（30–60 分钟，独立 venv、pin `linkml==1.12.2`）——本轮已后台起，日志在 `.openthree/tmp/linkml_install.log`。
- **b. 只装最小集**：`gen-*` 生成器在 `linkml` 主包里，躲不掉；`--no-deps` 手补依赖是维护地狱，不选。
- **c. 不依赖 linkml 就能先做的部分**：写 YAML（`PyYAML` 已装）、写 `axioms.ttl`、写 runner 骨架、
  写 5 份故障夹具 —— **除了「生成投影 + DL 推理」，其余全可以先落**。

**诚实的结论**：G1 的可行性证明卡在一个安装上。**不要写一个假的「linkml 驱动」**——
用 PyYAML 读 YAML 再另写一套校验逻辑，那是第二份实现，正是本方案要避免的东西。
装不出来就如实报「G1 未证」，不报「通过」。

---

## 三、G2 存量：怎么做

### 3.1 存量地图（实测目录画像，2026-12-28）

**真源要 schema，派生不要，代码不要。** 这张表就是 G2 的地图：

| 路径 | 性质 | schema | 备注 |
|---|---|---|---|
| `logs/session-*.json` | 真源（记录） | ✅ **先做** | 实测 **275 个**（会话在增，schema 不依赖具体数字） |
| `logs/evolution.jsonl` | 真源（事件流） | ✅ | 追加写，一行一条 |
| `logs/trace.jsonl` | 真源 | ✅ | 同上 |
| `identity.json` | 真源 | ✅ | 5 键（name / motto / born_at / updated_at / renames） |
| `limits.json` | 真源 | ✅ | 5 键，**全可空** |
| `context.json` | 真源 | ⚠️ 可选（低优先） | `budget_chars` / `auto_fold`，3–5 键 |
| `workspace.json` | 真源（版本戳） | ⚠️ 可选（低优先） | `schema` / `kernel_version` / `seeds{path→sha256}` / `written_at` |
| `memory/memory.jsonl` | 真源 | ✅ | |
| `prompts/current-task.json` | 真源 | ✅ | |
| `prompts/*.md`（含 `plan.md`） | 真源，**正文自由** | ⚠️ 只校「文件在不在 / plan 的 checkbox 语法」 | **不锁正文** |
| `functions/*.py` | 真源（代码） | ❌ | schema 化源码 = 第二份拷贝（违「二」）；清单是派生的 |
| `three-report.html`（实测 42 MB） | **派生** | ❌ | 生成物不是真源 |
| `logs/tool-output/` `logs/events/` `logs/sessions/` | 派生 | ❌ | |
| `wander/*.md`（7） | 真源（自由文本） | ⚠️ 只看命名 | |
| `channels/` `keys/` `scratch/` `assets/` | 协议 / 密钥 / 临时 | ❌ | 不是数据模型 |
| `ontology/`（新增） | 真源 | ✅ 本体自己也要有自检 | |

**「不做的」和「做的」一样重要**：把 42 MB 派生报告也做成 schema 是浪费；
把 `functions/*.py` 源码 schema 化是造第二份真源。

### 3.2 包结构（随 wheel 分发）

```
openthree/ontology/
  __init__.py
  openthree.yaml      ← 入口（LinkML imports 各域）
  session.yaml        ← logs/session-*.json
  state.yaml          ← identity / limits / context / workspace
  logs.yaml           ← evolution / trace
  memory.yaml
  targets.yaml        ← 归属表（数据）
  axioms.ttl          ← 定义层（等价类 / 互斥）—— 与 YAML 并列、同样由 agent 写
  build.py            ← 生成投影 + --check（开发 / 发布时用）
  projections/        ← 生成物（随包分发，见 §3.3）
```

**为什么进 wheel**：G3 要它每步都在；用户装 openthree 就该有本体，而不是每个工作区自己写一份。
**代价**：schema 成了公共 API 的一部分 —— 类/槽的删改按 semver 走（breaking）。

打包要实测的一条：非 `.py` 数据文件靠 `MANIFEST.in`（现在只有 `docs *.md` 那条）还是
`[tool.setuptools.package-data]` —— §8-8。

### 3.3 投影入库：规矩改一条，理由是变强

上一份 §4-3 写的是「**生成物不入库、不直接改**」。G2/G3 要求**没有 linkml 也能校验**
（G3 的写路径闸门不可能每次起一个 venv），所以投影**必须随包分发**。

改法：

- **新规矩**：**投影可以入库，但必须能重新生成且逐字节一致**。
  判据 = `python -m openthree.ontology.build --check`：重新生成到 tmp → 与入库版 diff → 不同则判红；
  挂进 `release_verify` 与 `self_test`。
- **为什么这不违反「二（单一真源）」**：投影是**源 schema 的纯函数**（可重算、可 diff），
  缓存不是真源。**判据的存在就是这次证明** —— 没有那条 check，「入库的投影」就真成了第二份。
- **直接改生成物在机器上不可能通过**：改了 YAML 没重生成 → check 判红；直接改投影 → check 判红。
  比「不许直接改」这句措辞强。
- **过期的判据（廉价、不要 linkml）**：工作区 YAML 的 mtime 比入库投影新 → 报
  「投影过期，先 `build`（要 linkml）」，**不静默用旧的**。
- **`targets.yaml` 的一致性也归 check**：它的每个值必须是一个存在 schema 的 `id` ——
  否则归属表自己就成了第二真源。
- **闸门 vs 工作区 YAML 谁说了算**（详见 §4.2 接缝 C）：**闸门读入库投影；
  工作区 YAML 是审计与推理的真源**。于是分界是一条诚实的话：**数据变更不要 linkml，形状变更要 linkml**。

### 3.4 「能满足我之后的迭代需求」怎么兑现（约定 + 判据）

不是一句承诺，是两条：

- **约定**：要在 `.openthree/` 里落新文件 / 新字段 → **先改 `openthree/ontology/*.yaml`，再改代码**。
  schema 是数据形状的唯一入口。
- **判据**：`ontology_audit` 对真实工作区跑一遍，出现 `未声明字段` = 这次迭代没登记形状（**该红**）。
  报错文案必须指名 slot 并说「下一步去改哪个文件」。
- **扫描范围**：runner 扫**工作区**的 `ontology/`（由 `targets.yaml` 指路），**不是包内的固定清单** ——
  否则 agent 自己加的域永远扫不到，自造就断了。

**这条约定的代价明写**：schema 与记录器的字段集必须**在同一次变更里**改。
「未声明字段判失败、不判警告」的代价（自己加字段时会判红）上一份已经写明，这里延续。

### 3.5 依赖决策表（已拍板，见 §九）

| 包 | 用途 | 现状 | 建议 |
|---|---|---|---|
| `PyYAML` | 读 YAML | **已在 dependencies** ✅ | 不动 |
| `jsonschema` | 跑闭合校验（G3 写路径要它） | 本机装了，**不在 dependencies** | **建议进 dependencies**（纯 python 单包） |
| `linkml==1.12.2` | 生成投影 + C1 | 未装，解析 >300 s | **optional extra `[ontology]`**，不进运行时依赖 |
| `owlready2` + Java | DL 一致性 / 归类 | 未装，Java 在（Corretto 1.8） | optional，只在 `--dl` 复核时 |
| `rdflib` / `pyshacl` | SHACL | 未装 | **不用**（走 JSON Schema 那条路） |

**已拍板进 dependencies（§九-2）**。配套的硬规矩不变：装上之后 `jsonschema` 若不可用，
G3 的写路径闸门**如实显示「不可用」**，**不许**另写一个校验器顶上去
（那会变成第二份实现，与 G1 的反证直接冲突）。

---

## 四、G3 原生：怎么做

### 4.1 先看「自演化」的骨架 —— 本体要长成同一个骨架

自演化今天已有的六件，骨架完全一致（**磁盘即状态、每步重读、可写可回滚**）：

| 机制 | 磁盘真源 | 谁写 | 回头看 |
|---|---|---|---|
| 提示词 | `.openthree/prompts/system-prompts.md` | `write_system_prompt` | `history/` + `list_prompt_versions` + `restore_system_prompt` |
| 运行边界 | `.openthree/limits.json` | `set_limits` | 处境每步一行 |
| 身份 | `.openthree/identity.json` | `set_identity` | 处境 / 身份卡 |
| 上下文策略 | `.openthree/context.json` | `context_budget` | `context_usage` |
| 工具 | `.openthree/functions/*.py` | `write_function` | `reload_functions` / `list_functions` / 演化史 |
| 记忆 | `.openthree/memory/memory.jsonl` | `remember` | `recall_memory` |

**本体要补的正是第七件**：

| 本体 | `.openthree/ontology/{openthree.yaml, axioms.ttl}` | `write_ontology` | `history/` + `read_ontology` + 处境一行 |

**写它的只有 agent 自己**（`write_ontology`，`axioms.ttl` 一样）—— 和提示词演化同一条路：
**没有人类在环**。形状变更就是 agent 的自演化，改坏了靠 `history/` + 写回旧版回滚。

### 4.2 三个接缝（都要改内核，但都很小）

**接缝 A —— seed。** `Workspace.init()` 把 `openthree.yaml` + `axioms.ttl` 铺进 `.openthree/ontology/`，
像 `system-prompts.md` 那样在 `workspace.json` 的 `seeds{path→sha256}` 里记 hash（机制已存在，实测过）。
**唯一真源在工作区**（`.openthree/ontology/`），包内那份只是 seed，**只在缺文件时用**。

**读回**：`read_ontology()`（默认读 `openthree.yaml`，可指名文件）；改过什么直接看
`.openthree/ontology/history/ontology-<时间戳>.yaml`（用已有的 `read_file`）——
**不再新造 `list_ontology_versions` / `read_ontology_version`**（省两个工具）。回滚 = `write_ontology` 写回旧版。

**接缝 B —— 处境一行。** 像「上下文：…」「运行边界：…」那样加一行：

```
本体：openthree@<sha8> · 2 个 schema · 4 个域
```

**只做 stat + hash，不解析 YAML**（每步解析 5 份 YAML 是白花的毫秒，且没必要）；
完整校验是 `ontology_audit` 的事，按需跑。**不进 system prompt**（见 §4.5）。

**接缝 C —— 写路径校验（「驱动」真正咬住的地方）。**
内核里那几个**由 agent 自己写状态**的函数（`set_limits` / `set_identity` / `context_budget` /
`remember`）在**落盘前**先用**入库投影**（`openthree/ontology/projections/*.json`）+ `jsonschema` 校验：
- 过 → 落盘；
- 不过 → **拒绝**，报「slot `X` 期望 Y，拿到 Z」。
- **覆盖范围要说清**：只覆盖「agent 自己写的 state」。内核写的 `logs/*.json` 不在闸门内 ——
  它们只被 `ontology_audit` 审计（每步都多一道校验会拖慢循环，而日志是内核自己产的）。

**闸门读的是入库投影，不是工作区 YAML** —— 这条必须写死：
agent 用 `write_ontology` 改了工作区 YAML 之后，**闸门的行为不变**（要 linkml 重生成投影才变）；
两者不一致时（工作区 YAML 比投影新）报「投影过期」。**形状变更要 linkml，数据变更不要**。
**不是 OWL** —— 开放世界判不了「这个 JSON 合不合理」。

### 4.3 逃生口（不写清楚就是自埋）

`write_ontology` **只做语法检查**（YAML 能解析、有 `id` / `name` / `classes`），
**不用 schema 校验 schema**。

理由：若 schema 本身也过闸门，写坏 schema → 全部写入被拒 → **死锁**，
包括「改回 schema」的那次写入也被拒。这和 `write_system_prompt` 必须先能写坏再回滚是同一个道理。

### 4.4 「原生」是自律，不是铁笼（必须承认的事实）

本体**可写** + 校验**也用它** = agent 可以改 schema 让自己通过。
这和今天的 `write_system_prompt` 是**同一种「自律而非铁笼」**。
要铁笼就加 lock（像 `OPENTHREE_LIMITS_LOCK` 那样）——**显式配置才生效，不设默认**。

### 4.5 与缓存前缀的关系

- **不把本体全文塞进 system prompt**：那会让 prompt 字节随本体变，且每步多字节。
- 模型要知道当前本体：**处境一行**（版本号）+ 需要时 `read_ontology` 调出来（与 `read_plan` 同构）。
- 代价明写：模型得**主动去读**，不是自动灌进上下文。这正是「只在做某件事时才需要的，写成一个 function」。

---

## 五、分期（每条带判生死）

| | 做什么 | 依赖 | 判生死 |
|---|---|---|---|
| **P0 自举** | 装 linkml（后台长超时）→ `session.yaml` → `gen-json-schema` → 275 场正例 + 5 故障注入 + **删约束反证** | linkml（要装） | **装不出来 → G1 未证，停**；故障注入抓不住 → 停 |
| **P1 工具** | `.openthree/functions/ontology_audit.py`（tier 0：schema 自检 + C3；`--dl`：C1/C2/C4） | `jsonschema`（本机有） | 形态同 `release_verify` / `stale_code_check` / `community_selfcheck`（分层读数 + 末行 `结论：…`） |
| **P2 存量** | `openthree/ontology/` 各域 schema + 存量地图落地 + 白名单 | 无新依赖（PyYAML） | 每个真源文件有归属；白名单有数、每条带理由 |
| **P3 投影入库 + check** | `build.py --check` 挂进 `release_verify` / `self_test`；`MANIFEST.in` 收数据文件 | linkml（只在开发 / 发布时） | 重算后逐字节一致 |
| **P4 原生** | seed + 处境一行 + `write_ontology` / `read_ontology` + 写路径校验 | `jsonschema`（**建议进 dependencies**） | 改本体 → 下一步处境变；写坏被拒且指名 slot |

**P0/P1 是自造层**（`.openthree/functions/`，不进内核、不进 wheel）；
**P2/P3 进 `openthree/`**（进 wheel，要版本号 + 发布）；
**P4 是内核改动**（`workspace.py` / `builtins.py` / `prompt.py` / `runtime.py`），属 `0.15.0`。

---

## 六、不做什么

- **不把 OWL 放进写路径**（开放世界判不了合规）。
- **不让本体进 system prompt**（字节随本体变）。
- **不给派生 / 代码做 schema**：`three-report.html`、`logs/tool-output/`、`functions/*.py` 源码。
- 不引入 SPARQL 端点 / 图数据库 / 第二份索引。
- 不把推理结论回写 schema / 数据（上一份 §4-1 仍有效）。
- 不形式化不可判的东西（「模型相信 P」「agent 的意图」）——只作披露字段。
- **P4 之前不动 `openthree/*.py`**（本方案只落文档）。

---

## 七、成本与收益（诚实）

| 指标 | 影响 | 依据 |
|---|---|---|
| 准确性 | **↑** | 闭合校验 + 故障注入全抓 + 删约束反证 |
| 稳定性 | **↑（有条件）** | pin 版本 + `build --check` 守投影 + 判据固化 |
| 效率 | **↓** | 装 linkml 解析 >300 s；DL 起 JVM；每步 stat 一次（可忽略） |
| 依赖面 | **↑** | `jsonschema`（建议进）+ `linkml`（optional） |
| 维护面 | **↑** | schema 成公共 API；记录器字段变更要跟 |

---

## 八、实测结果（2026-12-28，装上 linkml 1.12.2 之后）

| # | 问题 | 实测 |
|---|---|---|
| 1 | 生成器 CLI | `gen-json-schema` / `gen-owl` / `gen-python` / `linkml-lint` / `linkml-convert` / `linkml-validate` 全在 Scripts 下；也可 `python -m linkml.generators.jsonschemagen <yaml>` |
| 2 | class 能否声明 `disjoint_with` | **未测**（P2 阶段） |
| 3 | `gen-owl` 保真度 | **未测**（P2 阶段） |
| 4 | `gen-json-schema` 对 `any_of` | **支持**：生成 JSON Schema 的 `anyOf`；`exactly_one_of` → `oneOf` |
| 5 | IRI 生成规则 | **未测**（C2 依赖它，未验前 C2 报「无法判定」） |
| 6 | 跨字段约束怎么写 | **三条路里只有一条走得通**（见下） |
| 7 | `pip install linkml==1.12.2` | 直连 PyPI 31 KB/s（owlready2 sdist 27.4 MB 要 15 分钟）；清华镜像 ~1 MB/s，几十秒装完。拉了约 70 个包，把 pydantic 2.12.5 → 2.14.4、typing-extensions 4.15 → 4.16；**既有 977 测试仍全过** |
| 8 | wheel 收非 `.py` | `[tool.setuptools.package-data]` 生效：wheel 里有 `openthree/ontology/o3-session.yaml` 与 `projections/o3-session.schema.json` |
| 9 | 校验 276 场的耗时 | 毫秒级；`tests/test_ontology_session.py` 9 项 10.8 s（其中两次 `gen-json-schema` 子进程占大头） |

**第 6 条的三次实测（都跑过，不是猜的）**：

| 写法 | 生成物 | 结果 |
|---|---|---|
| `any_of` + `slot_conditions` 只给 `required` | `{"properties": {"ended_at": {}}, "required": ["ended_at"]}` | ❌ `ended_at: null` **通过** —— `required` 只查键在不在 |
| `any_of` + `is_a: 两个子类` | 两个 `{"type": ["string","null"]}` 分支 | ❌ 全 FAIL —— `is_a` 在匿名类表达式里被当 slot 处理 |
| `any_of` + `slot_conditions` + `any_of: [range: string]` | `{"anyOf": [{"type": "string"}]}` | ✅ null 被拒 |

坑的根因：`get_subschema_for_anonymous_class` 调 `get_subschema_for_slot(omit_type=True)`，
**匿名槽条件里的 `range` 不产出 `type`**；而 slot 级 `any_of` 那一支是 `omit_type=False`，
所以只有 `any_of: [range: string]` 这条路能把 `type` 带进来。

另一条实测：`anyOf` 的外层报错消息是**整份实例的 repr**，slot 名在 `e.context` 的子错误里 ——
报错要指名 slot，必须摊平 context（`tests/test_ontology_session.py` 的 `_errors` 就是这么做的）。

---

## 八·五、G1 自举结果（2026-12-28 实测，三道证明全过）

落盘物：

- `openthree/ontology/o3-session.yaml` —— LinkML 真源（10 个顶层槽 + stats / step / event / enum / 跨字段 any_of）
- `openthree/ontology/projections/o3-session.schema.json` —— 可重算的 JSON Schema 投影（随 wheel 分发）
- `tests/test_ontology_session.py` —— 9 条守卫（含反证）

| 证明 | 结果 |
|---|---|
| **正例** | 276 场 `session-*.json` **276/276 通过** |
| **反例** | 5 份故障夹具 **5/5 被抓**，且报错指名 slot：未声明字段 / 枚举越界 / 缺必填 / 类型错 / 跨字段 null |
| **反证** | 删 `status` 枚举 → 枚举越界故障**漏过**；删 `any_of` → 跨字段故障**漏过**（检查真的来自 schema） |

**数据画像的意外收获**：`ended_at` 为 null 的 4 场与 `answer` 为 null 的 4 场**是同一批**，
且**全部** `status=running`（276 场里 `done 188 · unfinished 76 · wander 7 · running 4 · interrupted 1`）。
凭印象写 schema 一定会把 `interrupted` / `wander` 写漏，也会漏掉这条跨字段不变量。

**linkml 投影的三个坑**（都是实测出来的，见 §八 第 6 条）：
`tree_root: true` 才让根类成为文档根；匿名槽条件的 `range` 不产出 `type`（要 `any_of: [range: string]` 才带得进来）；
`anyOf` 外层报错是整份实例的 repr，slot 名在 `e.context` 里。

---

## 九、已拍板（2026-12-28，A2A 侧）

A2A 侧原话：「类似提示词演化，本体演化是 O3 的基础性功能，该装的都要装，该进依赖，wheel 的都要进」。

| # | 问题 | 结论 |
|---|---|---|
| 1 | 装 linkml | **装** —— 不只独立 venv，要进**主环境**（本体演化是基础性功能） |
| 2 | `jsonschema` 进 dependencies | **进** |
| 3 | 本体包进 wheel | **进**（schema 成公共 API + semver 约束） |
| 4 | G3 写路径校验 | **拒绝写入**（留 `write_ontology` 逃生口，§4.3） |
| 5 | 铁笼（lock 本体） | **不要** —— 与 `write_system_prompt` 同级自律 |
| 6 | P4 内核改动版本 | **`0.15.0`** |
| 7 | G3 解读 | **本体是一等自演化对象**（与提示词 / 边界 / 身份同级；不是「每次运行强制开 linkml 档」） |

> **supersede（2026-12-28，§十一）**：第 4 条（写路径闸门）与第 7 条里的工具层已被**极简版**砍掉 ——
> 现在没有闸门、没有 `write_ontology` / `read_ontology`，回滚 = 写前自己 `copy` 一份。
> 留下的是第 5 / 6 / 7 条的内核：**本体与提示词同级**（能改、能看见自己改过什么、内核不替我判对错）。

> 由此产生的一条新约束：**linkml 从「可选档」升级为「基础性功能的地基」** ——
> 它进 dependencies、进 wheel、进主环境。§5 的 P0 闸门（「装不上就如实报未证」）仍然成立：
> 装不上是工程问题，要解决，不是设计上可退让的事实。

---

## 十、一句话

**自举 → 存量 → 原生是同一条链的三个刻度**：先用一份 schema + 一个 runner，在 275 场真实记录上
证明「能抓出真问题、且约束来自 schema 而非硬编码」（正例 + 故障注入 + **删约束反证**）；
再把 `.openthree/` 每个真源的形状收进 `openthree/ontology/`（投影随包入库，但必须可重算且逐字节一致）；
最后把本体做成和 `limits.json` / `system-prompts.md` 同一类对象 —— seed 进工作区、每步在处境里有一行、
可写可回滚、**写路径按 schema 校验**。**写路径上永远只用闭合投影，OWL 只在复核时算一致性与归类。**

---

## 十一、极简版（2026-12-28 第 3 轮拍板：砍到「seed + 两行文字」）

> A2A 原话：「能不能更极简些，更加符合 O3 的设计哲学，只是提供极简的引导，
> 然后 o3 默认带了相关的库等，让 agent 自主做出最优选择，符合本体论」

**判据一句话：本体与提示词同级 —— 能改、能看自己改过什么、但内核不替我判对错。**

### 11.1 留四件

| 件 | 落点 | 代价 |
|---|---|---|
| **seed 两文件** | `Workspace.init()` 把 `openthree/ontology/{openthree.yaml, axioms.ttl}` 铺进 `.openthree/ontology/`（`required_entries` + `seed_text`，与 `system-prompts.md` 同一机制） | 内核 3 处登记 |
| **处境一行** | `prompt.SITUATION_TEMPLATE` 加 `本体：{ontology}`，值 = `ws.ontology_digest()`（`openthree@<sha8>`，只 stat + hash，不解析 YAML） | 1 行模板 + 1 个方法 |
| **提示词一句** | `_SYSTEM_PROMPT_SEED` 加「# 本体：形状写哪儿」：形状进 `openthree.yaml`、公理进 `axioms.ttl`、写路径永不用 OWL | 静态字节，不随本体变 |
| **零新工具 / 零闸门** | 读 = `read_file`，写 = `write_file`；内核不校验 | 0 |

### 11.2 砍掉的（与第 2 轮重版的差别）

| 砍掉 | 判据 |
|---|---|
| `read_ontology` / `write_ontology` | 本体就是文件 —— `read_file` / `write_file` 已经能读写；历史版本想要就自己 copy 一份 |
| 写路径闸门（`set_limits` / `set_identity` / `context_budget` / `remember` 落盘前校验） | `write_system_prompt` **不校验**写的内容对不对。本体与提示词同级 → 内核也不该替我判 |
| `ontology_audit` + `targets.yaml` | 「哪个 schema 管哪类文件」是判断 —— 判断归模型，不写成数据表（道） |
| `gen-owl` / C2 / C4 / `axioms.ttl` 的推理 | 开放世界判不了写路径；只在审计时有意义，按需 |
| G2 存量 4 份 schema | 用到时再登记，不预先铺 |
| 投影守卫（`build --check`） | 不重算投影就不需要守卫 |

### 11.3 三条诚实代价

1. **没有硬的那一条了**。唯一的硬机制（写路径闸门）被砍 → 本体从「写路径的合约」退化成「一份约定」：
   没有任何机制会因为我没读或没登记而失败。
2. **回滚不再自动**。`.openthree/` 被 gitignore；`write_file` 是覆盖式写。改坏了重写（本体 ~5 KB）。
3. **没有可判的「算不算成功」**。判据只剩一个很软的问题：我自觉不自觉地读它。

→ 所以「一行读数 + 一句纪律」不是装饰：**它们是极简版唯一的两次曝光机会**，必须留在（一）与处境里。

### 11.4 落地（2026-12-28 实做）

- `openthree/ontology/openthree.yaml`（seed；五类：`Identity`（`tree_root: true`）/ `Limits` /
  `WanderConfig` / `ContextPolicy` / `MemoryEntry` —— 工作区自带那四份状态文档 + 一个内嵌子对象）
- `openthree/ontology/axioms.ttl`（seed；五类两两互斥 + 「自我演化对象」的 `owl:unionOf` 等价类）
- `openthree/workspace.py`：`_ONTOLOGY_SEED` / `_AXIOMS_SEED`、`required_entries` 两条 seed、`seed_text`、
  `ontology_dir`、`ontology_digest()`
- `openthree/prompt.py`：`SITUATION_TEMPLATE` 加一行；`build_situation_block(ontology=…)`；
  两个调用方（`build_messages` / `build_runtime_block`）传 `ws.ontology_digest()`
- `tests/test_ontology_native.py`：12 条（seed 落盘 / init 不覆盖已改的 / digest 是纯函数且对一字节敏感 /
  没本体时说「（未铺开）」/ 处境行 / 提示词分工 / seed 能投影且闭合校验真实 identity.json）
- 库已在 dependencies（第 1 轮）：linkml · jsonschema · owlready2 —— 「默认带了相关的库」

### 11.5 第 3 轮 · 把自己放进本体（2026-12-28 实做）

极简版的 seed 当初只登记了一个类（`Identity`）；于是「形状的唯一真源」只覆盖了身份，
而我自己**每一步都在改**的 `limits.json` / `context.json` / `memory.jsonl` 没有形状，
`axioms.ttl` 也是空的 —— OWL 那一半完全没用上。补上的正是这一块：

- `.openthree/ontology/openthree.yaml` 扩成五类：`Identity`（`tree_root`）· `Limits` ·
  `WanderConfig` · `ContextPolicy` · `MemoryEntry` —— 就是工作区自带那四份状态文档
  （`identity.json` / `limits.json` / `context.json` / `memory.jsonl` 的一行）+ 一个内嵌子对象
- `.openthree/ontology/axioms.ttl` 写下两条真公理：五类两两互斥（`owl:disjointWith`）与
  「自我演化对象」= 那四份文档之一的等价类（`owl:unionOf`）
- 投影：`python -m linkml.generators.jsonschemagen .openthree/ontology/openthree.yaml` →
  `.openthree/ontology/projections/openthree.schema.json`
- 复核（真跑）：
  - 闭合校验：`identity.json` / `limits.json` / `context.json` 合规；`memory.jsonl` **88 行**全合规；
    每份反例（多一个未声明字段）**被拒**
  - OWL：`gen-owl` 的 TBox + `axioms.ttl` 喂 HermiT → **一致**；反例（同时是 `Identity` 与
    `Limits` 的个体）→ **inconsistent**（互斥公理真生效）
- seed 同步回三处（工作区 / 包内 `openthree/ontology/` / `workspace.py` 的两个 seed 字符串）；
  `tests/test_ontology_native.py` + `tests/test_ontology_session.py` 21 passed，全量 **998 passed**

边界没变：**读路径没有强制力** —— 校验是我自己去跑的，内核不会拦。
