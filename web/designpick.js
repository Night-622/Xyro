// "Point" on the Design page: a tiny script added to a frame only while it is shown (never saved) lets
// the owner click an element; the frame reports what was clicked with postMessage. The frame is
// untrusted, so the report is cleaned here and only ever used as text.

export const PICKER = `<script>(function(){var on=false,box=null;
function path(el){var p=[];while(el&&el.nodeType===1&&p.length<6){var s=el.tagName.toLowerCase();
if(el.id){p.unshift(s+'#'+el.id);break;}if(el.classList&&el.classList.length){s+='.'+Array.prototype.slice.call(el.classList,0,2).join('.');}
p.unshift(s);el=el.parentElement;}return p.join(' > ');}
window.addEventListener('message',function(e){if(e.source!==parent)return;var d=e.data||{};
if(d.xyroPoint!==undefined){on=!!d.xyroPoint;document.documentElement.style.cursor=on?'crosshair':'';if(!on&&box){box.remove();box=null;}}});
document.addEventListener('mouseover',function(e){if(!on)return;if(!box){box=document.createElement('div');
box.style.cssText='position:fixed;pointer-events:none;border:2px solid #2dd4bf;background:rgba(45,212,191,.12);z-index:2147483647;border-radius:3px';
document.documentElement.appendChild(box);}var r=e.target.getBoundingClientRect();box.style.left=r.left+'px';box.style.top=r.top+'px';
box.style.width=r.width+'px';box.style.height=r.height+'px';},true);
document.addEventListener('click',function(e){if(!on)return;e.preventDefault();e.stopPropagation();var t=e.target,r=t.getBoundingClientRect();
parent.postMessage({xyroPick:{tag:t.tagName.toLowerCase(),text:String(t.innerText||t.alt||t.value||'').slice(0,200),path:path(t),
x:Math.round(r.left+scrollX),y:Math.round(r.top+scrollY),w:Math.round(r.width),h:Math.round(r.height)}},'*');},true);})();</script>`;

/** The frame's HTML with the picker added (before </body>, or at the end). */
export function withPicker(html) {
  const s = String(html ?? "");
  const i = s.toLowerCase().lastIndexOf("</body>");
  return i >= 0 ? s.slice(0, i) + PICKER + s.slice(i) : s + PICKER;
}

/** A frame's report, cleaned: short strings and plain numbers only; null if it isn't a report. */
export function cleanPick(data) {
  const p = data && typeof data === "object" ? data.xyroPick : null;
  if (!p || typeof p !== "object") return null;
  const str = (v, n) => String(v ?? "").replace(/\s+/g, " ").trim().slice(0, n);
  const num = (v) => (typeof v === "number" && Number.isFinite(v) && Math.abs(v) < 100000 ? Math.round(v) : 0);
  const tag = str(p.tag, 20).toLowerCase();
  if (!/^[a-z][a-z0-9-]*$/.test(tag)) return null;
  return { tag, text: str(p.text, 200), path: str(p.path, 300), x: num(p.x), y: num(p.y), w: num(p.w), h: num(p.h) };
}

/** How the chip under the instruction box describes it. */
export function describePick(p) {
  return `<${p.tag}>${p.text ? ` "${p.text.length > 60 ? p.text.slice(0, 60) + "…" : p.text}"` : ""}`;
}
