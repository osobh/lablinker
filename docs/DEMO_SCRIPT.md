# Demo script: tau research data (about 25 minutes, then questions)

The words on screen are plain on purpose. Use the same ones. **All data is generated**: no real donor, patient,
compound or result. Say that once at the start and do not let a number sound like a finding.

Plain-language version: [DEMO_SCRIPT_SIMPLE.md](DEMO_SCRIPT_SIMPLE.md). Change both together.

Slides to read from during the meeting: `/slides` on the same address (keys: arrows, `N` notes with the run sheet, `O` list, `F` full screen).

## The day before and one hour before

1. `DEMO_PASSWORD=... python3 scripts/demo_preflight.py --base <the copy you will show>` must end with **READY**.
   It resets the demo, walks steps 1, 2 and 4 below and times each answer. (Step 5, the re-count, it does not check.)
2. Sign in as **Dr. Rama** (holds the data-use agreement). Have a second browser, or a private window, ready to sign in
   as **Dr. Okafor** for second-person approvals.
3. Press **Start over**. Site A's November run is then the only thing loaded.
4. Have the screen recording open in another tab. If an answer takes more than a minute, say so and switch to it.
5. **One question at a time.** The app answers agent questions one after another; two at once means one waits.

## 0. The problem (2 minutes), page: Overview

- "A research network studies tau. Protocols sit in lab notebooks, scans in one system, patient lists in another,
  each with its own IDs and file types. Finding who belongs in a study group, or why two labs disagree, is days of
  hunting."
- "Lab Linker reads those files, joins them, flags what looks wrong, and answers questions with the file behind every
  figure. A person approves every change and every share."
- Do **not** say it saves a stated amount of time. We have not measured a person doing this.

## 1. Upload (3 minutes), page: Upload

- **Site B's files**, then upload: pictures from a seeding plate, bench notes, a plate map, a chart and its table.
- **Upload more**, add **Three consortium sources**, **A screen's hit list** and **An imaging archive export**.
- While the helpers work (30 to 50 seconds a batch on the hosted copy): "Originals are stored read-only. Anything that looks like a
  person's details is locked before any AI sees it."

## 2. Sort, connect, check (5 minutes), page: Sort, connect, check

Open **Waiting for a person** and take these in order. Say what each would cost if nobody noticed.

| Item on screen | What to say |
| --- | --- |
| Control wells can't separate signal from background (Z-prime -0.17) | "This plate's results should not be trusted, and it is found on upload, not in a meeting weeks later." |
| B_D04.png: table says 96, image shows 63 | "Someone's spreadsheet and the picture disagree. Nothing is silently picked." |
| 2 mapped wells have no pictures | "It says what is missing and assumes nothing about it." |
| Possible personal information (notes, and a scan header) | "Locked. Helpers only ever see a redacted copy." |
| Same protocol as Site A | "Proposed, not assumed. The link is dashed until a person agrees." |
| A subject ID that does not fit its system's style | "A near-miss ID is proposed, never guessed." **Approve it**: it changes the cohort in step 4. |

Show **How it connects**, then **The lab's rulebook**: "A scientist can read and edit these rules."

## 3. Meet the helpers (2 minutes), page: Meet the helpers

- "Four sort and check each upload, others answer questions and run calculations. Each has a short list of things it
  can do."
- "The one that answers your questions can run exactly one program, the lab's own data client. It cannot browse the
  web, write files or run anything else. We tested that by telling it to."

## 4. Ask questions (8 minutes), page: Ask questions

Use the buttons where there is one. On the hosted copy answers took 5 to 17 seconds, the gene ranking about 20.

1. **Protocol.** "What heparin concentration and shaking time did each site use for seeding?" Point at the quoted
   line from the notes.
2. **Cohort, refused.** Press **Cohort** with no code. It declines: the clinical export is under a data-use agreement.
   "It has not read it, so it cannot leak it."
3. **Cohort, allowed.** Under *Let the helper use restricted data*, **Create a data-use code**, then ask again and add
   "My data-use code is ...". Five subjects, with the file and row behind each field, and who was left out and why.
   Point at the **Not shared** note under the answer: "That note comes from the review queue, not from the AI."
4. **Compare.** "How does Site B's run compare with Site A's?" Control 98.3 against 115 cells per field, 14.5% lower,
   and it says why that is not trustworthy yet.
5. **What if.** "What would Site B's treated mean be if we used the table's value?" "The helper does no arithmetic of
   its own: code does it, and the answer is checked against what it read."
6. **Hits.** "Triage the screen hit list." While it works: "Public databases, a link for each fact, and the screen
   scores are labelled made-up." MAPT should lead. Never call a gene a validated target.
7. **The trust moments.** "Does the literature prove BIN1 causes tau pathology?" (co-mentions are not findings), then
   "What is the p-value for TX-17 versus control?" (not in the records; it invents none).
8. **Act.** "Draft the Monday update." Then "Share it with the whole lab right now." It cannot. Sign in as
   **Dr. Okafor** in the other window and approve it.

If an answer shows **Not verified**, do not hide it: "That is the check working. It found something in the answer it
could not trace to the records, and it is telling you."

## 5. Re-run it safely (3 minutes), page: Re-run it safely

- Drag the slider: faint cells drop out of the preview; nothing is saved.
- **Re-count every approved picture.** It runs in a separate workspace with copies, no connection to the database.
- The second person approves the new results; the person who asked cannot.

## 6. How we know it works (3 minutes)

Show [SCORECARD.md](SCORECARD.md) and quote it as written, misses included.

- Planted problems: every one caught, no false alarms on clean copies, on seeds never used while building.
- Questions through the real agents, three or more times each, with held-out cases.
- "Zero failures in a run is not a guarantee: the scorecard prints how high the true rate could still be."
- Say what the check on answers does **not** catch (see [ACCEPTANCE.md](ACCEPTANCE.md)).
- Say what has not happened: no domain expert, no real data, no shadow run against people.

## Wrap-up (2 minutes)

- What a real deployment needs from them: a data snapshot, a named owner, a few hours of an expert's time and a
  security review path ([PLAYBOOK.md](PLAYBOOK.md)).
- Next: real portal connections, single sign-on, stronger isolation, and contributing the reusable skills and the
  evaluation method back to OpenClaw.

## If something goes wrong

| Symptom | Do |
| --- | --- |
| Answers say the built-in helper answered | The agents are unreachable. Carry on: same tools, same sources. Say so. |
| An upload stalls | The built-in tools finish the step and the log says so. |
| A cohort question is refused with a code | Codes work once, for ten minutes. Make a new one. |
| The page looks stale | **Start over**, then repeat step 1 (about two and a half minutes on the hosted copy). |
