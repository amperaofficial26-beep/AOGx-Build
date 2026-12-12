// E2E harness UI-kit komposer (tanpa browser): injeksi iframe komponen → kit
// menyuntik ke parent → posisi dock, animasi masuk per token kartu, klik kartu,
// animasi debu + payload postMessage diperiksa.
//
// Menangkap regresi yang tidak terlihat dari pytest Python:
//   * deadlock flag kit (kartu & tombol mati di browser),
//   * kartu kedua tidak muncul karena animasi hanya bergantung atribut
//     sekali-pakai,
//   * dock muncul terlalu tinggi karena memakai tepi kontainer komponen,
//   * debu rontok tidak muncul saat kartu dijawab.
//
// Jalankan manual:
//   npm install jsdom          # sekali saja, di direktori mana pun
//   node tests/js/kit_harness.js
//
// Fixtures kartu meniru markup chat_ui.py (class & data attrs yang sama). Bila
// kontrak markup kartu berubah, perbarui juga fixture dan assert di
// test_composer_kit_injection_cannot_deadlock_on_kit_flag.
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

const stackCard =
  `<div class="aogi-card" data-step="stack">` +
  `<button type="button" class="aogi-card-li" data-step="stack" data-value="react">React + Vite</button>` +
  actions("stack", false) + `</div>`;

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

const dock = (token, card) =>
  `<div class="aogi-card-dock aogi-card-dock--card" data-aogi-dock data-aogi-card="${token}"` +
  ` style="position:fixed;left:50%;bottom:178px;width:min(710px,calc(100vw - 32px));z-index:998">${card}</div>`;

