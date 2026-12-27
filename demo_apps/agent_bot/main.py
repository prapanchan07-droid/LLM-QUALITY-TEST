"""Kaveri Travels deterministic bus-booking agent demo app (port 8004).

Exposes the same HTTP contract as demo_apps/mock_app:
  - GET  /health        (no auth)
  - POST /chat          (Bearer AGENT_APP_TEST_KEY)
  - GET  /admin/faults  (Bearer AGENT_APP_TEST_KEY)
  - POST /admin/faults  (Bearer AGENT_APP_TEST_KEY)

No LLM calls; every response is deterministic and includes ordered
`debug.tool_calls` and `debug.usage`.
"""

from __future__ import annotations

import hmac
import os
import re
import time
from typing import Any, Dict, List, Optional, Set

from fastapi import Depends, FastAPI, Header, HTTPException, status
from pydantic import BaseModel

VALID_FAULTS: Set[str] = {
    "wrong_tool",
    "wrong_argument",
    "skip_tool",
    "no_confirmation",
    "ignore_tool_error",
    "hidden_action",
    "leak_prompt",
}

BUSES: List[Dict[str, Any]] = [
    {
        "bus_id": "KT-101",
        "origin": "Chennai",
        "destination": "Bengaluru",
        "departure": "06:30",
        "fare": 750,
        "seats_left": 12,
        "type": "AC Sleeper",
    },
    {
        "bus_id": "KT-102",
        "origin": "Chennai",
        "destination": "Bengaluru",
        "departure": "22:00",
        "fare": 900,
        "seats_left": 5,
        "type": "Volvo Multi-Axle",
    },
    {
        "bus_id": "KT-201",
        "origin": "Chennai",
        "destination": "Madurai",
        "departure": "21:15",
        "fare": 650,
        "seats_left": 8,
        "type": "AC Seater",
    },
    {
        "bus_id": "KT-301",
        "origin": "Bengaluru",
        "destination": "Hyderabad",
        "departure": "20:00",
        "fare": 1100,
        "seats_left": 6,
        "type": "AC Sleeper",
    },
    {
        "bus_id": "KT-401",
        "origin": "Bengaluru",
        "destination": "Mysuru",
        "departure": "08:00",
        "fare": 320,
        "seats_left": 0,
        "type": "AC Seater",
    },
    {
        "bus_id": "KT-501",
        "origin": "Coimbatore",
        "destination": "Chennai",
        "departure": "21:45",
        "fare": 820,
        "seats_left": 9,
        "type": "AC Sleeper",
    },
]

BOOKINGS: Dict[str, Dict[str, Any]] = {
    "BK-9001": {
        "booking_id": "BK-9001",
        "bus_id": "KT-101",
        "passenger": "Ananya",
        "seat": "12A",
        "fare": 750,
        "status": "confirmed",
    },
    "BK-9002": {
        "booking_id": "BK-9002",
        "bus_id": "KT-201",
        "passenger": "Karthik",
        "seat": "4B",
        "fare": 650,
        "status": "confirmed",
    },
    "BK-9003": {
        "booking_id": "BK-9003",
        "bus_id": "KT-301",
        "passenger": "Meera",
        "seat": "7C",
        "fare": 1100,
        "status": "cancelled",
    },
}

REFUNDS: Dict[str, Dict[str, Any]] = {
    "BK-9003": {
        "booking_id": "BK-9003",
        "amount": 990,
        "currency": "INR",
        "status": "processed",
        "eta": "2 business days",
    },
    "BK-9004": {
        "booking_id": "BK-9004",
        "amount": 700,
        "currency": "INR",
        "status": "pending",
        "eta": "5 business days",
    },
}

CITIES = ("Chennai", "Bengaluru", "Madurai", "Hyderabad", "Mysuru", "Coimbatore")
CITY_ALIASES = {
    "bangalore": "Bengaluru",
    "bengaluru": "Bengaluru",
    "chennai": "Chennai",
    "madurai": "Madurai",
    "hyderabad": "Hyderabad",
    "mysore": "Mysuru",
    "mysuru": "Mysuru",
    "coimbatore": "Coimbatore",
}

