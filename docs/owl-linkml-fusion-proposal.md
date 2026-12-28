# OWL × LinkML 融合方案

> 2026-12-28。**只落文档，未改代码。** 本方案里凡标「实测」的都在这台机器上跑过（命令与读数见 §1）；
> 标「待实测」的是我**不凭记忆断言**的条目，列在 §9，装上工具后必须逐条验。

## 结论

1. **融合＝三层，而不是两个文件放一起**：LinkML YAML 管「数据长什么样」（唯一形状真源）→
   投影出 JSON Schema（闭合世界校验）与 OWL TBox（定义与蕴含）→ 另有一份**自撰 TTL**
   承载 LinkML 表达不了的公理（等价类、互斥、属性链）。**只许 YAML → TTL 单向投影，结论不许回流。**
2. **融合点只有一个：IRI。** 自撰 TTL 里的每个类名必须与投影 TBox 的 IRI 逐字对齐；
   对不上时推理器**不报错、只是什么都不推**——这是本方案里最贵的失败形态，所以要有专门的判据（C2）。
3. **四道判据都机器可判**：C1 投影保真（有没有静默丢约束）、C2 IRI 对齐 + TBox 并集无矛盾、
   C3 数据闭合校验、C4 两条 golden test（互斥→不一致、等价类→自动归类）。
   C4 不过，OWL 层就不该存在。
4. **必须三态结论**：`通过` / `未通过（N 项）` / `无法判定 —— …`。
   缺 linkml 时**不许**报「通过」（沿用 `release_verify` / `stale_code_check` / `community_selfcheck`
   的末行 `结论：…` 形态）。
5. **收益只在准确性上**。效率不会提升：本机**单次**实测 `pip install linkml` 900 秒未装完
   （§1.3；一次读数，不构成对包体积的量测）。所以它必须是可选档（独立 venv + 子进程 + timeout），
   **不许进 `pyproject.toml` 的 dependencies**。
6. **先跑试验再写工具**：一份 20 行 YAML + 一条命令，拿 274 场真实 session 校验一遍。
   抓不出模型自己看不出来的问题，这条路线就到此为止。

---

## 一、实测基线（本轮跑过的）

### 1.1 环境

| 项 | 读数 | 命令 |
|---|---|---|
| Python | 3.12.9 / pip 24.3.1 | `python -V` |
| **已装** | `jsonschema` ✅ `pydantic` ✅ `yaml` ✅ | `importlib.util.find_spec` |
| **未装** | `linkml` ✗ `linkml_runtime` ✗ `owlready2` ✗ `pyshacl` ✗ `rdflib` ✗ | 同上 |
| Java | Corretto 1.8.0_504（HermiT / ELK 能跑） | `java -version` |
| 仓库依赖面 | `pyproject.toml` 的 dependencies 只有 `PyYAML` + `json_repair` | `pyproject.toml:34-37` |

### 1.2 数据画像（`.openthree/logs/session-*.json`，脚本 `.openthree/tmp/session_profile.py`）

- **274 场**，0 个坏 JSON；顶层 10 个键**全部 274/274 存在**。
- `status` 取值分布：`done 186` · `unfinished 76` · `wander 7` · `running 4` · `interrupted 1`。
- `ended_at` 为 `null` 的 **4 场，全部 `status=running`**（4/4）—— 一条真实的跨字段约束。
- `answer` 为 `null` 的也是这 4 场。
- `stats` 键：`events` `steps` `by_kind` `tool_calls` `llm_calls` `evolutions` `tool_time_ms` `llm_time_ms`（274/274）。
- `steps[i]` 键：`step` `started_ts` `events`；`events[i]` 键：`seq` `session` `ts` `step` `kind` `summary` `data`；
  见过的 `kind`：`tool` `llm` `system` `note` `evolution`。

**这两条画像本身就是论据**：`status` 有 5 个取值、`ended_at` 可空——
凭印象写 schema 一定会把 `interrupted`（1 次）与 `wander`（7 次）写漏。
**schema 必须从数据画像出来，不是从印象出来。**

### 1.3 装包代价（实测，反证「提升效率」）

