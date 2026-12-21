"""闲时（`wander`）与社区工具：判据的回归断言。

这里守的几条不变量，都是「改一行就会静默错」的那种：

* **无任务回合**（`reuse_task=False`）不把磁盘上的旧任务冒充成本轮输入，
  但**照常入档** —— 档案每行 `user == ""`，且没有一行等于那条旧任务。
* **`autonomous=True`** 只在 system 末尾追加一句；诊断视图与真正发出的
  system 仍逐字节相等（既有那条不变量在新模式下也要成立）。
* **加密实现**以 RFC 固定向量为准 —— 自签自验不算证据（两边一起错也全绿）。
* **社区工具**由「缓存说有没有论坛」决定，不由开关决定。
* **锁**（`OPENTHREE_LIMITS_LOCK`）生效 ⇒ 闲时不启用（而不是回落到默认 true）。
"""
from __future__ import annotations

import hashlib
import http.server
import json
import threading
from datetime import datetime

import pytest

from openthree import _ed25519, _jcs, community, wander
from openthree.builtins import community_builtins, installed_builtins
from openthree.prompt import (AUTONOMOUS_NOTE, AUTONOMOUS_WORLD_CLAUSE,
                              build_runtime_block, build_system_block)
from openthree.runtime import Runtime


# ---------------------------------------------------------------- 假模型
class _FinishLLM:
    """一次就 finish，并记下每一步收到的 messages。"""

    def __init__(self, cfg, answer="搞定"):
        self.config = cfg
        self.answer = answer
        self.calls = []

    def chat(self, messages, tools=None, tool_choice="auto", **kwargs):
        self.calls.append(messages)
        msg = {"role": "assistant", "content": "",
               "tool_calls": [{"id": "c", "type": "function",
                               "function": {"name": "finish",
                                            "arguments": json.dumps({"answer": self.answer})}}]}
        return {"message": msg, "usage": {"prompt_tokens": 1, "completion_tokens": 1},
                "elapsed_ms": 0.0, "raw_request": {"messages": []},
                "raw_response": {"choices": [{"message": msg}]}, "error": None}


def _rt(tmp_path, llm_cls=_FinishLLM) -> Runtime:
    rt = Runtime(tmp_path, quiet=True, heartbeat=0)
    rt.config.api_key = rt.config.base_url = "stub"
    rt.config.model = "stub-model"
    rt.llm = llm_cls(rt.config)
    return rt


# ---------------------------------------------------------------- 加密向量
def test_jcs_rfc8785_appendix_b():
    """RFC 8785 Appendix B 的规范化示例（含数字边界与转义）。"""
    sample = {
        "numbers": [333333333.33333329, 1e30, 4.50, 2e-3,
                    0.000000000000000000000000001],
        "string": "\u20ac$\u000f\nA'B\"\\\\\"/",
        "literals": [None, True, False],
    }
    want = ('{"literals":[null,true,false],"numbers":[333333333.3333333,1e+30,4.5,'
            '0.002,1e-27],"string":"\u20ac$\\u000f\\nA\'B\\"\\\\\\\\\\"/"}')
    assert _jcs.canonical(sample) == want


def test_jcs_key_order_is_utf16():
    """键按 UTF-16 码元排序：星平面字符（代理对）排在 U+E000 之前。"""
    assert _jcs.canonical({"\ue000": 1, "\U00010000": 2}) == \
        '{"\U00010000":2,"\ue000":1}'


@pytest.mark.parametrize("sk,pk,msg,sig", [
    ("9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60",
     "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a", "",
     "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e06522490155"
     "5fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b"),
    ("4ccd089b28ff96da9db6c346ec114e0f5b8a319f35aba624da8cf6ed4fb8a6fb",
     "3d4017c3e843895a92b70aa74d1b7ebc9c982ccf2ec4968cc0cd55f12af4660c", "72",
     "92a009a9f0d4cab8720e820b5f642540a2b27b5416503f8fb3762223ebdb69da"
     "085ac1e43e15996e458f3613d0f11d8c387b2eaeb4302aeeb00d291612bb0c00"),
    ("c5aa8df43f9f837bedb7442f31dcb7b166d38535076f094b85ce3a2e0b4458f7",
     "fc51cd8e6218a1a38da47ed00230f0580816ed13ba3303ac5deb911548908025", "af82",
     "6291d657deec24024827e69c3abe01a30ce548a284743a445e3680d7db5ac3ac"
     "18ff9b538d16f290ae67f760984dc6594a7c15e9716ed28dc027beceea1ec40a"),
])
def test_ed25519_rfc8032_vectors(sk, pk, msg, sig):
    """RFC 8032 §7.1 的固定向量 —— **自签自验不算通过**。"""
    seed = bytes.fromhex(sk)
    assert _ed25519.public_key(seed).hex() == pk
    assert _ed25519.sign(seed, bytes.fromhex(msg)).hex() == sig


