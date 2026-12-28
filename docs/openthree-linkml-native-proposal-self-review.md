# 自评审：openthree 做成 LinkML + OWL 原生（自举 · 存量 · 原生）

> 2026-12-28。对着 `docs/openthree-linkml-native-proposal.md` 逐条反驳。
> 结论先行：**骨架与哲学一致**（本体是一等磁盘状态、闭合投影管写入闸门、OWL 只管复核、
> schema 是数据不是代码）；**缺陷落在核心假设上有一处（P0：闸门读哪份 schema 没写清）**，
> 其余在边缘机制与措辞。属于事实错误的已当场改回正文（下面标「已改」）。

---

## 一、设计哲学八问

### 1. 道（无硬编码智能）

- ✅ runner 里没有「文件名 → schema」的 if —— 归属是数据（`targets.yaml`），这是对的。
- ⚠️ **P0：tier 0 的「YAML 自检」会变成另写的一套校验逻辑。** 原稿 §2.1 写了「YAML 自检（引用完整性、
  `is_a` 环、`identifier` 唯一）」却没说是谁做的 —— 如果由 runner 用 PyYAML 自己实现，
  那就是**第二份校验实现**，与「零 per-field 逻辑」和 G1 的「删约束反证」直接冲突。
  **改法（已改 §2.1）**：自检交给 linkml 的 lint（有 linkml 才做）；没有 linkml →
  报 `无法判定 —— 缺 linkml`，**不自己写**。

### 2. 一（可写 · 可回滚 · 看得见自己改过什么）

- ✅ `write_ontology` + `history/` + 处境一行，与 `write_system_prompt` 同构。
- ⚠️ **P1：写了「可回滚」，但没写怎么读回。** 原稿 §4.1 只给了「history + 回滚 + 处境一行」，
  没有工具名，也没有 history 的路径 —— 读者会以为要新造三四个工具。
  **改法（已改 §4.2）**：只加 `read_ontology` 一个；history 用已有的 `read_file` 直接看目录
  （`.openthree/ontology/history/ontology-<时间戳>.yaml`）；回滚 = `write_ontology` 写回旧版。

### 3. 二（单一真源）——**本文最重的一处洞**

- ⚠️ **P0：闸门读哪份 schema？原稿没说清，而两种读法都各有致命处。**
  - 读**包内入库投影** → agent 改工作区 YAML 对闸门**没有效果**（「可写本体」变空转）；
  - 读**工作区 YAML 现场生成** → 每次写入都要 linkml，而它解析 >300 s（不可行）。
  **改法（已改 §4.2 接缝 C + §3.3）**：写清分工 ——
  **闸门读入库投影**（`openthree/ontology/projections/`，随包分发）；
  **工作区 YAML 是审计与推理的真源**（agent 可改）。
  两者不一致（工作区 YAML mtime 比投影新）→ **报「投影过期，需 build（要 linkml）」**，不静默用旧的。
  于是分界是诚实的一条：**数据变更不要 linkml，形状变更要 linkml**。
- ⚠️ **P1：`targets.yaml` 自己会成为第二真源。** 归属表里写的 schema 名与 schema 文件里的 `id`
  可能对不上。**改法（已改 §3.3）**：`build --check` 断言 `targets` 的每个值必须是一个存在 schema 的 `id`。
- ⚠️ **P1：包内 seed 与工作区本体是两份文件。** 必须说清谁是真源。
  **改法（已改 §3.2）**：**工作区那份是真源**；包内那份只是 seed，只在缺文件时用，
  `workspace.json` 的 `seeds{path→sha256}` 记 hash（机制已存在，`workspace.py:754-763`）。
- ✅ 投影入库不算第二真源：它是源 schema 的**纯函数**，由 `build --check` 判「重算后逐字节一致」。

### 4. 三（循环不预设）

- ✅ 「先改 schema 再改代码」约束的是**开发者（我）**，不是模型的推理流程。
- ✅ 处境一行是**读数**（版本号），不是指令，与「上下文：…」「运行边界：…」同级。
- ✅ 闸门拒绝写入是**判据**，不是替模型规定下一步。

### 5. 万物（自造）

- ✅ schema 是数据：加一个域 = 加一份 YAML + 一条 targets，**不用改内核** —— 这正是「迭代需求」的兑现。
- ⚠️ **P1：runner 的扫描范围写成了「包内清单」。** 那样工作区新增的 schema 扫不到。
  **改法（已改 §3.4）**：runner 扫**工作区** `ontology/`（由 `targets.yaml` 指路），
  不是包内固定清单。

