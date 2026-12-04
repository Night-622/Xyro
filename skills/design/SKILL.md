---
name: design
description: Design screens, web pages, app UIs, posters and other graphics as live HTML frames on the Design page (design_frame). Use for any "design / mock up / make a landing page or screen" request; it is always on in Design page chats. Outside the Design page there is no design_frame: write the .html file to Xyro Files\Designs and suggest opening the Design page (/design).
---

# Designing with HTML frames

On the Design page every design is a **frame**: one complete HTML document you send with
`design_frame(name, html, device)`. It is shown live on a canvas at its device size
(desktop 1440x900, tablet 768x1024, phone 390x844) and the owner can export it as .html or .png.
Outside the Design page (no `design_frame` tool), write the same kind of file with `write_file`.

## Every frame is self-contained
- Start with `<!DOCTYPE html>`, `<meta charset="utf-8">` and
  `<meta name="viewport" content="width=device-width, initial-scale=1">`.
- All CSS in one `<style>` block in the `<head>`. No outside stylesheets or scripts, no frameworks,
  no build step. Small inline `<script>` only when the design needs it (tabs, a menu toggle).
- System font stacks always work: `"Segoe UI", system-ui, sans-serif`; `Georgia, serif`;
  `"Cascadia Code", Consolas, monospace`. Do not rely on web fonts loading.
- Images: icons and simple shapes as inline SVG; gradients, shadows and shapes in CSS. Photos and
  illustrations only if you made them (see Assets). Never hotlink random images from the web.
- The frame is shown in a locked-down iframe: no cookies, no storage, no forms that submit anywhere,
  no calls to Xyro. Buttons and links can look real but go nowhere (`href="#"`).
- **Big pages go in parts.** One reply can only hold so much: if the HTML is over about 8,000
  characters, send it as `design_frame` calls with `part` and `parts` (e.g. part 1 of 3: the head and
  CSS; part 2: the top half of the body; part 3: the rest). Split anywhere; the pieces are joined in
  order and the frame is saved when the last one arrives. Keep CSS tight (shared classes, CSS variables)
  so pages stay small.

## Make it look designed, not generated
- **Pick a direction first**: who it is for, one mood (calm, bold, playful, premium, neon…), one accent
  colour plus neutrals, one or two type sizes per level. Put them in CSS custom properties
  (`:root { --bg; --text; --accent; --radius; }`) and use them everywhere.
- **Modern layout**: CSS grid and flexbox, `max-width` containers (1100–1240 px on desktop) with
  generous padding, a clear spacing scale (4, 8, 12, 16, 24, 32, 48, 64, 96 px).
- **Type**: big confident headings (`clamp()` sizes), body 16–18 px, line-height 1.5–1.7, line length
  under ~75 characters. Use weight and size for hierarchy, not lots of colours.
- **Real copy**: write the actual words: product names, believable headlines, prices, feature lists,
  names in testimonials, labels on buttons. Never "Lorem ipsum" or "Feature 1".
- **Accessible contrast**: body text at least 4.5:1 against its background, large text 3:1. Light grey
  on white and dark grey on black fail. Visible focus styles on buttons and links.
- **Details that sell it**: consistent border radius, soft layered shadows, hover states, aligned edges,
  one clear primary button per section, icons the same size and stroke.
- **Fit the device**: design for the frame's width first. A phone frame is a phone screen (one column,
  44 px touch targets, bottom or hamburger navigation), not a squashed desktop.
- Pages are full pages: header, hero, the sections the brief needs, footer. Screens (app UIs) fill the
  frame exactly: `html, body { height: 100%; margin: 0 }`.

## Variations
When asked for several versions, make each one a **different direction**, not a recolour: change layout,
type, colour mood and imagery. Call `design_frame` once per variation with a short distinct name
(e.g. "Shop – A bold", "Shop – B minimal"). Then say in one or two lines how they differ.

## Changing a frame
When the owner selects a frame and asks for a change, its current HTML comes with the message. Change
what was asked, keep everything else as it was, and send the **whole** new document to `design_frame`
with the **same name** (that saves a new version; the old one stays for undo).

## Assets (models that can make images)
If `generate_image` is available and a photo or illustration would make the design better:
1. Make it with `generate_image`, saving it in the project's folder:
   `file_name: "Designs/<project>/assets/<short-name>.png"`, at about the size it is shown
   (e.g. 1280x720 for a hero, 512x512 for a card).
2. Use it in the frame as `<img src="assets/<short-name>.png" alt="…">` or
   `background-image: url('assets/<short-name>.png')`. Xyro puts the picture inside the frame when it
   is shown and exported.
Make few images (each takes a while): one hero image is usually enough. Without `generate_image`,
use CSS gradients, shapes and inline SVG instead.

## Before you finish
Check: self-contained, real copy, readable contrast, right width for the device, nothing overflowing
sideways. Reply briefly: what you made and one or two ideas for what to try next.
