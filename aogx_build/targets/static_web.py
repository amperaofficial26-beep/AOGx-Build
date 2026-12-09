from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Any

from .base import TargetAdapter

STATIC_INDEX = """<!doctype html>
<html lang="__LANG__">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <meta name="description" content="__DESCRIPTION__" />
  <title>__TITLE__</title>
  <link rel="stylesheet" href="/styles.css" />
</head>
<body>
  <div class="app-shell">
    <aside class="sidebar">
      <a class="brand" href="/" aria-label="__TITLE__ home"><span class="brand-mark">A</span><span>__TITLE__</span></a>
      <nav aria-label="Main navigation">
        <a class="nav-link active" href="#overview">Ringkasan</a>
        <a class="nav-link" href="#transactions">Transaksi</a>
        <a class="nav-link" href="#insights">Statistik</a>
      </nav>
      <div class="sidebar-note"><strong>Local-first</strong><span>Data tersimpan permanen di browser ini.</span></div>
    </aside>
    <main>
      <header class="topbar">
        <div><p class="eyebrow">Workspace</p><h1>__HEADING__</h1><p class="muted">__SUMMARY__</p></div>
        <button id="theme-toggle" class="icon-button" type="button" aria-label="Ganti tema">◐</button>
      </header>
      <section id="overview" class="stats-grid" aria-label="Ringkasan keuangan">
        <article class="stat-card primary"><span>Saldo saat ini</span><strong id="balance">Rp0</strong><small id="balance-note">Mulai catat transaksi pertama</small></article>
        <article class="stat-card"><span>Total pemasukan</span><strong id="income">Rp0</strong><small>Seluruh dana masuk</small></article>
        <article class="stat-card"><span>Total pengeluaran</span><strong id="expense">Rp0</strong><small>Seluruh dana keluar</small></article>
        <article class="stat-card"><span>Jumlah transaksi</span><strong id="count">0</strong><small>Riwayat tercatat</small></article>
      </section>
      <section class="content-grid">
        <article class="panel">
          <div class="panel-heading"><div><p class="eyebrow">Catat aktivitas</p><h2>Tambah transaksi</h2></div></div>
          <form id="transaction-form">
            <div class="segmented" role="group" aria-label="Jenis transaksi">
              <label><input type="radio" name="type" value="income" checked /><span>Pemasukan</span></label>
              <label><input type="radio" name="type" value="expense" /><span>Pengeluaran</span></label>
            </div>
            <label>Nominal (Rp)<input id="amount" name="amount" type="number" min="1" step="1" inputmode="numeric" placeholder="Contoh: 250000" required /></label>
            <div class="form-row">
              <label>Kategori<select id="category" name="category"><option>Umum</option><option>Gaji</option><option>Tabungan</option><option>Makanan</option><option>Transportasi</option><option>Belanja</option><option>Lainnya</option></select></label>
              <label>Tanggal<input id="date" name="date" type="date" required /></label>
            </div>
            <label>Catatan<input id="note" name="note" type="text" maxlength="160" placeholder="Opsional" /></label>
            <p id="form-error" class="form-error" role="alert"></p>
            <button class="button primary" type="submit">Simpan transaksi</button>
          </form>
        </article>
        <article id="insights" class="panel">
          <div class="panel-heading"><div><p class="eyebrow">Analisis</p><h2>Arus kas</h2></div><span class="badge">6 bulan terakhir</span></div>
          <div id="chart" class="chart" aria-label="Grafik pemasukan dan pengeluaran"></div>
          <div class="legend"><span><i class="dot income"></i>Pemasukan</span><span><i class="dot expense"></i>Pengeluaran</span></div>
        </article>
      </section>
      <section id="transactions" class="panel">
        <div class="panel-heading">
          <div><p class="eyebrow">Riwayat</p><h2>Transaksi tersimpan</h2></div>
          <div class="toolbar"><select id="filter" aria-label="Filter transaksi"><option value="all">Semua</option><option value="income">Pemasukan</option><option value="expense">Pengeluaran</option></select><button id="export" class="button secondary" type="button">Ekspor JSON</button></div>
        </div>
        <div class="table-wrap"><table><thead><tr><th>Tanggal</th><th>Kategori</th><th>Catatan</th><th>Jenis</th><th class="right">Nominal</th><th></th></tr></thead><tbody id="transaction-rows"></tbody></table></div>
        <div id="empty-state" class="empty-state"><strong>Belum ada transaksi</strong><span>Tambahkan transaksi atau muat data contoh untuk menjelajah dashboard.</span><button id="seed" class="button secondary" type="button">Muat data contoh</button></div>
      </section>
      <footer>__TITLE__ · Data tidak dikirim ke server · <span id="storage-status">Penyimpanan lokal aktif</span></footer>
    </main>
  </div>
  <script src="/app.js"></script>
</body>
</html>
"""

