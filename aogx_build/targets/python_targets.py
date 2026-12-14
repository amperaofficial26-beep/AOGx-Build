from __future__ import annotations

from pathlib import Path
from typing import Any

from .base import TargetAdapter

STORAGE_PY = """import os
import sqlite3
from pathlib import Path

# Basis data disimpan di folder data/ di samping modul ini. APP_DB_PATH hanya
# untuk konfigurasi deployment (bukan input pengguna); nilai kosong memakai
# default sehingga tidak ada satu pun jalur yang dibangun dari data mentah.
DB_PATH = Path(os.getenv('APP_DB_PATH') or Path(__file__).resolve().parent / 'data' / 'app.db').resolve()

def connect():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    return connection

def init_db():
    with connect() as connection:
        connection.execute('''CREATE TABLE IF NOT EXISTS transactions (
            id TEXT PRIMARY KEY,
            type TEXT NOT NULL CHECK(type IN ('income','expense')),
            amount INTEGER NOT NULL CHECK(amount > 0),
            category TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            date TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )''')

def add_transaction(item):
    if item.get('type') not in {'income','expense'}:
        raise ValueError('Jenis transaksi tidak valid')
    try:
        amount = int(item.get('amount', 0))
    except (TypeError, ValueError) as exc:
        raise ValueError('Nominal harus berupa angka') from exc
    if amount <= 0:
        raise ValueError('Nominal harus lebih besar dari nol')
    if not item.get('date'):
        raise ValueError('Tanggal wajib diisi')
    init_db()
    try:
        with connect() as connection:
            connection.execute('INSERT INTO transactions(id,type,amount,category,note,date) VALUES(?,?,?,?,?,?)',
                (str(item['id']), item['type'], amount, str(item.get('category') or 'Umum')[:80], str(item.get('note') or '')[:500], item['date']))
    except sqlite3.Error as exc:
        raise RuntimeError('Gagal menyimpan transaksi ke basis data') from exc

def list_transactions():
    init_db()
    try:
        with connect() as connection:
            return [dict(row) for row in connection.execute('SELECT * FROM transactions ORDER BY date DESC, created_at DESC')]
    except sqlite3.Error as exc:
        raise RuntimeError('Gagal membaca daftar transaksi') from exc

def summary():
    items = list_transactions()
    income = sum(item['amount'] for item in items if item['type'] == 'income')
    expense = sum(item['amount'] for item in items if item['type'] == 'expense')
    return {'income': income, 'expense': expense, 'balance': income-expense, 'count': len(items)}

def delete_transaction(transaction_id):
    init_db()
    try:
        with connect() as connection:
            connection.execute('DELETE FROM transactions WHERE id=?', (str(transaction_id),))
    except sqlite3.Error as exc:
        raise RuntimeError('Gagal menghapus transaksi') from exc
"""

STORAGE_TEST = """import os
import tempfile
import unittest
import uuid
from pathlib import Path

_temp = tempfile.TemporaryDirectory()
os.environ['APP_DB_PATH'] = str(Path(_temp.name) / 'test.db')
import storage

class StorageTest(unittest.TestCase):
    def setUp(self):
        storage.init_db()
        with storage.connect() as connection:
            connection.execute('DELETE FROM transactions')

    def item(self, **overrides):
        value = {'id': str(uuid.uuid4()), 'type': 'income', 'amount': 100000, 'category': 'Gaji', 'note': 'Test', 'date': '2026-01-01'}
        value.update(overrides)
        return value

    def test_persistence_and_summary(self):
        storage.add_transaction(self.item())
        storage.add_transaction(self.item(type='expense', amount=25000))
        self.assertEqual(storage.summary(), {'income':100000,'expense':25000,'balance':75000,'count':2})
        rows = storage.list_transactions()
        self.assertEqual(len(rows), 2)
        for row in rows:
            self.assertRegex(row['created_at'], r'^\\d{4}-\\d{2}-\\d{2}[ T]\\d{2}:\\d{2}:\\d{2}')

    def test_validation(self):
        with self.assertRaises(ValueError):
            storage.add_transaction(self.item(amount=0))
        with self.assertRaises(ValueError):
            storage.add_transaction(self.item(type='invalid'))
        with self.assertRaises(ValueError):
            storage.add_transaction(self.item(amount='bukan-angka'))
        with self.assertRaises(ValueError):
            storage.add_transaction(self.item(date=''))

    def test_delete(self):
        item = self.item()
        storage.add_transaction(item)
        storage.delete_transaction(item['id'])
        self.assertEqual(storage.summary()['count'], 0)
        self.assertEqual(storage.list_transactions(), [])

if __name__ == '__main__':
    unittest.main()
"""

