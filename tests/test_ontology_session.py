"""本体层的第一道守卫：LinkML 真源 → JSON Schema 投影 → 数据闭合校验。

被保护的不变量：

1. **投影是源的纯函数** —— 入库的 `projections/o3-session.schema.json` 必须与
   从 `o3-session.yaml` 重新生成的结果相等。直接改生成物 = 第二份真源。
2. **闭合世界** —— 一份合规的 session 记录通过；未声明字段 / 枚举越界 / 缺必填 /
   类型错 / 跨字段矛盾这五类故障被抓住，且报错**指名 slot**。
3. **约束来自 schema，不是硬编码** —— 从 YAML 删掉 `status` 的枚举后重新生成，
   枚举越界那条故障必须漏过。没有这条，「由 linkml 驱动」只是一句自我描述。
"""
import copy
import json
import pathlib
import subprocess
import sys

import jsonschema
import pytest

pytest.importorskip("linkml")

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCHEMA_YAML = ROOT / "openthree" / "ontology" / "o3-session.yaml"
PROJECTION = ROOT / "openthree" / "ontology" / "projections" / "o3-session.schema.json"

VALID = {
    "session_id": "session-20261228-155244-28528-19",
    "model": "deepseek-v4.1-flash",
    "status": "done",
    "started_at": "2026-12-28T15:52:44.462",
    "ended_at": "2026-12-28T15:53:00.000",
    "user_input": "hi",
    "answer": "ok",
    "stats": {
        "events": 3,
        "steps": 1,
        "by_kind": {"llm": 1, "tool": 1, "finish": 1},
        "tool_calls": 1,
        "llm_calls": 1,
        "evolutions": 0,
        "tool_time_ms": 12.5,
        "llm_time_ms": 100.0,
    },
    "steps": [{"step": 0, "started_ts": "2026-12-28T15:52:44.462", "events": []}],
    "events": [],
}


def _gen(schema_path: pathlib.Path) -> dict:
    """用 linkml 的 gen-json-schema 生成投影（子进程，避免污染本进程状态）。"""
    r = subprocess.run(
        [sys.executable, "-m", "linkml.generators.jsonschemagen", str(schema_path)],
        capture_output=True, text=True, timeout=600,
    )
    assert r.returncode == 0, r.stderr[-800:]
    return json.loads(r.stdout)


def _errors(schema: dict, data: dict) -> list[str]:
    """摊平校验错误 —— anyOf 的外层消息是整份实例的 repr，slot 名在 context 里。"""
    out: list[str] = []
    for e in jsonschema.Draft201909Validator(schema).iter_errors(data):
        path = "/".join(str(p) for p in e.absolute_path) or "(root)"
        out.append(f"{path}: {e.message[:140]}")
        for se in e.context or []:
            spath = "/".join(str(p) for p in se.absolute_path) or "(root)"
            out.append(f"  └ {spath}: {se.message[:140]}")
    return out


@pytest.fixture(scope="module")
def schema() -> dict:
    return json.loads(PROJECTION.read_text(encoding="utf-8"))


def test_projection_is_generated_from_yaml():
    """入库投影 == 重新生成的结果（改 YAML 忘了重新生成 → 这条红）。"""
    assert _gen(SCHEMA_YAML) == json.loads(PROJECTION.read_text(encoding="utf-8"))


def test_valid_record_passes(schema):
    assert _errors(schema, VALID) == []


def test_running_record_with_nulls_passes(schema):
    """running 的场次 ended_at / answer 都是 null —— 闭合 schema 必须放行。"""
    rec = copy.deepcopy(VALID)
    rec.update({"status": "running", "ended_at": None, "answer": None})
    assert _errors(schema, rec) == []


def _mutate(mutator) -> dict:
    rec = copy.deepcopy(VALID)
    mutator(rec)
    return rec


FAULTS = {
    "未声明字段": (_mutate(lambda r: r.update({"zzz_undeclared": 1})), "zzz_undeclared"),
    "枚举越界": (_mutate(lambda r: r.update({"status": "zzz"})), "status"),
    "缺必填": (_mutate(lambda r: r.pop("session_id")), "session_id"),
    "类型错": (_mutate(lambda r: r.update({"steps": "not-a-list"})), "steps"),
    "跨字段": (_mutate(lambda r: r.update({"status": "done", "ended_at": None})), "ended_at"),
}


@pytest.mark.parametrize("name", list(FAULTS))
def test_fault_is_caught_and_names_the_slot(schema, name):
    data, slot = FAULTS[name]
    errs = _errors(schema, data)
    assert errs, f"{name} 应该被抓住"
    assert any(slot in e for e in errs), f"{name} 的报错没指名 {slot}: {errs[:3]}"


def test_removing_a_constraint_lets_that_fault_through(tmp_path):
    """反证：删掉 status 的枚举 → 枚举越界那条故障必须漏过（检查真的来自 schema）。"""
    import yaml

    doc = yaml.safe_load(SCHEMA_YAML.read_text(encoding="utf-8"))
    doc["slots"]["status"]["range"] = "string"
    tmp = tmp_path / "o3-session.yaml"
    tmp.write_text(yaml.safe_dump(doc, allow_unicode=True), encoding="utf-8")

    data, _slot = FAULTS["枚举越界"]
    assert _errors(_gen(tmp), data) == []
