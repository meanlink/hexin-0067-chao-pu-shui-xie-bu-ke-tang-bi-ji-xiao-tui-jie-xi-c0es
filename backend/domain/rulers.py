"""尺面刻度解析与归一。

纸条上登记的是“满刻度 + 各笔读数”（尺面格数）。判定只认归一到千格的
`contrast_milli`，因此同一块布换一把满刻度不同的尺，读数按比例变化，
结论必须不变：读数 / 满刻度 * 1000。

满刻度看不清时读数可能代表残影，`scale_state` 记为 `ambiguous`，该纸条
不足以签收，班次进入 `ruler_review`，只能补量或等器材室回传原尺领用记录。
"""
from core.errors import DomainError


def lookup(conn, code):
    row = conn.execute(
        "SELECT code,label,full_scale FROM rulers WHERE code=%s AND active", (code,),
    ).fetchone()
    if row is None:
        raise DomainError(404, "Ruler not found")
    return row


def resolve(conn, ruler_code, full_scale, legible):
    """返回 (ruler_code, full_scale, scale_state)。

    以登记在预约单上的尺面满刻度为准；若同时给了器材编号，编号对应的
    满刻度必须一致，否则视为登记有误。
    """
    if not legible:
        return ruler_code, None, "ambiguous"
    ruler = lookup(conn, ruler_code) if ruler_code else None
    if ruler is not None:
        if full_scale is not None and int(full_scale) != int(ruler["full_scale"]):
            raise DomainError(409, "Ruler code and recorded full scale disagree")
        return ruler["code"], int(ruler["full_scale"]), "known"
    if full_scale is None:
        return None, None, "ambiguous"
    return None, int(full_scale), "known"


def to_milli(reading, full_scale):
    """尺面格数归一到千格对比值（四舍五入到整数）。"""
    return int(round(int(reading) * 1000 / int(full_scale)))


def check_readings(readings, full_scale):
    """尺从白(0)到黑(满刻度)均匀分格，读数不可能超过满刻度。"""
    for value in readings:
        if int(value) > int(full_scale):
            raise DomainError(409, "A ruler reading cannot exceed the full scale")
    return list(readings)


def normalise(readings, full_scale):
    check_readings(readings, full_scale)
    return [to_milli(reading, full_scale) for reading in readings]