STREAMLIT_APP = """import uuid

import streamlit as st

import storage

DATE_FORMAT = '%Y-%m-%d'

st.set_page_config(page_title='__TITLE__', page_icon='◆', layout='wide')
st.title('__TITLE__')
st.caption('__SUMMARY__')
storage.init_db()

def row_label(item):
    # Format defensif: data tersimpan bisa saja tidak sempurna, jadi tampilan
    # riwayat tidak boleh crash hanya karena satu nilai yang tidak terduga.
    try:
        amount = int(item.get('amount') or 0)
    except (TypeError, ValueError):
        amount = 0
    date_value = str(item.get('date') or '-')
    category = str(item.get('category') or 'Umum')
    return f"{date_value} · {category} · Rp{amount:,}"

try:
    totals = storage.summary()
except RuntimeError as exc:
    st.error(str(exc))
    st.stop()

with st.sidebar:
    st.header('Ringkasan')
    st.metric('Saldo', f"Rp{totals['balance']:,}")
    st.metric('Pemasukan', f"Rp{totals['income']:,}")
    st.metric('Pengeluaran', f"Rp{totals['expense']:,}")

left, right = st.columns([1, 2])
with left:
    st.subheader('Tambah transaksi')
    with st.form('transaction', clear_on_submit=True):
        kind = st.radio('Jenis', ['income', 'expense'], format_func=lambda x: 'Pemasukan' if x == 'income' else 'Pengeluaran', horizontal=True)
        amount = st.number_input('Nominal', min_value=1, step=1000)
        category = st.selectbox('Kategori', ['Umum','Gaji','Tabungan','Makanan','Transportasi','Belanja','Lainnya'])
        date = st.date_input('Tanggal')
        note = st.text_input('Catatan')
        submitted = st.form_submit_button('Simpan', type='primary')
        if submitted:
            try:
                storage.add_transaction({'id':str(uuid.uuid4()),'type':kind,'amount':amount,'category':category,'date':date.strftime(DATE_FORMAT),'note':note})
            except (ValueError, RuntimeError) as exc:
                st.error(f'Gagal menyimpan transaksi: {exc}')
            else:
                st.success('Transaksi tersimpan')
                st.rerun()
with right:
    st.subheader('Riwayat transaksi')
    try:
        items = storage.list_transactions()
    except RuntimeError as exc:
        st.error(str(exc))
        items = []
    if items:
        st.dataframe(items, use_container_width=True, hide_index=True)
        labels = {row_label(item): item for item in items}
        selected = st.selectbox('Hapus transaksi', list(labels))
        if st.button('Hapus'):
            try:
                storage.delete_transaction(labels[selected]['id'])
            except RuntimeError as exc:
                st.error(str(exc))
            else:
                st.rerun()
    else:
        st.info('Belum ada transaksi. Tambahkan transaksi pertama melalui formulir.')
"""

FLASK_APP = """import os
import uuid
from flask import Flask, jsonify, render_template, request
import storage

app = Flask(__name__)

@app.get('/')
def index():
    return render_template('index.html')

@app.get('/api/health')
def health():
    return jsonify(status='ok')

@app.get('/api/transactions')
def transactions():
    return jsonify(storage.list_transactions())

@app.post('/api/transactions')
def add_transaction():
    payload = request.get_json(silent=True) or {}
    payload['id'] = str(uuid.uuid4())
    try:
        storage.add_transaction(payload)
    except (ValueError, TypeError) as exc:
        return jsonify(error=str(exc)), 400
    except RuntimeError as exc:
        return jsonify(error=str(exc)), 500
    return jsonify(payload), 201

@app.delete('/api/transactions/<transaction_id>')
def delete_transaction(transaction_id):
    try:
        storage.delete_transaction(transaction_id)
    except RuntimeError as exc:
        return jsonify(error=str(exc)), 500
    return '', 204

@app.get('/api/summary')
def summary():
    return jsonify(storage.summary())

if __name__ == '__main__':
    app.run(host='127.0.0.1', port=int(os.getenv('PORT', '8000')))
"""

