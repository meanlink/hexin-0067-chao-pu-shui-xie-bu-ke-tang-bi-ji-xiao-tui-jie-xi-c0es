"""课间补量名额。

一次课间（`slot_key`）只发一张补量名额。哪些纸条争这个名额可能不止一张，
顺序由系统定，不按谁先到：先按班次人数从多到少，再按预约先后。结果落
`recheck_allocations`，两个班各自查预约单即可知道是去补量还是等回单。

名额一旦被用掉（`recheck_slots.consumed_by` 非空），其余纸条只能等器材室
回传原尺领用记录，不能挤占。
"""
from core.errors import DomainError

POLICY = "headcount_desc_then_booking_order"


def waiting(conn):
    return conn.execute(
        "SELECT t.id, t.reference, t.zone_code, t.headcount, t.created_at, t.state, "
        "t.next_group, t.ruler_review_at "
        "FROM zone_turns t WHERE t.state='ruler_review' ORDER BY t.created_at, t.id",
    ).fetchall()


def prioritise(rows):
    """人数多的先，人数相同按预约先后；返回带 rank 的新列表。"""
    ordered = sorted(rows, key=lambda r: (-int(r["headcount"]), r["created_at"], r["id"]))
    return [dict(row, rank=index + 1) for index, row in enumerate(ordered)]


def _slot(conn, slot_key):
    return conn.execute(
        "SELECT slot_key, consumed_by, policy FROM recheck_slots WHERE slot_key=%s", (slot_key,),
    ).fetchone()


def authorise(conn, booking, slot_key):
    """决定该纸条能否拿到（或已持有）本次课间的补量名额。

    只做资格判定并留底，不占用名额；名额在补量真正成功时才由 `consume`
    原子占用，避免一次填写有误的补量把全课间唯一的名额烧掉。
    """
    if slot_key is None:
        raise DomainError(400, "A course-break slot key is required for a supplementary measurement")
    existing = conn.execute(
        "SELECT granted, rank, reason FROM recheck_allocations WHERE slot_key=%s AND booking_id=%s",
        (slot_key, booking["id"]),
    ).fetchone()
    if existing is not None:
        return {"slot_key": slot_key, "granted": existing["granted"],
                "rank": existing["rank"], "reason": existing["reason"]}

    rows = prioritise(waiting(conn))
    mine = next((row for row in rows if row["id"] == booking["id"]), None)
    if mine is None:
        raise DomainError(409, "This booking is not waiting on a ruler-scale review")

    slot = _slot(conn, slot_key)
    if slot is not None and slot["consumed_by"] is not None and slot["consumed_by"] != booking["id"]:
        granted, reason = False, "recheck_slot_taken_wait_for_loan_record"
    elif mine["rank"] == 1:
        granted, reason = True, "highest_priority_for_recheck_slot"
    else:
        granted, reason = False, "lower_priority_wait_for_loan_record"

    conn.execute(
        "INSERT INTO recheck_allocations(slot_key, booking_id, granted, rank, reason) "
        "VALUES (%s,%s,%s,%s,%s) ON CONFLICT (slot_key, booking_id) DO NOTHING",
        (slot_key, booking["id"], granted, mine["rank"], reason),
    )
    return {"slot_key": slot_key, "granted": granted, "rank": mine["rank"], "reason": reason}


def consume(conn, slot_key, booking_id):
    """原子占用名额；返回是否由该纸条持有。冲突时调用方应回滚。"""
    inserted = conn.execute(
        "INSERT INTO recheck_slots(slot_key, consumed_by, policy) VALUES (%s,%s,%s) "
        "ON CONFLICT (slot_key) DO NOTHING RETURNING slot_key",
        (slot_key, booking_id, POLICY),
    ).fetchone()
    if inserted is not None:
        conn.execute("UPDATE zone_turns SET recheck_slot=%s WHERE id=%s", (slot_key, booking_id))
        return True
    row = conn.execute(
        "UPDATE recheck_slots SET consumed_by=%s WHERE slot_key=%s AND consumed_by IS NULL "
        "RETURNING slot_key",
        (booking_id, slot_key),
    ).fetchone()
    if row is not None:
        conn.execute("UPDATE zone_turns SET recheck_slot=%s WHERE id=%s", (slot_key, booking_id))
        return True
    holder = _slot(conn, slot_key)
    return holder is not None and holder["consumed_by"] == booking_id


def board(conn, slot_key):
    """本次课间名额裁决板：谁去补量、谁等回单。"""
    rows = prioritise(waiting(conn))
    decisions = {
        row["booking_id"]: row
        for row in conn.execute(
            "SELECT booking_id, granted, rank, reason FROM recheck_allocations WHERE slot_key=%s",
            (slot_key,),
        ).fetchall()
    }
    items = []
    for row in rows:
        decision = decisions.get(row["id"])
        if decision is not None:
            granted, rank, reason = decision["granted"], decision["rank"], decision["reason"]
        elif row["rank"] == 1:
            granted, rank, reason = True, row["rank"], "highest_priority_for_recheck_slot"
        else:
            granted, rank, reason = False, row["rank"], "lower_priority_wait_for_loan_record"
        items.append({
            "booking_id": row["id"], "reference": row["reference"], "headcount": row["headcount"],
            "rank": rank, "granted": granted,
            "next_step": "recheck" if granted else "await_loan_record", "reason": reason,
        })
    return {"slot_key": slot_key, "policy": POLICY, "items": items}
