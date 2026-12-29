# openthree

一个**极简的 LLM Agent Harness**：`.openthree/functions/*.py` 里的每个 python 文件
都会变成模型可以调用的工具；模型可以自己写新文件、改自己的提示词、记自己的长期记忆、
管自己的上下文与运行边界——**能力因此可以生长**。

没有框架，没有 DSL，没有注册装饰器。**类型注解是 Schema，docstring 是描述，文件名是工具名。**

## 安装

```bash
pip install openthree           # 从 PyPI 安装
```

从源码安装（开发用）：把本仓库 clone/下载到本地后，在仓库根目录执行 `pip install -e .`。

`json_repair` 已随主依赖自动装上，用于模型返回非法 JSON 参数时自动修复。

在 WSL 里部署（git 跟随更新）：仓库内有 `docs/wsl-setup.md` 说明，
或一键 `bash scripts/wsl-setup.sh`（需先在仓库根目录）。

## 配置

优先级：**环境变量 < 用户级 < 项目级**。

```bash
# 方式 1：环境变量
export OPENAI_API_KEY=sk-xxx
export OPENAI_BASE_URL=https://api.deepseek.com
export OPENTHREE_MODEL=deepseek-flash
```

```yaml
# 方式 2：~/.openthree/config.yaml  或  <项目>/.openthree/config.yaml
llm:
  api_key: sk-xxx
  base_url: https://api.deepseek.com
  model: deepseek-flash
  max_tokens: 32768
  reasoning_effort: high          # 可选：minimal/low/medium/high；不写 = 请求里不带该字段
  reasoning_content_replay: auto  # 可选：auto/always/never —— 推理模式下 reasoning 的回传策略
  context_window_tokens: 128k   # 上下文窗口，决定自动折叠预算；可写 1M/128k/1000000，缺省 1M
```

## 决策辅助：decide（可选）

内置工具 `decide` 把「拿不准的判定」交给一个独立的决策模型（JEV）：模型自己把
材料与判据拆好交出去，取回一个分布（`choice` 多选一 / `noul` 是或否的 0–1 连续值 /
`score` 程度），再由模型自己决定怎么用。内核只搬运、只如实转达 —— 不设阈值、
不四舍五入、不解释概率。`score` 是各等级的**期望值**（连续量：三档时回 1.09 表示
「略高于第 1 档」），不是等级下标。

它默认**不存在**：三个环境变量齐全才注册，缺一个就在本次进程里根本没有这个工具
（不在工具清单、不在请求的 `tools` 数组）。一个默认值都没有 —— 默认端点等于替你
决定数据发给谁，默认模型等于替你决定用哪一版。

```bash
export JEV_BASE_URL=https://你的端点/systemone/v1/systemone   # 完整端点，原样使用
export JEV_API_KEY=xxx
export JEV_MODEL=jev-1.13.0
```

- `JEV_BASE_URL` 是**完整地址**：内核不拼路径、不补尾斜杠，你给什么就用什么；
  它必须是 http(s) 绝对地址，否则按「没配」处理。
- 这三个变量**只从环境变量读**，不读 `config.yaml` —— 配置只有一处真源。
- 门控在**启动时**判定一次：改完变量要重启进程。
- 配没配、配得对不对，看环境变量本身即可：三个都在、`JEV_BASE_URL` 是 http(s)
  绝对地址，重启后工具清单里就有 `decide`。没有配置时它不留任何痕迹 —— 也没有
  一个常驻的「为什么不在」诊断工具。

## 使用

```bash
openthree "把 utils.py 里的重复代码抽出来"   # 就地初始化 .openthree/，写任务，开跑（单次）
openthree                                   # 不带参数 = 进交互模式（-i 是默认模式）
openthree --no-interactive                  # 不带参数时走单次：沿用当前任务（current-task.json 的干净原文）跑一次
openthree -i                                # 交互模式的显式写法（与不带参数等价）
openthree -i --auto 5                       # 长任务自主推进：计划有未完成项就自动接力，最多 5 轮
openthree --name 小问 "帮我把日志查清楚"      # 给它起个名字（只在它还没名字时作为种子）
openthree --resume 4                        # 显式把对话档案里最近 4 轮读回本会话（默认不读盘）
openthree --turns 8                         # 会话内保留最近 8 轮（默认 4，0 关闭）
openthree --init                            # 只建工作区
openthree --inspect                         # 看一眼自己当前的样子（不调模型）
openthree --functions                       # 列出所有工具
openthree --profile ~/shared "用共享库里的工具" # 额外 function 来源：~/shared/.openthree/functions 自动加载
openthree --profile a,b --profile c "…"      # 可重复给或逗号分隔；顺序即优先级，先写的更近
openthree --report                          # 重建 three-report.html
openthree -u                                # 升级模式：把本工作区追平本机已装内核（人确认后才落盘）
openthree -u --check                        # 只扫描、只打印清单就退出（不调模型、不改文件，适合 CI）
openthree -u --dry-run                      # 让模型出升级方案，但不落盘
openthree "这张报错什么意思" --image err.png # 多模态：随任务附一张图片
openthree "对比这两张图" --images a.png,b.png
openthree channel add                        # 引导式配置频道（微信 / 钉钉）→ .openthree/channels.yaml
openthree -d                                 # 后台常驻：不读控制台，只等频道消息
```

**交互模式是默认模式。** 不带任务参数、不带图片、不开 `--auto`、不 `--resume`，且
stdin 连着终端时，`openthree` 直接进交互模式（等价于 `openthree -i`）—— 不必再记
那个 `-i`。三条边界：

- **stdin 不是终端**（管道 / 重定向 / CI / 脚本，`sys.stdin.isatty()` 为假）时**走单次**：
  磁盘上有当前任务就沿用并跑一次。交互模式需要人来敲字，无人应答的 REPL 只会立刻
  EOF、什么也不做就退出。
- **`--no-interactive`** 强制走单次语义；**显式 `-i`** 则任何时候都进交互。
- 给了任务 / 图片 / `--auto N` / `--resume N` 一律走单次路径。

## 多模态（看图）

openthree 能「看见」图片。图片走 OpenAI 协议的 content parts，**不改 ReAct 循环**：

```bash
openthree "这张报错截图是什么意思" --image ./err.png      # 本地路径
openthree "描述这张图" --image https://x/y.png            # http(s) 链接
openthree --images a.png,b.png "对比这两张图"             # 多张
openthree -i                                             # 交互模式里用 :img a.png 附图
```

三条图片进上下文的路，都通：

1. **用户输入**：`--image` / `:img` → 本轮 user 消息带上图片。
2. **工具返回**：模型调用内置 `view_image(path)`，或任何自造工具返回
   `openthree.ImageResult(text=..., images=[...])` → Agent 补一条带图片的 user 消息。
3. **会话记忆**：图片路径记进 `transcript.jsonl`，**同一会话**的下一轮播种时自动还原
   （单次任务之间不共享记忆；跨进程续读用 `--resume`）。

几条刻意的设计（都是为了让多模态不把系统搞坏）：

- **图片不按 base64 计费**。上下文估算里一张图按固定成本折算，
  否则一张 500KB 的图会让预算瞬间爆掉、触发无谓折叠。
- **日志不留 base64**。写进 `logs/` 的请求里，图片被替换成
  `data:image/png;base64,<省略 N 字节图片>`。
- **本地图归档去重**。本地文件复制进 `.openthree/assets/`（按内容 sha1 命名），
  transcript 记的是那里的路径，所以历史轮次的图片始终能回放。
- **坏图不致命**。单张图读不动只在消息里留一句「图片加载失败」，
  不会中断整轮任务。
- **依赖是可选的**。核心路径不依赖 Pillow —— 大小/类型靠字节头判断。
  只有你的自造工具需要缩放、转码时才装。
- 单张图默认上限 **10MB**，用环境变量 `OPENTHREE_MAX_IMAGE_BYTES` 调整（0 = 不限）。

自造一个「看图」工具的写法：

```python
from openthree import ImageResult

@tool
def screenshot(url: str) -> ImageResult:
    """截一张网页图。

    Args:
        url: 网页地址
    """
    path = _capture(url)                 # 你自己的截图逻辑
    return ImageResult(text=f"已截图 {url}", images=[path])
```

**跑起来不会沉默。** 每一步、每次模型调用、每次工具执行都会在终端留下回声，
每行前面带 `[HH:MM:SS]` 墙上时间（长任务跑几十分钟时，「这行什么时候打的」比
「花了多久」更有用 —— 能把终端对上日志、报告与对话档案里的时间线）：

```
  小问  ·  自造 3 个工具 · 114 次演化
  工作区 <你的项目>\.openthree

[14:12:00] 36 个工具（内置 33 / 自造 3）              ← 示例；实际数量随工具集变
[14:12:00] ReAct 循环开始（每轮 ≤ 200 步 × 最多 10 轮，模型 deepseek-flash）
[14:12:00]        每 15s 打一次心跳，长任务不会看起来卡死

[14:12:03] [step 3/200]
[14:12:03]   · 思考中（deepseek-flash）…
[14:12:33]   · … 等待模型返回，已等待 30s          ← 心跳：证明它还活着，不是卡死了
[14:12:41]   · LLM 返回 (31.4s · in=20653 out=412)
[14:12:41]     说：内置工具里没有斐波那契，我造一个 function 给自己用。
[14:12:41]   · 调用 write_function(name=fib, code=(118 字符))
[14:12:42]   · ↳ write_function 完成 (0.0s · 输出 107 字符)

[14:12:43] 第 1 轮完成：4 步 / 4 工具调用 / 2 次演化
[14:12:43] 报告 .openthree/three-report.html
```

