-- PLANT_DB (PostgreSQL, schema public). Tables are in foreign-key order.
-- Task 10 creates the plant_db database and runs this file.

CREATE TABLE public.mills (
    mill_id       integer PRIMARY KEY,
    mill_code     varchar(10) NOT NULL UNIQUE,
    name          varchar(50) NOT NULL,
    mill_type     varchar(20) NOT NULL,
    capacity_tpd  numeric(10,1) NOT NULL
);

CREATE TABLE public.shifts (
    shift_id      integer PRIMARY KEY,
    shift_code    char(1) NOT NULL UNIQUE,
    name          varchar(20) NOT NULL,
    start_time    time(0) NOT NULL,
    end_time      time(0) NOT NULL
);

CREATE TABLE public.steel_grades (
    grade_id      integer PRIMARY KEY,
    grade_code    varchar(20) NOT NULL UNIQUE,
    family        varchar(30) NOT NULL,
    min_yield_mpa integer NOT NULL
);

CREATE TABLE public.production_plan (
    plan_id        integer PRIMARY KEY,
    plan_date      date NOT NULL,
    mill_id        integer NOT NULL REFERENCES public.mills (mill_id),
    shift_id       integer NOT NULL REFERENCES public.shifts (shift_id),
    grade_id       integer NOT NULL REFERENCES public.steel_grades (grade_id),
    planned_tonnes numeric(10,1) NOT NULL
);

CREATE TABLE public.daily_production (
    production_id  integer PRIMARY KEY,
    prod_date      date NOT NULL,
    mill_id        integer NOT NULL REFERENCES public.mills (mill_id),
    shift_id       integer NOT NULL REFERENCES public.shifts (shift_id),
    grade_id       integer NOT NULL REFERENCES public.steel_grades (grade_id),
    actual_tonnes  numeric(10,1) NOT NULL,
    coils_produced integer NOT NULL,
    run_hours      numeric(4,1) NOT NULL
);

CREATE TABLE public.downtime_events (
    downtime_id   integer PRIMARY KEY,
    mill_id       integer NOT NULL REFERENCES public.mills (mill_id),
    shift_id      integer NOT NULL REFERENCES public.shifts (shift_id),
    start_time    timestamp(0) NOT NULL,
    end_time      timestamp(0) NOT NULL,
    duration_min  integer NOT NULL,
    reason        varchar(30) NOT NULL,
    is_planned    boolean NOT NULL,
    notes         varchar(200) NULL
);

CREATE TABLE public.coils (
    coil_id       integer PRIMARY KEY,
    coil_number   varchar(20) NOT NULL UNIQUE,
    mill_id       integer NOT NULL REFERENCES public.mills (mill_id),
    shift_id      integer NOT NULL REFERENCES public.shifts (shift_id),
    grade_id      integer NOT NULL REFERENCES public.steel_grades (grade_id),
    prod_date     date NOT NULL,
    weight_t      numeric(6,2) NOT NULL,
    thickness_mm  numeric(5,2) NOT NULL,
    width_mm      integer NOT NULL,
    status        varchar(20) NOT NULL
);

CREATE TABLE public.coil_events (
    event_id      bigint PRIMARY KEY,
    coil_id       integer NOT NULL REFERENCES public.coils (coil_id),
    event_time    timestamp(0) NOT NULL,
    event_type    varchar(30) NOT NULL,
    location      varchar(30) NOT NULL,
    temperature_c numeric(6,1) NULL
);

CREATE TABLE public.coil_scrap (
    scrap_id       integer PRIMARY KEY,
    coil_id        integer NOT NULL REFERENCES public.coils (coil_id),
    mill_id        integer NOT NULL REFERENCES public.mills (mill_id),
    scrap_date     date NOT NULL,
    scrap_weight_t numeric(6,2) NOT NULL,
    reason         varchar(50) NOT NULL
);

CREATE TABLE public.slab_rejections (
    rejection_id  integer PRIMARY KEY,
    slab_number   varchar(20) NOT NULL,
    mill_id       integer NOT NULL REFERENCES public.mills (mill_id),
    grade_id      integer NOT NULL REFERENCES public.steel_grades (grade_id),
    reject_date   date NOT NULL,
    reason        varchar(50) NOT NULL,
    slab_weight_t numeric(6,2) NOT NULL
);

-- Index on coil_id only. On purpose there is no index on event_time,
-- so date-filtered scans of coil_events are large (the scan-limit check needs that).
CREATE INDEX ix_coil_events_coil_id ON public.coil_events (coil_id);