FLASK_HTML = """<!doctype html><html lang="id"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>__TITLE__</title><link rel="stylesheet" href="/static/styles.css"></head><body><main><header><p class="eyebrow">AOGI Workspace</p><h1>__TITLE__</h1><p>__SUMMARY__</p></header><section class="stats" id="stats"></section><section class="panel"><h2>Tambah transaksi</h2><form id="form"><div class="row"><label>Jenis<select name="type"><option value="income">Pemasukan</option><option value="expense">Pengeluaran</option></select></label><label>Nominal<input name="amount" type="number" min="1" required></label><label>Kategori<input name="category" value="Umum"></label><label>Tanggal<input name="date" type="date" required></label></div><label>Catatan<input name="note"></label><p id="error" role="alert"></p><button type="submit">Simpan transaksi</button></form></section><section class="panel"><h2>Riwayat</h2><div id="list"></div></section></main><script src="/static/app.js"></script></body></html>"""

FLASK_JS = """const money=new Intl.NumberFormat('id-ID',{style:'currency',currency:'IDR',maximumFractionDigits:0});const $=id=>document.getElementById(id);async function load(){const [items,sum]=await Promise.all([fetch('/api/transactions').then(r=>r.json()),fetch('/api/summary').then(r=>r.json())]);$('stats').innerHTML=[['Saldo',sum.balance],['Pemasukan',sum.income],['Pengeluaran',sum.expense],['Transaksi',sum.count]].map(([label,value])=>`<article><span>${label}</span><strong>${label==='Transaksi'?value:money.format(value)}</strong></article>`).join('');$('list').innerHTML=items.length?items.map(x=>`<div class="item"><span>${x.date} · ${x.category}</span><strong class="${x.type}">${x.type==='income'?'+':'-'}${money.format(x.amount)}</strong><button data-id="${x.id}">Hapus</button></div>`).join(''):'<p>Belum ada transaksi.</p>';}$('form').addEventListener('submit',async e=>{e.preventDefault();const data=Object.fromEntries(new FormData(e.target));data.amount=Number(data.amount);const response=await fetch('/api/transactions',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});if(!response.ok){$('error').textContent=(await response.json()).error;return}e.target.reset();$('error').textContent='';await load()});$('list').addEventListener('click',async e=>{if(e.target.dataset.id){await fetch('/api/transactions/'+e.target.dataset.id,{method:'DELETE'});await load()}});document.querySelector('[name=date]').value=new Date().toISOString().slice(0,10);load();"""

WEB_CSS = """*{box-sizing:border-box}body{margin:0;font-family:Inter,system-ui,sans-serif;background:#f4f6fb;color:#172033}main{max-width:1080px;margin:auto;padding:40px 20px}header{margin-bottom:28px}h1{font-size:2.2rem;letter-spacing:-.04em;margin:6px 0}h2{font-size:1.1rem}.eyebrow{color:#5b5bd6;font-size:.7rem;font-weight:800;letter-spacing:.14em;text-transform:uppercase}.stats{display:grid;grid-template-columns:repeat(4,1fr);gap:14px;margin-bottom:20px}.stats article,.panel{background:white;border:1px solid #e4e9f2;border-radius:18px;padding:22px;box-shadow:0 14px 40px rgba(23,32,51,.06)}.stats article{display:grid;gap:8px}.stats span{color:#687386;font-size:.8rem}.stats strong{font-size:1.35rem}.panel{margin-bottom:20px}form{display:grid;gap:14px}.row{display:grid;grid-template-columns:repeat(4,1fr);gap:12px}label{display:grid;gap:6px;font-size:.75rem;color:#687386}input,select,button{padding:11px;border:1px solid #dfe5ef;border-radius:10px;font:inherit}button{background:#5b5bd6;color:white;border:0;cursor:pointer;font-weight:700}.item{display:flex;align-items:center;gap:16px;padding:14px 0;border-bottom:1px solid #edf0f5}.item span{flex:1}.item strong.income{color:#0f9f6e}.item strong.expense{color:#e25555}.item button{background:#fff;color:#e25555;border:1px solid #f1c7c7}#error{color:#e25555;min-height:18px}@media(max-width:760px){.stats,.row{grid-template-columns:1fr 1fr}.item{flex-wrap:wrap}}"""

