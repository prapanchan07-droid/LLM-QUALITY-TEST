"""Runs one draft of a profile and stores the outcome (T18)."""

import asyncio
import logging
from collections.abc import Awaitable, Callable

from app.adapters.base import NotSent
from app.core.allowance import counted
from app.core.jobs import working_on
from app.core.llm_client import LLMClient, get_client
from app.core.repository import Repository
from app.core.runner import AdapterFactory, build_adapter
from app.generator.discovery import discover
from app.generator.draft import Draft, Llm, Material, from_material, stay
from app.generator.profile import MAX_FACTS, about_of
from app.generator.seed import GeneratorError

logger = logging.getLogger(__name__)

Send = Callable[[dict], Awaitable]


async def learn(repo: Repository, app: dict, material: Material | None, max_llm_calls: int,
                messages: int = 0, send: Send | None = None, client: LLMClient | None = None,
                adapter_factory: AdapterFactory = build_adapter) -> Draft:
    """Draft from `material`, or by talking to the app if that is None. The caller
    has started the draft (Repository.start_draft). `send` is given if the messages
    belong to a suite that is being made."""
    app_id = str(app["id"])
    try:
        with working_on(repo, "profile", app_id):
            existing, secrets = repo.list_facts(app_id), about_of(app).secret_phrases
            llm = None
            if material is None or material.llm_calls:
                client = client or get_client()
                client.budget.reset_run()
                llm = Llm(client, max_llm_calls, secrets)
            if material is not None:
                draft = await asyncio.to_thread(from_material, material, existing, secrets, llm)
            elif send:
                draft = await discover(send, messages, llm, secrets, existing)
            else:
                async with counted(repo, app, adapter_factory) as adapter:
                    draft = await discover(adapter.send, messages, llm, secrets, existing)
            room = max(0, MAX_FACTS - len(stay(existing, draft)))
            if len(draft.facts) > room:
                draft.warnings.append(f"only {room} of {len(draft.facts)} facts were kept: an app can have {MAX_FACTS}")
                draft.facts = draft.facts[:room]
            repo.replace_facts(app_id, [] if draft.incomplete else draft.replaces, draft.facts)
        repo.finish_draft(app_id, None, draft.about, draft.report(llm))
        return draft
    except Exception as exc:
        # Only our own messages are stored: others could hold a URL, a key or a text.
        own = isinstance(exc, (GeneratorError, NotSent))
        logger.error("the draft for app %s failed: %s", app_id, type(exc).__name__)
        try:
            repo.finish_draft(app_id, str(exc) if own else f"{type(exc).__name__} during the draft")
        except Exception as inner:
            logger.error("app %s: could not store the failure: %s", app_id, type(inner).__name__)
        raise


async def learn_in_background(repo: Repository, app: dict, *args, **kwargs) -> None:
    """For background tasks: the failure is already logged and recorded."""
    try:
        await learn(repo, app, *args, **kwargs)
    except Exception as exc:
        logger.debug("the background draft for app %s ended with %s", app["id"], type(exc).__name__)
