const $ = (id) => document.getElementById(id);
let token = sessionStorage.getItem('docmind_token') || '';
// Remove the legacy long-lived localStorage access token from the first MVP.
localStorage.removeItem('docmind_token');
let currentUser = null;
let isRegister = false;
let documents = [];
let visibleDocuments = [];
let conversations = [];
let currentConversationId = null;
let toastTimer = null;
let authEmailPending = '';
let passwordResetEmail = '';
let appConfig = { google_enabled: false, registration_enabled: true, max_upload_mb: 15 };

function escapeHtml(value = '') {
  return String(value).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}
function showToast(message) {
  const el = $('toast'); if (!el) return;
  el.textContent = message; el.classList.add('show');
  clearTimeout(toastTimer); toastTimer = setTimeout(() => el.classList.remove('show'), 3800);
}
function setToken(value) {
  token = value || '';
  if (token) sessionStorage.setItem('docmind_token', token);
  else sessionStorage.removeItem('docmind_token');
}
async function refreshAccessToken() {
  const response = await fetch('/api/auth/refresh', { method: 'POST', credentials: 'same-origin' });
  if (!response.ok) { setToken(''); return false; }
  const data = await response.json(); setToken(data.access_token); currentUser = data.user; return true;
}
async function api(path, options = {}, allowRefresh = true) {
  const headers = { ...(options.headers || {}) };
  if (token) headers.Authorization = `Bearer ${token}`;
  if (options.body && !(options.body instanceof FormData)) headers['Content-Type'] = 'application/json';
  const response = await fetch(path, { ...options, headers, credentials: 'same-origin' });
  let data = {}; try { data = await response.json(); } catch { /* response may be empty */ }
  if (response.status === 401 && allowRefresh) {
    if (await refreshAccessToken()) return api(path, options, false);
    if (token) setToken('');
    throw new Error(data.detail || 'Your session expired. Please sign in again.');
  }
  if (!response.ok) throw new Error(data.detail || `Request failed (${response.status})`);
  return data;
}
function showAuthPanel(name) {
  $('authFormPanel').classList.toggle('hidden', name !== 'auth');
  $('verifyPanel').classList.toggle('hidden', name !== 'verify');
  $('forgotPanel').classList.toggle('hidden', name !== 'forgot');
}
function setAuthMode(register) {
  isRegister = register;
  $('authTitle').textContent = register ? 'Create your account' : 'Welcome back';
  $('authSubtitle').textContent = register ? 'Start building your private AI knowledge base.' : 'Sign in to continue to your workspace.';
  $('nameField').classList.toggle('hidden', !register);
  $('fullName').required = register;
  $('password').autocomplete = register ? 'new-password' : 'current-password';
  $('authSubmit').innerHTML = register ? 'Create account <span>→</span>' : 'Sign in <span>→</span>';
  $('switchText').textContent = register ? 'Already have an account?' : 'New to DocMind?';
  $('switchAuth').textContent = register ? 'Sign in' : 'Create an account';
  $('forgotLink').classList.toggle('hidden', register);
  $('authError').classList.add('hidden');
  showAuthPanel('auth');
}
$('switchAuth').addEventListener('click', () => setAuthMode(!isRegister));
$('authForm').addEventListener('submit', async e => {
  e.preventDefault(); $('authError').classList.add('hidden'); $('authSubmit').disabled = true;
  const email = $('email').value.trim().toLowerCase();
  try {
    if (isRegister) {
      const result = await api('/api/auth/register', { method: 'POST', body: JSON.stringify({ email, full_name: $('fullName').value.trim(), password: $('password').value }) }, false);
      authEmailPending = email; $('verifyEmailLabel').textContent = email; showAuthPanel('verify');
      if (result.dev_code) { $('verifyCode').value = result.dev_code; showToast(`Development verification code: ${result.dev_code}`); }
      else showToast(result.message || 'Verification code sent.');
    } else {
      const result = await api('/api/auth/login', { method: 'POST', body: JSON.stringify({ email, password: $('password').value }) }, false);
      setToken(result.access_token); currentUser = result.user; await enterApp();
    }
  } catch (err) { $('authError').textContent = err.message; $('authError').classList.remove('hidden'); }
  finally { $('authSubmit').disabled = false; }
});
$('easyAccessForm').addEventListener('submit', async e => {
  e.preventDefault();

  const button = $('easyAccessSubmit');
  const error = $('easyAccessError');
  error.classList.add('hidden');

  const fullName = $('easyName').value.trim();
  const email = $('easyEmail').value.trim().toLowerCase();
  const password = $('easyPassword').value;
  const confirmPassword = $('easyPasswordConfirm').value;

  if (fullName.length < 2) {
    error.textContent = 'Please enter your full name.';
    error.classList.remove('hidden');
    return;
  }
  if (password.length < 8 || password.length > 128) {
    error.textContent = 'Your password must be between 8 and 128 characters.';
    error.classList.remove('hidden');
    return;
  }
  if (password !== confirmPassword) {
    error.textContent = 'The passwords do not match.';
    error.classList.remove('hidden');
    $('easyPasswordConfirm').focus();
    return;
  }

  button.disabled = true;
  button.innerHTML = 'Creating your workspace…';

  try {
    const result = await api('/api/auth/easy-access', {
      method: 'POST',
      body: JSON.stringify({ full_name: fullName, email, password })
    }, false);

    setToken(result.access_token);
    currentUser = result.user;
    await enterApp();

    if (!$('appShell').classList.contains('hidden')) {
      $('easyAccessForm').reset();
      showToast('Your DocMind account is ready. Welcome!');
    } else {
      setToken('');
    }
  } catch (err) {
    error.textContent = err.message || 'Unable to create your account. Please try again.';
    error.classList.remove('hidden');
  } finally {
    button.disabled = false;
    button.innerHTML = 'Create workspace <span>→</span>';
  }
});
$('verifyForm').addEventListener('submit', async e => {
  e.preventDefault(); $('verifyError').classList.add('hidden');
  try {
    const result = await api('/api/auth/verify-email', { method: 'POST', body: JSON.stringify({ email: authEmailPending, code: $('verifyCode').value.trim() }) }, false);
    setToken(result.access_token); currentUser = result.user; await enterApp();
  } catch (err) { $('verifyError').textContent = err.message; $('verifyError').classList.remove('hidden'); }
});
$('backToAuth').addEventListener('click', () => setAuthMode(false));
$('resendCode').addEventListener('click', async () => {
  try { const result = await api('/api/auth/resend-verification', { method: 'POST', body: JSON.stringify({ email: authEmailPending }) }, false);
    if (result.dev_code) { $('verifyCode').value = result.dev_code; showToast(`Development verification code: ${result.dev_code}`); } else showToast(result.message);
  } catch (err) { showToast(err.message); }
});
$('forgotLink').addEventListener('click', () => { $('forgotEmail').value = $('email').value; $('forgotError').classList.add('hidden'); $('resetForm').classList.add('hidden'); showAuthPanel('forgot'); });
$('backFromForgot').addEventListener('click', () => setAuthMode(false));
$('forgotForm').addEventListener('submit', async e => {
  e.preventDefault(); $('forgotError').classList.add('hidden'); passwordResetEmail = $('forgotEmail').value.trim().toLowerCase();
  try {
    const result = await api('/api/auth/forgot-password', { method: 'POST', body: JSON.stringify({ email: passwordResetEmail }) }, false);
    $('resetForm').classList.remove('hidden');
    if (result.dev_code) { $('resetCode').value = result.dev_code; showToast(`Development recovery code: ${result.dev_code}`); }
    else showToast(result.message || 'Check your email for the recovery code.');
  } catch (err) { $('forgotError').textContent = err.message; $('forgotError').classList.remove('hidden'); }
});
$('resetForm').addEventListener('submit', async e => {
  e.preventDefault(); $('resetError').classList.add('hidden');
  try {
    const result = await api('/api/auth/reset-password', { method: 'POST', body: JSON.stringify({ email: passwordResetEmail, code: $('resetCode').value.trim(), new_password: $('newPassword').value }) }, false);
    showToast(result.message); $('password').value = ''; $('email').value = passwordResetEmail; setAuthMode(false);
  } catch (err) { $('resetError').textContent = err.message; $('resetError').classList.remove('hidden'); }
});
$('googleSignIn').addEventListener('click', () => {
  if (!appConfig.google_enabled) { showToast('Google Sign-In is not configured yet. Add GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET to .env.'); return; }
  window.location.href = '/api/auth/google/start';
});

