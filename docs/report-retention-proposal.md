# 报告保留策略：`three-report.html` 的无界增长

> 2026-12-28 实测。**未改代码** —— 改 `openthree/report.py` 是内核变更，等人类拍板。
> 复现脚本都在 `.openthree/tmp/`（`report_growth.py` / `time_report.py` /
> `report_memory.py` / `report_share.py` / `report_option_n.py`）。

## 结论

- 现状：`.openthree/three-report.html` **41.9 MB**（271 场会话 / 26,665 事件 / 39 天）。
  `build_html` **3.1 s**，峰值内存 ~390 MB。`runtime.py:554` 在**每轮结束**全量重写；
  A2A 回复在它之后才发（`channels/bridge.py:278` → `:300`），所以每次回复都白等这 3.1 s。
- 轨迹：39 天 271 场 ≈ **6.9 场/天** → 一年 ~2,500 场 → 报告 ~390 MB、渲染 ~28 s（线性外推）。
- 建议：**只渲最近 30 场的事件详情**，更早的给一行摘要。实测 0.12 s / ~2.1 MB
  （比现在快 26 倍、小 20 倍）。只改 `report.py` 两处，不动日志格式、不加配置项。

## 一、实测（可复现）

| 指标 | 实测值 | 复现 |
|---|---|---|
| 会话文件 | 271 个 / 100.8 MB / 39 天（10-15 → 12-28） | `report_growth.py` |
| 事件总数 | 26,665 | 同上 |
| HTML | 34.7 M 字符 → 41.9 MB（UTF-8） | `time_report.py` |
| `build_html` | 3.1 s | 同上 |
| 峰值内存 | ~391 MB（tracemalloc，含其自身开销；同跑 8.05 s） | `report_memory.py` |
| 最近 10 / 30 / 50 / 100 场占比 | 1.8% / 5.1% / 10.8% / 32.4% | `report_share.py` |
| 只渲最近 N 场 | N=10: 0.05 s / 0.7 MB · N=30: 0.12 s / 2.1 MB · N=50: 0.27 s / 4.5 MB | `report_option_n.py` |
| 最近 30 场的 session json | 5.1 MB（均 170 KB/场） | 一行 shell |
| 演化史（545 条） | 57 K 字符 —— 可忽略 | `report_option_n.py` |

单场最大 0.6 M 字符（~0.7 MB）—— 一场超长会话能顶掉 N=30 的三分之一。

## 二、代价落在哪

1. **每一轮**：`runtime.py:552-554`（`_run_round` 尾部）无条件 `write_report` →
   3.1 s + 42 MB 写盘。多轮任务每轮都付。
2. **每一次 A2A 回复**：`channels/bridge.py:278` 先 `ask_doc(...)`（内含 write_report），
   `:300` 才 `reply(msg, answer)`。11:28 那场 A2A（`session-20261228-112848-28528-13`）：
   LLM 32.8 s + 工具 6.5 s = 39.4 s，session 的 `ended_at` 39.5 s —— 报告不在 ended_at
   里（`recorder.py:252` 先定 `ended_at`，`runtime.py:554` 后写报告），是它之后的尾巴。
3. **「双击打开」这个承诺**：41.9 MB 单页 + 26,665 个 `<li>`，浏览器打不开。

## 三、方案对照

| | A. 只渲最近 N 场（推荐 N=30） | B. 拆页 index + 每场一页 | C. 降频（每会话一次而非每轮） |
|---|---|---|---|
| 体积 | ~2.1 MB | index ~100 KB，单场 ≤0.7 MB | 不变（41.9 MB） |
| 渲染 | 0.12 s | 按需 | 不变（3.1 s） |
| 改动 | `report.py` 两处 | 新目录 + `--report` 语义 + `upgrade.py:502` | `runtime.py:554` 位置 |
| 代价 | 早期会话的逐事件时间线只在 `logs/session-*.json` | 不再是单文件 | 只摊薄，不解决；与 `runtime.py:552` 注释「可观测是常态，不是事后」相反 |

**推荐 A**。理由：`report.py` 已有「体量让步」的先例（`_pre` 4000 字符截断，L44），
A 是同一逻辑再往前一步；B 改了「一页看全」的形态、还要动 upgrade 保护清单；
C 与既有注释冲突且不解决根本。

A 的两处改动：

1. `_load_sessions(ws)`（`report.py:29-37`）只读最近 N 个文件（按文件名倒序取 N 个，
   再按 `started_at` 排），并返回总场数；
2. `build_html`（`report.py:88-89`）在会话段末尾加一行：
   「还有 X 场更早的会话未渲染，见 `logs/session-*.json`」。

N 取常量（`REPORT_MAX_SESSIONS = 30`），不做配置项 —— 没人要求过可调。

## 四、不做什么

- 不删、不改 `logs/session-*.json`（真源）；报告只是视图。
- 不引入第二份索引 / 缓存（单一真源）。
- 不把 N 做成配置项（极简：不写就是零）。
- 顺手项（另一处、独立决定）：`report.py:296` 用 `write_text` 直接写 42 MB，非原子；
  `workspace.py:349` 已有 `atomic_write`。崩溃时会留下半截报告。

## 五、待确认（人类拍板）

1. 要不要做 A？（改的是 `openthree/report.py` = 内核）
2. N=30 是否合适，还是按字符预算自适应（见自评审 P1-2）？
3. 报告里要不要给「完整版」入口（比如 `--report --all`）？我倾向先不做。
