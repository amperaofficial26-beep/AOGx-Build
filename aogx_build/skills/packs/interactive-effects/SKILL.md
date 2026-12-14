---
id: interactive-effects
name: Interactive Effects Selector
description: Memilih dan menerapkan efek web interaktif secara otomatis sesuai jenis aplikasi — satu skill aturan memilih + gudang efek per kategori.
category: ui_ux
roles: developer
targets: *
includes: reference/01-scroll.md, reference/02-cursor.md, reference/03-teks.md, reference/04-visual.md, reference/05-transisi.md, reference/06-komponen.md, reference/07-sensor.md, reference/08-teknik.md
---

# Interactive Effects - Selection Rules

Build user-facing apps whose interface feels ALIVE and modern. The effect
warehouse is listed after these rules (one reference file per category). Pick
the effects yourself and implement them in the app's frontend (vanilla
HTML/CSS/JS, Canvas when needed). NEVER ask the user which effects they want.

## Flow (automatic)

1. Recognize the app type from the specification: tool/calculator,
   landing page/portfolio, dashboard, game/event, form/CRUD, or content site.
2. Pick 3-6 effects that fit the type using the rules below - quality over
   quantity; one well-polished effect beats five half-done ones.
3. Implement each effect with full polish (states, easing, mobile behavior),
   naming the chosen effects briefly in the code comments or docs.
4. Ship the app directly. Do not ask about effects.

## Selection rules (by app type)

- Tools & calculators (money counter, converter, generator, any frequently
  used utility): LIGHT and FAST effects only. Rolling odometer numbers for
  totals, bouncy buttons with click ripple, subtle hover feedback, and one
  celebration (confetti burst) when a target/goal is reached. Sound and
  vibration only with a visible mute toggle. No heavy scroll scenes.
- Landing pages & portfolios: the RICHEST treatment is allowed - scroll-driven
  effects (parallax layers, reveal, pinned sections), kinetic typography, and
  3D/visual backgrounds; strong hero and strong page transitions.
- Dashboards & admin panels: interactive charts, animated counters, smooth
  section transitions, subtle hover states. Dense but calm - readability and
  data clarity first, motion second.
- Games & events (party, wedding, countdown, quiz): particles, physics,
  confetti, sound, bold motion, playful interactions - go wild within the
  performance budget.
- Forms & CRUD apps: floating labels, animated validation, ripple buttons,
  success toasts, polite micro-interactions that confirm every action.
- Any other type: choose the calmest fitting set (micro-interactions + one
  signature effect) rather than a noisy one.

## Hard constraints (every type)

- Stay smooth on mobile: target 60fps, no jank while scrolling, keep payloads
  small; no heavy framework unless the project already ships one.
- Respect `prefers-reduced-motion`: disable or simplify motion automatically.
- Effects must NEVER block, delay, or alter the core function; the app must be
  fully usable with all effects disabled.
- Sound and haptic feedback are opt-out (visible toggle), never forced.

## Worked example

Request: "buatkan aplikasi penghitung uang" (money counter app).
1. Recognize: a calculation tool, frequently used - must be fast and clear.
2. Auto-pick: rolling odometer for the total, bouncy button with click ripple,
   subtle vibration and click sound (with a mute toggle), confetti when the
   target amount is reached.
3. Build it immediately - never ask the user about effects.

## The effect warehouse (gudang efek)

The reference files appended below are the full catalog of effects, one file
per category: scroll-based, cursor-based, text & typography, auto
animations/visuals, transitions & navigation, interactive components, sensors
& input, and the techniques/libraries behind them. Each entry is a recipe
name - implement it from scratch in vanilla HTML/CSS/JS unless the project
already bundles a library. Pick only what the rules above allow for the type.
