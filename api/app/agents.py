"""The six AI helpers: what each does, what it can use, and where it must stop.

This registry drives the Agents page in the web app and documents the OpenClaw
setup in openclaw/. The pipeline agents run on events inside the API; the
research and analysis agents run in OpenClaw and reach data only through the
API's tools, so the same guardrails apply to all six.
"""

AGENTS = [
    {
        "id": "intake", "name": "Intake helper", "runs_in": "Lab Linker pipeline", "trigger": "Every time files are uploaded",
        "job": "Files each original away so it can never be changed, works out what kind of file it is, and decides how private it looks.",
        "skills": ["lab-intake"], "tools": ["file-type check", "privacy check", "write-once file store"],
        "can": ["Store originals so they can't be edited", "Lock away a file that looks personal"],
        "cannot": ["Edit or delete an original", "Show a locked file to other helpers"],
        "approvals": ["Unlocking a locked file"],
        "model": "Claude Haiku 5.5 decides when to run it; the work itself is fixed code that gives the same answer every time",
    },
    {
        "id": "extraction", "name": "Reading helper", "runs_in": "Lab Linker pipeline", "trigger": "After intake",
        "job": "Picks the right tool for each kind of file: counts cells in pictures, reads the notes, reads the number tables, and matches each chart to its numbers.",
        "skills": ["lab-files"], "tools": ["cell counter", "note reader", "table reader", "chart matcher"],
        "can": ["Read files the intake helper cleared", "Write down the facts it found"],
        "cannot": ["Read locked originals (only blanked-out copies)", "Guess a value a tool did not produce"],
        "approvals": [],
        "model": "Claude Haiku 5.5 decides when to run it; the reading is done by fixed tools",
    },
    {
        "id": "linking", "name": "Connecting helper", "runs_in": "Lab Linker pipeline", "trigger": "After reading",
        "job": "Connects each fact to the right experiment on the map, and spots when another site ran the same protocol.",
        "skills": ["lab-graph"], "tools": ["rulebook lookup", "map writer", "cross-site matcher"],
        "can": ["Add connections the rulebook allows", "Suggest matches between the two sites"],
        "cannot": ["Match experiments across sites without a person's approval", "Invent a kind of connection the rulebook doesn't have"],
        "approvals": ["Matching experiments across sites"],
        "model": "Claude Haiku 5.5 decides when to run it; the rules come from the lab's rulebook",
    },
    {
        "id": "quality", "name": "Checking helper", "runs_in": "Lab Linker pipeline", "trigger": "After connecting",
        "job": "Checks every record against the lab's rulebook and leaves a note for a person about anything that needs a decision.",
        "skills": ["lab-review"], "tools": ["unit rules", "agreed names", "connection rules", "privacy rules"],
        "can": ["Leave a note with a suggested fix"],
        "cannot": ["Apply a fix on its own", "Quietly change or 'smooth' a value"],
        "approvals": ["Every correction"],
        "model": "Claude Haiku 5.5 decides when to run it; the checks are fixed rules",
    },
    {
        "id": "research", "name": "Question helper", "runs_in": "OpenClaw", "trigger": "A scientist asks a question",
        "job": "Answers questions about the data, compares the two sites, explains problems, reads protocol details from notes, builds cohorts across sources, ranks screen hits with public knowledge, and drafts the weekly update.",
        "skills": ["lab-research"], "tools": ["find_experiment", "compare_experiments", "recalculate", "check_data", "graph_neighbors", "draft_report", "find_protocol", "build_cohort", "triage_hits"],
        "can": ["Look things up through the approved tools", "Draft reports"],
        "cannot": ["Answer a number from memory", "Change the data", "Share a report without approval"],
        "approvals": ["Sharing a report"],
        "model": "Claude Sonnet 5.5 for ordinary data; a model that runs on the lab's own machines for restricted data",
    },
    {
        "id": "analysis", "name": "Re-run helper", "runs_in": "OpenClaw", "trigger": "A scientist asks for a new calculation",
        "job": "Re-runs a calculation, such as a stricter cell count, in a separate safe workspace and hands back a new set of results linked to the pictures it came from.",
        "skills": ["lab-analysis"], "tools": ["run_recount", "compare_experiments"],
        "can": ["Run approved kinds of calculation in a separate workspace", "Create a new set of results"],
        "cannot": ["Touch the originals", "Use the database from the workspace", "Publish results without a person's review"],
        "approvals": ["Publishing the new results"],
        "model": "Claude Sonnet 5.5 plans it; the calculation itself is fixed code",
    },
]