STATIC_CSS = """*{box-sizing:border-box}:root{--bg:#f5f7fb;--panel:#fff;--text:#172033;--muted:#687386;--line:#e5eaf2;--accent:#5b5bd6;--accent-2:#8b5cf6;--green:#0f9f6e;--red:#e25555;--shadow:0 18px 50px rgba(23,32,51,.08);font-family:Inter,ui-sans-serif,system-ui,-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;color:var(--text);background:var(--bg)}body[data-theme="dark"]{--bg:#0d1220;--panel:#151d2e;--text:#edf1f8;--muted:#96a2b8;--line:#273248;--shadow:0 18px 50px rgba(0,0,0,.25)}*{box-sizing:border-box}body{margin:0;min-width:320px}button,input,select{font:inherit}button,a,input,select{outline-offset:3px}.app-shell{display:grid;grid-template-columns:248px minmax(0,1fr);min-height:100vh}.sidebar{position:sticky;top:0;height:100vh;padding:28px 20px;border-right:1px solid var(--line);background:var(--panel);display:flex;flex-direction:column;gap:34px}.brand{display:flex;align-items:center;gap:12px;color:var(--text);text-decoration:none;font-weight:800;letter-spacing:-.03em}.brand-mark{display:grid;place-items:center;width:38px;height:38px;border-radius:12px;color:white;background:linear-gradient(135deg,var(--accent),var(--accent-2));box-shadow:0 8px 24px rgba(91,91,214,.3)}nav{display:grid;gap:8px}.nav-link{padding:12px 14px;border-radius:10px;color:var(--muted);text-decoration:none;font-weight:650}.nav-link.active,.nav-link:hover{background:color-mix(in srgb,var(--accent) 10%,transparent);color:var(--accent)}.sidebar-note{margin-top:auto;padding:16px;border:1px solid var(--line);border-radius:14px;display:grid;gap:6px;font-size:.82rem;color:var(--muted)}.sidebar-note strong{color:var(--text)}main{padding:34px clamp(20px,4vw,56px);max-width:1500px;width:100%;margin:auto}.topbar{display:flex;justify-content:space-between;gap:20px;align-items:flex-start;margin-bottom:28px}.eyebrow{margin:0 0 6px;text-transform:uppercase;letter-spacing:.14em;font-size:.68rem;font-weight:800;color:var(--accent)}h1{font-size:clamp(1.7rem,3vw,2.5rem);letter-spacing:-.045em;margin:0 0 8px}h2{font-size:1.08rem;margin:0;letter-spacing:-.02em}h3{margin:0}.muted{color:var(--muted);margin:0;line-height:1.6}.icon-button{width:42px;height:42px;border-radius:12px;border:1px solid var(--line);background:var(--panel);color:var(--text);cursor:pointer;font-size:1.2rem}.stats-grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:16px;margin-bottom:20px}.stat-card{padding:20px;border:1px solid var(--line);border-radius:18px;background:var(--panel);box-shadow:var(--shadow);display:grid;gap:9px}.stat-card span{color:var(--muted);font-size:.8rem;font-weight:650}.stat-card strong{font-size:clamp(1.25rem,2vw,1.75rem);letter-spacing:-.04em}.stat-card small{color:var(--muted);font-size:.72rem}.stat-card.primary{color:white;border:0;background:linear-gradient(135deg,#5b5bd6,#7c3aed)}.stat-card.primary span,.stat-card.primary small{color:rgba(255,255,255,.75)}.content-grid{display:grid;grid-template-columns:minmax(300px,.9fr) minmax(360px,1.1fr);gap:20px;margin-bottom:20px}.panel{padding:24px;border:1px solid var(--line);border-radius:20px;background:var(--panel);box-shadow:var(--shadow);margin-bottom:20px}.content-grid .panel{margin-bottom:0}.panel-heading{display:flex;justify-content:space-between;align-items:flex-start;gap:16px;margin-bottom:22px}.badge{padding:6px 10px;border-radius:999px;background:color-mix(in srgb,var(--accent) 10%,transparent);color:var(--accent);font-size:.7rem;font-weight:750}form{display:grid;gap:15px}label{display:grid;gap:7px;font-size:.76rem;font-weight:700;color:var(--muted)}input,select{width:100%;padding:11px 12px;border:1px solid var(--line);border-radius:10px;background:var(--bg);color:var(--text)}input:focus,select:focus{border-color:var(--accent)}.form-row{display:grid;grid-template-columns:1fr 1fr;gap:12px}.segmented{display:grid;grid-template-columns:1fr 1fr;padding:4px;border-radius:12px;background:var(--bg);border:1px solid var(--line)}.segmented label{display:block;cursor:pointer}.segmented input{position:absolute;opacity:0;pointer-events:none}.segmented span{display:block;text-align:center;padding:9px;border-radius:8px;font-size:.78rem}.segmented input:checked+span{background:var(--panel);color:var(--accent);box-shadow:0 2px 10px rgba(0,0,0,.06)}.button{padding:10px 15px;border-radius:10px;border:1px solid var(--line);cursor:pointer;font-weight:750;font-size:.78rem}.button.primary{background:var(--accent);border-color:var(--accent);color:white}.button.secondary{background:var(--panel);color:var(--text)}.button:hover{filter:brightness(.97)}.form-error{min-height:16px;margin:0;color:var(--red);font-size:.75rem}.chart{height:230px;display:flex;align-items:flex-end;gap:14px;padding:18px 8px 0;border-bottom:1px solid var(--line)}.chart-group{flex:1;display:flex;align-items:flex-end;justify-content:center;gap:5px;height:100%;position:relative}.chart-bar{width:min(18px,30%);border-radius:6px 6px 0 0;min-height:3px;transition:height .25s ease}.chart-bar.income{background:linear-gradient(180deg,#34d399,#0f9f6e)}.chart-bar.expense{background:linear-gradient(180deg,#fb7185,#e25555)}.chart-label{position:absolute;bottom:-26px;color:var(--muted);font-size:.65rem}.legend{display:flex;gap:18px;justify-content:center;margin-top:40px;color:var(--muted);font-size:.72rem}.dot{display:inline-block;width:8px;height:8px;border-radius:50%;margin-right:6px}.dot.income{background:var(--green)}.dot.expense{background:var(--red)}.toolbar{display:flex;gap:10px}.toolbar select{width:auto;min-width:130px}.table-wrap{overflow:auto}table{width:100%;border-collapse:collapse;font-size:.8rem}th{text-align:left;color:var(--muted);font-size:.68rem;text-transform:uppercase;letter-spacing:.08em;padding:12px 10px;border-bottom:1px solid var(--line)}td{padding:14px 10px;border-bottom:1px solid var(--line)}tr:last-child td{border-bottom:0}.right{text-align:right}.amount-income{color:var(--green);font-weight:750}.amount-expense{color:var(--red);font-weight:750}.delete-button{border:0;background:transparent;color:var(--muted);cursor:pointer;font-size:1rem}.empty-state{display:grid;place-items:center;gap:8px;text-align:center;padding:42px 20px;color:var(--muted)}.empty-state strong{color:var(--text);font-size:1rem}.empty-state span{font-size:.8rem;max-width:440px;line-height:1.6}.empty-state .button{margin-top:8px}footer{padding:12px 0 28px;color:var(--muted);font-size:.72rem;text-align:center}@media(max-width:1050px){.stats-grid{grid-template-columns:repeat(2,minmax(0,1fr))}.content-grid{grid-template-columns:1fr}}@media(max-width:720px){.app-shell{grid-template-columns:1fr}.sidebar{position:static;height:auto;padding:16px 20px;border-right:0;border-bottom:1px solid var(--line);gap:16px}.sidebar nav{display:flex}.sidebar-note{display:none}main{padding:24px 16px}.topbar{margin-bottom:20px}.stats-grid{gap:10px}.stat-card{padding:16px}.panel{padding:18px}.panel-heading{flex-direction:column}.form-row,.toolbar{grid-template-columns:1fr}.toolbar{display:grid}.toolbar select{width:100%}}"""