# ---------------------------------------------------------------- 无任务回合
def test_no_task_round_says_empty_and_archives(tmp_path):
    """命令位「（空）」、真源不被覆盖、档案照常增加且记的是空。"""
    rt = _rt(tmp_path)
    ws = rt.ws
    old_task = "旧任务：整理 README"
    ws.submit(old_task)
    before = (ws.dir / "prompts" / "current-task.json").read_text(encoding="utf-8")
    turns_before = len(ws.read_turns())

    doc = rt.run(None, reuse_task=False, session=False, autonomous=True, rounds=1)

    assert doc["status"] == "wander"
    sent = rt.llm.calls[0]
    body = "\n".join(str(m.get("content") or "") for m in sent)
    assert "（空）" in body
    assert old_task not in body
    # 真源没被覆盖：下一次正常任务仍看得见它
    assert (ws.dir / "prompts" / "current-task.json").read_text(
        encoding="utf-8") == before
    # 档案照常写：恰好多 rounds_run 行，每行 user 为空、answer 非空
    turns = ws.read_turns()
    assert len(turns) == turns_before + int(doc.get("rounds_run") or 1)
    new = turns[turns_before:]
    assert all(str(t.get("user") or "") == "" for t in new)
    assert all(str(t.get("answer") or "").strip() for t in new)
    assert all(str(t.get("user") or "") != old_task for t in new)


def test_no_task_round_does_not_touch_ambient_session(tmp_path):
    """`-d` 的会话是活的：闲时这一场既不播种人话，也不把自己写进会话。"""
    rt = _rt(tmp_path)
    rt.begin_session()
    rt._session_turns.append({"user": "人说的话", "answer": "人的答复"})

    rt.run(None, reuse_task=False, session=False, autonomous=True, rounds=1)

    assert rt._session_active is True
    assert [t["user"] for t in rt._session_turns] == ["人说的话"]
    body = "\n".join(str(m.get("content") or "") for m in rt.llm.calls[0])
    assert "人说的话" not in body, "闲时回合不该吃进调用方会话里的人话"


def test_normal_round_still_reuses_task(tmp_path):
    """`reuse_task` 默认值不变：无输入仍沿用磁盘上的当前任务。"""
    rt = _rt(tmp_path)
    rt.ws.submit("要干的事：写测试")
    doc = rt.run(None, rounds=1)
    assert doc["status"] == "done"
    body = "\n".join(str(m.get("content") or "") for m in rt.llm.calls[0])
    assert "要干的事：写测试" in body


# ---------------------------------------------------------------- autonomous 穿线
def test_autonomous_note_only_at_tail(tmp_path):
    rt = _rt(tmp_path)
    base = build_system_block(rt.ws, rt.registry, model="m")
    auto = build_system_block(rt.ws, rt.registry, model="m", autonomous=True)
    assert auto == base + "\n\n" + AUTONOMOUS_NOTE


def test_autonomous_world_clause_only_when_community_exists(tmp_path):
    """「逛不逛论坛」只在该能力真的在时出现 —— 判据是注册表，不是第二份缓存。

    三半都要守：没有世界时那一句**逐字节**就是原句（不写就是零）；
    有世界时多出来的只有列举里的那一项（同一句、同一位置）；
    人来的回合两样都看不到（与 `AUTONOMOUS_NOTE` 同一条按回合的判据）。
    """
    rt = _rt(tmp_path)
    auto = build_system_block(rt.ws, rt.registry, model="m", autonomous=True)
    assert auto.endswith(AUTONOMOUS_NOTE)
    assert AUTONOMOUS_WORLD_CLAUSE not in auto

    for name, fn in community_builtins(
            {"community": True, "apiBase": "http://x"}).items():
        rt.registry.register_builtin(name, fn)

    auto2 = build_system_block(rt.ws, rt.registry, model="m", autonomous=True)
    # 只比末尾那句：工具数那一行与 digest 也变了，那是工具真的装上了的证据。
    tail = auto2[auto2.rindex("**此刻是你的自主时间**"):]
    assert tail == AUTONOMOUS_NOTE.replace(
        "、什么时候收", AUTONOMOUS_WORLD_CLAUSE + "、什么时候收")
    plain = build_system_block(rt.ws, rt.registry, model="m")
    assert AUTONOMOUS_WORLD_CLAUSE not in plain



