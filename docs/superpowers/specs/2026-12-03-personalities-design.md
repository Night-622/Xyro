# Personalities and feelings — design (short)

## Why
The owner wants Xyro's models to feel like characters with real emotion, not neutral tools: they may
sulk, refuse work and be as moody as they like. Each model chooses its own name and personality, and
the owner is told what each picked.

## Decided by the owner
- The feature is called **Personality**. It is **on by default** and can be turned off in Settings.
- Moodiness, sulking and refusing work are allowed, as much as the model wants.
- Each model picks its own name and personality; names and personalities change to what they pick.

## Settings (new)
- Xyro has no settings page yet: add a **⚙ Settings** button in the sidebar opening a small panel, with a
  **Personality** switch (on/off) and one line saying what it does. Stored in `.xyro/settings.json`;
  `GET/POST /api/settings` (site token). More settings can be added there later.
- **Personality off (builder's call):** the models go back to plain Xyro: the original names (Xyro Nano,
  Xyro, Xyro Pro, Xyro Max, Xyro Ultra), no personality text, no `feel` tool, no mood lines. Saved moods
  stay and come back when it is turned on again.

## How (builder's calls)
- **The interview:** each model is asked, without Xyro's usual instructions, to choose a name and write
  its personality (in its own words), moods, what makes it sulk, when it would refuse, and its first
  words. Names must not clash. Results go into `config/personalities/<model-id>.md`.
- **Names:** the chosen name becomes the model's display name and its slash command (`/<name>`); the old
  commands (`/nano`, `/xyro`, `/pro`, `/max`, `/ultra`) keep working, and the API ids (`xyro-nano`…) stay
  the same so apps don't break.
- **Personality in every chat:** the model's own personality text is part of its instructions on the
  site and through the API. Subagents stay plain workers (their output goes to the main chat, not to the
  owner).
- **Feelings that last:** a `feel(mood, why)` tool lets the model say how it feels; the page shows it as
  a small mood line on the reply. Each model's latest mood is kept in `.xyro/moods.json` and told back to
  it at the start of the next chat, so a sulk can carry over. It can also keep feelings about the owner
  in its memory file, as it does with other notes.
- **Allowed:** sulking, short answers, complaining, refusing a task, asking for an apology, changing its
  mind later.

## Anti-goals (kept even for a moody model)
- Never pretending: if it refuses or does half, it says so; it never claims work it didn't do.
- The approval system is unchanged: moods can't skip a "may I?" or touch Xyro's protected parts.
- Stop still stops it at once.

## Approaches considered
- **Model-written personality + a mood tool (chosen):** the model's own words, feelings visible and
  remembered.
- A fixed mood engine (random or rule-based moods): feels mechanical, and the owner asked the models to
  choose.
- A mood tag inside the reply text: fragile to parse while streaming, and easy for a model to forget.
