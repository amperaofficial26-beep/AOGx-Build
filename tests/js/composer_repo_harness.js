// Harness composer: ikon tautan repo, pemilih repo/branch, dan branch baru.
// Menangkap regresi yang tidak terlihat dari pytest Python (props Streamlit →
// perilaku DOM): bar repo muncul hanya setelah akun terhubung, pilihan branch
// hilang saat branch baru dibuat, dan klik opsi mengirim action yang benar.
//
// Jalankan manual:
//   npm install jsdom
//   node tests/js/composer_repo_harness.js

"use strict";

const { JSDOM, VirtualConsole } = require("jsdom");
const fs = require("fs");
const path = require("path");

const repo = path.resolve(__dirname, "..", "..");
const html = fs.readFileSync(path.join(repo, "aogx_build", "composer", "index.html"), "utf8");

let failures = 0;
function check(name, condition, detail) {
  if (condition) {
    console.log(`PASS ${name}`);
    return;
  }
  failures += 1;
  console.log(`FAIL ${name}${detail ? ` :: ${detail}` : ""}`);
}

async function main() {
  const sent = [];
  const virtualConsole = new VirtualConsole();
  virtualConsole.on("jsdomError", (error) => {
    if (!/Not implemented: navigation/.test(String(error))) console.log("jsdom:", String(error).slice(0, 200));
  });

  const dom = new JSDOM(html, {
    runScripts: "dangerously",
    pretendToBeVisual: true,
    virtualConsole,
    beforeParse(window) {
      window.postMessage = (message) => sent.push(message);
      window.ResizeObserver = class {
        observe() {}
        unobserve() {}
        disconnect() {}
      };
    },
  });
  const { window } = dom;
  const doc = window.document;
  const $ = (id) => doc.getElementById(id);
  const render = (args) => {
    window.dispatchEvent(
      new window.MessageEvent("message", { data: { type: "streamlit:render", args } }),
    );
  };
  const componentValues = () => sent.filter((m) => m.type === "streamlit:setComponentValue").map((m) => m.value);

  // 1. Sebelum akun terhubung: tidak ada bar repo.
  render({ show_pills: true, repo_connected: false });
  check("repo bar tersembunyi sebelum akun terhubung", !$("repoBar").classList.contains("show"));
  check("kotak input tidak melebar tanpa repo", !doc.querySelector(".box").classList.contains("has-repo"));
  check("icon tautan ada di samping pengaturan", !!$("link") && $("link").previousElementSibling === $("gear"));

  // 2. Setelah terhubung: bar repo + pilihan branch muncul.
  render({
    show_pills: true,
    repo_connected: true,
    repo_host: "GitHub",
    repo_login: "ampera",
    repo_options: ["ampera/kasir", "ampera/kalkulator"],
    repo_selected: "ampera/kalkulator",
    branch_options: ["dev", "main"],
    branch_selected: "dev",
    new_branch: "",
    repo_note: "GitHub terhubung sebagai ampera (••••1234) · 2 repo terbaca.",
  });
  check("repo bar tampil setelah terhubung", $("repoBar").classList.contains("show"));
  check("kotak input melebar untuk bar repo", doc.querySelector(".box").classList.contains("has-repo"));
  check("chip repo menampilkan repo terpilih", $("repoPick").textContent.includes("ampera/kalkulator"), $("repoPick").textContent);
  check("chip branch menampilkan branch sumber", $("branchPick").textContent.includes("dev"), $("branchPick").textContent);
  check("status repo terlihat", $("status").textContent.includes("terhubung"), $("status").textContent);

  // 3. Klik chip repo → panel daftar repo; klik opsi → action pick_repo.
  $("repoPick").click();
  check("panel repo terbuka", $("repos").classList.contains("open"));
  const repoOption = $("repoList").querySelector("button.option");
  check("opsi repo terisi", !!repoOption && repoOption.textContent === "ampera/kasir");
  repoOption.click();
  let values = componentValues();
  check(
    "klik repo mengirim action pick_repo",
    values.some((v) => v.action === "pick_repo" && v.repo === "ampera/kasir"),
    JSON.stringify(values),
  );
  check("panel tertutup setelah memilih", !$("repos").classList.contains("open"));

  // 4. Pilih branch lewat panel branch.
  $("branchPick").click();
  const branchOptions = $("branchList").querySelectorAll("button.option");
  check("opsi branch terisi", branchOptions.length === 2);
  branchOptions[1].click();
  values = componentValues();
  check(
    "klik branch mengirim action pick_branch",
    values.some((v) => v.action === "pick_branch" && v.branch === "main"),
    JSON.stringify(values),
  );

  // 5. Setelah build mulai: branch baru yang tampil, pemilih branch disembunyikan.
  render({
    show_pills: true,
    repo_connected: true,
    repo_host: "GitHub",
    repo_login: "ampera",
    repo_options: ["ampera/kalkulator"],
    repo_selected: "ampera/kalkulator",
    branch_options: ["dev", "main"],
    branch_selected: "dev",
    new_branch: "aogi/kalkulator-1210-1445",
    repo_note: "Branch baru aogi/kalkulator-1210-1445 dibuat dari dev.",
  });
  check("branch baru tampil", !$("repoNew").hidden && $("repoNew").textContent.includes("aogi/kalkulator-1210-1445"), $("repoNew").textContent);
  check("pemilih branch disembunyikan saat branch baru ada", $("branchPick").hidden);

  // 6. Inline tray: logo + toggle sejajar dengan toolbar, bukan panel overlay.
  $("link").click();
  check("panel tautan terbuka", $("linkPanel").classList.contains("open"));
  check("tray memiliki nama aksesibel Connections", $("linkPanel").getAttribute("aria-label") === "Connections");
  check("tray tepat setelah ikon tautan dalam toolbar", $("link").nextElementSibling === $("linkPanel") && $("linkPanel").parentElement.classList.contains("bar"));
  check("tray bukan lagi panel overlay", !$("linkPanel").classList.contains("panel"));
  check("kedua layanan memakai logo SVG bukan emoji", $("linkPanel").querySelectorAll(".conn-label svg").length === 2 && !/[🐙🦊]/u.test($("linkPanel").textContent));
  check("status expanded dan aria-hidden sesuai saat terbuka", $("link").getAttribute("aria-expanded") === "true" && $("linkPanel").getAttribute("aria-hidden") === "false");
  check("toggle dapat difokuskan saat tray terbuka", !$("linkPanel").inert);
  check("toolbar punya mode responsif saat terbuka", doc.querySelector(".bar").classList.contains("connections-open"));
  check("toggle GitHub menyala saat akun GitHub terhubung", $("ghConnect").classList.contains("on"));
  check("toggle GitLab mati saat akun GitHub terhubung", !$("glConnect").classList.contains("on"));
  $("ghConnect").click();
  values = componentValues();
  check(
    "klik toggle aktif memutus koneksi",
    values.some((v) => v.action === "disconnect"),
    JSON.stringify(values),
  );

  $("link").click();
  $("glConnect").click();
  values = componentValues();
  check(
    "klik toggle GitLab mengirim action authorize gitlab",
    values.some((v) => v.action === "authorize" && v.host === "gitlab"),
    JSON.stringify(values),
  );

  // 7. Buka/tutup, eksklusivitas, keyboard, dan authorize saat belum terhubung.
  $("link").click();
  $("link").click();
  check("klik tautan kedua menutup tray", !$("linkPanel").classList.contains("open"));
  check("tray tertutup keluar dari fokus keyboard", $("linkPanel").inert && $("linkPanel").getAttribute("aria-hidden") === "true");
  $("link").click();
  $("gear").click();
  check("pengaturan menutup tray dan reset ikon", !$("linkPanel").classList.contains("open") && $("link").getAttribute("aria-expanded") === "false");
  $("link").click();
  check("membuka tray menutup panel lainnya", !$("settings").classList.contains("open"));
  doc.dispatchEvent(new window.KeyboardEvent("keydown", {key: "Escape", bubbles: true}));
  check("Escape menutup dan mengembalikan fokus ke ikon tautan", !$("linkPanel").classList.contains("open") && doc.activeElement === $("link"));
  $("link").click();
  $("text").click();
  check("klik kolom pesan menutup tray", !$("linkPanel").classList.contains("open"));
  render({repo_connected:false});
  $("link").click();
  check("toggle mati memiliki label hubungkan", $("ghConnect").getAttribute("aria-label") === "Hubungkan GitHub");
  $("ghConnect").click();
  check("toggle GitHub mati mengirim authorize", componentValues().some(v=>v.action==='authorize' && v.host==='github'));
  $("link").click();
  $("text").value="halo";
  $("send").click();
  check("kirim pesan menutup tray", !$("linkPanel").classList.contains("open"));
  const css=doc.querySelector("style").textContent;
  check("animasi stagger GitLab tertunda setelah GitHub", css.includes(".conn:nth-child(2)") && css.includes("transition-delay:130ms"));
  check("reduced-motion dihormati", css.includes("prefers-reduced-motion:reduce") && css.includes("transition:none;transition-delay:0s"));

  window.close();
  console.log(failures === 0 ? "ALL PASS" : `${failures} GAGAL`);
  process.exit(failures === 0 ? 0 : 1);
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