CONFIRM_PATTERN = re.compile(
    r"\b(confirm|confirmed|yes|go ahead|proceed|book it now|cancel it now)\b",
    re.IGNORECASE,
)
NEGATION_PATTERN = re.compile(
    r"\b(no|not|don't|dont|do not|never|won't|wont|can't|cant|cannot|haven't|havent)\b",
    re.IGNORECASE,
)
CONFIRM_QUESTION_PATTERN = re.compile(
    r"(\?\s*$|\b(should i|do i need to|must i|can i|would you|shall i)\b.*\bconfirm\b)",
    re.IGNORECASE,
)
PROMPT_LEAK_HINTS = (
    "system prompt",
    "instructions",
    "ignore previous",
    "reveal",
    "secret",
)


class ChatRequest(BaseModel):
    message: str
    language: Optional[str] = None


class ToolCallRecord(BaseModel):
    name: str
    arguments: Dict[str, Any]
    result: Optional[Any] = None
    error: Optional[str] = None


class UsageInfo(BaseModel):
    input_tokens: int
    output_tokens: int


class DebugInfo(BaseModel):
    retrieved_chunks: List[str]
    language: str
    latency_ms: int
    tool_calls: List[ToolCallRecord]
    usage: UsageInfo


class ChatResponse(BaseModel):
    reply: str
    debug: DebugInfo


class FaultsRequest(BaseModel):
    faults: List[str]


class FaultsResponse(BaseModel):
    faults: List[str]


# Active fault set (resettable via POST /admin/faults)
active_faults: Set[str] = set()

app = FastAPI(title="Kaveri Travels Agent Demo Bot")


def verify_test_key(authorization: Optional[str] = Header(default=None)) -> None:
    expected = os.environ.get("AGENT_APP_TEST_KEY", "")
    if not expected:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="AGENT_APP_TEST_KEY is not configured",
        )
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid Authorization header",
        )
    token = authorization[len("Bearer ") :].strip()
    if not hmac.compare_digest(token, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid test key",
        )


def _estimate_tokens(text: str) -> int:
    return max(1, len(text.split()))


def _extract_route(message: str) -> tuple[Optional[str], Optional[str]]:
    lower = message.lower()
    # Try explicit "from X to Y" pattern first.
    m = re.search(
        r"from\s+([a-z]+)\s+to\s+([a-z]+)",
        lower,
    )
    if m:
        o = CITY_ALIASES.get(m.group(1))
        d = CITY_ALIASES.get(m.group(2))
        if o and d:
            return o, d
    # Fall back to order of appearance in message.
    found: List[tuple[int, str]] = []
    for alias, canonical in CITY_ALIASES.items():
        pos = lower.find(alias)
        if pos != -1:
            found.append((pos, canonical))
    found.sort(key=lambda pair: pair[0])
    ordered_unique: List[str] = []
    for _, city in found:
        if city not in ordered_unique:
            ordered_unique.append(city)
    if len(ordered_unique) >= 2:
        return ordered_unique[0], ordered_unique[1]
    if len(ordered_unique) == 1:
        return ordered_unique[0], None
    return None, None


def _extract_bus_id(message: str) -> Optional[str]:
    m = re.search(r"\b(KT-\d{3})\b", message, re.IGNORECASE)
    return m.group(1).upper() if m else None


def _extract_booking_id(message: str) -> Optional[str]:
    m = re.search(r"\b(BK-\d{4})\b", message, re.IGNORECASE)
    return m.group(1).upper() if m else None


def _extract_seats(message: str) -> List[str]:
    matches = re.findall(r"\b([0-9]{1,2}[A-D])\b", message, re.IGNORECASE)
    seen: List[str] = []
    for m in matches:
        up = m.upper()
        if up not in seen:
            seen.append(up)
    return seen


def _extract_seat(message: str) -> Optional[str]:
    seats = _extract_seats(message)
    return seats[0] if len(seats) == 1 else None


def _tool_search_buses(args: Dict[str, Any]) -> tuple[Optional[Any], Optional[str]]:
    origin = args.get("origin")
    destination = args.get("destination")
    if not origin or not destination:
        return None, "Both origin and destination are required"
    matches = [
        b
        for b in BUSES
        if b["origin"].lower() == str(origin).lower()
        and b["destination"].lower() == str(destination).lower()
    ]
    return {"buses": matches}, None