### 6. 极简

- ⚠️ **P1：新增面偏大。** 原稿的清单是：ontology 目录 + targets + projections + build +
  3 个工具 + 处境行 + 闸门。
  **砍法（已改）**：
  - 不新增 `list_ontology_versions` / `read_ontology_version`（用 `read_file` 看 history 目录）；
  - `context.json` / `workspace.json` 这两个 3–5 键的内部小文件**降为低优先/可选**（收益低，
    不进 P2 的必做集）；
  - `--dl` 保留（G1 明说 linkml+owl 都要）。
- ✅ 没有引入开关 / 别名 / 兼容层。

### 7. 成本（system 字节）

- ✅ 本体**不进** system prompt（原稿 §4.5），prompt 字节不随本体变。
- ✅ 处境一行只做 stat + hash，不解析 YAML（原稿 §4.2 接缝 B）。
- ⚠️ **P2**：处境一行每步多约 40 字符 —— 明写，不假装零成本。

### 8. 诚实

- ✅ 「274 场全绿 = 收益 0 = 停」这条在 G2 语境下改了口：全绿≠失败，但 G1 必须有故障注入与反证。
- ✅ 「原生是自律不是铁笼」已写（§4.4）—— agent 可改 schema 让自己通过，与 `write_system_prompt` 同级。
- ⚠️ **P1：「建议 `jsonschema` 进 dependencies」是产品决定，别轻描淡写。**
  原稿放在建议表里，容易被读成「顺手加」。**改法（已改 §3.5）**：写明它是 G3 的运行时前提，
  且「若不同意 → 闸门如实显示不可用，**不许另写校验器顶上**」。
- ⚠️ **P2**：§3.1 里「275 个」是此刻读数，会话在增 —— 已注明「schema 不依赖具体数字」。

---

## 二、对着代码核事实

| 断言 | 核过没 | 结果 |
|---|---|---|
| `pyproject.toml` 依赖只有 `PyYAML` + `json_repair` | ✅ `pyproject.toml:34-38` | 属实 |
| `MANIFEST.in` 有 `recursive-include docs *.md`、无数据文件规则 | ✅ `MANIFEST.in:14` | 属实 → §8-8 待实测成立 |
| `workspace.json` 有 `seeds{path→sha256}` | ✅ `workspace.py:754-763` | 属实，接缝 A 可复用 |
| `.openthree/` 有 275 个 `session-*.json` | ✅ 本轮实测 | 属实（上轮 274） |
| `three-report.html` 42 MB | ✅ 本轮 `list_dir` | 属实（42261723 B） |
| `pip download linkml --no-deps` 瞬时 568 kB | ✅ 本轮实测 | 属实 |
| `pip install linkml --dry-run` >300 s | ✅ 本轮实测（被超时强杀） | 属实 |
| `prompts/current-task.json` 存在 | ✅ `list_dir` | 属实 |
| `docs/examples/owl-linkml/` 存在 | ❌ 本轮实测：**不存在** | 上一份方案没落这个文件 —— 本文改为放包内，顺带解决 |

**一处事实错已改**：原稿 §3.2 把 `targets.yaml` 写在**包内**结构里，§3.4 又说 runner 扫**工作区** ——
两处矛盾。已统一为「包内是 seed 集合，工作区那份是真源，runner 扫工作区」。

---

## 三、与既有决策对账

| 既有决策 | 本文怎么处理 |
|---|---|
| 旧方案 §4-3「**生成物不入库、不直接改**」 | **被本文 supersede**：投影随包入库，改由 `build --check` 判「重算后逐字节一致」守门（§3.3）。已在旧文档加指针 |
| 旧方案 §6「示例 schema 放 `docs/examples/owl-linkml/`」 | **被本文取代**：放 `openthree/ontology/`（G2 要它随 wheel 走）。旧文档 §6 加指针 |
| 旧方案 §十-2「示例 schema 放哪」的待确认 | 本文回答：放包内 |
| 旧方案 C1–C4 判据、三条硬规矩 | 全部沿用，不重复定义 |
| 「未声明字段判失败、不判警告」 | 沿用；代价（schema 与记录器同一次变更）在 §3.4 明写 |

---

## 四、硬伤清单

### P0（实现出来就是错的）

1. **闸门读哪份 schema 没写清** → 两种读法各有致命处。
   判据：`write_ontology` 改工作区 YAML 之后，下一次 `set_limits` 的校验会不会变？
   改法：闸门读入库投影；不一致报「投影过期」（已改 §3.3 / §4.2）。