async function loadPublicConfig() {
  try {
    appConfig = await api('/api/config', {}, false);
    $('googleHelp').classList.toggle('hidden', !!appConfig.google_enabled);
    if (!appConfig.google_enabled) $('googleSignIn').title = 'Configure GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET in .env to enable Google Sign-In.';
    if (!appConfig.registration_enabled) $('switchAuth').disabled = true;
  } catch { /* public configuration is optional for rendering */ }
}
async function enterApp() {
  try {
    currentUser = await api('/api/auth/me');
    $('authScreen').classList.add('hidden'); $('appShell').classList.remove('hidden');
    updateUserUI(); showView('overview');
    await Promise.all([refreshDashboard(), refreshDocuments(), refreshConversations()]);
  } catch (err) { showToast(err.message); }
}
function updateUserUI() {
  const label = currentUser?.full_name || currentUser?.email?.split('@')[0] || 'User';
  $('userName').textContent = label; $('userEmail').textContent = currentUser?.email || '';
  $('userAvatar').textContent = label[0].toUpperCase(); $('settingsAvatar').textContent = label[0].toUpperCase();
  $('greetingName').textContent = label.split(' ')[0]; $('settingsEmail').textContent = currentUser?.email || '';
  $('profileName').value = currentUser?.full_name || '';
  $('googleStatus').textContent = currentUser?.google_connected ? 'Google account connected' : 'Email account';
  $('googleConnectionText').textContent = currentUser?.google_connected ? 'Connected to this DocMind account' : 'Not connected';
  $('connectGoogle').textContent = currentUser?.google_connected ? 'Google connected' : 'Connect Google';
  $('currentPasswordField').classList.toggle('hidden', !currentUser?.has_password);
  $('currentPassword').required = !!currentUser?.has_password;
  $('passwordSubmit').textContent = currentUser?.has_password ? 'Update password' : 'Create password';
  $('passwordHelp').textContent = currentUser?.has_password ? 'Use a unique password of at least 8 characters.' : 'You currently sign in with Google. You can create a password as an additional sign-in method.';
}
async function logout(show = true) {
  try { await fetch('/api/auth/logout', { method: 'POST', credentials: 'same-origin', headers: token ? { Authorization: `Bearer ${token}` } : {} }); } catch { /* still clear local session */ }
  setToken(''); currentUser = null; currentConversationId = null;
  $('appShell').classList.add('hidden'); $('authScreen').classList.remove('hidden'); $('password').value = ''; setAuthMode(false);
  if (show) showToast('You have signed out.');
}
$('logoutBtn').addEventListener('click', () => logout());
$('accountMenu').addEventListener('click', () => showView('settings'));
$('connectGoogle').addEventListener('click', async e => {
  e.preventDefault();
  if (currentUser?.google_connected) { showToast('Google is already connected to this account.'); return; }
  try { const result = await api('/api/auth/google/link/start', { method: 'POST' }); window.location.href = result.authorization_url; }
  catch (err) { showToast(err.message); }
});

