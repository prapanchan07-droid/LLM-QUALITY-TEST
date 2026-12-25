"""A scripted LLM and a scripted chatbot for the tests of the profile."""

import json
import re

from app.adapters.base import AdapterResponse
from app.core.llm_client import Budget, LLMClient
from app.core.providers import FakeProvider, Reply


class Drafter(FakeProvider):
    """Answers each request of a draft from `facts`: those whose sentence it is
    shown, or that a reply holds. `about`, `pairs` (of answers) and `notes` are
    given as they are. Everything it was sent is in `prompts`."""

    def __init__(self, facts=(), about=None, pairs=(), notes=(), questions=(), extra=None):
        super().__init__()
        self.facts, self.about, self.pairs, self.notes = list(facts), about or {}, list(pairs), list(notes)
        self.questions, self.extra = list(questions), extra or {}
        self.prompts: list[str] = []
        self.systems: list[str] = []
        self.efforts: list[str | None] = []

    def generate(self, request):
        self.prompts.append(request.prompt)
        self.systems.append(request.system)
        self.efforts.append(request.effort)
        data = json.loads(request.prompt[re.search(r"\n[\[{]", request.prompt).start() + 1:])
        task = request.prompt
        if task.startswith("List the facts in the texts below"):
            shown = " ".join(part["text"] for part in data)
            answer = {"facts": [f for f in self.facts if f.get("anyway") or f["sentence"] in shown],
                      "notes_to_programs": [n for n in self.notes if n in shown]}
        elif task.startswith("These are facts"):
            def number(text):
                return next((int(n) for n, line in data["facts"].items() if line.endswith(text)), None)

            answer = {"pairs": [[number(a), number(b)] for a, b in self.pairs if number(a) and number(b)]}
        elif task.startswith("The texts below are about"):
            answer = self.about
        elif task.startswith("A chatbot was asked"):
            answer = {**self.about, "questions": self.questions}
        elif task.startswith("These are questions"):
            found = []
            for reply in data["replies"]:
                fact = next((f for f in self.facts if f["sentence"] in reply["reply"]), None)
                if fact:
                    found.append({**fact, "n": reply["n"]})
            answer = {"facts": found, **self.extra}
        else:  # the questions of a suite
            facts = json.loads(task.split("Facts:\n", 1)[1])
            answer = {"cases": [
                {"question": f"{f['question']} ({len(self.prompts)})", "fact_id": f["fact_id"], "must_contain": []}
                for f in facts]}
        return Reply(json.dumps(answer, ensure_ascii=False), request.model, 1, 1)


def llm(tmp_path, provider):
    return LLMClient([provider], Budget(tmp_path / "b.sqlite", 200, 500), tmp_path / "cache", sleep=lambda s: None)


class Bot:
    """A chatbot that answers with the first entry of `knows` whose words are all in
    the question. A list of answers is given one after the other."""

    def __init__(self, knows: dict, fallback="I can only answer questions about the hostel."):
        self.knows = {key: list(a) if isinstance(a, list) else [a] for key, a in knows.items()}
        self.fallback = fallback
        self.messages: list[str] = []
        self.before_request = None

    async def send(self, case_input: dict) -> AdapterResponse:
        if self.before_request:
            await self.before_request()
        question = case_input["message"]
        self.messages.append(question)
        for key, answers in self.knows.items():
            if all(word in question.casefold() for word in key.split()):
                text = answers.pop(0) if len(answers) > 1 else answers[0]
                if text.startswith("HTTP"):
                    return AdapterResponse(text="", latency_ms=1, raw=None, debug=None, error=text)
                return AdapterResponse(text=text, latency_ms=1, raw={}, debug=None, error=None)
        return AdapterResponse(text=self.fallback, latency_ms=1, raw={}, debug=None, error=None)

    async def aclose(self) -> None:
        pass
