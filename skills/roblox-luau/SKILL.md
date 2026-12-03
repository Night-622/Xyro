---
name: roblox-luau
description: Write or fix Roblox Studio code in Luau (Scripts, LocalScripts, ModuleScripts, UI, RemoteEvents, DataStores). Use for any Roblox game, plugin or Studio scripting request.
---

# Roblox / Luau

## Before writing code
- Decide where each script runs and say so: **Script** (server, in ServerScriptService),
  **LocalScript** (client, in StarterPlayerScripts / StarterGui / StarterCharacterScripts) or
  **ModuleScript** (ReplicatedStorage if both sides need it, ServerStorage if server only).
- Name the exact place in the Explorer for every file, e.g. `ServerScriptService/PartSpawner`.

## Rules
- Use `game:GetService("Players")` etc., never `game.Players`.
- Use `task.wait`, `task.spawn`, `task.delay`, never `wait`, `spawn`, `delay`.
- Type-annotate with Luau types where it helps (`local function f(n: number): string`).
- Clients can't be trusted: validate every RemoteEvent / RemoteFunction argument on the server
  (type, range, ownership, rate). Never let the client say how much money/damage it gets.
- Use `:WaitForChild()` for things that replicate; don't use it on the server for server objects.
- DataStores: wrap calls in `pcall`, retry with backoff, save on `PlayerRemoving` and
  `game:BindToClose`, and use `UpdateAsync` for values that can race.
- Disconnect connections you no longer need; clean up per-player state on leave.
- Prefer `CollectionService` tags over looping through workspace by name.
- UI: use `UDim2.fromScale` and `UIAspectRatioConstraint` so it fits phones and PCs.

## Output
- One code block per script, headed with its type and Explorer path.
- When there are several scripts, offer to save them as files (`.server.lua`, `.client.lua`,
  `.lua` for modules, in a Rojo-style folder) and zip them if the user wants.
- End with 1-3 lines on how to test it in Studio (Play / Play Here / Run, and what to look for in Output).
- Prefer task.wait() over wait.
