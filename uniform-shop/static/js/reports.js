document.addEventListener('DOMContentLoaded', () => {
  // default last 30 days
  const to = new Date();
  const from = new Date(); from.setDate(from.getDate()-30);
  document.getElementById('r-to').value = to.toISOString().slice(0,10);
  document.getElementById('r-from').value = from.toISOString().slice(0,10);
  document.getElementById('r-apply').addEventListener('click', loadAll);
  window.addEventListener('resize', debounce(loadAll, 200));
  loadAll();
});

async function loadAll(){
  const from = document.getElementById('r-from').value; const to = document.getElementById('r-to').value;
  await Promise.all([
    loadOverview(from,to),
    loadTopItems(from,to),
    loadTrend(from,to),
    loadSkuProfit(from,to),
    loadProfitability(from,to),
    loadInventory(),
    loadLowStock(),
    loadSeasonality(from,to)
  ]);
}

async function loadOverview(from,to){
  const r = await fetch(`/api/reports/overview?from=${from}&to=${to}`); const j=await r.json(); if(!j.ok){ showToast(j.error,'error'); return; }
  set('kpi-orders', j.orders);
  set('kpi-units', j.units);
  set('kpi-gross', money(j.gross));
  set('kpi-refunds', money(j.refunds));
  set('kpi-net', money(j.net));
}

async function loadTopItems(from,to){
  const r = await fetch(`/api/reports/top-items?from=${from}&to=${to}&limit=5`); const j=await r.json(); if(!j.ok){ showToast(j.error,'error'); return; }
  const tb = document.querySelector('#top-items tbody');
  tb.innerHTML = j.items.map(i=> `<tr><td>${i.sku} — ${i.item_name}</td><td>${i.qty}</td><td>${money(i.sales)}</td></tr>`).join('');
}

async function loadTrend(from,to){
  const r = await fetch(`/api/reports/sales-trend?from=${from}&to=${to}&granularity=daily`); const j=await r.json(); if(!j.ok){ showToast(j.error,'error'); return; }
  drawTrend(j.points||[]);
}

async function loadInventory(){
  const r = await fetch('/api/reports/inventory-breakdown'); const j=await r.json(); if(!j.ok){ showToast(j.error,'error'); return; }
  const tb = document.querySelector('#inv-cat tbody');
  tb.innerHTML = j.rows.map(r=> `<tr><td>${r.category}</td><td>${r.units}</td><td>${money(r.cost_value)}</td><td>${money(r.retail_value)}</td></tr>`).join('');
}

async function loadLowStock(){
  const r = await fetch('/api/inventory?low_stock=true&status=Active'); const j=await r.json(); if(!j.ok){ showToast(j.error,'error'); return; }
  const ul = document.getElementById('low-list');
  ul.innerHTML = (j.items||[]).map(i=> `<li class='item'><span>${i.sku} — ${i.item_name}</span><span class='badge-low'>${i.on_hand}/${i.min_level}</span></li>`).join('');
}

function set(id,v){ const el=document.getElementById(id); if(el) el.textContent=v; }

function drawTrend(points){
  const canvas = document.getElementById('trend'); const ctx=canvas.getContext('2d');
  // size canvas to container for crisp rendering
  canvas.width = canvas.clientWidth; canvas.height = parseInt(getComputedStyle(canvas).height)||220;
  ctx.clearRect(0,0,canvas.width,canvas.height);
  const pad=30; const W=canvas.width-pad*2; const H=canvas.height-pad*2;
  if(points.length===0){ ctx.fillStyle='#999'; ctx.fillText('No data', pad, pad+20); return; }
  const vals = points.map(p=> Number(p.total)); const max = Math.max(...vals, 1);
  // axes
  ctx.strokeStyle = '#ddd'; ctx.beginPath(); ctx.moveTo(pad,pad); ctx.lineTo(pad,pad+H); ctx.lineTo(pad+W,pad+H); ctx.stroke();
  // scale and draw path
  const stepX = W / Math.max(points.length-1,1);
  ctx.beginPath();
  points.forEach((p,idx)=>{
    const x = pad + idx*stepX;
    const y = pad + H - (Number(p.total)/max)*H;
    if(idx===0) ctx.moveTo(x,y); else ctx.lineTo(x,y);
  });
  ctx.strokeStyle = getComputedStyle(document.documentElement).getPropertyValue('--brand').trim() || '#14B8A6';
  ctx.lineWidth = 2; ctx.stroke();
  // fill
  ctx.lineTo(pad+W,pad+H); ctx.lineTo(pad,pad+H); ctx.closePath();
  ctx.fillStyle = 'rgba(20,184,166,0.12)'; ctx.fill();
}

async function loadSkuProfit(from,to){
  const r = await fetch(`/api/reports/sku-profit?from=${from}&to=${to}&limit=10`);
  const j = await r.json(); if(!j.ok){ showToast(j.error,'error'); return; }
  const tb = document.querySelector('#sku-profit tbody');
  tb.innerHTML = (j.rows||[]).map(r=> `
    <tr>
      <td>${r.sku}</td>
      <td>${r.item_name}</td>
      <td>${r.units}</td>
      <td>${money(r.revenue)}</td>
      <td>${money(r.cost)}</td>
      <td><b>${money(r.profit)}</b></td>
    </tr>
  `).join('');
}