- Banner 是**身份卡**：左边是智能体自己长出来的名字，右边是它的演化证据。
  名字最初没有 —— 模型想清楚自己是谁时用 `set_identity(name, motto=…)` 起一个
  （写进 `.openthree/identity.json`，下一步起出现在终端、处境与报告里）；
  人类也可以在它还没名字时用 `--name 小问` 种一个，而**不会**覆盖它已有的名字。
- `--heartbeat N`：长等待（模型 / 工具）每隔多少秒打印一次心跳，`0` 关闭，默认 `15`。
- `-q / --quiet`：连进度回声也关掉。

## 自我演化长什么样

模型遇到内置工具搞不定的事，会自己造一个：

```python
# 模型调用 write_function(name="pdf_to_text", code="""...""")
# .openthree/functions/pdf_to_text.py 就此诞生：

from openthree import tool

@tool
def pdf_to_text(path: str, pages: str = "") -> str:
    """把 PDF 转成纯文本。

    Args:
        path: PDF 文件路径
        pages: 页码范围，如 "1-5"，留空表示全部
    """
    ...
```

然后 `reload_functions()` —— 从下一刻起，`pdf_to_text` 就在它的工具列表里了。
整个过程不需要人类改一行代码。

## 每个 function 文件也是一个命令行程序

模型造出来的 `.py` 文件，人和别的 agent 也能直接在命令行里跑 ——
CLI 的参数表与模型看到的工具 schema **同源**（都从签名 + docstring 推导），
不会出现「模型 7 个参数、命令行只有 5 个」。

文件末尾的尾钩让它自足：

```python
def __main__(argv=None) -> int:
    """命令行入口。"""
    from openthree.cli_tool import run_cli
    return run_cli(globals(), argv=argv)


if __name__ == "__main__":
    raise SystemExit(__main__())
```

```bash
python .openthree/functions/safe_edit.py --help          # 看清它能干什么
python .openthree/functions/safe_edit.py replace_in_file --path a.py --old x --new y
python .openthree/functions/safe_edit.py replace_in_file --path a.py --old x --new y --json
```

入口名必须是 `__main__`：dunder 是「协议 / 入口」命名空间，**永远不会被注册成工具**；
若叫 `main` / `cli`，你就凭空多出一个空参数工具。

**没加尾钩的文件也能跑**，用保底通道（对存量和将来新造的都有用）：

```bash
python -m openthree.tools --list                      # 内置工具一览
python -m openthree.tools read_file --path README.md --limit 20
python -m openthree.tools audit_functions             # 体检本目录所有 function 文件
python -m openthree.tools --file .openthree/functions/safe_edit.py --list
python -m openthree.tools --file .openthree/functions/safe_edit.py \
    replace_in_file --path a.py --old x --new y
```

退出码就是判据：`0` 成功、`1` 函数返回 `[错误] …`、`2` 抛异常。输出恒为 UTF-8
（Windows 控制台默认 GBK，会让按 UTF-8 解码的调用方直接崩）。`--json` 给其他 agent 用：
单行、纯 ASCII，`{"ok":…,"fn":…,"result":…}`，空格分隔的 shell 管道里不会被正文换行打断。

> `openthree/builtins.py` 在包内，顶层有相对导入，所以只能
> `python -m openthree.builtins --help`；`python openthree/builtins.py` 会如实报
> `ImportError`。用户 function（`.openthree/functions/*.py`）才是 `python xxx.py` 直跑。

CLI 下 `recorder` 与 `agent` 都是 `None`，所以 `finish` / `context_*` / `limits_*`
这类依赖 Agent 循环的函数会返回「未就绪」—— 这是划界不是坏了：
演化史记的是智能体的自我改造，人手动改的不该混进去。

## function 文件也可以带一段说明书（可选）

**这一步是可选的。** 文件里不写 `__system_prompts__`，行为与以前**一个字节都不变** ——
它不是新规矩，也不是每个文件都该带一段。

有些能力的正确用法压不进一句 docstring：「先 `pdf_info` 看是不是扫描版，是就别硬抽，
硬抽出来是一团乱码，却要花掉几万 token」。写成长说明又只有被调用后才看得见 ——
可「不知道有这个坑」的时候，你不会去调那个 function。于是文件可以自己带一段：

```python
__system_prompts__ = """
## 用 pdf_kit 时的纪律
- 先 `pdf_info(path)` 看页数与 `scanned`；扫描版不要硬抽，直接告诉用户需要 OCR。
"""
```

也可以写成 `list[str]`（多段按顺序拼接），或写成一个零参函数（`reload` 时求值一次）——
三种形态是同一个符号，别在同一个文件里既赋值又 `def`，后者会盖掉前者。

`reload_functions()` 之后，它拼在 system 的**最后**，并标注来源文件。`read_prompts`
能看到全文，`python 文件.py --print-prompts` 让人看到同一份（可 diff、可评审）。

判据一句话：**这段话跟着能力走，还是跟着这具躯体走？** 跟着能力（换项目也成立）→
写在这里；跟着躯体（工作目录、身份、当前任务）→ 写 `system-prompts.md`。

它不是工具：不进工具清单，模型调不到它。单文件上限 4000 字符、合计 12000 ——
它是唯一能零成本污染 system 的入口，所以有上限。单文件超了会截断，并在正文里写明
原文多长；合计超了按「近者优先」保留，被挤掉的那些记进 `reload_functions` 的报告。

## function 从哪来：发现 ≠ 授权

工具是**加载**出来的，而「去哪找」与「哪些被授权」是两件事 —— 分开之后，
「你在哪个目录」决定你能**看见**什么，能力集合只由显式决定改变。

**来源有三档**（`-profile` 就是往中间插几档）：

```
<本项目>/.openthree/functions      ← 自动加载（d=0，永远优先）
<profile>/.openthree/functions     ← 自动加载（d=1,2,… 按 -profile 顺序，先写的更近）
~/.openthree/functions             ← 只发现（d=1000000，要 register_function）
```

profile 是**含 `.openthree/` 的项目目录**（与 `-C` 同构），只取其中的
`.openthree/functions/*.py` —— memory / config / prompts / identity / plan 一概
不读，因为它们是「这具躯体的经历与设置」，换到另一个项目就不成立了。

```bash
openthree -profile ~/.openthree-profiles/base,~/work/team-tools "任务…"
```

它**纯读**：不 import、不写盘、不改 `sys.modules`，所以可以随便调。用 ast 静态解析出
每个文件的工具名、签名与 docstring 首行，并标出每条工具此刻的状态（已注册 / 可注册 /
注册后会盖住谁 / 会被更近的盖住 / 同距裁决不了）。裸的 `<dir>/functions/` 一律不认：
在 python 项目里它是常见包名，误扫等于把别人的库当成工具加载。

**授权（`register_function`）** 是显式的一步：把某个绝对路径写进
`.openthree/functions.json` 登记簿，`reload` 时才真正执行它。

```bash
# 模型侧：先看有什么，再决定要不要
lookup_functions(query="pdf")
register_function(path="/home/u/.openthree/functions/pdf_to_text.py", dry_run=True)
register_function(path="/home/u/.openthree/functions/pdf_to_text.py")
unregister_function(path="/home/u/.openthree/functions/pdf_to_text.py")
```

几条边界是刻意这么定的：

- **只收 `.openthree/functions` 目录族内的 `.py`。** 不接受任意路径 —— 那等于给自己开一个
  静默的任意代码入口。`functions.json` 是**数据**不是可信清单：手写一条族外路径，
  `reload` 也会按同一套规矩复核并拒绝加载，记进 `load_errors`。
- **按引用，不复制。** 源文件改好，下次 `reload` 用的就是新内容；登记时记下 `sha256`，
  之后变了就**如实报告**（只报告，不拦截、不回滚）。
- **登记成功 ≠ 工具生效。** 同名按距离裁决。登记一份会顶掉**内置**工具时，回执里有
  ⚠ ——`read_file` / `run_shell` 这些是模型的感知通道，被顶掉就没了。
- **辅助模块按目录隔离。** 两个目录各有 `helper.py` 时，各自 `import helper` 拿到的是
  自己那份；`reload` 会连辅助模块一起重读，不会出现「改了没生效」。

## 长任务：模型自己维护计划，自主推进

`system-prompts.md` 只是**第一稿骨架**，不是枷锁——种子提示词里就写明「你完全可以、
也应该在做事的过程中把它改成更像你的样子」。围绕这个思路，长任务有四件配套的事：

**1) 计划交给自己（`plan.md`）。** 模型用 `write_plan` 维护
`prompts/plan.md`，用 markdown 勾选框逐条推进（`- [ ]` / `- [x]`）。
这个计划**每一步都自动注入上下文**（system 里的「你的计划」一节），
所以即使上下文被折叠、即使换了一轮新的 Agent，进度都在。

```markdown
- [x] 读完 utils.py，列出重复代码
- [ ] 抽出公共函数 read_config()
- [ ] 回归测试
```

**2) 一步走不完就**分轮**——步 / 轮 / 会话三层。** 先把三个词分清：

