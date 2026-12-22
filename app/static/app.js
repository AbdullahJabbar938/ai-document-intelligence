const $ = (id) => document.getElementById(id);
let token = localStorage.getItem('docmind_token') || '';
let currentUser = null;
let isRegister = false;
let documents = [];
let toastTimer;

function escapeHtml(value='') { return String(value).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])); }
function showToast(message) { const el=$('toast'); el.textContent=message; el.classList.add('show'); clearTimeout(toastTimer); toastTimer=setTimeout(()=>el.classList.remove('show'),3500); }
function authHeaders() { return {'Authorization':`Bearer ${token}`}; }
async function api(path, options={}) {
  const headers = {...(options.headers||{})};
  if (token) headers.Authorization = `Bearer ${token}`;
  if (options.body && !(options.body instanceof FormData)) headers['Content-Type']='application/json';
  const response = await fetch(path,{...options,headers});
  let data={}; try { data=await response.json(); } catch {}
  if (!response.ok) { if(response.status===401 && token){logout(false); throw new Error('Your session expired. Please sign in again.');} throw new Error(data.detail || `Request failed (${response.status})`); }
  return data;
}
function setAuthMode(register) {
  isRegister=register;
  $('authTitle').textContent=register?'Create your account':'Welcome back';
  $('authSubtitle').textContent=register?'Start building your private AI knowledge base.':'Sign in to continue to your workspace.';
  $('nameField').classList.toggle('hidden',!register);
  $('fullName').required=register;
  $('passwordHint').textContent=register?'Minimum 8 characters':'At least 8 characters';
  $('password').autocomplete=register?'new-password':'current-password';
  $('authSubmit').innerHTML=register?'Create account <span>→</span>':'Sign in <span>→</span>';
  $('switchText').textContent=register?'Already have an account?':'New to DocMind?';
  $('switchAuth').textContent=register?'Sign in':'Create an account';
  $('authError').classList.add('hidden');
}
$('switchAuth').addEventListener('click',()=>setAuthMode(!isRegister));
$('authForm').addEventListener('submit',async e=>{
  e.preventDefault(); $('authError').classList.add('hidden'); $('authSubmit').disabled=true; $('authSubmit').textContent='Please wait…';
  try {
    const body=isRegister?{full_name:$('fullName').value.trim(),email:$('email').value.trim(),password:$('password').value}:{email:$('email').value.trim(),password:$('password').value};
    const result=await fetch(isRegister?'/api/auth/register':'/api/auth/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
    const data=await result.json(); if(!result.ok) throw new Error(data.detail||'Unable to authenticate.');
    token=data.access_token; localStorage.setItem('docmind_token',token); currentUser=data.user; await enterApp();
  } catch(err){$('authError').textContent=err.message;$('authError').classList.remove('hidden');}
  finally{$('authSubmit').disabled=false;$('authSubmit').innerHTML=isRegister?'Create account <span>→</span>':'Sign in <span>→</span>';}
});
async function enterApp(){
  try{currentUser=await api('/api/auth/me');$('authScreen').classList.add('hidden');$('appShell').classList.remove('hidden');$('userName').textContent=currentUser.full_name||currentUser.email.split('@')[0];$('userEmail').textContent=currentUser.email;$('userAvatar').textContent=(currentUser.full_name||currentUser.email)[0].toUpperCase();await refreshDocuments();}
  catch(err){if(token){showToast(err.message);} }
}
function logout(show=true){token='';currentUser=null;localStorage.removeItem('docmind_token');$('appShell').classList.add('hidden');$('authScreen').classList.remove('hidden');$('password').value='';setAuthMode(false);if(show)showToast('You have signed out.');}
$('logoutBtn').addEventListener('click',()=>logout());
function showView(name){const chat=name==='chat';$('chatView').classList.toggle('hidden',!chat);$('libraryView').classList.toggle('hidden',chat);$('breadcrumbPage').textContent=chat?'Ask your documents':'Document library';document.querySelectorAll('.nav-item').forEach(el=>el.classList.toggle('active',el.dataset.nav===name));if(!chat)refreshDocuments();$('sidebar').classList.remove('open');}
document.querySelectorAll('.nav-item').forEach(el=>el.addEventListener('click',()=>showView(el.dataset.nav)));
$('openSidebar').addEventListener('click',()=>$('sidebar').classList.add('open'));
$('closeSidebar').addEventListener('click',()=>$('sidebar').classList.remove('open'));
function bytes(n){if(n<1024)return `${n} B`;if(n<1048576)return `${(n/1024).toFixed(1)} KB`;return `${(n/1048576).toFixed(1)} MB`;}
function dateLabel(v){try{return new Date(v).toLocaleDateString(undefined,{month:'short',day:'numeric',year:'numeric'});}catch{return '';}}
async function refreshDocuments(){
  try{
    const [docs,stats]=await Promise.all([api('/api/documents'),api('/api/dashboard')]);documents=docs;
    $('navDocCount').textContent=docs.length;$('sourceCountLabel').textContent=docs.length;
    $('sidebarDocs').innerHTML=docs.length?docs.slice(0,8).map(d=>`<div class="side-doc" title="${escapeHtml(d.filename)}"><span class="file-glyph">${d.file_type==='pdf'?'▧':d.file_type==='docx'?'▤':'≡'}</span><span>${escapeHtml(d.filename)}</span></div>`).join(''):'<div class="empty-side">Your uploaded files<br>will appear here.</div>';
    $('statDocuments').textContent=stats.documents;$('statChunks').textContent=stats.chunks;$('statReady').textContent=stats.ready_documents;
    renderDocumentList();updateComposer();
  }catch(err){showToast(err.message);}
}
function renderDocumentList(){
  const q=($('docSearch').value||'').toLowerCase();const list=documents.filter(d=>d.filename.toLowerCase().includes(q));
  if(!list.length){$('documentList').innerHTML=documents.length?'<div class="empty-library">No documents match your search.</div>':'<div class="empty-library"><strong>Your library is waiting for its first document.</strong>Upload a PDF, DOCX or TXT file to create your searchable knowledge base.</div>';return;}
  $('documentList').innerHTML=list.map(d=>`<div class="doc-row"><div class="doc-type ${d.file_type}">${escapeHtml(d.file_type)}</div><div class="doc-info"><strong title="${escapeHtml(d.filename)}">${escapeHtml(d.filename)}</strong><small>${bytes(d.size_bytes)} · ${d.chunk_count} passages · Added ${dateLabel(d.created_at)}</small></div><span class="doc-status ${d.status==='ready'?'':'failed'}">${d.status==='ready'?'✓ Indexed':escapeHtml(d.status)}</span><button class="delete-doc" data-delete="${d.id}" title="Delete document" aria-label="Delete ${escapeHtml(d.filename)}">⌫</button></div>`).join('');
  document.querySelectorAll('[data-delete]').forEach(btn=>btn.addEventListener('click',()=>deleteDocument(btn.dataset.delete)));
}
$('docSearch').addEventListener('input',renderDocumentList);
async function deleteDocument(id){const d=documents.find(x=>x.id==id);if(!confirm(`Delete “${d?.filename||'this document'}” and its indexed passages?`))return;try{await api(`/api/documents/${id}`,{method:'DELETE'});showToast('Document deleted.');await refreshDocuments();}catch(err){showToast(err.message);}}
function updateComposer(){const ready=documents.some(d=>d.status==='ready');$('questionInput').disabled=!ready;$('sendBtn').disabled=!ready;$('questionInput').placeholder=ready?'Ask a question about your documents...':'Upload a document to start asking questions...';$('composerNotice').textContent=ready?'Answers are generated from your uploaded documents and include source references.':'Your private knowledge base is empty. Upload a document to get started.';}
function openUpload(){$('uploadOverlay').classList.remove('hidden');$('uploadProgress').classList.add('hidden');$('uploadProgress').innerHTML='';$('doneUpload').disabled=true;}
function closeUpload(){$('uploadOverlay').classList.add('hidden');}
['topUploadBtn','welcomeUploadBtn','libraryUploadBtn','uploadSideBtn'].forEach(id=>$(id).addEventListener('click',openUpload));
$('closeUpload').addEventListener('click',closeUpload);$('doneUpload').addEventListener('click',closeUpload);$('browseFiles').addEventListener('click',()=>$('fileInput').click());
$('dropZone').addEventListener('click',e=>{if(e.target.id!=='browseFiles')$('fileInput').click();});
$('fileInput').addEventListener('change',async e=>{const files=[...e.target.files];e.target.value='';if(files.length)await uploadFiles(files);});
const drop=$('dropZone');drop.addEventListener('dragover',e=>{e.preventDefault();drop.classList.add('dragover');});drop.addEventListener('dragleave',()=>drop.classList.remove('dragover'));drop.addEventListener('drop',async e=>{e.preventDefault();drop.classList.remove('dragover');const files=[...e.dataTransfer.files];if(files.length)await uploadFiles(files);});
async function uploadFiles(files){
  $('uploadProgress').classList.remove('hidden');$('doneUpload').disabled=true;let successes=0;
  for(const file of files){const row=document.createElement('div');row.className='upload-file';row.textContent=`Processing ${file.name}…`; $('uploadProgress').appendChild(row);
    try{const form=new FormData();form.append('file',file);const result=await api('/api/documents/upload',{method:'POST',body:form});row.classList.add('success');row.textContent=`✓ ${file.name} — ${result.chunk_count} passages indexed`;successes++;}
    catch(err){row.classList.add('error');row.textContent=`✕ ${file.name} — ${err.message}`;}
  }
  $('doneUpload').disabled=false;await refreshDocuments();if(successes){showToast(`${successes} document${successes===1?'':'s'} added to your knowledge base.`);$('welcomeState').classList.add('hidden');}
}
function appendUserMessage(text){const node=document.createElement('div');node.className='message user';node.innerHTML=`<div class="message-avatar">${escapeHtml((currentUser?.full_name||'U')[0].toUpperCase())}</div><div class="message-body"><div class="message-name">You</div><div class="message-content">${escapeHtml(text)}</div></div>`;$('messages').appendChild(node);scrollChat();}
function appendTyping(){const node=document.createElement('div');node.className='message assistant';node.id='typingMessage';node.innerHTML='<div class="message-avatar">✳</div><div class="message-body"><div class="message-name">DocMind</div><div class="typing"><i></i><i></i><i></i></div></div>';$('messages').appendChild(node);scrollChat();}
function appendAssistantMessage(result){$('typingMessage')?.remove();const node=document.createElement('div');node.className='message assistant';const sources=result.sources||[];node.innerHTML=`<div class="message-avatar">✳</div><div class="message-body"><div class="message-name">DocMind</div><div class="message-content">${escapeHtml(result.answer)}</div>${sources.length?`<div class="source-list"><div class="source-title">⌁ &nbsp;SOURCES USED (${sources.length})</div>${sources.map((s,i)=>`<div class="source-card"><div class="source-meta">${i+1}. ${escapeHtml(s.filename)} <span>· ${s.page_number?'Page '+s.page_number:'Document'} · Relevance ${(s.score*100).toFixed(0)}%</span></div><div class="source-excerpt">${escapeHtml(s.excerpt)}</div></div>`).join('')}</div>`:''}<div class="grounded-tag">✓ &nbsp;${result.grounded?'Grounded in your documents':'No direct answer found in sources'}</div></div>`;$('messages').appendChild(node);scrollChat();}
function appendError(err){$('typingMessage')?.remove();const node=document.createElement('div');node.className='message assistant';node.innerHTML=`<div class="message-avatar">✳</div><div class="message-body"><div class="message-name">DocMind</div><div class="message-content">${escapeHtml(err)}</div></div>`;$('messages').appendChild(node);scrollChat();}
function scrollChat(){$('chatScroll').scrollTop=$('chatScroll').scrollHeight;}
async function sendQuestion(text){const q=text.trim();if(!q)return;if(!documents.some(d=>d.status==='ready')){showToast('Upload a document before asking a question.');return;}$('welcomeState').classList.add('hidden');appendUserMessage(q);$('questionInput').value='';resizeTextarea();appendTyping();$('sendBtn').disabled=true;try{const result=await api('/api/chat',{method:'POST',body:JSON.stringify({question:q})});appendAssistantMessage(result);}catch(err){appendError(err.message);}finally{$('sendBtn').disabled=false;$('questionInput').focus();}}
$('chatForm').addEventListener('submit',e=>{e.preventDefault();sendQuestion($('questionInput').value);});
$('questionInput').addEventListener('input',resizeTextarea);function resizeTextarea(){const el=$('questionInput');el.style.height='auto';el.style.height=Math.min(el.scrollHeight,140)+'px';}
$('questionInput').addEventListener('keydown',e=>{if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();$('chatForm').requestSubmit();}});
document.querySelectorAll('[data-prompt]').forEach(btn=>btn.addEventListener('click',()=>sendQuestion(btn.dataset.prompt)));
$('newChatBtn').addEventListener('click',()=>{$('messages').innerHTML='';$('welcomeState').classList.remove('hidden');showView('chat');});
document.addEventListener('keydown',e=>{if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='k'){e.preventDefault();$('questionInput').focus();}});
if(token){enterApp();}else{setAuthMode(false);}
