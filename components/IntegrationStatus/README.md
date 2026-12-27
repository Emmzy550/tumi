# IntegrationStatus

Connection status for Twilio, Google Cloud and the solar company's system on Settings.

- `t-card t-integration`: name, then either setup steps (`ol`, env var names in `code`) or last-check details; a status chip on the right.
- Status comes from a real server-side check. No credentials → "Not connected" with steps; never a fake success, never a key in the browser.
