"""器材室领用记录（回单）。

纸条沾水、满刻度看不清时，另一个待补量的班次只能等器材室送来原尺的领用
记录。回单按 `loan_code` 幂等：同一张回单重复送达（断线重试）不新增记录，
也不会给纸条追加新的复查。

回单只补原纸条的尺号与满刻度，并按原纸条登记的原始格数重算归一千格对比
值。若接班人在回单送达前已凭补量结果签收，迟到的回单仍归原纸条
（`zone_transfers.check_id` 指向补量那一次复查），不会被回单顶替。
"""
from core.errors import DomainError
from domain import booking_store, rulers


def _existing(conn, loan_code):
    return conn.execute(
        "SELECT * FROM ruler_loans WHERE loan_code=%s", (loan_code,),
    ).fetchone()


def _target_check(conn, booking, check_id):
    """回单归原纸条：优先最初那张满刻度看不清的复查。"""
    if check_id is not None:
        row = conn.execute(
            "SELECT * FROM fading_checks WHERE id=%s AND booking_id=%s", (check_id, booking["id"]),
        ).fetchone()
        if row is None:
            raise DomainError(404, "The loan record must point at a check of this booking")
        return row
    row = conn.execute(
        "SELECT * FROM fading_checks WHERE booking_id=%s AND scale_state='ambiguous' "
        "ORDER BY minute, id LIMIT 1",
        (booking["id"],),
    ).fetchone()
    if row is not None:
        return row
    row = conn.execute(
        "SELECT * FROM fading_checks WHERE booking_id=%s ORDER BY minute DESC, id DESC LIMIT 1",
        (booking["id"],),
    ).fetchone()
    if row is None:
        raise DomainError(409, "The booking has no check to attach a loan record to")
    return row


def _resolve_scale(conn, ruler_code, full_scale):
    if ruler_code is not None:
        ruler = rulers.lookup(conn, ruler_code)
        if full_scale is not None and int(full_scale) != int(ruler["full_scale"]):
            raise DomainError(409, "Ruler code and recorded full scale disagree")
        full_scale = int(ruler["full_scale"])
    if full_scale is None:
        raise DomainError(409, "A loan record must carry the ruler's full scale")
    return ruler_code, int(full_scale)


def _recompute(conn, booking, check, ruler_code, full_scale, actor):
    """按回单补齐的满刻度重算原纸条的原始读数。"""
    marks = conn.execute(
        "SELECT stroke,raw_reading FROM contrast_marks WHERE check_id=%s ORDER BY stroke",
        (check["id"],),
    ).fetchall()
    if any(mark["raw_reading"] is None for mark in marks):
        return check
    contrasts = [rulers.to_milli(mark["raw_reading"], full_scale) for mark in marks]
    with conn.cursor() as cursor:
        cursor.executemany(
            "UPDATE contrast_marks SET contrast_milli=%s WHERE check_id=%s AND stroke=%s",
            [(contrast, check["id"], mark["stroke"]) for contrast, mark in zip(contrasts, marks)],
        )
    conn.execute(
        "UPDATE fading_checks SET ruler_code=COALESCE(ruler_code,%s), full_scale=%s "
        "WHERE id=%s",
        (ruler_code, full_scale, check["id"]),
    )
    # 仅当纸条仍停在缺尺待补时重判；已签收或被补量取代的纸条不改写判定。
    if booking["state"] == "ruler_review" and check["verdict"] == "unverifiable":
        from domain.fading_checks import decide
        zone = conn.execute(
            "SELECT ghost_limit FROM cloth_zones WHERE code=%s", (booking["zone_code"],),
        ).fetchone()
        verdict = decide(contrasts, "known", check["adjacent_wet"], zone["ghost_limit"])
        conn.execute(
            "UPDATE fading_checks SET verdict=%s, scale_state='known' WHERE id=%s",
            (verdict, check["id"]),
        )
        conn.execute(
            "UPDATE zone_turns SET state=%s WHERE id=%s",
            ("ready" if verdict == "clean" else "retry", booking["id"]),
        )
    return conn.execute("SELECT * FROM fading_checks WHERE id=%s", (check["id"],)).fetchone()


def receive(conn, booking, body, actor):
    existing = _existing(conn, body.loan_code)
    if existing is not None:
        # 幂等回放：同一回单不新增记录，也不追加复查。
        return {"loan": existing, "booking_id": booking["id"],
                "idempotent_replay": True, "booking": booking_store.detail(conn, booking["id"])}

    check = _target_check(conn, booking, body.check_id)
    ruler_code, full_scale = _resolve_scale(conn, body.ruler_code, body.full_scale)

    loan = conn.execute(
        "INSERT INTO ruler_loans"
        "(loan_code,booking_id,check_id,ruler_code,full_scale,issued_at,note) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING *",
        (body.loan_code, booking["id"], check["id"], ruler_code, full_scale,
         body.issued_at, body.note),
    ).fetchone()
    updated = _recompute(conn, booking, check, ruler_code, full_scale, actor)
    return {"loan": loan, "check": updated, "booking_id": booking["id"],
            "idempotent_replay": False, "booking": booking_store.detail(conn, booking["id"])}


def listing(conn, booking_id):
    return conn.execute(
        "SELECT * FROM ruler_loans WHERE booking_id=%s ORDER BY id", (booking_id,),
    ).fetchall()
