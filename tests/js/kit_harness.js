// E2E harness UI-kit komposer (tanpa browser): injeksi iframe komponen → kit
// menyuntik ke parent → klik kartu → payload postMessage diperiksa.
//
// Menangkap regresi deadlock flag (kartu & tombol mati di browser sementara
// pytest Python tetap lulus). Jalankan manual:
//
//   npm install jsdom          # sekali saja, di direktori mana pun
//   node tests/js/kit_harness.js
//
// Fixtures kartu di bawah meniru markup chat_ui.py (satu baris, class & data
// attrs yang sama). Bila kontrak markup kartu berubah, perbarui juga fixture
// dan assert di test_composer_kit_injection_cannot_deadlock_on_kit_flag.
"use strict";

const { JSDOM, VirtualConsole } = require("jsdom");
const fs = require("fs");
const path = require("path");

const repo = path.resolve(__dirname, "..", "..");
const composerHtml = fs.readFileSync(path.join(repo, "aogx_build", "composer", "index.html"), "utf8");

const actions = (step, enabled) =>
  `<div class="aogi-card-actions">` +
  `<button type="button" class="aogi-card-confirm" data-step="${step}" data-act="confirm"${enabled ? "" : " disabled"}>Konfirmasi</button>` +
  `<button type="button" class="aogi-card-skip" data-step="${step}" data-act="skip">Lewati</button>` +
  `</div>`;

const formatCard =
  `<div class="aogi-card" data-step="format">` +
  `<div class="aogi-card-grid">` +
  `<button type="button" class="aogi-card-opt" data-step="format" data-value="html">Website HTML</button>` +
  `<button type="button" class="aogi-card-opt" data-step="format" data-value="webapp">Web Application</button>` +
  `</div>` + actions("format", false) + `</div>`;

const featuresCard =
  `<div class="aogi-card" data-step="features">` +
  `<div class="aogi-feat"><div class="aogi-feat-name">Sistem login dan registrasi</div>` +
  `<div class="aogi-feat-seg">` +
  `<button type="button" class="aogi-prio" data-step="features" data-feature="Sistem login dan registrasi" data-value="wajib">Wajib</button>` +
  `<button type="button" class="aogi-prio" data-step="features" data-feature="Sistem login dan registrasi" data-value="diinginkan">Diinginkan</button>` +
  `</div></div>` + actions("features", true) + `</div>`;

const backendCard =
  `<div class="aogi-card" data-step="backend">` +
  `<button type="button" class="aogi-card-li" data-step="backend" data-value="supabase">Supabase</button>` +
  `<button type="button" class="aogi-card-li" data-step="backend" data-value="local">Local Storage</button>` +
  actions("backend", false) + `</div>`;

const parentHtml = `<!DOCTYPE html><html><head></head><body>
<div class="aogi-msg aogi-reveal" data-testid="stMarkdownContainer">
  <div data-testid="stMarkdown"><p>hai</p></div>
  <div data-testid="stMarkdown">${formatCard}</div>
  <div data-testid="stMarkdown">${featuresCard}</div>
  <div data-testid="stMarkdown">${backendCard}</div>
</div></body></html>`;

const vc = new VirtualConsole();
vc.on("jsdomError", (e) => console.log("[jsdomError]", e.message));
const dom = new JSDOM(parentHtml, {
  runScripts: "dangerously",
  pretendToBeVisual: true,
  url: "http://localhost:8501/",
  virtualConsole: vc,
});
const win = dom.window;
const doc = win.document;

// Iframe komponen: Streamlit memuat index.html komposer ke dalam iframe.
const iframe = doc.createElement("iframe");
iframe.setAttribute("data-testid", "stCustomComponentV1");
doc.body.appendChild(iframe);
const idoc = iframe.contentDocument;
idoc.open();
idoc.write(composerHtml);
idoc.close();

const results = [];
const check = (name, cond, extra) => results.push((cond ? "PASS " : "FAIL ") + name + (extra ? " :: " + extra : ""));
const sent = [];
win.addEventListener("message", (e) => {
  if (e.data) sent.push(e.data);
});
const parseVal = (m) => (typeof m.value === "string" ? JSON.parse(m.value || "{}") : m.value || {});

check("kit injected (flag v2)", win.__aogiChatUi === "v2", "flag=" + win.__aogiChatUi);
check("composer bridge registered", !!(win.__aogiComposer && typeof win.__aogiComposer.card === "function"));

// 1) format: pilih html -> confirm
const opt = doc.querySelector('.aogi-card[data-step="format"] .aogi-card-opt');
check("opt ditemukan", !!opt);
if (opt) {
  opt.dispatchEvent(new win.MouseEvent("click", { bubbles: true }));
  check("klik opt -> .selected", opt.classList.contains("selected"));
  const conf = doc.querySelector('.aogi-card[data-step="format"] .aogi-card-confirm');
  check("confirm enabled", conf && !conf.disabled);
  if (conf) conf.dispatchEvent(new win.MouseEvent("click", { bubbles: true }));
}
// 2) fitur: klik prioritas
const prio = doc.querySelector('.aogi-card[data-step="features"] .aogi-prio[data-value="wajib"]');
check("prio ditemukan", !!prio);
if (prio) prio.dispatchEvent(new win.MouseEvent("click", { bubbles: true }));
// 3) backend: pilih supabase (visual), lalu Lewati
const bopt = doc.querySelector('.aogi-card[data-step="backend"] .aogi-card-li[data-value="supabase"]');
check("backend opt ditemukan", !!bopt);
if (bopt) {
  bopt.dispatchEvent(new win.MouseEvent("click", { bubbles: true }));
  check("backend .selected", bopt.classList.contains("selected"));
}
const skip = doc.querySelector('.aogi-card[data-step="backend"] .aogi-card-skip');
check("skip ditemukan", !!skip);
if (skip) skip.dispatchEvent(new win.MouseEvent("click", { bubbles: true }));

setTimeout(() => {
  const payloads = sent.map(parseVal);
  const fmt = payloads.find((p) => p.card && p.card.step === "format");
  check("confirm kirim payload format", fmt && fmt.card.value === "html", JSON.stringify(fmt));
  const feat = payloads.find((p) => p.card && p.card.step === "features");
  check("prio kirim payload fitur", feat && feat.card.priority === "wajib" && !!feat.card.feature, JSON.stringify(feat));
  const sk = payloads.find((p) => p.card && p.card.value === "__skip");
  check("skip kirim __skip", !!sk, JSON.stringify(sk));
  // 4) kartu terjawab (done) harus no-op
  const before = sent.length;
  const doneCard = doc.createElement("div");
  doneCard.className = "aogi-card done";
  doneCard.innerHTML = '<button class="aogi-card-confirm">OK</button>';
  doc.body.appendChild(doneCard);
  doneCard.querySelector(".aogi-card-confirm").dispatchEvent(new win.MouseEvent("click", { bubbles: true }));
  setTimeout(() => {
    check("kartu done no-op", sent.length === before, `before=${before} after=${sent.length}`);
    console.log(results.join("\n"));
    const fails = results.filter((r) => r.startsWith("FAIL"));
    console.log(fails.length === 0 ? "\nALL PASS" : `\n${fails.length} FAILED`);
    process.exit(fails.length === 0 ? 0 : 1);
  }, 40);
}, 40);
