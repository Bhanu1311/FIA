document.addEventListener('DOMContentLoaded', () => {
  // tabs
  const tabBtns = document.querySelectorAll('.tab-btn');
  const params = new URLSearchParams(location.search);
  const qTab = params.get('tab');
  const last = qTab || localStorage.getItem('orders_tab') || 'sales';
  switchTab(last);
  tabBtns.forEach(b=> b.addEventListener('click', ()=> switchTab(b.dataset.tab)));
  // search filters
  const ss = document.getElementById('sales-search');
  const ps = document.getElementById('po-search');
  ss.addEventListener('input', debounce(loadSales, 300));
  ps.addEventListener('input', debounce(loadPO, 300));
  document.getElementById('sales-status').addEventListener('change', loadSales);
  const poStatusSel = document.getElementById('po-status');
  poStatusSel.addEventListener('change', loadPO);
  const qPOStatus = params.get('po_status');
  if(qPOStatus){ poStatusSel.value = qPOStatus; }
  loadSales(); loadPO();
  document.getElementById('view-close').addEventListener('click', ()=> document.getElementById('modal-view').classList.remove('show'));
});

function switchTab(name){
  document.querySelectorAll('.tab-btn').forEach(b=> b.classList.toggle('active', b.dataset.tab===name));
  document.querySelectorAll('.tab').forEach(t=> t.classList.toggle('active', t.id===`tab-${name}`));
  localStorage.setItem('orders_tab', name);
}

async function loadSales(){
  const q = document.getElementById('sales-search').value.trim();
  const status = document.getElementById('sales-status').value;
  const r = await fetch(`/api/orders/sales?q=${encodeURIComponent(q)}&status=${encodeURIComponent(status)}`);
  const j = await r.json(); if(!j.ok){ showToast(j.error,'error'); return; }
  const tb = document.querySelector('#tbl-sales tbody');
  tb.innerHTML = j.orders.map(o=> `<tr>
    <td>${o.order_no}</td><td>${o.customer}</td><td>${o.created_at}</td><td>${o.status}</td><td>${money(o.subtotal)}</td>
    <td><button class='btn' onclick='viewOrder("${o.order_no}", ${o.id})'>View</button></td>
  </tr>`).join('');
  document.getElementById('sales-empty').style.display = j.orders.length? 'none':'block';
}

async function loadPO(){
  const q = document.getElementById('po-search').value.trim();
  const status = document.getElementById('po-status').value;
  const r = await fetch(`/api/orders/purchase?q=${encodeURIComponent(q)}&status=${encodeURIComponent(status)}`);
  const j = await r.json(); if(!j.ok){ showToast(j.error,'error'); return; }
  const tb = document.querySelector('#tbl-po tbody');
  tb.innerHTML = j.orders.map(o=> {
    const actions = (o.status==='Draft') ? `<button class='btn primary' onclick='receivePO(${o.id})'>Receive</button>` : '';
    return `<tr>
      <td>${o.po_no}</td><td>${o.supplier||''}</td><td>${o.created_at}</td><td>${o.status}</td><td>${money(o.total)}</td>
      <td>${actions}</td>
    </tr>`;
  }).join('');
  document.getElementById('po-empty').style.display = j.orders.length? 'none':'block';
}

async function viewOrder(orderNo, id){
  // quick fetch of lines and show
  try{
    const r = await fetch(`/api/orders/sales?q=${encodeURIComponent(orderNo)}`);
    const j = await r.json(); if(!j.ok) throw new Error(j.error||'Failed');
    const detail = j.orders.find(x=>x.id===id);
    let html = `<div class='row'><b>Order:</b> ${orderNo}</div>`;
    html += `<div class='row'><b>Customer:</b> ${detail.customer}</div>`;
    html += `<div class='row'><b>Date:</b> ${detail.created_at}</div>`;
    html += `<div class='row'><b>Total:</b> ${money(detail.subtotal)}</div>`;
    document.getElementById('order-detail').innerHTML = html;
  document.getElementById('modal-view').classList.add('show');
}catch(err){ showToast(err.message,'error'); }
}

async function receivePO(id){
  try{
    const ok = confirm('Receive this purchase order and update stock?');
    if(!ok) return;
    const r = await fetch(`/api/orders/purchase/${id}/receive`, { method:'POST' });
    const j = await r.json();
    if(!j.ok){ showToast(j.error,'error'); return; }
    showToast(`Received ${j.po_no}`,'success');
    await loadPO();
  }catch(err){ showToast(err.message,'error'); }
}