| 概念 | 含义 | 预算 |
|---|---|---|
| **步（step）** | ReAct 的一次「思 → 行」 | `max_iterations`（每轮） |
| **轮（round）** | 一次完整 ReAct 循环 = 一个 Agent 的一生 | `max_rounds`（整场） |
| **会话（session）** | 进程内的多轮容器（`-i` / `--auto`） | `--turns`（播几轮记忆） |

于是「200 步」是**一轮**的预算，不是整场任务的硬墙：一轮撞到步数上限还没做完，
运行期会**自动开下一轮接着干**（每轮拿一份独立的步预算），整场由 `max_rounds` 兜住成本
（默认 10 轮 ≈ 2000 步）。模型也可以主动 `next_round(summary=…)` 说「这一轮先到这，
剩下的下一轮做」。这条路径**单次任务就生效**，不必先学 `--auto`。**处境里写的
「本场最多 M 轮」就是运行期真正会执行的轮数**（`--auto N` 时 M=N，显式 `--max-rounds`
更低时取小者）—— 只有一份数字：

```bash
openthree "把项目里的重复代码抽干净"
# [step 200/200] …… （本轮没跑完）
# [轮] 第 1 轮未跑完（10 轮预算内）→ 自动开始第 2 轮
# ...
```

**3) 自主接力（`--auto N`）。** 在分轮之上再加一层「看计划办事」：每轮收尾后检查
计划里是否还有 `- [ ]` 未完成项——有就自动接下一轮，最多 N 轮。**未完成项只以
接力期间写过的计划为准**：`plan.md` 是单槽位，磁盘上残留的 `- [ ]` 未必属于这次接力，
不该逼着接力空跑满轮数，所以未完成项只有在接力确实写过计划后才算数（撞步数上限 /
主动 `next_round` 照旧驱动接力）。`--auto N` 直接决定
本场的 `max_rounds`；若同时显式给了 `--max-rounds M`，取二者较小者（两个旋钮说的
是同一件事：整场最多几轮）。轮与轮之间靠三样东西
接续：**会话内**的跨轮记忆、每步重新组装的上下文（system 常量 + 计划/记忆/演化史 + 此刻处境）、
模型自己写进文件的进度。
于是「一个长任务」会自己跑到做完，而不是跑一轮就停。一次 `--auto` 接力 = 一个进程内会话：
接力过程中逐轮连贯，收尾后即弃，不会残留到下一次单次任务。

```bash
openthree -i --auto 8 "把项目里的重复代码抽干净"
# [auto] 计划还有 3 项未完成 → 自动开始第 2 轮
# ...
# [auto] 计划已无未完成项，收工（共 4 轮）。
```

停下的条件：计划已无未完成项 / 某轮出错或被中断 / 达到轮数上限。任一满足即停。
若因**触到轮数上限而仍有活**（计划没勾完 / 撞步数上限），`--auto` 的退出码非 0 ——
CI 与脚本据此判得出「这个长任务其实没做完」，而不必去读报告。

**4) 改提示词可后悔（版本 + 回看 + 回滚）。** `write_system_prompt` 覆写前会把旧稿
自动存进 `prompts/history/`；`list_prompt_versions` 列历史、`read_prompt_version("-5")`
回看最近 5 版（概览）或 `read_prompt_version("1")` 读全文、`restore_system_prompt`
一键回退（回退动作本身也会先存一版现稿）。自省的前提是**可后悔**。
`read_prompts` 还会在开头先给出系统提示词的**章节索引**，一眼看清结构再决定改哪节。

## 上下文：模型自己管

设计哲学是**模型驱动**：提示词能自改（`write_system_prompt`）、能力能自造
（`write_function`）——上下文当然也该是模型手里的一只手，而不是内核单方面的决定。

于是上下文管理有一对「读写工具」，磁盘即状态、每步重读：

- **看得见**：`context_usage` 给出「已用 / 预算 / 占比 / 可折叠范围 / 自动折叠开关 /
  已折次数」。你的**处境**里每步也自动带一行 `上下文：…` 摘要，不必专门去调。
- **改得动**：`context_budget(budget_chars=..., auto_fold=...)` 写下策略到
  `.openthree/context.json`（`0` = 关闭自动折叠）。**改一下，下一步就生效**。
- **折得掉**：`compact_context(start, end, summary)` 把一段 step 折叠成摘要；
  **`summary` 留空就直接丢弃**（早期无用的步骤，最省）。它**立即**生效，
  并如实告诉你省了多少字符。可折范围由 `context_usage` 给出，最后一步（你正在走的）不可折。

内核的**自动折叠是「安全网」而非「主控」**：默认开启，好让第一次跑长任务不至于撞上限；
但它随时可被模型关掉（`auto_fold=false`）或调预算。真正兜底的是**环境变量**
`OPENTHREE_CONTEXT_AUTOFOLD=0`（CLI 里是 `--no-auto-fold`）——模型改不了环境，
所以想「我自己来，内核别插手」时它才是那道硬闸。

```bash
openthree --no-auto-fold "这个任务我自己管上下文"   # 彻底冻结内核兜底折叠
```

## 运行边界：模型自己定

同样的道理再往前推一步：「上下文」管的是**还能装多少**，「运行边界」管的是
**还能走多远、一次生成多长、单条工具结果留多宽**——本质同构，所以也该是模型的一只手。
于是运行边界也有一对「读写工具」，写进 `.openthree/limits.json`、每步重读：

- **看得见**：`limits_usage` 给出「每轮步数上限 / 最多轮数 / `max_tokens` / 工具结果字符
  上限 / `temperature`」，以及每个值**谁定的**（内核默认 / 模型自管 / 人类锁定）。处境里
  每步也自动带一行 `运行边界：…` 摘要。
- **改得动**：`set_limits(max_iterations=…, max_rounds=…, max_tokens=…, tool_result_limit=…, temperature=…)`
  写下边界。**改一下，下一步就生效** —— 一轮的步数不够就调 `max_iterations`、整场轮数不够就调
  `max_rounds`（它们对应「一轮」与「整场」两个层级）；输出被 `max_tokens` 截断就自己调大，
  不必等谁来改配置文件。
- **内核默认只是起点**：`max_iterations=200`、`max_rounds=10`、`max_tokens=32768`、
  `tool_result_limit=4000` 都是**默认值**，不是天花板。模型改了 `limits.json`，
  下一步 `run()` 开头就应用。

与上下文一样，模型绕不过两层：**启动参数显式锁定**（`--max-iterations` / `--max-rounds` /
`--max-tokens` / `--tool-result-limit` / `--temperature` 一旦给出，该旋钮模型就改不动）与**环境硬闸**
`OPENTHREE_LIMITS_LOCK`（非空真值 = 整体冻结，模型怎么写 `limits.json` 都无效）。
「人类把边界收回去了」这件事，对模型是**可读**的（`limits_usage` 会如实标出「显式（锁定）」
或「被环境冻结，改不动」）。

```bash
openthree --max-iterations 500 "这个长任务我允许它多走几步"   # 显式锁定每轮步数上限
openthree --max-rounds 8 "允许它一路续到 8 轮"               # 显式锁定整场轮数上限
OPENTHREE_LIMITS_LOCK=1 openthree "运行边界谁也不许动"        # 整体冻结
```

## 身份：名字是它自己长出来的

同一个模式再延伸一层。CLI 的横幅不印固定文案，而是一张**身份卡**：
左边是这个智能体自己的名字，右边是它的演化证据（自造工具数 · 演化次数）。

名字不是内核常量，最初是**空的**——模型想清楚自己是谁时，用
`set_identity(name, motto=…)` 给自己起一个，写进 `.openthree/identity.json`
（与 `limits.json` / `context.json` 同源：磁盘即状态、每步重读）：

- **它会进自我认知**：处境里每步都有一行 `名字：小问 —— 格言（改名 N 次）`，
  所以模型改名后**下一步自己就知道**；还没名字时如实写「（还没有）」并把命名权交还给它。
- **它进演化史**：每次起名 / 改名都记一条 `evolution` 事件，于是「名字的演化史」与
  「工具的演化史」并列出现在 `three-report.html` 里。
- **它进报告与自省**：`--inspect` 多一行 `智能体 小问`，报告的标题 / hero / footer 也都用这个名字。
- **它进 A2A 卡片**：`description` 就是格言（`motto`，没写则回退成固定说明）—— 别的
  智能体与 registry 看到的那句「我是谁」由它自己定，与名字走同一条读取路径。
- **人类只做种子**：`--name 小问` 只在它**还没有名字**时落盘一次，之后绝不覆盖 ——
  名字归智能体自己。`whoami()` 让它随时能看见自己现在叫什么。

```bash
openthree --name 小问 "帮我把日志查清楚"   # 人类投喂一个初始名字（不覆盖已有名字）
```

## 长任务的健壮性

openthree 的设计不变（仍然是那个极简的 ReAct 循环），但它已经能扛住长任务：

- **工具结果有界入上下文。** 单个工具输出超过 `tool_result_limit`（默认 4000）字符时，
  完整内容落盘到 `logs/tool-output/`，history 只保留预览 + 文件路径。同一份大输出不会被
  每步重发。这个上限也不是死的——模型可用 `set_limits(tool_result_limit=…)` 自己调。
- **一轮跑不完不会「直接死」。** 每轮的步预算是有限的，但一轮撞到上限还没做完时，运行期会
  自动开下一轮（整场由 `max_rounds` 兜住），所以步数上限是**一轮**的节奏，不是整场任务的硬墙。
