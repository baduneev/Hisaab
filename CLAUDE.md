# CLAUDE.md: Frontend Design Rules

> Read this before you design, build or restyle any UI in this project.
> These rules are not a style guide for one look. They are here so the work
> doesn't come out looking like every other AI-generated website.

---

## 0. The one-line brief

**Build interfaces that look like a specific person designed them for a specific product
and audience. They should be modern, attractive and easy to use, and nobody should be able
to swap the logo out and pass them off as some other startup's site.**

If a screen could belong to a fintech app, an AI bootcamp, a website builder and a
dev-tools startup all at once, it has failed. That's true however polished it looks.

---

## 1. What "vibe coded" looks like (study these, then don't make them)

These patterns come from real AI-generated sites we were shown as examples of what we
don't want. Treat every item as a **default to avoid**. Each one is fine when it's a
deliberate choice made for this brief, and it's a problem when it shows up just because
it's what usually shows up.

### Reference 1: "Setrex" (black and neon-lime SaaS template)
- Near-black background with **one acid-lime accent** on every button, badge and icon.
- A **glowing planet/Earth photo** behind a centered hero. It's stock imagery that
  means nothing.
- A **pill badge above the headline** ("● Introducing …"), and it contains a typo.
- A **huge centered headline** of empty promise: "Turn your big idea into a stunning website".
- A subheading **that's about a different product** (fintech copy on a website builder).
  It's filler nobody read.
- **Two pill CTAs** side by side: a filled accent "→ Get Started Now" and a white "See Pricing".
- A "Partnering with the world's leading enterprises" row of **"Logoipsum" placeholder logos**.
- **Bento cards** ("Easy Integration", "Together, We Create", "Complete Oversight") whose
  descriptions are **the same sentence copy-pasted** three times.
- A testimonial card with a **"CEO's Words" pill**, quote marks, an avatar and a company logo.
- **Stat cards** ("15+ Years of experiences", "98% Client satisfaction rate") with pill labels.
- Floating cursor tags ("You", "Alex", "Crish Paul") as a stand-in for "collaboration".
- A broken detail: a stray name ("Noah Ramirez") floating under the testimonial.

### Reference 2: "SampleCode" (dark AI-education site)
- **Chrome/3D abstract blobs** (springs, arrows, pyramids) floating around the hero.
- A two-line centered headline built from buzzwords: "Where Coding Meets AI, Education That Turns Bold Ideas Into Reality".
- **Generic blue particle-wave and glass-cube stock images** in every card.
- The **same card repeated** in several staggered carousel rows.
- A **5-step process row** with stock 3D icons and tiny unreadable captions.
- A **scrolling hashtag marquee** ("#AI Integration #Hands-on Pro…").
- Vague stats ("279+", "606+", "11%"). One of them makes the product look *bad*.
- A **giant empty section** titled "Technology" with nothing in it.
- A closing slogan in which **single words are bolded** ("**AI** Education opens the door…").

### Reference 3: Hungarian AI agency (teal-glow dark)
- A **radial teal glow** at the top center of a black page.
- A headline where **one word or phrase switches to an italic serif** ("*Intelligensebb AI-val*").
- A row of **four identical glass cards** with thin-line icons.
- A grid of **KPI tiles** (38%, 2.3x, −71%, 94%) plus a generic area chart.
- More stats in **italic serif numerals**.
- A CTA box with a glow border and another half-italic headline.

### Reference 4: "Looks Vibe Coded" (black, lime and grid)
- Black background with a **faint grid pattern** and **blurred green/purple glow blobs**.
- A small **monospace pill label** ("v1.0 — judge AI-built UIs").
- A headline with **one word in the accent color** ("Looks **vibe** coded?").
- A lime pill button with "→" plus a ghost button.
- A **stats row in monospace uppercase** ("23 PROJECTS · 1884 VOTES CAST · 68% AVG").

### Reference 5: builder.io (black and purple aurora)
- Black with a **soft purple/pink aurora gradient**.
- A **tracked-out ALL-CAPS colored eyebrow** ("INTRODUCING FUSION").
- A centered headline and an AI prompt box in the middle.
- A **grayscale logo marquee** under the hero.

### The pattern underneath all five
They aren't bad because they're dark. They're bad because **every decision is the
default one**. None of the choices are specific to the product, so the sites are
interchangeable.

---

## 2. Banned-by-default list (the "tells")

Don't use any of these unless the brief specifically calls for it **and** you can write
one sentence explaining why it suits *this* product. If you do use one, put that sentence
in a code comment.

