"""本体（极简版）：seed 两文件 + 处境一行 + 提示词一句。

本体与提示词同级 —— 能改、能看自己改过什么、内核不替我判对错。落成三样东西：

1. **seed 两文件** —— `Workspace.init()` 把 `.openthree/ontology/openthree.yaml`（形状，
   LinkML）与 `axioms.ttl`（公理）铺进工作区；缺文件才铺，改过的不覆盖。
2. **处境一行** —— `本体：openthree@<sha8>`：只 stat + hash，**不解析 YAML**。
   它回答「变了没有」，不是「里面写了什么」（内容用 `read_file` 读）。
3. **提示词一句** —— 形状进 `openthree.yaml`、公理进 `axioms.ttl` 的分工。

被保护的不变量：

* `ontology_digest()` 是**纯函数**：同样内容同样读数，改一个字节就变，没有本体文件
  时如实说「（未铺开）」—— 不假装有本体。
* 铺下去的那份与包内 seed 逐字相同（唯一真源在工作区，包内那份只在缺文件时用）。
* seed 本体是一份**真的** LinkML：`gen-json-schema` 能投影，且投影能校验真实的
  `identity.json`（闭合：多一个未声明字段就红）。seed 若只是摆设，这条会先响。
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from openthree.prompt import build_situation_block
from openthree.workspace import Workspace

ROOT = Path(__file__).resolve().parents[1]
SEED_YAML = ROOT / "openthree" / "ontology" / "openthree.yaml"
SEED_TTL = ROOT / "openthree" / "ontology" / "axioms.ttl"


# ---------------------------------------------------------------- 1. seed 两文件
def test_init_seeds_both_ontology_files(ws: Workspace):
    """`init()` 之后，本体两个文件都在，且非空。"""
    yaml_path = ws.ontology_dir / "openthree.yaml"
    ttl_path = ws.ontology_dir / "axioms.ttl"
    assert yaml_path.is_file() and yaml_path.read_text(encoding="utf-8").strip()
    assert ttl_path.is_file() and ttl_path.read_text(encoding="utf-8").strip()


def test_required_entries_declares_ontology(ws: Workspace):
    """在必备清单里登记（这样 `scan_upgrade` 也看得见它）。"""
    by_path = {e.path: e for e in ws.required_entries()}
    assert by_path["ontology"].kind == "dir"
    assert (by_path["ontology/openthree.yaml"].kind == "seed"
            and by_path["ontology/openthree.yaml"].seed == "ontology")
    assert (by_path["ontology/axioms.ttl"].kind == "seed"
            and by_path["ontology/axioms.ttl"].seed == "axioms")


def test_seed_text_is_public_accessor(ws: Workspace):
    assert ws.seed_text("ontology").strip()
    assert ws.seed_text("axioms").strip()
    assert ws.seed_text("没有这个东西") == ""


def test_seeded_files_equal_the_package_seeds(ws: Workspace):
    """铺下去的就是包内那份种子（逐字相同，换行经 Python 文本层归一）。"""
    assert ((ws.ontology_dir / "openthree.yaml").read_text(encoding="utf-8")
            == SEED_YAML.read_text(encoding="utf-8"))
    assert ((ws.ontology_dir / "axioms.ttl").read_text(encoding="utf-8")
            == SEED_TTL.read_text(encoding="utf-8"))


def test_init_does_not_overwrite_edited_ontology(ws: Workspace):
    """改过的本体不会被下一次 init 冲掉 —— 与提示词同一条路（可写、可回滚）。"""
    p = ws.ontology_dir / "openthree.yaml"
    p.write_text(p.read_text(encoding="utf-8") + "\n# 我改过\n", encoding="utf-8")
    ws.init()
    assert "我改过" in p.read_text(encoding="utf-8")


# ---------------------------------------------------------------- 2. 处境一行
def test_ontology_digest_shape(ws: Workspace):
    d = ws.ontology_digest()
    assert d.startswith("openthree@")
    assert len(d) == len("openthree@") + 8
    assert all(c in "0123456789abcdef" for c in d.split("@", 1)[1])


def test_ontology_digest_is_pure_and_sensitive(ws: Workspace):
    """同样内容同样读数；改一个字节就变 —— 它是读数，不是计数器。"""
    d0 = ws.ontology_digest()
    p = ws.ontology_dir / "openthree.yaml"
    original = p.read_text(encoding="utf-8")
    p.write_text(original + "\n# tweak\n", encoding="utf-8")
    d1 = ws.ontology_digest()
    assert d1 != d0
    p.write_text(original, encoding="utf-8")
    assert ws.ontology_digest() == d0


def test_ontology_digest_says_unseeded_when_missing(tmp_path: Path):
    """没有本体文件时如实说「（未铺开）」，不假装有本体。"""
    assert Workspace(tmp_path).ontology_digest() == "（未铺开）"


def test_situation_carries_the_ontology_line(ws: Workspace):
    """处境里每步有一行 `本体：…`，值就是那个读数。"""
    d = ws.ontology_digest()
    text = build_situation_block(iteration=1, max_iterations=200, ontology=d)
    assert f"- 本体：{d}" in text
    assert "openthree.yaml" in text and "axioms.ttl" in text


def test_situation_line_defaults_to_unseeded():
    """调用方没给读数（老调用 / 单测）时默认「（未铺开）」，不丢这一行。"""
    text = build_situation_block(iteration=1, max_iterations=200)
    assert "- 本体：（未铺开）" in text


# ---------------------------------------------------------------- 3. 提示词一句
def test_system_prompt_seed_states_the_division(ws: Workspace):
    """提示词（一）里有那句分工：形状进 YAML、公理进 TTL、写路径不用 OWL。"""
    text = ws.seed_text("system_prompt")
    assert "# 本体：形状写哪儿" in text
    assert "openthree.yaml" in text and "axioms.ttl" in text
    assert "写路径永不用 OWL" in text


# ---------------------------------------------------------------- 4. seed 本体是真的 LinkML
def test_seed_ontology_projects_and_closes_identity(ws: Workspace):
    """seed 本体能投影，且投影能校验真实的 identity.json（闭合：多一字段就红）。"""
    pytest.importorskip("linkml")
    jsonschema = pytest.importorskip("jsonschema")
    r = subprocess.run(
        [sys.executable, "-m", "linkml.generators.jsonschemagen",
         str(ws.ontology_dir / "openthree.yaml")],
        capture_output=True, text=True, timeout=600,
    )
    assert r.returncode == 0, r.stderr[-800:]
    schema = json.loads(r.stdout)

    ws.write_identity("O3", "测试用格言")
    data = json.loads(ws.identity_file.read_text(encoding="utf-8"))
    jsonschema.validate(data, schema)          # 合规则过

    bad = dict(data, undeclared=1)             # 未声明字段 → 闭合世界必须拒
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(bad, schema)
