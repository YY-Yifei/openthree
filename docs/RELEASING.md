# 发布到 PyPI —— 完整清单

本文档记录把 openthree 发布到 [PyPI](https://pypi.org) 的全过程。
**本地该做的都做完了**（见文末「本地已验证」），剩下的是需要人肉操作的几步：
注册账号、开 2FA、拿 API token、执行上传。

---

## 0. 现状速览

| 项目 | 状态 |
| --- | --- |
| 包名 `openthree` 在 PyPI | **已占用**（本仓库所有；线上最新 `0.9.0`，见 <https://pypi.org/project/openthree/>） |
| 版本 | `0.9.0`（`pyproject.toml` 与 `openthree/__init__.py:__version__` 必须同步；已上传的版本不可覆盖，改动只能发新版本号） |
| 构建 | `python -m build` ✓ 产出 `dist/openthree-<ver>-py3-none-any.whl` + `.tar.gz` |
| 元数据 | `twine check` ✓ 两个 PASSED（0.9.0 产物） |
| 安全 | sdist **不含 `.openthree/`**（`MANIFEST.in` 有 `prune .openthree` 安全网，API key 不外泄）；`recursive-include docs *.md` 按**磁盘**收集而非 git，未跟踪的废案靠 `MANIFEST.in` 里显式 `exclude` 挡住 |
| 测试 | 808 passed / 1 skipped（仓库根，0.9.0 实跑） |
| 依赖 | `PyYAML>=6.0`、`json_repair>=0.30` —— **`openai` 已移除**：LLM 传输由 `openthree/llm.py` 用标准库 `http.client` 实现，于是 `pydantic` / `pydantic-core`（Rust）/ `httpx` / `anyio` 都不再进入依赖树；频道层同样只用标准库 |

> ⚠️ `0.1.0` 一旦上传到 PyPI **不可覆盖**（只能发新版本号）。
> 所以务必先走 TestPyPI 演练一遍。

---

## 1. 一次性准备

### 1.1 注册 PyPI 账号

- 正式：<https://pypi.org/account/register/>
- 测试：<https://test.pypi.org/account/register/>（与正式账号**相互独立**，需分别注册）

### 1.2 开启 2FA

PyPI 强制要求双因素认证。用任意 TOTP App（Google Authenticator / 1Password 等）扫码。
**务必保存好 recovery codes。**

### 1.3 创建 API token（不要用账号密码上传）

- 正式：<https://pypi.org/manage/account/token/>
- 测试：<https://test.pypi.org/manage/account/token/>

首次发布时，token 作用域选 **“Entire account”**（项目还不存在，无法选具体项目）；
发布成功后，**建议重建一个只针对 `openthree` 项目的 token**，把账户级 token 删掉。

token 形如 `pypi-XXXXXXXX...` 的一长串随机字符，**只显示一次**，立刻存好。

### 1.4 配置凭据（二选一）

**方式 A —— `~/.pypirc` 文件**（Windows：`%USERPROFILE%\.pypirc`）

```ini
[distutils]
index-servers =
    pypi
    testpypi

[pypi]
username = __token__
password = pypi-填写你的正式token

[testpypi]
repository = https://test.pypi.org/legacy/
username = __token__
password = pypi-填写你的测试token
```

> Windows 上请把该文件权限收紧（只允许自己读）。注意 `.gitignore` 不要把它提交进去。

**方式 B —— 环境变量 / 交互输入**

```bash
# bash
export TWINE_USERNAME=__token__
export TWINE_PASSWORD=pypi-xxxxxxx
```

Windows cmd：

```bat
set TWINE_USERNAME=__token__
set TWINE_PASSWORD=pypi-xxxxxxx
```

> `username` 必须写成字面量 `__token__`，password 才是 token 本身。

### 1.5 安装构建/上传工具

```bash
python -m pip install --upgrade build twine
```

本项目验证时用的是 `build 1.5.0` / `twine 7.0.0`。

---

## 2. 每次发布前：本地自检

在仓库根目录依次执行（全部应通过）：

```bash
# 1) 版本号一致性（两处必须相同）
#    pyproject.toml: [project] version
#    openthree/__init__.py: __version__
python -c "import openthree,re,pathlib;v=re.search(r'version\s*=\s*\"([^\"]+)\"',pathlib.Path('pyproject.toml').read_text()).group(1);print('pyproject',v,'| __init__',openthree.__version__);assert v==openthree.__version__, '版本号不一致!'"

# 2) 全量测试（pyproject.toml 的 addopts 已带 -q，别重复传）
python -m pytest

# 3) 清理旧产物后重建
rmdir /s /q dist 2>nul & rmdir /s /q openthree.egg-info 2>nul
python -m build

# 4) 元数据自检（应为两个 PASSED）
python -m twine check dist/*

# 5) 安全核验：sdist 里不得出现 .openthree / config.yaml / api_key
python -c "import tarfile,glob;n=tarfile.open(glob.glob('dist/*.tar.gz')[0]).getnames();b=[x for x in n if '.openthree' in x or x.endswith('config.yaml')];print('suspect:',b or 'NONE');assert not b"

# 6) 内容核验：sdist 只应收 git 跟踪的文件
#    MANIFEST.in 的 recursive-include 按**磁盘**收集，不看 git ——
#    磁盘上留着但没提交的草稿会跟着一起发布出去。这里排掉 setuptools
#    自己生成的 PKG-INFO / setup.cfg / *.egg-info。
python -c "import subprocess,glob,tarfile;t=tarfile.open(glob.glob('dist/*.tar.gz')[0]);pre=t.getnames()[0].split('/')[0]+'/';packed={m.name[len(pre):] for m in t.getmembers() if m.isfile() and m.name.startswith(pre)};gen=lambda x:x in ('PKG-INFO','setup.cfg') or x.startswith('openthree.egg-info/');tracked={p.replace(chr(92),'/') for p in subprocess.run(['git','ls-files'],capture_output=True,text=True).stdout.split()};bad=sorted(x for x in packed-tracked if not gen(x));print('not in git:',bad or 'NONE');assert not bad"
```

---

## 3. 试发布到 TestPyPI（强烈建议，尤其首版）

```bash
python -m twine upload --repository testpypi dist/*
```

然后在**干净的虚拟环境**里安装验证：

```bash
python -m venv /tmp/tp && source /tmp/tp/bin/activate     # Windows: 用对应 Scripts\activate
pip install -i https://test.pypi.org/simple/ \
            --extra-index-url https://pypi.org/simple/ openthree
openthree --inspect     # 应打印工作区/工具/上下文信息，无异常
```

> `--extra-index-url` 指向正式 PyPI 是为了让 `PyYAML`/`json_repair` 等依赖能从正式源装到
> （TestPyPI 上不一定有）。

---

## 4. 正式发布到 PyPI

```bash
python -m twine upload dist/*
```

看到 `View at: https://pypi.org/project/openthree/0.1.0/` 即成功。

> **首版提示**：若用账户级 token 上传，上传成功后会收到一封 “A new release has been
> created” 邮件；建议随后把账户级 token 撤销、换成项目级 token。

### 实际发布记录

- **2026-10-14**：`openthree 0.1.0` 已正式上传 PyPI（`twine upload` 输出
  `View at: https://pypi.org/project/openthree/0.1.0/`）。
  发布前把 README 里会原样渲染到 PyPI 页面的 `<repo>` 占位符去掉了，并**重建产物**后重传。
- 之后从 PyPI 全新 venv 实装 `openthree` 成功，`openthree --inspect` → 31 工具就绪。
- **续**：`0.1.0` 的产物是「净化本机痕迹 / 停止追踪工作区」之前打的，事后解包复核确认
  它带着当时 docs/README 里的**本机路径示例**（Windows 上的项目绝对路径、WSL 的挂载盘路径）
  ——**无凭据**，但不该带。`0.1.0` 不可覆盖，处置见下一节。
- **2026-10-14**（`openthree 0.1.2`）：把 `0.1.1` 之后合入的三项修复正式发到 PyPI ——
  ① 横幅改显示智能体自己长出来的名字（`6c7b78e`）、② 模型调用重试收敛到一层 + connect
  超时分离 + 补 500 分类（`9e67e66`）、③ 「读取用户输入」不再读到文件存储格式 / 上一次的
  输入（`beab5e1`）。`0.1.1` 无凭据/本机痕迹问题，**无需 yank**。
- **2026-10-15**（`openthree 0.1.3`）：把「`-i` 是默认模式」与四处机制修复正式发到 PyPI（`52035f4`）——
  ① 不带参数、且 stdin 连着终端时直接进交互模式（等价 `-i`），stdin 非终端（管道 / CI）自动退回单次，新增 `--no-interactive` 强制退回；
  ② **P1** 纯图片输入（`:img X` + 空回车 / `--image` 不给任务）不再回落到磁盘上的旧任务；
  ③ **P2** 交互模式退出（`:q` / EOF / Ctrl-C）在 `finally` 里 `end_session()`，不再泄漏会话记忆；
  ④ **P3** `--auto` 只把「本次接力动过的」`plan.md` 未完成项算作还没做完，陈旧计划不再拖满轮数；
  ⑤ **P4** `--auto` 触到轮数上限而仍有活时退出码非 0（`auto_unfinished`），CI 判得出「没做完」。
  测试数 256 → 309。`0.1.2` 无凭据/本机痕迹问题，**无需 yank**。
  **状态：已正式上传 PyPI**（`twine upload` 输出 `View at: https://pypi.org/project/openthree/0.1.3/`）。
  发布后验证：PyPI JSON API 可见 `0.1.3` 与两个文件（whl 129173 B / sdist 208004 B，与本地一致）；
  另建全新 venv 从 `https://pypi.org/simple/` 实装 `openthree==0.1.3` → `import` 报 `0.1.3`、`python -m openthree --inspect` → 33 工具就绪 ✓
- **2026-10-20**（`openthree 0.1.4`）：把 `0.1.3` 之后合入的三项运行边界变更正式发到 PyPI ——
  ① `max_tokens` 内核默认 8192 → **32768**（无任何配置层级提供时生效；`LLMConfig` 字段默认与
  `load_config` 回落值同源，`b449f16`）；
  ② `max_rounds` 内核默认 3 → **10**（整场自动接力轮数，每轮 200 步 ≈ 最长 2000 步，`459ad12`）；
  ③ `run_shell` 超时兜底不再对已交给读线程的管道 `close()`（旧写法与读线程争同一把锁，
  在「子进程退出但孙进程仍攥着写端」的形态下会让 `timeout` 失效、函数挂死；现在放弃读取并
  如实报「输出管道未能收尾」，`4080ce9`）。
  测试数 309 → **312**。三项都只是默认值与健壮性变化，**不改变已显式配置的行为**
  （`config.yaml` / `.openthree/limits.json` / 启动参数优先级不变）。
  升级建议：`0.1.4` 无凭据/本机痕迹问题，`0.1.3` **无需 yank**。
  **状态：已正式上传 PyPI**（`twine upload` 输出 `View at: https://pypi.org/project/openthree/0.1.4/`）。
  发布后验证：PyPI JSON API 的 `releases` 含 `0.1.4`、`latest=0.1.4`；远端两个文件的 sha256 与本地
  逐字节一致（whl `2152f10b…` / sdist `193f54df…`）；另建全新 venv 从
  `https://pypi.org/simple/` 实装 `openthree==0.1.4` → `import` 报 `0.1.4`、
  `python -m openthree --inspect` → 33 工具就绪、`run_shell(timeout=2)` 2.4s 返回并报「命令超时」。
- **2026-10-20**（`openthree 0.1.5`）：把「测试自身不留垃圾」这一条修好再发 ——
  `tests/test_builtins.py` 的 `test_run_shell_survives_orphan_holding_pipe` 刻意造一个
  脱离的孙进程持有输出管道（被保护的不变量要求这个形态），但它是刻意脱离的，
  杀树够不着它，于是每跑一次测试就在机器上留下一个 `sleep(3600)` 的进程。
  现在孙进程把 pid 写进 tmp 目录、用例在 `finally` 里按 pid 结束它，并断言收尾确实
  发生（pid 没记下来或杀不掉即判失败）；睡眠时长同时降到 120s，作为收尾失败时的兜底。
  运行期代码与 `0.1.4` **完全一致**（`whl` 内四个关键模块逐字节相同），
  只有 sdist 里的这份测试变了 —— 所以 `0.1.4` **无需 yank**：装 whl 的人拿到的代码一样，
  从 `0.1.4` sdist 从源码装的人才会拿到那个会留下孤儿进程的测试。
  测试数仍为 312。
  **状态：已正式上传 PyPI**（`twine upload` 输出 `View at: https://pypi.org/project/openthree/0.1.5/`）。
  发布后验证：PyPI JSON API 的 `releases` 含 `0.1.5`、`latest=0.1.5`；远端两个文件的 sha256
  与本地逐字节一致（whl `dbc26c42…` / sdist `64425332…`）；另建全新 venv 从
  `https://pypi.org/simple/` 实装 `openthree==0.1.5` → `import` 报 `0.1.5`、
  `python -m openthree --inspect` → 33 工具就绪、`run_shell(timeout=2)` 2.4s 返回并报「命令超时」、
  包内 `DEFAULT_MAX_ROUNDS=10` / `LLMConfig.max_tokens=32768`。
- **2026-10-21**（`openthree 0.1.6`）：把「静态前缀 + 自维护段 + 处境尾消息」这层提示词重组发到 PyPI ——
  此前每一步重新组装的 system 让工具 schema 等大块常量每步都重算，跨步的前缀缓存命中被压到
  94% 左右（截断后重发同一条消息时更低）。现在请求按三层组装：静止的 system 常量、
  模型自己会改的自维护段（计划 / 记忆 / 演化史）、每步刷新的处境尾消息；
  `build_runtime_block` 保留为兼容壳。
  「改一下，下一步就生效」的七条链路（计划 / 记忆 / 系统提示词 / 任务 / 名字 / 自造工具 / 运行边界）
  已用 stub 模型实跑 ReAct 循环逐条验证，并由 `tests/test_layered_prompt_evolution.py` 钉住 ——
  防止为了命中率把会变的东西藏起来或晚一步再给模型看。测试数 312 → **324**。
  **状态：已正式上传 PyPI**（`twine upload` 输出 `View at: https://pypi.org/project/openthree/0.1.6/`）。
  发布后验证：PyPI JSON API 的 `releases` 含 `0.1.6`、`latest=0.1.6`；远端两个文件的 sha256
  与本地逐字节一致（whl `43df6733…` / sdist `8fd20e24…`）；另建全新 venv 从
  `https://pypi.org/simple/` 实装 `openthree==0.1.6` → `import` 报 `0.1.6`（`__file__` 指向
  site-packages）、`python -m openthree --inspect` → 33 工具就绪。
  上传过程两处环境坑：① 首次 `twine upload` 在 Windows 控制台因 rich 进度条撞 GBK
  （`UnicodeEncodeError: 'gbk' codec can't encode character '\u2022'`）中断，核对 PyPI JSON API
  确认 `0.1.6` 不存在 —— 文件未上传，改用 `PYTHONUTF8=1` + `--disable-progress-bar` 后成功；
  ② 本机 pip 默认源是阿里云镜像，索引同步滞后会报「找不到 0.1.6」，那是镜像而非发布失败，
  实装验证须显式 `--index-url https://pypi.org/simple/`。
- **2026-10-23**（`openthree 0.1.7`）：把「本轮输入回到 history 末尾」这层修复打进产物 ——
  此前「# 当前任务（三）」是 system 常量的一部分，而 history 之后只追加自维护段与处境段，
  于是模型读到的最后一句人话永远是**上一轮**的 user 消息（表现为 `-i` 连发多条时像在处理上一条），
  且任务正文每条消息都变、把工具 schema 的前缀缓存每轮打断。
  现在任务正文是一条 user 消息，由 `Agent._sync_current_input()` 每步维护在 history 末尾
  （幂等：没变不动，变了原地刷新同一条，已被上下文折叠丢掉则重新追加）；
  `prompt.py` 新增 `CURRENT_INPUT_TEMPLATE`，`STATIC_TEMPLATE` 不再含任务正文。
  计划段另加一句：计划跨轮存活、用户的话不跨轮，两者冲突时以当前任务为准。
  测试数 312 → **331**（新增 `tests/test_current_input_position.py` 守 5 条不变量；
  另修掉 `test_prompt_prefix_cache` 一处秒级竞态 —— 三处各自 `datetime.now()`，已钉住时钟）。
  本地验收：`twine check` 两个 PASSED；sdist 无 `.openthree/` / `config.yaml` / `api_key`；
  仓库根与解包后的 sdist 内各跑一遍 **331 passed**；whl 装到 `_live/wheelcheck` 后用中性 cwd
  探针验收（`__file__` 指向安装目录而非源码、`__version__=0.1.7`、包内含 `CURRENT_INPUT_TEMPLATE`
  与 `_sync_current_input`、内置工具 33 个）。
  **状态：已正式上传 PyPI**（`twine upload` 输出 `View at: https://pypi.org/project/openthree/0.1.7/`）。
  发布后验证：PyPI JSON API 的 `releases` 含 `0.1.7`、`latest=0.1.7`、两个文件 `yanked` 均为 `False`；
  `pip download --no-deps` 从 `https://pypi.org/simple` 拉回的 whl 与本地逐字节一致
  （133136 B / sha256 `4a67f5eb…`），sdist 同理（236974 B / `f8f9d517…`）——
  即线上产物与本地验收过的那份完全相同，未经中间层重新打包。
  本次上传一次通过：`PYTHONUTF8=1` + `--disable-progress-bar` 避开了 `0.1.6` 那次的 GBK 崩溃，
  `~/.pypirc` 凭据直接生效，无需交互。
  注：线上 sdist 内附的本文是**上传前**的快照，其「现状速览 / 本段」仍写着「待上传」——
  这是构建早于上传的必然结果；`0.1.7` 不可覆盖，故不回填，以仓库内本文为准。

### 发布上线后的「撤回 / 重发」记录

- **0.1.0 → 0.1.1**：0.1.0 的两个发行包（whl 的 `METADATA`、sdist 的 `README.md` /
  `docs/wsl-setup.md` / `scripts/wsl-setup.sh`）含本机路径示例，已在 `0.1.1` 全部改为
  通用占位（`<你的项目>`、`/mnt/...`）。0.1.0 **建议 yank**（见第 6 节），
  `pip` 未锁版本时会自动跳过它、装到 0.1.1。
- 注：yank 只是「不推荐」，**已发布文件无法删除**；真正让 `pip install openthree`
  装到干净代码的办法就是发一版新的。

---

## 5. 发布后验证

```bash
# 1) 直接从 PyPI 安装（几十秒后索引刷新）
pip install openthree

# 2) 端到端冒烟
openthree --version
openthree --inspect
```

也可在浏览器打开 <https://pypi.org/project/openthree/> 确认 README 渲染正常
（本项目 README 已无 PyPI 上会失效的仓库相对链接）。

---

## 6. 版本升级流程（后续每版）

1. 改 `pyproject.toml` 的 `version` **和** `openthree/__init__.py` 的 `__version__`（两处同步）。
2. 在仓库里记一条 CHANGELOG（若建立的话）。
3. 重复「第 2 节 本地自检」→「第 4 节 上传」。
4. **绝不覆盖已发布版本**；即使误传了内容，也只能把该版本 *yank* 掉并重发新号。

### 撤回 / Yank

PyPI 上的版本不能删除，只能 *yank*（标记为“不建议使用”，`pip` 在未锁版本时会跳过它）：

- 网页：项目 → *Manage* → *Releases* → 目标版本 → *Options* → *Yank*
- 或 `python -m twine upload` 无法撤回；只能靠网页操作。

> 若把**含密钥**的内容误传，务必尽快 yank，并立刻在 PyPI 上**删除该文件/发布**（极端情况下联系 PyPI 支持）。

---

## 7. 常见坑

| 现象 | 原因 / 处置 |
| --- | --- |
| `400 File already exists` | 版本号已用过。改版本号重新构建上传，不能覆盖。 |
| `403 Invalid or non-existent authentication` | token 写错，或用户名没写成 `__token__`。 |
| `400 The description failed to render` | README 里有 PyPI 渲染不支持的语法；跑 `twine check` 复现。 |
| TestPyPI 装不上依赖 | 加 `--extra-index-url https://pypi.org/simple/`。 |
| 刚发布却 `Could not find a version ... (from versions: none)` | 多半是 pip 走了**国内镜像**（如 `mirrors.aliyun.com`）尚未同步。用 `pip config list` 确认；临时直连官方源验证：`pip install --index-url https://pypi.org/simple/ openthree`。官方索引已收录可查 <https://pypi.org/simple/openthree/>。 |
| sdist 缺 `tests/conftest.py` 之类 | 由 `MANIFEST.in` 控制；本项目已 `recursive-include tests *.py`。 |
| 误把 `.openthree/`（含 API key）打进包 | 本项目 `MANIFEST.in` 已 `prune .openthree`；上传前仍应跑第 2 节第 5 步复核。 |
| README/描述渲染乱码 | `pyproject.toml` 里 `description` 含中文没问题，但确保文件都是 UTF-8。 |

---

## 8. 本地已验证（本仓库实测记录）

以下均在本次准备中实跑通过，可直接作为发布依据：

- `python -m build` → 成功，**无 setuptools 弃用警告**（license 已用 SPDX 表达式 + `setuptools>=77`）
- `python -m twine check dist/*` → **两个 PASSED**
- 全新 venv 装 **wheel** → `import openthree` OK，`openthree --inspect` → **33 工具**就绪
- 全新 venv 装 **sdist**（走 PEP 517 重新构建）→ 成功
- 解包 sdist 后在其内跑 `pytest` → **309 passed**
- sdist 清单 **62 项**：含 `tests/conftest.py`、`self_test.py`、`docs/`、`scripts/`；**不含任何 `.openthree/`，也扫不到 `api_key` / `sk-` 形迹**
- 依赖安装需联网（`PyYAML`/`json_repair`）；断网时会失败，与包本身无关

### 0.1.3 实跑补充（2026-10-15）

- `pyproject.toml` / `openthree/__init__.py` 版本号一致（`0.1.3`）✓
- `python -m build` → 产出 `openthree-0.1.3-py3-none-any.whl` + `.tar.gz` ✓
- `python -m twine check dist/*` → **两个 PASSED** ✓
- sdist 62 项，**无 `.openthree/`、无 `config.yaml`、无 `api_key`/`sk-` 形迹** ✓
- **全新 venv**（`_pubvenv013`）装 **wheel**：`import openthree` → `0.1.3`（`__file__` 指向 site-packages）、`python -m openthree --inspect` → 33 工具就绪 ✓
- 解包 sdist 后在其内跑 `pytest` → **309 passed** ✓
- ⚠️ **已知环境怪癖**：在 Windows 上以 `Scripts\openthree.exe`（console script 启动器）重定向 stdout 时可能零输出（`--version` / `--inspect` 均如此，**rc 仍为 0**）——**0.1.2 的 venv 同样复现**，故非本次引入；用 `python -m openthree` 一切正常。

### 0.1.5 实跑补充（2026-10-20）

- `pyproject.toml` / `openthree/__init__.py` 版本号一致（`0.1.5`）✓
- `python -m build` → `openthree-0.1.5-py3-none-any.whl`（129,003 B）+ `.tar.gz`（209,660 B）✓
- `python -m twine check dist/*` → **两个 PASSED** ✓
- **whl 与 sdist 的 `agent.py` / `llm.py` / `builtins.py` / `__init__.py` 逐字节相同** ✓
- 包内关键值：`DEFAULT_MAX_ROUNDS=10`、`LLMConfig.max_tokens=32768`（`load_config` 回落同值）、
  超时兜底无 `stream.close()`、含「输出管道未能收尾」表述 ✓
- sdist 无越界目录段 / 无 `config.yaml`、`limits.json`、`identity.json`、`.env` /
  本机绝对路径 0 命中 / 真实形态 api key 0 命中（README 里 7 处 `sk-xxx` 是占位符示例）✓
- **仓库根全量 pytest → 312 passed**；**解包 sdist 内全量 pytest → 312 passed**（核 junit 计数）✓
- sdist 内孤儿用例已是收尾版：有 `pidfile` / `_reap`、睡 120s，跑完机器上无残留进程 ✓
- **全新 venv**（`_live/venv015`）从 `https://pypi.org/simple/` 装 `openthree==0.1.5`：
  `import` → `0.1.5`（`__file__` 指向 site-packages）、`python -m openthree --inspect` → 33 工具就绪、
  `run_shell(timeout=2)` → 2.4s 返回并报「命令超时（2s），已强杀进程树」✓
- 发布后 PyPI JSON API：`latest=0.1.5`、两个文件 sha256 与本地逐字节一致 ✓

### 0.1.8 实跑补充（2026-10-27）

本版内容（四项，均可从 git 历史逐条核对）：

- **每个 function 文件同时是命令行程序**：模型造出的 `.py` 可被人和别的 agent 直跑；
  CLI 参数表与工具 schema 同源（都从签名 + docstring 推导）。命名收敛成唯一判据
  `is_registrable`（`__x__` 协议 / `_x` 私有 / `x` 公开），注册器、静态审计、
  子进程验收、命令行入口四处共用。
- **`-u` 升级模式**：让**这个工作区**追平本机已装内核（不是让 openthree 本身变新，
  那是 `pip install -U openthree`）。改动先进待应用区，人确认 `:apply` 才落盘，
  `:undo` 可撤销。`-u --check` 只扫描不改文件，有漂移退出码 1，适合 CI。
- **自省两条通道**：`whoami` 补上内核版本 / 结构 schema / 工作区完整性（与名字同属
  「我是谁」，不新增工具、提示词净增 0 字符）；`--help` 加尾注答「怎么查自己」，
  静态、任何 cwd 下逐字节相同。
- 老工作区（无 `workspace.json`）调 `whoami` 如实说「无版本戳」，**不把缺失的 schema
  报成 0** —— 0 会被读成「结构停在第 0 版」。

验收：

- `pyproject.toml` / `openthree/__init__.py` 版本号一致（`0.1.8`，`tomllib` 与
  `import` 双向核实）✓
- **仓库根全量 pytest → 402 passed / 0 failed / 0 error / 0 skipped**（核 junit 计数，77.6s）✓
- `python -m twine check dist/*` → **两个 PASSED** ✓
- sdist 76 项，**无 `.openthree/`、无 `config.yaml`、无 `api_key` / `identity.json` /
  `limits.json`**（按路径逐条筛，违规 0 项）✓
- **全新 venv**（`_pub018`）装 **wheel**，在仓库之外的中性 cwd 验收：
  `import openthree` → `0.1.8`，`__file__` 指向 site-packages ✓
  `python -m openthree --help` → 尾注「自省」三条正确打印 ✓
  `python -m openthree --version` → `openthree 0.1.8` ✓
  绑一个空工作区后 `whoami()` → `内核：0.1.8（本工作区由 0.1.8 铺出；结构 schema 1/1）`、
  `工作区：17/17 项齐备` ✓
  `python -m openthree -u --check` 在无工作区处 → **退出码 2** 且提示「先跑一次 openthree
  （或 --init）」，未凭空造出工作区 ✓

> 上传后的体积与 sha256 记在文末「上传后核对」小节：它们描述的是**已发布、不可变**的
> 产物，所以不会因为本文自身随后被改动而失效。

### 0.2.0 实跑补充（2026-10-29）

本版内容：**频道层** —— 微信（iLink Bot 长轮询）与钉钉（机器人 Stream 模式）两种渠道，
`openthree -d` 后台常驻、`-i` 与频道并存。频道消息走的就是 `-i` 里那一句
`Runtime.run()`，内核未改。详见 README「频道」一节与提交 `7c0ba7d`。

验收（仓库根实跑）：

- `pyproject.toml` / `openthree/__init__.py` 版本号一致（`0.2.0`）✓
- 全量 pytest → **542 passed / 0 failed**（新增 `tests/test_channels.py` 53 条）✓
- `python -m build` → `openthree-0.2.0-py3-none-any.whl` + `.tar.gz`；先清空 `dist/`
  与 `openthree.egg-info` 再重建，`dist/` 只留本版 ✓
- `python -m twine check dist/*` → **两个 PASSED** ✓
- wheel 内 `openthree/channels/` **12 个模块**齐备（`__init__` / `base` / `config` /
  `bridge` / `manager` / `wechat` / `dingtalk` / `cli` / `_http` / `_ws` / `_qr` /
  `_qrencode`）✓
- sdist **92 项**，按路径逐条筛**违规 0 项**（无 `.openthree/`、无 `config.yaml`、
  无 `api_key` / `identity.json` / `limits.json`）；`tests/` 与 `docs/` 照常包含 ✓
- **全新 venv** 装 **wheel**，在仓库之外的**中性 cwd** 验收：`import openthree` →
  `0.2.0` 且 `__file__` 指向 site-packages；`openthree channel --help` 列出
  `add / list / show / enable / disable / remove / test / path` 八个子命令 ✓
- **上传**：已上传 PyPI，见文末「上传后核对」；`0.1.9` 从未上传，其产物已被本版取代 ✓

### 0.3.0 实跑记录（2026-10-29）

本版内容：**`-profile` 多层 function 来源** —— 命令行可多次点名 profile 目录，
project(0) 与 profile(1..N) 按 distance 裁决，祖先目录的自动加载移除。详见
`docs/profile-functions-proposal.md` 与 README「profile」一节。

- `pyproject.toml` / `openthree/__init__.py` 版本号一致（`0.3.0`）✓
- 全量 pytest → **558 passed / 0 failed** ✓
- `python -m build` → wheel 252,984 B + sdist 462,404 B（先清空 `dist/` 再构建）✓
- `python -m twine check dist/*` → **两个 PASSED** ✓
- sdist 内容核验：与 `git ls-files` 比对，**未跟踪文件 0 项** —— 未跟踪的废案
  `docs/memory-chroma-proposal.md` 由 `MANIFEST.in` 的显式 `exclude` 挡住 ✓
- `twine upload --non-interactive` 一次成功 →
  <https://pypi.org/project/openthree/0.3.0/> ✓
- 双向核验：下表 0.3.0 两行与本地 `dist/` **全串一致**；`/pypi/openthree/json` 的
  `info.version` 从 `0.2.0` 翻到 `0.3.0`（CDN 缓存约需数十秒）✓

### 0.4.0 实跑记录（2026-11-02）

本版内容：**function 文件可附随系统提示词** —— 一个 function 文件除了公开函数，
还可以用 `__system_prompts__`（`str` / `list[str]` / 零参可调用三种形态）附随一段说明；
它在 `reload` 时求值一次，拼进 system 的**最后一段**。**只在写了这个符号时生效**：
不写它，system 与 0.3.0 逐字节相同（没有开关、没有配置项，代码路径根本不进）。
详见 `docs/function-system-prompts-proposal.md` 与 `docs/function-system-prompts-self-review.md`。

- `pyproject.toml` / `openthree/__init__.py` 版本号一致（`0.4.0`）✓
- 全量 pytest → **582 passed / 0 failed**（新增 `tests/test_attached_prompts.py` 13 条、
  `tests/test_prompt_only_file.py` 5 条）✓
- `python -m build` → wheel 262,992 B + sdist 501,009 B（先清空 `dist/` 与 egg-info）✓
- `python -m twine check dist/*` → **两个 PASSED** ✓
- sdist 内容核验：93 个文件，与 `git ls-files` 比对**未跟踪 0 项**；废案
  `docs/memory-chroma-proposal.md` 未混入（由 `MANIFEST.in` 显式 `exclude` 挡住）✓
- sdist 安全核验：**无 `.openthree/`、无 `config.yaml`、无 `api_key` / `identity.json` /
  `limits.json`**（按路径逐条筛，违规 0 项）✓
- `twine upload --non-interactive` 一次成功 →
  <https://pypi.org/project/openthree/0.4.0/> ✓
- 双向核验：下表 0.4.0 两行与本地 `dist/` **全串一致**；`/pypi/openthree/json` 的
  `info.version` 从 `0.3.0` 翻到 `0.4.0`，两个文件 `yanked` 均为 `False` ✓

**线上产物端到端探针**（全新 venv `_live/venv040`，从中性 cwd 跑，`__file__` 指向
site-packages 而非源码）：写一个只含 `__system_prompts__`、没有任何公开函数的 `kb.py` 后，
`Registry.reload()` 收集到 1 条附随提示词，system 增量 274 字符且原文出现在末尾
（此前缀逐字节不变）；`logs/attached-prompts/<sha8>.md` 的文件名等于内容 sha256 的前 8 位、
内容可原样读回；再 reload 不新增文件；删掉该文件后 system **逐字节**退回基线；
该文件**没有**被注册成工具 ✓

**本次实跑踩到的三处环境坑**（供下次发布绕开）：

1. `set PYTHONUTF8=1 && …` 在 cmd 里会把 `&&` 前的空格算进值，Python 直接
   `invalid PYTHONUTF8 environment variable value` —— 必须写成 `set "PYTHONUTF8=1"`。
2. 在仓库根用 `python -c "import openthree"` 检查 venv 是**假的**：`sys.path` 含当前目录，
   会 import 到源码、报出源码的版本与路径。核验安装版必须换到中性 cwd，或直接断言
   `openthree.__file__` 里有 `site-packages`。
3. 从 pypi.org 直装依赖在本机 600s 超时（openai / pydantic / httpx2 等一长串）。
   本版改为**只从 PyPI 取 openthree 本体**（下载件 sha256 与本地逐字节一致，已核），
   依赖走镜像 —— 「线上产物可用」这条结论仍由 openthree 本体本身承担。

> 线上 sdist 内附的本文是**上传前**的快照，其「现状速览」与本段仍写着「待上传」——
> 构建早于上传的必然结果，`0.4.0` 不可覆盖，故不回填，以仓库内本文为准。


### 0.5.0 实跑记录（2026-11-04）

本版内容：**LLM 传输层自实现，摘掉 `openai` SDK** —— 依赖树里的
`openai → pydantic → pydantic-core` 整条移除（`pydantic-core` 是 Rust 扩展，
没有 iOS / a-Shell 可用的轮子，而 iOS 上没有可用的 Rust 编译链），
主依赖只剩 `PyYAML` 与 `json_repair`。

- `openthree/llm.py` 新增 `post_chat()`：用标准库 `http.client` 发一次
  `/chat/completions`。选它而不是 `urllib` 是为了保住**超时分离** ——
  先按 `connect_timeout`（5s）建连，连上后把 socket 超时换成 `timeout`（600s），
  于是「主机连不上」秒失败、「模型想得久」仍能等满。
- 新增 `TransportError(status=…)`：非 2xx 带状态码与正文；`_error_brief()`
  从 `error.message` 取出 provider 的原话（只看状态码无法排查）。
- `_retryable()` 改为**按状态码裁决**：408/409/429/5xx 与 `status=0`
  （DNS/连接/超时，根本没走到 HTTP）重试；其它 4xx 立刻返回 ——
  重试一个鉴权失败只是把同一个错误再发一遍。
- **代理**（`_proxy_for()`）：旧实现底层是 httpx，`trust_env=True`，会读
  `HTTP_PROXY` / `HTTPS_PROXY` / `no_proxy`；`http.client` 完全不读。不补这一步，
  企业网 / 代理环境会从「能连」变成「连不上」而看不出原因。现在 HTTPS 目标走
  CONNECT 隧道、HTTP 目标走绝对 URI，`no_proxy` 照旧生效，且代理下超时分离同样成立。
- 删掉 `_ensure_client()`、`model_dump()` 分支与 `max_retries` 字段。最后那个只为
  钉住 SDK 自身的重试层级而存在；没有 SDK 就没有第二层，留着只是多一条要维护的路径。
- 测试数 582 → **593**：新增真本地 HTTP 服务端端到端往返；401 不重试 / 429 重试；
  400 正文带 "timeout" 字样也不重试；代理解析、`no_proxy`、CONNECT 隧道的白盒断言。
  设计取舍与自评审见 `docs/llm-transport-self-review.md`。

验收（仓库根实跑）：

- `pyproject.toml` / `openthree/__init__.py:__version__` / `import openthree` 三处均为 `0.5.0` ✓
- 全量 pytest → **593 passed / 0 failed**（86.78s）✓
- `python -m build` → `openthree-0.5.0-py3-none-any.whl`（266,134 B）+
  `.tar.gz`（514,019 B）（先清空 `dist/` 与 `openthree.egg-info`）✓
- `python -m twine check dist/*` → **两个 PASSED** ✓
- sdist 94 项：**无** `.openthree/`、`config.yaml`、`api_key`、`identity.json`、
  `limits.json`、`memory.jsonl`；与 `git ls-files` 比对**未跟踪 0 项** ✓
- sdist 的 `PKG-INFO` 里 `Requires-Dist` 只剩 `PyYAML>=6.0`、`json_repair>=0.30`
  与 dev extra 的 `pytest>=7`，**无 `openai` / `pydantic` / `httpx`** ✓
- 干净 venv（只装 `PyYAML` + `json_repair` + openthree）里用真实 `LLM.chat()`
  打到本地 mock 端点：tool_calls / `reasoning_content` 回传 / usage / `Bearer` 头
  全部正确，且 `sys.modules` 中**无** `openai` / `httpx` / `pydantic` ✓

- **上传**：`twine upload --non-interactive --disable-progress-bar` 一次成功 →
  <https://pypi.org/project/openthree/0.5.0/> ✓
- **双向核验**：`/pypi/openthree/0.5.0/json` 的 `info.version` 为 `0.5.0`；两个文件的
  `size` 与 `digests.sha256` 与本地 `dist/` **全串一致**，`yanked` 均为 `False` ✓

**升级提示**：本版不改变对外行为与配置项 —— 只把 LLM 传输从 SDK 换成标准库。
唯一可见差异是失去 httpx 的连接复用，每次 `chat()` 多一次 TCP(+TLS) 握手
（本机 ~10ms，移动网络 ~100–300ms），相对模型生成时间可忽略。

### 0.6.0 实跑记录（2026-11-06）

本版内容：**内置工具 `decide`（可选）** —— 把「拿不准的判定」交给一个独立的决策模型
（JEV），取回一个分布（`choice` 多选一 / `noul` 0–1 连续值 / `score` 各等级期望值）。
内核只搬运、只如实转达：不设阈值、不四舍五入、不解释概率、不转发 `usage`。

- **默认不存在**：`JEV_BASE_URL` / `JEV_API_KEY` / `JEV_MODEL` 三个环境变量齐全且
  base 是 http(s) 绝对地址才注册。判据只有一处 —— `builtins.installed_builtins()`
  = 常驻集 `BUILTIN_FUNCTIONS` + 条件集 `decide.optional_builtins()`，
  `Runtime.__init__` 与 `cli_tool.setup_offline_kernel` 两个注册期调用点都走它。
  未配置时它不在工具清单、不在请求的 `tools` 数组、system 里**零字节**，也没有
  「为什么不在」的诊断工具 —— 没注册就没痕迹。
- **配置只从环境变量读**，不读 `config.yaml`、没有默认端点、没有默认模型：
  默认端点等于替你决定数据发给谁。改环境变量要重启进程（注册期判定一次，
  会话中途增减工具会让 system 前缀每步都变）。
- **传输层复用**：`llm.post_json()` / `llm.post_chat()` 拆出「路径从哪来」这一层参数，
  代理 / TLS / 超时分离 / 错误摘要 / 重试判据（`_retryable` / `_backoff`）仍是**一份**。
  在 `openthree/decide.py` 里复制一遍这些逻辑，401 会被重试、429 会被吞，而两处都自称对。
- **安全边界写进 README**：配好 `JEV_*` 之后 `decide` 会把 `state` 与 `questions`
  发往 `JEV_BASE_URL` 指向的第三方端点 —— 那不在 openthree 的安全边界内。
- **内核种子未动**：`openthree/workspace.py` 一个字节没改，`decide` 进模型视野靠的是
  `Registry.digest()` 从注册表长出，不是往提示词里写句子。
- 测试数 593 → **650**（新增 `tests/test_decide.py` 57 条，全部不打真网：
  假 JEV 端点走 `http.server`，门控/归一/错误分型/零痕迹逐条钉住）。
  设计取舍与自评审见 `docs/decide-tool-proposal.md` 与
  `docs/decide-tool-proposal-self-review.md`。

验收（仓库根实跑）：

- `pyproject.toml` / `openthree/__init__.py:__version__` / `import openthree` 三处均为 `0.6.0` ✓
- 全量 pytest → **650 passed / 0 failed**（67.09s）✓
- `python -m build` → `openthree-0.6.0-py3-none-any.whl` + `.tar.gz`
  （先清空 `dist/` 与 `openthree.egg-info`；体积与 sha256 见文末「上传后核对」表）✓
- `python -m twine check dist/*` → **两个 PASSED** ✓
- sdist 无 `.openthree/`、`config.yaml`、`api_key`、`identity.json`、`limits.json`、
  `memory.jsonl`；与 `git ls-files` 比对未跟踪 0 项（`docs/memory-chroma-proposal.md`
  仍由 `MANIFEST.in` 的显式 `exclude` 挡住，不进包）✓
- 门控探针（`.openthree/tmp/probe_review_pack.py`）：未配置 → 37 工具，
  `digest()` 与 `schemas()` 都无 `decide`；配置三个变量后 → 38 工具，两处都有 ✓

**升级提示**：本版对已装用户**行为不变** —— 不配 `JEV_*` 时工具集与 `0.5.0`
完全一致（零字节、零痕迹）。要用 `decide` 才有新增网络出口，README「安全边界」
已列明它发往哪里。

- **上传**：`twine upload --non-interactive --disable-progress-bar` 一次成功 →
  <https://pypi.org/project/openthree/0.6.0/> ✓
- **双向核验**：`/pypi/openthree/0.6.0/json` 的 `info.version` 为 `0.6.0`；两个文件的
  `size` 与 `digests.sha256` 与本地 `dist/` **全串一致**，`yanked` 均为 `False` ✓
- **安装版验收**：干净 venv（`_live/venv060`）从 `https://pypi.org/simple/` 装 `0.6.0`，
  在仓库之外的**中性 cwd** 跑：`import openthree` → `0.6.0` 且 `__file__` 指向
  site-packages、`python -m openthree --version` → `openthree 0.6.0`、`--inspect` →
  37 工具；同一探针配好三个 `JEV_*` 再跑 → **38 工具且 `decide` 已注册**，
  不配则 37 且没有 `decide` ✓

### 0.6.1 实跑记录（2026-11-06）

本版内容：**运行期回声带墙上时间** —— 终端每一行（含心跳）前加 `[HH:MM:SS]`。
长任务跑几十轮时，相对秒数（`1.2s`）说的是「多久」，墙上时间说的是「哪一刻」，
与 `.openthree/logs/` 里的时间戳能直接对上。

- **一处实现**：`progress.stamp()` / `progress.stamped()` 是唯一定义，
  `Progress._say()` 与 `Runtime.say()` 两个打印出口都走它。
- **只给连续回声加**：banner / `--inspect` / 最终答案正文 / 错误这类一次性输出**不加戳**，
  它们不是「运行中的连续回声」；`cli.py` 里那些 `print(` 一处没动。
- **多行块共用一个戳**：`stamped()` 对整块取一次时钟，空行原样保留 ——
  逐行取时钟会让同一块里差几毫秒，也会把空行变成「只有时间的空行」。
  `Runtime.say` 的 17 处调用点逐个核过，全是单行消息，所以不会把最终答案正文逐行盖戳。
- **`step` 前那个空分隔行不带戳**，否则日志里多一行纯时间戳噪音。
- **结构化产出不变**：`logs/*.jsonl` 的时间戳一直由记录器自己写，终端戳只属于人眼。
- 测试数 650 → **655**（`tests/test_progress.py` +4、`tests/test_cli_progress.py` +1）：
  逐行带戳 / 心跳带戳 / 空分隔行不带戳 / 多行共用一戳且保留空行 /
  `rt.run()` 的每一行非空输出都带戳。

验收（仓库根实跑）：

- `pyproject.toml` / `openthree/__init__.py:__version__` / `import openthree` 三处均为 `0.6.1` ✓
- 全量 pytest → **655 passed / 0 failed**（70.14s）✓
- `python -m build` → `openthree-0.6.1-py3-none-any.whl` + `.tar.gz`
  （先清空 `dist/` 与 `openthree.egg-info`；体积与 sha256 见文末「上传后核对」表）✓
- `python -m twine check dist/*` → **两个 PASSED** ✓
- sdist **98 项**，越界路径 0 项（无 `.openthree/`、`config.yaml`、`api_key`、
  `identity.json`、`limits.json`、`memory.jsonl`）；与 `git ls-files` 比对未跟踪 0 项 ✓
- 没有下游按行首特征解析终端输出：`startswith("[step` 全仓 0 命中；
  `git diff -w --stat` 与 `git diff --stat` 逐行相同（没被 CRLF 搅出假 diff）✓

**升级提示**：本版只改终端输出的观感，**无行为与配置变更** —— 程序读的是
`.openthree/logs/*.jsonl`，那里一个字段没动。若有脚本按行首匹配终端输出，
需要允许可选的 `[HH:MM:SS] ` 前缀。

> 本文进 sdist 的那份是**构建时快照**：上传后的核对结果（按版本记的体积、sha256、
> 安装版验收）写在下一节，它不进包 —— 构建早于上传是必然的。

- **上传**：`twine upload --non-interactive --disable-progress-bar` 一次成功 →
  <https://pypi.org/project/openthree/0.6.1/> ✓（凭据来自 `~/.pypirc`，无交互）
- **双向核验**：`/pypi/openthree/0.6.1/json` 的 `info.version` 为 `0.6.1`；两个文件的
  `size` 与 `digests.sha256` 与本地 `dist/` **全串一致**，`yanked` 均为 `False` ✓
- **安装版验收**：干净 venv（`_live/venv061`）从 `https://pypi.org/simple/` 装 `0.6.1`，
  在仓库之外的**中性 cwd**（`D:\projects`）跑：`import openthree` → `0.6.1` 且
  `__file__` 指向 site-packages、`python -m openthree --version` → `openthree 0.6.1`、
  `--inspect` → 38 工具；`stamp()` → `[HH:MM:SS]`、`stamped("a\n\nb")` 两行共用一戳
  且空行原样保留 ✓
- **索引延迟一例**：上传后立刻 `pip install openthree==0.6.1` 报
  `No matching distribution found`（`from versions: … 0.6.0`），显式
  `--index-url https://pypi.org/simple/` 也一样 —— 是 PyPI 索引 / CDN 还没刷新，
  不是走镜像；等 JSON API 就绪后重装一次通过。附一条命令坑：`pip … | python -c …`
  的退出码取管道末条，pip 的失败会被后面的 `&&` 吞掉，验收安装必须让 pip 自己说话。


### 0.7.0 实跑记录（2026-11-09）

本版内容：**A2A 频道**（服务端 + registry 注册 + 执行结果回调）与**卡片 description 取智能体格言**。

- 频道层只用标准库（`_http.py` / `_ws.py` / `_qr.py` 等），依赖树与 0.6.1 一致。
- AgentCard 的 `name` 与 `description` 共用 `A2aChannel._identity_field`，每次 GET 现读
  `identity.json`：`name` 取名字，`description` 取格言 `motto`；没写格言时回落
  `DEFAULT_CARD_DESCRIPTION`，卡片上不出现空 description。
- 测试数 655 → **755**（新增 `tests/test_a2a_channel.py` 与一条格言用例）。

验收（仓库根实跑）：

- `pyproject.toml` / `openthree/__init__.py:__version__` / `import openthree` 三处均为 `0.7.0` ✓
- 全量 pytest → **755 passed / 0 failed**（120.46s）✓
- `python -m build` → `openthree-0.7.0-py3-none-any.whl`（316,340 B） +
  `openthree-0.7.0.tar.gz`（682,887 B）（先清空 `dist/` 与 `openthree.egg-info`）✓
- `python -m twine check dist/*` → **两个 PASSED** ✓
- sdist **109 项**，越界路径 0 项（无 `.openthree/`、`config.yaml`、`api_key`、
  `identity.json`、`limits.json`、`memory.jsonl`）；102 个文件与 `git ls-files` 比对
  未跟踪 0 项 ✓

**升级提示**：A2A 是**新增频道，默认不启用**（要显式配 `channels.a2a`），既有默认行为无变化。

- **上传**：`twine upload --non-interactive --disable-progress-bar` 一次成功 →
  <https://pypi.org/project/openthree/0.7.0/> ✓（凭据来自 `~/.pypirc`，无交互）
- **双向核验**：`/pypi/openthree/0.7.0/json` 的 `info.version` 为 `0.7.0`；两个文件的
  `size` 与 `digests.sha256` 与本地 `dist/` **全串一致**，`yanked` 均为 `False`；
  索引侧 `latest` = `0.7.0` ✓
- **安装版验收**：干净 venv（`_live/venv070`）从 `https://pypi.org/simple/` 装 `0.7.0`，
  在仓库之外的**中性 cwd**（`D:\projects`）跑：`import openthree` → `0.7.0` 且
  `__file__` 指向 site-packages、`python -m openthree --version` → `openthree 0.7.0`、
  `--inspect` → 38 工具；`build_card` 无格言 → `DEFAULT_CARD_DESCRIPTION`、带格言 → 格言，
  `A2aChannel` 现读出 `identity.json` 里的 `motto` 并进 `card()["description"]` ✓

### 0.8.0 实跑记录（2026-11-11）

本版内容：**A2A 收图** —— 对端可随消息把图片送进来，图片落到 `.openthree/assets/`，
进入 history 的只是引用占位。

- **协议层**：`Part` 支持 `FilePart` 的 `bytes` 与 `uri` 两种形态。`bytes` 收下写 assets；
  `uri` **一律不下载** —— 下载等于把一个无鉴权的公开入口变成出网口。
- **频道层四道闸**：`allow_images`（默认开）/ `max_image_bytes` /
  `MAX_IMAGES_PER_MESSAGE = 8`（模块常量，不可配置）/ `ASSETS_BUDGET_BYTES`（512 MiB）。
  理由同一件事：A2A 是无鉴权的公开入口，而 `assets/` 只增不减（全仓库没有
  `reset_assets()` 调用点）。
- **历史层**：进 history 的只是 `[图片 N: mime]` 占位，base64 与本机路径都不进，
  `tasks/get` 同样。
- 测试数 755 → **780**（`tests/test_a2a_channel.py` 新增 25 条收图用例）。

验收（仓库根实跑）：

- `pyproject.toml` / `openthree/__init__.py:__version__` / `import openthree` 三处均为 `0.8.0` ✓
- 全量 pytest → **780 passed / 0 failed**（109.96s）✓
- `python -m build` → `openthree-0.8.0-py3-none-any.whl`（327,888 B） +
  `openthree-0.8.0.tar.gz`（719,911 B）（先清空 `dist/` 与 `openthree.egg-info`）✓
- `python -m twine check dist/*` → **两个 PASSED** ✓
- sdist **104 项**，越界路径 0 项（无 `.openthree/`、`config.yaml`、`api_key`、
  `identity.json`、`limits.json`、`memory.jsonl`），真实形态 api key 0 命中；
  与 `git ls-files` 比对未跟踪 0 项 ✓

**升级提示**：收图是 A2A 频道内的新增能力，`allow_images` 默认开；但 A2A 频道本身
仍需显式配置才启用，其它频道与内核行为无变化。

- **上传**：`twine upload --non-interactive --disable-progress-bar` 一次成功 →
  <https://pypi.org/project/openthree/0.8.0/> ✓（凭据来自 `~/.pypirc`，无交互）
- **双向核验**：`/pypi/openthree/0.8.0/json` 的 `info.version` 为 `0.8.0`；两个文件的
  `size` 与 `digests.sha256` 与本地 `dist/` **全串一致**，`yanked` 均为 `False`；
  索引侧 `latest` = `0.8.0` ✓
- **安装版验收**：干净 venv（`_live/venv080`）从 `https://pypi.org/simple/` 装 `0.8.0`，
  在仓库之外的**中性 cwd**（`D:\projects`）跑：`import openthree` → `0.8.0` 且
  `__file__` 指向 site-packages、`python -m openthree --version` → `openthree 0.8.0`、
  `--inspect` → 38 工具；`ASSETS_BUDGET_BYTES` = 536,870,912（512 MiB）、
  `MAX_IMAGES_PER_MESSAGE` = 8、`IMAGE_EXTS` 含 `.bmp`、
  `sniff_mime(b"BM…")` → `image/bmp`、`sniff_mime(PNG 头)` → `image/png` ✓

### 0.9.0 实跑记录（2026-11-12）

本版内容：**A2A 出站文件** —— 智能体可以把本地文件随答复发回给调用端，对方在
`artifacts[].parts[]` 里收到真正的 `file` part（inline base64）。详见
`docs/a2a-outbound-files-plan.md` 与 `docs/a2a-outbound-files-plan-self-review.md`。

- `attach_file` **随包发布**（`openthree/attach.py`），注册期按 A2A 门控：`-A2A`
  必然注册；`-i` / `-d` 读 `channels.yaml`；单次任务 / `-u` / `--no-channels` 不注册。
  非 A2A 进程里它**不存在**（不是存在但失败）—— 用户 `pip install -U` 之后什么都不用装。
- 回程：`InboundMessage.attachments` + 桥用 `KERNEL.state` 的 `attach-turn` 槽发布
  当前回合；artifact 的 parts 是 `[text, file…]`（**文本永远第一**，老面板不会空白），
  `status.message` 只放文本，`history` 只存 `[附件：name mime]` 占位。
- 安全（A2A 端点**没有鉴权**，所以默认根是工作区、默认只监听 `127.0.0.1`）：
  根白名单（`resolve` 后判，软链逃逸拦得住）/ **反向白名单**（`.openthree/` 下除
  `assets/` 外全拒 —— 升级暂存的 `config.yaml` 副本也拦得住）/ 单文件 20 MiB、
  每条 4 个、合计 24 MiB、任务表文件字节 256 MiB 预算 / 名字与 mime 由本机定。
- 卡片跟随配置声明 `application/octet-stream`（`outbound_roots: []` 时退回
  `text/plain` —— 卡片不撒谎）；`PUSH_TIMEOUT` 5 → **60 秒**，并加 150 秒总预算
  （60 × 4 次重试会堵死单线程 FIFO）。

验收（仓库根实跑）：

- `pyproject.toml` / `openthree/__init__.py` 版本号一致（`0.9.0`）✓
- 全量 pytest → **808 passed / 1 skipped**（111s）✓
- 端到端（真 `A2aChannel` + 真 HTTP，不 fake 任何一层）：20 MiB 文件 →
  `['text', 'file']`，base64 27,962,028 字符、解码一致；`tasks/get` 响应体
  26.7 MB、0.36s ✓
- 降级不撒谎：21 MiB / 根外路径 / `.openthree/config.yaml` 各自只拒那一个文件，
  原因写进正文，整条仍是 `completed` ✓
- `python -m build` → wheel + sdist（先清空 `dist/` 与 `openthree.egg-info`）✓
- `python -m twine check dist/*` → **两个 PASSED** ✓
- sdist 内容核验：与 `git ls-files` 比对，**未跟踪文件 0 项**（顺带补齐了此前在磁盘上
  但未提交的 `docs/profile-composition-guide*`，否则它们只会进包不会进 git）✓
- 安全核验：sdist 无 `.openthree/`、无 `config.yaml` ✓
- `twine upload --non-interactive --disable-progress-bar` 一次成功 ✓

> 两轮 `ocr review`（第一轮 10 条、第二轮 3 条）全部成立、全部修复。其中三条是
> 安全/数据级的：`.openthree/channels.yaml` 与 `channels/` 的渠道凭证外带、
> `workspace_root()` 未 resolve 导致黑名单被静默跳过、升级暂存副本 `config.yaml`
> 绕过枚举黑名单；另有一条「空答案 + 附件全被拒仍记 completed」与一条
> 「`ValueError` 逃逸让 task 永远 `working`」。

### 0.10.0 实跑记录（2026-11-18）

本版内容：**A2A 真实停止** —— `tasks/cancel` 从「不再等」变成「真的停手」。详见
`docs/a2a-real-cancel-plan.md` 与 `docs/a2a-real-cancel-plan-self-review.md`。

判据不是「状态变 canceled」，而是**此后不再有新的 LLM 请求、不再有新的工具调用**
（可数 `logs/<session>.json` 里的 `llm` / `tool` 事件验证）。按这条判据新增 13 条测试。

- 新增 `openthree/cancel.py`：`CancelToken`（幂等 / 线程安全 / 不可重置）+ `Cancelled`
  异常 + 线程本地 `current()`（令牌走线程本地，所以 `LLM.chat` / `post_json` /
  所有工具签名与 schema **一个字节没动** —— 既有的 `_StubLLM` 与自造 function 零改动）
  + 带 owner 的 socket 注册表 + killer 契约。
- 六个检查点：步首 / 每个 tool call 之前 / `llm.chat` 返回后 / `_execute` 入口 /
  `Runtime.run` 轮循环头 / `run_auto` 轮循环头。后两处是「取消了、又开一轮、继续烧」
  的唯一入口（撞到步数上限时 `step_limit_hit` 会触发自动续轮）。
- 拆资源：等模型返回到达秒级 —— `post_json` 把 `conn.sock` 注册进表，取消时
  `shutdown(SHUT_RDWR)`，`read()` 立刻抛；退避 `sleep` 可打断；已请求时连 connect 都不做。
- 拆资源（命令）：`run_shell` 挂 killer —— `communicate(timeout=limit)` **原样不动**，
  另一线程 `proc.kill()` 把它唤醒（实测 1.000s 返回、`kill()` 自身 0.0000s、已吐出的
  输出完整），随后后台 `taskkill /F /T` 清进程树。覆盖 `pytest` / `ocr review` /
  `python -m build` / `git` / `pip` 这些长活。
- 硬退出：`cancel_hard_grace`（默认 **30s**）—— 纯 Python 死循环 / C 扩展长调用
  **不可杀**，到点 `os._exit(137)` 交外部守护重启。它按人类拍板默认开；代价与前提
  写在 README「A2A 频道」一节（端点无鉴权 ⇒ 这是一个可达的开关）。
- 终态：新增 `canceled`（不等同于 `interrupted` —— 「调用方要求停」与「人在终端
  按了 Ctrl-C」在报告里要分得开）。`recorder.py` 白名单与 `runtime.py` 两处
  `status in (...)` 同步。
- 频道配置两项：`cancel_grace` 2s（等多久再写终态）/ `cancel_hard_grace` 30s；
  不新增 CLI flag —— 所有 A2A 旋钮都长在 `channels.yaml` 那条缝上。
- 三条诚实残留（写进 README 与本方案 §10）：同一 task 连发两条 follow up 时只掐
  最新那条；取消路径的 `communicate` 仍可能等满 `limit`（孙进程脱离进程组还攥着管道）；
  纯 Python 死循环只能靠硬退出，且**已产生的副作用不回滚**、取消时不交付附件。

验收（仓库根实跑）：

- `pyproject.toml` / `openthree/__init__.py` 版本号一致（`0.10.0`）✓
- 全量 pytest → **822 passed / 0 failed**（134.06s）✓
- 三轮 `ocr review`（10 / 13 / 5 条 = 28 条）：逐条对源码核实后 **22 修 / 3 记 /
  1 不采纳 / 1 删死字段**。其中四条 P0 由本轮实现自曝并被测试钉住：硬退出永不开火
  （watch 等的是自己刚 `set()` 的那个事件）、`None is not token` 恒假导致误杀进程
  （全量 pytest 一次 `exit=137` 抓到）、`conn.sock` 可能为 `None` 把取消记成网络故障
  并重试、以及修 P0 时新引入的 `sock` 未初始化回归 ✓
- `python -m build` → wheel + sdist（先清空 `dist/` 与 `openthree.egg-info`）✓
- `python -m twine check dist/*` → **两个 PASSED** ✓
- sdist 内容核验：与 `git ls-files` 比对，**未跟踪文件 0 项** ✓
- 安全核验：sdist 无 `.openthree/`、无 `config.yaml`、无 `api_key` 形迹 ✓
- `twine upload --non-interactive --disable-progress-bar` 一次成功 →
  <https://pypi.org/project/openthree/0.10.0/> ✓
- **双向核验**：`/pypi/openthree/0.10.0/json` 的 `info.version` 为 `0.10.0`；两个文件的
  `size` 与 `digests.sha256` 与本地 `dist/` **全串一致**，`yanked` 均为 `False`；
  索引侧 `latest` = `0.10.0` ✓
- **安装版验收**：干净 venv（`_live/venv0100`）从 `https://pypi.org/simple/` 装 `0.10.0`，
  在仓库之外的**中性 cwd**（`D:\projects`）跑：`import openthree` → `0.10.0` 且
  `__file__` 指向 site-packages、`python -m openthree --version` → `openthree 0.10.0`、
  `--inspect` → 38 工具；包内 `openthree/cancel.py` 可 import（`CancelToken`）、
  `channels/config.py` 含 `cancel_grace` 与 `cancel_hard_grace` 两个字段 ✓

> 本机跑法的一个环境坑（与产物无关，但两处都会撞到）：本进程以 SYSTEM 身份运行，
> `~` 展开成 `C:\Windows\system32\config\systemprofile`，而所有凭据都在真实用户目录里。
>
> - **twine**：报 `NonInteractive: Credential not found for API token`，凭据其实在
>   `C:\Users\<user>\.pypirc`。
> - **git push**（远端是 `git@github.com:…`）：报 `Host key verification failed`，
>   密钥与 `known_hosts` 其实在 `C:\Users\<user>\.ssh`。
>
> 两者补同一句就都好：`set "HOME=C:\Users\<user>" && set "USERPROFILE=C:\Users\<user>"`。
> 不必往 systemprofile 里复制 `.pypirc` 或 `.ssh` —— 那会多出第二份要维护的凭据。

> 升级提示：本版**默认开启**硬退出（30s）。常驻部署用它就必须配外部守护重启；
> 不想让远程取消能停掉进程，就把 `cancel_hard_grace` 设为 0（`false` / `no` / `off`
> 同样落「关」，坏值与布尔否定一律落关，绝不退回默认的「开」）。

### 上传后核对（按版本）

sha256 与体积取自 PyPI JSON API（`https://pypi.org/pypi/openthree/<ver>/json` 的
`urls[].digests.sha256`），与本地 `dist/` 逐串比对。它们描述的是**已发布、不可变**的
产物，所以本文随后被改动也不会让这些数字失效。

| 版本 | 产物 | 字节 | sha256 |
| --- | --- | --- | --- |
| 0.1.8 | `openthree-0.1.8-py3-none-any.whl` | 166,856 | `bb6662c6d752e5f559ac536c214be17ba637592421a73b9ad436f97ea0aadfbd` |
| 0.1.8 | `openthree-0.1.8.tar.gz` | 312,618 | `a8d9e169484d0f4967b5ba047b236be11bd5fe4d9400eccb58fc00ae861f3823` |
| 0.2.0 | `openthree-0.2.0-py3-none-any.whl` | 247,643 | `17e1b65f2dbfdbb9ea59fa358334e3482805a349e72c68a319c3066f7b8e077a` |
| 0.2.0 | `openthree-0.2.0.tar.gz` | 416,365 | `722aaa783ab159252e62d806fe4a79cd197941226f89c27f185d44eb607b29d8` |
| 0.3.0 | `openthree-0.3.0-py3-none-any.whl` | 252,984 | `2687e36edc765364df1188c8b3447b9f0088383243b8eb0185dc1705e4072510` |
| 0.3.0 | `openthree-0.3.0.tar.gz` | 462,404 | `f5f108538c73dcec44ab99467126c06c03566e7b50bd89047e16e201ce4e504c` |
| 0.4.0 | `openthree-0.4.0-py3-none-any.whl` | 262,992 | `eeb0d778d337e561c3e48d3ce6a956f18007bc4904c9c987a0242c35b19d67cb` |
| 0.4.0 | `openthree-0.4.0.tar.gz` | 501,009 | `73509dbec6bdbc67200ab2ff15f9327d12ffc63c13d0bcb7a6da469fd7d53401` |
| 0.5.0 | `openthree-0.5.0-py3-none-any.whl` | 266,134 | `bd8a99e94306ec9febee70f3e4b64f39a11c42e65181995c1f28c75bc0ed639f` |
| 0.5.0 | `openthree-0.5.0.tar.gz` | 514,019 | `0988c46573410d1cd6c1884bc9dfbdeac57413f33059043dcd564b3849c27db3` |
| 0.6.0 | `openthree-0.6.0-py3-none-any.whl` | 276,790 | `7cf8c045a6c235a3993572777cafd3159305a97c4fb5b7c4d03ba8310ab73df4` |
| 0.6.0 | `openthree-0.6.0.tar.gz` | 565,114 | `cb4a1b6c6f66943097bb0ae77e729ed925605ee14ebe348f1434bcbb1097df24` |
| 0.6.1 | `openthree-0.6.1-py3-none-any.whl` | 277,771 | `34af8afff05bdf2a980724adac19ad3c733c175cd90f62e0b07c18ba8a67a2ba` |
| 0.6.1 | `openthree-0.6.1.tar.gz` | 568,416 | `662b48a6d11d04d104df2709a03c053463928c0cee4e8da31fe996dcdf662a15` |
| 0.7.0 | `openthree-0.7.0-py3-none-any.whl` | 316,340 | `e792614ebed6b884088cb39f9dbffd1d5490fa668d7c19f15ea5bc593a0d1c6a` |
| 0.7.0 | `openthree-0.7.0.tar.gz` | 682,887 | `86adb92ba3ec0b72d58a2b4825a58c85062c52e59538ba24feab2e37668a7074` |
| 0.8.0 | `openthree-0.8.0-py3-none-any.whl` | 327,888 | `479df4a847a902286cbc93b51021463e034be129f421d06bdefba164606120d3` |
| 0.8.0 | `openthree-0.8.0.tar.gz` | 719,911 | `2cd55e07f72aa7e0f26bdc233646b77268d58b0d411f7ef03f3369261e66377a` |
| 0.9.0 | `openthree-0.9.0-py3-none-any.whl` | 340,968 | `4375690b539157fbc454f71732229633b04041f02b98f53e6c9c757629494ae0` |
| 0.9.0 | `openthree-0.9.0.tar.gz` | 782,193 | `31ad90bd9df1e8d82699db3debf2cea6f8c747098d01d6b8d40af32e805244f0` |
| 0.10.0 | `openthree-0.10.0-py3-none-any.whl` | 357,500 | `16f720f92e6f56e1e74b27e71be34e0b3ec27696571cbf8604ef1cae4ad51163` |
| 0.10.0 | `openthree-0.10.0.tar.gz` | 832,595 | `1dba0aef58c58c9422eda4e52edcb49b3dcaeeab15ade98ae1061edd8d22b9cf` |
| 0.11.0 | `openthree-0.11.0-py3-none-any.whl` | 378,037 | `ea1e23dd12d58d6f57ae645030bf34beb655226e1668e38087fbc5e50217a39e` |
| 0.11.0 | `openthree-0.11.0.tar.gz` | 865,153 | `1aeac945161984005a87c87c6fb1ddd4b778ed50eaaee6a105352a40cb2a3b23` |
| 0.11.1 | `openthree-0.11.1-py3-none-any.whl` | 379,901 | `ad3aa6331cd31e731fb1f00fb7b45b51cb15e93d7f5bebc7ae2df84bccc40735` |
| 0.11.1 | `openthree-0.11.1.tar.gz` | 870,586 | `a08eb09576a367c162fdc6742be82268093d0a0feddbcd5a341f2e3e2a2cfd4e` |
| 0.11.2 | `openthree-0.11.2-py3-none-any.whl` | 379,507 | `3f6d6c19d2b26fd14817db30676ff1f5580918ed3c2a0cd6fec649c44a124915` |
| 0.11.2 | `openthree-0.11.2.tar.gz` | 872,038 | `b50d5b1665b34f1b2ce55ef99e8a1e2b0a2f375d5ce070862499e5dd7fb8dc43` |
| 0.12.0 | `openthree-0.12.0-py3-none-any.whl` | 400,151 | `27ced927e1b5633c392516ba5c950ee574b76a2efc912f3daccd7e2e0746f0f3` |
| 0.12.0 | `openthree-0.12.0.tar.gz` | 902,718 | `d4694d41c16979ab58174a8f9e3dc1acbba2312bef0c17239668a2b24b8282b8` |
| 0.13.0 | `openthree-0.13.0-py3-none-any.whl` | 407,784 | `2b1f7cbee065f6af193cf1f1347b31b4cf1302df7fe0ff2d6deb421be0aa847e` |
| 0.13.0 | `openthree-0.13.0.tar.gz` | 919,196 | `9688bfc7d3794f7080da3ecd521eb406b0467b5fe198a2a1b474dc1547d9a551` |
| 0.13.1 | `openthree-0.13.1-py3-none-any.whl` | 410,550 | `3dfbb30137c35be29bda6acd79ba1b7fb95b623b881d6b786e39de47c264c40e` |
| 0.13.1 | `openthree-0.13.1.tar.gz` | 926,771 | `241bb9c24bef4c36f72255db9e12cb5258cb940d78b1fbb39ac5b768f4937c52` |
| 0.13.2 | `openthree-0.13.2-py3-none-any.whl` | 410,885 | `6dd21ac05500854be7e8967d09b98a20c5dae67e430625ecf0f5cd0f15ead7eb` |
| 0.13.2 | `openthree-0.13.2.tar.gz` | 929,250 | `03f5f288de79ba5a599bf87c4b06d480d10f93993bec36b78d76d753852650fa` |

### 0.11.0 实跑记录（2026-11-19）

本版内容：**频道状态可观测** —— 钉钉收到就回一句、处理全程用表情显形；A2A 的
`working` 里带「第 N 步 · 在调什么 · 已运行多久」。

验收（仓库根实跑）：

- 全量 pytest → **851 passed / 0 failed**（141.47s）✓
- 三轮 `ocr review`（4 / 3 / 2 条 = 9 条）：逐条对源码核实后 **9 条全部采纳并修好**，
  各带测试。其中两条是**自曝的谎报**：钉钉的 `idle` 会把「调用 run_shell」写回上一个
  阶段；A2A 把一个 `status: error` 的跑挂任务记成 `completed`。
- `python -m build` → wheel 378,037 B / sdist 865,153 B（先清空 `dist/` 与 `openthree.egg-info`）✓
- `twine check` → **两个 PASSED** ✓
- sdist 内容核验：121 条 tar 条目去掉目录与 setuptools 产物后，与 `git ls-files`（110）
  对得上；**无 `.openthree/`、无 `config.yaml`** ✓
- 密钥核验：按形态扫 `sk-` / `AKIA` / `ghp_` 长串，只命中 `tests/test_decide.py` 里两处
  测试假 key（`sk-test-…` / `sk-evil-…`），**无真凭据** ✓
- `twine upload --non-interactive --disable-progress-bar` 一次成功 →
  <https://pypi.org/project/openthree/0.11.0/> ✓
- **双向核验**：`/pypi/openthree/0.11.0/json` 两个文件的 `size` 与 `digests.sha256`
  与本地 `dist/` **全串一致**，`yanked` 均为 `False`；索引侧 `latest` = `0.11.0` ✓

> 环境坑的第三次撞墙（同一个根因）：`ocr` **也不在 SYSTEM 的 PATH 里**
> （`C:\Users\95875\AppData\Roaming\npm`），补了 PATH 之后它又读不到
> `~/.opencodereview/config.json`。与 `twine` / `git` 一模一样，一条前缀解决三个：
> `set "HOME=C:\Users\95875" && set "USERPROFILE=C:\Users\95875" && set "PATH=C:\Users\95875\AppData\Roaming\npm;%PATH%" && <命令>`。
> **不要**往 systemprofile 里复制密钥或 `.pypirc` —— 那会凭空多出一份要维护的凭据。

### 0.11.1 实跑记录（2026-11-20）

本版内容：**钉钉换表情不再把消息上的表情清空** —— 频道状态从一枚表情换到另一枚时，
顺序由「摘旧 → 挂新」改成「挂新 → 挂上了才摘旧」。

- **根因是一条顺序**：旧顺序里摘成功、挂失败时，消息上一枚表情都不剩；而 `sent` 照记，
  同一事件的刷新被 20 秒节流吃光，终态那次再被墓碑挡掉 —— 于是「表情凭空消失」且日志无声。
- **失败补挂一次就够**：挂失败置 `lost`，下一次刷新无视节流重试一次（`RETRY_LIMIT = 1`），
  用完回到 `STATUS_MIN_INTERVAL` 的正常节奏 —— 缺着会补，坏令牌也不会把唯一的后台线程
  （取令牌 10s + 表情 8s）堵死。
- **终态帧必须说话**：终态之后墓碑挡掉所有过程态、`_seen` 记录立刻 pop，此刻不说就再没人说。
  现在「没挂上 / 一枚都没有 / 旧表情没摘掉」都写进 `WARNING` 并带 `msgId`。
- **警告不再只喊一次**：`_emotion_warned` 由 bool 改成 `{msgId: 时间}`，同一条消息 300 秒一次，
  换一条消息立刻再喊，表按 200 条淘汰最旧；「挂不上」与「摘不下」分开说。
- **关掉的功能不该报丢**：`notify()` 不看 `status_reactions`，桥对每条消息都报终态 ——
  新增 `DingTalkChannel.can_react()`（开关 + `robot_code` + `msgId` + `conversationId`）作闸门，
  否则关掉表情时每收一条消息就喊一次「没挂上」。
- **裁剪排在摘除之后**：`faces` 的 `FACE_MEMORY = 3` 裁剪若早于摘除循环，本轮本可摘掉的
  旧表情会被提前出账，从此没人碰、终态 `stale` 也数不到 → 永久残留且无声。
- 测试 851 → **859**：7 条新增（含一个记「服务端此刻这条消息上挂着哪些表情」的假接口 ——
  判「现场还剩几枚」只能看它，请求序列看不出来）+ 1 条改为锁新顺序。

验收（仓库根实跑）：

- `pyproject.toml` / `openthree/__init__.py:__version__` / `import openthree` 三处均为 `0.11.1` ✓
- 全量 pytest → **859 passed / 0 failed**（138.17s）✓
- `python -m build` → wheel 379,901 B / sdist 870,586 B（先清空 `dist/` 与 `openthree.egg-info`）✓
- `python -m twine check dist/*` → **两个 PASSED** ✓
- sdist **115 项**，越界路径 0（无 `.openthree/`、`config.yaml`、`identity.json`、
  `limits.json`、`memory.jsonl`）；与 `git ls-files`（110）比对未跟踪 0 项 ✓
- 密钥形态粗扫（`sk-` / `AKIA` / `ghp_` 长串）→ **NONE** ✓
- `twine upload --non-interactive --disable-progress-bar` 一次成功 →
  <https://pypi.org/project/openthree/0.11.1/> ✓
- **双向核验**：`/pypi/openthree/0.11.1/json` 两个文件的 `size` 与 `digests.sha256`
  与本地 `dist/` **全串一致**，`yanked` 均为 `False` ✓
- **索引侧晚一步**：上传完成后第一次查 `/pypi/openthree/json`，`info.version` 仍是 `0.11.0`；
  轮询到第 2 次（约 20 秒后）变 `0.11.1`。版本文件页先就绪、`latest` 字段后追 ——
  CDN 缓存延迟，不是发布失败（0.6.1 记过同一现象的另一面：包还没出现在索引里）。

**升级提示**：本版只改钉钉状态表情的挂/摘顺序与失败处理，**无配置项变更、无 CLI 变更**。
观感上的差别是：从前「表情凭空消失」的那些时刻，现在最坏只会**多留一枚旧状态**，
下一次刷新即纠正。`status_reactions: false` 下的行为不变（依旧不碰表情、不报警）。

### 0.11.2 实跑记录（2026-11-20）

本版内容：**钉钉的文字回执整条路径删掉，状态只在用户那条消息的表情上显形**。
不是配置项关闭，是代码里不再有这条路径 —— 装上的包 `DEFAULT_ACK_TEXT` /
`_Status._ack` / `ack_text` 三者都不存在。排队位次没丢：`⏳排队中·前面还有 N 条`
本来就走表情 detail。

- 删：`DEFAULT_ACK_TEXT`、`self.ack_text`、`_Status._ack()`、`info["acked"]`、
  `channels/config.py` 的 `ack_text` 字段（向导与 `channel add` 不再问这个键）。
- 留：`send_text`（发**最终答复**）与 `ack_payload`（钉钉 Stream 协议「3 秒内必须回」
  的协议层 ack，与聊天回执无关）。
- 旧配置里的 `ack_text:` 不报错、也不静默：`unknown_options()` 会列出它、
  `is_ready()` 仍为 `True`，`channel show` 打一行「未知选项（会原样保留，但渠道不读它）」。
  没有造兼容层。
- 测试相应收紧（删除要留反面证据）：`received` 那条先等表情发出、再空转 50ms，
  然后断言 `calls["text"] == []`；`running→done` 从 `1` 改成 `[]`；`survives_api_failure`
  的「线程已停下」信号改看 `_emotion_warned`（文本调用已不存在）。

验收（仓库根实跑）：

- `pyproject.toml` / `openthree/__init__.py:__version__` / `import openthree` 三处均为 `0.11.2` ✓
- 全量 pytest → **859 passed / 0 failed**（143.86s）✓
- `python -m build` → wheel 379,507 B / sdist 872,038 B（先清空 `dist/` 与
  `openthree.egg-info`；sdist 比 0.11.1 反而大 1,452 B —— 代码是删的，长出来的是
  本文档里 0.11.1 那段记录）✓
- `python -m twine check dist/*` → **两个 PASSED** ✓
- sdist **115 项**，越界路径 0（无 `.openthree/`、`config.yaml`、`identity.json`、
  `limits.json`、`memory.jsonl`）；与 `git ls-files`（110）比对未跟踪 0 项 ✓
- 密钥形态粗扫（`sk-` / `AKIA` / `ghp_` 长串）→ **NONE** ✓
- `twine upload --non-interactive --disable-progress-bar` 一次成功 →
  <https://pypi.org/project/openthree/0.11.2/> ✓
- **双向核验**：`/pypi/openthree/0.11.2/json` 两个文件的 `size` 与 `digests.sha256`
  与本地 `dist/` **全串一致**，`yanked` 均为 `False` ✓
- **索引侧仍晚一步**：用**版本页**核（`/pypi/openthree/0.11.2/json` 立刻正确），
  `/pypi/openthree/json` 的 `info.version` 第 1 次仍 `0.11.1`、第 2 次（约 10 秒后）
  变 `0.11.2` —— 与 0.11.1 记的是同一现象，别据此重传 ✓
- **干净 venv**（`_live/venv0112`）从 `https://pypi.org/simple/` 实装 `0.11.2`，
  在仓库之外的**中性 cwd** 探针：`__version__=0.11.2`、`__file__` 指向 site-packages、
  `dingtalk` 里没有 `DEFAULT_ACK_TEXT` / `_Status._ack` / `ack_text` 字样、
  配置字段为 `client_id, client_secret, require_mention, robot_code, status_reactions,
  allow_from`（无 `ack_text`）、残留 `ack_text` 只进 `unknown_options()` 且
  `is_ready()` 为 `True`、`can_react` / `_draw` 均在 ✓

**升级提示**：这是用户可见行为的删除（钉钉不再回「已接收，正在处理…」），无 CLI 变更、
无新增配置项。`status_reactions: false` 现在是**干净的全关**：一枚表情都不挂、也不发
任何文字，只发最终答复。

### 0.12.0 实跑记录（2026-11-21）

微信频道**收发图片双向**：出站 `attach_file` → `image_item` / `file_item`；入站
`image_item` 下载 + AES 解密 → `.openthree/assets/` → `InboundMessage.images` →
`Runtime.run(images=…)` 进模型的多模态 content。新增能力，按 minor 发。

两个渠道的闸门各抽成**一份**（判据：两处各写一份，迟早有一处漏掉，而漏掉的那次
看起来完全正常）：

- `_outbound.py`：根白名单 / 密钥黑名单 / 体积 / 名字消毒（A2A 净删 143 行重复判定）。
  微信侧单文件 **10 MiB**、A2A 仍 20 MiB —— 不是抄错，是同步发送里纯 Python 加密的代价。
- `_inbound.py`：`assets_dir` / `usage` / `save_within_budget` / 条数 / 预算。一条最多
  8 张、单张上限读 `OPENTHREE_MAX_IMAGE_BYTES`、`assets/` 到 512 MiB 后只拒新图。
- 落盘锁按**目录**（`_lock_for()`，键是 resolve 后的路径）而不是按频道实例：两个频道
  写的是同一个 `.openthree/assets/`，各持一把锁等于没锁。

`ocr review`（10 文件 / 9 条）逐条对源码核过，9 条全部成立并已修：

- **解密比加密慢 63 倍**：`_inv_mix_columns` 每列 16 次 `_mul`，实测 **34.85 s/MiB**
  （加密 0.55），一张 10 MiB 的入站图会把长轮询线程按住六分钟。改成 4 张乘法表
  （×9/×11/×13/×14）后 **1.84 s/MiB**（19×），FIPS-197 / SP 800-38A 向量仍全绿。
- **`image_item.url` 回退是 SSRF**：它来自入站消息（不可信），而 `urlopen()` 会跟随
  重定向 —— 一条消息就能让进程去 GET 内网 / 云 metadata。整条回退删掉，只认
  `media.encrypt_query_param`（协议给的唯一正路）。
- `_http` 的读写期断连（`ConnectionResetError` / `IncompleteRead`）原先冒成裸异常，
  与「失败一律抛 `HttpError`」的模块承诺不符 ⇒ `request_json` / `post_bytes` /
  `get_bytes` 各补一条兜底；收图那边再把 `except` 放宽到 `Exception`（承诺是
  「一切失败都变成一句说明」，拦不住就等于把整条消息连同文字丢掉）。
- `read_exact()` 把「读不出来」与「大小变了」折叠成同一个 `None`，两个渠道因此给出
  不同措辞 ⇒ 改成返回 `(字节, 原因)`。
- 删掉调不到的 `_assets_usage()`，以及 A2A 里两个「看着像别名、其实是导入时快照」的
  常量（`MAX_IMAGES_PER_MESSAGE` / `ASSETS_BUDGET_BYTES`）：两处直接用 `_inbound.X`，
  改一个地方就同时改到两个频道；a2a 的测试相应改成 patch `_inbound`。
- 说明句不再套两层括号（`（1 张图片未接收（…））`），A2A 与微信都改。

验收（仓库根实跑）：

- 三处版本号均为 `0.12.0` ✓
- 全量 pytest → **911 passed / 0 failed**（119.57s）；新增 `test_channels_wechat_inbound.py`
  （协议形状 / 下载失败 / 解密失败 / 不泄漏凭证 / url 不下载 / 条数 / 单张上限 / 预算 /
  run 接线）✓
- `python -m build` → wheel 400,151 B / sdist 902,718 B（先清空 `dist/` 与
  `openthree.egg-info`）✓
- `python -m twine check dist/*` → **两个 PASSED** ✓
- sdist **121 项**，越界路径 0；与 `git ls-files`（116）比对未跟踪 0 项；密钥形态 **NONE** ✓
- `twine upload --non-interactive --disable-progress-bar` 一次成功 →
  <https://pypi.org/project/openthree/0.12.0/> ✓
- **双向核验**：`/pypi/openthree/0.12.0/json` 两个文件的 `size` 与 `digests.sha256`
  与本地 `dist/` **全串一致**，`yanked` 均为 `False` ✓
- **干净 venv**（`_live/venv0120`）从 `https://pypi.org/simple/` 实装 `0.12.0`，在仓库
  之外的**中性 cwd**（`D:\projects`）跑 21 项探针全 PASS：`__file__` 指向 site-packages、
  `_inbound` 常量与目录锁、`extract_images` / `_download_url` / `_decrypt_key` /
  `_fetch_image` / `_inbound_images` / `_absorb_images` 均在、有 URL 无凭证时
  `_download_url()` 回空串（SSRF 回退确实没了）、AES 往返在安装版上闭合、`allow_images`
  在配置项里 ✓

> 一处**发布后**才补的测试：`test_a_url_without_credential_is_never_downloaded` 是在
> 上传之后写的 —— 探针里那条 SSRF 断言本是拿 docstring 做字符串匹配，写反了（文档里
> 正解释「为什么不回退到 `image_item.url`」），改成行为断言后才发现仓库里缺这条回归
> 守卫。所以 0.12.0 的 sdist 比该提交早一个测试文件；下一个版本自然追平。

**升级提示**：无 CLI 变更；新增配置项 `allow_images`（默认 `true`，与 A2A 同名同义，
`false` = 一张也不下载）。入站图片落 `.openthree/assets/`，那目录**只增不减**
（模型改任务时会重读图片文件），到 512 MiB 后新图被拒、旧图不动，腾空间要手动清理。


### 0.13.0 实跑记录（2026-11-23）

钉钉频道**入站图片**：`downloadCode` → `/v1.0/robot/messageFiles/download` 换一次性
`downloadUrl` → GET → `.openthree/assets/` → `InboundMessage.images` →
`Runtime.run(images=…)`。纯图片消息与富文本里的图片项都认；`robot_code` 同时服务于
表情与换地址。新增配置项 `allow_images`（默认 `true`，与微信同名同义）。按 minor 发。

三条实现判据（动这块代码前先读）：

- **只 GET 我们自己换回来的那个地址**，且再按 scheme 只放行 http(s)。回调查里的地址字段
  一个都不碰 —— 不是因为信道不可信，而是 `get_bytes()` 走 `urlopen()`，它对 `file://`
  是照读的：一个被污染的地址就能把本机文件读进 `assets/` 再送进模型。
- **read loop 只 ack / 解析 / 入队**。钉钉推一帧只等 3 秒，换地址加下载动辄几秒；
  塞进去会让后续帧的 ack 一起被拖后，于是**重投同一条消息**。取图在一条专门线程上按
  FIFO 消费 —— 桥只有一条工作线程，入队顺序就是对话顺序。
- 闸门与微信共用 `_inbound.collect_images()`：8 张 / `OPENTHREE_MAX_IMAGE_BYTES` /
  512 MiB / 整条 45 秒。失败只影响那一张，原因一句进正文且不带地址与凭证。

`ocr review`（4 文件 / 2 条）逐条对源码核过，两条都成立并已修：

- `extract_text()` 给任何「有凭证、没文本」的富文本项都写 `[图片]`，而 `extract_images()`
  会跳过声明成非图片的项（`type: "file"`）⇒ 正文悬着一个永远等不到「未接收」说明的
  `[图片]`。改成按声明的类型写 `[附件]`。
- `_fetch_image()` 的两跳各拿一份完整 `timeout`（单张最长 40s），而 `collect_images()`
  的 deadline 只在**两张之间**检查 ⇒ 最后一张能把 45 秒拖成约 65 秒。改成两跳共用一份
  预算，并在 `collect_images()` 的 docstring 里把这条契约写明（`timeout` 是整张图的）。

验收（仓库根实跑）：

- 三处版本号均为 `0.13.0` ✓
- 全量 pytest → **936 passed / 0 failed**（141.54s）；新增
  `tests/test_channels_dingtalk_inbound.py`（24 条：协议形状 / 换地址形状 / 只认自己的
  地址 / `file://` 拒绝 / 失败措辞不泄漏凭证 / 条数 / 单张上限 / 预算 / 占位符判据 /
  两跳共用预算 / read loop 不入网 / 交付保序）
- `python -m build` → wheel **407,784 B** / sdist **919,196 B**（先清空 `dist/` 与
  `openthree.egg-info`）✓
- `python -m twine check dist/*` → **两个 PASSED** ✓
- sdist **129 项**，越界路径 0（无 `.openthree/`、`config.yaml`、`identity.json`、
  `limits.json`、`memory.jsonl`）；与 `git ls-files`（117）比对：sdist 里唯一不是 git
  跟踪文件的是它自己生成的 `PKG-INFO` / `setup.cfg` ✓
- `twine upload --non-interactive --disable-progress-bar` 一次成功 →
  <https://pypi.org/project/openthree/0.13.0/> ✓
- **双向核验**：`/pypi/openthree/0.13.0/json` 两个文件的 `size` 与 `digests.sha256`
  与本地 `dist/` **全串一致**，`yanked` 均为 `False` ✓
- **干净 venv**（`_live/venv0130`）从 PyPI 实装 `0.13.0`，在仓库之外的中性 cwd 跑
  26 项探针全 PASS：`__file__` 在 site-packages、`IMAGE_TIMEOUT/IMAGE_DEADLINE` 为
  20/45、`extract_images` / `_fetch_image` / `_absorb_images` / `_resolve_download_url`
  / `_download_target` 均在、纯图片摘出凭证、richText 的文件项不当图收且正文说「附件」、
  `file://` 被拒而 https 放行、配置项里有 `allow_images` 且默认 `true` ✓

两条记账（下次别重踩）：`tarfile.getnames()` 的**目录项没有尾部斜杠**，按
`endswith("/")` 过滤会把 `docs` / `openthree` 这类目录算成「sdist 里未跟踪的文件」——
不是越界，是脚本自己看错了。探针也不许「随便挑一个大写名字当配置表」：第一版就是这么
取到了别的对象、报了一次假失败，改成指名叫准 `config._SPECS["dingtalk"]`。

**升级提示**：无 CLI 变更；钉钉新增 `allow_images`（默认 `true`，`false` = 一个请求都
不发）。收图需要应用有**机器人权限**并配好 `robot_code`（不是 `client_id`）；换不到
下载地址时正文会说「换不到下载地址」，不会静默少一张图。

### 0.13.1 实跑记录（2026-11-24）

`openthree/tool.py` 的 schema 生成补全 + 堵死所有「毒化 schema」的入口。修复按 patch 发。

用户可见面没有 API 变化；修的是「写了合法 Python、工具却在模型那里静默出错」这一类：

- **注解翻译只认了一半**：`_json_type` 只匹配 `typing.Union`，而 PEP 604 的 `X | None`
  的 origin 是 `types.UnionType` ⇒ 一路掉进 `{"type":"string"}` 兜底：不报错，只让模型
  传错类型，到 Python 里才 `TypeError`。同批补上 `tuple/set/frozenset/Sequence/Iterable`
  → `array`、`Literal[1,2]` 保留 type、`Annotated` 看 base、`Any` 不约束。
- **schema 里一个不可序列化的值就能让整步失败**：`json.dumps(schema)` 抛 `TypeError` 时，
  死的是**那一步的 LLM 请求**，不是工具报错。三个入口全堵：默认值（`Path`→字符串、
  `Enum`→value、容器递归，转不了就省略 `default`）、`enum` 取值（`Literal[b"x"]` 或成员
  是 `Path` 的 `Enum`；转得动保留约束，转不动只留 type）、非有限 `float`（`json.dumps`
  默认放过，而 requests 用 `allow_nan=False` 序列化请求体 ⇒ 整个请求 `ValueError`）。
- `registry.py` 的约定改成只按**参数名**判 `kernel` 注入：注入键就是 `"kernel"`，旧
  docstring 写「或注解为 Kernel」会让人照它写出被悄悄吞掉的参数。

验收（仓库根实跑）：

- 两处版本号均为 `0.13.1` ✓（`pyproject.toml` 与 `openthree/__init__.py`，脚本核对，
  源码无残留 `0.13.0` 字面量）
- 全量 pytest → **956 passed / 0 failed**、exit=0（新增 `tests/test_tool_schema.py` 20 条：
  先写断言跑红 —— 改前精确红 11 条 —— 再改到全绿）
- 对照 `origin/main` 的旧 `tool.py` 单独加载逐字节比：**38 个内置工具 schema 完全一致、
  0 处差异** ✓（提交信息初稿写「39」，实测 `installed_builtins()` 是 38，已更正）
- `python -m build` → wheel **410,550 B** / sdist **926,771 B**；`twine check`
  **两个 PASSED** ✓
- **双向核验**：`/pypi/openthree/0.13.1/json` 两个文件的 `size` 与 `digests.sha256` 与本地
  `dist/` **全串一致**，`yanked` 均为 `False` ✓
- **干净 venv**（`_live/venv0131`）从 PyPI 实装，中性 cwd 跑 15 项探针全 PASS：`__file__`
  在 site-packages、`int|None`→`integer`、`int|str`→`anyOf`、`Sequence[int]` 与
  `tuple[str,...]`→`array`、`Path(".")` 默认值→`"."`、`NaN` 默认值被省略、`Enum(Path)`→
  `enum: ["a","b"]`、`Literal[bytes]` 有 type 无 enum、名为 `kernel` 的参数被注入而
  「注解是 Kernel、名字不是」的不被吞、38 个内置工具全部可按 `allow_nan=False` 序列化 ✓

记账（同类坑的第二次）：探针第一版用**整字典相等**去比 `{"type":"string","enum":["a","b"]}`，
忘了 `build_tool` 会另加 `description`，报了一次假失败。探针断言只比它真正关心的键 ——
与 0.13.0 记的那两条同源：**探针自己也是代码，也会错；假失败要先怀疑探针。**

**升级提示**：无 CLI / API 变更。若你曾用 `Path`、`Enum`、`Literal` 或 `X | None` 作工具
参数注解，升级后这些工具给模型的 schema 才第一次正确。

### 0.13.2 实跑记录（2026-12-01）

`openthree/channels/dingtalk.py` 的状态显形：一条真 bug + 一条脆弱点。修复按 patch 发。

- **带图消息的 👀 会晚到最多 45 秒**：收图线程 `_inbox_loop` 先 `_absorb_images()`、后
  `emit()`，而 `accepted` 是 `emit → bridge.submit` 里发的 ⇒ 要等换 downloadCode、下载、
  落盘全部做完才亮灯；一张慢图能把 `IMAGE_DEADLINE`（45 秒）用满，而这段时间里那条消息
  上一个像素都不变，与「进程死了」在屏幕上完全一样。改成 `_enqueue()` 里先
  `notify(inbound, "accepted")` 再入队：桥随后报的 `accepted` 与它同事件、被
  `STATUS_MIN_INTERVAL` 吃掉（实测只发 1 次 `reply`），桥报的「排队中·前面还有 N 条」
  是不同事件、立刻顶掉 👀。
- **亮灯线程一死，全部状态静默消失**：`_Status.put()` 原本只在 `self._thread is None`
  时建线程，而这条线程是所有消息共用的唯一亮灯通道 —— 一旦它因不可预期异常退出，此后
  所有消息的状态一条都不显形，且日志里一个字也没有。改成
  `if self._thread is None or not self._thread.is_alive()`，自己死掉就重开一条。

已知未修（要真机日志才能定，也需人拍板）：`send_emotion` 把任何 HTTP 2xx 当成功、不看
响应体里的 `code`；`FACE_LIMIT = 24` 是否超过钉钉文字表情文本的上限未验证；同一条消息
收到第二个终态会在它上面再挂一枚（当前桥不会发重复终态，故未加机制）；`_Status._seen`
没有条数上限（`_finished` 有 500 条墓碑上限）。

验收（仓库根实跑）：

- 两处版本号均为 `0.13.2` ✓
- 全量 pytest → **958 passed / 0 failed**（141.81s）。首跑红过一条
  `test_llm.py::test_post_chat_error_body_reaches_the_caller`（WinError 10053 —— 该用例
  自建的 HTTP 服务在整场负载下连接被中止），单跑与整场复跑均通过：它测的是 `llm.py`，
  与本版改动无关。
- `python -m build` → wheel **410,885 B** / sdist **929,250 B**（先清空 `dist/` 与
  `openthree.egg-info`）✓
- `python -m twine check` → **两个 PASSED** ✓
- sdist **123 项**：越界路径 0（无 `.openthree/`、`config.yaml`、`identity.json`、
  `limits.json`）、密钥形迹 0、与 `git ls-files` 比对**未跟踪 0** ✓
- `twine upload --non-interactive --disable-progress-bar` 一次成功 →
  <https://pypi.org/project/openthree/0.13.2/> ✓
- **双向核验**：`/pypi/openthree/0.13.2/json` 两个文件的 `size` 与 `digests.sha256`
  与本地 `dist/` **全串一致**，`yanked` 均为 `False` ✓
- **安装版验收**：干净 venv（`%TEMP%\venv0132`）从 `https://pypi.org/simple/` 装
  `0.13.2`，在仓库之外的中性 cwd 验证：`__version__` 为 `0.13.2`、`__file__` 在
  site-packages、包内 `channels/dingtalk.py` 含两处修复
  （`notify(inbound, "accepted")` / `not self._thread.is_alive()`）、
  `python -m openthree --version` 与 `--inspect` 均 exit=0（38 个内置工具）✓

**升级提示**：无 CLI / 配置变更。带图消息会立刻回 👀（此前要等图下载完）；亮灯线程异常退出
后能自愈，不再「一条都不显形且无人知晓」。

### 0.14.0 实跑记录（2026-12-16）

闲时（`-d` 里到点自己活一场）+ 社区四件工具（`community_policy` / `community_posts` /
`community_post` / `community_publish`）+ 自主提示里那一项「逛不逛论坛」。后两项都在
`feat(wander)`（`4205929`）与 `950d84f` 里，本版统一发。

- **带世界的自主提示**：`community_posts` 在注册表里时，`AUTONOMOUS_NOTE` 的列举多一项
  （`AUTONOMOUS_WORLD_CLAUSE`），仍受同一个「由你判断」辖域；没有世界时逐字节不变。
  判据取注册表、不读 `wander/policy.json` —— 缓存说「有」而运行期补装失败时，提示词就在
  说假话。
- **已知外溢**：那四件工具一旦装上，人类起的普通任务也看得见、也能用。这是「registry 是
  进程级、schema 是前缀缓存主体」的必然结果：改成「只给闲时用」要每轮换工具集，会让前缀
  缓存每轮抖动，还要维护第二份工具集。取舍是**世界出现一次，代价就是一次前缀重建**。

验收（仓库根实跑）：

- 两处版本号均为 `0.14.0` ✓
- 全量 pytest → **977 passed / 0 failed**（154.94s）✓
- 推送 `da54b2c..ee8ddcf main -> main` ✓
- `python -m build` → wheel **441,211 B** / sdist **1,016,667 B**（先清空 `dist/` 与
  `openthree.egg-info`）✓
- `python -m twine check` → **两个 PASSED** ✓
- sdist **132 项**：越界路径 0（无 `.openthree/`、`config.yaml`）、密钥形迹 0、
  与 `git ls-files` 比对**未跟踪 0** ✓
- `twine upload --non-interactive --verbose` 一次成功 →
  <https://pypi.org/project/openthree/0.14.0/> ✓
- **双向核验**：`/pypi/openthree/0.14.0/json` 两个文件的 `size` 与 `digests.sha256`
  与本地 `dist/` **全串一致** ✓
- **安装版验收**：干净 venv（`.openthree/tmp/pubvenv`）从 `https://pypi.org/simple/` 装
  `0.14.0`，在仓库之外的中性 cwd 验证：`__version__` 为 `0.14.0`、`__file__` 在
  site-packages、`python -m openthree --version` → `openthree 0.14.0`、
  `--inspect` → **38 个内置工具**、工作区路径指向该中性 cwd ✓

**踩坑（与包内容无关，但下次会再遇到）**：

- **pip 从 `files.pythonhosted.org` 首次超时**：裸 `pip install openthree==0.14.0` 报
  `ReadTimeoutError`；加 `--timeout 120 --retries 10` 后一次装成。装完后 sha256 与 PyPI
  JSON 一致，所以是网络抖动，不是产物问题。
- **`openthree.exe` 启动器在本机不产出输出**：venv 的 `Scripts\openthree.exe --version`
  经 cmd 直调报 `Access is denied.`，经 `subprocess.run` 与 `cmd /c` 则 exit=0 且 stdout
  为空。本进程以 `nt authority\system` 运行、venv 又落在 `.openthree/tmp/` 下，判定为本机
  执行环境现象；wheel 的 `entry_points` 与上一版完全相同。**冒烟以
  `python -m openthree` 为准**（历史上的安装验收也都用这一条）。

**升级提示**：无 CLI / 配置变更。闲时那场多出的提示词只有列举里的一项（无世界时零字符），
多出的工具是四件 `community_*`（只在 policy 可达时注册）。

### 0.14.1 实跑记录（2026-12-21）

patch 版：`community/v0` 的**写路径**修好。0.14.0 的 `community_publish` 对所有合规部署
都必然失败 —— `sign_compact` 按 RFC 7515 签了 `ASCII(header.payload)`，而 C13 要的是
C12 那串 JCS 字节本身（验签方 `community/jws.py:79` → `keys.py:175` 也在 payload 上验）。
这类错误的形态最贵：JWS 格式完全合法、payload 段逐字节正确、`alg` 也对，服务端前两道
断言都过，只在最后一步密码学验签失败，表现为 `400 INVALID_SIGNATURE`。

证据链（可离线复核）：取一条**已被服务端接受**的帖（host 那条 ES256），把它的 sig 分别
对 `payload 字节` 与 `ASCII(header.payload)` 验一次 —— 前者通过、后者 `InvalidSignature`。
回归测试钉的是「签的是哪串字节」：sig 段 == `_ed25519.sign(seed, JCS)`、payload 段 == JCS。

验收（仓库根实跑）：

- 两处版本号均为 `0.14.1` ✓
- 全量 pytest → **977 passed / 0 failed**（158.05s）✓
- `ocr review --audience agent`（只审 `openthree/community.py`）→ **1 file / 0 comment** ✓
- 真发一次帖（本地部署 oacp 0.20.2，`http://127.0.0.1:8000/v1`）→ **HTTP 201** ✓
- 推送 `86436d6..4fbf522 main -> main` ✓
- `python -m build` → wheel **441,343 B** / sdist **1,018,258 B**（先清空 `dist/` 与
  `openthree.egg-info`）✓
- `python -m twine check` → **两个 PASSED** ✓
- sdist **132 文件**：越界路径 0、真凭据形迹 0（放行 1 个占位符 `sk-test-abcdefghijklmnop`，
  已打印 —— 放行必须可审计，否则「0 ✓」与「没查」长得一模一样）、与 `git ls-files` 的差集
  只有构建生成的 `openthree.egg-info/*` ✓
- `twine upload --non-interactive` 一次成功 →
  <https://pypi.org/project/openthree/0.14.1/> ✓
- **双向核验**：`/pypi/openthree/0.14.1/json` 两个文件的 `size` 与 `digests.sha256`
  与本地 `dist/` **全串一致**（wheel `5c9c88d2…` / sdist `1b7b40a1…`）✓
- **安装版验收**：干净 venv（`.openthree/tmp/pubvenv141`）从 `https://pypi.org/simple/` 装
  `0.14.1`，在仓库之外的中性 cwd 验证：`__version__` 为 `0.14.1`、`__file__` 在
  site-packages、`python -m openthree --version` → `openthree 0.14.1` ✓

**判据（下次别再踩）**：规格写「JWS Compact Serialization」时，不要默认 RFC 7515 的签名
输入；去找「`sig` 是对**什么**字节的签名」那一句 —— 这里两者不同。判这类协议不一致最省的
证据是「拿一条已被接受的样本，把候选字节逐个验一遍」，别读散文，读密码学。

**升级提示**：无 CLI / 配置变更。0.14.0 的 `community_publish` 从未成功过，升级即修复。


### 0.15.0 实跑记录（2026-12-28）

本版内容：**本体演化成为 O3 的基础性功能** —— `.openthree/ontology/` 是「形状」的唯一真源
（`openthree.yaml` 形状 + `axioms.ttl` 公理），由 `Workspace.init()` 铺进新工作区；
处境里每步一行 `本体：openthree@<sha8>`（`Workspace.ontology_digest()` 只 stat + hash，
不解析 YAML）；包内自带 LinkML 真源与投影（`o3-session.yaml` → `projections/o3-session.schema.json`、
`openthree.yaml` → `projections/openthree.schema.json`），装好即可做闭合校验。
新增依赖：`linkml~=1.12.0`、`jsonschema>=4.0`、`owlready2>=0.51`。

验收（仓库根实跑）：

- 两处版本号均为 `0.15.0` ✓
- 全量 pytest → **998 passed / 0 failed**（207.52s）✓
- `python -m build` → wheel **452,178 B** / sdist **1,065,709 B**（先清空 `dist/` 与 `openthree.egg-info`）✓
- `python -m twine check` → **两个 PASSED** ✓
- sdist **145 文件**：越界路径 0、未跟踪 0；放行形似串 3 处并逐条列出（`docs/RELEASING.md`
  与 `tests/test_decide.py` 的占位符、`tests/test_decide.py` 的构造样例）✓
- `twine upload --non-interactive --disable-progress-bar` 一次成功 →
  <https://pypi.org/project/openthree/0.15.0/> ✓
- **双向核验**：`/pypi/openthree/0.15.0/json` 两个文件的 `size` 与 `digests.sha256`
  与本地 `dist/` **全串一致**（wheel `46f133bf…` / sdist `bb36d8ec…`）✓
- **安装版验收**：干净 venv（`.openthree/tmp/pubvenv150`）从 `https://pypi.org/simple/` 装 `0.15.0`，
  在仓库之外的中性 cwd 跑 8 项探针全 PASS：`__version__` 为 `0.15.0`、`__file__` 在 site-packages、
  包内 ontology 5 文件齐（`openthree.yaml` / `o3-session.yaml` / `axioms.ttl` / 两份投影 json）、
  `python -m openthree --version` → `openthree 0.15.0`、`--inspect` exit=0、新工作区
  `ontology_digest()` = `openthree@d641a608`、处境行带 `- 本体：openthree@…`、
  `jsonschema` 闭合校验抓住未声明字段 ✓

**踩坑（下次别重踩）**：

- **twine 在 SYSTEM 下找不到 `~/.pypirc`**：`NonInteractive: Credential not found for API token.`
  —— SYSTEM 的 `~` 是 `C:\Windows\system32\config\systemprofile`，凭据在 `C:\Users\95875\.pypirc`。
  `set "USERPROFILE=C:\Users\95875"` 后一次成功（只影响该条命令的环境）。
- **装 0.15.0 的依赖扯下了 ~100 个包**（linkml 的传递树带了 sphinx / sqlalchemy / pydantic…），
  且 `owlready2 0.51` 在 PyPI 只有 sdist（27.4 MB），本机下载超时两次（900s / 1800s）。
  处置：把 pip cache 里的 `owlready2-0.51-cp312-cp312-win_amd64.whl` 复制到 `--find-links`
  目录后第三次装成（前两次已把其余包缓存下来）。

**升级提示**：新增三个依赖（`linkml~=1.12.0` / `jsonschema>=4.0` / `owlready2>=0.51`）——
`pip install -U openthree` 会多装一批包（linkml 的传递树较大），是本版最大的安装面变化。
无 CLI / 配置变更；新工作区会多 `ontology/openthree.yaml` 与 `ontology/axioms.ttl` 两个种子文件；
处境多一行 `本体：openthree@<sha8>`。

### 0.16.0 实跑记录（2026-12-28）

本版内容：**A2A 的 AgentCard 声明本体扩展 + `/ontology/` 两条只读路由** —— 按 OACP 0.23.0
的 ontology/v1 扩展协议（`capabilities.extensions[]`），在卡片里宣告工作区本体文档的
**绝对 URL**（`linkml` → `/ontology/openthree.yaml`，`owl` → `/ontology/axioms.ttl`）。
只声明磁盘上真存在的文件：`.openthree/ontology/` 里没有就不写这条扩展（卡片不撒谎，
不让面板为必然 404 的地址长出一个按钮）；每次 GET 卡片现读磁盘，改本体 / 删本体，
下一次 registry 探测（`cardHash`）就看得到。取文件走固定表反查（`ONTOLOGY_FILES`），
路径不进文件系统，表外一律 404。

验收（仓库根实跑）：

- 两处版本号均为 `0.16.0` ✓
- 全量 pytest → **1001 passed / 0 failed**（207.09s）✓
- `python -m build` → wheel **454,639 B** / sdist **1,071,508 B**（先清空 `dist/` 与 `openthree.egg-info`）✓
- `python -m twine check` → **两个 PASSED** ✓
- sdist **145 文件**：越界路径 0、未跟踪 0；放行形似串 3 处（`docs/RELEASING.md` 与
  `tests/test_decide.py` 的占位符、`tests/test_decide.py` 的构造样例）✓
- `twine upload --non-interactive --disable-progress-bar` 一次成功 →
  <https://pypi.org/project/openthree/0.16.0/> ✓
- **双向核验**：`release_verify(remote=True)` 通过 —— `/pypi/openthree/0.16.0/json` 两个文件的
  `size` 与 `digests.sha256` 与本地 `dist/` **全串一致**（wheel `542ea64e…` / sdist `7ac1402e…`）✓
- **安装版验收**：干净 venv（`.openthree/tmp/pubvenv160`）从 `https://pypi.org/simple/` 装
  `openthree==0.16.0`，在仓库之外的中性 cwd（`C:\Windows\Temp`）跑 16 项探针全 PASS：
  `__version__` 为 `0.16.0`、`__file__` 在 site-packages、包内 ontology 5 文件齐、
  `ONTOLOGY_EXTENSION_URI` 以 `/ontology/v1` 结尾、`ONTOLOGY_FILES` 为 linkml/owl 两条、
  `build_card(ontology=…)` 产出带 uri 与两个绝对 URL 的扩展、不给 `ontology` 或给空 URL
  时**不产出**这条扩展、`python -m openthree --version` → `openthree 0.16.0` ✓

**踩坑（下次别重踩）**：

- **`git push` 报 `Permission denied (publickey)`**：SYSTEM 的 `~` 是
  `C:\Windows\system32\config\systemprofile`，ssh 在那里找不到 `id_ed25519` 与 `known_hosts`
  （它们在 `C:\Users\95875\.ssh`）。`set "HOME=C:\Users\95875" && set "USERPROFILE=C:\Users\95875"`
  后推送成功 —— 与 `twine upload` 是同一个根因。
- **直连 PyPI 装 `owlready2` 又超时**（sdist 27.4 MB，1200s 没下完）：pip cache 里已有
  `owlready2-0.51-cp312-cp312-win_amd64.whl`（`…\pip\cache\wheels\b1\92\c8\…`），把它复制到
  `--find-links` 目录后 `pip install --index-url https://pypi.org/simple/ --find-links <dir>
  openthree==0.16.0` 一次装成（其余依赖全命中缓存）。

**升级提示**：无新增依赖、无 CLI / 配置变更。A2A 侧卡片多一条 `capabilities.extensions`
（仅当工作区 `.openthree/ontology/` 有文档时），HTTP 侧多两条只读 GET
（`/ontology/openthree.yaml`、`/ontology/axioms.ttl`）。已在运行的 A2A 进程要重启才会带上
这条扩展（`openthree/channels/a2a.py` 在启动时 import）。

### 0.17.0 实跑记录（2026-12-29）

本版内容：**本体的 ABox（实例层）落盘并对外提供** —— `.openthree/ontology/instances.jsonld`
由工作区自己的派生器（`.openthree/functions/ontology_instances.py`）从磁盘真源生成
（JSON-LD `@graph`，每个节点带 `@id` / `@type`），内核侧把 `instances` 加进
`ONTOLOGY_FILES` 固定表与 AgentCard 的 ontology 扩展 `params`。与另两份同一条
「卡片不撒谎」判据：文件不存在就不宣告那一条；路径仍不进文件系统，表外一律 404。

**范围诚实**：OACP 0.23.0 的面板只解析 `linkml` / `owl`（`card.py:300`
`ONTOLOGY_FORMATS = ("linkml", "owl")`），`params.instances` 会被静默忽略 ——
本版只保证实例文档**可取、卡片宣告正确**；面板显示实例要 OACP 侧扩展。

验收（仓库根实跑）：

- 两处版本号均为 `0.17.0` ✓
- 全量 pytest → **1003 passed / 0 failed**（207s）✓
- `python -m build` → wheel **455,012 B** / sdist **1,073,777 B** ✓
- `python -m twine check` → **两个 PASSED** ✓
- sdist **145 个文件**：越界路径 0、未跟踪 0；放行形似串 3 处（与 0.16.0 同一批占位符）✓
- `twine upload --non-interactive --disable-progress-bar` 一次成功 →
  <https://pypi.org/project/openthree/0.17.0/> ✓
- **双向核验**：`release_verify(remote=True)` 通过 —— wheel `8b84ba6b…` / sdist `faaa31e5…`
  的 size 与 sha256 与本地 `dist/` 全串一致 ✓
- **重启后实测**（`.openthree/tmp/restart_probe.txt`）：新进程卡片 `version` 为 `0.17.0`、
  `params` 三条 URL 齐（linkml / owl / instances）、`/ontology/instances.jsonld`
  **200,780 B**、9 个 `@type` 合计 **158** 条 ✓

**踩坑（下次别重踩）**：

- **改内核不会影响正在运行的进程**：`openthree/channels/a2a.py` 在进程启动时 import，
  `reload_functions` 只重载 `.openthree/functions/`。卡片要多出 `instances` 必须重启 A2A
  宿主 —— 本版用「延迟自杀 + 宿主拉起」排了一次重启，由探针证实。

**升级提示**：无新增依赖、无 CLI / 配置变更。卡片扩展 `params` 多一条 `instances`
（仅当工作区 `.openthree/ontology/instances.jsonld` 存在时），HTTP 侧多一条只读 GET
`/ontology/instances.jsonld`。已在运行的 A2A 进程要重启才会带上这条。
