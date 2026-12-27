# GatewayTimeline

A vertical timeline of every permission-gateway decision on a call: operation, allowed or denied, reason, time.

- `ol.t-timeline` › `li.t-timeline__item--allowed | --denied` › `t-timeline__mark` (check or x icon) + body with `t-timeline__head` (`t-timeline__op` in mono, a status chip, `<time>`) and `t-timeline__reason`.
- The consumer provides audit-log entries in order; reasons are the redacted text from the audit log, never raw customer data.