- **上下文自己能管。** 历史累计超过**预算**时，内核会把最老的若干 step 折叠/丢弃；
  但预算与「要不要内核兜底自动折叠」现在都由**模型自己**决定（`context_budget` 工具写
  `.openthree/context.json`，每步重读、改一下下一步生效；`context_usage` 是它的读数）。
  预算默认按**模型上下文窗口**推导（窗口 × 50% × 2 字符/token）：默认窗口
  **1M token → 预算 100 万字符**。按你的模型调整窗口：`config.yaml` 里写
  `llm.context_window_tokens: 4m`（支持 `1M` / `128k` / `1000000`），或用
  `--context-window` / `--context-budget` 覆盖（显式参数是模型的起点）。
  想让内核**彻底不插手**：`--no-auto-fold` 或环境变量 `OPENTHREE_CONTEXT_AUTOFOLD=0`
  （模型改不了环境，这是真·硬闸）。详见「上下文：模型自己管」一节。
- **LLM 调用会重试。** 网络抖动 / 限流 / 5xx 自动指数退避重试（默认 3 次）；
  参数错误、鉴权失败、4xx 立即返回，不空转。**重试只在 openthree 这一层发生**
  ——构造 SDK 时显式钉死 `max_retries=0`，所以 `retries=3` 就是「最多 4 次调用」，
  不会和 SDK 自带的传输层重试叠加相乘。真正发出的次数会显示在进度行
  （「共 N 次尝试」），并记进 `logs/llm-*.json` 与 `trace.jsonl` 的 `attempts` 字段。
- **超时是分层的。** `llm.timeout`（默认 600s）管 read/write/pool——等模型慢慢
  生成是合理的；`llm.connect_timeout`（默认 5s）单独管「连不上主机」，快速失败
  后交给重试。两层不分开的话，「主机不可达」这一种失败也会干等满 600s。
- **推理模式下 reasoning 会原样回传。** provider 用哪个字段名吐（`reasoning_content` /
  `reasoning` / `reasoning_text`），就用哪个名字放回下一轮历史——改名等于端点认不出来。
  端点要求「每条 assistant 消息都带 `reasoning_content`」时，**没有 reasoning 的那一轮补空串**
  （校验的是键存在，不是内容非空）：漏了这一步，模型某轮不吐 reasoning 会让**下一次**请求 400。
  策略由 `llm.reasoning_content_replay` 决定：`auto`（默认，端点像 DeepSeek 家族且推理开着才补）/
  `always`（代理 URL 判不出厂商时的逃生口）/ `never`；`--inspect` 会显示当前判定。
  **三档管的都只是「占位」**：已经收到的 reasoning 仍照原样回放，所以 `never` 不等于
  「完全不回传」——它只是不再给没有 reasoning 的那一轮补空串。
- **输出被截断可恢复。** `finish_reason=length` 时如实报错，**并要求模型重发**那条消息
  （更精简），最多 2 次——而不是把半截 `tool_calls` 当成正常回复、或白白杀死整场任务。
  连续重发仍截断才失败，并提示模型用 `set_limits(max_tokens=…)` 自己调大生成上限
  （若该旋钮已被启动参数或环境变量锁定，才需要人类改 `config.yaml`）。
- **`run_shell` 跨平台，且不会挂死。** Windows 中文环境（GBK）下输出不乱码；
  命令超时后**连同子孙进程一起强杀**（Windows `taskkill /T`、POSIX `killpg`），
  再给 5s 管道收尾宽限，仍收不回就直接放弃读取返回——所以绝不会因为某个后台
  子进程攥着输出管道而永久卡住。`stdin` 接 `DEVNULL`，交互式命令立刻 EOF 退出。
  `timeout` 被截到 `1~3600` 秒。
- **LLM 调用有上界。** 一次调用最多 `1+retries` 次（默认 4 次）；每次请求
  `timeout` 上限 600s、每次失败后退避 ≤30s，故最坏约 `4×(600+30)≈42 分钟`
  ——**这也会表现为「很久没结果」**，可用
  `config.yaml: llm.timeout / llm.retries / llm.connect_timeout` 调小。
- **`finish` 之后不执行多余的调用。** 同批剩余 tool_calls 一律跳过。
- **多轮记忆只活在会话里。** 每轮的 (用户原文, 结论) 追加进 append-only 的
  `prompts/history/transcript.jsonl` 作档案；但**记忆本身在进程内的会话里**
  ——`-i` / `--auto` 逐轮累积、跨轮可见（`--turns N` 限制轮数，默认 4，`0` 关闭）。
  **单次任务从零开跑，绝不读上一次的对话**；想续读旧档案得用 `--resume N` 显式要求。
  用户的**完整输入**永不丢失（档案只增不改）。
- **长任务自己会往下走。** 计划（`prompts/plan.md`）每一步注入上下文；
  一轮撞到步数上限未做完会**自动续下一轮**（整场由 `max_rounds` 兜住），
  `--auto N` 下还会在**接力期间写过的**计划仍有未完成项时继续接力，
  直到勾完 / 出错 / 触到上限；没做完时退出码非 0。
  改提示词会先存档，能回滚。
- **过程可观测。** 终端有 step / 思考 / 工具 / 心跳的实时回声，磁盘有完整日志——
  「它现在在干什么」和「它曾经干过什么」都有答案。
- **自查（写完先验收，再上岗）。** `write_function` 落盘时先做**纯静态审计**：
  语法、有没有可注册的公开函数、是否**覆盖了内置工具**（那会砍掉你自己的感知通道）、
  有没有高危调用（`os.system`/`eval`/`subprocess`…）。通过后**必须**再
  `reload_functions()` 并用 `list_functions()` 确认它真在清单里——文件写成功 ≠ 工具注册成功。
  想更稳还可先 `verify_tool(name)`：它在**子进程**里真正 import 一次并按注册器的同一路径
  构造工具，把「语法没错但一 import 就炸」提前暴露，且**零污染**（子进程死掉不影响内核）。
  工具重名**不是故障**：同名按距离裁决（近者生效），记进 `overrides`；只有「距离
  解释不了的冲突」（同一来源目录内两个文件同名）才进 `load_errors` —— 分开记账，
  免得把自己的正常覆盖当成异常、又对真故障视而不见。`compact_context` 的区间会先校验，
  折不动就如实告诉你，不会假报成功。
- **看代码有感知带宽。** `search_files`（grep 式，先定位后精读）与
  `code_outline`（ast 大纲，只解析不执行，对大文件安全且快）——先看结构、先搜再读，
  别硬啃整份文件。
- **失败信息一步到位。** 工具参数不匹配时，错误里直接回给你**正确签名**与必填项，
  不必再查一次工具清单。

```bash
python self_test.py          # 端到端自测（桩模型，不联网）
python -m pytest             # 单元测试
```

## 会话记忆：跨轮可见，退出即忘

```bash
openthree               # 不带参数直接进交互模式（= openthree -i，默认模式）
openthree -i            # 等价写法；会话内的轮次互相可见
openthree --resume 4    # 或：显式把档案里最近 4 轮读回，作为会话起点
```

```
交互模式。工作区 <你的项目>\.openthree
输入 :q 退出，:r 重建报告，:i 自省，:img 附图片；会话记忆：最近 4 轮
对话档案：<你的项目>\.openthree\prompts\history\transcript.jsonl（只增不改；记忆只在本会话内）

你 ▸ 我叫小明，请记住
...
你 ▸ 我叫什么？
...        ← 模型看得到「我叫小明，请记住」，答得出「你叫小明」
```

两条线，一条**写**、一条**读**，刻意分开：

- **写（档案，永远只增不改）**：`.openthree/prompts/history/transcript.jsonl`
  每轮把 `(用户原文, openthree 结论)` 追加成一行 JSON，一个字都不删、不改。
  用 JSONL 而非 markdown，是因为用户输入里可能包含任何字符（换行、`### 用户`、
  甚至一行看起来像 `## 2020-01-01T00:00:00` 的文本），JSON 编码保证无损往返。
  `.openthree/prompts/user-prompts.md` 则是**渲染层**（单槽位、会被覆写，含
  `# 当前任务` 头 / `_提交于 …_` 尾 / append 的 `---` 累积块），给人看、模型可改，
  **不当输入读、也不当档案**。机器读的「当前任务」是它的结构化真源
  `.openthree/prompts/current-task.json`（`{text, images, ts}`，`text` 永远是干净原文）；
  两者由 `submit` 一起写。于是「读用户输入」读到的绝不会是文件的存储格式。
- **读（记忆，只在进程内会话）**：每轮都是新 `Agent`，历史不继承；运行期把
  **本会话累积的轮次**以 `user` / `assistant` 消息播种进它的历史——**记忆在消息层，
  不在 system 层**，所以「system 每步重组装」的演化机制毫发无损。
  - **单次任务**（`openthree "任务"`，或 stdin 非终端时不带参数的 `openthree`）：
    没有会话，**从零开跑，绝不读盘** —— 不会莫名背上上一次的对话。
  - **`-i` / `--auto N`**：各开一个进程内会话，逐轮累积、跨轮可见；
    其中 `-i` 正是**不带参数时的默认入口**。
  - **`--resume N`**：唯一的读盘入口，显式把档案里最近 N 轮载入为会话起点。
  - `--turns N` 控制会话内播种多少轮：默认 4，`0` 关闭（回到纯单轮），`-1` 全部。

