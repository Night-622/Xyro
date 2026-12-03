// Which tool calls change a file we can show a diff for, and where that file is.
// Mirrors ToolContext.resolve in xyro/tools/base.py. No vscode import: unit-tested with node --test.
import * as os from "os";
import * as path from "path";

/** Tools (xyro/tools/files.py) that write one text file, and the argument naming it. */
export const DIFF_TOOLS: Record<string, string> = {
  write_file: "path",
  edit_file: "path",
  copy_path: "destination",
  move_path: "destination",
};

const XYRO_FILES = "xyro files";

function norm(p: string): string {
  const r = path.resolve(p);
  return process.platform === "win32" ? r.toLowerCase() : r;
}

/** True if `child` is somewhere below `parent` (not the folder itself). */
export function isInside(child: string, parent: string): boolean {
  const rel = path.relative(norm(parent), norm(child));
  return !!rel && rel !== ".." && !rel.startsWith(".." + path.sep) && !path.isAbsolute(rel);
}

/** The absolute path a tool call will change, if it is a file inside the open folder; else null. */
export function diffTarget(tool: string, args: any, project: string | undefined): string | null {
  const arg = DIFF_TOOLS[tool];
  if (!arg || !project || !args || typeof args[arg] !== "string") return null;
  let raw = args[arg].trim().replace(/^"+|"+$/g, "");
  // like the server (os.path.expandvars / expanduser): %VAR% and a leading ~
  raw = raw.replace(/%([^%]+)%/g, (m: string, v: string) => process.env[v] ?? m);
  if (raw === "~" || raw.startsWith("~/") || raw.startsWith("~\\")) raw = os.homedir() + raw.slice(1);
  if (!raw) return null;
  let full: string;
  if (path.isAbsolute(raw)) {
    full = path.resolve(raw);
  } else {
    const first = raw.split(/[\\/]/)[0].toLowerCase();
    if (first === XYRO_FILES) return null;           // Xyro's own folder, not the project
    full = path.resolve(project, raw);
  }
  return isInside(full, project) ? full : null;
}
