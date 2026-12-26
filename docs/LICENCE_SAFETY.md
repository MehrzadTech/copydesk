# CopyDesk licence safety

How a CopyDesk licence is protected on a shop PC, and what someone could still try. Written for
Mehrzad Technologies (26 Dec 2026, desktop 0.5, cloud 0.4).

## What is protected

| Trick | What stops it |
| --- | --- |
| Editing the licence file (longer date, better plan, more modules) | The licence is signed with Ed25519. The PC holds only the public key, so any edit breaks the signature and CopyDesk refuses it. |
| Copying the licence file or the key to another PC | The licence names the PC's machine code (from the motherboard, Windows ID and first disk). On another PC it doesn't match. An activation key works on as many PCs as were paid for (1-PC key = 1 PC, 3-PC key = 3). Once those places are taken, the key is refused on any other PC until the admin frees a place. |
| Setting the PC clock back to stretch a licence | CopyDesk keeps the newest time it has seen in four places: the signed server time from the last online check, a sealed copy in the shop database, a sealed copy in a second file outside the CopyDesk folder (and the Windows registry), and the shop's own activity log. If the clock is set earlier than that (by more than 6 hours), new jobs stop until the right time is set. |
| Editing or winding back those saved times | Each copy carries a check value tied to the PC, so an edited copy is noticed. CopyDesk then stops new jobs until the PC goes online once and gets a fresh signed time from the server. |
| Never going online, so the server can't renew or stop the licence | A cloud licence needs one online check at least every 30 days. From 7 days before that, a banner asks the shop to connect. After 30 days without one, new jobs stop (the ledger, statements and backups stay open) until the PC checks in. |
| Using a stopped or expired licence for the owner's app | The cloud refuses daily totals from a PC whose licence is stopped or expired, so the owner's app shows nothing new. |
| A PC removed from a licence | The admin can free one PC's place (or all, with PC change). That PC is told at its next check-in and locks. |

## What an offline user could still do

Honest limits of any app that works without the internet:

- **Delete every local copy at once** (the database copy, the second file, the registry value and the
  activity log entries) and set the clock back. CopyDesk would then trust the clock again. The
  30-day online rule still applies, counted from the licence's issue date or the last signed server
  time, so this buys at most the rest of that 30-day window.
- **Keep the PC frozen near one date** by setting the clock back every day by hand. The saved time moves
  forward while CopyDesk runs, so this only works for the hours the app is closed.
- **Change CopyDesk's own program files** to skip the checks. The Windows installer (PyInstaller) makes
  this harder but not impossible for a skilled person. The real limits then are the ones on the
  server: no owner's app totals, no renewals, no phone pairing updates, and the PC's key is refused
  on any other PC.
- **Licences made offline with admin-tools/licence_tool.py** (no licence id) have no 30-day online rule,
  because they are meant for shops with no internet. Give those only to shops you trust, and with
  short end dates.

## What Mehrzad Technologies can do from /admin

- See every PC activated on a key (name, first seen, last check-in, app version) in Clients.
- Free one PC's place when a shop replaces a PC, or use PC change to free all and issue a new key.
- Stop a licence: each PC locks at its next check-in, and the cloud stops taking its totals.
- The Key log lists every key issued, every PC activated or freed, every payment approved and who did it.
