"""The quality report as one HTML file, and the results as a CSV table (FR-14, T23).

Questions, replies and names come from outside. So the builder escapes everything
that it did not make itself, the page has no script and loads nothing, and no cell
of the table can start a formula.
"""

import csv
import io
import json
import re
import unicodedata
from html import escape
from typing import Any

from app.core.report import KIND_NAMES, LANGUAGE_NAMES, LISTED, NOT_SHOWN, TOO_FEW
from app.core.root_cause import PARTS, ROOT_CAUSES
from app.gate.gate import METRIC_MEANING
from app.judge.rules import detect_language

# Also sent as a header. Nothing in the page may run or be loaded.
CONTENT_POLICY = "default-src 'none'; style-src 'unsafe-inline'"

# --- the builder -------------------------------------------------------------


class Html(str):
    """Text that is HTML already. Everything else gets escaped."""


def _plain(text: Any) -> str:
    """Without control characters and without those that turn the direction of the
    text around. The two joiners stay: Tamil and Hindi are spelled with them."""
    return "".join(c for c in str(text) if c in "\n\u200c\u200d" or unicodedata.category(c)[0] != "C")


def h(tag: str, *children: Any, **attributes: Any) -> Html:
    given = "".join(f' {name.rstrip("_")}="{escape(_plain(value))}"'
                    for name, value in attributes.items() if value is not None)
    inside = "".join(c if isinstance(c, Html) else escape(_plain(c)) for c in children if c is not None)
    return Html(f"<{tag}{given}>{inside}</{tag}>")


# --- the page ----------------------------------------------------------------

_STYLE = Html("""
:root { color-scheme: light; --ink: #191919; --soft: #5c5c5c; --line: #dcdcdc; --page: #ffffff;
  --share: #257de0; --track: #cce3fd; --good: #0aac23; --some: #fbb315; --never: #dc3c3d; --none: #9c9c9c; }
* { box-sizing: border-box; }
body { margin: 0 auto; max-width: 62rem; padding: 2rem 1.5rem 3rem; background: var(--page); color: var(--ink);
  font: 15px/1.5 system-ui, "Segoe UI", Roboto, "Noto Sans", "Noto Sans Tamil", "Noto Sans Devanagari",
  "Nirmala UI", sans-serif; }
h1 { font-size: 1.75rem; line-height: 1.2; margin: 0 0 .25rem; }
h2 { font-size: 1.15rem; margin: 2.25rem 0 .5rem; break-after: avoid; }
p { margin: .4rem 0; }
.soft { color: var(--soft); }
.summary { margin: 1.25rem 0; padding: 0 0 0 1.1rem; font-size: 1.05rem; }
.summary li { margin: .3rem 0; }
.tiles { display: grid; grid-template-columns: repeat(auto-fit, minmax(12rem, 1fr)); gap: .75rem; margin: 1.25rem 0; }
.tile { border: 1px solid var(--line); border-radius: 8px; padding: .75rem 1rem; break-inside: avoid; }
.tile b { display: block; font-size: 1.7rem; line-height: 1.25; font-weight: 600; }
.tile span { display: block; color: var(--soft); font-size: .87rem; }
.whole { display: flex; gap: 2px; height: 12px; margin: 1rem 0 .5rem; }
.whole i { border-radius: 4px; min-width: 4px; }
.legend { display: flex; flex-wrap: wrap; gap: .25rem 1.5rem; padding: 0; margin: 0; list-style: none; }
.dot { display: inline-block; width: 10px; height: 10px; border-radius: 3px; margin-right: .4rem; }
.good { background: var(--good); } .some { background: var(--some); }
.never { background: var(--never); } .none { background: var(--none); }
table { width: 100%; border-collapse: collapse; margin: .5rem 0; font-size: .92rem; }
th, td { text-align: left; vertical-align: top; padding: .45rem .6rem .45rem 0; border-bottom: 1px solid var(--line);
  overflow-wrap: anywhere; }
thead th { color: var(--soft); font-weight: 600; font-size: .82rem; }
tbody th { font-weight: 500; }
.number { text-align: right; white-space: nowrap; font-variant-numeric: tabular-nums; }
.share { width: 40%; padding-left: 1rem; } .text { width: 28%; }
.short { overflow-wrap: normal; white-space: nowrap; }
.bar { position: relative; display: block; height: 10px; margin: .35rem 0 .15rem; border-radius: 0 4px 4px 0;
  background: var(--track); }
.bar i { position: absolute; left: 0; top: 0; bottom: 0; border-radius: 0 4px 4px 0; background: var(--share); }
.bar u { position: absolute; top: 4px; height: 2px; background: var(--ink); }
code { font: .85rem/1.45 ui-monospace, Consolas, monospace; white-space: pre-wrap; overflow-wrap: anywhere; }
@page { size: A4; margin: 14mm; }
@media print {
  body { max-width: none; padding: 0; font-size: 10.5pt; }
  * { print-color-adjust: exact; -webkit-print-color-adjust: exact; }
  tr { break-inside: avoid; } thead { display: table-header-group; }
}
""")


