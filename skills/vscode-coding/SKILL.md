---
name: vscode-coding
description: Make careful, working code changes in a project folder (any language), the way a good engineer would in VS Code. Use for building features, fixing bugs, refactoring or setting up projects.
---

# Coding in a project

1. **Look first.** `list_files` the project, read the README and the files the change touches,
   and find how similar things are already done. Reuse existing helpers and follow the style.
2. **Plan small.** For anything bigger than a few lines, write a to-do list with `todo_write`.
   If the request is unclear in a way that changes what you'd build, ask one question.
3. **Change.** Use `edit_file` for focused edits and `write_file` for new files. Keep each edit
   small enough to explain in one line.
4. **Check.** Run the project's own build, linter or tests with `run_command` (the user approves
   each command). If there are none, run the code once in the simplest way. Read errors fully and
   fix the cause, not the symptom.
5. **Report.** Say what changed (file paths), how you checked it, and anything you couldn't check.

## Rules
- Never delete or overwrite work you haven't read.
- Don't add dependencies without saying why.
- Don't claim something works unless you ran it. If you couldn't, say so.
- For git: don't commit or push unless asked.