2. **tier 0 的 YAML 自检若由 runner 自己写 = 第二份校验实现**。
   判据：删掉 schema 一条约束，自检会不会仍然拦住？会 → 自检是硬编码的。
   改法：自检交给 linkml；没有 linkml → 无法判定（已改 §2.1）。

### P1（答辩时站不住）

3. 「可回滚」没给读回路径与工具名 → 已补 `read_ontology` + history 目录 + 用 `read_file`。
4. `targets.yaml` 缺一致性判据 → `build --check` 断言其值是存在 schema 的 `id`。
5. 包内 seed 与工作区本体谁是唯一真源没说 → 已写明（工作区）。
6. runner 扫描范围写成包内清单 → 改为扫工作区。
7. 「建议 `jsonschema` 进 dependencies」写得太轻 → 已写明它是 G3 的运行时前提与不同意的后果。
8. 新增面偏大（3 工具 + 2 小文件 schema）→ 砍到 2 个工具（`ontology_audit` / `write_ontology` +
   `read_ontology`），小文件降级可选。

### P2（措辞与顺带）

9. 处境一行约 40 字符 / 步 —— 明写成本。
10. 「275 个」是此刻读数 —— 已注明不依赖具体数字。
11. `context.json` / `workspace.json` 的 schema 收益低 —— 已标可选。

---

## 五、改完后的三句话

- **骨架站得住**：本体是一等磁盘状态，闸门用闭合投影，OWL 只做复核，schema 是数据。
- **两个 P0 已在正文改掉**：闸门读入库投影（不一致就报过期），自检交给 linkml（没有就报无法判定）。
- **最大的不确定不在设计，在安装**：`pip install linkml` 解析 >300 s。
  G1 的「可行性」证明卡在这一个动作上 —— 装不出来就如实说「未证」，**不写假的 linkml 驱动**。

---

## 六、极简版（2026-12-28 第 3 轮）自评审

### 八问

| | 结论 |
|---|---|
| 道（无硬编码智能） | ✅ 本体不参与路由；「哪个 schema 管哪类文件」不写成数据表（`targets.yaml` 已砍） |
| 一（可写 · 可回滚） | ⚠️ 可写 ✅；**回滚弱一档** —— 没有 history 自动存档（`write_system_prompt` 有，`write_file` 没有）。已写进 §11.3 代价 2 |
| 二（磁盘即真源） | ✅ 真源在 `.openthree/ontology/`；包内那份只是 seed（缺文件才铺、`init` 不覆盖已改的 —— 测试钉住） |
| 三（循环不预设） | ✅ 没规定顺序；只有一条纪律（先登记形状、再改代码） |
| 万物（自造） | ✅ 库默认在（linkml / jsonschema / owlready2），怎么投、怎么校验由模型自己决定 |
| 极简 | ✅ 4 件、0 新工具、0 闸门、0 新开关 |
| 成本 | ✅ 提示词那句是**静态字节**（不随本体变，不破缓存前缀）；每步 2 个文件 stat + hash（~2 KB）可忽略 |
| 诚实 | ✅ 「读路径无强制力」「回滚不自动」「没有可判的成功判据」三条都写在 §11.3 |

### 硬伤

- **P1-1 回滚弱一档**：提示词演化有 `prompts/history/` 自动存档，本体没有 —— 写坏即丢。
  判据：把 `openthree.yaml` 写坏，能回到上一版吗？不能（除非自己写前 copy）。
  不改的理由：极简版明确「本体与提示词同级」，而提示词的 history 是**工具**（`write_system_prompt`）带来的；
  这里没有工具。**若以后觉得不能接受，加一个薄 `write_ontology`（copy→write，~20 行）即可**，不动别处。
- **P1-2 seed 只覆盖 `identity.json`，却自称「唯一真源」**：读者可能以为没登记的
  （limits / context / memory）已经不合法。改法：seed 的 `description` 与 §11.2 都写「用到时再登记，不预先铺」。
- **P2-1 处境行 ~50 字符 / 步**：明写成本，不修。

### 与既有决策对账

| 既有 | 处理 |
|---|---|
| §九-4「写路径校验 → 拒绝写入」 | 被 §十一 supersede（§九 表下已加指针） |
| §4.2 接缝 C / §4.3 逃生口 / §4.4 铁笼 | 随闸门一起作废；§4.4「同级自律」的结论**被保留并加强**（现在连闸门都没有） |
| §六「不做什么」 | 仍成立（OWL 不进写路径 / 本体不进 system / 推理结论不回流） |