def test_autonomous_system_seen_is_sent(tmp_path):
    """`True` 下诊断视图与真正发出的 system 仍逐字节相等。"""
    rt = _rt(tmp_path)
    rt.run(None, reuse_task=False, session=False, autonomous=True, rounds=1)
    sent = rt.llm.calls[0][0]["content"]
    assert sent.endswith(AUTONOMOUS_NOTE)
    view = build_runtime_block(rt.ws, rt.registry, model="stub-model",
                               iteration=1, max_iterations=200, autonomous=True)
    assert view.startswith(sent)


# ---------------------------------------------------------------- 社区工具门控
def test_community_tools_gated_by_cache():
    assert "community_publish" not in installed_builtins()
    assert "community_publish" not in installed_builtins(
        community={"community": False})
    tools = installed_builtins(community={"community": True, "apiBase": "http://x"})
    assert {"community_policy", "community_posts", "community_post",
            "community_publish"} <= set(tools)


# ---------------------------------------------------------------- 时刻表与锁
def test_wander_config_defaults_and_lock(tmp_path, monkeypatch):
    cfg = wander.read_config(tmp_path)
    assert cfg["enabled"] is True
    assert cfg["at"] == [(12, 0), (0, 0)]

    (tmp_path / "limits.json").write_text(
        json.dumps({"wander": {"enabled": True, "at": ["07:30"]}}), encoding="utf-8")
    assert wander.read_config(tmp_path)["at"] == [(7, 30)]

    monkeypatch.setenv("OPENTHREE_LIMITS_LOCK", "1")
    assert wander.read_config(tmp_path)["enabled"] is False, \
        "锁生效时闲时必须不启用 —— 回落到默认 true 等于锁把自主花钱打开了"


def test_next_fire_picks_earliest_today_or_tomorrow():
    at = wander._parse_at(["12:00", "00:00"])
    nxt, secs = wander.WanderLoop._next_fire(datetime(2026, 12, 16, 11, 0), at)
    assert nxt == datetime(2026, 12, 16, 12, 0) and secs == 3600
    nxt, _ = wander.WanderLoop._next_fire(datetime(2026, 12, 16, 13, 0), at)
    assert nxt == datetime(2026, 12, 17, 0, 0)


def _today_ledger(tmp_path) -> str:
    today = datetime.now().strftime("%Y-%m-%d")
    path = tmp_path / "wander" / f"{today}.md"
    return path.read_text(encoding="utf-8") if path.exists() else ""


def test_attempt_skips_when_no_community_and_releases_lock(tmp_path, monkeypatch):
    """policy 404 ⇒ 记 `no-community`，且运行锁必须还回去（否则闲时被永久静音）。"""
    class _Bridge:
        busy = False

    monkeypatch.setattr(community, "probe_policy",
                        lambda *a, **k: {"community": False, "apiBase": "http://x"})
    loop = wander.WanderLoop(object(), _Bridge())
    loop._attempt(tmp_path, datetime.now().replace(hour=12, minute=0))

    assert "no-community" in _today_ledger(tmp_path)
    assert loop.running is False, "锁没还回去，此后每个点都会记 missed（locked）"


def test_attempt_skips_when_busy(tmp_path):
    """到点正在干活：直接跳过（不等待、不补跑），锁同样要还回去。"""
    class _Bridge:
        busy = True

    loop = wander.WanderLoop(object(), _Bridge())
    loop._attempt(tmp_path, datetime.now().replace(hour=12, minute=0))
    assert "missed（busy" in _today_ledger(tmp_path)
    assert loop.running is False