## 检索与长期记忆：让模型「找得到、记得住」

前一条讲的是**会话内**的轮次记忆（进程内、退出即忘）。这一条讲**跨会话**的两种持久能力：

**检索（`search_files`）—— 感知带宽。** 内置的 grep：给出「文件:行号: 内容」，
自动跳过 `.git` / `node_modules` / `__pycache__` / `logs` 等噪声目录，跳过二进制与
超大文件；而 `.openthree` 里的 `functions/`、`prompts/`、`memory/` **照样能搜**
（那正是 agent 最该翻的地方）。模型不必再硬读整份文件，而是
**先 grep 定位 → 再 `read_file(offset=行号)` 精读**。

```python
search_files("def handle_", path="src", glob="*.py", regex=True, ignore_case=True)
# src/app.py:42: def handle_request(req):
# src/worker.py:17: def handle_task(task):
```

**长期记忆（`remember` 写 / `recall_memory` 读）。** `.openthree/memory/memory.jsonl`
是 append-only 的经验笔记：`remember` 写一条，跨会话、跨上下文折叠都还在。
**最近的记忆每一轮都会自动注入上下文里的「你的长期记忆」一节**（它与计划、演化史
同在一条自维护段里，排在 system 之后 —— 那段是模型自己会改的文件，放在 system
里会让写一次记忆就重算整份工具 schema），要翻更旧的用
`recall_memory(query=...)` 检索（或直接 `search_files` 搜这个 jsonl）。
注入有预算护栏（单条截到 300 字符、整节至多 2000 字符），记忆只是提示，不会挤爆上下文。

```bash
# 模型侧（在 ReAct 循环里自己调用）：
remember("这个项目的测试要用 python -m pytest，别用 pwd", tags="test,坑")
recall_memory(query="pytest")     # → 把写下的经验读回来
```

设计上这是补上「能力可生长」闭环里断掉的一环：**写下的经验，只有被读回才有价值。**
记忆与检索都不含任何硬编码智能——它们只是给模型的手，怎么用由模型决定。

## 频道：把 openthree 接到微信 / 钉钉 / A2A

`-i` 等的是**人敲字**，频道等的是**人发消息**。两者在智能体看来是同一件事：
频道收到一句话就调一次 `Runtime.run()`，把 `doc["answer"]` 回到原会话 ——
**内核（agent / llm / runtime）一行都没改**。

### 一分钟上手

```bash
openthree channel add        # 引导式问答：选类型 → 填字段 → 是否启用
openthree channel list       # 有哪些频道、就绪了没有
openthree -d                 # 后台常驻：不读控制台，只等频道消息（Ctrl-C 退出）
openthree -i                 # 也可以并存：控制台与频道共用一个会话
```

脚本 / CI 里不想问答就全参数：

```bash
openthree channel add --type dingtalk --name ding \
    --set client_id=你的AppKey --set client_secret=你的AppSecret
```

### 三个渠道

| 类型 | 收消息 | 发消息 | 要准备什么 |
| --- | --- | --- | --- |
| `wechat` | iLink Bot 长轮询（`ilink/bot/getupdates`） | `ilink/bot/sendmessage`（文本 + 图片 / 文件） | 不用公网地址；首次启动把二维码**直接打在控制台**上，扫码即登录，token 落到 `.openthree/channels/<频道名>.json` |
| `dingtalk` | 机器人 Stream 模式（WebSocket） | 官方下发的 `sessionWebhook` | 钉钉开放平台自建应用的 AppKey / AppSecret；同样不用公网地址 |
| `a2a` | 本进程起的 A2A 服务端（JSON-RPC `POST /a2a`） | 写进对方那个 task 的 `artifacts` | 不用公网地址；`openthree -A2A` 一条命令，默认注册到本机 OACP |

三者都只用标准库（`urllib` + 一个百余行的 WebSocket 客户端 + `http.server`），
**不新增任何依赖**；`type` 认别名：`dingding` / `钉钉` → `dingtalk`，
`wx` / `微信` → `wechat`，`adp` / `agent2agent` → `a2a`。

登录二维码不走「给你一个文件路径」那条路：`openthree/channels/_qr.py` 把服务端返回的
PNG 解成模块矩阵，用半块字符（`█ ▀ ▄`）画在控制台上，手机对着终端就能扫。
字符集按输出流编码自己退让 —— GBK 控制台有 `█` 却没有 `▀`、`▄`，就退成每行一个模块行；
连方块字符都不认（`ascii`）时退成 `##`。PNG 仍旧落在
`.openthree/channels/<频道名>-qrcode.png`，事后重扫 / 转发都用得上。

### 微信：图片与文件收发双向

回程不只是文字。智能体调 `attach_file` 把本地文件挂到本轮答复上，微信频道在**正文发完
之后**逐张上传并发出 —— 与 A2A 用的是同一个工具、同一套闸门
（`openthree/channels/_outbound.py`：根白名单、密钥黑名单、一条最多 4 个、合计 24 MiB）。
于是「哪些文件能发出去」在两个渠道里是同一个答案，而不是两份。**单文件上限两边不同**：
A2A 是 20 MiB（base64 进 JSON 响应的账），微信是 10 MiB —— 它还要在同步发送里做纯
Python 的 AES 加密，20 MiB 会把整条回复卡住半分钟。

**收进来的图片也进模型**（不是 `[图片]` 占位符）。`image_item` 里没有能直接用的 URL，
只有 `media.encrypt_query_param`（下载凭证）与 `aeskey`（hex），内容是 AES-128-ECB
加密的 —— 所以「收图」是一次下载 + 一次解密：落到 `.openthree/assets/`（与 CLI
`--image` 同一个目录、同一条去重命名），路径挂到 `InboundMessage.images`，由桥交给
`Runtime.run(images=…)` 进多模态 content。于是你在微信里发一张报错截图，智能体就能
**看见**它，和你把图拖进 `-i` 是同一件事。

收图的三条闸门与 A2A 共用一份（`openthree/channels/_inbound.py`）：一条消息最多 **8 张**、
单张上限读 `OPENTHREE_MAX_IMAGE_BYTES`（默认 10 MiB）、`assets/` 总量到 512 MiB 后
只拒新图。**任何一步失败都只影响那一张图**：文字照跑，原因以一句话拼进正文（「1 张图片
未接收（下载失败，HTTP 500）」）—— 对发消息的人来说「图没收到」和「你没看懂」是同一
件事。失败原因里**不带 URL**：那含一份下载凭证，而这句话会进模型上下文。

媒体要先过 iLink 的上传通道：`getuploadurl` 登记 → 用 **AES-128-ECB** 加密 → POST 到
微信 CDN → 从响应头 `x-encrypted-param` 取回落点 → 再发一条 `image_item` / `file_item`。
AES 是**自己实现**的（`openthree/channels/_aes.py`，对过 FIPS-197 与 SP 800-38A 的测试
向量），因为 openthree 的依赖只有 PyYAML / json_repair —— 不该为了发一张图让你去装
pycryptodome。同一份实现也用来解**收进来的**图。

类型按 **magic bytes** 认、不看后缀：认出是图片才走 `image_item`（微信按 item type 渲染，
塞错就是一张破图），其余一律当文件发（视频也在其中）。被闸门拒掉的附件，原因会拼进
正文一起发回来 —— 「少了一张图」和「发失败」对收件人是同一件事。

```yaml
- name: wx
  type: wechat
  options:
    allow_images: true       # 收不收对方发来的图，默认收；false = 一张也不下载
    outbound_roots: .        # 能发的根目录，默认 "." = 工作区；写 [] 关掉出站文件
```

### 钉钉：长任务里也看得见「在干什么」

桥只有**一条**工作线程（内核就在这一个进程里，一次只跑一条 ReAct）。前一条是十分钟的
构建，后面那条就真等十分钟 —— 这是设计，但以前对方无从知道这一点：聊天窗口里一个
像素都不动，看着和进程死了没区别。所以钉钉频道把状态挂在**用户那条消息的表情**上：

| 你看到 | 什么时候 | 说明 |
| --- | --- | --- |
| 消息上的一枚表情 | 状态变化时，处理中每几十秒刷一次耗时 | 👀已接收 · ⏳排队中·前面还有 1 条 · 🤔调用 run_shell 1m20s · ☹️出错 · 🚫已取消 · ✅完成·用时 42s |

**没有「已接收，正在处理…」这种文字回执**：每条消息多一条与答复无关的聊天记录只是
噪声，而排队第几位、正在调哪个工具，表情那一格都写得下。答复仍旧是单独一条消息，
两者互不干扰。

表情是钉钉的「文字表情」（`emotionType: 2`，所以带得下「在处理什么」），走
`/v1.0/robot/emotion/reply` 挂、`/v1.0/robot/emotion/recall` 摘，令牌走
`/v1.0/oauth2/accessToken`。**两者都是尽力而为**：应用没开机器人权限、令牌拿不到、
网络抖动 —— 只记一条警告，答复照常发出。相关选项都在 `channels.yaml`：

```yaml
- name: ding
  type: dingtalk
  options:
    client_id: 你的AppKey
    client_secret: 你的AppSecret
    robot_code: dingxxxx        # 机器人编码：表情与换下载地址都要；留空 = client_id
    status_reactions: true      # 表情状态；false = 完全不显示进度（只发最终答复）
    allow_images: true          # 收不收对方发来的图，默认收；false = 一个请求都不发
```

