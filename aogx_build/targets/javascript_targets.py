from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .base import TargetAdapter

REACT_APP = """import { useEffect, useMemo, useState } from 'react';

const STORAGE_KEY = '__STORAGE_KEY__';
const money = new Intl.NumberFormat('id-ID', { style: 'currency', currency: 'IDR', maximumFractionDigits: 0 });
const emptyForm = { type: 'income', amount: '', category: 'Umum', date: new Date().toISOString().slice(0, 10), note: '' };

export default function App() {
  const [items, setItems] = useState(() => {
    try { return JSON.parse(localStorage.getItem(STORAGE_KEY) || '[]'); } catch { return []; }
  });
  const [form, setForm] = useState(emptyForm);
  const [error, setError] = useState('');
  useEffect(() => { localStorage.setItem(STORAGE_KEY, JSON.stringify(items)); }, [items]);
  const totals = useMemo(() => items.reduce((sum, item) => {
    sum[item.type] += Number(item.amount); return sum;
  }, { income: 0, expense: 0 }), [items]);
  const update = (key, value) => setForm((current) => ({ ...current, [key]: value }));
  const submit = (event) => {
    event.preventDefault();
    const amount = Number(form.amount);
    if (!Number.isFinite(amount) || amount <= 0) { setError('Nominal harus lebih besar dari nol.'); return; }
    setItems((current) => [{ ...form, amount, id: crypto.randomUUID(), createdAt: new Date().toISOString() }, ...current]);
    setForm(emptyForm); setError('');
  };
  return <div className="shell">
    <aside><a className="brand" href="#"><span>◆</span> __TITLE__</a><nav><a className="active" href="#overview">Ringkasan</a><a href="#history">Transaksi</a></nav><p className="side-note">Local-first · Data tersimpan di browser ini.</p></aside>
    <main>
      <header><div><p className="eyebrow">AOGI Workspace</p><h1>__HEADING__</h1><p>__SUMMARY__</p></div></header>
      <section id="overview" className="stats">
        <article className="primary"><span>Saldo</span><strong>{money.format(totals.income - totals.expense)}</strong></article>
        <article><span>Pemasukan</span><strong>{money.format(totals.income)}</strong></article>
        <article><span>Pengeluaran</span><strong>{money.format(totals.expense)}</strong></article>
        <article><span>Transaksi</span><strong>{items.length}</strong></article>
      </section>
      <section className="grid">
        <article className="panel"><h2>Tambah transaksi</h2><form onSubmit={submit}>
          <div className="segmented">{['income','expense'].map((type) => <button type="button" key={type} className={form.type === type ? 'selected' : ''} onClick={() => update('type', type)}>{type === 'income' ? 'Pemasukan' : 'Pengeluaran'}</button>)}</div>
          <label>Nominal<input type="number" min="1" value={form.amount} onChange={(e) => update('amount', e.target.value)} required /></label>
          <div className="row"><label>Kategori<select value={form.category} onChange={(e) => update('category', e.target.value)}>{['Umum','Gaji','Tabungan','Makanan','Transportasi','Belanja','Lainnya'].map((x) => <option key={x}>{x}</option>)}</select></label><label>Tanggal<input type="date" value={form.date} onChange={(e) => update('date', e.target.value)} required /></label></div>
          <label>Catatan<input value={form.note} onChange={(e) => update('note', e.target.value)} /></label>
          <p className="error">{error}</p><button className="submit" type="submit">Simpan transaksi</button>
        </form></article>
        <article className="panel"><h2>Riwayat transaksi</h2><div id="history" className="history">{items.length === 0 ? <p className="empty">Belum ada transaksi. Tambahkan data pertama Anda.</p> : items.map((item) => <div className="item" key={item.id}><div><strong>{item.category}</strong><span>{item.date} · {item.note || 'Tanpa catatan'}</span></div><b className={item.type}>{item.type === 'income' ? '+' : '-'}{money.format(item.amount)}</b><button aria-label="Hapus" onClick={() => setItems((current) => current.filter((x) => x.id !== item.id))}>×</button></div>)}</div></article>
      </section>
    </main>
  </div>;
}
"""

