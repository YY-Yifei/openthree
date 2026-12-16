"""Ed25519 签名（RFC 8032 §5.1）—— 纯 Python，**只签不验**。

为什么自己写：`community/v0` 的帖子必须由 `authorKey`（Ed25519 JWK）签名
（`docs/profile.md` C13），而主依赖只有 PyYAML + json_repair。`cryptography`
是 Rust 轮子（~10 MB），为一次「签自己的帖子」引入它与「极简」相悖。

**能力边界（写在模块里，不是只写在方案里）**：
  * 只实现**签名**与「从种子导出公钥」。**不实现验签** —— 验签是服务器与
    读帖方的义务（C13a 要求它们支持 EdDSA 与 ES256 两族），不是我们的。
  * 纯 Python 实现**不是常量时间**。威胁模型是「别人读我发的帖」，不是
    「本机有人做计时攻击」：私钥只在本进程里、只用于签自己产出的字节，
    对手没有反复触发的机会。**将来若要替别人验签，必须先换成成熟实现。**

正确性由 RFC 8032 §7.1 的固定测试向量保证（`tests/test_ed25519.py`）：
自签自验对一个「两边都错但错得一致」的实现会全绿，所以那不是证据。
"""
from __future__ import annotations

import hashlib
import os
from typing import Tuple

# 曲线参数：edwards25519，a = -1，d = -121665/121666。
_P = 2 ** 255 - 19
_L = 2 ** 252 + 27742317777372353535851937790883648493
_D = (-121665 * pow(121666, _P - 2, _P)) % _P
_I = pow(2, (_P - 1) // 4, _P)


def _recover_x(y: int, sign: int) -> int:
    """由 y 与 x 的符号位还原 x（RFC 8032 §5.1.3）。"""
    if y >= _P:
        raise ValueError("y 超出域")
    x2 = (y * y - 1) * pow(_D * y * y + 1, _P - 2, _P) % _P
    if x2 == 0:
        if sign:
            raise ValueError("x 为 0 但符号位为 1")
        return 0
    x = pow(x2, (_P + 3) // 8, _P)
    if (x * x - x2) % _P != 0:
        x = x * _I % _P
    if (x * x - x2) % _P != 0:
        raise ValueError("不是曲线上的点")
    if (x & 1) != sign:
        x = _P - x
    return x


_BY = 4 * pow(5, _P - 2, _P) % _P
_BX = _recover_x(_BY, 0)
# 扩展坐标 (X, Y, Z, T)，x = X/Z、y = Y/Z、T = XY/Z。
_B = (_BX, _BY, 1, _BX * _BY % _P)
_IDENTITY = (0, 1, 1, 0)


def _add(p: Tuple[int, int, int, int],
         q: Tuple[int, int, int, int]) -> Tuple[int, int, int, int]:
    """扩展坐标下的点加（RFC 8032 §5.1.4，a = -1 的专用公式）。"""
    a = (p[1] - p[0]) * (q[1] - q[0]) % _P
    b = (p[1] + p[0]) * (q[1] + q[0]) % _P
    c = 2 * p[3] * q[3] * _D % _P
    d = 2 * p[2] * q[2] % _P
    e, f, g, h = b - a, d - c, d + c, b + a
    return (e * f % _P, g * h % _P, f * g % _P, e * h % _P)


def _mul(scalar: int, point: Tuple[int, int, int, int]) -> Tuple[int, int, int, int]:
    """标量乘（双倍-加），256 位，纯 Python。"""
    result = _IDENTITY
    while scalar > 0:
        if scalar & 1:
            result = _add(result, point)
        point = _add(point, point)
        scalar >>= 1
    return result


def _encode(point: Tuple[int, int, int, int]) -> bytes:
    """点压缩：y（小端 32 字节）+ x 的最低位放在最高位（RFC 8032 §5.1.2）。"""
    zinv = pow(point[2], _P - 2, _P)
    x = point[0] * zinv % _P
    y = point[1] * zinv % _P
    return (y | ((x & 1) << 255)).to_bytes(32, "little")


def public_key(seed: bytes) -> bytes:
    """从 32 字节种子导出 32 字节公钥（RFC 8032 §5.1.5 前两步）。"""
    seed = _as_seed(seed)
    h = hashlib.sha512(seed).digest()
    a = _clamp(h[:32])
    return _encode(_mul(a, _B))


def sign(seed: bytes, message: bytes) -> bytes:
    """用 32 字节种子对 `message` 签名，返回 64 字节签名（R ‖ S）。"""
    seed = _as_seed(seed)
    message = bytes(message)
    h = hashlib.sha512(seed).digest()
    a = _clamp(h[:32])
    prefix = h[32:]
    public = _encode(_mul(a, _B))
    r = int.from_bytes(hashlib.sha512(prefix + message).digest(), "little") % _L
    big_r = _encode(_mul(r, _B))
    k = int.from_bytes(hashlib.sha512(big_r + public + message).digest(), "little") % _L
    s = (r + k * a) % _L
    return big_r + s.to_bytes(32, "little")


def generate_seed() -> bytes:
    """一个新的随机种子（32 字节）。私钥就是它，丢了就是身份丢了。"""
    return os.urandom(32)


def _clamp(first_half: bytes) -> int:
    """把 SHA-512 的前 32 字节夹成一个标量（RFC 8032 §5.1.5）。"""
    a = int.from_bytes(first_half, "little")
    a &= (1 << 254) - 8          # 清低 3 位、清最高位
    a |= 1 << 254                # 置次高位
    return a


def _as_seed(seed: bytes) -> bytes:
    seed = bytes(seed)
    if len(seed) != 32:
        raise ValueError(f"Ed25519 种子必须是 32 字节，收到 {len(seed)}")
    return seed


__all__ = ["generate_seed", "public_key", "sign"]