FASTAPI_APP = """import os
import uuid
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
import storage

# Folder statis tetap di samping modul ini; tidak ada jalur yang dibangun dari
# input pengguna sehingga tidak ada risiko penelusuran direktori.
BASE_DIR = Path(__file__).resolve().parent

app = FastAPI(title='__TITLE__')
app.mount('/static', StaticFiles(directory=BASE_DIR / 'static'), name='static')

class Transaction(BaseModel):
    type: str
    amount: int = Field(gt=0)
    category: str = 'Umum'
    note: str = ''
    date: str

@app.get('/')
def index():
    return FileResponse(BASE_DIR / 'static' / 'index.html')

@app.get('/api/health')
def health():
    return {'status':'ok'}

@app.get('/api/transactions')
def transactions():
    try:
        return storage.list_transactions()
    except RuntimeError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

@app.post('/api/transactions', status_code=201)
def add_transaction(item: Transaction):
    payload = item.model_dump()
    payload['id'] = str(uuid.uuid4())
    try:
        storage.add_transaction(payload)
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    return payload

@app.delete('/api/transactions/{transaction_id}', status_code=204)
def delete_transaction(transaction_id: str):
    try:
        storage.delete_transaction(transaction_id)
    except RuntimeError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

@app.get('/api/summary')
def summary():
    try:
        return storage.summary()
    except RuntimeError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
"""

FASTAPI_HTML = FLASK_HTML
FASTAPI_TEST = """import os
import tempfile
import unittest
from pathlib import Path

_temp = tempfile.TemporaryDirectory()
os.environ['APP_DB_PATH'] = str(Path(_temp.name) / 'test.db')
from fastapi.testclient import TestClient
from app import app

class ApiTest(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        import storage
        storage.init_db()
        with storage.connect() as connection:
            connection.execute('DELETE FROM transactions')

    def test_health_and_summary(self):
        self.assertEqual(self.client.get('/api/health').json(), {'status':'ok'})
        self.assertEqual(self.client.get('/api/summary').json()['count'], 0)

    def test_transaction_flow(self):
        payload = {'type':'income','amount':100000,'category':'Gaji','date':'2026-01-01','note':'Test'}
        response = self.client.post('/api/transactions', json=payload)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(self.client.get('/api/summary').json()['balance'], 100000)
        rows = self.client.get('/api/transactions').json()
        self.assertRegex(rows[0]['created_at'], r'^\\d{4}-\\d{2}-\\d{2}')
        transaction_id = response.json()['id']
        self.assertEqual(self.client.delete('/api/transactions/' + transaction_id).status_code, 204)

if __name__ == '__main__':
    unittest.main()
"""

FLASK_TEST = """import os
import tempfile
import unittest
from pathlib import Path

_temp = tempfile.TemporaryDirectory()
os.environ['APP_DB_PATH'] = str(Path(_temp.name) / 'test.db')
from app import app

class ApiTest(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()
        import storage
        storage.init_db()
        with storage.connect() as connection:
            connection.execute('DELETE FROM transactions')

    def test_health_and_summary(self):
        self.assertEqual(self.client.get('/api/health').json, {'status':'ok'})
        self.assertEqual(self.client.get('/api/summary').json['count'], 0)

    def test_transaction_flow(self):
        payload = {'type':'income','amount':100000,'category':'Gaji','date':'2026-01-01','note':'Test'}
        response = self.client.post('/api/transactions', json=payload)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(self.client.get('/api/summary').json['balance'], 100000)
        rows = self.client.get('/api/transactions').json
        self.assertRegex(rows[0]['created_at'], r'^\\d{4}-\\d{2}-\\d{2}')
        transaction_id = response.json['id']
        self.assertEqual(self.client.delete('/api/transactions/' + transaction_id).status_code, 204)

    def test_validation(self):
        response = self.client.post('/api/transactions', json={'type':'income','amount':0,'date':'2026-01-01'})
        self.assertEqual(response.status_code, 400)

if __name__ == '__main__':
    unittest.main()
"""