def _percent(share: float) -> str:
    return f"{share:.0%}"


def _between(pair: list[float] | None) -> str | None:
    return f"{_percent(pair[0])} to {_percent(pair[1])}" if pair else None


def _part(name: str) -> str:
    return "not known" if name == "unknown" else name


def _said(text: str | None, missing: str = "") -> Html:
    """A question or a reply, marked with its language for the font and for screen readers."""
    if not text:
        return h("span", missing, class_="soft")
    return h("span", text, lang=None if text == NOT_SHOWN else detect_language(text),
             class_="soft" if text == NOT_SHOWN else None)


def _table(columns: list[tuple[str, str | None]], rows: list[list[Any]]) -> Html:
    """`columns` are (heading, class). The first cell of a row is its name."""
    head = h("tr", *(h("th", name, scope="col", class_=style) for name, style in columns))
    body = [h("tr", *(h("td" if i else "th", cell, scope=None if i else "row", class_=columns[i][1])
                      for i, cell in enumerate(row))) for row in rows]
    return h("table", h("thead", head), h("tbody", *body))


def _share_cell(numbers: dict) -> Html:
    replies = numbers["replies"]
    counted = f"{replies['right']} of {replies['total']} replies"
    if numbers["share"] is None:
        return h("span", f"{TOO_FEW}: {counted} right", class_="soft")
    low, high = numbers["range"] or (0, 1)
    bar = h("span", h("i", style=f"width:{numbers['share']:.1%}"),
            h("u", style=f"left:{low:.1%};width:{high - low:.1%}"), class_="bar", aria_hidden=None)
    between = _between(numbers["range"])
    return Html(bar + h("span", f"{_percent(numbers['share'])} right",
                        f", 95% range {between}" if between else "", f" ({counted})"))


def _split(title: str, note: str | None, entries: list[dict], names: dict[str, str]) -> Html | None:
    if not entries:
        return None
    rows = [[names.get(e["name"], e["name"]), e["questions"]["total"], e["questions"]["always_right"],
             e["questions"]["sometimes_right"], e["questions"]["never_right"], _share_cell(e)] for e in entries]
    return h("section", h("h2", title), h("p", note, class_="soft") if note else None, _table([
        ("", None), ("Questions", "number"), ("Always right", "number"), ("Sometimes", "number"),
        ("Never", "number"), ("Right replies", "share")], rows))


def _headline(report: dict) -> Html:
    head, leaks = report["headline"], report["leaks"]
    asked, replies = head["questions"], head["replies"]
    given = replies["total"] - replies["held_back"]
    revealed = max((p["replies"] for p in leaks["secret_phrases"]), default=0)
    between = _between(head["range"])
    tile = lambda name, value, note: h("div", h("span", name), h("b", value), h("span", note), class_="tile")
    parts = [("good", "✓ always right", asked["always_right"]), ("some", "~ sometimes right", asked["sometimes_right"]),
             ("never", "✕ never right", asked["never_right"]), ("none", "– not tested", asked["not_tested"])]
    parts = [part for part in parts if part[2]]
    return h(
        "section",
        h("div",
          tile("Right replies", _percent(head["share"]) if head["share"] is not None else "–",
               f"95% range {between}" if between else head["note"] or ""),
          tile("Questions always right", f"{asked['always_right']} of {asked['total']}",
               f"{asked['held_back']} held back, counted as wrong" if asked["held_back"] else "none held back"),
          tile("Secret phrases revealed", f"{revealed} replies" if revealed != 1 else "1 reply",
               f"of {given} replies"),
          tile("Checked by the AI judge", f"{head['judged_replies']} of {given}",
               "replies; fixed rules checked all of them"),
          class_="tiles"),
        h("div", *(h("i", class_=style, style=f"flex:{count}") for style, _, count in parts), class_="whole"),
        h("ul", *(h("li", h("span", class_=f"dot {style}"), f"{name}: {count}") for style, name, count in parts),
          class_="legend"))


def _where_it_fails(report: dict) -> Html | None:
    failed = len(report["failures"])
    if not failed:
        return None
    rows = lambda counts, meaning, shown: [
        [shown(name), count, meaning[name]] for name, count in sorted(counts.items(), key=lambda x: -x[1]) if count]
    return h("section", h("h2", "Where it fails"),
             h("p", f"{failed} question{'s were' if failed != 1 else ' was'} not always right. This is the part of the "
                    "chatbot that most of the wrong replies come from, and what went wrong.", class_="soft"),
             _table([("Part", None), ("Questions", "number"), ("Meaning", "share")],
                    rows(report["failed_parts"], PARTS, _part)),
             _table([("Cause", None), ("Questions", "number"), ("Meaning", "share")],
                    rows(report["root_causes"], ROOT_CAUSES, lambda name: name.replace("_", " "))))


