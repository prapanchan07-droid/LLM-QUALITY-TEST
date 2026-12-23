-- Reproducibility fields (NFR-1) and repeated runs per case (NFR-2).

alter table runs
    add column model           text,
    add column prompt_version  text,
    add column dataset_version text,
    add column seed            bigint,
    add column temperature     double precision,
    add column config          jsonb;

alter table results
    add column repeat_index integer not null default 0;