async function loadProfitability(from,to){
  const r = await fetch(`/api/reports/profitability?from=${from}&to=${to}&limit=10`);
  const j = await r.json(); if(!j.ok){ showToast(j.error,'error'); return; }
  const topT = document.querySelector('#profit-top tbody');
  const lossT = document.querySelector('#loss-leaders tbody');
  const data = j.rows || j.top || [];
  const topRows = data.map(x=> rowProfit(x, true)).join('');
  const lossRows = (j.loss_leaders||[]).map(x=> rowProfit(x, false, true)).join('');
  topT.innerHTML = topRows; lossT.innerHTML = lossRows;
  drawCumulative(j.cum_points||[]);
}

function rowProfit(r, showPareto=false, lossBadge=false){
  const badges = [];
  if(showPareto && r.pareto_top){ badges.push('<span class="badge">Top 80%</span>'); }
  if(lossBadge){ badges.push('<span class="badge-low">Loss Leader</span>'); }
  return `
    <tr>
      <td>${r.sku}</td>
      <td>${r.item_name} ${badges.join(' ')}</td>
      <td>${r.units_sold}</td>
      <td>${money(r.gross)}</td>
      <td><b>${money(r.profit)}</b></td>
      <td>${fmtMoney(r.margin_pct)}%</td>
    </tr>
  `;
}

function drawCumulative(points){
  const canvas = document.getElementById('profit-cum'); const ctx=canvas.getContext('2d');
  canvas.width = canvas.clientWidth; canvas.height = parseInt(getComputedStyle(canvas).height)||220;
  ctx.clearRect(0,0,canvas.width,canvas.height);
  const pad=30; const W=canvas.width-pad*2; const H=canvas.height-pad*2;
  // axes
  ctx.strokeStyle = '#ddd'; ctx.beginPath(); ctx.moveTo(pad,pad); ctx.lineTo(pad,pad+H); ctx.lineTo(pad+W,pad+H); ctx.stroke();
  if(points.length===0){ ctx.fillStyle='#333'; ctx.fillText('No data', pad+8, pad+20); return; }
  const stepX = W / Math.max(points.length-1,1);
  ctx.beginPath();
  points.forEach((p,idx)=>{
    const x = pad + idx*stepX;
    const y = pad + H - (Number(p.share)||0)*H;
    if(idx===0) ctx.moveTo(x,y); else ctx.lineTo(x,y);
  });
  ctx.strokeStyle = '#14B8A6'; // sky blue line
  ctx.lineWidth = 2; ctx.stroke();
}

async function loadSeasonality(from,to){
  const r = await fetch(`/api/reports/seasonality?from=${from}&to=${to}`);
  const j = await r.json(); if(!j.ok){ showToast(j.error,'error'); return; }
  drawWeekHeatmap(j.by_weekday||[]);
  drawMonthBars(j.by_month||[]);
}

function drawWeekHeatmap(rows){
  const canvas = document.getElementById('wk-heat'); const ctx = canvas.getContext('2d');
  canvas.width = canvas.clientWidth; canvas.height = parseInt(getComputedStyle(canvas).height)||160;
  ctx.clearRect(0,0,canvas.width,canvas.height);
  const labels = ['Sun','Mon','Tue','Wed','Thu','Fri','Sat'];
  // order Mon..Sun
  const order = [1,2,3,4,5,6,0];
  const data = order.map(i=> rows.find(r=> Number(r.day)===i) || {day:i,total_sales:0});
  const pad=10, cellW = (canvas.width - pad*2) / 7, cellH = canvas.height - pad*3 - 20;
  const max = Math.max(...data.map(d=>Number(d.total_sales)||0), 1);
  for(let idx=0; idx<7; idx++){
    const d = data[idx]; const x = pad + idx*cellW; const y = pad;
    const v = Number(d.total_sales)||0; const t = v/max; const color = `rgba(20,184,166,${0.15 + t*0.75})`;
    ctx.fillStyle = color; ctx.fillRect(x, y, cellW-4, cellH);
    ctx.fillStyle = '#333'; ctx.font = '12px sans-serif';
    ctx.fillText(labels[order[idx]], x+4, y+cellH+16);
    ctx.fillText(`${money(v)}`, x+4, y+14);
  }
}

function drawMonthBars(rows){
  const canvas = document.getElementById('mo-bars'); const ctx = canvas.getContext('2d');
  canvas.width = canvas.clientWidth; canvas.height = parseInt(getComputedStyle(canvas).height)||220;
  ctx.clearRect(0,0,canvas.width,canvas.height);
  const pad=30; const W=canvas.width-pad*2; const H=canvas.height-pad*2;
  const vals = rows.map(r=> Number(r.total_sales)||0); const max = Math.max(...vals, 1);
  const barW = W / 12 - 6; const months = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
  // axes
  ctx.strokeStyle = '#ddd'; ctx.beginPath(); ctx.moveTo(pad,pad); ctx.lineTo(pad,pad+H); ctx.lineTo(pad+W,pad+H); ctx.stroke();
  for(let i=0;i<12;i++){
    const v = vals[i]; const h = (v/max)*H; const x = pad + i*(barW+6) + 3; const y = pad + H - h;
    ctx.fillStyle = 'rgba(20,184,166,0.65)'; ctx.fillRect(x,y,barW,h);
    ctx.fillStyle = '#555'; ctx.font = '10px sans-serif'; ctx.fillText(months[i], x, pad+H+12);
  }
}
