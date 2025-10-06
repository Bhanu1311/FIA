let state = { users: [], editingId: null, pwdUserId: null };

document.addEventListener('DOMContentLoaded', () => {
  const search = document.getElementById('search');
  const status = document.getElementById('status');
  const role = document.getElementById('role');
  search.addEventListener('input', debounce(()=>loadUsers(), 300));
  status.addEventListener('change', ()=>loadUsers());
  role.addEventListener('change', ()=>loadUsers());
  document.getElementById('btn-new').addEventListener('click', ()=> openModal());
  document.getElementById('btn-cancel').addEventListener('click', closeModal);
  document.getElementById('form').addEventListener('submit', saveUser);
  document.getElementById('btn-export').addEventListener('click', exportCSV);
  document.getElementById('btn-pwd-cancel').addEventListener('click', closePwdModal);
  document.getElementById('pwd-form').addEventListener('submit', savePassword);
  loadUsers();
});

async function loadUsers(){
  const q = document.getElementById('search').value.trim();
  const status = document.getElementById('status').value;
  const role = document.getElementById('role').value;
  const r = await fetch(`/api/users?q=${encodeURIComponent(q)}&status=${encodeURIComponent(status)}&role=${encodeURIComponent(role)}`, { credentials:'same-origin' });
  const j = await r.json();
  if(!j.ok){ showToast(j.error,'error'); return; }
  state.users = j.users||[];
  renderTable();
}

function renderTable(){
  const tb = document.querySelector('#tbl tbody');
  tb.innerHTML = state.users.map(u=>{
    const enabled = (u.status === 'Active');
    return `
    <tr>
      <td>${u.username||''}</td>
      <td>${u.email||''}</td>
      <td>${u.role||''}</td>
      <td>${u.status|| (enabled? 'Active':'Disabled')}</td>
      <td>${u.last_login||''}</td>
      <td>${u.created_at||''}</td>
      <td>
        <button class="btn" onclick="openModal(${u.id})">Edit</button>
        <button class="btn" onclick="openPwdModal(${u.id})">Reset Password</button>
        <button class="btn" onclick="toggleStatus(${u.id}, '${enabled? 'Disabled':'Active'}')">${enabled? 'Disable':'Enable'}</button>
        <button class="btn" onclick="deleteUser(${u.id})">Delete</button>
      </td>
    </tr>`;
  }).join('');
  document.getElementById('empty').style.display = state.users.length? 'none': 'block';
}

function openModal(id){
  state.editingId = id||null;
  const modal = document.getElementById('modal');
  const form = document.getElementById('form');
  form.reset();
  const isEdit = !!id;
  document.getElementById('modal-title').textContent = isEdit? 'Edit User' : 'New User';
  const pwRow = document.getElementById('row-password');
  const pwInput = form.password;
  // Toggle password field visibility and constraint to avoid browser validation errors
  if(isEdit){
    pwRow.style.display = 'none';
    if(pwInput){ pwInput.value=''; pwInput.removeAttribute('required'); pwInput.disabled = true; }
  }else{
    pwRow.style.display = 'block';
    if(pwInput){ pwInput.disabled = false; pwInput.setAttribute('required',''); }
  }
  if(isEdit){
    const u = state.users.find(x=>x.id===id);
    if(u){
      form.username.value = u.username||'';
      if(form.email) form.email.value = u.email||'';
      form.role.value = u.role||'Employee';
    }
  }
  modal.classList.add('show');
}

function closeModal(){ document.getElementById('modal').classList.remove('show'); }

async function saveUser(e){
  e.preventDefault();
  const btn = document.getElementById('btn-save');
  disable(btn, true);
  const form = e.target;
  try{
    const payload = { username: form.username.value.trim(), role: form.role.value };
    if(form.email) payload.email = form.email.value.trim();
    let method, url;
    if(state.editingId){
      method = 'PUT'; url = `/api/users/${state.editingId}`;
    } else {
      method = 'POST'; url = '/api/users'; payload.password = form.password.value.trim();
    }
    const r = await fetch(url, { method, headers: { 'Content-Type': 'application/json' }, credentials:'same-origin', body: JSON.stringify(payload) });
    const j = await r.json();
    if(!j.ok) throw new Error(j.error||'Save failed');
    showToast('Saved','success'); closeModal(); loadUsers();
  }catch(err){ showToast(err.message,'error'); }
  finally{ disable(btn,false); }
}

function openPwdModal(id){ state.pwdUserId = id; const m=document.getElementById('pwd-modal'); document.getElementById('pwd-form').reset(); m.classList.add('show'); }
function closePwdModal(){ document.getElementById('pwd-modal').classList.remove('show'); state.pwdUserId=null; }
async function savePassword(e){
  e.preventDefault();
  const id = state.pwdUserId; if(!id) return;
  const form = e.target;
  const p1 = form.new_password.value.trim();
  const p2 = form.confirm_password.value.trim();
  if(p1.length < 6){ showToast('Password too short (min 6)','error'); return; }
  if(p1 !== p2){ showToast('Passwords do not match','error'); return; }
  disable(document.getElementById('btn-pwd-save'), true);
  try{
    const r = await fetch(`/api/users/${id}/password`, { method:'PATCH', headers:{'Content-Type':'application/json'}, credentials:'same-origin', body: JSON.stringify({ password: p1 }) });
    const j = await r.json();
    if(!j.ok) throw new Error(j.error||'Reset failed');
    showToast('Password updated','success'); closePwdModal();
  }catch(err){ showToast(err.message,'error'); }
  finally{ disable(document.getElementById('btn-pwd-save'), false); }
}

async function toggleStatus(id, status){
  if(!confirm(`Are you sure you want to set status to ${status}?`)) return;
  try{
    const r = await fetch(`/api/users/${id}/status`, { method:'PATCH', headers:{'Content-Type':'application/json'}, credentials:'same-origin', body: JSON.stringify({ status }) });
    const j = await r.json();
    if(!j.ok) throw new Error(j.error||'Update failed');
    showToast('Updated','success'); loadUsers();
  }catch(err){ showToast(err.message,'error'); }
}

async function deleteUser(id){
  if(!confirm('Delete this user? This cannot be undone.')) return;
  try{
    const r = await fetch(`/api/users/${id}`, { method:'DELETE', credentials:'same-origin' });
    const j = await r.json();
    if(!j.ok) throw new Error(j.error||'Delete failed');
    showToast('Deleted','success'); loadUsers();
  }catch(err){ showToast(err.message,'error'); }
}

async function exportCSV(){
  const q = document.getElementById('search').value.trim();
  const status = document.getElementById('status').value;
  const role = document.getElementById('role').value;
  const url = `/api/users/export.csv?q=${encodeURIComponent(q)}&status=${encodeURIComponent(status)}&role=${encodeURIComponent(role)}`;
  try{
    const r = await fetch(url, { credentials:'same-origin' });
    if(!r.ok){ const j = await r.json().catch(()=>({error:'Export failed'})); throw new Error(j.error||'Export failed'); }
    const blob = await r.blob();
    const dl = URL.createObjectURL(blob);
    const a = document.createElement('a'); a.href=dl; a.download='users.csv'; document.body.appendChild(a); a.click(); a.remove(); URL.revokeObjectURL(dl);
  }catch(err){ showToast(err.message,'error'); }
}
