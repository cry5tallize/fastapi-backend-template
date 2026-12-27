"""敏感信息脱敏工具：通用字符串、邮箱、手机号。"""

__all__ = ["mask", "mask_email", "mask_phone"]


def mask(value: str, keep_start: int = 0, keep_end: int = 0, mask_char: str = "*") -> str:
    """把字符串中间部分替换为 mask_char，保留前 keep_start 位与后 keep_end 位。

    - 参数为负或 mask_char 不是单个字符时抛出 ValueError
    - 保留位数之和不小于字符串长度时原样返回（没有需要隐藏的字符）
    """
    if keep_start < 0 or keep_end < 0:
        raise ValueError("keep_start and keep_end must be non-negative")
    if len(mask_char) != 1:
        raise ValueError("mask_char must be a single character")
    hidden = len(value) - keep_start - keep_end
    if hidden <= 0:
        return value
    prefix = value[:keep_start] if keep_start else ""
    suffix = value[len(value) - keep_end :] if keep_end else ""
    return f"{prefix}{mask_char * hidden}{suffix}"


def mask_email(email: str) -> str:
    """邮箱脱敏：保留用户名首字符与完整域名，例如 alice@example.com -> a****@example.com。"""
    local, sep, domain = email.partition("@")
    if not sep or not local:
        return mask(email)
    masked_local = "*" if len(local) == 1 else mask(local, keep_start=1)
    return f"{masked_local}@{domain}"


def mask_phone(phone: str) -> str:
    """手机号脱敏：保留前 3 位与后 4 位，例如 13800138000 -> 138****8000。"""
    digits = phone.strip()
    if len(digits) <= 7:
        return mask(digits)
    return mask(digits, keep_start=3, keep_end=4)
