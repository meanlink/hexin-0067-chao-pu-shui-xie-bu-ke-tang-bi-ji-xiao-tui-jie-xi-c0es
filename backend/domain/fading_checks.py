from core.errors import DomainError
from domain import booking_store, rulers, zones
from domain.contracts import DividerIn, FadeIn


def last_check(conn, booking_id):
    return conn.execute(
        "SELECT * FROM fading_checks WHERE booking_id=%s ORDER BY minute DESC, id DESC LIMIT 1", (booking_id,),
    ).fetchone()


def isolate(conn, booking, body: DividerIn, actor):
    previous = last_check(conn, booking["id"])
    if booking["state"] != "retry" or previous is None or previous["verdict"] != "edge_transfer":
        raise DomainError(409, "Re-isolation is required only after a damp crossover")
    if body.minute <= previous["minute"]:
        raise DomainError(409, "The divider must be placed after the transferred mark was found")
    return conn.execute(
        "INSERT INTO cloth_dividers(booking_id,check_id,divider_code,installed_minute,installed_by) "
        "VALUES (%s,%s,%s,%s,%s) RETURNING *",
        (booking["id"], previous["id"], body.divider_code, body.minute, actor),
    ).fetchone()


def classify(contrasts, limit, adjacent_wet):
    if adjacent_wet:
        return "edge_transfer"
    if max(contrasts) > limit or max(contrasts) - min(contrasts) > 65:
        return "visible_ghost"
    return "clean"


def state_for(verdict):
    if verdict == "clean":
        return "ready"
    if verdict == "unverifiable":
        return "ruler_review"
    return "retry"


def decide(contrasts, scale_state, adjacent_wet, limit):
    """读数归一后判卷；满刻度看不清时不判干净，留待补量或领用记录。"""
    if adjacent_wet:
        return "edge_transfer"
    if scale_state != "known":
        return "unverifiable"
    return classify(contrasts, limit, adjacent_wet)


def _resolve_scale(conn, ruler_code, full_scale, legible):
    return rulers.resolve(conn, ruler_code, full_scale, legible)


def _insert(conn, booking, minute, contrasts, raw, ruler_code, full_scale,
            scale_state, verdict, adjacent_wet, actor, supplementary):
    check = conn.execute(
        "INSERT INTO fading_checks"
        "(booking_id,minute,adjacent_wet,verdict,measured_by,ruler_code,full_scale,scale_state,supplementary) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id",
        (booking["id"], minute, adjacent_wet, verdict, actor,
         ruler_code, full_scale, scale_state, supplementary),
    ).fetchone()
    with conn.cursor() as cursor:
        cursor.executemany(
            "INSERT INTO contrast_marks(check_id,stroke,contrast_milli,raw_reading) VALUES (%s,%s,%s,%s)",
            [(check["id"], i, contrast, raw_value)
             for i, (contrast, raw_value) in enumerate(zip(contrasts, raw), 1)],
        )
    conn.execute(
        "UPDATE zone_turns SET state=%s, ruler_review_at=CASE WHEN %s='ruler_review' "
        "THEN now() ELSE ruler_review_at END WHERE id=%s",
        (state_for(verdict), state_for(verdict), booking["id"]),
    )
    return check


def _check_previous(conn, booking, minute):
    previous = last_check(conn, booking["id"])
    if previous and minute <= previous["minute"]:
        raise DomainError(409, "The next fade check must be a later fresh observation")
    if previous and previous["verdict"] == "edge_transfer":
        divider = conn.execute(
            "SELECT installed_minute FROM cloth_dividers WHERE booking_id=%s AND check_id=%s",
            (booking["id"], previous["id"]),
        ).fetchone()
        if divider is None or minute <= divider["installed_minute"]:
            raise DomainError(409, "Set a physical divider and repeat after the strip is isolated")
    return previous


def record(conn, booking, body: FadeIn, actor):
    if booking["state"] not in {"waiting", "retry"}:
        raise DomainError(409, "Only a waiting or retrying strip can receive a fade check")
    if body.minute < booking["suggested_minute"]:
        raise DomainError(409, "Fade check is before the forecast turnover minute")
    _check_previous(conn, booking, body.minute)

    if body.readings is not None:
        ruler_code, full_scale, scale_state = _resolve_scale(
            conn, body.ruler_code, body.full_scale, body.scale_legible)
        raw = list(body.readings)
        if scale_state == "known":
            contrasts = rulers.normalise(raw, full_scale)
        else:
            contrasts = [0 for _ in raw]
    else:
        # 旧调用：contrasts 已是归一千格对比值，视为满刻度已知。
        raw = list(body.contrasts)
        ruler_code, resolved, _ = _resolve_scale(
            conn, body.ruler_code, body.full_scale, body.scale_legible)
        full_scale = resolved or 1000
        scale_state = "known" if body.scale_legible else "ambiguous"
        contrasts = list(body.contrasts)

    zone = zones.zone(conn, booking["zone_code"])
    verdict = decide(contrasts, scale_state, body.adjacent_wet, zone["ghost_limit"])
    _insert(conn, booking, body.minute, contrasts, raw, ruler_code, full_scale,
            scale_state, verdict, body.adjacent_wet, actor, False)
    return booking_store.detail(conn, booking["id"])


def recheck(conn, booking, body, actor, slot_key=None):
    """补量：满刻度看不清的纸条用新纸条重测，名额受课间唯一限制。"""
    from domain import rechecks

    if booking["state"] != "ruler_review":
        raise DomainError(409, "A supplementary measurement is only for a ruler-scale review")
    decision = rechecks.authorise(conn, booking, slot_key)
    if not decision["granted"]:
        raise DomainError(409, decision["reason"])

    if body.minute < booking["suggested_minute"]:
        raise DomainError(409, "Remeasurement is before the forecast turnover minute")
    _check_previous(conn, booking, body.minute)

    ruler_code, full_scale, scale_state = _resolve_scale(
        conn, body.ruler_code, body.full_scale, True)
    if scale_state != "known":
        raise DomainError(409, "A supplementary measurement needs a legible full scale")
    contrast_list = rulers.normalise(body.readings, full_scale)
    zone = zones.zone(conn, booking["zone_code"])
    verdict = classify(contrast_list, zone["ghost_limit"], body.adjacent_wet)
    # 先原子占名额，再落复查；占不到就整体回滚，不留下半张补量单。
    if not rechecks.consume(conn, decision["slot_key"], booking["id"]):
        raise DomainError(409, "The course-break recheck slot was taken; await the loan record")
    _insert(conn, booking, body.minute, contrast_list, list(body.readings), ruler_code,
            full_scale, scale_state, verdict, body.adjacent_wet, actor, True)
    return booking_store.detail(conn, booking["id"])