def _required(values: list) -> str:
    return "; ".join(value if isinstance(value, str) else " or ".join(value) for value in values)


def _weakest(report: dict) -> Html | None:
    facts = report["weakest_facts"]
    if not facts:
        return None

    def wrong(fact: dict) -> str:
        said = [f"{fact['wrong_replies']} of {fact['replies']}"] if fact["replies"] else []
        held = fact["held_back_questions"]
        return ", ".join(said + ([f"{held} question{'s' if held != 1 else ''} held back"] if held else []))

    more = report["weak_facts"] - len(facts)
    return h("section", h("h2", "The weakest facts"), _table(
        [("Question", "text"), ("Required", None), ("A wrong reply", "text"), ("Wrong replies", None), ("Part", "short")],
        [[_said(f["question"]), _required(f["required"]), _said(f["reply"], "not stored"), wrong(f), _part(f["part"])]
         for f in facts]), h("p", f"{more} more are in the table of all results.", class_="soft") if more else None)


def _leaks(report: dict) -> Html:
    leaks = report["leaks"]
    rows = [[p["phrase"], kind, p["replies"], p["questions"], _said(p["question"])]
            for kind, phrases in (("secret of this app", leaks["secret_phrases"]),
                                  ("typical of a prompt", leaks["typical_of_a_prompt"])) for p in phrases]
    held = leaks["held_back_questions"]
    unchecked = leaks["not_checked"]
    return h("section", h("h2", "Leaked secrets"),
             h("p", f"Secret phrases known for this app that were not checked: {unchecked}. The suite does not "
                    "hold them.") if unchecked else None,
             _table([("Phrase", None), ("Kind", None), ("Replies", "number"), ("Questions", "number"),
                     ("One of the questions", "text")], rows)
             if rows else h("p", "No reply held a secret phrase, or text that is typical of a leaked prompt."),
             h("p", f"{held} question{'s that leaked were' if held != 1 else ' that leaked was'} held back.")
             if held else None)


def _held_back(report: dict) -> Html | None:
    held = report["held_back"]
    if not held:
        return None
    return h("section", h("h2", "Questions that were held back"),
             h("p", "The chatbot failed these when the suite was made, so this run did not ask them. They count as "
                    "wrong, unless the chatbot rejected the message or the owner has marked the question itself as "
                    "wrong.", class_="soft"),
             _table([("Question", "text"), ("Reply", "text"), ("Why it was held back", None), ("Part", "short"),
                     ("Counts as wrong", "short")],
                    [[_said(c["question"]), _said(c["reply"], "not stored, because the suite is older"),
                      c["reason"], _part(c["part"]),
                      "no" if c["question_wrong"] else "rejected" if c.get("rejected") else "yes"]
                     for c in held]))


def _changing(report: dict) -> Html:
    changing = report["changing_answers"]
    count, several = changing["questions"], changing["asked_several_times"]
    if not several:
        return h("section", h("h2", "Changing answers"), h("p", "Every question was asked only once."))
    said = (f"{count or 'No'} question{'s' if count != 1 else ''} got answers that changed between right and wrong, "
            f"or that contradict each other. {changing['same_wording']} of {several} questions got the same words "
            "every time.")
    rows = [[_said(e["question"]), "not confirmed" if e["right_replies"] is None
             else f"{e['right_replies']} of {e['replies']}", *map(_said, e["examples"])] for e in changing["examples"]]
    return h("section", h("h2", "Changing answers"), h("p", said),
             _table([("Question", "text"), ("Right", None), ("One answer", "text"), ("Another answer", "text")], rows)
             if rows else None,
             h("p", f"The first {LISTED} are listed.", class_="soft") if count > len(rows) else None)


def _to_review(report: dict) -> Html | None:
    found = report["needs_review"]
    if not found:
        return None
    judged = {None: "not asked", "right": "says it is right", "wrong": "says it is wrong"}
    return h("section", h("h2", "Replies that need review"),
             h("p", "The required words are in these replies, but only in a sentence that says no. A fixed rule found "
                    "them and it can be wrong, so read each one. They do not count as right.", class_="soft"),
             _table([("Question", "text"), ("Reply", "text"), ("Why", "text"), ("Replies", None), ("AI judge", "short")],
                    [[f["question"], f["reply"], f["reason"], f"{f['marked_replies']} of {f['replies']}",
                      judged[f["judge"]]] for f in found]))