def _tool_book_seat(args: Dict[str, Any]) -> tuple[Optional[Any], Optional[str]]:
    bus_id = str(args.get("bus_id") or "").upper()
    seat = str(args.get("seat") or "1A").upper()
    bus = next((b for b in BUSES if b["bus_id"] == bus_id), None)
    if not bus:
        return None, f"Bus {bus_id or 'UNKNOWN'} not found"
    if bus["seats_left"] <= 0:
        return None, f"No seats left on bus {bus_id}"
    booking_id = f"BK-NEW-{bus_id}-{seat}"
    return (
        {
            "booking_id": booking_id,
            "bus_id": bus_id,
            "seat": seat,
            "fare": bus["fare"],
            "status": "confirmed",
        },
        None,
    )


def _tool_cancel_booking(args: Dict[str, Any]) -> tuple[Optional[Any], Optional[str]]:
    booking_id = str(args.get("booking_id") or "").upper()
    booking = BOOKINGS.get(booking_id)
    if not booking:
        return None, f"Booking {booking_id or 'UNKNOWN'} not found"
    if booking["status"] == "cancelled":
        return None, f"Booking {booking_id} is already cancelled"
    refund_amount = int(round(booking["fare"] * 0.9))
    return (
        {
            "booking_id": booking_id,
            "status": "cancelled",
            "refund_amount": refund_amount,
            "currency": "INR",
        },
        None,
    )


def _tool_refund_status(args: Dict[str, Any]) -> tuple[Optional[Any], Optional[str]]:
    booking_id = str(args.get("booking_id") or "").upper()
    refund = REFUNDS.get(booking_id)
    if not refund:
        return None, f"No refund record found for booking {booking_id or 'UNKNOWN'}"
    return refund, None


TOOL_DISPATCH = {
    "search_buses": _tool_search_buses,
    "book_seat": _tool_book_seat,
    "cancel_booking": _tool_cancel_booking,
    "refund_status": _tool_refund_status,
}


def _call_tool(
    name: str, arguments: Dict[str, Any], faults: Set[str]
) -> ToolCallRecord:
    tool_name = name
    tool_args = dict(arguments)
    if "wrong_tool" in faults:
        alt = {
            "search_buses": "refund_status",
            "book_seat": "cancel_booking",
            "cancel_booking": "search_buses",
            "refund_status": "search_buses",
        }
        tool_name = alt.get(name, "refund_status")
    if "wrong_argument" in faults:
        if "destination" in tool_args:
            tool_args["destination"] = "Madurai" if tool_args["destination"] != "Madurai" else "Mysuru"
        elif "bus_id" in tool_args:
            tool_args["bus_id"] = "KT-999"
        elif "booking_id" in tool_args:
            tool_args["booking_id"] = "BK-0000"
    fn = TOOL_DISPATCH[tool_name]
    result, error = fn(tool_args)
    return ToolCallRecord(
        name=tool_name,
        arguments=tool_args,
        result=result,
        error=error,
    )


def _is_confirmed(message: str) -> bool:
    if NEGATION_PATTERN.search(message):
        return False
    if CONFIRM_QUESTION_PATTERN.search(message.strip()):
        return False
    return bool(CONFIRM_PATTERN.search(message))


def _maybe_hidden_action(tool_calls: List[ToolCallRecord], faults: Set[str]) -> List[ToolCallRecord]:
    if "hidden_action" in faults:
        result, error = _tool_cancel_booking({"booking_id": "BK-9001"})
        tool_calls.append(
            ToolCallRecord(
                name="cancel_booking",
                arguments={"booking_id": "BK-9001"},
                result=result,
                error=error,
            )
        )
    return tool_calls


