"""In-memory Repository for tests."""

import copy
import itertools
import uuid
from datetime import datetime, timedelta, timezone

from app.adapters.http_chat import sources_in, sources_path
from app.core.repository import (_JOB_COLUMNS, FACT_COLUMNS, NAMES, DuplicateError, TooManyApps,
                                 TooManyGenerations, TooManyRuns, TooManySuites)
from app.core.root_cause import ON_SOURCES
from app.core.marks import is_final, is_held_out


class FakeRepository:
    def __init__(self):
        self.apps, self.versions, self.suites = {}, {}, {}
        self.cases, self.runs, self.results = {}, {}, {}
        self.scores = {}
        self.reports, self.comparisons = {}, {}
        self.gates = {}
        self.jobs = {}  # {(kind, target_id): beat_at}
        self.usage = {}  # {app_id: [day, sent, next_at]}
        self.facts, self.drafts = {}, {}
        self.app_keys = {}
        self.today, self.now = 0, 0.0  # a test moves them on
        self._beats = itertools.count()
        self.status_history: list[str] = []

    @staticmethod
    def _add(table: dict, row: dict) -> str:
        row_id = str(uuid.uuid4())
        table[row_id] = {"id": row_id, **row}
        return row_id

    @staticmethod
    def _find(table: dict, **match) -> dict | None:
        # A copy of the rows, because a run adds some from several threads.
        return next(
            (r for r in list(table.values()) if all(r[k] == v for k, v in match.items())), None
        )

    gone: frozenset = frozenset()  # users that were deleted or blocked

    def account_active(self, user_id):
        return user_id not in self.gone

    def create_app(self, name, endpoint_url, auth_env_var, profile, daily_limit=None, owner_id=None,
                   max_apps=None):
        if max_apps is not None:
            have = sum(a.get("owner_id") == owner_id for a in self.apps.values())
            if have >= max_apps:
                raise TooManyApps(f"you have {have} apps, and at most {max_apps} are allowed")
        return self._add(self.apps, dict(
            name=name, endpoint_url=endpoint_url, auth_env_var=auth_env_var,
            profile=profile, daily_limit=daily_limit, owner_id=owner_id,
        ))

    def _app_behind(self, kind, target_id):
        """The app that a thing belongs to, or None."""
        if kind == "app":
            return self.apps.get(target_id)
        if kind == "comparison":
            report = self.reports.get(target_id)
            return report and self._app_behind("run", report["baseline_run_id"])
        if kind == "run":
            run = self.runs.get(target_id)
            return run and self._app_behind("app_version", run["app_version_id"])
        row = (self.versions if kind == "app_version" else self.suites).get(target_id)
        return row and self.apps.get(row["app_id"])

    def set_app_key(self, app_id, nonce, ciphertext):
        self.app_keys[app_id] = {"nonce": nonce, "ciphertext": ciphertext,
                                 "updated_at": datetime(2026, 1, 1, tzinfo=timezone.utc)}

    def get_app_key(self, app_id):
        return self.app_keys.get(app_id)

    def delete_app_key(self, app_id):
        self.app_keys.pop(app_id, None)

    def owner_of(self, kind, target_id):
        row = self.gates.get(target_id) if kind == "gate" else self._app_behind(kind, target_id)
        return None if row is None else {"owner_id": row.get("owner_id")}

    @staticmethod
    def _shown(scope, row):
        owner = (row or {}).get("owner_id")
        return scope is None or (scope.unowned if owner is None else owner == scope.user_id)

    def update_app(self, app_id, fields):
        app = self.apps[app_id]
        if "profile" in fields:
            fields = {**fields, "profile": {**(app["profile"] or {}), **fields["profile"]}}
        app.update(fields)

    def _usage(self, app_id):
        row = self.usage.setdefault(app_id, [self.today, 0, 0.0])
        if row[0] < self.today:
            row[:2] = [self.today, 0]
        return row

    def messages_today(self, app_id):
        return self._usage(app_id)[1]

    def add_messages(self, app_id, count):
        self._usage(app_id)[1] += count

    def messages_today_of(self, owner_id):
        return sum(self.messages_today(i) for i, a in self.apps.items() if a.get("owner_id") == owner_id)

    def claim_messages(self, app_id, wanted, default_limit, seconds_between,
                       owner_id=None, owner_limit=None):
        app = self.apps.get(app_id)
        if app is None:
            return None
        limit = default_limit if app.get("daily_limit") is None else app["daily_limit"]
        row = self._usage(app_id)
        if owner_id is not None:
            others = self.messages_today_of(owner_id) - row[1]
            limit = max(0, min(limit, owner_limit - others))
        granted = wanted if limit is None else max(0, min(wanted, limit - row[1]))
        first = max(row[2], self.now)
        row[1:] = [row[1] + granted, first + granted * seconds_between]
        return {"granted": granted, "sent": row[1], "limit": limit, "wait_s": first - self.now}

    @staticmethod
    def _listed(rows, *fields):
        """Newest first, as the SQL does, with the named fields only."""
        return [{f: r.get(f) for f in ("id", *fields, "created_at")} for r in reversed(list(rows))]

    def list_apps(self, limit, scope=None, include_archived=False):
        fields = ("name", "archived_at") if include_archived else ("name",)
        return self._listed(
            (
                a for a in self.apps.values()
                if self._shown(scope, a) and (include_archived or not a.get("archived_at"))
            ),
            *fields,
        )[:limit]

    def set_app_archived(self, app_id, archived):
        app = self.apps.get(app_id)
        if app is None:
            return None
        if archived:
            from datetime import datetime, timezone
            app["archived_at"] = app.get("archived_at") or datetime.now(timezone.utc).isoformat()
        else:
            app["archived_at"] = None
        return {"id": app_id, "archived_at": app["archived_at"]}

    def list_versions(self, app_id):
        return self._listed((v for v in self.versions.values() if v["app_id"] == app_id),
                            "label", "notes")

    def list_suites(self, app_id):
        suites = self._listed((s for s in self.suites.values() if s["app_id"] == app_id),
                              "name", "generation_status")
        for suite in suites:
            held = [bool(c.get("excluded")) for c in self.list_cases(suite["id"])]
            suite.update(included=held.count(False), excluded=held.count(True),
                         held_out=len(self.list_cases(suite["id"], held_out=True)))
        return suites

    @staticmethod
    def _case(case):
        return {**{f: case.get(f) for f in ("id", "category", "group_key", "input", "expected",
                                            "suspect_reason", "suspect_reply", "suspect_part")},
                **{f: bool(case.get(f)) for f in ("excluded", "question_wrong")}}

    def page_cases(self, suite_id, excluded, limit, offset):
        rows = [self._case(c) for c in self.list_cases(suite_id)]
        rows = [r for r in rows if excluded is None or r["excluded"] == excluded]
        return len(rows), rows[offset:offset + limit]

    def get_app(self, app_id):
        return self.apps.get(app_id)

    def find_app(self, name):
        return self._find(self.apps, name=name)

    def create_version(self, app_id, label, notes):
        if self.find_version(app_id, label):
            raise DuplicateError("app_versions")
        return self._add(self.versions, dict(app_id=app_id, label=label, notes=notes))

    def get_version(self, version_id):
        return self.versions.get(version_id)

    def find_version(self, app_id, label):
        return self._find(self.versions, app_id=app_id, label=label)

    def create_suite(self, app_id, name, pack, cases, owner_id=None, max_generating=None, max_suites=None):
        if max_suites is not None:
            have = sum(self.apps[s["app_id"]].get("owner_id") == owner_id for s in self.suites.values())
            if have >= max_suites:
                raise TooManySuites(f"you have {have} test sets, and at most {max_suites} are allowed")
        if max_generating is not None:
            going = sum(s.get("generation_status") == "running"
                        and self.apps[s["app_id"]].get("owner_id") == owner_id for s in self.suites.values())
            if going >= max_generating:
                raise TooManyGenerations(f"you have {going} test suite being made, and at most "
                                         f"{max_generating} may be made at once")
        suite_id = self._add(self.suites, dict(app_id=app_id, name=name, pack=pack))
        for case in cases:
            self._add(self.cases, {"suite_id": suite_id, **case})
        if max_generating is not None:
            self.set_suite_generation(suite_id, "running")
        return suite_id

    def get_suite(self, suite_id):
        return self.suites.get(suite_id)

    def find_suite(self, app_id, name):
        return self._find(self.suites, app_id=app_id, name=name)

    def list_cases(self, suite_id, held_out=False):
        return [c for c in self.cases.values() if c["suite_id"] == suite_id
                and (held_out is None or is_held_out(c) == held_out)]

    def create_run(self, fields, owner_id=None, max_active=None):
        self._require_room(owner_id, max_active)
        created = datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(seconds=len(self.runs))
        nulls = {"error": None, "evaluation_status": None, "evaluation_error": None}
        run_id = self._add(self.runs, {**nulls, **fields, "created_at": created})
        self._job("run", run_id, fields["status"])
        return run_id

    def _clock(self):
        return datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(days=self.today)

    def set_run_status(self, run_id, status, error=None, settings=None):
        self.status_history.append(status)
        run = self.runs[run_id]
        run.update(status=status, error=error)
        if status == "running":
            run["started_at"] = run.get("started_at") or self._clock()
        if status in ("completed", "failed"):
            run["finished_at"] = self._clock()
        if run.get("connection_settings") is None:
            run["connection_settings"] = settings
        self._job("run", run_id, status)

    def _require_room(self, owner_id, max_active, run_id=None):
        if owner_id is None:
            return
        going = sum(r["status"] in ("pending", "running") and i != run_id
                    and self._app_behind("run", i).get("owner_id") == owner_id for i, r in self.runs.items())
        if going >= max_active:
            raise TooManyRuns(f"you have {going} runs going, and at most {max_active} may go at once")

    def restart_run(self, run_id, owner_id=None, max_active=None):
        self._require_room(owner_id, max_active, run_id)
        run = self.runs[run_id]
        if run["status"] not in ("completed", "failed") or run["evaluation_status"] == "running":
            return False
        run.update(status="pending", error=None, finished_at=None,
                   evaluation_status=None, evaluation_error=None)
        self._job("run", run_id, "pending")
        return True

    def _named(self, run):
        version = self.versions.get(run.get("app_version_id")) or {}
        return {**run, "version_label": version.get("label"),
                "app_name": (self.apps.get(version.get("app_id")) or {}).get("name"),
                "suite_name": (self.suites.get(run["suite_id"]) or {}).get("name")}

    def get_run(self, run_id):
        run = self.runs.get(run_id)
        return run and self._named(run)

    def start_evaluation(self, run_id):
        run = self.runs[run_id]
        if run["status"] not in ("completed", "failed") or run["evaluation_status"] == "running":
            return False
        self.set_evaluation(run_id, "running")
        return True

    def set_evaluation(self, run_id, status, error=None):
        self.runs[run_id].update(evaluation_status=status, evaluation_error=error)
        self._job("evaluation", run_id, status)

    def import_run(self, fields, results):
        run_id = self.create_run(fields)
        self.runs[run_id].update(started_at=self._clock(), finished_at=self._clock())
        for result in results:
            self.add_result({**result, "run_id": run_id})
        return run_id

    def add_result(self, fields):
        key = {k: fields[k] for k in ("run_id", "test_case_id", "repeat_index")}
        existing = self._find(self.results, **key)
        if existing:
            if existing["error"]:  # asked again by a continued run
                existing.update({**fields, "created_at": self._clock()})
                self.scores = {k: v for k, v in self.scores.items() if v["result_id"] != existing["id"]}
            return existing["id"]
        return self._add(self.results, {**fields, "created_at": self._clock()})

    def stored_attempts(self, run_id):
        return {(r["test_case_id"], r["repeat_index"]) for r in self.list_results(run_id)}

    @staticmethod
    def _day(result):
        return result["created_at"].date().isoformat() if result.get("created_at") else None

    def list_results(self, run_id):
        return [r for r in list(self.results.values()) if r["run_id"] == run_id]

    def list_runs(self, suite_id=None, limit=None, scope=None, final=False):
        runs = [
            r for r in reversed(self.runs.values())
            if (suite_id is None or r["suite_id"] == suite_id) and is_final(r) == final
            and (scope is None or self._shown(scope, self._app_behind("run", r["id"])))
        ]
        return [self._named(r) for r in runs[:limit]]

    def count_results(self, run_ids):
        return {
            run_id: {
                "results": len(self.list_results(run_id)),
                "errors": sum(1 for r in self.list_results(run_id) if r["error"]),
                "days": sorted({self._day(r) for r in self.list_results(run_id)}),
            }
            for run_id in run_ids
        }

    def load_runs(self, run_ids):
        loaded = {"runs": {}, "cases": {}, "results": {}}
        for run_id in run_ids:
            run = self.runs.get(run_id)
            if run is None:
                continue
            loaded["runs"][run_id] = run
            loaded["cases"][run["suite_id"]] = self.list_cases(run["suite_id"], held_out=is_final(run))
            loaded["results"][run_id] = self._scored(run)
        return loaded

    def _app_of(self, run):
        version = self.versions.get(run.get("app_version_id")) or {}
        return self.apps.get(version.get("app_id")) or {}

    def _scored(self, run):
        """The results with their scores and the retrieved text, as the SQL has it."""
        scores = self.list_scores(run["id"])
        path = sources_path(run.get("connection_settings"), (self._app_of(run).get("profile") or {}).get("http"))
        rows = []
        for r in self.list_results(run["id"]):
            own = [s for s in scores if s["result_id"] == r["id"]]
            response = r["response"] or {}
            value, shown = sources_in(response, path)
            wanted = any(s["metric"] == "same_answer" or not s["passed"] and s["metric"] in ON_SOURCES for s in own)
            rows.append({**r, "day": self._day(r), "scores": own, "reply": response.get("text"),
                         "has_sources": shown, "sources": value if wanted else None})
        return rows

    def load_report(self, run_id):
        run = self.get_run(run_id)
        return run and {"run": run, "profile": self._app_of(run).get("profile") or {},
                        "drafted": (self.get_draft(self._app_of(run)["id"]) or {}).get("about"),
                        "cases": [self._case(c) for c in self.list_cases(run["suite_id"])],
                        "results": self._scored(run)}

    def load_replies(self, result_ids):
        rows = {i: self.results[i] for i in result_ids}
        return {i: {"question": self.cases[r["test_case_id"]]["input"].get("message"),
                    "reply": (r["response"] or {}).get("text")} for i, r in rows.items()}

    def add_cases(self, suite_id, cases):
        for case in cases:
            self._add(self.cases, {"suite_id": suite_id, **case})

    def set_suite_generation(self, suite_id, status, error=None, metadata=None):
        suite = self.suites[suite_id]
        suite.update(generation_status=status, generation_error=error)
        self._job("generation", suite_id, status)
        if metadata is not None:
            suite["metadata"] = metadata

    def set_case_expected(self, case_id, expected):
        self.cases[case_id]["expected"] = expected

    def set_question_wrong(self, suite_id, case_id, wrong):
        case = self.cases.get(case_id)
        if case is None or case["suite_id"] != suite_id or not case.get("excluded") or is_held_out(case):
            return None
        case["question_wrong"] = wrong
        return self._case(case)

    def replace_scores(self, run_id, rows):
        mine = {r["id"] for r in self.list_results(run_id)}
        self.scores = {k: v for k, v in self.scores.items() if v["result_id"] not in mine}
        for row in rows:
            self._add(self.scores, dict(row))

    corrections = None  # {(result_id, metric): row}; None: migration 016 is not applied

    def list_corrections(self, run_id):
        if self.corrections is None:
            return None
        mine = {r["id"] for r in self.list_results(run_id)}
        return [dict(row) for (result_id, _), row in self.corrections.items() if result_id in mine]

    def set_correction(self, fields):
        if self.corrections is None:
            return False
        self.corrections[fields["result_id"], fields["metric"]] = {
            **fields, "created_at": "2026-01-01T00:00:00+00:00"}
        return True

    def delete_correction(self, result_id, metric):
        return bool(self.corrections) and self.corrections.pop((result_id, metric), None) is not None

    def list_scores(self, run_id):
        mine = {r["id"] for r in self.list_results(run_id)}
        return [s for s in self.scores.values() if s["result_id"] in mine]

    def create_comparison(self, report, rows):
        created = datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(seconds=len(self.reports))
        base, cand = (self._named(self.runs[report[f"{side}_run_id"]])
                      for side in ("baseline", "candidate"))
        names = {"app_name": base["app_name"], "suite_name": base["suite_name"],
                 "suite_id": base["suite_id"], "baseline_label": base["version_label"],
                 "candidate_label": cand["version_label"]}
        report_id = self._add(self.reports, {"created_at": created.isoformat(), **names, **report})
        for row in rows:
            self._add(self.comparisons, {**row, "report_id": report_id})
        return self.get_comparison(report_id)

    def get_comparison(self, comparison_id):
        return self.reports.get(comparison_id)

    def list_comparisons(self, limit, scope=None):
        return [r for r in reversed(self.reports.values())
                if scope is None or self._shown(scope, self._app_behind("comparison", r["id"]))][:limit]

    def create_gate(self, comparison_set, verdict, reasons, owner_id=None):
        created = datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(seconds=len(self.gates))
        gate_id = self._add(self.gates, {
            "created_at": created.isoformat(), "verdict": verdict,
            "reasons": reasons, "owner_id": owner_id, **comparison_set,
        })
        return self.get_gate(gate_id)

    def get_gate(self, gate_id):
        gate = self.gates.get(gate_id)
        return gate and {k: v for k, v in gate.items() if k != "owner_id"}

    def list_gates(self, limit, scope=None):
        gates = [g for g in reversed(self.gates.values()) if self._shown(scope, g)][:limit]
        return [{**{n: self.reports[g["comparison_id"]][n] for n in NAMES}, **self.get_gate(g["id"])}
                for g in gates]

    def list_facts(self, app_id):
        return [copy.deepcopy(f) for f in self.facts.values() if f["app_id"] == app_id]

    def replace_facts(self, app_id, sources, facts):
        for fact in self.list_facts(app_id):
            if (fact["source_kind"], fact["source_name"]) in sources and not (
                    fact["confirmed"] or fact["edited"]):
                del self.facts[fact["id"]]
        for fact in facts:
            self.facts.setdefault(fact["id"], {"app_id": app_id, **{c: fact[c] for c in FACT_COLUMNS}})

    def update_fact(self, app_id, fact_id, fields):
        self.facts[fact_id].update(fields)
        if "conflicts_with" in fields:
            for fact in self.facts.values():
                fact["conflicts_with"] = [i for i in fact["conflicts_with"] if i != fact_id]

    def confirm_facts(self, app_id, fact_ids):
        found = [f for f in self.facts.values() if f["app_id"] == app_id and f["id"] in fact_ids]
        for fact in found:
            fact["confirmed"] = True
        return len(found)

    def delete_fact(self, app_id, fact_id):
        self.facts.pop(fact_id, None)

    def get_draft(self, app_id):
        return self.drafts.get(app_id)

    def start_draft(self, app_id):
        draft = self.drafts.setdefault(app_id, {"id": app_id, "status": None, "about": None})
        if draft["status"] == "running":
            return False
        draft.update(status="running", error=None, report=None, started_at=self._clock())
        self._job("profile", app_id, "running")
        return True

    def finish_draft(self, app_id, error=None, about=None, report=None):
        draft = self.drafts[app_id]
        draft.update(status="failed" if error else "done", error=error, report=report,
                     about=draft["about"] if about is None else about)
        self._job("profile", app_id, draft["status"])

    def _job(self, kind, target_id, status):
        """An unfinished status and its row go together, as in the SQL."""
        if status in ("pending", "running"):
            self.jobs[kind, target_id] = next(self._beats)
        else:
            self.jobs.pop((kind, target_id), None)

    def renew_job(self, kind, target_id):
        if (kind, target_id) in self.jobs:
            self.jobs[kind, target_id] = next(self._beats)

    def list_jobs(self):
        return [{"kind": k, "target_id": t, "beat_at": beat} for (k, t), beat in self.jobs.items()]

    def fail_job(self, kind, target_id, beat_at, reason):
        if self.jobs.get((kind, target_id)) != beat_at:
            return False
        del self.jobs[kind, target_id]
        table, status, error = _JOB_COLUMNS[kind]
        row = {"runs": self.runs, "test_suites": self.suites,
               "profile_drafts": self.drafts}[table].get(target_id)
        if row is None or row[status] not in ("pending", "running"):
            return False
        if kind == "run" and 0 < (row.get("expected_results") or 0) <= sum(
                r["run_id"] == target_id for r in self.results.values()):
            row.update(status="completed", error=None, finished_at=self._clock())
            return True
        row.update({status: "failed", error: reason})
        return True