STATIC_JS = """const STORAGE_KEY = '__STORAGE_KEY__';
const currency = new Intl.NumberFormat('id-ID', {style:'currency', currency:'IDR', maximumFractionDigits:0});
const state = {transactions: load(), filter: 'all'};
const $ = (id) => document.getElementById(id);
function load(){try{const value=JSON.parse(localStorage.getItem(STORAGE_KEY)||'[]');return Array.isArray(value)?value:[]}catch{return []}}
function save(){try{localStorage.setItem(STORAGE_KEY,JSON.stringify(state.transactions));$('storage-status').textContent='Penyimpanan lokal aktif'}catch{$('storage-status').textContent='Penyimpanan tidak tersedia';}}
function totals(items=state.transactions){return items.reduce((acc,item)=>({income:acc.income+(item.type==='income'?item.amount:0),expense:acc.expense+(item.type==='expense'?item.amount:0)}),{income:0,expense:0})}
function render(){const all=totals();$('balance').textContent=currency.format(all.income-all.expense);$('income').textContent=currency.format(all.income);$('expense').textContent=currency.format(all.expense);$('count').textContent=state.transactions.length;$('balance-note').textContent=state.transactions.length?'Diperbarui otomatis dari riwayat':'Mulai catat transaksi pertama';renderRows();renderChart();}
function renderRows(){const rows=$('transaction-rows');rows.innerHTML='';const items=state.transactions.filter(t=>state.filter==='all'||t.type===state.filter).sort((a,b)=>b.date.localeCompare(a.date)||b.createdAt.localeCompare(a.createdAt));$('empty-state').style.display=items.length?'none':'grid';for(const item of items){const tr=document.createElement('tr');tr.innerHTML=`<td>${escapeHtml(item.date)}</td><td>${escapeHtml(item.category)}</td><td>${escapeHtml(item.note||'—')}</td><td><span class="amount-${item.type==='income'?'income':'expense'}">${item.type==='income'?'Masuk':'Keluar'}</span></td><td class="right amount-${item.type==='income'?'income':'expense'}">${currency.format(item.amount)}</td><td><button class="delete-button" type="button" aria-label="Hapus transaksi" data-id="${escapeHtml(item.id)}">×</button></td>`;rows.appendChild(tr);}}
function renderChart(){const chart=$('chart');chart.innerHTML='';const now=new Date();const months=Array.from({length:6},(_,i)=>{const d=new Date(now.getFullYear(),now.getMonth()-5+i,1);return {key:`${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}`,label:d.toLocaleDateString('id-ID',{month:'short'}),income:0,expense:0}});for(const t of state.transactions){const m=months.find(x=>t.date.startsWith(x.key));if(m)m[t.type]+=t.amount}const max=Math.max(1,...months.flatMap(m=>[m.income,m.expense]));for(const m of months){const group=document.createElement('div');group.className='chart-group';group.title=`${m.label}: masuk ${currency.format(m.income)}, keluar ${currency.format(m.expense)}`;for(const type of ['income','expense']){const bar=document.createElement('div');bar.className=`chart-bar ${type}`;bar.style.height=`${Math.max(3,m[type]/max*100)}%`;group.appendChild(bar)}const label=document.createElement('span');label.className='chart-label';label.textContent=m.label;group.appendChild(label);chart.appendChild(group);}}
function escapeHtml(value){return String(value).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}
$('transaction-form').addEventListener('submit',(event)=>{event.preventDefault();$('form-error').textContent='';const amount=Number($('amount').value);const date=$('date').value;if(!Number.isFinite(amount)||amount<=0){$('form-error').textContent='Nominal harus lebih besar dari nol.';return}if(!date){$('form-error').textContent='Tanggal wajib diisi.';return}const form=new FormData(event.currentTarget);state.transactions.push({id:crypto.randomUUID(),type:form.get('type'),amount:Math.round(amount),category:String(form.get('category')),date:String(date),note:String(form.get('note')||'').trim(),createdAt:new Date().toISOString()});save();render();event.currentTarget.reset();$('date').value=new Date().toISOString().slice(0,10);document.querySelector('input[name="type"][value="income"]').checked=true;});
$('transaction-rows').addEventListener('click',(event)=>{const button=event.target.closest('[data-id]');if(!button)return;state.transactions=state.transactions.filter(t=>t.id!==button.dataset.id);save();render();});
$('filter').addEventListener('change',(event)=>{state.filter=event.target.value;renderRows()});
$('seed').addEventListener('click',()=>{const today=new Date();const date=(offset)=>{const d=new Date(today);d.setMonth(d.getMonth()-offset);return d.toISOString().slice(0,10)};state.transactions=[{id:crypto.randomUUID(),type:'income',amount:6500000,category:'Gaji',date:date(0),note:'Gaji bulanan',createdAt:new Date().toISOString()},{id:crypto.randomUUID(),type:'expense',amount:1250000,category:'Tabungan',date:date(0),note:'Dana darurat',createdAt:new Date().toISOString()},{id:crypto.randomUUID(),type:'expense',amount:350000,category:'Makanan',date:date(1),note:'Kebutuhan bulanan',createdAt:new Date().toISOString()},{id:crypto.randomUUID(),type:'income',amount:1500000,category:'Lainnya',date:date(2),note:'Proyek lepas',createdAt:new Date().toISOString()}];save();render();});
$('export').addEventListener('click',()=>{const blob=new Blob([JSON.stringify(state.transactions,null,2)],{type:'application/json'});const url=URL.createObjectURL(blob);const a=document.createElement('a');a.href=url;a.download='transaksi.json';a.click();URL.revokeObjectURL(url)});
$('theme-toggle').addEventListener('click',()=>{const dark=document.body.dataset.theme==='dark';document.body.dataset.theme=dark?'light':'dark';localStorage.setItem(STORAGE_KEY+':theme',dark?'light':'dark')});
if(localStorage.getItem(STORAGE_KEY+':theme')==='dark')document.body.dataset.theme='dark';
$('date').value=new Date().toISOString().slice(0,10);render();
"""

