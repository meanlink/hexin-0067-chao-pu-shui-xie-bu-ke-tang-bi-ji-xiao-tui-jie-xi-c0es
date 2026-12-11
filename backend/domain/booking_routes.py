from fastapi import APIRouter, Depends, Query

from core.access import allow
from core.db import transaction
from domain import booking_store, handoff, intake, fading_checks, loans, rechecks
from domain.contracts import AcceptIn, BookingIn, DividerIn, FadeIn, LoanIn, RecheckIn

router=APIRouter(prefix="/water-turns",tags=["Cloth fade, isolation and reception"])


@router.post("",status_code=202)
def reserve(body: BookingIn,user=Depends(allow("operator"))):
    with transaction() as conn:
        return intake.reserve(conn,body,user["id"])


@router.get("/{item}")
def detail(item: int,_=Depends(allow())):
    with transaction() as conn:
        return booking_store.detail(conn,item)


@router.post("/{item}/fade")
def check_fade(item: int,body: FadeIn,user=Depends(allow("operator"))):
    with transaction() as conn:
        return fading_checks.record(conn,booking_store.booking(conn,item,lock=True),body,user["id"])


@router.post("/{item}/recheck", status_code=201)
def recheck(item: int, body: RecheckIn, slot: str = Query(..., min_length=1, max_length=60),
            user=Depends(allow("operator"))):
    with transaction() as conn:
        return fading_checks.recheck(conn,booking_store.booking(conn,item,lock=True),body,user["id"],slot)


@router.get("/{item}/loans")
def loan_records(item: int,_=Depends(allow())):
    with transaction() as conn:
        booking_store.booking(conn,item)
        return loans.listing(conn,item)


@router.post("/{item}/loan", status_code=201)
def receive_loan(item: int, body: LoanIn, user=Depends(allow("operator"))):
    with transaction() as conn:
        return loans.receive(conn,booking_store.booking(conn,item,lock=True),body,user["id"])


@router.get("/recheck-slots/{slot_key}")
def recheck_board(slot_key: str,_=Depends(allow())):
    with transaction() as conn:
        return rechecks.board(conn,slot_key)


@router.post("/{item}/isolate", status_code=201)
def isolate(item: int, body: DividerIn, user=Depends(allow("operator"))):
    with transaction() as conn:
        return fading_checks.isolate(conn, booking_store.booking(conn,item,lock=True), body, user["id"])


@router.post("/{item}/accept")
def accept(item: int,body: AcceptIn,user=Depends(allow("admin"))):
    with transaction() as conn:
        return handoff.deliver(conn,booking_store.booking(conn,item,lock=True),body,user["id"])
