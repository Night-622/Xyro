---
name: skill-creator
description: Create a new Xyro skill or improve an existing one. Use whenever the user says "make a skill", "teach yourself to...", "remember how to do X every time", or wants a repeatable way of doing a job.
---

# Making a skill

A skill is a folder in `skills/<name>/` with a `SKILL.md`. Only the `description` line sits in your
system prompt; the body is loaded with `load_skill` when a task matches. So the description decides
WHEN the skill is used, and the body decides HOW.

## 1. Find out what the skill is for
Ask, one question at a time, only what you can't work out yourself:
- What job should it do, and what does a good result look like?
- When should it kick in? Get 2-3 real example requests in the user's own words.
- Are there rules, formats, tools, file locations or styles it must follow?
- What should it never do?

If the user already explained it, play it back in 3-5 lines and ask "anything wrong or missing?"
instead of asking again.

## 2. Write it
- **name**: lowercase-with-dashes, short, e.g. `roblox-ui-builder`.
- **description**: one line, under ~250 characters: what it does + "Use when ..." with the trigger
  phrases from step 1. Be a little pushy so it gets picked: name the situations, not just the topic.
- **body** (Markdown), in this order:
  1. One paragraph: the goal and what a great result looks like.
  2. Steps to follow, numbered, in the imperative ("Read the file", "Ask for...").
  3. Rules and gotchas: the specific things a smart newcomer would get wrong.
  4. A short example of a request and the ideal output (or its outline).
- Keep it under ~400 lines. Put long reference material in extra files in the same folder and
  tell the body when to read them (`read_file skills/<name>/reference.md`).
- Explain *why* behind rules; it makes the skill work in cases you didn't foresee.

## 3. Test it before saving
Show the user the full draft. Then walk through one of their example requests as if the skill
were loaded, and show what you would do. Fix anything that looks off.

## 4. Save it
Call `save_skill(name, description, body)`. The user sees it and must approve: skills change how
Xyro behaves, so they always go through approval. After saving, tell the user the skill's name and
the kind of request that will trigger it.

## Improving an existing skill
`load_skill` it first, ask what went wrong or what's missing, change only what's needed, and save
with the same name.