def _common_files(specification: dict[str, Any]) -> dict[str, str]:
    title = specification.get("name", "AOGI App")
    summary = specification.get("summary", "Aplikasi modern dengan penyimpanan permanen.")
    return {
        "storage.py": STORAGE_PY,
        "tests/test_storage.py": STORAGE_TEST,
        ".env.example": "# Optional: override the SQLite database path\nAPP_DB_PATH=data/app.db\nPORT=8000\n",
        ".gitignore": "__pycache__/\n*.pyc\n.venv/\n.aogi_deps/\ndata/*.db\n",
        "README.md": f"""# {title}

{summary}

## Fitur
""" + "\n".join(f"- {feature}" for feature in specification.get("features", [])) + """

## Instalasi
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Menjalankan
Lihat perintah pada `DEPLOYMENT.md`.

## Pengujian
```bash
python3 -m unittest discover -s tests -v
```

## Penyimpanan
Aplikasi menggunakan SQLite. File database dibuat otomatis pada direktori `data/`.

## Batasan
- Autentikasi multi-pengguna belum disertakan.
- Backup database harus dilakukan secara berkala.
""",
        "DEPLOYMENT.md": """# Deployment

1. Siapkan Python 3.11+.
2. Install `requirements.txt`.
3. Atur `APP_DB_PATH` ke volume persisten pada platform deployment.
4. Jalankan aplikasi dengan perintah yang sesuai framework.
5. Jalankan test sebelum deployment.

Jangan commit file database atau credential ke Git.
""",
    }


class StreamlitAdapter(TargetAdapter):
    def __init__(self) -> None:
        super().__init__(
            id="streamlit-github",
            name="Streamlit + GitHub",
            default_framework="streamlit",
            description="Data application with Streamlit UI and permanent SQLite storage.",
            install_commands=[["python3", "-m", "pip", "install", "--target", ".aogi_deps", "-r", "requirements.txt"]],
            test_commands=[["python3", "-m", "unittest", "discover", "-s", "tests", "-v"], ["python3", "-m", "py_compile", "app.py", "storage.py"]],
            run_command=["python3", "-m", "streamlit", "run", "app.py", "--server.address", "127.0.0.1", "--server.port", "{port}", "--server.headless", "true", "--global.developmentMode", "false", "--browser.gatherUsageStats", "false"],
            owned_paths=["app.py", "storage.py", "requirements.txt"],
        )

    def architecture(self, specification: dict[str, Any]) -> dict[str, Any]:
        return {
            "framework": "streamlit",
            "frontend": "Streamlit widgets, metrics, dataframe",
            "backend": "Python standard library sqlite3",
            "database": "SQLite at data/app.db",
            "folder_structure": ["app.py", "storage.py", "tests/", "requirements.txt", "README.md"],
            "dependencies": {"runtime": ["streamlit"], "development": []},
            "data_model": {"transactions": ["id", "type", "amount", "category", "note", "date", "created_at"]},
            "security": ["Parameterized SQL", "Positive amount validation", "No secrets in browser"],
            "commands": {"install": "pip install -r requirements.txt", "run": "streamlit run app.py", "test": "python3 -m unittest discover -s tests -v"},
        }

    def generate(self, workdir: Path, specification: dict[str, Any], architecture: dict[str, Any]) -> list[str]:
        files = _common_files(specification)
        title = specification.get("name", "AOGI App").replace("'", "\\'")
        summary = specification.get("summary", "Aplikasi modern.").replace("'", "\\'")
        files.update(
            {
                "app.py": STREAMLIT_APP.replace("__TITLE__", title).replace("__SUMMARY__", summary),
                "requirements.txt": "streamlit>=1.40,<2\n",
            }
        )
        for relative, content in files.items():
            path = workdir / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        return sorted(files)


