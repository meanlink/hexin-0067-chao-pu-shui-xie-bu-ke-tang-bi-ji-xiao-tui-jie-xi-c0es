-- 050: 尺面刻度、补量名额与领用记录
--
-- 复查读数必须记录“满刻度”，并按 (读数 / 满刻度) 归一到千分对比值后再判定；
-- 满刻度看不清时读数可能代表残影，不能凭该纸条签走布（scale_state='unverifiable'）。
-- 缺尺号的纸条靠器材室回单（领用记录）补齐原尺，回单只认原纸条、不改写已用签收凭据。

CREATE TABLE IF NOT EXISTS rulers (
    code text PRIMARY KEY,
    label text NOT NULL,
    full_scale integer NOT NULL CHECK (full_scale BETWEEN 2 AND 100000),
    active boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now()
);

ALTER TABLE zone_turns ADD COLUMN IF NOT EXISTS created_at timestamptz NOT NULL DEFAULT now();
ALTER TABLE zone_turns ADD COLUMN IF NOT EXISTS headcount integer NOT NULL DEFAULT 20
    CHECK (headcount BETWEEN 1 AND 10000);
ALTER TABLE zone_turns ADD COLUMN IF NOT EXISTS ruler_review_at timestamptz;
ALTER TABLE zone_turns ADD COLUMN IF NOT EXISTS recheck_slot text;

-- 缺尺号且满刻度看不清的班次停留在 ruler_review，等待补量或领用记录
ALTER TABLE zone_turns DROP CONSTRAINT IF EXISTS zone_turns_state_check;
ALTER TABLE zone_turns ADD CONSTRAINT zone_turns_state_check
    CHECK (state IN ('queued','waiting','retry','ready','handed','unsupported','ruler_review'));

DROP INDEX IF EXISTS one_open_turn_per_zone;
CREATE UNIQUE INDEX one_open_turn_per_zone ON zone_turns(zone_code)
    WHERE state IN ('queued','waiting','retry','ready','ruler_review');

ALTER TABLE fading_checks ADD COLUMN IF NOT EXISTS ruler_code text REFERENCES rulers(code);
ALTER TABLE fading_checks ADD COLUMN IF NOT EXISTS full_scale integer
    CHECK (full_scale BETWEEN 2 AND 100000);
ALTER TABLE fading_checks ADD COLUMN IF NOT EXISTS scale_state text NOT NULL DEFAULT 'known'
    CHECK (scale_state IN ('known','ambiguous'));
ALTER TABLE fading_checks ADD COLUMN IF NOT EXISTS supplementary boolean NOT NULL DEFAULT false;

ALTER TABLE fading_checks DROP CONSTRAINT IF EXISTS fading_checks_verdict_check;
ALTER TABLE fading_checks ADD CONSTRAINT fading_checks_verdict_check
    CHECK (verdict IN ('clean','edge_transfer','visible_ghost','unverifiable'));

-- 原始读数（尺面格数）与归一千分对比值并存，便于回看凭的是哪把尺、哪几笔
ALTER TABLE contrast_marks ADD COLUMN IF NOT EXISTS raw_reading integer
    CHECK (raw_reading BETWEEN 0 AND 1000000);
ALTER TABLE contrast_marks DROP CONSTRAINT IF EXISTS contrast_marks_contrast_milli_check;
ALTER TABLE contrast_marks ADD CONSTRAINT contrast_marks_contrast_milli_check
    CHECK (contrast_milli BETWEEN 0 AND 1000000);

-- 器材室领用记录（回单）：按 loan_code 幂等，迟到的回单仍指向原纸条
CREATE TABLE IF NOT EXISTS ruler_loans (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    loan_code text NOT NULL UNIQUE,
    booking_id bigint NOT NULL REFERENCES zone_turns,
    check_id bigint NOT NULL,
    ruler_code text NOT NULL REFERENCES rulers(code),
    full_scale integer NOT NULL CHECK (full_scale BETWEEN 2 AND 100000),
    issued_at timestamptz,
    received_at timestamptz NOT NULL DEFAULT now(),
    note text,
    FOREIGN KEY (check_id, booking_id) REFERENCES fading_checks(id, booking_id)
);
CREATE INDEX IF NOT EXISTS ruler_loans_booking_idx ON ruler_loans(booking_id, id);

-- 课间补量名额：一个 slot_key（一次课间）只发一张；其余纸条只能等回单
CREATE TABLE IF NOT EXISTS recheck_slots (
    slot_key text PRIMARY KEY,
    consumed_by bigint REFERENCES zone_turns,
    policy text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

-- 每次分配对每个待补量纸条的裁决（granted / denied），供各班查预约单时回读
CREATE TABLE IF NOT EXISTS recheck_allocations (
    slot_key text NOT NULL,
    booking_id bigint NOT NULL REFERENCES zone_turns,
    granted boolean NOT NULL,
    rank integer NOT NULL,
    reason text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (slot_key, booking_id)
);
