from core.errors import DomainError


def booking(conn,item,*,lock=False):
    sql="SELECT * FROM zone_turns WHERE id=%s"
    if lock:
        sql+=" FOR UPDATE"
    row=conn.execute(sql,(item,)).fetchone()
    if row is None:
        raise DomainError(404,"Water transition booking not found")
    return row


def _recheck_hint(conn,row):
    if row["state"]!="ruler_review":
        return None
    from domain import rechecks
    rows=rechecks.prioritise(rechecks.waiting(conn))
    mine=next((r for r in rows if r["id"]==row["id"]),None)
    if mine is None:
        return None
    return {"rank":mine["rank"],"contenders":len(rows),
            "next_step":"recheck" if mine["rank"]==1 else "await_loan_record",
            "policy":rechecks.POLICY}


def detail(conn,item):
    row=booking(conn,item)
    row["waiting_curve"]=conn.execute(
        "SELECT minute,hazard,faded_probability FROM wait_probabilities WHERE booking_id=%s ORDER BY minute",(item,),
    ).fetchall()
    row["tests"]=conn.execute(
        "SELECT c.*,ARRAY(SELECT w.contrast_milli FROM contrast_marks w WHERE w.check_id=c.id ORDER BY stroke) AS contrasts, "
        "ARRAY(SELECT w.raw_reading FROM contrast_marks w WHERE w.check_id=c.id ORDER BY stroke) AS raw_readings "
        "FROM fading_checks c WHERE c.booking_id=%s ORDER BY minute, id",(item,),
    ).fetchall()
    row["dividers"]=conn.execute(
        "SELECT * FROM cloth_dividers WHERE booking_id=%s ORDER BY installed_minute",(item,),
    ).fetchall()
    row["handoff"]=conn.execute("SELECT * FROM zone_transfers WHERE booking_id=%s",(item,)).fetchone()
    row["loans"]=conn.execute(
        "SELECT * FROM ruler_loans WHERE booking_id=%s ORDER BY id",(item,),
    ).fetchall()
    # 签收凭的是哪一次复查、哪把尺、哪几笔原始读数：把被引用的复查单列出来。
    signed=next((t for t in row["tests"] if row["handoff"] and t["id"]==row["handoff"]["check_id"]),None)
    row["signed_check"]=signed
    row["recheck"]=_recheck_hint(conn,row)
    return row