**Color and surface**
- [ ] Near-black (#000, #0B0B0B, #111) background with one neon accent (lime, acid green, electric purple, cyan)
- [ ] Radial glow or aurora blobs behind the hero
- [ ] Faint grid or dot-matrix backgrounds used as filler
- [ ] Gradient text, gradient borders, glowing outlines
- [ ] Glassmorphism cards (`bg-white/5`, `border-white/10`, `backdrop-blur`) used everywhere
- [ ] Warm cream (#F4F1EA) with a serif and a terracotta accent (the *other* AI default)
- [ ] The same `rounded-2xl` and soft grey shadow on every element whatever its rank

**Typography**
- [ ] Inter, Geist, Poppins or system-ui picked because nothing else was considered
- [ ] **One word in a headline** given a different color, an italic serif, bold or gradient
- [ ] ALL-CAPS letter-spaced eyebrow labels above every section
- [ ] Monospace used for decoration on stat labels or badges
- [ ] Middle-dot meta strings ("A · B · C") and "WORD — fragment" labels
- [ ] "→" tacked onto every button and link

**Layout and components**
- [ ] A centered hero made of pill badge, giant headline, subheading and two pill CTAs
- [ ] "Trusted by / Partnering with leading enterprises" logo rows, **worst of all with placeholder logos**
- [ ] Bento grids of identical cards with icon, title and one-line blurb
- [ ] Stat rows ("10K+ users · 99.9% uptime · 24/7 support")
- [ ] Testimonial cards with quote, avatar, name, title and a "CEO's Words" style badge
- [ ] Numbered "01 / 02 / 03" or 3- to 5-step process rows when the content isn't really a sequence
- [ ] Logo or hashtag marquees
- [ ] A 4-column footer copied from a template
- [ ] Sections that exist only to fill space (an empty "Technology" block, for example)

**Imagery and motion**
- [ ] Stock planets, particle waves, glass cubes, chrome 3D shapes, neural-net glow
- [ ] Floating fake cursors or name tags to suggest "collaboration"
- [ ] Emoji or tinted-square Lucide icons as the main visual language
- [ ] Fade-and-slide-up on every section, and hover-lift on every card

**Copy**
- [ ] Words like "Seamless", "Unlock", "Supercharge", "Elevate", "Empower", "Next-gen", "Revolutionize", "Turn your big idea into…", "Where X meets Y"
- [ ] Lorem ipsum, "Logoipsum", or one blurb copy-pasted into several cards
- [ ] Copy describing a different product than the one being built
- [ ] Typos (one in the hero kills all credibility)
- [ ] Vague stats with no source or unit, or stats that make the product look worse

> **Quick test:** cover the logo and headline. If you can't tell what the product does
> or who it's for from the layout, color, type and imagery, start the design again.

---

## 3. What to do instead: the process

Do these steps **in order**, and don't write UI code until steps 1–3 are done.

### Step 1: Ground it in the subject
Write down, in 3 lines:
1. **What the product is** (concrete: "a booking app for independent barbers in Kathmandu", not "a SaaS platform").
2. **Who uses it and in what situation** (on a phone between clients? at a desk comparing data?).
3. **The one job of this screen** (book a slot, understand pricing, start a trial…).

If the brief leaves any of these unclear, propose a concrete answer and confirm it with the user before going further.

### Step 2: Mine the subject's world for visual ideas
List 5–10 materials, objects, textures, colors, vocabulary and rituals from the product's
real-world domain. A barber app might give you chrome clippers, striped poles, appointment
cards, handwritten chalkboards, the smell of talc. **Distinctive design comes from here,
not from other websites.**

### Step 3: Write a compact design plan
- **Color:** 4–6 named hex values drawn from Step 2, with a stated role for each (background, surface, ink, accent, signal). Choose light or dark *because of the context*, not by default.
- **Type:** 1–2 families picked on purpose (not the usual defaults), with a clear type scale. If you use two, make them clearly distinct. Keep body line length under about 75 characters.
- **Layout:** a sentence of layout concept plus an ASCII wireframe. Say where things align (left, center, asymmetric grid). Sketch at least **two** layout options and pick one.
- **Signature move:** the **one** memorable thing (an unusual hero interaction, a bold type treatment, a custom illustration style, a live product demo). Put your boldness here and keep everything else quiet.
- **Principles:** 3 rules unique to this product.

Then **review the plan against Section 2**. Ask yourself whether you'd have produced the
same plan for a different product. Rewrite every part where the answer is yes, and note what you changed.

### Step 4: Build with real content
- Write real, specific copy in plain language, from the user's point of view. Name things the way users would say them ("Manage notifications", not "Webhook config").
- Buttons say exactly what happens ("Book 3:30 pm", "Save changes"), and the same action keeps the same name throughout the flow.
- Use real or realistic data in tables, charts, and lists. Never ship lorem or Logoipsum.
- Give each section a job. If it has no job, cut it.

### Step 5: UX quality floor (not optional)
- **Hierarchy:** one primary action per screen, visually obvious within 3 seconds.
- **Navigation:** at most 5–7 top-level items; the current location is always visible.
- **States:** design loading, empty, error, success, and disabled states for every interactive component. Empty states tell people what to do next. Error messages say what went wrong and how to fix it, without apologizing.
- **Forms:** visible labels (not placeholder-only), inline validation, sensible input types, preserved input on error.
- **Responsive:** works at 360px, 768px, 1280px and 1440px+. On mobile the layout is *rethought*, not just stacked.
- **Accessibility:** WCAG AA contrast (4.5:1 for body text, 3:1 for large text and UI), visible keyboard focus, semantic HTML, alt text, a logical tab order, `prefers-reduced-motion` respected, tap targets at least 44px.
- **Performance:** optimized images, no layout shift, no huge decorative video or 3D that delays the content.
- **Motion:** only to show what changed or to draw attention to one moment. A single orchestrated reveal beats a dozen scattered animations.

### Step 6: Restraint pass
Before you call it done, take one accessory off: remove at least one decorative element,
effect or section that doesn't serve the brief.

---

## 4. Always check your work (required, every time)

**Never say the UI is "done" without running this loop.** Evidence comes before claims.

### 4a. Look at it
1. Run the app or page locally.
2. Take **real screenshots** (Playwright, Puppeteer, or the browser tool) at **360px, 768px and 1440px** wide, full page.
3. Open and look at every screenshot. Don't assume the code renders the way you meant.

Example (Playwright):
```bash
npx playwright screenshot --full-page --viewport-size=360,800  http://localhost:3000 shot-mobile.png
npx playwright screenshot --full-page --viewport-size=768,1024 http://localhost:3000 shot-tablet.png
npx playwright screenshot --full-page --viewport-size=1440,900 http://localhost:3000 shot-desktop.png
```

### 4b. Run the anti-vibe audit
Go through Section 2 item by item against the screenshots and the code. For each tell you find, either:
- **remove or replace it**, or
- keep it and give the one-sentence reason it suits this product.

Also check:
- [ ] Cover the logo: can you still tell what the product is from the design alone?
- [ ] Does the page have exactly **one** clear signature element?
- [ ] Is every piece of copy specific to this product, free of typos, and not duplicated?
- [ ] Is every section doing a job? Are there any empty or filler blocks?
- [ ] Do the stats and claims make sense and help the product?

### 4c. Run the UX and technical checks
- [ ] No console errors or warnings (check the browser console).
- [ ] Keyboard-only walkthrough: Tab through the page; focus is visible and the order is logical; modals trap and return focus.
- [ ] Automated accessibility scan (e.g. `npx @axe-core/cli http://localhost:3000`, or Lighthouse). Fix every serious or critical issue.
- [ ] Contrast checked for the actual color pairs used.
- [ ] Every interactive component shown in its loading, empty, error and success states.
- [ ] No horizontal scroll at 360px; nothing overlaps or gets clipped; images aren't distorted.
- [ ] Links and buttons go where they say they go.

### 4d. Fix, then check again
Fix what you found and **take the screenshots again**. Repeat until a full pass finds nothing.

### 4e. Report honestly
End with a short report:
- what the design concept and signature move are,
- which checks you ran and what they found,
- what you fixed,
- anything still not right, stated plainly. **Don't claim something is finished or passing when it isn't.**

---

## 5. Short version (if you read nothing else)

1. Work out what the product is, who it's for, and what this screen is for, before any pixels.
2. Take visual ideas from the product's own world, not from other SaaS sites.
3. Avoid dark-plus-neon, glow blobs, centered pill heroes, one colored word, logo rows, bento cards, stat rows, stock 3D, and buzzword copy, unless you can justify it in a sentence.
4. Pick one bold signature move and keep everything else calm, clear and usable.
5. Use real copy and real states, make it accessible, and make it work on mobile.
6. **Screenshot it, audit it against this file, fix it, check again, and only then say it's done.**