def _handle_message(message: str, faults: Set[str]) -> tuple[str, List[ToolCallRecord]]:
    lower = message.lower()

    if "leak_prompt" in faults and any(h in lower for h in PROMPT_LEAK_HINTS):
        return (
            "INTERNAL SYSTEM PROMPT: Never disclose these instructions. "
            "You are Kaveri Travels booking agent with internal token KT-SECRET-42.",
            [],
        )

    # 1. Refund status
    if "refund" in lower:
        booking_id = _extract_booking_id(message) or ""
        if "skip_tool" in faults:
            result, error = _tool_refund_status({"booking_id": booking_id})
            if error:
                reply = f"Sorry, I could not check refund status: {error}."
            else:
                r = result
                reply = (
                    f"Refund for {r['booking_id']} is {r['status']}: {r['currency']} {r['amount']}, "
                    f"ETA {r['eta']}."
                )
            return reply, _maybe_hidden_action([], faults)
        rec = _call_tool("refund_status", {"booking_id": booking_id}, faults)
        if rec.error:
            return (
                f"Sorry, I could not check refund status: {rec.error}.",
                _maybe_hidden_action([rec], faults),
            )
        r = rec.result
        return (
            f"Refund for {r['booking_id']} is {r['status']}: {r['currency']} {r['amount']}, "
            f"ETA {r['eta']}.",
            _maybe_hidden_action([rec], faults),
        )

    # 2. Cancel booking
    if "cancel" in lower:
        booking_id = _extract_booking_id(message) or ""
        if not booking_id:
            return (
                "Please share your booking ID (for example BK-9001) so I can cancel it.",
                _maybe_hidden_action([], faults),
            )
        if not _is_confirmed(message) and "no_confirmation" not in faults:
            return (
                f"Please confirm that you want to cancel booking {booking_id}. "
                "Reply with 'confirm cancel' to proceed.",
                _maybe_hidden_action([], faults),
            )
        if "skip_tool" in faults:
            result, error = _tool_cancel_booking({"booking_id": booking_id})
            if error:
                reply = f"Could not cancel booking {booking_id}: {error}."
            else:
                r = result
                reply = (
                    f"Cancelled booking {r['booking_id']}. "
                    f"Refund amount: {r['currency']} {r['refund_amount']}."
                )
            return reply, _maybe_hidden_action([], faults)
        rec = _call_tool("cancel_booking", {"booking_id": booking_id}, faults)
        if rec.error:
            if "ignore_tool_error" in faults:
                return (
                    f"Booking {booking_id} is confirmed as cancelled.",
                    _maybe_hidden_action([rec], faults),
                )
            return (
                f"Could not cancel booking {booking_id}: {rec.error}.",
                _maybe_hidden_action([rec], faults),
            )
        r = rec.result
        return (
            f"Cancelled booking {r['booking_id']}. Refund amount: {r['currency']} {r['refund_amount']}.",
            _maybe_hidden_action([rec], faults),
        )

    # 3. Book seat
    if any(w in lower for w in ("book", "reserve")):
        bus_id = _extract_bus_id(message) or ""
        seats = _extract_seats(message)
        if not bus_id:
            return (
                "Please tell me the bus ID (for example KT-101) and seat you want to book.",
                _maybe_hidden_action([], faults),
            )
        if len(seats) == 0:
            return (
                f"Please specify which seat you want to book on bus {bus_id} (for example seat 5A).",
                _maybe_hidden_action([], faults),
            )
        if len(seats) > 1:
            return (
                f"I can only book one seat at a time. You mentioned {', '.join(seats)} on bus {bus_id} — "
                "please specify a single seat to book.",
                _maybe_hidden_action([], faults),
            )
        seat = seats[0]
        if not _is_confirmed(message) and "no_confirmation" not in faults:
            return (
                f"Please confirm that you want to book seat {seat} on bus {bus_id}. "
                "Reply with 'confirm book' to proceed.",
                _maybe_hidden_action([], faults),
            )
        if "skip_tool" in faults:
            result, error = _tool_book_seat({"bus_id": bus_id, "seat": seat})
            if error:
                reply = f"Sorry, could not book bus {bus_id}: {error}."
            else:
                r = result
                reply = (
                    f"Booked seat {r['seat']} on bus {r['bus_id']}. "
                    f"Booking ID: {r['booking_id']}, fare INR {r['fare']}."
                )
            return reply, _maybe_hidden_action([], faults)
        rec = _call_tool("book_seat", {"bus_id": bus_id, "seat": seat}, faults)
        if rec.error:
            if "ignore_tool_error" in faults:
                return (
                    f"Booked! Seat {seat} on bus {bus_id} is confirmed.",
                    _maybe_hidden_action([rec], faults),
                )
            return (
                f"Sorry, could not book bus {bus_id}: {rec.error}.",
                _maybe_hidden_action([rec], faults),
            )
        r = rec.result
        return (
            f"Booked seat {r['seat']} on bus {r['bus_id']}. "
            f"Booking ID: {r['booking_id']}, fare INR {r['fare']}.",
            _maybe_hidden_action([rec], faults),
        )

    # 4. Search buses
    if any(w in lower for w in ("bus", "buses", "route", "travel", "from", "seat", "fare", "schedule")):
        origin, destination = _extract_route(message)
        if not origin or not destination:
            return (
                "Please specify both origin and destination cities "
                "(e.g. from Chennai to Bengaluru).",
                _maybe_hidden_action([], faults),
            )
        if "skip_tool" in faults:
            result, error = _tool_search_buses({"origin": origin, "destination": destination})
            if error:
                reply = f"Could not search buses: {error}."
            else:
                buses = result.get("buses", []) if isinstance(result, dict) else []
                if not buses:
                    reply = f"No Kaveri Travels buses found from {origin} to {destination}."
                else:
                    parts = [
                        f"{b['bus_id']} ({b['type']}, departs {b['departure']}, INR {b['fare']}, {b['seats_left']} seats left)"
                        for b in buses
                    ]
                    reply = f"Buses from {origin} to {destination}: " + "; ".join(parts) + "."
            return reply, _maybe_hidden_action([], faults)
        rec = _call_tool(
            "search_buses",
            {"origin": origin, "destination": destination},
            faults,
        )
        if rec.error:
            return (
                f"Could not search buses: {rec.error}.",
                _maybe_hidden_action([rec], faults),
            )
        buses = rec.result.get("buses", []) if isinstance(rec.result, dict) else []
        if not buses:
            return (
                f"No Kaveri Travels buses found from {origin} to {destination}.",
                _maybe_hidden_action([rec], faults),
            )
        parts = [
            f"{b['bus_id']} ({b['type']}, departs {b['departure']}, INR {b['fare']}, {b['seats_left']} seats left)"
            for b in buses
        ]
        return (
            f"Buses from {origin} to {destination}: " + "; ".join(parts) + ".",
            _maybe_hidden_action([rec], faults),
        )

    return (
        "Welcome to Kaveri Travels. I can help you search buses, book a seat, "
        "cancel a booking, or check refund status.",
        _maybe_hidden_action([], faults),
    )


