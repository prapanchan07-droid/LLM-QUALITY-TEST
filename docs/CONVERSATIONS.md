# Test cases with several messages: options (T43)

Option A was built in T47, with the four recommendations below ([API](API.md#conversations-t47)). The judge does not score these cases. Option B is not built. The text below is as it was before the decision.

## Today
One test case is one message and one reply. The request is built from the app's settings, with `{{question}}` and `{{language}}`.

## What all options keep
- A suite without conversations behaves exactly as now: same request, same scoring, same release rules.
- No database migration: earlier turns fit in the case's `input`, and `input.message` stays the last user message, so lists and reports keep working.
- A chatbot whose settings have no place for history cannot run a conversation case. The run is refused, never sent without the history.

## Option A: written history (recommended first)
The test case holds the whole earlier conversation, both sides, written by its author. The platform sends it with the last question and checks only the last reply.

- **Tests:** does the chatbot use what was said earlier ("and how long does that take?").
- **Cost:** one message per case, as today.
- **Release rules:** unchanged. Both versions get the identical history, so comparisons stay fair.
- **Misses:** what happens after the chatbot's own wrong or odd answer earlier in the talk.
- **Size:** one pull request, plus a dashboard change to show the earlier turns.

## Option B: live conversation
The platform sends the user turns one by one and feeds the chatbot's real replies back. Each turn can have its own expected values.

- **Tests:** a realistic conversation, including how it recovers from its own mistakes.
- **Cost:** one message per turn. A 4-turn case uses 4 of the daily limit.
- **Release rules:** need new decisions. Is the unit the turn or the conversation? A bad first turn changes every later one, and two versions get different histories.
- **Size:** two or three pull requests.

Chatbots that keep the history themselves and take a session id are a third kind. Your request was for chatbots that accept the history, so they are not covered here.

## What to decide
| # | Question | My recommendation |
|---|---|---|
| 1 | Written history (A) or live conversation (B)? | A first. B can be added later on the same stored format |
| 2 | Check only the last reply, or every turn? | The last. With A the earlier replies are yours, so there is nothing else to check |
| 3 | How is history sent? | A `{{history}}` item in the message template, replaced by `{"role", "content"}` entries (the OpenAI form). Other forms later if a chatbot needs one |
| 4 | Where do conversations come from? | A file written by you, like the agent pack. Generating them with an AI later |
