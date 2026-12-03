# AI collaboration log: raw evidence

The report's AI collaboration log (section 5) is based on these files.

- `prompt.txt`: the exact prompt given to a fresh Claude (Sonnet) session on 2026-12-01 during the final
  review. It had no access to this project, so its answers are an honest "first version".
- `draft-answer.md`: its reply, verbatim.
- `check_drafts.py`: the script that proves each problem found in the drafts (timing leak, NaN in JSON,
  lost update) and runs the same cases against the shipped app.

The original build conversations (November) were not saved, so the log uses this recorded review instead
of reconstructing prompts from memory.
