// Pure helpers for getting around the site: chat groups, fuzzy matching, keyboard shortcuts.

const DAY = 86400000;

function startOfDay(d) { return new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime(); }

// Chats in groups, newest first inside each: Pinned, Today, Yesterday, Last 7 days, Older.
export function groupChats(list, now = new Date()) {
  const today = startOfDay(now);
  const groups = { Pinned: [], Today: [], Yesterday: [], "Last 7 days": [], Older: [] };
  const sorted = [...list].sort((a, b) => (b.updated || 0) - (a.updated || 0));
  for (const c of sorted) {
    const t = (c.updated || 0) * 1000;
    const label = c.pinned ? "Pinned" : t >= today ? "Today" : t >= today - DAY ? "Yesterday"
      : t >= today - 7 * DAY ? "Last 7 days" : "Older";
    groups[label].push(c);
  }
  return Object.entries(groups).filter(([, chats]) => chats.length).map(([label, chats]) => ({ label, chats }));
}

// 0 if the query's letters don't all appear in order; higher for substrings, word starts and runs.
export function fuzzyScore(query, text) {
  const q = (query || "").toLowerCase().trim(), t = (text || "").toLowerCase();
  if (!q) return 1;
  const at = t.indexOf(q);
  if (at >= 0) return 1000 - at + (at === 0 || /\W/.test(t[at - 1]) ? 200 : 0);
  let score = 0, ti = 0, run = 0;
  for (const ch of q) {
    const found = t.indexOf(ch, ti);
    if (found < 0) return 0;
    run = found === ti ? run + 1 : 0;
    score += 10 + run * 5 + (found === 0 || /\W/.test(t[found - 1]) ? 15 : 0) - Math.min(found - ti, 10);
    ti = found + 1;
  }
  return Math.max(1, score);
}

// Which site action a key press means. While typing, only Ctrl+K, Ctrl+B and Esc count.
export function matchShortcut(e, typing) {
  const k = (e.key || "").toLowerCase();
  const ctrl = e.ctrlKey || e.metaKey;
  if (ctrl && !e.altKey && k === "k") return "palette";
  if (ctrl && !e.altKey && k === "b") return "sidebar";
  if (k === "escape") return "close";
  if (typing || ctrl) return null;
  if (e.altKey && k === "n") return "new";
  if (e.altKey && k === "arrowup") return "prev";
  if (e.altKey && k === "arrowdown") return "next";
  if (!e.altKey && e.key === "/") return "focus";
  if (!e.altKey && e.key === "?") return "help";
  return null;
}

export const SHORTCUTS = [
  ["Ctrl+K", "Command palette: jump to any chat or action"],
  ["Alt+N", "New chat"],
  ["Alt+↑ / Alt+↓", "Previous / next chat"],
  ["Ctrl+B", "Show or hide the sidebar"],
  ["/", "Type a message"],
  ["Esc", "Close what's open"],
  ["?", "These shortcuts"],
];