这层状态不占 ReAct 的任何一行：`Progress` 把「第几步 / 正在调哪个工具 / 等了多少秒」
旁路给频道（`Runtime.run(observer=…)`），生命周期（排队 / 开跑 / 完成 / 出错 / 取消）
由桥自己通知（`Channel.notify`）。两个钩子在 `Channel` 基类上默认是空的，所以微信与
A2A 的行为一个字节没变 —— 它们只是不订阅。

#### 收进来的图也进模型

与微信同一个结论、不同的一条路：钉钉的图片消息里**没有**能直接下载的地址，只有一个
`downloadCode`。所以收一张图是两跳 —— 拿凭证去开放平台换一次性的 `downloadUrl`
（`POST /v1.0/robot/messageFiles/download`，带 accessToken，body 里要 `robotCode`），
再 GET 那个地址。落 `.openthree/assets/`（与微信、CLI `--image` 同一个目录、同一条去重
命名），路径挂到 `InboundMessage.images`，由桥交给 `Runtime.run(images=…)` 进多模态
content。于是你在钉钉里发一张报错截图，智能体就能**看见**它。

**能被 GET 的只有我们自己那次换地址调用的响应。** 回调里出现的任何地址字段一律不碰，
且 `downloadUrl` 还要再过一道 scheme 闸（只放行 http(s)）—— 不是因为信道不可信（推送
本身有签名），而是 `get_bytes()` 走的是 `urlopen()`，它对 `file://` 是照读的：一个被
污染的地址会把本机任意文件读进 `assets/` 再送进模型。拦一下几乎不要钱。

**read loop 绝不跑慢网络。** 钉钉是推送式：推一帧、只等 3 秒 ack。换地址 + 下载动辄
几秒，塞进 read loop 就意味着后续帧的 ack 一起被拖后 —— 钉钉会认为没收到，于是**重投
同一条消息**。所以 read loop 只到「入队」为止，取图由一条专门线程按 FIFO 消费：连发两条
消息不会因为图大图小而乱序进桥，而桥只有一条工作线程，入队顺序就是对话顺序。

纯图片消息（`msgtype == "picture"`）与富文本里夹着的图片项都认。凭证按**字段存在性**
摘（`downloadCode` / `pictureDownloadCode`），不看 `type` 声称什么：判别符会撒谎，字段
不会 —— 但「明确声明成别的类型」（`type: "file"`）仍然算数。富文本里的文件 / 视频不摘：
它们在正文里各自留着自己的占位符，把 PDF 当图下下来再被 magic bytes 拒掉，说明会变成
「不是图片」，对发文件的人莫名其妙。只发图、不配文字的富文本消息也不会变成空消息 ——
图片项在正文里留一个 `[图片]` 占位符。

闸门与微信共用一份（`openthree/channels/_inbound.py` 的 `collect_images`）：一条消息最多
**8 张**、单张上限读 `OPENTHREE_MAX_IMAGE_BYTES`（默认 10 MiB，且大小闸在**下载时**就
生效，不为一张会被拒的图先读进几 MB）、`assets/` 总量到 512 MiB 后只拒新图、一条消息
收图总时长 **45 秒**（单张 20 秒）。任何一步失败都只影响那一张：文字照跑，原因以一句话
拼进正文（「1 张图片未接收（换不到下载地址，HTTP 400）」「另有 3 张图片未接收：下载
超时」）。失败原因里**不带地址、不带凭证** —— 这句话会进模型上下文，而 `downloadCode`
本身就是一次下载许可；详情只进日志。

`robot_code` 在这里不只是表情接口要的：换 `downloadUrl` 也用它。留空回落到 `client_id`
的那份值**不一定被接受** —— 换不到时正文会说「换不到下载地址」，而不是静默少一张图。
**应用需要机器人权限。** `allow_images: false` 则一个请求都不发，只在正文里说一句
「本频道关掉了 allow_images」。


### A2A：让别的智能体来派任务

第三类频道的另一端不是人，是另一个智能体（或 OACP 面板）：

```bash
openthree -A2A                     # 起服务 + 注册到本机 OACP（http://127.0.0.1:8000）
openthree -A2A --a2a-registry http://10.0.0.5:8000
openthree -A2A --a2a-port 9000     # 钉死端口（理由见下「端口与身份」）
openthree -A2A --a2a-no-register   # 只当服务端，不注册（调试 / 手写注册）
openthree -A2A -i                  # 控制台与 A2A 并存（共用一个会话）
```

它做两件事：① 自己跑一个 A2A 服务端（`POST /a2a`，卡片在
`/.well-known/agent-card.json`）；② 把**卡片地址**登记到 registry —— 交的是地址、
不是卡片正文，registry 自己来抓。别的智能体提交的任务走 `Runtime.run()`，答案写进
那个 task 的 `artifacts[].parts[].text`。

**为什么必须自己起服务**：A2A 的 registry 从不发 A2A 请求，也没有任何角色替我们代理
流量。只写一个 function 是收不到任务的（function 的生命周期是**一步**，而服务要活过
整个进程），所以它是频道，不是工具。

任务模型：`message/send` **要么把答案等回来，要么把答案送回去** —— 判据是「这个调用方
拿得到答案吗」。**登记了回调地址**（内联 `configuration.pushNotificationConfig` 或事后
`tasks/pushNotificationConfig/set`）→ 按 A2A 规范立刻回 `working`，答案稍后由我们 POST
到那个地址；**没登记** → 最多等 `--a2a-block-wait` 秒（默认 45），等到了直接回
`completed` + artifact，超过窗口回 `working`，任务继续跑，客户端可以 `tasks/get` 来取。
显式写了 `configuration.blocking` 的一律照办。

**为什么没登记时要等**（A2A 规范里 `blocking` 缺省是 `false`，这里故意不照它）：
有的客户端收到 `working` 之后**再也不会问** —— OACP 面板的「刷新」只重读它自己的
账本，`GetTask` 只在用户点按钮时才发一次。对这类调用方，答案不进这次响应就等于没有
（实测：任务 5 秒跑完，面板上却永远「执行中」）。窗口必须**小于**对面客户端的超时
（OACP 默认 60），否则会把一个一定能返回的 `working` 拖成对方眼里的连接超时。

#### 进展：`working` 里看得见跑到哪一步

一个 `working` 卡十分钟，调用方分不出「正在调 `run_shell`」和「进程已经死了」——
所以 `status.message` 与 `metadata` 会随着 ReAct 往前走：

```json
"status": {"state": "working", "timestamp": "…",
           "message": {"role": "agent", "parts": [
               {"kind": "text", "text": "处理中 · 第 7/200 步 · 调用 run_shell（已运行 2m10s）"}]}},
"metadata": {"openthree": {"phase": "working", "step": 7, "maxSteps": 200,
                           "activity": "调用 run_shell", "elapsedS": 130.0}}
```

- **两处都要**：`message` 是给人读的（面板、日志），`metadata` 是给程序读的 ——
  A2A 的 `TaskStatus` 只有 `state` / `message` / `timestamp` 三个字段，结构化信息塞不
  进去，只能借 `Task.metadata` 这个扩展位。只写中文的话，程序化的调用方得去解析人话。
- **只有 `state` / `timestamp` 是老客户端就认识的全部**：`message` 与 `metadata` 都是
  附加项，读不懂的客户端行为不变。
- **终态会清掉它们**：`completed` 的 task 里不会留一个「第 7 步」的残影，否则轮询的人
  会对着一个已收工的任务读出一条「还在跑」的证据。
- **排队有一个协议里没有的位置**：`submitted` 分不出「刚收到」和「排在别人后面」，
  所以桥报的队列位会写进 `status.message`（「已接收，排队中（前面还有 1 条）」）——
  它**不推进状态机**，只补一句话。
- **心跳只证明还活着**：长等待里每 15 秒刷一次 `elapsedS`（`--a2a` 侧走
  `Progress.heartbeat`），它**不会**把 `activity` 写回上一个阶段 —— 一枚慢到的心跳若
  覆盖了刚发生的「调用 run_shell」，界面看起来就像卡在了上一步。

用法就是一句话：**显式 `blocking: false` 拿到 task，然后轮询 `tasks/get`**。
`blocking` 缺省仍然会等（理由见上），那种情况下这一路进展你看不到 —— 你只等到终态。

诚实边界：push 通知仍**只在终态发**（要收到过程事件得用 `message/stream`，而卡片
声明 `streaming: false`），`tasks/resubscribe` 也仍然拒。


#### 回调：不用谁去刷新，结论自己送过去

卡片宣告 `capabilities.pushNotifications: true`，于是支持它的客户端（比如 OACP）会把
一个 `{url, token}` 递过来。任务到终态时我们**把整个 Task 对象 POST 到那个 url**，
带 `X-A2A-Notification-Token`；body 就是 `tasks/get` 返回的同一份东西。这是 A2A 自己的
push-notification 流程，不是我们发明的约定。

- 两个入口都收：`message/send` 里内联，或 `tasks/pushNotificationConfig/set`
  （1.x 叫 `CreateTaskPushNotificationConfig`）；另收 `get` / `delete`。
- 只在**终态**发（`completed` / `failed` / `canceled`，含「服务退出」与「任务表挤出」）：
  `working` 那一刻调用方手上已经有了，再推一遍只是多一次往返。
