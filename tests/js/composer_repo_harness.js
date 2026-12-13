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
  const popups=[];
  let blockPopup=false;
  const virtualConsole = new VirtualConsole();
  virtualConsole.on("jsdomError", (error) => {
    if (!/Not implemented: navigation/.test(String(error))) console.log("jsdom:", String(error).slice(0, 200));
  });

  const dom = new JSDOM(html, {
    url: "https://aogx-build.streamlit.app/component/test/index.html",
    runScripts: "dangerously",
    pretendToBeVisual: true,
    virtualConsole,
    beforeParse(window) {
      const channels=new Map();
      window.BroadcastChannel=class {
        constructor(name){this.name=name;this.closed=false;this.onmessage=null;if(!channels.has(name))channels.set(name,new Set());channels.get(name).add(this)}
        postMessage(data){for(const target of channels.get(this.name)||[]){if(target!==this)queueMicrotask(()=>{if(!target.closed&&target.onmessage)target.onmessage({data})})}}
        close(){this.closed=true;channels.get(this.name).delete(this)}
      };
      window.open=()=>{
        if(blockPopup)return null;
        const popup={closed:false,location:{href:'about:blank'},document:{title:'',body:{textContent:''},open(){},write(markup){this.markup=markup},close(){}},close(){this.closed=true},postMessage(message){this.lastMessage=message}};
        popups.push(popup);return popup;
      };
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

  check("header awal memakai dua dropdown lebar", !$("repoBar").classList.contains('working') && $("repoPick").querySelector('.chevron') && $("branchPick").querySelector('.chevron'));
  check("menu repo berada di dalam kotak tepat setelah header", $("repos").parentElement===doc.querySelector('.box') && $("repoBar").nextElementSibling===$("repoMenu"));
  check("pengaturan repo di header memakai gerigi",!!$("repoSettings").querySelector("circle") && $("repoSettings").getAttribute("aria-haspopup")==="menu");
  $("repoSettings").click();
  check("gerigi membuka menu repo bukan mode chat",$("repoMenu").classList.contains('open') && !$("settings").classList.contains('open'));
  check("menu sama dengan referensi",$("repoManage").textContent.includes('Manage repositories') && $("repoDisconnect").textContent.includes('Disconnect'));
  $("repoManage").click();
  check("Manage repositories membuka daftar pilihan",$("repos").classList.contains('open') && !$("repoMenu").classList.contains('open'));
  $("repoRefresh").click();
  check("refresh repositori mengirim aksi server",componentValues().some(v=>v.action==='refresh_repos'));
  $("repoSettings").click();$("repoDisconnect").click();
  check("Disconnect di menu memutus akun",componentValues().some(v=>v.action==='disconnect'));
  $("repoSettings").click();doc.dispatchEvent(new window.KeyboardEvent('keydown',{key:'Escape',bubbles:true}));
  check("Escape menu mengembalikan fokus ke gerigi",!$("repoMenu").classList.contains('open') && doc.activeElement===$("repoSettings"));
  $("repoClear").click();
  check("tombol x menghapus pilihan bukan disconnect",componentValues().some(v=>v.action==='clear_repo'));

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
  check("header branch kerja memakai breadcrumb ringkas",$("repoBar").classList.contains('working') && $("repoLabel").textContent==='kalkulator' && $("repoPick").title==='ampera/kalkulator');
  check("breadcrumb memakai logo layanan",$("repoPick").querySelector('svg').classList.contains('host-mark'));
  render({show_pills:false,repo_connected:true,repo_selected:'ampera/kalkulator',repo_host:'GitHub',branch_selected:'dev',repo_options:['ampera/kalkulator'],branch_options:['dev','main']});
  check("sesudah chat sebelum build menampilkan branch sumber",$("repoBar").classList.contains('working') && !$("branchPick").hidden && $("branchLabel").textContent==='dev');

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

  window.eval('if(oauthPopup)oauthPopup.close();oauthPopup=null;stopOAuthNavigation()');
  let clock=10000,timerId=0;const scheduled=new Map();
  window.Date.now=()=>clock;
  window.setTimeout=(fn,ms)=>{const id=++timerId;scheduled.set(id,{fn,at:clock+ms});return id};
  window.clearTimeout=id=>scheduled.delete(id);
  function advance(ms){clock+=ms;for(const [id,t] of [...scheduled])if(t.at<=clock){scheduled.delete(id);t.fn()}}

  // 8. OAuth: reserve inside the click, then navigate from subsequent props.
  $("link").click();
  $("glConnect").click();
  const popup=popups[popups.length-1];
  check("toggle membuka tab secara sinkron sebelum respons server", !!popup && popup.location.href==='about:blank');
  check("tab tunggu berisi logo AOGx dan glow bukan halaman putih teks",popup.document.markup.includes('auth-logo') && popup.document.markup.includes('auth-flow') && popup.document.markup.includes('Menghubungkan....') && popup.document.markup.includes('aogx-logo-white.png'));
  render({repo_connected:false});
  check("render sementara tidak menutup tab OAuth yang sedang disiapkan", !popup.closed);
  const oauth={oauth_url:'https://gitlab.com/oauth/authorize?state=st-test',oauth_state:'st-test',oauth_host:'gitlab'};
  render(oauth);
  check("URL tidak melewati jeda loading lima detik",popup.location.href==='about:blank');
  advance(4999);
  check("loading masih terlihat sebelum lima detik",popup.location.href==='about:blank');
  advance(1);
  check("URL server menavigasikan tab yang dipesan, bukan halaman chat", popup.location.href===oauth.oauth_url && window.location.pathname.includes('/component/'));
  check("fallback otorisasi terlihat dan dapat diklik", !$("oauthNotice").hidden && !$("oauthContinue").hidden && $("oauthContinue").href===oauth.oauth_url);
  check("input tetap ada saat OAuth tertunda", !!$("text") && !!$("send"));
  const callback={type:'aogi:oauth-callback',params:{code:'fake-code',state:'st-test'}};
  const count=()=>componentValues().filter(v=>v.action==='oauth_callback').length;
  window.dispatchEvent(new window.MessageEvent('message',{origin:'https://evil.example',source:popup,data:callback}));
  check("callback origin asing ditolak",count()===0);
  window.dispatchEvent(new window.MessageEvent('message',{origin:window.location.origin,source:popup,data:{...callback,params:{code:'fake',state:'foreign'}}}));
  check("callback state asing ditolak",count()===0);
  window.dispatchEvent(new window.MessageEvent('message',{origin:window.location.origin,source:{},data:callback}));
  check("callback dari jendela bukan popup ditolak",count()===0);
  const callbackFrame={top:popup,postMessage(message){popup.lastMessage=message}};
  window.dispatchEvent(new window.MessageEvent('message',{origin:window.location.origin,source:callbackFrame,data:callback}));
  check("callback sah dikirim ke server sesi asal",count()===1 && componentValues().find(v=>v.action==='oauth_callback').params.code==='fake-code');
  check("popup menerima acknowledgment",popup.lastMessage.type==='aogi:oauth-ack');
  window.dispatchEvent(new window.MessageEvent('message',{origin:window.location.origin,source:popup,data:callback}));
  check("callback duplikat tidak ditukar ulang",count()===1);
  $("oauthCancel").click();
  check("batalkan menutup popup dan mengirim cancel_oauth",popup.closed && componentValues().some(v=>v.action==='cancel_oauth'));
  render({});
  blockPopup=true;
  $("link").click();$("ghConnect").click();
  render({...oauth,oauth_host:'github'});
  check("popup diblokir tetap menampilkan tautan lanjut, chat tidak hilang",!$("oauthNotice").hidden && $("oauthContinue").textContent.includes('GitHub') && !!$("text"));
  blockPopup=false;
  $("oauthContinue").click();
  check("tautan lanjut juga menampilkan loading lima detik",popups[popups.length-1].location.href==='about:blank');
  advance(5000);
  check("tautan lanjut mencoba membuka kembali dari klik pengguna",popups[popups.length-1].location.href===oauth.oauth_url);
  render({});
  check("pemberitahuan bersih sesudah OAuth selesai",$("oauthNotice").hidden);
  $("link").click();$("ghConnect").click();render(oauth);const cancelledPopup=popups[popups.length-1];
  $("oauthCancel").click();advance(5000);
  check("batalkan saat loading tidak membuka provider terlambat",cancelledPopup.closed && cancelledPopup.location.href==='about:blank' && scheduled.size===0);
  render({});

  // 9. Same-origin state-scoped channel works even if COOP removes opener.
  const priorCount=count();
  render({...oauth,oauth_state:'channel-state',oauth_url:'https://gitlab.com/oauth/authorize?state=channel-state'});
  const wrongChannel=new window.BroadcastChannel('aogi-oauth-wrong-state');
  wrongChannel.postMessage({type:'aogi:oauth-callback',params:{code:'foreign',state:'channel-state'}});
  await new Promise(resolve=>setImmediate(resolve));
  check("channel state lain tidak menjangkau sesi asal",count()===priorCount);
  const peer=new window.BroadcastChannel('aogi-oauth-channel-state');
  const acknowledgments=[];peer.onmessage=e=>acknowledgments.push(e.data);
  peer.postMessage({type:'aogi:oauth-callback',params:{code:'foreign',state:'wrong'}});
  await new Promise(resolve=>setImmediate(resolve));
  check("payload state palsu ditolak pada channel yang benar",count()===priorCount);
  const channelCallback={type:'aogi:oauth-callback',params:{code:'channel-code',state:'channel-state'}};
  peer.postMessage(channelCallback);peer.postMessage(channelCallback);
  await new Promise(resolve=>setImmediate(resolve));
  check("callback channel tanpa opener dikirim tepat sekali",count()===priorCount+1);
  check("retry duplikat menerima ack tanpa exchange ulang",acknowledgments.filter(x=>x.type==='aogi:oauth-ack').length===2);
  render({});peer.postMessage(channelCallback);
  await new Promise(resolve=>setImmediate(resolve));
  check("channel dibersihkan setelah percobaan selesai",count()===priorCount+1);
  peer.close();wrongChannel.close();

  const closeWindow=window.close.bind(window);let callbackClosed=false;
  window.close=()=>{callbackClosed=true};
  const openerlessPeer=new window.BroadcastChannel('aogi-oauth-no-opener');
  openerlessPeer.onmessage=e=>{if(e.data.type==='aogi:oauth-callback')openerlessPeer.postMessage({type:'aogi:oauth-ack',state:'no-opener'})};
  render({oauth_callback:{code:'callback-code',state:'no-opener'}});
  await new Promise(resolve=>setImmediate(resolve));
  check("tab callback tanpa opener menerima ack channel",$("oauthMessage").textContent.includes('telah dikirim') && callbackClosed);
  check("ack menghentikan retry",window.eval('oauthRetryTimer')===null);
  openerlessPeer.close();
  render({oauth_callback:{code:'callback-code',state:'missing-session'}});
  for(let i=0;i<12;i++)window.eval('relayOAuth()');
  check("callback loading punya logo dan tombol retry di overlay",!!doc.querySelector('#aogxAuthLoading .auth-logo') && !doc.querySelector('#aogxAuthLoading .auth-retry').hidden);
  check("timeout tanpa sesi memberi instruksi bukan sukses palsu",!$("oauthRetry").hidden && $("oauthMessage").textContent.includes('Belum ada respons'));
  $("oauthRetry").click();
  check("tombol retry memulai pengiriman ulang terbatas",$("oauthRetry").hidden && window.eval('oauthRelayAttempts')===1);
  render({});
  check("cleanup menghentikan timer retry",window.eval('oauthRetryTimer')===null);
  window.close=closeWindow;

  window.close();
  console.log(failures === 0 ? "ALL PASS" : `${failures} GAGAL`);
  process.exit(failures === 0 ? 0 : 1);
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
