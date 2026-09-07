-- QUALITY_DB (PostgreSQL, schema public). Tables are in foreign-key order.
-- Task 10 creates the quality_db database and runs this file.
-- coil_number links to PLANT_DB as text; there are no foreign keys across the two databases.

CREATE TABLE public.customers (
    customer_id   integer PRIMARY KEY,
    name          text NOT NULL,
    country       text NOT NULL,
    segment       text NOT NULL
);

CREATE TABLE public.customer_orders (
    order_id       integer PRIMARY KEY,
    order_number   text NOT NULL UNIQUE,
    customer_id    integer NOT NULL REFERENCES public.customers (customer_id),
    order_date     date NOT NULL,
    grade_code     text NOT NULL,
    ordered_tonnes numeric(10,1) NOT NULL,
    due_date       date NOT NULL,
    status         text NOT NULL
);

CREATE TABLE public.dispatches (
    dispatch_id   integer PRIMARY KEY,
    order_id      integer NOT NULL REFERENCES public.customer_orders (order_id),
    coil_number   text NOT NULL,
    dispatch_date date NOT NULL,
    tonnes        numeric(6,2) NOT NULL,
    truck_number  text NOT NULL,
    destination   text NOT NULL
);

CREATE TABLE public.inspections (
    inspection_id   integer PRIMARY KEY,
    coil_number     text NOT NULL,
    mill_code       text NOT NULL,
    inspection_date date NOT NULL,
    inspector       text NOT NULL,
    result          text NOT NULL
);

CREATE TABLE public.lab_tests (
    test_id       integer PRIMARY KEY,
    coil_number   text NOT NULL,
    test_type     text NOT NULL,
    sample_date   date NOT NULL,
    lab           text NOT NULL
);

CREATE TABLE public.test_results (
    result_id     integer PRIMARY KEY,
    test_id       integer NOT NULL REFERENCES public.lab_tests (test_id),
    property      text NOT NULL,
    value         numeric(10,3) NOT NULL,
    spec_min      numeric(10,3) NULL,
    spec_max      numeric(10,3) NULL,
    within_spec   boolean NOT NULL
);

CREATE TABLE public.defects (
    defect_id     integer PRIMARY KEY,
    inspection_id integer NOT NULL REFERENCES public.inspections (inspection_id),
    defect_type   text NOT NULL,
    severity      text NOT NULL,
    length_mm     numeric(8,1) NULL
);

CREATE TABLE public.complaints (
    complaint_id   integer PRIMARY KEY,
    customer_id    integer NOT NULL REFERENCES public.customers (customer_id),
    order_id       integer NULL REFERENCES public.customer_orders (order_id),
    complaint_date date NOT NULL,
    category       text NOT NULL,
    status         text NOT NULL,
    description    text NOT NULL
);
