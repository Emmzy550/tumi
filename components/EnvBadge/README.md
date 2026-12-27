# EnvBadge

The environment badge says whether the app is on mock services or real ones; it sits in the top bar on every screen.

- `t-chip t-env` with a `t-chip__dot`: Mock → `--warning`, Live → `--success`, Disconnected (WebSocket or provider lost) → `--danger`.
- The consumer provides the server's reported mode; never infer Live on the client.
