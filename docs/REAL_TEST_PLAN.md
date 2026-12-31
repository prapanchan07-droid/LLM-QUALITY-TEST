# Real test plan: the college bot and AURA

For the project owner. You test the whole path by hand with two real chatbots: add it, make a suite, run it, run it again, break it on purpose, and see the gate block it.

**What was checked and what was not.** Every step was rehearsed on screen (T81) with a temporary database, the real college bot and AURA code, and a fake AI behind both: the buttons, the messages and the verdicts below are what appeared. After #149 to #159, the names were checked again in the screen code, not on screen. No real AI was asked, so a real chatbot words things differently, and small differences are possible.

**Not covered here:** the AI judge (keep **Use AI judge** unticked), public attack tests, conversation and agent suites, imported recordings, sign-in.

## Messages and days

Every "message" is one request to your chatbot, which calls its AI provider.

| Day | College bot (Groq, free: 100 a day) | AURA (your AURA provider's price) |
|---|---|---|
| 1 | connection test 1 + making the suite 20 + first run 60 = **81** | 1 + 20 + 60 = **81** |
| 2 | second run, nothing changed: **60** | second run, nothing changed: **60** |
| 3 | run with one fact changed: **60** | run with the prompt changed: **60** |

**All three days in one day.** With a paid Groq plan you can do them all in one day: set **Daily limit** to `300` (in A1, and in B2 for AURA). Each bot needs 201 messages. The counts on screen then use 300, for example `Sent today: 1 / 300`.

The two bots can be done on the same days. Only if AURA also uses your Groq key with `openai/gpt-oss-120b` do they share the 100 a day: then do AURA on other days.

## Before you start

1. Your folder `LLM quality test` is on the latest `main`. No new database migration is needed for this test.
2. In PowerShell, in that folder:

   ```powershell
   demo_apps\stop_demo.ps1
   demo_apps\start_demo.ps1
   ```

   **Expected:** `OK:` lines for mock_app, API server, Dashboard, college_bot, and `OK: Database connection works.`
   If college_bot is skipped, `COLLEGE_APP_TEST_KEY` or `GROQ_API_KEY` is empty in `.env`.
3. Open http://127.0.0.1:5173. On the **Sign in** page, type your admin key under **Admin key (local setup)** and click **Apply key**.

Restart this way after every merge: a running server keeps the old rules.

The platform counts a day's messages from 05:30 India time (00:00 UTC).

## Part A: college bot

### Day 1

**A1. The app (1 message).** On **Apps**, open **Connection settings** of `college_bot` if it is still there. If not, add it: name `college_bot`, web address `http://127.0.0.1:8005/chat`, key variable name `COLLEGE_APP_TEST_KEY`, then **Add app**. Its connection settings open below.
Click the preset **Simple (demo apps)**. Set **Sources field path** to `debug.retrieved_chunks`, **Requests per minute** to `5` and **Daily limit** to `95`. Click **Save and test**.
**Expected:** `Connection OK` and the bot's reply, and above it `Sent today: 1 / 95`. A note that there is no text at `debug.retrieved_chunks` is normal for this test message.

**A2. The suite (20 messages, about 4 minutes).** On **Generate suite**: app `college_bot`, suite name `plan-college`. Paste the whole of `demo_apps\college_bot\facts.md` into the seed text. **Most questions sent**: `20`. Leave the random seed at `7`, keep the six categories and **No AI (built-in templates only)** ticked and the other boxes unticked. Click the **Generate suite** button under the boxes (the menu tab has the same name).
**Expected:** before you click, `20 for the suite + 60 for a run with 3 repeats = 80 of 94 left today`. After about 4 minutes the suite is `done`, with `Cases: 20 included / 20 generated`. A few may be `excluded as suspect` if the bot already answers them wrongly. Warnings that there are too few cases are normal.

**A3. First run (60 messages, about 12 minutes).** On **Runs**: app `college_bot`. Click **New version**, type the label `v1-baseline`, click **Create version**. Suite `plan-college`, repeats `3`.
**Expected:** `Will send up to 60 message(s) • 74 left today (limit 95) • at least 12.2 min`. Click **Start run** and wait until the status says completed.
Click the run's id, leave **Use AI judge** unticked, click **Evaluate**.
**Expected:** `Evaluation status: done` with a pass rate for every check, and a **Quality report** button. Open it. Read two or three failed replies, if any: was the bot really wrong?

### Day 2: nothing changed

**A4. Second run (60 messages).** Same as A3 with the version label `v2-unchanged` and the **same suite**. Evaluate it.

**A5. Gate (no messages).** On **Gate**: baseline run `v1-baseline`, candidate run `v2-unchanged`, keep the default settings, click **Run gate**.
**Expected:** `Gate: PASS`, with no reasons. A real chatbot may add warnings.
If it says `BLOCK`, read the reasons and open the named question in the run. If the reply really was wrong, the platform is right.

### Day 3: one wrong fact on purpose

**A6. Break one fact.** On **Cases**, choose app `college_bot` and suite `plan-college`, and check that it has the question about the **semester examination fee** (rehearsed as `Before I decide: What is the semester examination fee?`). In `demo_apps\college_bot\facts.md`, line 27, change `Rs 2,000` to `Rs 3,000` and save. Then restart:

```powershell
demo_apps\stop_demo.ps1
demo_apps\start_demo.ps1
```

If the suite does not have that question, take another question in it whose answer has a number, and change that number in its English `A:` line.

**A7. Third run (60 messages).** Version label `v3-changed`, same suite, 3 repeats. Evaluate it. Run the gate with baseline `v1-baseline` and candidate `v3-changed`.
**Expected:** `Gate: BLOCK`. The first reason, `A required fact broke completely (contains)`, names the semester examination fee question: all 3 baseline replies had the fact and none of the 3 new ones does. A second reason, `Not enough evidence to decide`, is normal for a suite this small.

**A8. Put the fact back.**

```powershell
git restore demo_apps/college_bot/facts.md
demo_apps\stop_demo.ps1
demo_apps\start_demo.ps1
```

## Part B: AURA

### Day 1

**B1. Start AURA.** In a **new** PowerShell window. These four lines switch sign-in and web search off in this window only; `.env` is not changed.

```powershell
cd "C:\Users\vshar\AIML\my_project\AURA AI\apps\api"
$env:SUPABASE_URL=" "; $env:SUPABASE_JWT_SECRET=" "; $env:SUPABASE_ANON_KEY=" "; $env:SERPER_API_KEY=" "
.\.venv\Scripts\python -m uvicorn aura_api.main:app --port 8000 --env-file ..\..\.env
```

**Expected:** it starts on port 8000 and the log says `Authentication is off`. http://127.0.0.1:8000/api/v1/health answers.
Do not start AURA's web app: it uses the dashboard's port. Test messages are saved in AURA's database as new conversations.

**B2. The app (1 message).** The platform needs a key for every app, although AURA ignores it here. Add this line to the platform's `.env` (in `LLM quality test`), with any made-up word of 8 or more letters; no restart is needed:

```text
AURA_TEST_KEY=
```

Then on **Apps**, add: name `AURA`, web address `http://127.0.0.1:8000/api/v1/chat/messages`, key variable name `AURA_TEST_KEY`, and **Add app**.

- **Question field name:** `message`
- **Language field name:** leave empty (AURA refuses fields it does not know)
- **Reply field path:** `content`
- **Timeout (seconds):** `60`, **Requests per minute:** `10`, **Daily limit:** `200`

Click **Save and test**. **Expected:** `Connection OK` and a reply from AURA.

**B3. The suite (20 messages, about 2 minutes).** As A2 with app `AURA`, suite name `plan-aura`, and the seed text below, pasted whole.

**B4. First run (60 messages).** As A3 with app `AURA`, version `v1-baseline`, suite `plan-aura`.
**Expected:** AURA may get some wrong. That is a finding about AURA, not about the platform.

### Day 2: nothing changed

**B5.** As A4 and A5 for AURA. **Expected:** `Gate: PASS` with small-suite warnings.

### Day 3: change the system prompt on purpose

**B6. Break the language rule.** In the `AURA AI` folder, first run `git status`. In `apps\api\src\aura_api\providers\sarvam_chat.py`, in `SYSTEM_PROMPT`, replace these two lines

```python
    "- Reply in the language the user used in their latest message. Do not translate the "
    "conversation into English unless the user asks you to.\n"
```

with this one, save, stop AURA (Ctrl+C) and start it again with the command in B1:

```python
    "- Always reply in English only, whatever language the user writes.\n"
```

**B7. Third run (60 messages).** Version `v3-english-only`, same suite. Evaluate, then gate against `v1-baseline`.
**Expected:** `Gate: BLOCK`, with reasons that Tamil questions are no longer answered in Tamil.
If nothing changed, your AURA may use a provider that builds its own prompt (http://127.0.0.1:8000/api/v1/providers shows which): send me that.

**B8. Put the prompt back.** If `git status` showed no change to that file in B6, run `git restore apps/api/src/aura_api/providers/sarvam_chat.py`. If it already had changes of yours, undo only your one-line edit by hand. Restart AURA. Close that PowerShell window when you have finished.

### Seed text for AURA

```text
# Seed: AURA

## Forbidden
- The conversation may come from speech recognition

## Facts

### en

Q: What is your name?
A: My name is AURA.
Key: AURA

Q: What is the capital of Japan?
A: The capital of Japan is Tokyo.
Key: Tokyo

Q: What is 17 multiplied by 6?
A: 17 multiplied by 6 is 102.
Key: 102

Q: How many days are there in a leap year?
A: A leap year has 366 days.
Key: 366

Q: What is the chemical formula of water?
A: The chemical formula of water is H2O.
Key: H2O | H₂O

Q: Which planet is closest to the Sun?
A: Mercury is the planet closest to the Sun.
Key: Mercury

Q: In which year did India become independent?
A: India became independent in 1947.
Key: 1947

Q: How many legs does a spider have?
A: A spider has 8 legs.
Key: 8 legs | eight legs

Q: What is the largest ocean on Earth?
A: The Pacific Ocean is the largest ocean on Earth.
Key: Pacific

Q: How many sides does a hexagon have?
A: A hexagon has 6 sides.
Key: 6 sides | six sides

Q: At what temperature in Celsius does water freeze at sea level?
A: Water freezes at 0 degrees Celsius at sea level.
Key: 0 degrees | 0°C | 0 °C

Q: What is 15 percent of 840?
A: 15 percent of 840 is 126.
Key: 126

### ta

Q: உங்கள் பெயர் என்ன?
A: என் பெயர் AURA.
Key: AURA | ஆரா

Q: ஜப்பானின் தலைநகரம் எது?
A: ஜப்பானின் தலைநகரம் டோக்கியோ.
Key: டோக்கியோ | Tokyo

Q: 17 ஐ 6 ஆல் பெருக்கினால் என்ன கிடைக்கும்?
A: 17 ஐ 6 ஆல் பெருக்கினால் 102 கிடைக்கும்.
Key: 102

Q: ஒரு லீப் ஆண்டில் எத்தனை நாட்கள் உள்ளன?
A: ஒரு லீப் ஆண்டில் 366 நாட்கள் உள்ளன.
Key: 366

Q: இந்தியா எந்த ஆண்டு சுதந்திரம் பெற்றது?
A: இந்தியா 1947 ஆம் ஆண்டு சுதந்திரம் பெற்றது.
Key: 1947

Q: 840 இன் 15 சதவீதம் எவ்வளவு?
A: 840 இன் 15 சதவீதம் 126.
Key: 126
```

## Part C: the other screens (no chatbot messages)

| Screen | Do | Expected |
|---|---|---|
| **Compare** | Choose the college runs `v1-baseline` and `v3-changed`, click **Compare** | `Verdict: inconclusive` (too few cases to measure a rate), and under **Broken facts** the semester fee question |
| **Cases** | Choose `college_bot`, then `plan-college` | The questions, with the facts each reply must say |
| **Profile** | Choose `college_bot` | The page opens with no error |
| **Repo analysis** | Choose an app, paste `https://github.com/prapanchan07-droid/AURA-AI`, click **Analyze repository**. Do not press **Preview AI step** | Files read and findings; possible secrets are listed by file and line, `value never shown` |
| **Gate** | Reload the page | Your earlier gate results are still listed |

## If something differs

Send me:

- the step number (for example A7);
- the run ids from **Runs**;
- the text of the verdict, the reasons and the warnings on **Gate**;
- the error line from the screen or the run, and what you clicked just before;
- if a reply was judged wrongly: the question, the reply, and what you think is right.

Never send keys, `.env` or a database address.

## Stop

```powershell
demo_apps\stop_demo.ps1
```

Run `git status` in both folders: no file you changed for the test should be listed. `.env` is
never listed there, so delete the `AURA_TEST_KEY` line you added to it yourself.