REACT_CSS = """*{box-sizing:border-box}body{margin:0;font-family:Inter,system-ui,sans-serif;background:#f5f7fb;color:#172033}.shell{display:grid;grid-template-columns:240px 1fr;min-height:100vh}aside{position:sticky;top:0;height:100vh;background:#fff;border-right:1px solid #e5eaf2;padding:28px 20px;display:flex;flex-direction:column;gap:30px}.brand{display:flex;gap:10px;align-items:center;font-weight:800;color:#172033;text-decoration:none}.brand span{display:grid;place-items:center;width:36px;height:36px;border-radius:11px;background:linear-gradient(135deg,#5b5bd6,#8b5cf6);color:#fff}nav{display:grid;gap:8px}nav a{padding:12px;border-radius:10px;text-decoration:none;color:#687386;font-weight:650}nav a.active{background:#eeeeff;color:#5b5bd6}.side-note{margin-top:auto;color:#687386;font-size:.75rem;line-height:1.6}main{padding:38px clamp(20px,4vw,54px);max-width:1300px;width:100%;margin:auto}header{margin-bottom:28px}.eyebrow{color:#5b5bd6;letter-spacing:.14em;text-transform:uppercase;font-size:.68rem;font-weight:800}h1{font-size:2.4rem;letter-spacing:-.045em;margin:6px 0}header p:last-child{color:#687386}.stats{display:grid;grid-template-columns:repeat(4,1fr);gap:14px;margin-bottom:20px}.stats article{padding:22px;border-radius:18px;background:#fff;border:1px solid #e5eaf2;display:grid;gap:9px}.stats span{color:#687386;font-size:.78rem}.stats strong{font-size:1.4rem}.stats .primary{background:linear-gradient(135deg,#5b5bd6,#7c3aed);color:#fff;border:0}.stats .primary span{color:#ffffffb8}.grid{display:grid;grid-template-columns:.9fr 1.1fr;gap:20px}.panel{background:#fff;border:1px solid #e5eaf2;border-radius:20px;padding:24px;box-shadow:0 16px 45px #1720330d}h2{font-size:1.05rem;margin:0 0 20px}form{display:grid;gap:14px}label{display:grid;gap:7px;color:#687386;font-size:.75rem;font-weight:700}input,select{width:100%;padding:11px;border:1px solid #dfe5ef;border-radius:10px;background:#f8fafc;font:inherit}.row{display:grid;grid-template-columns:1fr 1fr;gap:12px}.segmented{display:grid;grid-template-columns:1fr 1fr;gap:5px;background:#f3f5f9;padding:4px;border-radius:11px}.segmented button{border:0;background:transparent;padding:9px;border-radius:8px;color:#687386;cursor:pointer}.segmented .selected{background:#fff;color:#5b5bd6;box-shadow:0 2px 8px #1720330d}.submit{border:0;border-radius:10px;padding:12px;background:#5b5bd6;color:#fff;font-weight:750;cursor:pointer}.error{min-height:16px;color:#e25555;font-size:.75rem;margin:0}.item{display:flex;gap:12px;align-items:center;padding:14px 0;border-bottom:1px solid #edf0f5}.item div{flex:1;display:grid;gap:4px}.item span{color:#687386;font-size:.72rem}.item b{font-size:.8rem}.item .income{color:#0f9f6e}.item .expense{color:#e25555}.item button{border:0;background:#fff4f4;color:#e25555;border-radius:8px;cursor:pointer;width:30px;height:30px}.empty{color:#687386;text-align:center;padding:50px 10px}@media(max-width:900px){.shell{grid-template-columns:1fr}aside{position:static;height:auto;flex-direction:row;align-items:center}nav{display:flex}.side-note{display:none}.stats{grid-template-columns:1fr 1fr}.grid{grid-template-columns:1fr}}"""

REACT_MAIN = """import React from 'react';
import ReactDOM from 'react-dom/client';
import App from './App.jsx';
import './styles.css';

ReactDOM.createRoot(document.getElementById('root')).render(<React.StrictMode><App /></React.StrictMode>);
"""