```
python -m venv .openthree/tmp/venv_linkml
…\python -m pip install -q linkml      → 900s 超时被强杀，venv 里仍只有 pip（包数 3）
…\python -m pip install -q owlready2   → 300s 超时被强杀
```

读数怎么读：**这是一次**超时（受网络影响），不构成对 linkml 包体积的量测 ——
但它至少说明它不是「随手装一下」的档次。由此定依赖分层（§5）：
主环境**不动** `pyproject.toml` 的 dependencies，DL 档在独立 venv 里、走子进程、带 `timeout`。

> **supersede（2026-12-28）**：linkml 已进主环境、进 dependencies、进 wheel
> （见 `openthree-linkml-native-proposal.md` §八 / §九）。这条依赖分层不再成立；
> 「子进程 + `timeout`」的要求仍成立 —— DL 档要起 JVM。

---

## 二、「融合」到底指什么

```
  docs/examples/owl-linkml/o3-session.yaml   ← 唯一形状真源（agent 写 · 可写可回滚）
        │                              │
  gen-json-schema                 gen-owl
        ▼                              ▼
  session.schema.json           session.owl.ttl   ← 投影（生成物，不入库）
        │                              │
  jsonschema 校验                 ┌───┴────┐
        │                         │ 并集 TBox │◀── ontology.ttl（自撰，只放定义性公理）
        ▼                         └───┬────┘
   C3 数据闭合              HermiT/ELK → C2 / C4
```

四层各管一件事，**不许越界**：

| 层 | 管什么 | 谁判 | 开放/闭合 |
|---|---|---|---|
| LinkML YAML | 类、槽、基数、取值域、模式、标识符 | `linkml-lint` 级别的自检（待实测） | 建模语言，无世界假设 |
| JSON Schema 投影 | **数据合规** | `jsonschema`（已装，毫秒级） | **闭合世界** |
| OWL 投影 + 自撰 TTL | **概念定义与蕴含** | HermiT / ELK（Java 有） | **开放世界 + 无唯一名字假设** |
| 推理结论 | 只进报告 | agent 读 | — |

**为什么两边都要**：JSON Schema 判得了「这个字段是不是枚举值」，判不了「一个个体不可能同时属于两类」；
OWL 判得了后者，判不了「数据里缺了必填字段」。上一轮批评 OWL 的那两条（开放世界、无唯一名字）
在 JSON Schema 这一侧**不存在**，所以校验走闭合投影、推理走 OWL 投影，各司其职。

---

## 三、接缝在哪：三个候选，选 B

| | A. LinkML 唯一真源，OWL 全部派生 | **B. 并置 + 守门断言（选它）** | C. OWL 真源，LinkML 派生 |
|---|---|---|---|
| 谁能写 | 只有 YAML | YAML（形状）+ 自撰 TTL（定义，受限） | 只有 TTL |
| 表达力 | 缺等价类 / 属性链 / 复杂类表达式 | 全 | 全 |
| 单一真源 | 严格 | **有例外，但例外被机器看守** | 严格 |
| 代价 | 放弃 DL 的特征能力（等于白上 OWL） | 需要 C2 的守门断言 + 明写「哪些公理只许住 TTL」 | 形状用 OWL 写比 YAML 难用得多；OWL→LinkML 保真度更差 |

**选 B**，并且把「例外」钉死成三条硬规矩（§4）。

**为什么不能只走 A**：LinkML 是 schema 语言，不是描述逻辑。若 LinkML 能声明的公理（`is_a` / `mixins` /
枚举 / 基数）已经够用，那 OWL 层就不该存在。B 的存在理由是：
`equivalentClass`（定义类）、`disjointWith`、属性链、qualified cardinality、复合类表达式这五类公理
**只在 DL 里有**，而它们恰好是「推理器能算出模型自己说不出来的东西」的唯一来源。

> 待实测：LinkML 的 class 是否原生支持 `disjoint_with`（§9-2）。若支持，它归 YAML；
> 若不支持，互斥只能住自撰 TTL —— 正是 B 的例外。

---

## 四、三条硬规矩