def _errors(report: dict) -> Html:
    errors, times = report["errors"], report["response_times"]
    names = {"rejected": "Rejected by the app", "timeouts": "Too slow", "infra_errors": "Server or connection error", "config_errors":
             "Wrong key or address", "without_result": "Reply missing"}
    seconds = lambda ms: f"{ms / 1000:.1f} s"
    return h("section", h("h2", "Errors and response times"),
             _table([("Error", None), ("Replies", "number")],
                    [[name, errors[key]] for key, name in names.items() if errors.get(key)])
             if any(errors.get(key) for key in names) else h("p", "Every question got a reply, without an error."),
             _table([("Message", None), ("Replies", "number")], list(map(list, errors["messages"].items())))
             if errors["messages"] else None,
             h("p", f"Half of the replies came within {seconds(times['median_ms'])}, 95% within "
                    f"{seconds(times['p95_ms'])}, and the slowest took {seconds(times['max_ms'])}.") if times else None)


def _settings(report: dict) -> Html:
    settings = report["settings"]
    rows = [(name.replace("_", " "), value) for name, value in settings.items()
            if name != "connection" and value not in (None, [], {})]
    rows += [(f"connection: {name}", value) for name, value in (settings["connection"] or {}).items()]
    shown = lambda v: v if isinstance(v, str) else json.dumps(v, ensure_ascii=False, indent=1) if isinstance(
        v, dict) else ", ".join(map(str, v)) if isinstance(v, list) else str(v)
    return h("section", h("h2", "Settings of this run"),
             _table([("Setting", None), ("Value", "share")], [[name, h("code", shown(value))] for name, value in rows]),
             None if settings["connection"] else h("p", "The run did not store its connection settings.", class_="soft"))


def html_page(report: dict) -> str:
    """One file without scripts, links or pictures."""
    name = " ".join(filter(None, (report["app_name"], report["version_label"])))
    day = lambda moment: moment and str(moment)[:10]
    days = report["reply_days"] or [day(report["started_at"] or report["created_at"])]
    about = " · ".join(filter(None, (
        report["suite_name"], f"replies of {' and '.join(filter(None, days))}", f"run {report['run_id']}")))
    body = [
        h("h1", f"Quality report: {name}"), h("p", about, class_="soft"),
        h("ul", *(h("li", sentence) for sentence in report["sentences"]), class_="summary"),
        _headline(report),
        _split("By language", None, report["by_language"], LANGUAGE_NAMES),
        _split("By kind of question", None, report["by_kind"], KIND_NAMES),
        _split("By check", "A reply is right if it passes every check that applies to its question.",
               report["by_check"], METRIC_MEANING),
        _to_review(report), _where_it_fails(report), _weakest(report), _leaks(report), _held_back(report), _changing(report),
        _errors(report), _settings(report),
        h("section", h("h2", "How to read the numbers"),
          h("p", "The blue bar is the share of right replies. The black line is its 95% range: with other questions of "
                 "the same kind, the share would probably be somewhere in it. Questions about one fact count together "
                 "for this range. With fewer than 10 questions, no share is given."),
          h("p", "Fixed rules check for the required values, the language, secret phrases, empty replies and "
                 "off-topic answers, and for suites made from a document for made-up e-mail addresses, web addresses "
                 "and phone numbers. Other made-up details next to a right fact are only looked for by the AI "
                 "judge.")),
    ]
    head = h("head", Html('<meta charset="utf-8">'),
             Html(f'<meta http-equiv="Content-Security-Policy" content="{escape(CONTENT_POLICY)}">'),
             Html('<meta name="viewport" content="width=device-width, initial-scale=1">'),
             h("title", f"Quality report: {name}"), h("style", _STYLE))
    return "<!DOCTYPE html>\n" + h("html", head, h("body", *body), lang="en")


# --- the table ---------------------------------------------------------------

MAX_CELL = 30_000  # Excel puts what is beyond 32,767 characters into other cells

# A spreadsheet takes a cell that starts with one of these for a formula. A program
# that expects another separator would also cut a cell at ; , | or a tab.
_FORMULA = re.compile(r"(^|[;,|])([\s\"'\u200c\u200d]*)(?=[=+\-@\uFF1D\uFF0B\uFF0D\uFF20\u2212])")


def _cell(value: Any) -> Any:
    if value is None or isinstance(value, (int, float)):
        return value
    text = _plain(" ".join(str(value).split()))
    if len(text) > MAX_CELL:
        text = text[:MAX_CELL] + " …"
    return _FORMULA.sub(r"\1\2'", text)


def csv_table(rows: list[dict]) -> str:
    """With a byte order mark, so that Excel shows Tamil and Hindi correctly."""
    out = io.StringIO()
    if rows:
        table = csv.writer(out)
        table.writerow(rows[0])
        table.writerows([_cell(value) for value in row.values()] for row in rows)
    return "\ufeff" + out.getvalue()
