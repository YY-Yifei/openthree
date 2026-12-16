"""RFC 8785 JSON Canonicalization Scheme（JCS）—— 只够算 `cardHash` 与签名输入。

为什么自己写：`community/v0` 的 `cardHash` 与帖子的签名输入都按 JCS 规范化
（`docs/profile.md` C9/C12），而主依赖只有 PyYAML + json_repair。为一次
「把一段 JSON 排成唯一字节」引入 `rfc8785` 之类的包，与「极简」相悖。

**边界**：只实现**规范化**（序列化），不实现解析。输入必须是已经解好的
Python 值（dict / list / str / int / float / bool / None）—— 因为调用方总是
从 `json.loads` 或内存里的 dict 出发，多一层解析只会多一种失败方式。

数字按 ECMAScript `Number::toString` 的规则输出（RFC 8785 §3.2.2.3）：整数
直接写十进制；其余取**最短往返**数字串，再按规范在定点与科学计数法之间选择。
`NaN` / `Infinity` 直接拒绝（JSON 里本来就没有它们）。

对象键按 **UTF-16 码元**排序（RFC 8785 §3.2.3）—— 不是 Python 默认的码点序：
两者只在星平面字符（U+10000 以上）上与基本多文种平面字符比较时不同，
但「只在某些字符上不同」正是那种要靠测试向量才发现的错。
"""
from __future__ import annotations

import math
from decimal import Decimal
from typing import Any


class JcsError(ValueError):
    """输入无法规范化（非有限浮点、非字符串键、不支持的类型）。"""


def canonical(value: Any) -> str:
    """把值序列化成 JCS 文本（UTF-8 编码前的样子）。

    Args:
        value: 已解析的 JSON 值（dict / list / str / int / float / bool / None）。

    Returns:
        JCS 规范化后的 JSON 文本（无空白、键按 UTF-16 排序）。

    Raises:
        JcsError: 值里出现无法规范化的东西（NaN / Infinity / 非字符串键 / 未知类型）。
    """
    out: list[str] = []
    _write(value, out)
    return "".join(out)


def canonical_bytes(value: Any) -> bytes:
    """JCS 文本的 UTF-8 字节 —— 哈希与签名输入用的就是这些字节。"""
    return canonical(value).encode("utf-8")


def _write(value: Any, out: list[str]) -> None:
    if value is None:
        out.append("null")
        return
    if value is True:
        out.append("true")
        return
    if value is False:
        out.append("false")
        return
    if isinstance(value, str):
        out.append(_string(value))
        return
    if isinstance(value, int):          # bool 已在上面拦掉（bool 是 int 的子类）
        out.append(str(value))
        return
    if isinstance(value, float):
        out.append(_number(value))
        return
    if isinstance(value, (list, tuple)):
        out.append("[")
        for i, item in enumerate(value):
            if i:
                out.append(",")
            _write(item, out)
        out.append("]")
        return
    if isinstance(value, dict):
        out.append("{")
        for key in value:
            if not isinstance(key, str):
                raise JcsError(f"对象键必须是字符串：{key!r}")
        for i, key in enumerate(sorted(value, key=_key_order)):
            if i:
                out.append(",")
            out.append(_string(key))
            out.append(":")
            _write(value[key], out)
        out.append("}")
        return
    raise JcsError(f"不支持的类型：{type(value).__name__}")


# 字符串转义：RFC 8785 要求按 ECMAScript `JSON.stringify` 的最小转义 ——
# 只有 `"`、`\`、以及 U+0000–U+001F 需要转义（其余原样，包括非 ASCII）。
_ESCAPES = {
    '"': '\\"',
    "\\": "\\\\",
    "\b": "\\b",
    "\f": "\\f",
    "\n": "\\n",
    "\r": "\\r",
    "\t": "\\t",
}


def _string(text: str) -> str:
    parts: list[str] = ['"']
    for ch in text:
        esc = _ESCAPES.get(ch)
        if esc is not None:
            parts.append(esc)
        elif ch < " ":
            parts.append(f"\\u{ord(ch):04x}")
        else:
            parts.append(ch)
    parts.append('"')
    return "".join(parts)


def _key_order(text: str) -> bytes:
    """排序键：UTF-16 大端字节 —— 与「按 UTF-16 码元比较」等价。

    直接按 Python 码点排序，在「星平面字符 vs U+E000–U+FFFF」时会与规范相反
    （代理对的第一个码元落在 0xD800 区间，小于 0xE000）。编码成 UTF-16 再比字节，
    两种理解就只剩一种。
    """
    return text.encode("utf-16-be", "surrogatepass")


def _number(value: float) -> str:
    """ECMAScript `Number::toString` —— RFC 8785 唯一接受的非整数写法。"""
    if not math.isfinite(value):
        raise JcsError(f"NaN / Infinity 不能进 JCS：{value!r}")
    if value == 0:
        return "0"                       # -0 与 0 在 JSON 里是同一个字节序列
    # Python 的 repr 与 ECMAScript 一样给出**最短往返**数字串；差别只在
    # 定点 / 科学计数法的切换点，所以取它的 digits 与指数，按规范重排。
    sign, digits, exp = Decimal(repr(value)).as_tuple()
    ds = "".join(str(d) for d in digits)
    stripped = ds.rstrip("0")
    exp += len(ds) - len(stripped)       # 去掉尾零，指数相应右移
    ds = stripped or "0"
    k = len(ds)                          # 有效数字个数
    n = k + exp                          # 小数点的位置（10^n 权重）
    prefix = "-" if sign else ""
    if k <= n <= 21:
        return prefix + ds + "0" * (n - k)
    if 0 < n <= 21:
        return prefix + ds[:n] + "." + ds[n:]
    if -6 < n <= 0:
        return prefix + "0." + "0" * (-n) + ds
    # 科学计数法：一位整数 + 小数点 + 尾数 + e±指数（指数无前导零、正数带 +）
    mant = ds[0] + ("." + ds[1:] if k > 1 else "")
    e = n - 1
    return f"{prefix}{mant}e{'+' if e >= 0 else '-'}{abs(e)}"


__all__ = ["JcsError", "canonical", "canonical_bytes"]