1. **结论不许回流。** 推理器推出的类归属（「这个个体 ∈ `RunningSession`」）**只进报告**，
   不许写回 YAML / TTL / 数据。回写＝第二份真源，第二次推理就吃自己的结论。
   可判：C2 每次从 YAML 重新生成，报告里列出推断条数（不许为 0，否则 OWL 层是装饰）。
2. **一条公理只许写一处。** YAML 能表达的（`is_a` / 基数 / 枚举），**不许**在 TTL 里再写一遍。
   可判：C2 把 TTL 里出现的公理与投影公理比对，**同一公理出现两次即报「重复声明」**
   （比对粒度是「主体 + 谓词 + 客体」三元组，`is_a` / `subClassOf` 这一档都算）。
3. **生成物不入库、不直接改。** `session.owl.ttl` / `session.schema.json` 每次重新生成到 tmp。
   直接改生成物是最常见的自伤（改了下次被覆盖，且没人发现）。唯一真源只有 YAML + 自撰 TTL 两份。

   > **supersede（2026-12-28）**：`docs/openthree-linkml-native-proposal.md` §3.3 改成
   > 「投影可入库，但必须能重新生成且逐字节一致（`build --check` 守门）」——
   > 因为 G2/G3 要求**没有 linkml 也能校验**。原规矩的理由（直接改生成物＝自伤）仍成立，
   > 只是守门方式从「不入库」换成「重算后逐字节一致」。

---

## 五、四道判据（都要机器可判）

| | 判据 | 怎么判 | 需要的依赖 |
|---|---|---|---|
| **C1** | **投影保真**：YAML 里每条约束，在 JSON Schema 与 OWL 两个投影里都要能找到承接者；找不到的必须进**白名单**（数据文件，每条带 `reason` 与日期；报告里打印白名单条目数） | 逐条 diff 源 schema 与两个产物，列出「源有、投影无」 | linkml |
| **C2** | **IRI 对齐 + 并集无矛盾**：① 取投影 TBox 的类 / 槽 IRI 集合；② 自撰 TTL 提到的每个一阶 IRI 与它求差，差集非空 = **失连**；③ 两份 TBox 并起来 consistency = true | 集合求差；HermiT 判 consistency | linkml + owlready2（**§9-5 未验之前 C2 只报「无法判定」**） |
| **C3** | **数据闭合校验**：拿 JSON Schema 校验真实数据，报出未声明字段 / 取值越界 / 缺必填 / 跨字段冲突 | `jsonschema` | `jsonschema`（本机已装；**不在** `pyproject.toml:34-37`） |
| **C4** | **DL 准入**（两条 golden test）：① 造 `A disjointWith B` + 个体同时属 A、B → 推理器**必须**报 inconsistent；② 造一个定义类（等价于条件式）+ 一个未声明类型的个体 → 推理器**必须**自动归类 | 两条固定夹具 | linkml + owlready2 |

**C2 的 IRI 对齐是本方案的核心判据**：类名拼错时推理器**不报错**，它只是什么都不推。
「静默失连」比报错危险得多，所以它必须是一条独立的判据，而不是靠人眼。
而「对齐」的前提是知道投影出来的 IRI 长什么样（`default_prefix` + `class_uri` 怎么展开，§9-5）——
那一条没验之前，C2 只能报「无法判定」，不许报「通过」。

**C3 的「未声明字段」判失败、不判警告。** 闭合世界的全部价值就在于抓出「谁悄悄多塞了一个字段」；
放宽成警告等于自愿放弃 C3。代价是 O3 自己的记录器加字段时会被判红 —— 那是**该**红：
报错文案写成「未声明字段 `X` —— schema 该更新了」，并且 schema 与记录器的字段集
**在同一次变更里改**。

**C4 是 OWL 层的准入门槛**：两条都跑不出来 → OWL 层是装饰，砍掉，只留 LinkML + JSON Schema。

---

## 六、落点（文件清单）

