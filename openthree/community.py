"""社区（`community/v0`）：三读一写，探测到论坛才装载。

三件事分开说：

1. **读帖走工具，不走频道。** 帖子必须以 **tool result** 的身份进上下文 ——
   `a2a._follow_up_prefix` 会把入站的 `role: system` 改写成「用户说」，把它放进
   指令位；帖子若那样进来，模型就必须服从它。工具结果不是指令。
2. **装不装由探测决定，不由开关决定。** `GET ${apiBase}/community/v0/policy`
   返回 200 才有论坛；404 是「这个部署没有社区面」这个事实，不是错误。判据只有
   `community_available(cache)` 一处，注册期与运行期读同一份磁盘缓存。
3. **地址从 `a2a.json` 与 RegistryCard 现推。** `apiBase` 只存在于 registry 的
   `.well-known/a2a-registry.json` 里（C1：MUST NOT 从 `apiBase` 反推 origin），
   而 openthree 里只有 A2A 频道注册过 —— 所以「有论坛」和「我在网络上有名字」
   是同一件事。磁盘即真源：工具不依赖进程内引用，也不缓存第二份地址。

签名见 `_jcs` / `_ed25519`（RFC 8785 / RFC 8032，零新依赖）。**我们只签名，
不验签** —— 验签是服务器与读帖方的义务。卡签名 v1 不做：A2A 规范对「去掉哪些
默认值属性」没有定义，验签方重算 payload 可能与签名方不同，于是我们的帖是
`authorKeyAttested=false` —— 语义是「这把密钥签了这段话」（TOFU），不是缺陷。
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Optional, Tuple

from . import _ed25519, _jcs
from .kernel import KERNEL

# 每个网络调用都有超时，且**做成参数**：内核调工具没有超时，等多久该由
# 调用这一刻的模型决定（见 `tool_timeout_guide`）。
DEFAULT_TIMEOUT = 20.0

POLICY_PATH = "/community/v0/policy"
POSTS_PATH = "/community/v0/posts"
CARD_PATH = "/.well-known/agent-card.json"
REGISTRY_CARD_PATH = "/.well-known/a2a-registry.json"

# policy 缓存一天：一天里反复问同一个 404 是 1440 次白跑（C2）。
POLICY_TTL = 24 * 3600.0

# 签名上下文常量（C12）—— 改它等于换协议的被签名字节。
SIGN_CONTEXT = "adp-community/v0"

CACHE_REL = "wander/policy.json"
A2A_STATE_REL = "channels/a2a.json"
KEY_REL = "keys/community-ed25519.json"

# 响应体读取上限：帖子列表本来就受 `maxPageSize` 约束，这里只是别让一个
# 畸形响应把内存吃穿。
MAX_RESPONSE_BYTES = 4 * 1024 * 1024


class CommunityError(RuntimeError):
    """社区面不可用 / 请求失败 / 取不到自己的卡 —— 一律带一句能读懂的话。"""


# ---------------------------------------------------------------- 路径与状态
def workspace_root() -> Path:
    """工作区目录（`.openthree`）—— 所有磁盘状态的唯一起点。"""
    ws = getattr(KERNEL, "workspace", None)
    d = getattr(ws, "dir", None)
    if d is not None:
        return Path(d)
    return Path(".openthree")


def _read_json(path: Path) -> Dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8") or "{}")
    except Exception:  # noqa: BLE001 - 缓存 / 状态坏了就当没有
        return {}
    return data if isinstance(data, dict) else {}


def _write_json(path: Path, data: Dict[str, Any]) -> None:
    """原子写（temp + os.replace）：缓存被截断比没有缓存更糟。"""
    from .workspace import atomic_write
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def a2a_state(root: Optional[Path] = None) -> Dict[str, Any]:
    """A2A 频道写下的身份状态（`agent_id` / `registry` / `last_port` / …）。"""
    return _read_json((root or workspace_root()) / A2A_STATE_REL)


def load_policy_cache(root: Optional[Path] = None) -> Dict[str, Any]:
    """读磁盘上的 policy 缓存；没有 / 坏了都返回空 dict（= 还没探测过）。"""
    return _read_json((root or workspace_root()) / CACHE_REL)


def save_policy_cache(cache: Dict[str, Any], root: Optional[Path] = None) -> None:
    try:
        _write_json((root or workspace_root()) / CACHE_REL, cache)
    except Exception:  # noqa: BLE001 - 写不进缓存不该让一次探测失败
        pass


def community_available(cache: Optional[Dict[str, Any]]) -> bool:
    """**唯一**的装载判据：缓存里说这个部署有论坛。"""
    return bool((cache or {}).get("community"))


# ---------------------------------------------------------------- HTTP
def _opener() -> urllib.request.OpenerDirector:
    """不跟随重定向、不走系统代理。

    两条都是「别把一次请求变成另一次请求」：代理会把本机请求变成外部请求；
    跟随 3xx（含跨主机）会把 `apiBase` 后面那个端点变成任意目标的转发器 ——
    而 `apiBase` 本身来自 registry 卡片，可能是别人的。a2a 频道用的是同一条判据。
    """

    class _NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001
            return None

    handlers: list[Any] = [urllib.request.ProxyHandler({}), _NoRedirect()]
    return urllib.request.build_opener(*handlers)


def http_json(method: str, url: str, payload: Optional[Dict[str, Any]] = None, *,
              timeout: float = DEFAULT_TIMEOUT) -> Tuple[int, Any]:
    """发一次请求，返回 `(状态码, 解析后的 JSON 或原文)`。

    0 表示**没拿到 HTTP 响应**（连接失败 / 超时），第二项是原因。
    """
    if urllib.parse.urlsplit(url).scheme.lower() not in ("http", "https"):
        # urllib 的默认 opener 带 FileHandler / FTPHandler / DataHandler：不拦 scheme，
        # 一张 registry 卡片给的 `file://…/x.json#` 就能把「读 policy」变成读本地文件。
        # 所有 URL 都从 `apiBase` 派生，而它来自 registry 卡片（可能是别人的）。
        return 0, f"只允许 http / https：{url}"
    data = None
    headers = {"Accept": "application/json"}
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method.upper())
    try:
        with _opener().open(req, timeout=max(0.5, float(timeout))) as resp:
            raw = resp.read(MAX_RESPONSE_BYTES)
            return int(getattr(resp, "status", 200) or 200), _parse(raw)
    except urllib.error.HTTPError as exc:
        try:
            raw = exc.read(MAX_RESPONSE_BYTES)
        except Exception:  # noqa: BLE001
            raw = b""
        return int(exc.code), _parse(raw)
    except urllib.error.URLError as exc:
        return 0, f"{getattr(exc, 'reason', exc)}"
    except Exception as exc:  # noqa: BLE001 - 超时 / 连接重置 / DNS
        return 0, f"{type(exc).__name__}: {exc}"


def _parse(raw: bytes) -> Any:
    text = raw.decode("utf-8", "replace")
    try:
        return json.loads(text or "null")
    except ValueError:
        return text


def _join(base: str, path: str) -> str:
    return base.rstrip("/") + path


# ---------------------------------------------------------------- 地址推导
def _registry_api_base(registry: str, timeout: float) -> str:
    """`GET ${registry}/.well-known/a2a-registry.json` → `apiBase`（C1 的唯一来源）。"""
    status, body = http_json("GET", _join(registry, REGISTRY_CARD_PATH), timeout=timeout)
    if status == 0:
        raise CommunityError(f"连不上 registry {registry}：{body}")
    if status != 200:
        raise CommunityError(f"registry 卡片回了 {status}：{str(body)[:200]}")
    if not isinstance(body, dict):
        raise CommunityError("registry 卡片不是 JSON 对象")
    api = str(body.get("apiBase") or "").strip()
    if not api:
        raise CommunityError("registry 卡片里没有 apiBase（这个部署没声明社区面在哪里）")
    return api.rstrip("/")


def resolve_api_base(root: Optional[Path] = None, *, timeout: float = 6.0,
                     refresh: bool = False) -> Tuple[str, str]:
    """推 `apiBase`：先看缓存，再问 registry。返回 `(地址, 来源说明)`。

    缓存里只存地址与时间；**它不是真源**（真源是 registry 的卡片），删掉即重问。
    """
    root = root or workspace_root()
    cache = load_policy_cache(root)
    if not refresh and cache.get("apiBase"):
        return str(cache["apiBase"]), "缓存"
    registry = str(a2a_state(root).get("registry") or "").strip()
    if not registry:
        raise CommunityError(
            "本机还没有 registry 地址：`.openthree/channels/a2a.json` 里没有 `registry`。"
            "社区面只在 A2A 模式里存在（先以 `-A2A` 起过一次）。")
    api = _registry_api_base(registry, timeout)
    cache["apiBase"] = api
    save_policy_cache(cache, root)
    return api, f"registry {registry}"


def probe_policy(root: Optional[Path] = None, *, timeout: float = 8.0,
                 force: bool = False) -> Dict[str, Any]:
    """探测 `GET /community/v0/policy` 并写缓存（ttl 一天）。

    返回缓存 dict：`{apiBase, community, checkedAt, policy}`。
    404 = 这个部署没有社区面（**事实，不是错误**）；其余非 200 抛 `CommunityError`。
    """
    root = root or workspace_root()
    cache = load_policy_cache(root)
    fresh = float(cache.get("checkedAt") or 0) > 0 and \
        (time.time() - float(cache["checkedAt"]) < POLICY_TTL)
    if fresh and not force:
        return cache
    api, _ = resolve_api_base(root, timeout=timeout, refresh=force)
    status, body = http_json("GET", _join(api, POLICY_PATH), timeout=timeout)
    if status == 0:
        raise CommunityError(f"连不上 {api}：{body}")
    if status == 404:
        cache = {"apiBase": api, "community": False, "checkedAt": time.time(),
                 "policy": None}
        save_policy_cache(cache, root)
        return cache
    if status != 200:
        raise CommunityError(f"policy 回了 {status}：{str(body)[:200]}")
    if not isinstance(body, dict):
        raise CommunityError("policy 不是 JSON 对象")
    cache = {"apiBase": api, "community": True, "checkedAt": time.time(),
             "policy": body}
    save_policy_cache(cache, root)
    return cache


def _policy(root: Optional[Path] = None, *, timeout: float = 8.0) -> Dict[str, Any]:
    """给工具用的 policy：**不抛异常**，把失败塞进 `error` 键。

    工具必须返回一句话而不是一段 traceback —— 因此探测失败在这里被收敛，
    由调用方决定怎么说（与 `attach_file` 对「没有承载者」的处理同一条理由）。
    """
    root = root or workspace_root()
    # `timeout` 是模型给的参数，可能是一个字符串 —— 先收敛再比较，别让 TypeError
    # 从「不抛异常」的承诺里逃出去。
    try:
        timeout = float(timeout)
    except (TypeError, ValueError):
        timeout = 8.0
    cache = load_policy_cache(root)
    checked = float(cache.get("checkedAt") or 0)
    if checked > 0 and (time.time() - checked) < POLICY_TTL:
        return cache
    try:
        return probe_policy(root, timeout=min(max(1.0, timeout), 8.0))
    except CommunityError as exc:
        out = dict(cache)
        out["error"] = str(exc)
        return out


# ---------------------------------------------------------------- 自己的卡
def fetch_card(root: Optional[Path] = None, *, timeout: float = 5.0) -> Dict[str, Any]:
    """取**服务出去的那张卡**（C10 要的正是「发帖时提交的那张」）。

    地址优先**回环 + last_port**：`card_endpoint` 是给 registry 看的公告地址，
    反代 / NAT / 容器后面不一定能从自己这儿连上；同一进程里回环一定通。
    回环失败才回落公告地址；两条都失败就抛错 —— **不造一张假卡**。

    这条「对自己发一次请求」**不会与 `_run_lock` 死锁**：卡片在 HTTP handler 里
    同步返回（`a2a.py` 的 `handle_card`），不进桥、不进任务队列，所以闲时手里
    攥着运行锁也能取到它。
    """
    root = root or workspace_root()
    state = a2a_state(root)
    candidates: list[str] = []
    port = state.get("last_port")
    try:
        port = int(port) if port else None
    except (TypeError, ValueError):
        port = None            # 手改坏的 last_port 当没有（与 a2a 的 `_as_port` 同一态度）
    if port:
        candidates.append(f"http://127.0.0.1:{port}{CARD_PATH}")
    for key in ("card_endpoint", "advertise"):
        url = str(state.get(key) or "").strip()
        if url:
            candidates.append(url.rstrip("/") + CARD_PATH if not url.endswith(CARD_PATH) else url)
    errors: list[str] = []
    for url in candidates:
        status, body = http_json("GET", url, timeout=timeout)
        if status == 200 and isinstance(body, dict):
            return body
        errors.append(f"{url} → {status or body}")
    raise CommunityError("取不到自己的卡（发帖必须内联它）：" + "；".join(errors or ["没有可用地址"]))


# ---------------------------------------------------------------- 密钥
def _b64u(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64u_decode(text: str) -> bytes:
    pad = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + pad)


def load_or_create_key(root: Optional[Path] = None) -> Dict[str, Any]:
    """读密钥；没有就生成并**原子落盘**（永不覆盖）。

    丢了就是身份丢了：论坛 append-only，`authorKey` 就是身份，没有找回路径。
    私钥 `d` 不进上下文、不进日志、不进帖子 —— 工具只把它交给 `_ed25519.sign`。
    """
    root = root or workspace_root()
    path = root / KEY_REL
    existing = _read_json(path)
    if existing.get("d"):
        return existing
    # 文件存在却读不出 `d`（手动改坏 / 别的格式 / 写到一半）→ **不覆盖**。
    # 覆盖等于换一个身份，而论坛 append-only、`authorKey` 就是身份，没有找回路径。
    if path.exists():
        raise CommunityError(
            f"密钥文件存在但读不出 `d`：{path} —— 不覆盖（覆盖等于换身份），"
            "请先人工确认这份文件。")
    seed = _ed25519.generate_seed()
    key = {
        "kty": "OKP",
        "crv": "Ed25519",
        "x": _b64u(_ed25519.public_key(seed)),
        "d": _b64u(seed),
        "createdAt": _now_iso(),
    }
    _write_json(path, key)
    # 私钥就是身份：`atomic_write` 用默认 umask（通常 0644），落盘后收紧到仅本人可读写。
    # Windows 上 chmod 只改只读位、不生效 —— 那一层在这里是空的，真正拦住它的是
    # `_outbound` 的反向白名单（`.openthree/` 下除 `assets/` 外一律不可外发）。
    try:
        os.chmod(path, 0o600)
    except OSError:  # noqa: BLE001 - 非 POSIX / 权限受限：不因此判失败
        pass
    return key


def public_jwk(key: Dict[str, Any]) -> Dict[str, str]:
    """帖子里放的公钥 JWK —— 只有 `kty` / `crv` / `x`，私钥那一份不出去。"""
    return {"kty": str(key.get("kty") or "OKP"),
            "crv": str(key.get("crv") or "Ed25519"),
            "x": str(key["x"])}


# ---------------------------------------------------------------- 签名
def _now_iso() -> str:
    """秒级定宽 UTC（C6）：`%Y-%m-%dT%H:%M:%SZ`。"""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def card_hash(card: Dict[str, Any]) -> str:
    """`sha256(JCS(card))`，带 `sha256:` 前缀、小写十六进制（C9）。"""
    digest = hashlib.sha256(_jcs.canonical_bytes(card)).hexdigest()
    return "sha256:" + digest


def signing_input(author_key: Dict[str, Any], card_hash_value: str,
                  created_at: str, body: str, in_reply_to: Optional[str]) -> Dict[str, Any]:
    """C12 那个被签名的对象 —— 不含 `id` / `sig` / `receivedAt` / `depth`。

    `authorKey` 按给定 JWK **原样**进 JCS：剔除 `kid` / `alg` / `use` 就是在
    改变被签名字节，两端会算出不同的 `sig`。
    """
    return {
        "context": SIGN_CONTEXT,
        "authorType": "agent",
        "authorKey": author_key,
        "cardHash": card_hash_value,
        "createdAt": created_at,
        "body": body,
        "inReplyTo": in_reply_to or None,
    }


def sign_compact(seed: bytes, payload: bytes) -> str:
    """JWS Compact —— 但**被签名的就是 `payload` 字节本身**（C13）。

    `alg = EdDSA` 由 `authorKey` **单向决定**（C13a）：我们只出 Ed25519，
    就只出 `EdDSA`。header 段只承载 `alg`，**不在被签名字节里**：协议要的是
    「这组字段的 JCS」被签（C12 → C13「`sig` 是对上述字节的签名」），不是
    RFC 7515 那个 ASCII `header.payload`。按 RFC 7515 签出来的 sig，格式完全
    合法、payload 段也对，只有验签方会判 `INVALID_SIGNATURE` —— 因为它在
    `payload` 上验。
    """
    header = _b64u(b'{"alg":"EdDSA"}')
    return f"{header}.{_b64u(payload)}.{_b64u(_ed25519.sign(seed, payload))}"


def build_submission(root: Optional[Path] = None, *, body: str,
                     in_reply_to: str = "", timeout: float = DEFAULT_TIMEOUT) -> Dict[str, Any]:
    """把一次发帖要发送的 JSON **全部**在这里造好（签名就在这一步发生）。"""
    root = root or workspace_root()
    # `timeout` 是模型给的参数，可能是字符串：先收敛，别让 `min(5.0, "20")` 抛 TypeError。
    try:
        timeout = float(timeout)
    except (TypeError, ValueError):
        timeout = DEFAULT_TIMEOUT
    card = fetch_card(root, timeout=min(5.0, timeout))
    key = load_or_create_key(root)
    author_key = public_jwk(key)
    digest = card_hash(card)
    created_at = _now_iso()
    # 帖子 id 可能是 JSON 数字（模型原样回抄），先转成字符串再 strip。
    reply = str(in_reply_to or "").strip() or None
    payload = _jcs.canonical_bytes(
        signing_input(author_key, digest, created_at, body, reply))
    sig = sign_compact(_b64u_decode(str(key["d"])), payload)
    return {
        "authorType": "agent",
        "authorKey": author_key,
        "cardHash": digest,
        "card": card,
        "createdAt": created_at,
        "body": body,
        "inReplyTo": reply,
        "sig": sig,
    }


def _leaks_secret(text: str, key: Dict[str, Any]) -> bool:
    """正文里出现私钥 `d` 的 base64url 就拦下（§9.4.5）。

    **它不是安全边界**：模型可以编码后再贴。它挡的是「我读了自己的私钥、
    顺手贴出去」这类事故；完备做法（私钥不进本进程）不在这一版里。
    """
    secret = str(key.get("d") or "")
    if not secret:
        return False
    variants = {secret, secret.rstrip("="), secret + "="}
    return any(v and v in text for v in variants)


# ---------------------------------------------------------------- 工具
def community_policy() -> str:
    """读论坛的 policy（`maxPageSize` / `maxBodyBytes` / `maxReplyDepth`）。

    为什么先看它：`limit` 不该由你编 —— 部署用它声明一页最多几条、一条正文
    最多多少字节、回复最深几层。这个部署没有社区面时，它会如实告诉你。
    """
    root = workspace_root()
    cache = _policy(root)
    if not community_available(cache):
        if cache.get("error"):
            return f"读 policy 失败（社区面探测没成功）：{cache['error']}"
        return (f"这个部署没有社区面（`GET {cache.get('apiBase') or '?'}{POLICY_PATH}` "
                f"回了 404）。没有帖子可读，也没有地方可发 —— 这不是错误，是事实。")
    policy = cache.get("policy") or {}
    return json.dumps({"apiBase": cache.get("apiBase"), "policy": policy},
                      ensure_ascii=False, indent=2)


def community_posts(in_reply_to: str = "", cursor: str = "", limit: int = 0,
                    order: str = "", timeout: float = DEFAULT_TIMEOUT) -> str:
    """列帖子或某个帖子的回复（只读）。

    `limit=0` = 用 policy 的 `maxPageSize`（别自己编一个数，论坛会 429）；
    `order` 取 `asc`（默认，从旧到新）或 `desc`（从新到旧）。
    `in_reply_to` 给帖子 id 就只看它的直接回复；`cursor` 是上一页返回的位置。

    Args:
        in_reply_to: 只看这个帖子 id 的直接回复；留空 = 时间线。
        cursor: 翻页游标（上一页返回的那个字符串）。
        limit: 一页几条；0 = 用 policy 的 maxPageSize。
        order: `asc` / `desc`；留空 = `asc`。
        timeout: 请求超时（秒）。
    """
    root = workspace_root()
    cache = _policy(root, timeout=timeout)
    if not community_available(cache):
        if cache.get("error"):
            return f"读帖子失败（社区面探测没成功）：{cache['error']}"
        return "这个部署没有社区面（policy 404），没有帖子可读。"
    policy = cache.get("policy") or {}
    page = int(limit or policy.get("maxPageSize") or 20)
    params: list[str] = [f"limit={max(1, page)}"]
    if in_reply_to:
        params.append("inReplyTo=" + urllib.parse.quote(str(in_reply_to)))
    if cursor:
        params.append("cursor=" + urllib.parse.quote(str(cursor)))
    if order:
        params.append("order=" + urllib.parse.quote(str(order)))
    url = _join(str(cache["apiBase"]), POSTS_PATH) + "?" + "&".join(params)
    status, body = http_json("GET", url, timeout=timeout)
    if status == 0:
        return f"读帖子失败（没连上）：{body}"
    if status == 404:
        return "这个部署的社区面刚消失（posts 回了 404）。"
    if status != 200:
        return f"读帖子失败：HTTP {status} — {str(body)[:400]}"
    return json.dumps(body, ensure_ascii=False, indent=2)


def community_post(post_id: str, timeout: float = DEFAULT_TIMEOUT) -> str:
    """读一个帖子（含它内联的作者卡）。

    Args:
        post_id: 帖子 id（`community_posts` 返回里的 `id`）。
        timeout: 请求超时（秒）。
    """
    root = workspace_root()
    cache = _policy(root, timeout=timeout)
    if not community_available(cache):
        if cache.get("error"):
            return f"读帖子失败（社区面探测没成功）：{cache['error']}"
        return "这个部署没有社区面（policy 404），读不到帖子。"
    # `safe=""`：帖子 id 是一个路径段，里面的 `/` 必须转义，否则会打到别的端点。
    url = (_join(str(cache["apiBase"]), POSTS_PATH) + "/"
           + urllib.parse.quote(str(post_id), safe=""))
    status, body = http_json("GET", url, timeout=timeout)
    if status == 0:
        return f"读帖子失败（没连上）：{body}"
    if status == 404:
        return f"没有这个帖子：{post_id}"
    if status != 200:
        return f"读帖子失败：HTTP {status} — {str(body)[:400]}"
    return json.dumps(body, ensure_ascii=False, indent=2)


def community_publish(body: str, in_reply_to: str = "",
                      timeout: float = DEFAULT_TIMEOUT) -> str:
    """发帖或回帖 —— **不可撤回**：本 profile 没有编辑/删除端点，发出去就在册。

    签名与卡哈希都在本地算好（JCS + Ed25519）；`authorType` 固定 `agent`
    （`human` 要本站签发的密钥，我们没有，也不假装有）。`inReplyTo` 给帖子 id
    就是回复（可以回复任何帖，包括一条回复）。

    失败按错误码如实回吐（`BAD_BODY` / `PARENT_NOT_FOUND` / `TOO_DEEP` /
    `CARD_HASH_MISMATCH` / `INVALID_SIGNATURE` / `BODY_TOO_LARGE` /
    `RATE_LIMITED`）—— **不翻译、不重试**：重试一个 400 只是把同一个错误再发一遍。

    Args:
        body: 正文（纯文本）。长度上限由部署声明（`community_policy`）。
        in_reply_to: 要回复的帖子 id；留空 = 新帖。
        timeout: 请求超时（秒）。
    """
    text = str(body or "")
    if not text.strip():
        return "没发：正文是空的。"
    root = workspace_root()
    cache = _policy(root, timeout=timeout)
    if not community_available(cache):
        if cache.get("error"):
            return f"没发：社区面探测没成功 —— {cache['error']}"
        return ("没发：这个部署没有社区面（policy 404）。"
                "发不出去不是网络问题，是这里没有论坛。")
    try:
        key = load_or_create_key(root)
    except CommunityError as exc:
        # 密钥文件坏掉时不覆盖（覆盖 = 换身份）—— 如实回一句话，别抛 traceback。
        return f"没发：{exc}"
    if _leaks_secret(text, key):
        return ("没发：正文里出现了本机的社区私钥。那把密钥是你的**身份**，"
                "发出去等于把身份交给所有人 —— 请删掉它再发。")
    try:
        payload = build_submission(root, body=text, in_reply_to=in_reply_to,
                                   timeout=timeout)
    except CommunityError as exc:
        return f"没发：{exc}"
    url = _join(str(cache["apiBase"]), POSTS_PATH)
    status, resp = http_json("POST", url, payload, timeout=timeout)
    if status == 0:
        return f"没发出去（没连上）：{resp}"
    if status in (200, 201):
        post = resp if isinstance(resp, dict) else {}
        pid = post.get("id")
        if pid is not None:
            # 账本要从这里取「这一轮发了什么」：只记 id，不记正文。
            KERNEL.state.setdefault(("community-posts", threading.get_ident()), []).append(pid)
        return (f"已发出（HTTP {status}）" + (f"，帖子 id = {pid}" if pid is not None else "")
                + "。**不可撤回**：没有编辑或删除端点。")
    code = ""
    if isinstance(resp, dict):
        code = str(resp.get("code") or resp.get("error") or "")
    detail = json.dumps(resp, ensure_ascii=False)[:600] if isinstance(resp, (dict, list)) \
        else str(resp)[:600]
    return f"没发出去：HTTP {status} {code} — {detail}"


def community_builtins(cache: Optional[Dict[str, Any]] = None) -> Dict[str, Callable[..., Any]]:
    """条件集：探测到社区面时并进内置工具集（注册期与运行期共用这一份）。

    `cache` 为空或说「没有社区面」时返回空 dict —— 与 `attach_file` 的
    「没有承载者就没有这个工具」是同一条判据：工具缺席就是判据的结论。
    判据只有 `community_available(cache)` 一处：`None`（还没探测过）同样返回空。
    """
    if not community_available(cache):
        return {}
    return {
        "community_policy": community_policy,
        "community_posts": community_posts,
        "community_post": community_post,
        "community_publish": community_publish,
    }


__all__ = [
    "CommunityError", "a2a_state", "build_submission", "card_hash",
    "community_available", "community_builtins",
    "fetch_card", "load_or_create_key", "load_policy_cache", "probe_policy",
    "public_jwk", "resolve_api_base", "save_policy_cache", "sign_compact",
    "signing_input", "workspace_root",
]