STATIC_TEST = """import functools
import http.server
import pathlib
import socketserver
import threading
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]

class Handler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass

class SmokeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        handler = functools.partial(Handler, directory=str(ROOT))
        cls.server = socketserver.TCPServer(("127.0.0.1", 0), handler)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def get(self, path):
        from urllib.request import urlopen
        with urlopen(f"http://127.0.0.1:{self.port}{path}", timeout=5) as response:
            return response.status, response.read().decode("utf-8")

    def test_home(self):
        status, body = self.get("/")
        self.assertEqual(status, 200)
        self.assertIn("transaction-form", body)
        self.assertIn("Tambah transaksi", body)

    def test_assets(self):
        for path, marker in (("/styles.css", ".app-shell"), ("/app.js", "localStorage")):
            status, body = self.get(path)
            self.assertEqual(status, 200)
            self.assertIn(marker, body)

    def test_required_files(self):
        for name in ("README.md", "DEPLOYMENT.md", ".env.example"):
            self.assertTrue((ROOT / name).is_file(), name)

if __name__ == "__main__":
    unittest.main()
"""


STATIC_UI_TEST = """import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import test from 'node:test';
import {Window} from 'happy-dom';

const window = new Window();
const {document} = window;
const html = await readFile(new URL('../index.html', import.meta.url), 'utf8');
const source = await readFile(new URL('../app.js', import.meta.url), 'utf8');
document.write(html.replace(/<script[\\s\\S]*?<\\/script>/g, ''));
Object.defineProperty(window, 'crypto', {value: {randomUUID: () => 'test-id'}});
new Function('window', 'document', 'localStorage', 'crypto', 'FormData', 'Blob', 'URL', source)(window, document, window.localStorage, window.crypto, window.FormData, window.Blob, window.URL);

test('adding a transaction updates totals and persists it', () => {
  document.getElementById('amount').value = '250000';
  document.getElementById('date').value = '2026-12-08';
  document.getElementById('note').value = 'Uji interaksi';
  document.getElementById('transaction-form').dispatchEvent(new window.Event('submit', {bubbles:true, cancelable:true}));
  assert.equal(document.getElementById('count').textContent, '1');
  assert.match(document.getElementById('balance').textContent, /250\\.000/);
  assert.equal(JSON.parse(window.localStorage.getItem('__STORAGE_KEY__')).length, 1);
  assert.match(document.getElementById('transaction-rows').textContent, /Uji interaksi/);
});

test('deleting a transaction restores the empty state', () => {
  document.querySelector('.delete-button').click();
  assert.equal(Number(document.getElementById('count').textContent || 0), 0);
  assert.equal(JSON.parse(window.localStorage.getItem('__STORAGE_KEY__')).length, 0);
  assert.equal(document.getElementById('empty-state').style.display, 'grid');
});
"""