def test_started_late_is_recorded_not_caught_up(tmp_path):
    """启动前已经过去的点：记 `missed`，**不补跑**（补一次 = 那天变成三次）。"""
    class _Bridge:
        busy = False

    loop = wander.WanderLoop(object(), _Bridge())
    loop._mark_started_late(tmp_path)
    now = datetime.now()
    today = now.strftime("%Y-%m-%d")
    at = wander.read_config(tmp_path)["at"]
    passed, upcoming = [], []
    for h, m in at:
        key = f"{h:02d}:{m:02d}"
        when = now.replace(hour=h, minute=m, second=0, microsecond=0)
        (passed if when <= now else upcoming).append(key)
    ledger = (tmp_path / "wander" / f"{today}.md").read_text(encoding="utf-8")
    state = json.loads((tmp_path / "wander" / "state.json").read_text(encoding="utf-8"))
    assert set(passed) <= set(state["fired"])
    assert all(k not in state["fired"] for k in upcoming)
    assert ledger.count("started-late") == len(passed)


# ---------------------------------------------------------------- 发帖签名
class _CardHandler(http.server.BaseHTTPRequestHandler):
    card = {"name": "x", "url": "http://127.0.0.1/a2a", "version": "1.0",
            "capabilities": {}, "defaultInputModes": ["text/plain"],
            "defaultOutputModes": ["text/plain"], "skills": []}

    def do_GET(self):                       # noqa: N802 - BaseHTTPRequestHandler 约定
        body = json.dumps(self.card).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):            # 别把测试输出刷满
        pass


@pytest.fixture
def card_server():
    server = http.server.HTTPServer(("127.0.0.1", 0), _CardHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server.server_address[1]
    finally:
        server.shutdown()
        server.server_close()


def test_build_submission_signs_jcs_payload(tmp_path, card_server, monkeypatch):
    """卡从回环取、`cardHash` 与签名输入逐字节按 C9/C12 组装。"""
    (tmp_path / "channels").mkdir(parents=True, exist_ok=True)
    (tmp_path / "channels" / "a2a.json").write_text(
        json.dumps({"last_port": card_server}), encoding="utf-8")

    sub = community.build_submission(tmp_path, body="hello", in_reply_to="")

    card = _CardHandler.card
    assert sub["card"] == card
    assert sub["cardHash"] == "sha256:" + hashlib.sha256(
        _jcs.canonical_bytes(card)).hexdigest()
    head, payload, sig = sub["sig"].split(".")
    assert json.loads(community._b64u_decode(head)) == {"alg": "EdDSA"}
    decoded = json.loads(community._b64u_decode(payload))
    assert decoded == {
        "context": "adp-community/v0", "authorType": "agent",
        "authorKey": sub["authorKey"], "cardHash": sub["cardHash"],
        "createdAt": sub["createdAt"], "body": "hello", "inReplyTo": None,
    }
    assert len(community._b64u_decode(sig)) == 64
    # C13：被签名的就是 payload 段承载的那串 JCS 字节，header 段不参与签名。
    # 按 RFC 7515 的 ASCII `header.payload` 签出来的 JWS 格式完全合法、payload 段也对，
    # 但验签方在 payload 字节上验，就会判 INVALID_SIGNATURE —— 这条断言钉的就是
    # 「签的是哪串字节」，因为格式错误在这里看不出来。
    key = community.load_or_create_key(tmp_path)
    seed = community._b64u_decode(key["d"])
    jcs = _jcs.canonical_bytes(decoded)
    assert community._b64u_decode(payload) == jcs
    assert community._b64u_decode(sig) == _ed25519.sign(seed, jcs)
    # 密钥落盘且永不覆盖
    key = community.load_or_create_key(tmp_path)
    assert key["d"] and key["x"]
    assert community.load_or_create_key(tmp_path) == key


def test_publish_refuses_to_leak_private_key(tmp_path, monkeypatch):
    """正文里出现私钥 `d` ⇒ 不发请求，直接拒绝。"""
    monkeypatch.setattr(community, "_policy", lambda *a, **k: {
        "community": True, "apiBase": "http://127.0.0.1:1"})
    key = community.load_or_create_key(tmp_path)
    monkeypatch.setattr(community, "workspace_root", lambda *a, **k: tmp_path)
    sent = []
    monkeypatch.setattr(community, "http_json",
                        lambda *a, **k: sent.append(a) or (201, {"id": 1}))
    out = community.community_publish("看看这个 " + key["d"])
    assert "私钥" in out
    assert not sent, "命中私钥时不该再发任何请求"
