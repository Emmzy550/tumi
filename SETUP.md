# Running Tumi

Tumi is a phone voice agent for pay-as-you-go solar companies in Zambia, plus the web app their staff use to watch calls, take over, follow up promises and tickets, and set rules.

```
Tumi/
  README.md, tokens.css, components/, api/   the design system (unchanged; the app imports it directly)
  backend/     FastAPI server, call flow, permission gateway, database, tests
  frontend/    React + TypeScript + Tailwind web app, component tests, screenshot script
  docs/screenshots/   every screen in light and dark, plus the accessibility report
```

Requirements: Python 3.11 or newer (tested on 3.13) and Node.js 20 or newer (tested on 24).

## Signing in

There is no public sign-up page. Accounts are created in two ways:

**Mock demo (try it now).** In Mock mode the server creates a demo Admin every time it starts and prints the sign-in in the terminal:

```
--------------------------------------------------------------
 Tumi is in Mock mode. Demo sign-in (made-up data only):
   Email:    admin@lusakasolar.test
   Password: <printed here>
 A new password is set each start. Set TUMI_DEMO_PASSWORD to keep one.
--------------------------------------------------------------
```

This never happens in Live mode.

**Your company's first Admin.** Run this in `backend/` and answer the questions. The password is typed hidden, must be at least 10 characters, and is stored only as a salted hash:

```powershell
.\.venv\Scripts\python.exe -m tumi.create_admin
```

```
Company name: Lusaka Solar Co.
Admin email: you@yourcompany.zm
Password (at least 10 characters, hidden):
Type the password again:
Admin you@yourcompany.zm created for Lusaka Solar Co. Sign in with that email and your password.
```

That Admin then adds everyone else under **Settings › Team**, and can reset anyone's password there. Anyone who forgets their password uses **Forgot password?** on the sign-in page, which tells them to ask their Admin.

## 1. Mock mode (no cloud accounts)

Mock mode runs end to end with mock speech and a mock company system holding five made-up demo accounts. Everything made in Mock mode is labelled "Mock".

**Backend** (Windows PowerShell; on macOS/Linux use `source .venv/bin/activate`):

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn tumi.app:create_app --factory --reload --port 8000   # prints the demo Admin sign-in
```

Optional: `python -m tumi.seed --demo --password "<10+ characters>"` adds a Supervisor, Agent and Viewer for each demo company, plus a second demo company.

**Frontend** (a second terminal):

```powershell
cd frontend
npm install
npm run dev                            # http://localhost:5173 (forwards /api to port 8000)
```

Sign in as `admin@lusakasolar.test` with the password printed in the backend terminal. If you ran the optional seed, `supervisor@`, `agent@` and `viewer@lusakasolar.test` use the password you gave it, and the second demo company, `copperbeltsun.test`, shows that companies can't see each other's data.

Open **Simulator**, pick a demo caller, and type as the caller would speak, for example:

| Try | What happens |
| --- | --- |
| `Nambala yanga ndi 100517`, then `Ndilibe ndalama, nizalipila`, `K100`, `pa Lachitatu`, `Eya` | Promise read back, confirmed, saved |
| `100517. Ndalipira kale pa Airtel koma magetsi yazima` | Finds the pending Airtel payment, opens a payment check |
| Caller `+260971000234`: `100234`, `I need my unlock code` | Paid up, so a code is given (stored masked) |
| `Ndifuna kulankhula ndi munthu` | Handed to staff; appears in the Handover queue |

On the Simulator page, **Add a mock payment** puts a payment into the mock company system and re-checks promises. That is how a promise becomes Kept.

**One port instead of two:** run `npm run build` in `frontend/`. The backend then serves the built app at http://localhost:8000.

## 2. PostgreSQL

Without `DATABASE_URL`, the server uses a SQLite file at `backend/data/tumi.db`. For production, use PostgreSQL:

```powershell
$env:DATABASE_URL = "postgresql+psycopg://tumi:PASSWORD@localhost:5432/tumi"
python -m tumi.create_admin
uvicorn tumi.app:create_app --factory --host 0.0.0.0 --port 8000
```

Tables are created at startup. There are no migrations yet; add Alembic before changing the schema on a live database.

All settings can go in `backend/.env` (see `backend/.env.example`). Real environment variables take priority over the file.

## 3. Live mode: Google Cloud and Twilio

Live mode uses Google Cloud for speech and Twilio for phone calls. Until both are set up, **Settings › Integrations** shows "Not connected" with these steps. It is never a fake success.

**Google Cloud Speech**
1. Create a Google Cloud project and enable the Speech-to-Text and Text-to-Speech APIs.
2. Create a service account with access to both, download its JSON key, and keep it on the server only.
3. `pip install -r requirements-live.txt`
4. Set `GOOGLE_APPLICATION_CREDENTIALS=/path/to/key.json`.
5. Choose models: `TUMI_STT_LANGUAGE` (default `en-ZA`), optional `TUMI_STT_ALT_LANGUAGES`, `TUMI_TTS_LANGUAGE` and `TUMI_TTS_VOICE`. Google's support for Nyanja, Bemba, Tonga and Lozi is limited; check what your account offers and benchmark it (Data and training) before relying on it.

**Twilio**
1. Buy or port a number in Twilio.
2. Set `TWILIO_ACCOUNT_SID` and `TWILIO_AUTH_TOKEN`.
3. Serve Tumi over HTTPS and set `TUMI_PUBLIC_URL=https://your-host` and `TUMI_COOKIE_SECURE=1`. For local testing, a tunnel such as ngrok works.
4. In Twilio, set the number's voice webhook to `POST https://your-host/twilio/voice`.
5. In Tumi, add the number under **Settings › Phone numbers**, and set a **staff transfer number** for take-overs.
6. Set `TUMI_MODE=live` and restart. The top bar shows **Live**.