function showView(name) {
  const views = ['overview', 'chat', 'library', 'settings'];
  views.forEach(v => $(`${v}View`).classList.toggle('hidden', v !== name));
  document.querySelectorAll('.nav-item').forEach(el => el.classList.toggle('active', el.dataset.view === name));
  const labels = { overview: 'Overview', chat: 'AI workspace', library: 'Document library', settings: 'Settings' };
  $('breadcrumbPage').textContent = labels[name] || name;
  $('sidebar').classList.remove('open');
  if (name === 'library') refreshDocuments();
  if (name === 'settings') { updateUserUI(); showSettingsTab('profile'); loadSessions(); }
  if (name === 'chat') { refreshConversations(); updateComposer(); }
}
document.querySelectorAll('.nav-item').forEach(el => el.addEventListener('click', () => showView(el.dataset.view)));
document.querySelectorAll('[data-go]').forEach(el => el.addEventListener('click', () => showView(el.dataset.go)));
$('openSidebar').addEventListener('click', () => $('sidebar').classList.add('open'));
$('closeSidebar').addEventListener('click', () => $('sidebar').classList.remove('open'));
$('quickAsk').addEventListener('click', () => showView('chat'));
$('quickSettings').addEventListener('click', () => showView('settings'));

function bytes(n) { if (n < 1024) return `${n} B`; if (n < 1048576) return `${(n / 1024).toFixed(1)} KB`; return `${(n / 1048576).toFixed(1)} MB`; }
function dateLabel(v) { try { return new Date(v).toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' }); } catch { return ''; } }
async function refreshDashboard() {
  try {
    const stats = await api('/api/dashboard');
    $('metricDocs').textContent = stats.documents; $('metricChunks').textContent = stats.chunks;
    $('metricAnswers').textContent = stats.ai_answers; $('metricStorage').textContent = bytes(stats.storage_bytes);
    $('sidebarReady').textContent = stats.ready_documents; $('sidebarStorage').textContent = bytes(stats.storage_bytes);
    $('storageBar').style.width = stats.storage_bytes ? `${Math.min(100, stats.storage_bytes / (100 * 1024 * 1024) * 100)}%` : '0%';
    $('statDocuments').textContent = stats.documents; $('statChunks').textContent = stats.chunks;
    $('statReady').textContent = stats.ready_documents; $('statFailed').textContent = stats.failed_documents;
    renderRecentDocuments(stats.recent_documents || []);
  } catch (err) { showToast(err.message); }
}
function renderRecentDocuments(items) {
  if (!items.length) { $('recentDocuments').innerHTML = '<div class="empty-state">Your recently added documents will appear here.</div>'; return; }
  $('recentDocuments').innerHTML = items.map(d => `<div class="recent-row"><span class="file-icon ${escapeHtml(d.file_type)}">${escapeHtml(d.file_type.toUpperCase())}</span><span class="recent-file"><b>${escapeHtml(d.filename)}</b><small>${bytes(d.size_bytes)} · Added ${dateLabel(d.created_at)}</small></span><span class="status-tag">${escapeHtml(d.status)}</span></div>`).join('');
}
async function refreshDocuments() {
  try {
    const params = new URLSearchParams();
    if ($('docSearch').value.trim()) params.set('q', $('docSearch').value.trim());
    if ($('folderFilter').value) params.set('folder', $('folderFilter').value);
    if ($('statusFilter').value) params.set('status', $('statusFilter').value);
    const selectedFolder = $('folderFilter').value;
    const [filteredDocs, folders, allDocs, stats] = await Promise.all([
      api(`/api/documents?${params}`), api('/api/documents/folders'), api('/api/documents'), api('/api/dashboard')
    ]);
    documents = allDocs; visibleDocuments = filteredDocs; $('navDocCount').textContent = allDocs.length;
    $('folderFilter').innerHTML = '<option value="">All folders</option>' + folders.map(f => `<option value="${escapeHtml(f)}">${escapeHtml(f)}</option>`).join('');
    if (selectedFolder && folders.includes(selectedFolder)) $('folderFilter').value = selectedFolder;
    renderDocumentList(); updateComposer();
    $('sidebarReady').textContent = stats.ready_documents; $('sidebarStorage').textContent = bytes(stats.storage_bytes);
    await refreshDashboard();
  } catch (err) { showToast(err.message); }
}
function renderDocumentList() {
  const list = visibleDocuments;
  if (!list.length) { $('documentList').innerHTML = '<div class="empty-state">No documents match these filters. Upload a file or change your search.</div>'; return; }
  $('documentList').innerHTML = list.map(d => `<div class="doc-row"><span class="doc-type ${escapeHtml(d.file_type)}">${escapeHtml(d.file_type)}</span><span class="doc-info"><strong title="${escapeHtml(d.filename)}">${escapeHtml(d.filename)}</strong><small>${bytes(d.size_bytes)} · ${d.chunk_count} passages · ${escapeHtml(d.folder_name || 'General')} · Added ${dateLabel(d.created_at)}</small></span><span class="doc-status ${d.status === 'ready' ? '' : escapeHtml(d.status)}">${d.status === 'ready' ? '✓ Indexed' : escapeHtml(d.status)}</span><span class="doc-actions">${d.status === 'failed' ? `<button data-retry="${d.id}" title="Retry indexing">↻ <span>Retry</span></button>` : ''}<button data-download="${d.id}" title="Download original">↓ <span>Download</span></button><button data-move="${d.id}" title="Move to folder">▱ <span>Move</span></button><button data-delete="${d.id}" title="Delete document">⌫</button></span></div>`).join('');
  document.querySelectorAll('[data-delete]').forEach(btn => btn.addEventListener('click', () => deleteDocument(btn.dataset.delete)));
  document.querySelectorAll('[data-retry]').forEach(btn => btn.addEventListener('click', () => retryDocument(btn.dataset.retry)));
  document.querySelectorAll('[data-download]').forEach(btn => btn.addEventListener('click', () => downloadDocument(btn.dataset.download)));
  document.querySelectorAll('[data-move]').forEach(btn => btn.addEventListener('click', () => moveDocument(btn.dataset.move)));
}
$('docSearch').addEventListener('input', debounce(refreshDocuments, 250));
$('folderFilter').addEventListener('change', refreshDocuments); $('statusFilter').addEventListener('change', refreshDocuments);
function debounce(fn, delay) { let timer; return (...args) => { clearTimeout(timer); timer = setTimeout(() => fn(...args), delay); }; }
async function deleteDocument(id) {
  const d = documents.find(x => x.id == id);
  if (!confirm(`Delete “${d?.filename || 'this document'}” and its indexed passages?`)) return;
  try { await api(`/api/documents/${id}`, { method: 'DELETE' }); showToast('Document deleted.'); await refreshDocuments(); } catch (err) { showToast(err.message); }
}
async function retryDocument(id) {
  try { await api(`/api/documents/${id}/retry`, { method: 'POST' }); showToast('Document re-indexed successfully.'); await refreshDocuments(); }
  catch (err) { showToast(err.message); }
}
async function moveDocument(id) {
  const d = documents.find(x => x.id == id); const folder = prompt('Move document to folder:', d?.folder_name || 'General');
  if (folder === null) return;
  try { await api(`/api/documents/${id}`, { method: 'PATCH', body: JSON.stringify({ folder_name: folder }) }); showToast('Document moved.'); await refreshDocuments(); }
  catch (err) { showToast(err.message); }
}
async function downloadDocument(id) {
  try {
    const headers = token ? { Authorization: `Bearer ${token}` } : {};
    let response = await fetch(`/api/documents/${id}/download`, { headers, credentials: 'same-origin' });
    if (response.status === 401 && await refreshAccessToken()) response = await fetch(`/api/documents/${id}/download`, { headers: { Authorization: `Bearer ${token}` }, credentials: 'same-origin' });
    if (!response.ok) { let data = {}; try { data = await response.json(); } catch {} throw new Error(data.detail || 'Download failed.'); }
    const blob = await response.blob(); const url = URL.createObjectURL(blob); const a = document.createElement('a');
    a.href = url; a.download = documents.find(d => d.id == id)?.filename || 'document'; a.click(); URL.revokeObjectURL(url);
  } catch (err) { showToast(err.message); }
}
function updateComposer() {
  const ready = documents.some(d => d.status === 'ready');
  $('questionInput').disabled = !ready; $('sendBtn').disabled = !ready;
  $('questionInput').placeholder = ready ? 'Ask a question about your documents…' : 'Upload a document to start asking questions…';
  $('composerNotice').textContent = ready ? 'Answers are generated from your uploaded documents and include source references.' : 'Your private knowledge base is empty. Upload a document to get started.';
}

// Uploads and file organization
function openUpload() { $('uploadOverlay').classList.remove('hidden'); $('uploadProgress').classList.add('hidden'); $('uploadProgress').innerHTML = ''; $('doneUpload').disabled = true; }
function closeUpload() { $('uploadOverlay').classList.add('hidden'); }
['topUploadBtn', 'overviewUploadBtn', 'quickUpload', 'welcomeUploadBtn', 'libraryUploadBtn'].forEach(id => $(id).addEventListener('click', openUpload));
$('closeUpload').addEventListener('click', closeUpload); $('doneUpload').addEventListener('click', closeUpload); $('browseFiles').addEventListener('click', () => $('fileInput').click());
$('dropZone').addEventListener('click', e => { if (e.target.id !== 'browseFiles') $('fileInput').click(); });
$('fileInput').addEventListener('change', async e => { const files = [...e.target.files]; e.target.value = ''; if (files.length) await uploadFiles(files); });
const drop = $('dropZone');
drop.addEventListener('dragover', e => { e.preventDefault(); drop.classList.add('dragover'); });
drop.addEventListener('dragleave', () => drop.classList.remove('dragover'));
drop.addEventListener('drop', async e => { e.preventDefault(); drop.classList.remove('dragover'); const files = [...e.dataTransfer.files]; if (files.length) await uploadFiles(files); });
async function uploadFiles(files) {
  $('uploadProgress').classList.remove('hidden'); $('doneUpload').disabled = true; let successes = 0;
  for (const file of files) {
    const row = document.createElement('div'); row.className = 'upload-file'; row.textContent = `Processing ${file.name}…`; $('uploadProgress').appendChild(row);
    try {
      const form = new FormData(); form.append('file', file); form.append('folder_name', $('uploadFolder').value.trim() || 'General');
      const result = await api('/api/documents/upload', { method: 'POST', body: form });
      row.classList.add('success'); row.textContent = `✓ ${file.name} — ${result.chunk_count} passages indexed`; successes++;
    } catch (err) { row.classList.add('error'); row.textContent = `✕ ${file.name} — ${err.message}`; }
  }
  $('doneUpload').disabled = false; await refreshDocuments();
  if (successes) { showToast(`${successes} document${successes === 1 ? '' : 's'} added to your knowledge base.`); $('welcomeState').classList.add('hidden'); }
}

// Conversation history
async function refreshConversations() {
  try { conversations = await api('/api/conversations'); renderConversationLists(); }
  catch (err) { if (token) showToast(err.message); }
}
function renderConversationLists() {
  const markup = conversations.length ? conversations.map(c => `<div class="history-item ${currentConversationId === c.id ? 'active' : ''}" data-conversation="${c.id}"><span>◷</span><button type="button" data-open-conversation="${c.id}" title="${escapeHtml(c.title)}">${escapeHtml(c.title)}</button><button type="button" class="history-delete" data-rename-conversation="${c.id}" title="Rename conversation">✎</button><button type="button" class="history-delete" data-delete-conversation="${c.id}" title="Delete conversation">×</button></div>`).join('') : '<div class="side-empty">Your saved chats will appear here.</div>';
  $('conversationList').innerHTML = markup; $('chatConversationList').innerHTML = markup;
  document.querySelectorAll('[data-open-conversation]').forEach(btn => btn.addEventListener('click', () => loadConversation(Number(btn.dataset.openConversation))));
  document.querySelectorAll('[data-delete-conversation]').forEach(btn => btn.addEventListener('click', () => removeConversation(Number(btn.dataset.deleteConversation))));
  document.querySelectorAll('[data-rename-conversation]').forEach(btn => btn.addEventListener('click', () => renameConversation(Number(btn.dataset.renameConversation))));
}
async function loadConversation(id) {
  try {
    const item = await api(`/api/conversations/${id}`); currentConversationId = item.id;
    $('chatTitle').textContent = item.title; $('messages').innerHTML = ''; $('welcomeState').classList.add('hidden');
    for (const message of item.messages) {
      if (message.role === 'user') appendUserMessage(message.content);
      else appendAssistantMessage({ answer: message.content, sources: message.sources || [], grounded: message.grounded });
    }
    renderConversationLists(); showView('chat'); scrollChat();
  } catch (err) { showToast(err.message); }
}
async function renameConversation(id) {
  const item = conversations.find(c => c.id === id);
  const title = prompt('Rename conversation:', item?.title || '');
  if (title === null || !title.trim()) return;
  try {
    await api(`/api/conversations/${id}`, { method: 'PATCH', body: JSON.stringify({ title: title.trim() }) });
    if (currentConversationId === id) $('chatTitle').textContent = title.trim();
    await refreshConversations(); showToast('Conversation renamed.');
  } catch (err) { showToast(err.message); }
}
async function removeConversation(id) {
  if (!confirm('Delete this conversation and its messages?')) return;
  try { await api(`/api/conversations/${id}`, { method: 'DELETE' }); if (currentConversationId === id) newChat(); await refreshConversations(); showToast('Conversation deleted.'); }
  catch (err) { showToast(err.message); }
}
function newChat() {
  currentConversationId = null; $('messages').innerHTML = ''; $('welcomeState').classList.remove('hidden'); $('chatTitle').textContent = 'New conversation';
  renderConversationLists(); showView('chat');
}
$('newChatBtn').addEventListener('click', newChat); $('newChatPanel').addEventListener('click', newChat); $('chatNewBtn').addEventListener('click', newChat); $('refreshHistory').addEventListener('click', refreshConversations);

function appendUserMessage(text) {
  const node = document.createElement('div'); node.className = 'message user';
  node.innerHTML = `<div class="message-avatar">${escapeHtml((currentUser?.full_name || 'U')[0].toUpperCase())}</div><div class="message-body"><div class="message-name">You</div><div class="message-content">${escapeHtml(text)}</div></div>`;
  $('messages').appendChild(node); scrollChat();
}
function appendTyping() {
  const node = document.createElement('div'); node.className = 'message assistant'; node.id = 'typingMessage';
  node.innerHTML = '<div class="message-avatar">✳</div><div class="message-body"><div class="message-name">DocMind</div><div class="typing"><i></i><i></i><i></i></div></div>';
  $('messages').appendChild(node); scrollChat();
}
function appendAssistantMessage(result) {
  $('typingMessage')?.remove(); const node = document.createElement('div'); node.className = 'message assistant';
  const sources = result.sources || [];
  node.innerHTML = `<div class="message-avatar">✳</div><div class="message-body"><div class="message-name">DocMind</div><div class="message-content">${escapeHtml(result.answer)}</div>${sources.length ? `<div class="source-list"><div class="source-title">⌁ &nbsp;SOURCES USED (${sources.length})</div>${sources.map((s, i) => `<div class="source-card"><div class="source-meta">${i + 1}. ${escapeHtml(s.filename)} <span>· ${s.page_number ? `Page ${s.page_number}` : 'Document'} · Relevance ${(s.score * 100).toFixed(0)}%</span></div><div class="source-excerpt">${escapeHtml(s.excerpt)}</div></div>`).join('')}</div>` : ''}<div class="grounded-tag">✓ &nbsp;${result.grounded ? 'Grounded in your documents' : 'No direct answer found in sources'}</div></div>`;
  $('messages').appendChild(node); scrollChat();
}
function appendError(err) {
  $('typingMessage')?.remove(); const node = document.createElement('div'); node.className = 'message assistant';
  node.innerHTML = `<div class="message-avatar">✳</div><div class="message-body"><div class="message-name">DocMind</div><div class="message-content">${escapeHtml(err)}</div></div>`; $('messages').appendChild(node); scrollChat();
}
function scrollChat() { $('chatScroll').scrollTop = $('chatScroll').scrollHeight; }
async function sendQuestion(text) {
  const q = text.trim(); if (!q) return;
  if (!documents.some(d => d.status === 'ready')) { showToast('Upload a document before asking a question.'); return; }
  $('welcomeState').classList.add('hidden'); appendUserMessage(q); $('questionInput').value = ''; resizeTextarea(); appendTyping(); $('sendBtn').disabled = true;
  try {
    const result = await api('/api/chat', { method: 'POST', body: JSON.stringify({ question: q, conversation_id: currentConversationId }) });
    currentConversationId = result.conversation_id; appendAssistantMessage(result); $('chatTitle').textContent = conversations.find(c => c.id === currentConversationId)?.title || q.slice(0, 72);
    await refreshConversations(); await refreshDashboard();
  } catch (err) { appendError(err.message); }
  finally { $('sendBtn').disabled = false; $('questionInput').focus(); }
}
$('chatForm').addEventListener('submit', e => { e.preventDefault(); sendQuestion($('questionInput').value); });
$('questionInput').addEventListener('input', resizeTextarea);
function resizeTextarea() { const el = $('questionInput'); el.style.height = 'auto'; el.style.height = Math.min(el.scrollHeight, 140) + 'px'; }
$('questionInput').addEventListener('keydown', e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); $('chatForm').requestSubmit(); } });
document.querySelectorAll('[data-prompt]').forEach(btn => btn.addEventListener('click', () => sendQuestion(btn.dataset.prompt)));