class FlaskAdapter(TargetAdapter):
    def __init__(self) -> None:
        super().__init__(
            id="flask",
            name="Flask",
            default_framework="flask",
            description="Python web application with JSON API and SQLite persistence.",
            install_commands=[["python3", "-m", "pip", "install", "--target", ".aogi_deps", "-r", "requirements.txt"]],
            test_commands=[["python3", "-m", "unittest", "discover", "-s", "tests", "-v"], ["python3", "-m", "py_compile", "app.py", "storage.py"]],
            run_command=["python3", "app.py"],
            owned_paths=["app.py", "storage.py", "templates/", "static/", "requirements.txt"],
        )

    def architecture(self, specification: dict[str, Any]) -> dict[str, Any]:
        return {
            "framework": "flask",
            "frontend": "HTML/CSS/JavaScript",
            "backend": "Flask JSON API",
            "database": "SQLite via parameterized queries",
            "folder_structure": ["app.py", "storage.py", "templates/", "static/", "tests/"],
            "dependencies": {"runtime": ["flask"], "development": []},
            "api_endpoints": ["GET /api/health", "GET/POST /api/transactions", "DELETE /api/transactions/{id}", "GET /api/summary"],
            "security": ["Input validation", "Parameterized SQL", "Local bind address"],
            "commands": {"run": "python3 app.py", "test": "python3 -m unittest discover -s tests -v"},
        }

    def generate(self, workdir: Path, specification: dict[str, Any], architecture: dict[str, Any]) -> list[str]:
        files = _common_files(specification)
        title = specification.get("name", "AOGI App")
        summary = specification.get("summary", "Aplikasi modern.")
        files.update(
            {
                "app.py": FLASK_APP,
                "templates/index.html": FLASK_HTML.replace("__TITLE__", title).replace("__SUMMARY__", summary),
                "static/app.js": FLASK_JS,
                "static/styles.css": WEB_CSS,
                "tests/test_app.py": FLASK_TEST,
                "requirements.txt": "flask>=3,<4\n",
            }
        )
        for relative, content in files.items():
            path = workdir / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        return sorted(files)


class FastAPIAdapter(TargetAdapter):
    def __init__(self) -> None:
        super().__init__(
            id="fastapi",
            name="FastAPI",
            default_framework="fastapi",
            description="Typed Python API with automatic OpenAPI documentation and SQLite.",
            install_commands=[["python3", "-m", "pip", "install", "--target", ".aogi_deps", "-r", "requirements.txt"]],
            test_commands=[["python3", "-m", "unittest", "discover", "-s", "tests", "-v"], ["python3", "-m", "py_compile", "app.py", "storage.py"]],
            run_command=["python3", "-m", "uvicorn", "app:app", "--host", "127.0.0.1", "--port", "{port}"],
            owned_paths=["app.py", "storage.py", "static/", "requirements.txt"],
        )

    def architecture(self, specification: dict[str, Any]) -> dict[str, Any]:
        return {
            "framework": "fastapi",
            "frontend": "Static HTML/CSS/JavaScript",
            "backend": "FastAPI + Pydantic",
            "database": "SQLite via parameterized queries",
            "folder_structure": ["app.py", "storage.py", "static/", "tests/"],
            "dependencies": {"runtime": ["fastapi", "uvicorn", "httpx"], "development": []},
            "api_endpoints": ["GET /api/health", "GET/POST /api/transactions", "DELETE /api/transactions/{id}", "GET /api/summary", "GET /docs"],
            "security": ["Pydantic validation", "Parameterized SQL", "Local bind address"],
            "commands": {"run": "uvicorn app:app --host 127.0.0.1 --port 8000", "test": "python3 -m unittest discover -s tests -v"},
        }

    def generate(self, workdir: Path, specification: dict[str, Any], architecture: dict[str, Any]) -> list[str]:
        files = _common_files(specification)
        title = specification.get("name", "AOGI App")
        summary = specification.get("summary", "Aplikasi modern.")
        files.update(
            {
                "app.py": FASTAPI_APP.replace("__TITLE__", title),
                "static/index.html": FASTAPI_HTML.replace("__TITLE__", title).replace("__SUMMARY__", summary),
                "static/app.js": FLASK_JS,
                "static/styles.css": WEB_CSS,
                "tests/test_app.py": FASTAPI_TEST,
                "requirements.txt": "fastapi>=0.115,<1\nuvicorn>=0.30,<1\nhttpx>=0.27,<1\n",
            }
        )
        for relative, content in files.items():
            path = workdir / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        return sorted(files)
