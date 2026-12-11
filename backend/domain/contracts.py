from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints, model_validator

Code = Annotated[str, Field(min_length=3, max_length=30, pattern=r"^[A-Z0-9]+(?:-[A-Z0-9]+)*$")]
LoanCode = Annotated[str, Field(min_length=1, max_length=60, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")]
Contrast = Annotated[int, Field(ge=0, le=1000)]
Reading = Annotated[int, Field(ge=0, le=1_000_000)]
FullScale = Annotated[int, Field(ge=2, le=100_000)]
Note = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=160)]


class BookingIn(BaseModel):
    reference: Code
    zone_code: Code
    next_group: Code
    departing_group: Code
    vent_open: bool
    stroke_layers: int = Field(ge=1, le=4)
    headcount: int = Field(20, ge=1, le=10000)

    @model_validator(mode="after")
    def groups_change(self):
        if self.next_group == self.departing_group:
            raise ValueError("A handover needs distinct incoming and departing groups")
        return self


class FadeIn(BaseModel):
    minute: int = Field(ge=1, le=45)
    # 兼容旧调用：contrasts 已是归一千分对比值；readings 是尺面原始格数。
    contrasts: list[Contrast] | None = Field(None, min_length=3, max_length=5)
    readings: list[Reading] | None = Field(None, min_length=3, max_length=5)
    adjacent_wet: bool
    ruler_code: Code | None = None
    full_scale: FullScale | None = None
    scale_legible: bool = True

    @model_validator(mode="after")
    def one_measurement_form(self):
        if (self.readings is None) == (self.contrasts is None):
            raise ValueError("Provide exactly one of readings (ruler marks) or contrasts (normalised milli)")
        return self


class RecheckIn(BaseModel):
    minute: int = Field(ge=1, le=45)
    readings: list[Reading] = Field(min_length=3, max_length=5)
    ruler_code: Code | None = None
    full_scale: FullScale | None = None
    adjacent_wet: bool = False


class LoanIn(BaseModel):
    loan_code: LoanCode
    ruler_code: Code | None = None
    full_scale: FullScale | None = None
    check_id: int | None = Field(None, ge=1)
    issued_at: datetime | None = None
    note: str | None = Field(None, max_length=160)


class DividerIn(BaseModel):
    minute: int = Field(ge=1, le=44)
    divider_code: Code


class AcceptIn(BaseModel):
    receiving_group: Code
    note: Note
