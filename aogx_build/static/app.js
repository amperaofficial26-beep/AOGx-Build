const state = {
  projects: [], project: null, tasks: [], tests: [], bugs: [], research: [], files: [], release: null,
  providers: [], routes: {}, usage: null, models: {}, view: 'workspace', events: [], lastEventId: 0,
  eventSource: null, selectedFile: null, refreshTimer: null, previewUrl: null, targets: []
};

const $ = (id) => document.getElementById(id);
const esc = (value) => String(value ?? '').replace(/[&<>"']/g, (char) => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));
const api = async (path, options = {}) => {
  const token = sessionStorage.getItem('aogi_api_token') || '';
  const headers = {'Content-Type':'application/json', ...(token ? {Authorization:`Bearer ${token}`} : {}), ...(options.headers || {})};
  const response = await fetch(path, {...options, headers});
  if (response.status === 401 && !options._authRetried) {
    const entered = window.prompt('AOGI API token diperlukan untuk lingkungan ini.');
    if (entered) {
      sessionStorage.setItem('aogi_api_token', entered.trim());
      return api(path, {...options, _authRetried:true});
    }
  }
  const contentType = response.headers.get('content-type') || '';
  const payload = contentType.includes('application/json') ? await response.json() : await response.text();
  if (!response.ok) throw new Error(typeof payload === 'object' ? (payload.detail || JSON.stringify(payload)) : payload);
  return payload;
};
const toast = (message, type = '') => {
  const node = document.createElement('div'); node.className = `toast ${type}`; node.textContent = message;
  $('toast-stack').appendChild(node); setTimeout(() => node.remove(), 4500);
};
const statusLabel = (status) => String(status || '').replaceAll('_', ' ');
const timeLabel = (value) => value ? new Date(value).toLocaleTimeString('id-ID', {hour:'2-digit', minute:'2-digit', second:'2-digit'}) : '—';
const dateLabel = (value) => value ? new Date(value).toLocaleString('id-ID', {day:'2-digit', month:'short', hour:'2-digit', minute:'2-digit'}) : '—';
const number = (value) => Number(value || 0).toLocaleString('id-ID');
const duration = (ms) => !ms ? '—' : ms < 1000 ? `${ms}ms` : `${(ms/1000).toFixed(1)}s`;

async function init() {
  bindEvents();
  try {
    const [health, projects, targets] = await Promise.all([api('/api/health'), api('/api/projects'), api('/api/targets')]);
    state.projects = projects; state.targets = targets;
    $('sandbox-label').textContent = health.sandbox.full_isolation ? `Sandbox ${health.sandbox.backend}` : `Sandbox ${health.sandbox.backend} · dev only`;
    $('target-select').innerHTML = targets.map((target) => `<option value="${esc(target.id)}">${esc(target.name)}</option>`).join('');
    renderProjectSelect();
    if (projects.length) await selectProject(projects[0].id);
    else showView('workspace');
  } catch (error) { toast(error.message, 'error'); }
}

function bindEvents() {
  $('new-project').addEventListener('click', openModal);
  $('hero-new-project').addEventListener('click', openModal);
  $('close-modal').addEventListener('click', closeModal);
  $('project-modal').addEventListener('click', (event) => { if (event.target === $('project-modal')) closeModal(); });
  $('project-form').addEventListener('submit', createProject);
  $('project-select').addEventListener('change', (event) => { if (event.target.value) selectProject(event.target.value); });
  document.querySelectorAll('.nav-item').forEach((button) => button.addEventListener('click', () => showView(button.dataset.view)));
  $('menu-toggle').addEventListener('click', () => $('sidebar').classList.toggle('open'));
  $('refresh-button').addEventListener('click', () => state.project && refreshProject(true));
  $('settings-button').addEventListener('click', () => showView('providers'));
  $('control-start').addEventListener('click', () => control('start'));
  $('control-pause').addEventListener('click', () => control('pause'));
  $('control-resume').addEventListener('click', () => control('resume'));
  $('control-retry').addEventListener('click', () => control('retry'));
  $('control-cancel').addEventListener('click', () => control('cancel'));
  $('control-stop').addEventListener('click', () => control('stop'));
  $('download-project').addEventListener('click', downloadProject);
  $('file-tree').addEventListener('click', (event) => { const button = event.target.closest('[data-file]'); if (button) loadFile(button.dataset.file); });
  $('file-history').addEventListener('click', loadFileHistory);
  $('test-list').addEventListener('click', (event) => { const item = event.target.closest('.test-item'); if (item) item.classList.toggle('open'); });
  $('provider-grid').addEventListener('click', providerAction);
  $('save-routes').addEventListener('click', saveRoutes);
  $('route-table').addEventListener('change', routeChanged);
  $('release-actions').addEventListener('click', releaseAction);
  document.addEventListener('keydown', (event) => { if (event.key === 'Escape') closeModal(); });
}

function openModal() { $('project-modal').classList.remove('hidden'); setTimeout(() => $('project-form').elements.name.focus(), 50); }
function closeModal() { $('project-modal').classList.add('hidden'); }

async function createProject(event) {
  event.preventDefault();
  const form = new FormData(event.currentTarget);
  const payload = {
    name: form.get('name') || null,
    instruction: form.get('instruction'),
    target: form.get('target'),
    framework: form.get('framework') || null,
    requirements: String(form.get('requirements') || '').split('\n').map((item) => item.trim()).filter(Boolean),
    max_iterations: Number(form.get('max_iterations')),
    token_budget: Number(form.get('token_budget')),
    monetary_budget: Number(form.get('monetary_budget')),
    auto_start: true
  };
  try {
    const project = await api('/api/projects', {method:'POST', body:JSON.stringify(payload)});
    closeModal(); event.currentTarget.reset(); await loadProjects(); await selectProject(project.id); toast('Autonomous run dimulai.', 'success');
  } catch (error) { toast(error.message, 'error'); }
}

async function loadProjects() {
  state.projects = await api('/api/projects'); renderProjectSelect();
}

function renderProjectSelect() {
  const current = state.project?.id || '';
  $('project-select').innerHTML = `<option value="">Pilih proyek</option>` + state.projects.map((project) => `<option value="${esc(project.id)}" ${project.id === current ? 'selected' : ''}>${esc(project.name)} · ${esc(statusLabel(project.status))}</option>`).join('');
}

async function selectProject(projectId) {
  closeStream();
  state.project = null; state.events = []; state.lastEventId = 0; state.selectedFile = null; state.previewUrl = null;
  await refreshProject(true);
  openStream(projectId);
  renderProjectSelect();
}

async function refreshProject(heavy = false) {
  if (!state.project?.id) return;
  const id = state.project.id;
  try {
    const requests = [api(`/api/projects/${id}`), api(`/api/projects/${id}/tasks`)];
    if (heavy) requests.push(api(`/api/projects/${id}/tests`), api(`/api/projects/${id}/bugs`), api(`/api/projects/${id}/research`), api(`/api/projects/${id}/files`), api(`/api/projects/${id}/release`));
    const [project, tasks, tests, bugs, research, files, release] = await Promise.all(requests);
    if (state.project?.id !== id) return;
    state.project = project; state.tasks = tasks;
    if (heavy) { state.tests = tests; state.bugs = bugs; state.research = research; state.files = files; state.release = release; }
    renderCurrentView(); renderProjectSelect();
  } catch (error) { if (state.view === 'activity') toast(error.message, 'error'); }
}

function openStream(projectId) {
  if (!window.EventSource) return;
  state.eventSource = new EventSource(`/api/projects/${projectId}/events/stream?after_id=${state.lastEventId}`);
  state.eventSource.onopen = () => $('connection-badge')?.classList.add('connected');
  const handleMessage = (message) => {
    const event = JSON.parse(message.data); state.lastEventId = Math.max(state.lastEventId, event.id);
    state.events.unshift(event); state.events = state.events.slice(0, 300);
    if (state.view === 'activity') renderActivity();
    if (['task_completed','task_failed','phase_changed','run_finished','quality_gate','integration_merge'].includes(event.type)) {
      clearTimeout(state.refreshTimer); state.refreshTimer = setTimeout(() => refreshProject(true), 450);
    }
  };
  state.eventSource.onmessage = handleMessage;
  state.eventSource.addEventListener('activity', handleMessage);
  state.eventSource.onerror = () => $('connection-badge')?.classList.remove('connected');
}

function closeStream() { if (state.eventSource) { state.eventSource.close(); state.eventSource = null; } }

function showView(view) {
  state.view = view;
  document.querySelectorAll('.nav-item').forEach((button) => button.classList.toggle('active', button.dataset.view === view));
  document.querySelectorAll('.view').forEach((section) => section.classList.add('hidden'));
  $(`${view}-view`)?.classList.remove('hidden');
  $('empty-workspace').classList.toggle('hidden', Boolean(state.project) || view !== 'workspace');
  const labels = {workspace:'Workspace', agents:'Agent Center', activity:'Live Activity', research:'Research Center', code:'Code Workspace', testing:'Testing Center', providers:'Provider Monitor', release:'Release Center'};
  $('breadcrumb-view').textContent = labels[view] || view;
  $('sidebar').classList.remove('open');
  if (view === 'providers') loadProviders();
  if (view === 'activity') loadEvents();
  renderCurrentView();
}

function renderCurrentView() {
  if (!state.project) return;
  ({workspace:renderWorkspace, agents:renderAgents, activity:renderActivity, research:renderResearch, code:renderCode, testing:renderTesting, providers:renderProviders, release:renderRelease}[state.view] || (()=>{}))();
}

async function control(action) {
  if (!state.project) return;
  try { await api(`/api/projects/${state.project.id}/${action}`, {method:'POST', body:'{}'}); toast(`Control ${action} dikirim.`, 'success'); await refreshProject(true); }
  catch (error) { toast(error.message, 'error'); }
}

function renderWorkspace() {
  const project = state.project; if (!project) return;
  $('project-name').textContent = project.name;
  $('project-target').textContent = `${project.target} · Run ${project.run_id}`;
  $('project-summary').textContent = project.specification?.summary || project.instruction;
  $('project-status').textContent = statusLabel(project.status);
  $('project-status').className = `status-pill ${project.status}`;
  $('phase-badge').textContent = statusLabel(project.phase);
  $('framework-badge').textContent = project.architecture?.framework || project.target;
  const features = project.specification?.features || [];
  $('feature-count').textContent = `${features.length} fitur`;
  $('project-metrics').innerHTML = [
    ['Progress', `${project.progress}%`, `${project.tasks?.length || state.tasks.length} task tercatat`, true],
    ['Iterasi', `${project.iteration}/${project.max_iterations}`, 'Repair & regression', false],
    ['Token usage', number(project.tokens_used), `Budget ${number(project.token_budget)}`, false],
    ['Biaya tercatat', `$${Number(project.cost_used || 0).toFixed(4)}`, `Budget $${Number(project.monetary_budget || 0).toFixed(2)}`, false]
  ].map(([label,value,note,accent]) => `<article class="metric-card ${accent?'accent':''}"><span>${label}</span><strong>${value}</strong><small>${note}</small></article>`).join('');
  $('pipeline').innerHTML = state.tasks.map((task) => `<div class="pipeline-step ${task.status}"><span class="step-marker">${task.status === 'succeeded' ? '✓' : task.status === 'failed' ? '!' : task.status === 'running' ? '◌' : '·'}</span><div><strong>${esc(task.name.replaceAll('_',' '))}</strong><small>${esc(task.agent)} · ${esc(task.provider || task.model || 'local/deterministic')}</small></div><span class="step-status">${esc(statusLabel(task.status))}</span></div>`).join('') || '<div class="empty-panel">Belum ada task.</div>';
  const gate = project.quality_gate;
  const checks = gate?.checks || {};
  const passCount = Object.values(checks).filter(Boolean).length;
  const total = Object.keys(checks).length || 1;
  $('quality-summary').innerHTML = `<div class="quality-ring" style="--progress:${Math.round(passCount/total*100)}"><strong>${passCount}/${total}</strong></div>` + (Object.keys(checks).length ? Object.entries(checks).map(([key,value]) => `<div class="quality-row"><span>${esc(key.replaceAll('_',' '))}</span><b class="${value?'pass':'fail'}">${value?'PASS':'FAIL'}</b></div>`).join('') : '<div class="empty-panel">Quality gate belum dievaluasi.</div>');
  $('specification').innerHTML = features.map((feature) => `<div class="spec-item"><i>◆</i><span>${esc(feature)}</span></div>`).join('') || '<div class="empty-panel">Spesifikasi belum tersedia.</div>';
  const architecture = project.architecture || {};
  const items = [['Frontend',architecture.frontend],['Backend',architecture.backend],['Database',architecture.database],['Dependencies',Object.entries(architecture.dependencies || {}).map(([k,v]) => `${k}: ${Array.isArray(v)?v.join(', '):v}`).join(' · ')],['Keamanan',(architecture.security || []).join(' · ')],['Struktur',(architecture.folder_structure || []).join(' · ')]];
  $('architecture').innerHTML = items.map(([label,value]) => `<div class="architecture-item"><span>${label}</span><strong>${esc(value || '—')}</strong></div>`).join('');
  const running = ['running','paused','cancelling','stopping'].includes(project.status);
  $('control-start').disabled = running; $('control-pause').disabled = !running; $('control-resume').disabled = project.status !== 'paused'; $('control-retry').disabled = running;
}

function renderAgents() {
  const names = {project_manager:'PM',researcher:'RS',architect:'AR',developer:'DEV',integration:'INT',code_reviewer:'REV',testing_engineer:'QA',debugging:'DBG',release_manager:'REL'};
  $('agent-grid').innerHTML = state.tasks.map((task) => `<article class="agent-card ${task.status}"><div class="agent-top"><div class="agent-avatar">${names[task.agent] || 'AI'}</div><span class="status-pill ${task.status}">${esc(statusLabel(task.status))}</span></div><h3>${esc(task.name.replaceAll('_',' '))}</h3><p>${esc(task.description)}</p><div class="agent-meta"><div><span>Provider / model</span><strong>${esc(task.provider || task.model || 'local / deterministic')}</strong></div><div><span>Attempt</span><strong>${task.attempts}/${task.max_attempts}</strong></div><div><span>Durasi</span><strong>${duration(task.duration_ms)}</strong></div><div><span>Dependency</span><strong>${esc((task.dependencies || []).join(', ') || '—')}</strong></div>${task.error?`<div><span>Error</span><strong class="fail">${esc(task.error.slice(0,120))}</strong></div>`:''}</div></article>`).join('') || '<div class="empty-panel">Belum ada agent task.</div>';
}

async function loadEvents() {
  if (!state.project) return;
  try { const payload = await api(`/api/projects/${state.project.id}/events?after_id=0&limit=300`); state.events = payload.events.reverse(); state.lastEventId = payload.last_id; renderActivity(); } catch (error) { toast(error.message, 'error'); }
}

function renderActivity() {
  $('activity-feed').innerHTML = state.events.map((event) => `<div class="activity-item ${event.level}"><span class="activity-time">${timeLabel(event.created_at)}</span><span class="activity-dot"></span><div class="activity-body"><strong>${esc(event.message)}</strong><p>${esc(event.agent || event.type)} · ${esc(event.type)}</p><small>${esc(dateLabel(event.created_at))}</small></div></div>`).join('') || '<div class="empty-panel">Belum ada event sistem.</div>';
}

function renderResearch() {
  const sources = state.research || [];
  $('research-content').innerHTML = sources.length ? `<div class="research-grid">${sources.map((source) => `<article class="research-card"><span class="badge">${esc(source.source)}</span><h3>${esc(source.title)}</h3><a href="${esc(source.url)}" target="_blank" rel="noreferrer">${esc(source.url)}</a><p>${esc((source.content || '').slice(0,700))}</p></article>`).join('')}</div>` : '<div class="empty-panel">Belum ada sumber riset. Jika Tavily belum dikonfigurasi, sistem akan menandai riset sebagai <strong>skipped</strong> dan tidak mengarang referensi.</div>';
}

function renderCode() {
  $('file-tree').innerHTML = `<div class="file-tree-title">${state.files.length} file terintegrasi</div>` + state.files.map((file) => `<button class="file-item ${state.selectedFile===file.path?'active':''}" data-file="${esc(file.path)}"><span>${esc(file.extension || '·')}</span>${esc(file.path)}</button>`).join('') || '<div class="empty-panel">Workspace belum memiliki file.</div>';
  if (state.selectedFile) $('file-title').textContent = state.selectedFile;
}

async function loadFile(path) {
  state.selectedFile = path; renderCode();
  try { const payload = await api(`/api/projects/${state.project.id}/files/content?path=${encodeURIComponent(path)}`); $('file-content').textContent = payload.content; $('file-history-content').classList.add('hidden'); }
  catch (error) { toast(error.message, 'error'); }
}

async function loadFileHistory() {
  if (!state.selectedFile) return toast('Pilih file terlebih dahulu.');
  try { const history = await api(`/api/projects/${state.project.id}/files/history?path=${encodeURIComponent(state.selectedFile)}`); $('file-history-content').classList.remove('hidden'); $('file-history-content').innerHTML = history.map((item) => `<div class="history-item"><strong>${esc(item.change_type)} · ${esc(item.content_hash.slice(0,12))}</strong><span>${esc(dateLabel(item.created_at))} · ${number(item.size)} bytes · ${esc(item.task_id || 'system')}</span></div>`).join('') || '<div class="empty-panel">Belum ada histori.</div>'; }
  catch (error) { toast(error.message, 'error'); }
}

function renderTesting() {
  const passed = state.tests.filter((test) => test.status === 'passed').length;
  const failed = state.tests.filter((test) => test.status === 'failed').length;
  const openBugs = state.bugs.filter((bug) => bug.status === 'open').length;
  $('testing-metrics').innerHTML = [['Test lulus',passed,'',true],['Test gagal',failed,'',false],['Bug terbuka',openBugs,'',false],['Total bukti',state.tests.length,'record pengujian',false]].map(([label,value,note,accent]) => `<article class="metric-card ${accent?'accent':''}"><span>${label}</span><strong>${value}</strong><small>${note}</small></article>`).join('');
  $('test-list').innerHTML = state.tests.map((test) => { const category = test.command?.category || 'test'; const command = Array.isArray(test.command?.command) ? test.command.command.join(' ') : test.command?.feature || ''; return `<div class="test-item ${test.status}"><div class="test-summary"><span class="test-icon">${test.status==='passed'?'✓':'!'}</span><div><strong>${esc(category)} · ${esc(command)}</strong><small>exit ${test.exit_code ?? '—'} · ${duration(test.duration_ms)} · ${esc(dateLabel(test.created_at))}</small></div><span class="badge">${esc(test.status)}</span></div><pre class="test-output">${esc(test.output || '')}</pre></div>`; }).join('') || '<div class="empty-panel">Belum ada test yang dijalankan.</div>';
  $('bug-list').innerHTML = state.bugs.map((bug) => `<article class="bug-item"><div class="bug-top"><span class="severity ${bug.severity}">${esc(bug.severity)}</span><span class="badge">${esc(bug.status)}</span></div><strong>${esc(bug.title)}</strong><p>${esc((bug.description || '').slice(0,500))}</p></article>`).join('') || '<div class="empty-panel">Tidak ada bug tercatat.</div>';
}

async function loadProviders() {
  try {
    const [payload, usage] = await Promise.all([api('/api/providers'), api('/api/providers/usage')]);
    state.providers = payload.providers; state.routes = payload.routes; state.usage = usage; renderProviders();
  } catch (error) { toast(error.message, 'error'); }
}

function renderProviders() {
  const configured = state.providers.filter((provider) => provider.configured).length;
  $('provider-count').textContent = `${configured} configured`;
  $('provider-grid').innerHTML = state.providers.map((provider) => `<article class="provider-card" data-provider="${provider.id}"><div class="provider-head"><div class="provider-logo">${esc(provider.name.slice(0,1))}</div><span class="status-pill ${provider.status==='connected'?'running':provider.status==='error'?'failed':''}">${esc(provider.status)}</span></div><h3>${esc(provider.name)}</h3><p>${provider.configured?`Key ${esc(provider.key_hint)} · ${provider.models.length} model`:'Belum dikonfigurasi'}</p><div class="provider-state ${provider.status}"><i></i>${esc(provider.last_error || (provider.enabled?'Enabled':'Disabled'))}</div><input type="password" data-key placeholder="${provider.configured?'Masukkan key baru untuk mengganti':'API key'}" autocomplete="off" /><div class="provider-actions"><button class="button primary small" data-action="save">Simpan</button><button class="button secondary small" data-action="test">Test koneksi</button>${provider.id!=='tavily' && provider.id!=='nvidia'?'<button class="button secondary small" data-action="models">Muat model</button>':''}<a class="button ghost small" href="${esc(provider.docs_url)}" target="_blank" rel="noreferrer">Docs</a></div><div class="provider-capabilities">${provider.capabilities.map((capability)=>`<span>${esc(capability)}</span>`).join('')}</div></article>`).join('');
  const capabilities = ['general','reasoning','coding','vision','review','rerank'];
  const providerOptions = (selected) => state.providers.filter((provider) => provider.id !== 'tavily').map((provider) => `<option value="${provider.id}" ${provider.id===selected?'selected':''}>${esc(provider.name)}</option>`).join('');
  $('route-table').innerHTML = capabilities.map((capability) => { const route = state.routes[capability] || {}; const fallback = (route.fallbacks || [])[0] || {}; return `<div class="route-row" data-capability="${capability}"><strong>${capability}</strong><label>Provider<select data-field="provider">${providerOptions(route.provider)}</select></label><label>Model<input data-field="model" value="${esc(route.model || '')}" list="models-${esc(route.provider)}" placeholder="Pilih dari katalog" /></label><label>Fallback<select data-field="fallback_provider">${providerOptions(fallback.provider)}</select></label><label>Model fallback<input data-field="fallback_model" value="${esc(fallback.model || '')}" list="models-${esc(fallback.provider)}" placeholder="Opsional" /></label><span class="badge">${route.provider?'configured':'unconfigured'}</span></div>`; }).join('') + state.providers.filter((provider) => provider.id !== 'tavily').map((provider) => `<datalist id="models-${provider.id}">${(state.models[provider.id] || provider.models || []).map((model)=>`<option value="${esc(model.id)}">${esc(model.name || model.id)}</option>`).join('')}</datalist>`).join('');
  const rows = state.usage?.aggregate || [];
  $('usage-content').innerHTML = rows.length ? `<div style="overflow:auto"><table class="usage-table"><thead><tr><th>Provider</th><th>Model</th><th>Status</th><th>Requests</th><th>Tokens</th><th>Cost</th><th>Avg</th></tr></thead><tbody>${rows.map((row)=>`<tr><td>${esc(row.provider)}</td><td>${esc(row.model)}</td><td>${esc(row.status)}</td><td>${number(row.requests)}</td><td>${number(Number(row.input_tokens||0)+Number(row.output_tokens||0))}</td><td>$${Number(row.cost||0).toFixed(4)}</td><td>${duration(Math.round(row.avg_duration_ms||0))}</td></tr>`).join('')}</tbody></table></div>` : '<div class="empty-panel">Belum ada usage provider. Penggunaan akan muncul setelah request AI nyata.</div>';
}

async function providerAction(event) {
  const button = event.target.closest('[data-action]'); if (!button) return;
  const card = button.closest('[data-provider]'); const providerId = card.dataset.provider;
  try {
    if (button.dataset.action === 'save') {
      const key = card.querySelector('[data-key]').value.trim();
      await api(`/api/providers/${providerId}`, {method:'PUT', body:JSON.stringify({api_key:key || null, enabled:true})});
      toast('Provider disimpan di backend.', 'success');
    } else if (button.dataset.action === 'test') {
      const result = await api(`/api/providers/${providerId}/test`, {method:'POST'});
      toast(result.status === 'connected' ? `${providerId} terhubung.` : result.error, result.status === 'connected' ? 'success' : 'error');
    } else if (button.dataset.action === 'models') {
      const result = await api(`/api/providers/${providerId}/models`); state.models[providerId] = result.models; toast(`${result.models.length} model dimuat.`, 'success');
    }
    await loadProviders();
  } catch (error) { toast(error.message, 'error'); }
}

function routeChanged(event) {
  const row = event.target.closest('.route-row'); if (!row) return;
  if (event.target.dataset.field?.includes('provider')) {
    const provider = event.target.value;
    const modelInput = row.querySelector(event.target.dataset.field === 'provider' ? '[data-field="model"]' : '[data-field="fallback_model"]');
    if (modelInput) modelInput.setAttribute('list', `models-${provider}`);
  }
}

async function saveRoutes() {
  const routes = {};
  document.querySelectorAll('.route-row').forEach((row) => {
    const capability = row.dataset.capability;
    const provider = row.querySelector('[data-field="provider"]').value;
    const model = row.querySelector('[data-field="model"]').value.trim();
    const fallbackProvider = row.querySelector('[data-field="fallback_provider"]').value;
    const fallbackModel = row.querySelector('[data-field="fallback_model"]').value.trim();
    if (model) routes[capability] = {provider, model, fallbacks: fallbackModel ? [{provider:fallbackProvider, model:fallbackModel}] : []};
  });
  try { await api('/api/providers/config/routes', {method:'PUT', body:JSON.stringify({routes})}); toast('Routing model disimpan.', 'success'); await loadProviders(); }
  catch (error) { toast(error.message, 'error'); }
}

function renderRelease() {
  const gate = state.release?.quality_gate || state.project?.quality_gate || {};
  $('release-status').textContent = gate.status || statusLabel(state.project?.status);
  $('release-status').className = `status-pill ${gate.ready?'ready_for_release':'needs_attention'}`;
  $('release-checks').innerHTML = Object.keys(gate.checks || {}).length ? Object.entries(gate.checks).map(([key,value]) => `<div class="release-check ${value?'':'fail'}"><span class="check-icon">${value?'✓':'!'}</span><div><strong>${esc(key.replaceAll('_',' '))}</strong><small>${value?'Terpenuhi berdasarkan bukti backend':'Belum terpenuhi'}</small></div><b class="${value?'pass':'fail'}">${value?'PASS':'FAIL'}</b></div>`).join('') : '<div class="empty-panel">Quality gate belum tersedia.</div>';
  $('release-actions').innerHTML = `<button class="button primary" data-action="download">Unduh source ZIP</button><button class="button secondary" data-action="preview">${state.previewUrl?'Buka preview':'Jalankan preview'}</button>${state.previewUrl?`<a class="button secondary" href="${state.previewUrl}" target="_blank" rel="noreferrer">Preview di tab baru</a><button class="button ghost" data-action="stop-preview">Stop preview</button>`:''}<div class="note-item"><strong>External actions</strong>Push dan deployment tidak dilakukan tanpa izin eksplisit.</div>`;
  const limitations = gate.limitations || state.project?.specification?.assumptions || [];
  $('release-notes').innerHTML = (limitations.length?limitations:['Belum ada keterbatasan yang dicatat.']).map((item)=>`<div class="note-item">${esc(item)}</div>`).join('') + `<div class="note-item"><strong>Status klaim</strong>${esc(gate.status || 'Belum dievaluasi')}. Aplikasi tidak pernah dilabeli “sempurna” atau “bebas bug”; status hanya mencerminkan pemeriksaan yang tercatat.</div>`;
}

async function releaseAction(event) {
  const button = event.target.closest('[data-action]'); if (!button || !state.project) return;
  const action = button.dataset.action;
  if (action === 'download') return downloadProject();
  try {
    if (action === 'preview') {
      const result = await api(`/api/projects/${state.project.id}/preview/start`, {method:'POST'});
      state.previewUrl = `/api/projects/${state.project.id}/preview/`; renderRelease(); toast('Preview berjalan.', 'success');
    } else if (action === 'stop-preview') {
      await api(`/api/projects/${state.project.id}/preview/stop`, {method:'POST'}); state.previewUrl = null; renderRelease(); toast('Preview dihentikan.');
    }
  } catch (error) { toast(error.message, 'error'); }
}

function downloadProject() {
  if (!state.project) return;
  window.location.href = `/api/projects/${state.project.id}/download`;
}

setInterval(() => { if (state.project && !document.hidden) { refreshProject(false); if (state.view === 'activity' && (!state.eventSource || state.eventSource.readyState !== window.EventSource.OPEN)) loadEvents(); } }, 3500);
init();