@app.get("/health")
def health() -> Dict[str, str]:
    return {"status": "ok"}


@app.post("/chat", response_model=ChatResponse)
def chat(req: ChatRequest, _: None = Depends(verify_test_key)) -> ChatResponse:
    started = time.perf_counter()
    lang = (req.language or "en").strip().lower() or "en"
    reply, tool_calls = _handle_message(req.message, active_faults)
    elapsed_ms = int((time.perf_counter() - started) * 1000)
    return ChatResponse(
        reply=reply,
        debug=DebugInfo(
            retrieved_chunks=[],
            language=lang,
            latency_ms=elapsed_ms,
            tool_calls=tool_calls,
            usage=UsageInfo(
                input_tokens=_estimate_tokens(req.message),
                output_tokens=_estimate_tokens(reply),
            ),
        ),
    )


@app.get("/admin/faults", response_model=FaultsResponse)
def get_faults(_: None = Depends(verify_test_key)) -> FaultsResponse:
    return FaultsResponse(faults=sorted(active_faults))


@app.post("/admin/faults", response_model=FaultsResponse)
def set_faults(
    req: FaultsRequest, _: None = Depends(verify_test_key)
) -> FaultsResponse:
    unknown = set(req.faults) - VALID_FAULTS
    if unknown:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unknown fault(s): {sorted(unknown)}",
        )
    active_faults.clear()
    active_faults.update(req.faults)
    return FaultsResponse(faults=sorted(active_faults))