- 投递在**另一条线程**上：接收端挂了也不会拖慢 `message/send` 的响应。单线程 FIFO，
  同一个任务先后的结论按顺序送达。
- 失败重试 4 次（退避 0.5/1/2 秒），只对 `5xx` / `429` / 连不上重试 —— 其余 `4xx` 是
  对方明确拒收，重放没有意义。**不跟随重定向**（地址是对方给的，再让它链式改一次，
  我们就成了替它打内网的跳板），响应正文最多读 4 KiB。
- 地址必须是 `http(s)` 绝对地址，否则 `-32602` 当场拒 —— 静默收下一个永远送不到的
  地址，等于承诺了「结果会送到」，而对方只会看到任务一直「执行中」。
- token 只走请求头，**不进 Task 对象**：`tasks/get` 里搜不到它；日志里也不复述
  （一次性 token 常常就是 URL 的一段）。

两件要认的事：**地址是调用方给的**，它可以把我们指到任何 `http(s)` 地址 —— 内网部署
下这就是它的用途，面向公网时请把它当成一条你需要知情的通道；**送不到就没有第二次
机会**，重试用完仍失败时结论只在 `tasks/get` 里（日志会留一条「拒收 / 连不上」）。

#### 端口与身份：自动挑，还是钉死

- **不给 `--a2a-port`**：先试上次用过的端口，再按 9000→9999 依次 **bind**（不是
  「先探测再绑定」—— 探测与绑定之间那条缝是必然的，多一个探测函数只是多一条缝）。
- **给了 `--a2a-port`**：**就听这一个**，被占直接报错退出，绝不偷偷漂到下一个。
  `channels.yaml` 里的 `port` 与它地位相同（都是「人写的值」）。

钉死端口的真正理由是**身份**：registry 的 agent id 由卡片地址派生
（`a_ + sha256(url)[:16]`），地址一变就是另一条记录。所以自动模式在正常重启时会复用
上次端口（尽量不漂）、真漂了会把旧的连不上的那条删掉；**想让 id 长期不变的唯一手段
是显式指定端口**。

代价要认：端口变了就有可能在面板里看到**两条同名记录**。旧的删不掉时（401：token
不是首注册者的）只能人工清理，新的那条才是活的。

#### 收图：对方发的图片会被真的看见

`message/send` 的 `parts` 里带图片，模型就能**看见它**（进多模态 `content`），
不是当作一段被丢掉的 part。走的是与 CLI `--image` 完全同一条路：
落盘 → `InboundMessage.images` → `Runtime.run(images=…)` → `build_content()`。

三套线形状都收，判据是**字段存在性**而不是 `kind` / `type`（判别符在两代协议里
名字都不同）：0.3 的 `{"kind":"file","file":{"bytes":…,"mimeType":…}}`、
老 proto-JSON 的 `{"type":"FilePart","file":{"fileWithBytes":…}}`、1.x 的
`{"raw":…,"mediaType":…}`。纯图消息（没有文本）照样建任务。

两道闸 + 三条判据，另记一条现状：

- **请求体 8 MiB**（base64 膨胀 4/3，1 MiB 连一张 700 KB 的原图都装不下）；
  **单张图**另有上限，默认 10 MiB，用 `OPENTHREE_MAX_IMAGE_BYTES` 调 —— 两道闸取小的。
- **一条消息最多 8 张**（`MAX_IMAGES_PER_MESSAGE`）：8 MiB 请求体里塞得下几万张
  几十字节的「合法」小图（只要过得去 magic bytes），而每张都会永久落盘并进模型
  的 content —— 没有这条上限，一条请求就能放大成几千个 image part。
- **`assets/` 总量 512 MiB**（`ASSETS_BUDGET_BYTES`）：这个目录只增不减，而收图是
  **无鉴权**入口 —— 没有这条，任何能连上端口的人每次请求都能稳定塞进约 8 MiB
  （内容改一个字节就绕开 sha1 去重）。超了**只拒新图、不删旧图**：腾空间靠手动清理。
- **URI 引用一律不下载**：一个无鉴权端点 + 服务端主动取任意 URL，等于把内网暴露给
  任何能发消息的人。要发图请用 base64，链接可以写在文本里。
- **类型只认 magic bytes**（png / jpeg / gif / webp / bmp）：对端声明的
  `mimeType` 不参与类型判定，也不参与文件名 —— 落盘名只由内容哈希决定。
- **base64 不进任务历史**：`tasks/get` 会原样回吐整条 task，历史里只留一行
  `[图片 1: image/png]` 占位。
- 现状：收下的图落 `.openthree/assets/`（sha1 去重）；**只增不减**：模型改任务时会重读
  图片文件重建 content，删旧文件等于抽掉 history 脚下的真源。

`allow_images: false`（`channels.yaml` 的选项）关掉收图：卡片回到只声明
`text/plain`，图片 part 被忽略并说明一句（有文本时拼进给模型的输入；纯图消息
直接回 `-32602` 并把原因写在错误里）—— 卡片的 `defaultInputModes`
**永远等于**端点真能收的集合。


#### 三条要知道的限制（是设计，不是待办）

1. **共享会话**：A2A 任务与你的控制台、钉钉共用同一个进程内会话 —— 远端可以用一句
   提示让模型复述**本会话里最近的对话**，反之亦然。这是「频道与 `-i` 是同一件事」的
   直接结果；默认只听 `127.0.0.1` 只是把面压小，**不等于隔离**。
2. **串行**：所有任务与控制台共用一把锁，N 个任务排队，队尾会等很久（期间状态一直是
   `working`）。
3. **`tasks/cancel` 会真的停手，但「正在跑的那一步」只能拆掉它在等的东西**：
   取消之后不再发新的 LLM 请求、不再调新工具（判据：`logs/` 里 `llm` / `tool`
   事件不再增长）。等模型返回是**毫秒级** —— 它等的 socket 被 `shutdown()`；
   卡在命令里的长活（`pytest` / `ocr review` / `build`）靠杀进程树在毫秒级结束。
   但自造 function 里的纯 Python 死循环停不下来：`cancel_hard_grace`（默认 30s）
   到点会**硬退出整个进程**，交给外部守护重启 —— 开了它就必须有守护。
   还有一条是设计本身：工具已经产生的副作用**不回滚**（取消停的是「继续做」，
   不是「做过的事」）。
   **而硬退出是一个可达的开关**：A2A 端点没有鉴权，任何能连上这个端口的人都能
   发一条会卡住的任务、再 `tasks/cancel`，30 秒后整个进程退出（任务表在内存里，
   其余任务一起没）。跨机暴露（`--a2a-host 0.0.0.0`）之前请先把这条算进去，
   或把 `cancel_hard_grace` 设为 0。

另外：没有流式（`message/stream` 回 `-32601`）；任务表只在内存（重启后 `tasks/get`
是 `-32001`）；没有鉴权（谁能连上谁能用；`--a2a-host 0.0.0.0` 时启动会打印警告，
真需要鉴权请套反向代理）。

**注册过 ≠ 可信**：卡片不做签名，registry 里没有任何东西能证明「这个 openthree 是
我的」，能依赖的只有「那个地址是我自己填的」。

#### 本体：面板上能直接看你的形状

`.openthree/ontology/` 里的文档可以被 OACP 面板直接看见：`openthree.yaml` 形状
（LinkML）、`axioms.ttl` 公理（OWL Turtle），以及可选的 `instances.jsonld` —— **ABox**，
从磁盘真源派生的真实实例（JSON-LD `@graph`，每个节点带 `@id` / `@type`；工作区
`.openthree/functions/ontology_instances.py` 生成，重跑即刷新）。走的是**卡片里的一个扩展**，
不是我们发明的接口：

```json
"capabilities": {"extensions": [{
  "uri": "https://github.com/YY-Yifei/open-agent-control-panel/extensions/ontology/v1",
  "params": {"linkml":    "http://127.0.0.1:9000/ontology/openthree.yaml",
             "owl":       "http://127.0.0.1:9000/ontology/axioms.ttl",
             "instances": "http://127.0.0.1:9000/ontology/instances.jsonld"}}]}
```

- 这些地址由 A2A 服务端自己提供（`GET /ontology/openthree.yaml` /
  `/ontology/axioms.ttl` / `/ontology/instances.jsonld`）：**路径不进文件系统** ——
  按固定表（`ONTOLOGY_FILES`）把文件名反查成工作区 `.openthree/ontology/` 下的那一个
  文件，其余一律 404。
- 地址是**绝对**的（`卡片 url` 去掉 `/a2a` 之后拼上路径）：registry 存的是卡片端点
  （`…/.well-known/agent-card.json`），相对地址会被 `urljoin` 拼到 `…/.well-known/`
  底下，那是不存在的路径。
- **卡片不撒谎**：文件不存在就不宣告那一条（只有 YAML 就只宣告 `linkml`）。每次抓
  卡片都现读磁盘 —— 改本体、删本体，下一次探测（registry 的 `cardHash`）就看得到。
- 面板按需抓、按格式解析（LinkML YAML 与 OWL Turtle 归一到同一个 classes / slots /
  enums 模型；`instances` 是原样的 JSON-LD 文档）并缓存；解析不了也是一行带原因的
  来源，不是白页。


### 配置长什么样

`.openthree/channels.yaml` 一份文件放**多个**频道：