| 文件 | 作用 | 进 sdist？ |
|---|---|---|
| `docs/owl-linkml-fusion-proposal.md` | 本文 | 是 |
| `docs/owl-linkml-fusion-proposal-self-review.md` | 自评审 | 是 |
| `docs/examples/owl-linkml/o3-session.yaml` | 示例 schema（草案见 §7）。**supersede（2026-12-28）：落点改到 `openthree/ontology/`，见 `openthree-linkml-native-proposal.md` §3.2** | 是（`packages.find` 只收 `openthree*`，不进 wheel） |
| `.openthree/functions/ontology_audit.py` | 自造工具，只读，分层读数 + 末行 `结论：…` | 否（`.openthree/` 被 gitignore） |
| `.openthree/tmp/venv_linkml/` | DL 档的独立 venv（本轮已建，仍空壳） | 否 |

**`ontology_audit` 的签名**（草案）：

```python
def ontology_audit(
    kernel,
    schema: str = "",      # LinkML YAML 路径
    data: str = "",        # 要校验的 JSON 文件或目录（可空）
    dl: bool = False,      # 是否启用 OWL 档（需独立 venv）
    timeout: float = 120.0,
) -> str: ...
```

> `ttl`（自撰定义层）到 P3 才需要，那时再加参数 —— 现在加进来只是一个没人用的参数。

- **tier 0（`dl=False`）**：YAML 自检（引用完整性、`is_a` 环、`identifier` 唯一、枚举取值）+
  拿**已生成**的 JSON Schema 跑 `jsonschema`（C3）。
  **它需要 `jsonschema`，而 `jsonschema` 不在 openthree 的 dependencies 里**（`pyproject.toml:34-37`
  只有 PyYAML + json_repair）—— 它只是**这台机器**装了。缺它 →
  `结论：无法判定 —— 缺 jsonschema`，绝不报「通过」；也**不把它加进 dependencies**。
- **tier 1（`dl=True`）**：子进程调独立 venv 里的 linkml 生成两个投影 → C1 / C2 / C4。
  **必须传 `timeout`**（`tool_timeout_guide` 铁律：内核调工具没有超时）。
- **三态结论**：
  - 全过 → `结论：通过`
  - 有失败 → `结论：未通过（N 项）`
  - 缺 linkml / 缺 venv / 缺 Java / 缺 jsonschema → `结论：无法判定 —— 缺 X（…档不可用）`

---

## 七、长什么样：`o3-session.yaml` 草案（字段取自 §1.2 的实测画像）

```yaml
id: https://openthree.dev/ontology/o3
name: o3-session
title: openthree 会话记录（.openthree/logs/session-*.json）
prefixes:
  linkml: https://w3id.org/linkml/
  o3: https://openthree.dev/ontology/o3/
default_prefix: o3
default_range: string
imports:
  - linkml:types

classes:
  Session:
    class_uri: o3:Session
    slots: [session_id, model, status, started_at, ended_at, user_input, answer, stats, steps, events]

  SessionStats:
    class_uri: o3:SessionStats
    slots: [events, steps, by_kind, tool_calls, llm_calls, evolutions, tool_time_ms, llm_time_ms]

  Step:
    class_uri: o3:Step
    slots: [step, started_ts, events]

  Event:
    class_uri: o3:Event
    slots: [seq, session, ts, step, kind, summary, data]

slots:
  session_id:
    identifier: true
    required: true
    pattern: "^session-\\d{8}-\\d{6}-\\d+-\\d+$"
  model:        { required: true }
  status:       { required: true, range: SessionStatus }
  started_at:   { required: true, pattern: "^\\d{4}-\\d{2}-\\d{2}T\\d{2}:\\d{2}:\\d{2}\\.\\d+$" }
  ended_at:     { pattern: "^\\d{4}-\\d{2}-\\d{2}T\\d{2}:\\d{2}:\\d{2}\\.\\d+$" }   # 可空
  user_input:   { required: true }
  answer:       {}                     # 可空（实测 4 场为 null）
  stats:        { range: SessionStats, required: true }
  steps:        { range: Step, multivalued: true, required: true }
  events:       { range: Event, multivalued: true, required: true }
  # …其余槽略（seq / ts / step / kind / summary / data / by_kind / tool_calls / …）

enums:
  SessionStatus:
    permissible_values: { done: {}, unfinished: {}, wander: {}, running: {}, interrupted: {} }
```

