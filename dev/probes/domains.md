# Domain probes — hidden decisions per domain

Read at the interview's decision tree (`befragung.md` step 3) only for the domains the phase touches. Each probe
names a decision teams tend to leave implicit. Pick the two or three that matter for this phase and put them into
the tree as questions or as looked-up facts — not a checklist to run through. A project may add its own probes in
`.dev/probes.md` (same format); read it too when present.

## Multi-tenant, organizations, accounts
- Can one person own or join several organizations, and does a second one inherit or reset anything (a trial,
  limits, settings)?
- Which fields only the server may set (plan, role, trial dates, tenant id), and what happens when a client sends them?
- When a request names a tenant or record by id, whose is it checked against — the session's active tenant or the named one?
- What do operators or support staff create or change on a customer's behalf, and which defaults do those records get?
- What happens to members, data and links when an organization is closed, downgraded or locked?

## Auth and sessions
- What ends a session (timeout, logout elsewhere, role or password change), and what does the user see?
- Impersonation or support access: allowed, logged, and which actions stay blocked?
- Unverified or invited users: what can they do before they confirm?

## Scheduling, dates and time zones
- Which time zone decides a day boundary or deadline: the user's, the organization's, or the server's?
- Is a period counted in calendar days or in 24-hour steps, and what exactly happens at the boundary instant?
- Daylight-saving changes and past or future dates: allowed, shifted, or rejected?
- Repeated or overlapping entries: merged, rejected, or kept?

## Units, measurement and rounding
- Which unit is stored and which is shown, and where does the conversion happen?
- For every new value shown in a second unit (feet, inches, °F): rounding direction (up, down, nearest) and step
  in that unit — the direction changes the meaning for limits and minimums.
- Are derived values computed from rounded or unrounded inputs?
- Built-in settings of a device or product that shift a result (factory focus or preset distance, calibration,
  tolerance): does every derived value include them?

## Payments, plans and trials
- Who may start, change or end a plan or trial, and can it be restarted?
- What stays available when a payment fails or a trial ends: read, export, nothing?
- Proration, refunds and taxes: in scope, or decided elsewhere?
- Which plan do manually created or migrated customers get?

## Files and uploads
- Size, type and count limits; what the user sees when one is exceeded.
- Who can see a file, for how long, and through which link?
- Scanning, retention and deletion when the owner or record goes away.

## Notifications
- Channel per event (in-app, e-mail, push) and who receives it.
- Frequency limits, quiet hours, and what happens to a notification whose cause disappeared.
- Wording rules (words that must not appear, tone, language of the recipient).

## APIs and pagination
- Stable order and page size; what a client sees when data changes between pages.
- Errors and limits: codes, rate limits, and what is retried.
- Versioning: which existing clients must keep working unchanged?

## Data import and export
- Formats, column mapping and what a bad row does (skip, stop, report).
- Duplicates and re-imports: update, skip, or create?
- What an export must contain for its legal or downstream purpose, and whether exporting records anything.
