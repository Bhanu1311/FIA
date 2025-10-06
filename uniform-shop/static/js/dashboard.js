document.addEventListener('DOMContentLoaded', () => {
  loadMetrics();
});

async function loadMetrics(){
  try{
    const r = await fetch('/api/metrics');
    const j = await r.json();
    if(!j.ok) throw new Error(j.error||'Failed');
    const m = j;
    setText('kpi-skus', m.total_skus_active);
    setText('kpi-low', m.low_stock_count);
    setText('kpi-value', money(m.inventory_value_cost));
    setText('kpi-units', m.total_units);
    setText('kpi-inprog', m.tailoring_in_progress);
    setText('kpi-today', m.tailoring_due_today);
    setText('kpi-overdue', m.tailoring_overdue);
    setText('kpi-delivered', m.tailoring_delivered_today);
    const low = m.low_stock||[];
    const lowList = document.getElementById('low-stock-list');
    // restyle low stock badge
    lowList.innerHTML = low.map(it => `<li class='item'><span>${it.sku} — ${it.item_name}</span><span class='badge-low'>${it.on_hand}/${it.min_level}</span></li>`).join('');
    lowList.innerHTML = low.map(it => `<li class="item"><span>${it.sku} — ${it.item_name}</span><span>${it.on_hand}/${it.min_level}</span></li>`).join('');
    document.getElementById('low-empty').style.display = low.length? 'none':'block';
    const orders = m.recent_orders||[];
    const oList = document.getElementById('recent-orders');
    oList.innerHTML = orders.map(o => `<li class="item"><span>${o.order_no}</span><span>${o.customer}</span><span>${money(o.subtotal)}</span></li>`).join('');
    document.getElementById('orders-empty').style.display = orders.length? 'none':'block';
  }catch(err){ showToast(err.message,'error'); }
}

function setText(id, v){ const el=document.getElementById(id); if(el) el.textContent=v; }