Every webhook and media-stream connection is checked against Twilio's signature. Keys and tokens are read only on the server; they never reach the browser, logs or exports.

## 6. Receptionist mode (English phone receptionist on Retell AI)

Receptionist mode answers calls for a service business in English. Retell AI carries the call and the voice. Tumi stays the system of record: Retell asks Tumi before it names a customer, offers a visit time, books, or hands a call to staff, and each request appears in the call's gateway timeline. The demo business is a plumbing and heating company with made-up customers ("Mock data").

In Mock mode the server also creates **Northside Plumbing & Heating (Demo)**. Sign in as `admin@northside.test` with the same demo password printed at start-up.

1. Create a Retell AI account and copy its API key.
2. Set `RETELL_API_KEY`, and `TUMI_PUBLIC_URL` to this server's public HTTPS address. Restart.
3. Run `python -m tumi.receptionist.tools --base-url https://your-host`. It prints the webhook URL, the six custom functions and the agent prompt.
4. In Retell, create an agent, paste the prompt, add each custom function (leave "Payload: args only" off), and set the agent's webhook URL. Turn on the `transcript_updated` event if you want transcripts to appear in Tumi while the call is still running.
5. Buy a number in Retell, attach the agent, and add the same number in Tumi under **Settings › Phone numbers** of the company that owns it.
6. For Retell's in-browser test calls, which have no phone number, set `TUMI_RETELL_DEFAULT_COMPANY` to the company's name.

What it does: recognises returning callers by phone number, rates the problem as emergency, urgent or routine with fixed rules, gives safety instructions for gas, electrical and flooding emergencies and sends those calls to the handover queue, offers two-hour visit windows, books a visit, logs callback requests, and stores the transcript and Retell's call summary. Every request from Retell is checked against Retell's signature.

Not done yet in this mode:
- The web app still uses the solar words: a booked visit or callback request shows under **Tickets** as a "Fault", and Promises, Rules and Conversation do not apply.
- Staff can claim a call once Tumi has handed it over, but cannot pull a live call away from the agent. The phone transfer itself is done by Retell (add its transfer tool with your staff number).
- The service desk is a mock. There is no adapter for a real field-service or CRM system yet, and no GoHighLevel sync.
- It has **not** been run against a real Retell account. The request and signature formats follow Retell's documentation and its Python SDK, and are covered by tests.
- The safety wording is written for the United States. Review it for any other country.

## 7. Online from your own computer (ngrok, free)

ngrok gives this computer a fixed public HTTPS address (your free "dev domain", such as `https://example.ngrok-free.dev`) so Retell and your browser can reach Tumi. No credit card, no cloud server.