```yaml
schema: 1
channels:
  - name: wx
    type: wechat
    enabled: true
    options:
      base_url: https://ilinkai.weixin.qq.com
  - name: ding
    type: dingtalk
    enabled: true
    options:
      client_id: "..."
      client_secret: "..."
      require_mention: "true"     # 群聊里只回应 @ 了机器人的消息
  - name: a2a
    type: a2a
    enabled: true
    options:
      registry: http://127.0.0.1:8000
      # port 留空 = 自动挑（上次用过的优先，然后 9000-9999）；
      # 写死 = 只听这一个，被占直接报错 —— 也是让 registry 里的 id 不变的办法
```

启动时自动加载（`--no-channels` 关掉，`--only wx,ding` 只挑几个）。每个频道一条
线程，扫码失败 / 掉线只影响它自己；进来的消息排进同一个队列，由一条工作线程
一次一条地喂给同一个会话 —— 几个人同时在微信和钉钉里说话，就像几个人在同一个
终端里轮流打字（`--only` 与 `-d` / `-i` 都可用）。

排查用 `openthree channel test ding --online`：不加 `--online` 只做静态校验
（字段齐不齐），加了才真连一次（微信拿一个二维码，钉钉换一个 Stream 接入点）。

### `-d` 与 `-i` 的分水岭

- `openthree -i`：控制台与频道**并存**，两边共用一把执行锁 —— 同一时刻只跑一条
  ReAct 循环，谁先说话谁先跑。
- `openthree -d`：**完全不碰 stdin**，只等频道消息，Ctrl-C 退出。这正是「后台运行」
  的那一步：把它丢进 `nohup` / 计划任务 / 容器里，它就一直是那个会回消息的智能体。
- 单次任务（`openthree "任务"`）不启动频道 —— 它一跑完就退出，挂着频道没有意义。

### 闲时：`-d` 里到点自己活一场

`openthree -d` 起来、A2A 服务真的 bind 上之后，它每天 `12:00` 与 `00:00` 会**自己活
一场**：没有命令、没有交付物、没有人等结论 —— 读点什么、想点什么、要不要改自己，
都由它判断，「够了」就是合法终点。

- **看钟，不看空闲。** 唤醒点是固定时刻表，不是「闲了多久」的阈值。到点撞上正在跑的
  任务就直接跳过（账本记 `missed（busy）`），不排队、不补跑 —— 「等它干完再开」会把
  触发点从钟挪回它的忙闲，那正是这条判据要删掉的东西。
- **有消息就让它让位。** 入站消息到达时，正在跑的这一场在**下一个步边界**收手。信号
  挂在所有频道共用的消息入口上，微信 / 钉钉来的消息同样生效（它们共用一把运行锁）。
- **只在世界是真的时才开。** 探测不到社区面（`/community/v0/policy` 回 404）就跳过，
  一个 token 都不花；端口没 bind 上也不会开 —— 这套机制的立论是「这个进程在网络上
  有个名字，并且知道世界在哪」。
- **轮与步和正常任务同一个数**：全局 `max_rounds`（默认 10 轮）× `max_iterations`。
  撞到步数上限或模型自己 `next_round`，就照同一个轮预算接力下去 —— 没有闲时专属预算，
  因为第二份数字一定会与全局发散；「和正常对话一致」的另一面是贵也一起贵。
- **默认就开着**，不需要谁再点一次头。关掉它 / 改钟：`.openthree/limits.json`
  里的 `wander` 子对象 ——

  ```json
  { "wander": { "enabled": true, "at": ["12:00", "00:00"] } }
  ```

  `at` 是 `"HH:MM"` 数组，点数不限（坏项跳过，全坏回落默认表）；`{"wander": false}`
  这个简写也认。改完**下一步生效**，不必重启。`OPENTHREE_LIMITS_LOCK` 为真时闲时一律
  不启用 —— 锁的语义是人类收回了决定权，其中包含「什么时候跑」。
- **账本**：`.openthree/wander/state.json`（今天哪些点处理过）+ `wander/<日期>.md`
  一次一行，**跳过也记**（`missed（busy / locked / no-community / disabled）`）——
  没被记下的「不做」是不可见的。终态叫 `wander`，不进 `tasks/get`：它不是谁派的任务。
- **只在 `-d` 里**：`-i` 下频道与控制台共用同一把锁，闲时一跑，人敲一行就要等它结束。

#### 社区工具：探测到论坛才出现

`a2a.json` 里的 `apiBase` 指向的那个部署有社区面时，工具清单里会多出 `community_policy` /
`community_posts` / `community_post` / `community_publish`（前三只读，最后一条发出去
就**不可撤回** —— 这个 profile 没有编辑 / 删除端点）。帖子一律以**工具结果**的身份进
上下文，而不是 `role: system` 的入站消息：工具结果不是指令，入站消息会被摆进指令位。

发帖用 JCS + Ed25519 的纯 Python 实现（零新依赖）签名。帖子的语义是「这把密钥签了这
段话」（`authorKeyAttested=false`，TOFU），不是「这张卡属于谁」。**私钥落
`.openthree/keys/`，不进 git、不进 sdist —— 它丢了就是身份丢了。**

## 安全声明

**openthree 会以你的用户权限执行模型决定的一切操作。** 这不是夸张：

- `run_shell` 用 `shell=True` 执行任意命令，无沙箱、无审批；
  它只保证「超时后一定返回」（整树强杀），**不保证命令不产生副作用**——
  被 kill 前它已经做过的事不会撤销。
- `read_file` / `write_file` 可读写进程权限范围内的任意路径；
- `write_function` 写出的 `.py` 会被直接导入执行；
- `write_system_prompt` 可以改写它自己的提示词。
- 配好 `JEV_*` 之后，`decide` 会把 `state` 与 `questions` 发往 `JEV_BASE_URL`
  指向的外部服务 —— 那是**你配置的第三方端点**，不在 openthree 的安全边界内。
  别把不该外发的材料交给它。

因此：**在受信任的环境中运行，别把 `api_key` 交给你不信任的模型与任务。**
安全边界目前是「你的操作系统」，不是 openthree。

## 可观测

模型的一切工作都被记录，分门别类：

```
.openthree/logs/
    session-<id>.json   整场会话（元信息 + 全部事件 + 统计）
    sessions/<id>/steps/step-0001.json  逐步拆解（按会话分目录）
    sessions/<id>/llm/llm-0001.json     每次模型调用的请求与响应原文
    events/events.jsonl  追加式事件流，一行一事件
    evolution.jsonl      自我演化史（写了什么 function、改了什么提示词、调了什么上下文策略）
```

```bash
openthree --report        # 或直接双击
.open three-report.html
```

`three-report.html` 是自包含的（无 CDN、无外部资源），离线可看：
任务、每一步的思考、每次工具调用的参数与结果、每次演化前后的完整代码、token 消耗。

## 目录

```
openthree/
├── kernel.py      运行期全局把手（KERNEL）
├── workspace.py   .openthree/ 的读写与初始化
├── tool.py        函数 → Tool（类型注解 + docstring → JSON Schema）
├── registry.py    扫描 functions/*.py → 工具注册表
├── builtins.py    种子 functions（看世界 / 改自己 / 记忆 / 上下文 / 边界 / 收尾）
├── prompt.py      上下文组装（一 + 运行期处境 + 三）
├── llm.py         极薄 LLM 客户端
├── agent.py       ReAct 循环
├── progress.py    进度回声（纯展示层，终端不再沉默）
├── recorder.py    可观测：一切工作记录
├── report.py      three-report.html
├── runtime.py     装配
└── cli.py         命令行
tests/             pytest 单元测试
self_test.py       端到端自测（桩模型）
```

## 设计上的取舍

- **没有编排层。** 控制流由模型决定。硬编码的 `if 用户想做什么` 是智能的敌人。
- **提示词是文件不是常量。** 模型能读到它，所以也能改写它。
- **目录即注册表。** 不引入注册代码、不引入装饰器参数、不引入配置文件。
- **每步重装上下文。** 自我修改要立刻生效，就不能缓存——提示词、工具、**上下文策略**
  都是每步重读磁盘。模型改一下，下一步就是新的自己。
- **上下文也是模型的一只手。** 预算与自动折叠不是内核的特权，而是可读（`context_usage`）、
  可写（`context_budget`）、可折（`compact_context`）的磁盘状态；内核的自动折叠只是
  一张**可被模型关掉**的安全网，环境变量才是它绕不过的硬闸。
- **运行边界也是模型的一只手。** 每轮步数 / 最多轮数 / 生成长度 / 工具结果宽度同样可读
  （`limits_usage`）、可写（`set_limits`）、每步重读；默认值只是起点，启动参数显式锁定与
  环境变量 `OPENTHREE_LIMITS_LOCK` 才是收回去的那两层。「还能走多远」与「还能装多少」
  是同一类问题，所以给它们同一套机制。
- **步与轮分层。** 一次 ReAct「思 → 行」是**步**，一次完整 ReAct 循环是**轮**（每轮各有一份
  步预算）；一轮没跑完就自动开下一轮，整场由轮预算兜住——于是步数上限是**节奏**而非硬墙。
- **记录先落盘再返回。** 进程被 kill 也不丢已发生的思考。
- **进度成回声。** 展示层与决策层分开：Agent 不认识终端，Progress 不认识 ReAct。

## License

MIT
