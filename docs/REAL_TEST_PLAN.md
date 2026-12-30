# Real test plan: the college bot and AURA

For the project owner. You test the whole path by hand with two real chatbots: add it, make a suite, run it, run it again, break it on purpose, and see the gate block it.

**What was checked and what was not.** The expected verdicts below come from an offline rehearsal with fake chatbots and the same seed texts: an unchanged second run passed and the planned change was blocked, for both bots. No real chatbot or AI was called. The AURA start commands were read from its code and README, not run. A real chatbot words things differently each time, so small differences are possible.

**Not covered here:** the AI judge (keep **Use LLM judge** unticked), public attack tests, conversation and agent suites, imported recordings, sign-in.

## Messages and days

Every "message" is one request to your chatbot, which calls its AI provider.

| Day | College bot (Groq, free: 100 a day) | AURA (your AURA provider's price) |
|---|---|---|
| 1 | connection test 1 + making the suite 20 + first run 60 = **81** | 1 + 20 + 60 = **81** |
| 2 | second run, nothing changed: **60** | second run, nothing changed: **60** |
| 3 | run with one fact changed: **60** | run with the prompt changed: **60** |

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
3. Open http://127.0.0.1:5173 and type your admin key in the top bar.

Restart this way after every merge: a running server keeps the old rules.

## Part A: college bot

### Day 1

**A1. The app (1 message).** On **Apps**, open `college_bot` if it is still there. If not, add it: name `college_bot`, web address `http://127.0.0.1:8005/chat`, key variable name `COLLEGE_APP_TEST_KEY`, preset **Simple (demo apps)**, sources field path `debug.retrieved_chunks`.
Set **Requests per minute** to `5` and **Daily message limit** to `95`. Click **Save and test**.
**Expected:** `Connection OK` and the bot's reply.

**A2. The suite (20 messages, about 4 minutes).** On **Generate suite**: app `college_bot`, suite name `plan-college`. Paste the whole of `demo_apps\college_bot\facts.md` into the seed text. **Most questions sent**: `20`. Leave the random seed at `7`, keep **No LLM (templates only)** ticked and the other boxes unticked. Click **Generate suite**.
**Expected:** about 20 cases. A few may be held back if the bot already answers them wrongly. Warnings that there are too few cases for small changes to show are normal.

**A3. First run (60 messages, about 12 minutes).** On **Runs**: app `college_bot`, **New version** labelled `v1-baseline`, suite `plan-college`, repeats `3`.
**Expected:** `Will send up to 60 message(s)` with enough left today. Click **Start run** and wait until it says completed.
Open the run, leave **Use LLM judge** unticked, click **Evaluate**.
**Expected:** scores for every case. Open **Quality report** and check that it opens. Read two or three failed replies, if any: was the bot really wrong?

### Day 2: nothing changed

**A4. Second run (60 messages).** Same as A3 with the version label `v2-unchanged` and the **same suite**. Evaluate it.

**A5. Gate (no messages).** On **Gate**: baseline run `v1-baseline`, candidate run `v2-unchanged`, keep the default settings, click **Run gate**.
**Expected:** `Gate: PASS`, with warnings about the small suite.
If it says `BLOCK`, read the reasons and open the named question in the run. If the reply really was wrong, the platform is right.

### Day 3: one wrong fact on purpose

**A6. Break one fact.** On **Cases**, check that `plan-college` has the question about the **semester examination fee**. In `demo_apps\college_bot\facts.md`, line 27, change `Rs 2,000` to `Rs 3,000` and save. Then restart:

```powershell
demo_apps\stop_demo.ps1
demo_apps\start_demo.ps1
```

If the suite does not have that question, take another question in it whose answer has a number, and change that number in its English `A:` line.

**A7. Third run (60 messages).** Version label `v3-changed`, same suite, 3 repeats. Evaluate it. Run the gate with baseline `v1-baseline` and candidate `v3-changed`.
**Expected:** `Gate: BLOCK`. A reason names the semester examination fee question: all baseline replies had the fact and no new reply does. A second reason saying the runs cannot show that quality held is normal for a suite this small.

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

**B2. The app (1 message).** On **Apps**, add: name `AURA`, web address `http://127.0.0.1:8000/api/v1/chat/messages`, no key variable name.

- **Question field name:** `message`
- **Language field name:** leave empty (AURA refuses fields it does not know)
- **Reply field path:** `content`
- **Timeout:** `60`, **Requests per minute:** `10`, **Daily message limit:** `200`
- **Chatbot key:** type any made-up word of 8 or more letters and click **Save key**. AURA ignores it; the platform only asks for one.

Click **Save and test**. **Expected:** `Connection OK` and a reply from AURA.
If **Save key** answers 409, add `AURA_TEST_KEY=` with a made-up word to the platform's `.env`, put `AURA_TEST_KEY` as the key variable name, and restart the platform.

**B3. The suite (20 messages).** As A2 with app `AURA`, suite name `plan-aura`, and the seed text below, pasted whole.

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
| **Compare** | Choose the two college runs of days 1 and 3 | It lists what got worse, with the semester fee question |
| **Cases** | Open `plan-college` | The questions, with the facts each reply must say |
| **Profile** | Open `college_bot` | The page opens with no error |
| **Repo analysis** | Analyse `https://github.com/prapanchan07-droid/AURA-AI`, without the AI step | Files read and findings, with no secret shown in full |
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

Run `git status` in both folders: no file you changed for the test should be listed.