NEXT_PAGE = """'use client';
import { useEffect, useMemo, useState } from 'react';

const KEY = '__STORAGE_KEY__';
const money = new Intl.NumberFormat('id-ID', {style:'currency', currency:'IDR', maximumFractionDigits:0});
const initial = {type:'income', amount:'', category:'Umum', date:new Date().toISOString().slice(0,10), note:''};

export default function Page(){
  const [items,setItems]=useState([]); const [form,setForm]=useState(initial); const [error,setError]=useState(''); const [ready,setReady]=useState(false);
  useEffect(()=>{try{setItems(JSON.parse(localStorage.getItem(KEY)||'[]'))}catch{}setReady(true)},[]);
  useEffect(()=>{if(ready)localStorage.setItem(KEY,JSON.stringify(items))},[items,ready]);
  const totals=useMemo(()=>items.reduce((a,x)=>(a[x.type]+=Number(x.amount),a),{income:0,expense:0}),[items]);
  const update=(k,v)=>setForm(s=>({...s,[k]:v}));
  function submit(e){e.preventDefault();const amount=Number(form.amount);if(!Number.isFinite(amount)||amount<=0){setError('Nominal tidak valid');return}setItems(s=>[{...form,amount,id:crypto.randomUUID()},...s]);setForm(initial);setError('')}
  return <main><header><p className="eyebrow">AOGI Workspace</p><h1>__TITLE__</h1><p>__SUMMARY__</p></header><section className="stats">{[['Saldo',totals.income-totals.expense],['Pemasukan',totals.income],['Pengeluaran',totals.expense]].map(([l,v])=><article key={l}><span>{l}</span><strong>{money.format(v)}</strong></article>)}<article><span>Transaksi</span><strong>{items.length}</strong></article></section><section className="grid"><div className="panel"><h2>Tambah transaksi</h2><form onSubmit={submit}><div className="segmented">{['income','expense'].map(t=><button type="button" className={form.type===t?'selected':''} onClick={()=>update('type',t)} key={t}>{t==='income'?'Pemasukan':'Pengeluaran'}</button>)}</div><label>Nominal<input type="number" min="1" value={form.amount} onChange={e=>update('amount',e.target.value)} required/></label><div className="row"><label>Kategori<select value={form.category} onChange={e=>update('category',e.target.value)}>{['Umum','Gaji','Tabungan','Makanan','Transportasi','Belanja','Lainnya'].map(x=><option key={x}>{x}</option>)}</select></label><label>Tanggal<input type="date" value={form.date} onChange={e=>update('date',e.target.value)} required/></label></div><label>Catatan<input value={form.note} onChange={e=>update('note',e.target.value)}/></label><p className="error">{error}</p><button className="submit">Simpan transaksi</button></form></div><div className="panel"><h2>Riwayat</h2>{items.length?items.map(x=><div className="item" key={x.id}><div><strong>{x.category}</strong><span>{x.date} · {x.note||'—'}</span></div><b className={x.type}>{x.type==='income'?'+':'-'}{money.format(x.amount)}</b><button onClick={()=>setItems(s=>s.filter(y=>y.id!==x.id))}>×</button></div>):<p className="empty">Belum ada transaksi.</p>}</div></section></main>
}
"""

NEXT_LAYOUT = """import './globals.css';

export const metadata = { title: '__TITLE__', description: '__SUMMARY__' };
export const viewport = { width: 'device-width', initialScale: 1 };

export default function RootLayout({ children }) {
  return <html lang="id"><body>{children}</body></html>;
}
"""


def _readme(specification: dict[str, Any], framework: str) -> str:
    return f"""# {specification.get('name', 'AOGI Project')}

{specification.get('summary', '')}

## Stack
- {framework}
- React
- Penyimpanan permanen di browser melalui localStorage

## Fitur
""" + "\n".join(f"- {feature}" for feature in specification.get("features", [])) + """

## Instalasi
```bash
npm install
```

## Menjalankan
```bash
npm run dev
```

## Build
```bash
npm run build
```

## Batasan
- Data terikat browser dan belum tersinkronisasi antar-perangkat.
- Autentikasi dan backend database belum disertakan.
"""


class ReactAdapter(TargetAdapter):
    def __init__(self) -> None:
        super().__init__(
            id="react",
            name="React + Vite",
            default_framework="react-vite",
            description="Modern React single-page application with persistent local state.",
            install_commands=[["npm", "install", "--no-audit", "--no-fund"]],
            test_commands=[["npm", "run", "build"]],
            build_commands=[["npm", "run", "build"]],
            run_command=["npm", "run", "dev", "--", "--host", "127.0.0.1", "--port", "{port}"],
            owned_paths=["src/", "index.html", "package.json", "vite.config.js"],
        )

    def architecture(self, specification: dict[str, Any]) -> dict[str, Any]:
        return {
            "framework": "react-vite",
            "frontend": "React + Vite",
            "backend": "None (local-first)",
            "database": "localStorage",
            "folder_structure": ["src/App.jsx", "src/main.jsx", "src/styles.css", "index.html", "package.json"],
            "dependencies": {"runtime": ["react", "react-dom"], "development": ["vite", "@vitejs/plugin-react"]},
            "security": ["React escaping", "Client-side validation", "No third-party trackers"],
            "commands": {"install": "npm install", "dev": "npm run dev", "build": "npm run build"},
        }

    def generate(self, workdir: Path, specification: dict[str, Any], architecture: dict[str, Any]) -> list[str]:
        title = specification.get("name", "AOGI App")
        summary = specification.get("summary", "Aplikasi modern.")
        storage_key = "aogi:" + specification.get("slug", "project")
        files = {
            "package.json": json.dumps({"name": specification.get("slug", "aogi-app"), "private": True, "version": "0.1.0", "type": "module", "scripts": {"dev": "vite", "build": "vite build", "preview": "vite preview"}, "dependencies": {"react": "^18.3.1", "react-dom": "^18.3.1"}, "devDependencies": {"@vitejs/plugin-react": "^4.3.4", "vite": "^5.4.11"}}, indent=2),
            "vite.config.js": "import { defineConfig } from 'vite';\nimport react from '@vitejs/plugin-react';\nexport default defineConfig({ plugins: [react()] });\n",
            "index.html": f"<!doctype html><html lang=\"id\"><head><meta charset=\"UTF-8\"/><meta name=\"viewport\" content=\"width=device-width,initial-scale=1\"/><title>{title}</title></head><body><div id=\"root\"></div><script type=\"module\" src=\"/src/main.jsx\"></script></body></html>\n",
            "src/main.jsx": REACT_MAIN,
            "src/App.jsx": REACT_APP.replace("__STORAGE_KEY__", storage_key).replace("__TITLE__", title).replace("__HEADING__", title).replace("__SUMMARY__", summary),
            "src/styles.css": REACT_CSS,
            ".env.example": "# No credentials required.\n",
            ".gitignore": "node_modules/\ndist/\n.env\n",
            "README.md": _readme(specification, "React + Vite"),
            "DEPLOYMENT.md": "# Deployment\n\nJalankan `npm run build`, lalu deploy direktori `dist/` ke Netlify, Vercel, Cloudflare Pages, atau GitHub Pages.\n\nTidak ada environment variable yang wajib diisi.\n",
        }
        for relative, content in files.items():
            path = workdir / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        return sorted(files)