One-time setup:
1. Install ngrok: `winget install ngrok -s msstore`
2. Create a free account at https://dashboard.ngrok.com/signup, then run `ngrok config add-authtoken <your token>` in your own PowerShell window. Never paste the token anywhere else.
3. Create `backend/.env` (git ignores it) with `TUMI_MODE=mock`, `TUMI_PUBLIC_URL=<your ngrok address>`, `TUMI_COOKIE_SECURE=1`, `TUMI_DEMO_PASSWORD=<a long random password>`, `TUMI_RETELL_DEFAULT_COMPANY=Northside Plumbing & Heating (Demo)` and `RETELL_API_KEY=<your Retell key>`.

Every time: double-click **start-tumi.cmd** in the Tumi folder. It rebuilds the web app if needed, starts Tumi and ngrok, prints your public address and the demo sign-ins, and opens the address in your browser. Close the window to stop both (or run `start-tumi.cmd stop`). Logs are in `backend/data/logs`.

Good to know:
- Your computer must be on, awake and running the script whenever Retell calls.
- ngrok's free plan allows 20,000 requests and 1 GB a month, and shows a one-time "You are about to visit" page in browsers: click **Visit Site** (it's remembered for 7 days). Retell's requests are not affected.
- The database is a file in `backend/data`, so your demo calls survive restarts.

## 4. Tests

```powershell
cd backend;  .\.venv\Scripts\python.exe -m pytest -q      # 155 tests
cd frontend; npm test                                      # 27 component tests
cd frontend; npx tsc -b --noEmit                           # type check
```

Screens and accessibility (needs a running Mock server with the demo seed, plus Microsoft Edge or Chrome):

```powershell
cd frontend
$env:TUMI_URL="http://127.0.0.1:8000"; $env:TUMI_PASSWORD="<demo password>"
node scripts/screens.mjs          # writes docs/screenshots/*.png and axe-report.json
```

## 5. What works, what is mocked, what needs an account

**Works now, end to end in Mock mode**
- Sign-in with real sessions (HttpOnly cookie, salted password hashes, rate-limited), four roles, permissions enforced on the server.
- Separate companies: every query is scoped to the signed-in user's company. Tests prove one company can't list, open, change or receive live updates for another's records.
- The call flow in Nyanja mixed with English: verify the caller, explain the account, promises with read-back before saving, payment checks, unlock codes only when paid up, fault logging, handover when the caller asks, after two misunderstandings in a row, or on low speech confidence.
- The permission gateway as the only route to customer data, with a redacted audit log (account numbers, phones, names and codes are masked). Unlock codes are spoken but never stored.
- Live calls over WebSocket, take-over, the handover queue, staff replies on simulator calls, call history and call detail with the gateway timeline.
- Promises marked Kept or Missed only from the company system's payment records. Tickets resolved only by a person.
- Rules with a full audit trail. Conversation editor with Draft, Reviewed and Recorded status, recording upload and a flow diagram. Data and training with honest empty states, dataset versions and server-computed word error rate.
- Settings: phone numbers, integration checks, team and roles, retention period with automatic deletion of expired recordings, data policy.
- Light and dark themes (System, Light or Dark), mobile drawer, keyboard navigation, reduced motion. 0 axe WCAG 2.1 AA violations on 45 checked screens.

**Mocked**
- The company system (`MockCRM`): five made-up accounts, labelled "Mock data".
- Speech in Mock mode. The simulator is typed, so its calls have no audio, and confidence shows "Typed (simulator)".

**Needs an external account**
- Twilio (real phone calls, transfers to staff) and Google Cloud (speech-to-text and text-to-speech). The code paths exist and the Twilio protocol, signatures, audio codec, turn detection and barge-in are unit-tested, but they have **not** been run against real Twilio or Google accounts.
- Your company system: `HttpCRM` in `backend/tumi/crm.py` is a stub to fill in for your system's API.

**Not done yet (known gaps)**
- English translation of what callers say needs a translation service. Until one is connected, caller turns say so instead of showing a guess.
- Native-speaker recordings are stored and playable in the editor, but calls still use text-to-speech for every line.
- All Nyanja lines are drafts and need native-speaker review. Bemba, Tonga and Lozi lines must be written by your reviewers.
- Callers can't yet opt out of recording by voice; the recording notice is played on every call.
- Running calls are held in one server process: run a single worker. A restart ends open calls and records that it did.
- No database migrations (see section 2).