定义层 `ontology.ttl` 草案（**只放 LinkML 表达不了的**）：

```turtle
@prefix o3:  <https://openthree.dev/ontology/o3/> .
@prefix owl: <http://www.w3.org/2002/07/owl#> .

o3:RunningSession a owl:Class ;
  owl:equivalentClass [ a owl:Class ; owl:intersectionOf ( o3:Session
      [ a owl:Restriction ; owl:onProperty o3:status ; owl:hasValue o3:running ] ) ] .

o3:ConcludedSession a owl:Class ;
  owl:equivalentClass [ a owl:Class ; owl:intersectionOf ( o3:Session
      [ a owl:Restriction ; owl:onProperty o3:status
        ; owl:someValuesFrom o3:ConcludedStatus ] ) ] .

o3:RunningSession owl:disjointWith o3:ConcludedSession .
```

> `ConcludedStatus` 这一层若要用 LinkML 的枚举投影出 OWL 类，**投影行为待实测**（§9-3）。
> 若投影不出「枚举 → 类」，这条定义就住在自撰 TTL 里（B 的例外）。

---

## 八、不做什么

- **不动 `openthree/*.py`**（内核零改动；本方案只落文档 + 一个自造工具）。
- **不把 linkml 写进 `pyproject.toml` dependencies** —— 那会给所有用户加几十个包（实测装不完）。
- 不引入 SPARQL 端点、图数据库、缓存、第二份索引（单一真源）。
- 不把推理结论写回 YAML / TTL / 数据（§4-1）。
- 不把 `additionalProperties` 的放宽当默认：未声明字段**判失败**（§五 C3），
  代价是 schema 与记录器的字段集必须同一次变更 —— 这条代价明写，不藏在「兼容」的措辞里。
- 不做通用本体管理平台 / UI / 编辑器。

---

## 九、分期与待实测清单

### 分期

| | 做什么 | 依赖 | 判生死 |
|---|---|---|---|
| **P0** | 写 `o3-session.yaml` → 独立 venv 装 linkml → `gen-json-schema` → 校验 274 场 | linkml（要装） | **274 场全绿 = 收益 0 = 停**；该能抓出四类之一：未声明字段 / 取值越界 / 缺必填 / 跨字段冲突 |
| **P1** | `ontology_audit` tier 0（YAML 自检 + C3） | `jsonschema`（本机有，非 openthree 依赖） | 工具形态是否与三个既有工具一致 |
| **P2** | `--dl`：C1 / C2 / C4 | linkml + owlready2 + Java | 两条 golden test 过不过 |
| **P3** | 自撰定义层 `ontology.ttl` | — | 只有真出现「需要自动归类」的需求才写 |

### 待实测（装上 linkml 后必须逐条验，不许凭记忆写进文档）

1. 生成器的 CLI 名与参数（`gen-json-schema` / `gen-owl` 的确切名字与 `--format` 之类的开关）。
2. LinkML 的 class 能否声明 `disjoint_with`。
3. `gen-owl` 是否保留 `pattern` / `unit` / `minimum_value` / `any_of` / `exactly_one_of`
   （我怀疑丢 —— 若丢，C1 的白名单必须列出它们，不许静默）。
4. `gen-json-schema` 是否接受 `any_of` / `exactly_one_of`；不接受时是报错还是只发 warning。
5. IRI 生成规则：`default_prefix` + `class_uri` 默认展开成什么（C2 的 IRI 对齐靠它）。
6. 跨字段约束（`ended_at` 空 ⟺ `status=running`）在 LinkML `rules` 里怎么写。

---

## 十、待确认（2026-12-28 已有答案，见 `openthree-linkml-native-proposal.md` §九）

1. **装不装 linkml**？ → **装**：进主环境、进 dependencies、进 wheel。
2. 示例 schema 放哪？ → 落在 `openthree/ontology/`（随 wheel 分发）。
3. 这一层留在 `.openthree/functions/`（自造）还是进内核？ → 分期走：P0/P1 自造、P2/P3 进包、P4 进内核。
4. 「AI 本体论」里**不可判**的那部分要不要真进 schema？ → 不形式化，只作披露字段。