class StaticWebAdapter(TargetAdapter):
    def __init__(self) -> None:
        super().__init__(
            id="static-web",
            name="Static HTML/CSS/JavaScript",
            default_framework="vanilla",
            description="Responsive local-first web application with persistent browser storage.",
            test_commands=[["python3", "-m", "unittest", "discover", "-s", "tests", "-v"], ["node", "--test", "tests/test_ui.mjs"]],
            install_commands=[["npm", "install", "--prefix", "tests", "--ignore-scripts", "--no-audit", "--no-fund"]],
            build_commands=[["node", "--check", "app.js"]],
            run_command=["python3", "-m", "http.server", "{port}", "--bind", "127.0.0.1"],
            owned_paths=["index.html", "styles.css", "app.js", "server.py"],
        )

    def architecture(self, specification: dict[str, Any]) -> dict[str, Any]:
        return {
            "framework": "vanilla",
            "frontend": "Semantic HTML, modern CSS, vanilla JavaScript",
            "backend": "Python standard-library HTTP server for local preview",
            "database": "Browser localStorage with JSON export",
            "folder_structure": ["index.html", "styles.css", "app.js", "server.py", "tests/", "README.md", "DEPLOYMENT.md"],
            "dependencies": {"runtime": [], "development": ["Node.js 20+", "happy-dom (UI interaction tests only)"]},
            "data_model": {"transactions": ["id", "type", "amount", "category", "date", "note", "createdAt"]},
            "api_endpoints": [],
            "security": ["Input validation", "HTML escaping", "No third-party trackers", "No server-side secrets"],
            "commands": {"test": "python3 -m unittest discover -s tests -v", "ui_test": "npm install --prefix tests && npm test --prefix tests", "run": "python3 -m http.server 8000"},
        }

    def generate(self, workdir: Path, specification: dict[str, Any], architecture: dict[str, Any]) -> list[str]:
        title = html.escape(specification.get("name") or "AOGI Workspace")
        summary = html.escape(specification.get("summary") or specification.get("instruction", "Aplikasi kerja modern."))
        instruction = specification.get("instruction", "")
        lang = "id" if any(word in instruction.lower() for word in ("buat", "aplikasi", "dengan", "untuk", "tabungan")) else "en"
        heading = "Dashboard Tabungan" if any(word in instruction.lower() for word in ("tabungan", "saving", "saldo", "keuangan")) else specification.get("name", "Dashboard")
        storage_key = "aogi:" + specification.get("slug", "project")
        files = {
            "index.html": STATIC_INDEX.replace("__LANG__", lang).replace("__TITLE__", title).replace("__DESCRIPTION__", summary).replace("__HEADING__", html.escape(heading)).replace("__SUMMARY__", summary),
            "styles.css": STATIC_CSS,
            "app.js": STATIC_JS.replace("__STORAGE_KEY__", storage_key),
            "server.py": "from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler\n\nclass Handler(SimpleHTTPRequestHandler):\n    def end_headers(self):\n        self.send_header('Cache-Control', 'no-store')\n        super().end_headers()\n\nif __name__ == '__main__':\n    ThreadingHTTPServer(('127.0.0.1', 8000), Handler).serve_forever()\n",
            "tests/test_smoke.py": STATIC_TEST,
            "tests/test_ui.mjs": STATIC_UI_TEST.replace("__STORAGE_KEY__", storage_key),
            "tests/package.json": json.dumps({"private": True, "type": "module", "scripts": {"test": "node --test test_ui.mjs"}, "devDependencies": {"happy-dom": "^21.0.4"}}, indent=2) + "\n",
            "requirements.txt": "# No runtime dependencies. Python 3.11+ is sufficient.\n",
            ".env.example": "# Static build: no credentials required.\n",
            ".gitignore": "__pycache__/\n*.pyc\n.venv/\nnode_modules/\n",
            "README.md": self._readme(specification),
            "DEPLOYMENT.md": self._deployment(specification),
        }
        for relative, content in files.items():
            path = workdir / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        return sorted(files)

    @staticmethod
    def _readme(specification: dict[str, Any]) -> str:
        features = "\n".join(f"- {item}" for item in specification.get("features", [])) or "- Dashboard responsif\n- Penyimpanan lokal permanen"
        return f"""# {specification.get('name', 'AOGI Project')}

{specification.get('summary', '')}

## Fitur
{features}

## Menjalankan

```bash
python3 -m http.server 8000
```

Buka `http://localhost:8000`.

## Pengujian

```bash
python3 -m unittest discover -s tests -v
node --check app.js
npm install --prefix tests
npm test --prefix tests
```

Test UI mengeksekusi JavaScript dalam DOM emulasi (`happy-dom`): menambah transaksi, memeriksa saldo dan `localStorage`, lalu menghapus transaksi. Ini bukan pengganti pengujian browser visual.

## Penyimpanan
Data disimpan di `localStorage` browser. Gunakan **Ekspor JSON** untuk cadangan. Data tidak dikirim ke server.

## Batasan
- Penyimpanan terikat browser dan perangkat.
- Belum ada autentikasi atau sinkronisasi multi-pengguna.
- Tidak ada backend database.

Lihat [DEPLOYMENT.md](DEPLOYMENT.md) untuk publikasi.
"""

    @staticmethod
    def _deployment(specification: dict[str, Any]) -> str:
        return """# Deployment

## GitHub Pages
1. Buat repository GitHub.
2. Upload `index.html`, `styles.css`, dan `app.js` ke root repository.
3. Aktifkan GitHub Pages dari branch `main` dan folder `/ (root)`.

## Netlify / Vercel / Cloudflare Pages
- Build command: kosongkan.
- Output directory: `.`.

## Environment
Tidak ada environment variable atau credential yang diperlukan.

## Pemeriksaan sebelum rilis
- Jalankan test smoke.
- Periksa tampilan pada viewport desktop dan mobile.
- Uji tambah/hapus transaksi serta persistensi setelah reload.
"""
