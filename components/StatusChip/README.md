# StatusChip

Status chips name the state of a promise, ticket, gateway decision or Nyanja line in a word, with colour and an icon.

- Classes: `t-chip` + `t-chip--success | --warning | --danger | --primary | --outline`, a 14px `t-icon` first, then the word.
- Mapping: Kept/Allowed/Resolved/Recorded → success; Upcoming/Draft/Promise recorded → warning; Missed/Denied/Dropped → danger; Handed over/With staff/Reviewed → primary; Closed → outline.
- Never a chip of colour alone; never a status set by a timer, only by a stored event.