// Settings
function showSettingsTab(tab) {
  document.querySelectorAll('[data-settings]').forEach(btn => btn.classList.toggle('active', btn.dataset.settings === tab));
  ['profile', 'security', 'sessions'].forEach(name => $(`settings${name[0].toUpperCase()}${name.slice(1)}`).classList.toggle('hidden', name !== tab));
}
document.querySelectorAll('[data-settings]').forEach(btn => btn.addEventListener('click', () => showSettingsTab(btn.dataset.settings)));
$('profileForm').addEventListener('submit', async e => {
  e.preventDefault(); $('profileError').classList.add('hidden');
  try { currentUser = await api('/api/auth/profile', { method: 'PATCH', body: JSON.stringify({ full_name: $('profileName').value.trim() }) }); updateUserUI(); showToast('Profile updated.'); }
  catch (err) { $('profileError').textContent = err.message; $('profileError').classList.remove('hidden'); }
});
$('passwordForm').addEventListener('submit', async e => {
  e.preventDefault(); $('passwordError').classList.add('hidden');
  try {
    const hasPassword = !!currentUser?.has_password;
    const path = hasPassword ? '/api/auth/change-password' : '/api/auth/set-password';
    const body = hasPassword ? { current_password: $('currentPassword').value, new_password: $('newPasswordSettings').value } : { new_password: $('newPasswordSettings').value };
    const result = await api(path, { method: 'POST', body: JSON.stringify(body) });
    $('passwordForm').reset(); currentUser = await api('/api/auth/me'); updateUserUI(); showToast(result.message);
  } catch (err) { $('passwordError').textContent = err.message; $('passwordError').classList.remove('hidden'); }
});
async function loadSessions() {
  try {
    const sessions = await api('/api/auth/sessions');
    $('sessionList').innerHTML = sessions.length ? sessions.map(s => `<div class="session-row"><span class="metric-icon blue">▣</span><span class="session-device"><b>${escapeHtml(s.user_agent || 'Browser session')}</b><small>${escapeHtml(s.ip_address || 'IP unavailable')} · Signed in ${dateLabel(s.created_at)}</small></span>${s.current ? '<span class="session-current">This device</span>' : `<button data-revoke-session="${s.id}">Revoke</button>`}</div>`).join('') : '<div class="empty-state">No active sessions found.</div>';
    document.querySelectorAll('[data-revoke-session]').forEach(btn => btn.addEventListener('click', async () => {
      try { await api(`/api/auth/sessions/${btn.dataset.revokeSession}`, { method: 'DELETE' }); showToast('Session revoked.'); await loadSessions(); }
      catch (err) { showToast(err.message); }
    }));
  } catch (err) { $('sessionList').innerHTML = `<div class="empty-state">${escapeHtml(err.message)}</div>`; }
}

// OAuth callback returns the short-lived access token in the URL fragment. The
// fragment is not sent to the server; remove it from browser history immediately.
async function handleOAuthCallback() {
  const hash = new URLSearchParams(window.location.hash.replace(/^#/, ''));
  const access = hash.get('access_token');
  if (access) { history.replaceState(null, '', window.location.pathname + window.location.search); setToken(access); await enterApp(); return true; }
  const params = new URLSearchParams(window.location.search);
  if (params.has('auth_error')) {
    history.replaceState(null, '', window.location.pathname);
    showToast('Google sign-in could not be completed. Check OAuth configuration and redirect URI.');
  }
  return false;
}

document.addEventListener('keydown', e => {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); if (!$('appShell').classList.contains('hidden')) { showView('chat'); $('questionInput').focus(); } }
  if (e.key === 'Escape') { $('uploadOverlay').classList.add('hidden'); $('sidebar').classList.remove('open'); }
});

(async function bootstrap() {
  await loadPublicConfig();
  if (await handleOAuthCallback()) return;
  if (!token && await refreshAccessToken()) { await enterApp(); return; }
  if (token) await enterApp(); else setAuthMode(false);
})();