const parentHtml = `<!DOCTYPE html><html><head></head><body>
<div class="aogi-msg aogi-reveal" data-testid="stMarkdownContainer">
  <div data-testid="stMarkdown"><p>hai</p></div>
  <div data-testid="stMarkdown">${dock("format-1", formatCard)}</div>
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

const rect = (top, left, width, height) => ({ top, left, width, height, right: left + width, bottom: top + height, x: left, y: top });

// Iframe komponen: Streamlit memuat index.html komposer ke dalam iframe.
// Kontainer komponen di halaman asli jauh lebih tinggi dari kotak input (ada
// padding 124px untuk panel lampiran) — inilah sumber bug "kartu terlalu tinggi".
const iframe = doc.createElement("iframe");
iframe.setAttribute("data-testid", "stCustomComponentV1");
iframe.setAttribute("title", "aogx_composer");
iframe.getBoundingClientRect = () => rect(400, 300, 710, 276);
const container = doc.createElement("div");
container.setAttribute("data-testid", "stElementContainer");
container.appendChild(iframe);
doc.body.appendChild(container);

const idoc = iframe.contentDocument;
idoc.open();
const iwin = idoc.defaultView;
iwin.Element.prototype.getBoundingClientRect = function () {
  if (this.classList && this.classList.contains("box")) return rect(124, 0, 710, 146);
  return rect(0, 0, 710, 276);
};
idoc.write(composerHtml);
idoc.close();

const results = [];
const check = (name, cond, extra) => results.push((cond ? "PASS " : "FAIL ") + name + (extra ? " :: " + extra : ""));
const sent = [];
win.addEventListener("message", (e) => {
  if (e.data) sent.push(e.data);
});
const parseVal = (m) => (typeof m.value === "string" ? JSON.parse(m.value || "{}") : m.value || {});

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

async function main() {
  await sleep(80); // beri waktu kit menyuntik + scan pertama

  check("kit injected (flag v7)", win.__aogiChatUi === "v7", "flag=" + win.__aogiChatUi);
  check("composer bridge registered", !!(win.__aogiComposer && typeof win.__aogiComposer.card === "function"));

  // 1) Posisi dock: menempel kotak input, bukan tepi kontainer komponen.
  const dockEl = doc.querySelector(".aogi-card-dock");
  check("dock ditemukan", !!dockEl);
  const expectBottom = Math.round(win.innerHeight - (400 + 124) + 10) + "px";
  check("dock menempel kotak input", dockEl.style.bottom === expectBottom, `bottom=${dockEl.style.bottom} harap=${expectBottom}`);
  check("dock sejajar tengah komposer", dockEl.style.left === "655px", "left=" + dockEl.style.left);
  check("dock selebar komposer", dockEl.style.width === "710px", "width=" + dockEl.style.width);
  check("animasi masuk dipasang JS", dockEl.classList.contains("aogi-dock-in"));
  // Area padding transparan komposer harus dipotong saat ada kartu, kalau tidak
  // iframe menelan klik tombol kartu (bug "Konfirmasi format tidak bisa diklik").
  check("halaman induk ditandai dock terbuka", win.document.documentElement.classList.contains("aogi-dock-open"));
  check(
    "tinggi padding komposer dilaporkan",
    win.document.documentElement.style.getPropertyValue("--aogi-composer-padtop") === "124px",
    "var=" + win.document.documentElement.style.getPropertyValue("--aogi-composer-padtop")
  );

  // Ruang bawah area scroll = tinggi kolom input sebenarnya (768 - (400+124) + 18).
  check(
    "ruang bawah area scroll dilaporkan",
    win.document.documentElement.style.getPropertyValue("--aogi-composer-space") === "262px",
    "var=" + win.document.documentElement.style.getPropertyValue("--aogi-composer-space")
  );

  // Panel lampiran/pengaturan membuka area padding itu lagi.
  const plus = idoc.getElementById("plus");
  plus.dispatchEvent(new win.MouseEvent("click", { bubbles: true }));
  check("panel terbuka -> clip dilepas", win.document.documentElement.classList.contains("aogi-composer-panel"));
  plus.dispatchEvent(new win.MouseEvent("click", { bubbles: true }));
  check("panel tertutup -> clip aktif lagi", !win.document.documentElement.classList.contains("aogi-composer-panel"));

  // 2) Kartu kedua: token baru → dock harus beranimasi masuk lagi.
  dockEl.classList.remove("aogi-dock-in");
  dockEl.setAttribute("data-aogi-card", "stack-2");
  dockEl.querySelector(".aogi-card").classList.add("aogi-shatter", "aogi-sending");
  dockEl.innerHTML = stackCard;
  await sleep(450);
  check("kartu kedua beranimasi masuk", dockEl.classList.contains("aogi-dock-in"));
  check("status rontok kartu lama dibersihkan", !dockEl.querySelector(".aogi-card").className.includes("shatter"));

  // 3) Dock ganda (elemen lama belum dibuang Streamlit) → hanya yang terakhir tampil.
  const ghost = doc.createElement("div");
  ghost.className = "aogi-card-dock";
  ghost.setAttribute("data-aogi-card", "ghost");
  ghost.innerHTML = formatCard;
  dockEl.parentNode.insertBefore(ghost, dockEl);
  await sleep(450);
  check("dock lama disembunyikan", ghost.style.display === "none", "display=" + ghost.style.display);
  check("dock aktif tetap tampil", dockEl.style.display !== "none");

  // 4) format: pilih html -> confirm (payload tertunda + debu)
  const opt = dockEl.querySelector('.aogi-card[data-step="stack"] .aogi-card-li');
  check("opt ditemukan", !!opt);
  let confirmBtn = null;
  if (opt) {
    opt.dispatchEvent(new win.MouseEvent("click", { bubbles: true }));
    check("klik opt -> .selected", opt.classList.contains("selected"));
    confirmBtn = dockEl.querySelector('.aogi-card[data-step="stack"] .aogi-card-confirm');
    check("confirm enabled", confirmBtn && !confirmBtn.disabled);
    if (confirmBtn) confirmBtn.dispatchEvent(new win.MouseEvent("click", { bubbles: true }));
  }

  await sleep(120);
  const answered = dockEl.querySelector('.aogi-card[data-step="stack"]');
  check("confirm -> .aogi-shatter", !!(answered && answered.classList.contains("aogi-shatter")));
  check("confirm -> .aogi-sending (guard klik ganda)", !!(answered && answered.classList.contains("aogi-sending")));
  const layers = doc.querySelectorAll(".aogi-dust-layer");
  check("butiran debu spawn", layers.length >= 1, "layers=" + layers.length);
  if (layers.length) {
    const parts = layers[0].querySelectorAll("span");
    check("partikel debu >= 40", parts.length >= 40, "n=" + parts.length);
    check("partikel punya jarak jatuh", !!(parts[0] && parts[0].style.getPropertyValue("--fall")));
  }
  check("payload belum terkirim saat animasi", sent.map(parseVal).every((p) => !(p.card && p.card.step === "stack")));

  await sleep(700);
  const payloads = sent.map(parseVal);
  const st = payloads.find((p) => p.card && p.card.step === "stack");
  check("confirm kirim payload stack (tertunda)", !!(st && st.card.value === "react"), JSON.stringify(st));

  // 5) Fitur: klik prioritas langsung terkirim (tanpa debu).
  const featuresHost = doc.createElement("div");
  featuresHost.setAttribute("data-testid", "stMarkdown");
  featuresHost.innerHTML = featuresCard;
  doc.body.appendChild(featuresHost);
  const prio = featuresHost.querySelector(".aogi-prio[data-value='wajib']");
  check("prio ditemukan", !!prio);
  if (prio) prio.dispatchEvent(new win.MouseEvent("click", { bubbles: true }));
  await sleep(60);
  const prioPayload = sent.map(parseVal).find((p) => p.card && p.card.step === "features");
  check("prio payload langsung terkirim", !!(prioPayload && prioPayload.card.priority === "wajib"), JSON.stringify(prioPayload));

  // 6) Kasus pengguna: kartu format SUDAH terpilih (preselect server-side) dan
  //    tombol Konfirmasi langsung diklik tanpa memilih opsi dulu. Payload wajib
  //    membawa value opsi yang terpilih, bukan undefined.
  const preDock = doc.createElement("div");
  preDock.className = "aogi-card-dock aogi-card-dock--card";
  preDock.setAttribute("data-aogi-dock", "");
  preDock.setAttribute("data-aogi-card", "format-preselect");
  preDock.innerHTML =
    `<div class="aogi-card" data-step="format">` +
    `<div class="aogi-card-grid">` +
    `<button type="button" class="aogi-card-opt selected" data-step="format" data-value="html">Website HTML</button>` +
    `<button type="button" class="aogi-card-opt" data-step="format" data-value="webapp">Web Application</button>` +
    `</div>` + actions("format", true) + `</div>`;
  doc.body.appendChild(preDock);
  await sleep(450);
  const preConfirm = preDock.querySelector(".aogi-card-confirm");
  check("kartu preselect: tombol konfirmasi aktif", !!preConfirm && !preConfirm.disabled);
  if (preConfirm) preConfirm.dispatchEvent(new win.MouseEvent("click", { bubbles: true }));
  await sleep(750);
  const prePayload = sent.map(parseVal).find((p) => p.card && p.card.step === "format");
  check(
    "preselect terkirim tanpa pilih opsi",
    !!(prePayload && prePayload.card.value === "html"),
    JSON.stringify(prePayload)
  );
  check("preselect -> kartu rontok", preDock.querySelector(".aogi-card").classList.contains("aogi-shatter"));

  // 7) Dock hilang -> tanda di halaman induk ikut dilepas.
  doc.querySelectorAll('.aogi-card-dock').forEach((node) => {
    if (node.parentNode) node.parentNode.removeChild(node);
  });
  await sleep(450);
  check("dock hilang -> tanda dilepas", !win.document.documentElement.classList.contains("aogi-dock-open"));

  // 8) Pesan baru: gulir ke bawah bila pengguna sedang di bawah, dan JANGAN
  //    rampas posisi gulir bila pengguna sedang membaca pesan lama.
  const mainScroll = doc.createElement("div");
  mainScroll.setAttribute("data-testid", "stMain");
  Object.defineProperty(mainScroll, "scrollHeight", { value: 1000, writable: true, configurable: true });
  Object.defineProperty(mainScroll, "clientHeight", { value: 600, configurable: true });
  Object.defineProperty(mainScroll, "scrollTop", { value: 400, writable: true, configurable: true });
  doc.body.appendChild(mainScroll);
  await sleep(450);
  const freshMsg = doc.createElement("div");
  freshMsg.className = "aogi-msg";
  doc.body.appendChild(freshMsg);
  await sleep(450);
  check("pesan baru -> auto-scroll ke bawah", mainScroll.scrollTop === 1000, "scrollTop=" + mainScroll.scrollTop);

  // Log build tumbuh (tinggi konten bertambah) tanpa pesan baru: tetap ikut.
  mainScroll.scrollTop = 1000;
  mainScroll.scrollHeight = 1400;
  await sleep(450);
  mainScroll.scrollHeight = 1800;
  await sleep(450);
  check("log tumbuh -> auto-scroll", mainScroll.scrollTop === 1800, "scrollTop=" + mainScroll.scrollTop);

  mainScroll.scrollTop = 0; // pengguna menggulung ke atas
  await sleep(450);
  const olderMsg = doc.createElement("div");
  olderMsg.className = "aogi-msg";
  doc.body.appendChild(olderMsg);
  mainScroll.scrollHeight = 2200;
  await sleep(450);
  check("pengguna di atas -> gulir tidak dirampas", mainScroll.scrollTop === 0, "scrollTop=" + mainScroll.scrollTop);

  // 9) Action bar di bawah pesan AI (salin/dengarkan/suka/generate ulang) harus
  //    benar-benar bekerja pada struktur DOM Streamlit yang sebenarnya:
  //    stElementContainer > stMarkdown > stMarkdownContainer > .aogi-msg, lalu
  //    elemen berikutnya berisi isi pesan. Dulu kode mencari nextElementSibling
  //    dari stMarkdown penanda — selalu null di DOM asli, jadi semua tombol mati.
  const chatHost = doc.createElement("div");
  chatHost.innerHTML =
    `<div data-testid="stChatMessage">` +
    `<div data-testid="stElementContainer"><div data-testid="stMarkdown">` +
    `<div data-testid="stMarkdownContainer"><div class="aogi-msg" data-role="user" data-mid="u1"></div></div>` +
    `</div></div>` +
    `<div data-testid="stElementContainer"><div data-testid="stMarkdown">` +
    `<div data-testid="stMarkdownContainer"><p>halo pertama</p></div>` +
    `</div></div>` +
    `<div data-testid="stElementContainer"><div data-testid="stMarkdown">` +
    `<div data-testid="stMarkdownContainer"><div class="aogi-msg" data-role="assistant" data-mid="a1"></div></div>` +
    `</div></div>` +
    `<div data-testid="stElementContainer"><div data-testid="stMarkdown">` +
    `<div data-testid="stMarkdownContainer"><p>Jawaban AI untuk pengguna.</p></div>` +
    `</div></div>` +
    `<div data-testid="stElementContainer"><div data-testid="stMarkdown">` +
    `<div data-testid="stMarkdownContainer">` +
    `<div class="aogi-actions">` +
    `<button data-act="copy" title="Salin jawaban"></button>` +
    `<button data-act="up" title="Suka"></button>` +
    `<button data-act="down" title="Tidak suka"></button>` +
    `<button data-act="regen" title="Generate ulang"></button>` +
    `<span class="aogi-ts" data-ts="0"></span>` +
    `</div></div></div></div>` +
    `</div>`;
  doc.body.appendChild(chatHost);
  await sleep(400);

  const copied = [];
  Object.defineProperty(win, "isSecureContext", { value: true, configurable: true });
  Object.defineProperty(win.navigator, "clipboard", {
    value: { writeText: (text) => { copied.push(text); return Promise.resolve(); } },
    configurable: true,
  });
  const copyBtn = chatHost.querySelector('[data-act="copy"]');
  copyBtn.dispatchEvent(new win.MouseEvent("click", { bubbles: true }));
  await sleep(60);
  check("copy mengambil teks pesan AI", copied.length === 1 && copied[0].indexOf("Jawaban AI") >= 0, JSON.stringify(copied));
  const toastEl = doc.getElementById("aogi-toast");
  check("copy memberi umpan balik", !!(toastEl && /disalin/i.test(toastEl.textContent)), toastEl ? toastEl.textContent : "-");

  const upBtn = chatHost.querySelector('[data-act="up"]');
  upBtn.dispatchEvent(new win.MouseEvent("click", { bubbles: true }));
  check("suka -> aktif", upBtn.classList.contains("active"));
  chatHost.querySelector('[data-act="down"]').dispatchEvent(new win.MouseEvent("click", { bubbles: true }));
  check("tidak suka membatalkan suka", !upBtn.classList.contains("active"));

  const beforeRegen = sent.length;
  chatHost.querySelector('[data-act="regen"]').dispatchEvent(new win.MouseEvent("click", { bubbles: true }));
  await sleep(120);
  const regenMsg = sent.slice(beforeRegen).map(parseVal).find((p) => p.regen);
  check(
    "generate ulang mengirim pesan terakhir (regen)",
    !!(regenMsg && regenMsg.text === "halo pertama" && regenMsg.mode === "chat"),
    JSON.stringify(regenMsg)
  );

  // 10) Kartu terjawab (done) harus no-op.
  const before = sent.length;
  const doneCard = doc.createElement("div");
  doneCard.className = "aogi-card done";
  doneCard.innerHTML = '<button class="aogi-card-confirm">OK</button>';
  doc.body.appendChild(doneCard);
  doneCard.querySelector(".aogi-card-confirm").dispatchEvent(new win.MouseEvent("click", { bubbles: true }));
  await sleep(60);
  check("kartu done no-op", sent.length === before, `before=${before} after=${sent.length}`);

  console.log(results.join("\n"));
  const fails = results.filter((r) => r.startsWith("FAIL"));
  console.log(fails.length === 0 ? "\nALL PASS" : `\n${fails.length} FAILED`);
  process.exit(fails.length === 0 ? 0 : 1);
}

main().catch((err) => {
  console.log("HARNESS ERROR", err && err.stack ? err.stack : err);
  process.exit(1);
});
