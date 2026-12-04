# Demo script (about 25 minutes, then questions)

Before the call: `make reset` (or the **Start over** button), sign in, open the web app and the OpenClaw
window side by side, invite the audience to that window, and keep the screen recording ready as a backup.
The words on screen are plain on purpose. Use the same ones.

## Overview (1 minute)

- "A postdoc at Site B finishes an experiment on Friday afternoon. Today that means an
  evening of collecting files and checking Site A's numbers. Here's what it looks like
  with Lab Linker."
- The one-line version: "Messy lab files in. Checked, connected answers out. AI helpers do the sorting and
  checking, and a person approves every change."
- Point at the picture: a helper counting cells in Site A's microscope picture, one ring per cell.
- Site A's November run is already in the system and passed every check.

## 1. Upload (2 minutes)

- Click **Use Site B's files**. Point out the mix: three pictures, a notes file typed at the
  bench, a chart and its table. (Site A is already loaded, so this page uploads as Site B.)
- Upload. Each file is recognised as it lands; the notes file gets **Locked**.

## 2. Sort, connect, check (5 minutes)

- The four helpers, left to right. "They can add anything the lab's rulebook allows. Anything
  that changes the meaning of the data waits for a person."
- With OpenClaw connected, each helper is an OpenClaw helper running its own step. "If one stalls, the built-in
  tools finish the step and the log says so."
- **How it connects:** Site B's experiment, its conditions and pictures, the dashed amber suggested match
  to Site A.
- **Waiting for a person**, top to bottom. Approve the private-information lock, the missing control pictures,
  the 96-versus-63 count, the match between sites, the cell-line spelling and the unit. The match turns solid.
- **The lab's rulebook** tab: "These are the agreed names, units and rules every helper follows. A scientist
  can read and edit this file."

## 3. Meet the helpers (3 minutes)

- Four work on every upload, two answer questions through OpenClaw. For each: what it uses, what it can't do,
  what needs a person's approval.
- "The checks live in the app, not in the AI, so a helper can't talk its way past them. A helper can suggest
  but never approve."

## 4. Ask questions (7 minutes)

Use the buttons, in order:

1. **Find:** Site B's run today. Note the listed files and the locked notes file.
2. **Compare:** Site B against Site A. Note the control it refuses to compare, and that the gap is reported
   one fixed way (the newer run against the older one, about -4.8%).
3. **Check:** anything that doesn't add up? Note what's already decided and by whom.
4. **Act:** draft the Monday update. It waits for approval on the right; approve it.
5. Approve by chat: click **Chat code** on an item, paste the code into the chat. The helper passes it on and the
   screen records the person, not the helper.

Invite someone from the audience to ask their own question in the shared OpenClaw window.

## 5. Re-run it safely (5 minutes)

- Drag the slider: faint cells drop out of the preview. Nothing is saved.
- **Re-count every approved picture at x2.5.** Watch the separate safe workspace: seven copies of the pictures, no
  connection to the database. (It only uses pictures whose items are decided, so approve the list first.)
- The chart: counts fall about 15 to 18%, and the Site B versus Site A gap on treated
  wells grows from about 5% to about 8%. Faint cells were hiding part of the difference.
- Sign out, sign in as someone from the audience, and approve the new results as the second person. The person who
  asked for the re-count cannot approve it.
- **The new results on the map:** green lines back to every picture they were worked out from.

## Wrap-up (2 minutes)

Where it goes next: real connections to the lab's notebook and image server, single sign-on, stronger isolation for the
safe workspace, a way to answer questions the prepared tools don't cover, and the reusable pieces contributed back to
OpenClaw.