class NextjsAdapter(TargetAdapter):
    def __init__(self) -> None:
        super().__init__(
            id="nextjs",
            name="Next.js",
            default_framework="nextjs-app-router",
            description="Full-stack-ready React framework using the App Router.",
            install_commands=[["npm", "install", "--no-audit", "--no-fund"]],
            test_commands=[["npm", "run", "build"]],
            build_commands=[["npm", "run", "build"]],
            run_command=["npm", "run", "start", "--", "--hostname", "127.0.0.1", "--port", "{port}"],
            owned_paths=["app/", "next.config.js", "package.json", "jsconfig.json"],
        )

    def architecture(self, specification: dict[str, Any]) -> dict[str, Any]:
        return {
            "framework": "nextjs-app-router",
            "frontend": "Next.js App Router + React",
            "backend": "Next.js server (ready for API routes)",
            "database": "localStorage for MVP",
            "folder_structure": ["app/page.js", "app/layout.js", "app/globals.css", "package.json"],
            "dependencies": {"runtime": ["next", "react", "react-dom"], "development": []},
            "security": ["React escaping", "Client-side validation", "No secrets in client bundle"],
            "commands": {"install": "npm install", "dev": "npm run dev", "build": "npm run build", "start": "npm run start"},
        }

    def generate(self, workdir: Path, specification: dict[str, Any], architecture: dict[str, Any]) -> list[str]:
        title = specification.get("name", "AOGI App")
        summary = specification.get("summary", "Aplikasi modern.")
        storage_key = "aogi:" + specification.get("slug", "project")
        files = {
            "package.json": json.dumps({"name": specification.get("slug", "aogi-app"), "version": "0.1.0", "private": True, "type": "module", "scripts": {"dev": "next dev", "build": "next build", "start": "next start"}, "dependencies": {"next": "^14.2.15", "react": "^18.3.1", "react-dom": "^18.3.1"}, "devDependencies": {}}, indent=2),
            "next.config.js": "/** @type {import('next').NextConfig} */\nconst nextConfig = {};\nexport default nextConfig;\n",
            "jsconfig.json": json.dumps({"compilerOptions": {"paths": {"@/*": ["./*"]}}}, indent=2),
            "app/layout.js": NEXT_LAYOUT.replace("__TITLE__", title).replace("__SUMMARY__", summary),
            "app/page.js": NEXT_PAGE.replace("__STORAGE_KEY__", storage_key).replace("__TITLE__", title).replace("__SUMMARY__", summary),
            "app/globals.css": REACT_CSS + "\nmain{max-width:1200px;margin:auto}\n",
            ".env.example": "# No credentials required.\n",
            ".gitignore": "node_modules/\n.next/\n.env\n",
            "README.md": _readme(specification, "Next.js App Router"),
            "DEPLOYMENT.md": "# Deployment\n\nDeploy repository ini ke Vercel. Build command: `npm run build`. Start command: `npm run start`.\n\nTidak ada environment variable yang wajib diisi.\n",
        }
        for relative, content in files.items():
            path = workdir / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        return sorted(files)
