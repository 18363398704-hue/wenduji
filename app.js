const STATE = ["极度贪婪","正常市场","轻度恐慌","明显恐慌","高度恐慌","极端恐慌"];
const PE_SOURCE = {history_of_market:"History of Market",live:"实时",config_fallback:"配置兜底"};
const PCT_SOURCE = {history_of_market:"10年历史库",config_fallback:"配置兜底"};
const TTM_SOURCE = {live:"实时",cache:"缓存",unavailable:"暂不可用"};
const $ = id => document.getElementById(id);
let currentSym = "qqq";
let priceCanvas, ddCanvas, peCanvas, weeklyCanvas, vixCanvas, macroCanvas, peTtmCanvas;
let viewStart = 0, viewEnd = 0;
let vixStart = 0, vixEnd = 0;

function setMetricColor(el,val){ el.className="metric-val "+(val>=0?"red":"green"); }
function parseCSV(text){
  if(!text||!text.trim()) return [];
  const lines=text.trim().split(/\r?\n/), h=lines[0].split(",");
  return lines.slice(1).filter(l=>l.trim()).map(line=>{
    const v=line.split(","), o={};
    h.forEach((k,i)=>o[k.trim()]=(v[i]||"").trim());
    return o;
  });
}
function sample(arr,max=3000){ if(arr.length<=max)return arr; const step=Math.ceil(arr.length/max); return arr.filter((_,i)=>i%step===0||i===arr.length-1); }
function setupCanvas(c){
  const dpr=window.devicePixelRatio||1, w=c.clientWidth||320, h=c.clientHeight||160;
  c.width=w*dpr; c.height=h*dpr;
  const ctx=c.getContext("2d"); ctx.setTransform(dpr,0,0,dpr,0,0);
  return {ctx,w,h};
}
function drawEmpty(c,text){
  const {ctx,w,h}=setupCanvas(c); ctx.clearRect(0,0,w,h);
  ctx.fillStyle="#9ca3af"; ctx.font="12px sans-serif"; ctx.textAlign="center";
  ctx.fillText(text||"暂无数据",w/2,h/2); ctx.textAlign="left";
}
function drawLines(canvas, series, opts={}){
  const {ctx,w,h}=setupCanvas(canvas); ctx.clearRect(0,0,w,h);
  let allY=[];
  series.forEach(s=>s.data.forEach(p=>{ if(p.y!=null&&!isNaN(p.y)) allY.push(p.y); }));
  if(opts.hLines) opts.hLines.forEach(l=>{ if(l.y!=null&&!isNaN(l.y)) allY.push(l.y); });
  if(!allY.length && !opts.yRange){ drawEmpty(canvas,"暂无历史数据"); return; }

  const pad={l:42,r:12,t:10,b:24}, plotW=w-pad.l-pad.r, plotH=h-pad.t-pad.b;
  let minY, maxY;
  if(opts.yRange){ minY=opts.yRange[0]; maxY=opts.yRange[1]; }
  else {
    minY=Math.min(...allY); maxY=Math.max(...allY);
    if(opts.includeZero){ minY=Math.min(minY,0); maxY=Math.max(maxY,0); }
    if(minY===maxY){ minY-=1; maxY+=1; }
    const py=(maxY-minY)*0.08; minY-=py; maxY+=py;
  }
  const n=Math.max(...series.map(s=>s.data.length));
  const xFor=i=>pad.l+(n<=1?0:i/(n-1))*plotW;
  const yFor=v=>pad.t+(1-(v-minY)/(maxY-minY))*plotH;

  if(opts.bands) opts.bands.forEach(b=>{
    const y1=yFor(b.hi), y2=yFor(b.lo);
    ctx.fillStyle=b.color; ctx.fillRect(pad.l,Math.min(y1,y2),plotW,Math.abs(y2-y1));
  });

  ctx.strokeStyle="#e5e7eb"; ctx.lineWidth=1; ctx.font="10px sans-serif"; ctx.fillStyle="#9ca3af";
  for(let i=0;i<=4;i++){
    const y=pad.t+plotH*i/4; ctx.beginPath(); ctx.moveTo(pad.l,y); ctx.lineTo(w-pad.r,y); ctx.stroke();
    ctx.fillText((maxY-(maxY-minY)*i/4).toFixed(1),2,y+3);
  }
  if(opts.hLines) opts.hLines.forEach(l=>{
    if(l.y==null||isNaN(l.y)) return;
    const y=yFor(l.y); ctx.strokeStyle=l.color||"#dc2626"; ctx.setLineDash([5,4]); ctx.lineWidth=1.2;
    ctx.beginPath(); ctx.moveTo(pad.l,y); ctx.lineTo(w-pad.r,y); ctx.stroke(); ctx.setLineDash([]);
    ctx.fillStyle=l.color||"#dc2626"; ctx.fillText(l.label,pad.l+4,y-4);
  });
  series.forEach(s=>{
    ctx.strokeStyle=s.color; ctx.lineWidth=s.width||1.8; ctx.beginPath();
    let started=false;
    s.data.forEach((p,i)=>{ if(p.y==null||isNaN(p.y)) return; const x=xFor(i),y=yFor(p.y); if(!started){ctx.moveTo(x,y);started=true;} else ctx.lineTo(x,y); });
    ctx.stroke();
  });
  if(opts.markers) opts.markers.forEach(m=>{
    if(m.index==null||m.index<0) return;
    const x=xFor(m.index), y=yFor(m.y); if(isNaN(y)) return;
    ctx.fillStyle=m.color; ctx.beginPath(); ctx.arc(x,y,4,0,Math.PI*2); ctx.fill();
    ctx.strokeStyle="#fff"; ctx.lineWidth=1; ctx.stroke();
  });
  const dates=series[0]?.data.map(p=>p.x)||[];
  if(dates.length){
    ctx.fillStyle="#9ca3af";
    const multiYear=dates[0].slice(0,4)!==dates[dates.length-1].slice(0,4);
    [0,Math.floor((dates.length-1)/2),dates.length-1].forEach(i=>{
      if(!dates[i]) return; const x=xFor(i);
      ctx.textAlign=i===0?"left":i===dates.length-1?"right":"center";
      ctx.fillText(multiYear?dates[i].slice(0,7):dates[i].slice(5),x,h-6);
    });
    ctx.textAlign="left";
  }
}
function findNearestInRows(rows,dateStr){
  if(!rows.length) return 0;
  if(dateStr<=rows[0].date) return 0;
  if(dateStr>=rows[rows.length-1].date) return rows.length-1;
  let lo=0,hi=rows.length-1;
  while(lo<=hi){ const mid=(lo+hi)>>1; if(rows[mid].date<dateStr) lo=mid+1; else if(rows[mid].date>dateStr) hi=mid-1; else return mid; }
  const i1=Math.min(rows.length-1,lo), i0=Math.max(0,lo-1);
  const t=new Date(dateStr+"T00:00:00Z").getTime();
  const d1=Math.abs(new Date(rows[i1].date+"T00:00:00Z").getTime()-t);
  const d0=Math.abs(new Date(rows[i0].date+"T00:00:00Z").getTime()-t);
  return d1<d0?i1:i0;
}
function findNearestIndex(dateStr){ return findNearestInRows(window._priceRows||[],dateStr); }

function updateRangeUI(){
  const rows=window._priceRows||[]; if(!rows.length) return;
  const s=rows[viewStart], e=rows[viewEnd];
  if($("chartStart")) $("chartStart").value=s.date;
  if($("chartEnd")) $("chartEnd").value=e.date;
  if($("rangeInfo")) $("rangeInfo").textContent=`当前区间：${s.date} ~ ${e.date}（${viewEnd-viewStart+1} 个交易日）`;
}
function applyPreset(range){
  const rows=window._priceRows||[]; if(!rows.length) return;
  if(range==="all"){ viewStart=0; viewEnd=rows.length-1; }
  else {
    const years=range==="10y"?10:range==="5y"?5:1;
    const cut=new Date(rows[rows.length-1].date+"T00:00:00Z"); cut.setUTCFullYear(cut.getUTCFullYear()-years);
    viewStart=Math.max(0,findNearestIndex(cut.toISOString().slice(0,10))); viewEnd=rows.length-1;
  }
  updateRangeUI(); renderCharts();
}
function zoomChart(factor){
  const rows=window._priceRows||[], total=rows.length; if(!total) return;
  const curLen=viewEnd-viewStart+1; let newLen=Math.max(20,Math.min(total,Math.round(curLen*factor)));
  const center=(viewStart+viewEnd)/2; let ns=Math.round(center-newLen/2), ne=ns+newLen-1;
  if(ns<0){ns=0;ne=newLen-1;} if(ne>=total){ne=total-1;ns=ne-newLen+1;}
  viewStart=Math.max(0,ns); viewEnd=Math.min(total-1,ne); updateRangeUI(); renderCharts();
}
function onDateInputChange(which){
  const rows=window._priceRows||[]; if(!rows.length) return;
  let si=$("chartStart").value?findNearestIndex($("chartStart").value):viewStart;
  let ei=$("chartEnd").value?findNearestIndex($("chartEnd").value):viewEnd;
  if(si>ei){ if(which==="start") ei=si; else si=ei; }
  viewStart=Math.max(0,Math.min(si,rows.length-1)); viewEnd=Math.max(viewStart,Math.min(ei,rows.length-1));
  updateRangeUI(); renderCharts();
}
function bindPanZoom(canvas){
  if(!canvas) return; canvas.style.touchAction="none";
  let mode=null,startX=0,startS=0,startE=0,pd0=0,pl0=0,pc0=0,raf=null;
  const req=()=>{ if(raf)return; raf=requestAnimationFrame(()=>{raf=null;updateRangeUI();renderCharts();}); };
  canvas.addEventListener("touchstart",e=>{
    const rows=window._priceRows||[]; if(!rows.length) return;
    if(e.touches.length===1){mode="pan";startX=e.touches[0].clientX;startS=viewStart;startE=viewEnd;}
    else if(e.touches.length>=2){mode="pinch";const t1=e.touches[0],t2=e.touches[1];pd0=Math.hypot(t1.clientX-t2.clientX,t1.clientY-t2.clientY)||1;pl0=viewEnd-viewStart+1;pc0=(viewStart+viewEnd)/2;}
    e.preventDefault();
  },{passive:false});
  canvas.addEventListener("touchmove",e=>{
    const rows=window._priceRows||[], total=rows.length; if(!total) return;
    if(mode==="pan"&&e.touches.length===1){
      const dx=e.touches[0].clientX-startX, len=startE-startS+1;
      let ns=startS+Math.round(-dx/(canvas.clientWidth||320)*len), ne=ns+len-1;
      if(ns<0){ns=0;ne=len-1;} if(ne>=total){ne=total-1;ns=ne-len+1;}
      viewStart=Math.max(0,ns); viewEnd=Math.min(total-1,ne); req();
    } else if(mode==="pinch"&&e.touches.length>=2){
      const t1=e.touches[0],t2=e.touches[1];
      const scale=(Math.hypot(t1.clientX-t2.clientX,t1.clientY-t2.clientY)||1)/pd0;
      let newLen=Math.max(20,Math.min(total,Math.round(pl0/scale)));
      let ns=Math.round(pc0-newLen/2), ne=ns+newLen-1;
      if(ns<0){ns=0;ne=newLen-1;} if(ne>=total){ne=total-1;ns=ne-newLen+1;}
      viewStart=Math.max(0,ns); viewEnd=Math.min(total-1,ne); req();
    }
    e.preventDefault();
  },{passive:false});
  canvas.addEventListener("touchend",e=>{ if(e.touches&&e.touches.length===1){mode="pan";startX=e.touches[0].clientX;startS=viewStart;startE=viewEnd;} else mode=null; });
  canvas.addEventListener("mousedown",e=>{mode="pan";startX=e.clientX;startS=viewStart;startE=viewEnd;e.preventDefault();});
  window.addEventListener("mousemove",e=>{
    if(mode!=="pan") return; const total=(window._priceRows||[]).length; if(!total) return;
    const len=startE-startS+1;
    let ns=startS+Math.round(-(e.clientX-startX)/(canvas.clientWidth||320)*len), ne=ns+len-1;
    if(ns<0){ns=0;ne=len-1;} if(ne>=total){ne=total-1;ns=ne-len+1;}
    viewStart=Math.max(0,ns); viewEnd=Math.min(total-1,ne); req();
  });
  window.addEventListener("mouseup",()=>{ if(mode==="pan") mode=null; });
  canvas.addEventListener("wheel",e=>{
    if(!(window._priceRows||[]).length) return; e.preventDefault();
    const total=window._priceRows.length, rect=canvas.getBoundingClientRect();
    const ratio=Math.min(1,Math.max(0,(e.clientX-rect.left)/(rect.width||1))), curLen=viewEnd-viewStart+1;
    let newLen=Math.max(20,Math.min(total,Math.round(curLen*(e.deltaY>0?1.2:0.83))));
    const anchor=viewStart+ratio*curLen; let ns=Math.round(anchor-ratio*newLen), ne=ns+newLen-1;
    if(ns<0){ns=0;ne=newLen-1;} if(ne>=total){ne=total-1;ns=ne-newLen+1;}
    viewStart=Math.max(0,ns); viewEnd=Math.min(total-1,ne); updateRangeUI(); renderCharts();
  },{passive:false});
}

function updateVixRangeUI(){
  const rows=window._vixRows||[]; if(!rows.length) return;
  const s=rows[vixStart], e=rows[vixEnd];
  if($("vixStart")) $("vixStart").value=s.date;
  if($("vixEnd")) $("vixEnd").value=e.date;
  if($("vixRangeInfo")) $("vixRangeInfo").textContent=`当前区间：${s.date} ~ ${e.date}（${vixEnd-vixStart+1} 个交易日）`;
}
function applyVixPreset(range){
  const rows=window._vixRows||[]; if(!rows.length) return;
  if(range==="all"){ vixStart=0; vixEnd=rows.length-1; }
  else {
    const years=range==="10y"?10:range==="5y"?5:1;
    const cut=new Date(rows[rows.length-1].date+"T00:00:00Z"); cut.setUTCFullYear(cut.getUTCFullYear()-years);
    vixStart=Math.max(0,findNearestInRows(rows,cut.toISOString().slice(0,10))); vixEnd=rows.length-1;
  }
  updateVixRangeUI(); renderVixChart();
}
function zoomVix(factor){
  const rows=window._vixRows||[], total=rows.length; if(!total) return;
  const curLen=vixEnd-vixStart+1; let newLen=Math.max(20,Math.min(total,Math.round(curLen*factor)));
  const center=(vixStart+vixEnd)/2; let ns=Math.round(center-newLen/2), ne=ns+newLen-1;
  if(ns<0){ns=0;ne=newLen-1;} if(ne>=total){ne=total-1;ns=ne-newLen+1;}
  vixStart=Math.max(0,ns); vixEnd=Math.min(total-1,ne); updateVixRangeUI(); renderVixChart();
}
function onVixDateChange(which){
  const rows=window._vixRows||[]; if(!rows.length) return;
  let si=$("vixStart").value?findNearestInRows(rows,$("vixStart").value):vixStart;
  let ei=$("vixEnd").value?findNearestInRows(rows,$("vixEnd").value):vixEnd;
  if(si>ei){ if(which==="start") ei=si; else si=ei; }
  vixStart=Math.max(0,Math.min(si,rows.length-1)); vixEnd=Math.max(vixStart,Math.min(ei,rows.length-1));
  updateVixRangeUI(); renderVixChart();
}
function bindVixPanZoom(canvas){
  if(!canvas) return; canvas.style.touchAction="none";
  let mode=null,startX=0,startS=0,startE=0,pd0=0,pl0=0,pc0=0,raf=null;
  const req=()=>{ if(raf)return; raf=requestAnimationFrame(()=>{raf=null;updateVixRangeUI();renderVixChart();}); };
  canvas.addEventListener("touchstart",e=>{
    const rows=window._vixRows||[]; if(!rows.length) return;
    if(e.touches.length===1){mode="pan";startX=e.touches[0].clientX;startS=vixStart;startE=vixEnd;}
    else if(e.touches.length>=2){mode="pinch";const t1=e.touches[0],t2=e.touches[1];pd0=Math.hypot(t1.clientX-t2.clientX,t1.clientY-t2.clientY)||1;pl0=vixEnd-vixStart+1;pc0=(vixStart+vixEnd)/2;}
    e.preventDefault();
  },{passive:false});
  canvas.addEventListener("touchmove",e=>{
    const rows=window._vixRows||[], total=rows.length; if(!total) return;
    if(mode==="pan"&&e.touches.length===1){
      const dx=e.touches[0].clientX-startX, len=startE-startS+1;
      let ns=startS+Math.round(-dx/(canvas.clientWidth||320)*len), ne=ns+len-1;
      if(ns<0){ns=0;ne=len-1;} if(ne>=total){ne=total-1;ns=ne-len+1;}
      vixStart=Math.max(0,ns); vixEnd=Math.min(total-1,ne); req();
    } else if(mode==="pinch"&&e.touches.length>=2){
      const t1=e.touches[0],t2=e.touches[1];
      const scale=(Math.hypot(t1.clientX-t2.clientX,t1.clientY-t2.clientY)||1)/pd0;
      let newLen=Math.max(20,Math.min(total,Math.round(pl0/scale)));
      let ns=Math.round(pc0-newLen/2), ne=ns+newLen-1;
      if(ns<0){ns=0;ne=newLen-1;} if(ne>=total){ne=total-1;ns=ne-newLen+1;}
      vixStart=Math.max(0,ns); vixEnd=Math.min(total-1,ne); req();
    }
    e.preventDefault();
  },{passive:false});
  canvas.addEventListener("touchend",e=>{ if(e.touches&&e.touches.length===1){mode="pan";startX=e.touches[0].clientX;startS=vixStart;startE=vixEnd;} else mode=null; });
  canvas.addEventListener("mousedown",e=>{mode="pan";startX=e.clientX;startS=vixStart;startE=vixEnd;e.preventDefault();});
  window.addEventListener("mousemove",e=>{
    if(mode!=="pan") return; const total=(window._vixRows||[]).length; if(!total) return;
    const len=startE-startS+1;
    let ns=startS+Math.round(-(e.clientX-startX)/(canvas.clientWidth||320)*len), ne=ns+len-1;
    if(ns<0){ns=0;ne=len-1;} if(ne>=total){ne=total-1;ns=ne-len+1;}
    vixStart=Math.max(0,ns); vixEnd=Math.min(total-1,ne); req();
  });
  window.addEventListener("mouseup",()=>{ if(mode==="pan") mode=null; });
  canvas.addEventListener("wheel",e=>{
    if(!(window._vixRows||[]).length) return; e.preventDefault();
    const total=window._vixRows.length, rect=canvas.getBoundingClientRect();
    const ratio=Math.min(1,Math.max(0,(e.clientX-rect.left)/(rect.width||1))), curLen=vixEnd-vixStart+1;
    let newLen=Math.max(20,Math.min(total,Math.round(curLen*(e.deltaY>0?1.2:0.83))));
    const anchor=vixStart+ratio*curLen; let ns=Math.round(anchor-ratio*newLen), ne=ns+newLen-1;
    if(ns<0){ns=0;ne=newLen-1;} if(ne>=total){ne=total-1;ns=ne-newLen+1;}
    vixStart=Math.max(0,ns); vixEnd=Math.min(total-1,ne); updateVixRangeUI(); renderVixChart();
  },{passive:false});
}

function renderQuality(d){
  const q=d.data_quality||{ok:true,issues:[]};
  if(q.ok) $("warnBanner").style.display="none";
  else { $("warnBanner").style.display="block"; $("warnBanner").innerHTML=`<b>⚠️ 数据质量警示</b><br>`+q.issues.map(x=>`• ${x}`).join("<br>"); }
}
function renderVixTerm(d){
  const t=d.vix_term||{};
  $("termVix").textContent=t.vix!=null?t.vix.toFixed(1):"--";
  $("termVix3m").textContent=t.vix3m!=null?t.vix3m.toFixed(1):"--";
  $("termSpread").textContent=t.spread!=null?(t.spread>0?"+":"")+t.spread.toFixed(2):"--";
  $("termSpread").className="term-val "+(t.spread==null?"":t.spread>0?"green":"red");
  const badge=$("termBadge"); badge.textContent=t.state||"--";
  badge.className="badge "+(t.code==="contango"?"badge-normal":t.code==="backwardation"?"badge-trigger":"badge-wait");
  $("termNote").textContent=t.interpretation||"";
}
function renderMacro(d){
  const m=d.macro||{}, tnx=m.tnx||{};
  if(tnx.current!=null){
    $("macroTnx").textContent=`${tnx.current}%`;
    if(tnx.change_30d_bp!=null){
      const sign=tnx.change_30d_bp>0?"+":"";
      $("macroTnxChg").textContent=`30日变化 ${sign}${tnx.change_30d_bp} bp`;
      $("macroTnxChg").className="tag "+(tnx.change_30d_bp>0?"red":"green");
    }
  }
  const f=m.fomc||{};
  if(f.next_date){ $("macroFomc").textContent=f.next_date; $("macroFomcDays").textContent=f.days_until!=null?`还有 ${f.days_until} 天`:""; }
  else $("macroFomc").textContent="日历待更新";
}
function renderSwing(d){
  const sw=d.qqq_swing; if(!sw){$("swingStateBadge").textContent="暂无波段数据";return;}
  const badge=$("swingStateBadge"); badge.textContent="当前状态："+sw.state;
  badge.className="badge "+(sw.state.includes("回调触发")?"badge-trigger":sw.state.includes("等待重新入场")?"badge-wait":"badge-normal");
  $("swingWeekInfo").textContent=`最近完成周：${sw.current_week_date} | 周收盘 $${sw.current_close} | 20周线 $${sw.ma20} | 30周线 $${sw.ma30}`;
  const ck=sw.checklist||{};
  const item=(label,ok,extra="")=>`<li><span>${label}${extra?`（${extra}）`:""}</span><span class="${ok?'ok':'no'}">${ok?"满足":"未满足"}</span></li>`;
  const chg=ck.chg_3w_pct;
  $("callbackChecklist").innerHTML=
    item("第一周收盘低于20周线",ck.week1_below_ma20)+
    item("第二周收盘低于20周线",ck.week2_below_ma20)+
    item("第三周收盘低于20周线",ck.week3_below_ma20)+
    item("三周累计下跌超过5%",chg!=null&&chg<=-5,chg!=null?`${chg}%`:"--")+
    item("回调条件同时成立",ck.trigger_condition_met);
  $("reentryChecklist").innerHTML=
    item("周收盘站上20/30周线",ck.close_above_ma20_ma30)+
    item("重新入场条件满足",ck.reentry_condition_met);
  const dm=sw.drawdown_monitor;
  if(dm.reached_target){ $("ddMonitorText").innerHTML=`当前回撤 <b class="red">${dm.current_drawdown_pct}%</b>，已触及/超过 25% 最大回撤目标。`; $("ddProgress").style.width="100%"; }
  else {
    $("ddMonitorText").innerHTML=`当前回撤 <b>${dm.current_drawdown_pct}%</b>；距 -25% 目标还差 <b>${dm.gap_to_target_pct_points} 个百分点</b>；目标价 $${dm.target_price}，还需再跌 <b>${Math.abs(dm.further_drop_needed_pct).toFixed(2)}%</b>。`;
    $("ddProgress").style.width=Math.min(100,Math.max(0,Math.abs(dm.current_drawdown_pct)/25*100)).toFixed(1)+"%";
  }
  const list=sw.signals||[];
  $("signalList").innerHTML=list.length?list.slice().reverse().map(s=>{
    const cls=s.type==="回调触发"?"signal-type-trigger":"signal-type-reentry";
    return `<div class="signal-item"><span class="${cls}">${s.type}</span> · ${s.date} · $${s.price}<div class="tag">${s.detail||""}</div></div>`;
  }).join(""):"暂无触发记录";
}
function render(d){
  renderQuality(d); renderVixTerm(d); renderMacro(d);
  $("updated").textContent="更新："+d.updated_at;
  $("cnnVal").textContent=d.cnn;
  $("cnnState").innerHTML=STATE[d.level]+"（综合档位）"+(d.cnn_status==="fallback"?" <span class='fallback-text'>（兜底值）</span>":"");
  const vixWarn=d.vix_status==="fallback", vxnWarn=d.vxn_status==="fallback";
  $("vixVxn").innerHTML=`<span class="${vixWarn?'fallback-text':''}">${d.vix}</span> / <span class="${vxnWarn?'fallback-text':'orange'}">${d.vxn}</span>`+(vixWarn||vxnWarn?` <span class="fallback-text" style="font-size:12px">（含兜底）</span>`:"");
  $("coeff").textContent=`当前档位：${d.state} · 观察系数：${d.coefficient}倍`;
  $("qqqBrief").textContent=`QQQ 年线 ${d.qqq.ma_dev_pct}% | 回撤 ${d.qqq.drawdown_pct}%`;
  document.querySelectorAll("#gradeBody tr").forEach(tr=>tr.classList.toggle("active",Number(tr.dataset.lv)===d.level));
  const q=d.qqq,v=d.voo;
  $("qqqPrice").innerHTML=`$${q.price} <small class="${q.change_pct>=0?'red':'green'}">${q.change_pct>=0?'+':''}${q.change_pct}%</small>`;
  $("qqqMa").textContent=q.ma_dev_pct+"%"; setMetricColor($("qqqMa"),q.ma_dev_pct);
  $("qqqMaTag").textContent=Math.abs(q.ma_dev_pct)<3?"贴近200日均线震荡":"偏离200日均线";
  $("qqqDd").textContent=q.drawdown_pct+"%"; $("qqqDd").className="metric-val green";
  const qAbs=Math.abs(q.drawdown_pct); $("qqqDdTag").textContent=qAbs<10?"常规回调区 (0~10%)":qAbs<20?"中度回撤区 (10%~20%)":"深度回撤区";
  $("qqqPe").textContent=`${q.pe}x · ${q.percentile}%`;
  const qFb=q.pe_source==="config_fallback";
  $("qqqPeTag").innerHTML=`<span class="${qFb?'fallback-text':'blue'}">${q.label} · ${PE_SOURCE[q.pe_source]||""}${qFb?"（兜底）":""}</span>`;
  $("qqqBar").style.width=q.percentile+"%";
  $("vooPrice").innerHTML=`$${v.price} <small class="${v.change_pct>=0?'red':'green'}">${v.change_pct>=0?'+':''}${v.change_pct}%</small>`;
  $("vooMa").textContent=v.ma_dev_pct+"%"; setMetricColor($("vooMa"),v.ma_dev_pct);
  $("vooMaTag").textContent=Math.abs(v.ma_dev_pct)<3?"贴近200日均线震荡":"偏离200日均线";
  $("vooDd").textContent=v.drawdown_pct+"%"; $("vooDd").className="metric-val green";
  const vAbs=Math.abs(v.drawdown_pct); $("vooDdTag").textContent=vAbs<10?"常规回调区 (0~10%)":vAbs<20?"中度回撤区 (10%~20%)":"深度回撤区";
  $("vooPe").textContent=`${v.pe}x · ${v.percentile}%`;
  const vFb=v.pe_source==="config_fallback";
  $("vooPeTag").innerHTML=`<span class="${vFb?'fallback-text':'blue'}">${v.label} · ${PE_SOURCE[v.pe_source]||""}${vFb?"（兜底）":""}</span>`;
  $("vooBar").style.width=v.percentile+"%";
  renderSwing(d);
}
function ttmStats(rows,key,current){
  const cutoff=new Date(Date.now()-3650*86400000).toISOString().slice(0,10);
  const vals=rows.filter(r=>r.date>=cutoff&&r[key]!==""&&!isNaN(parseFloat(r[key]))).map(r=>parseFloat(r[key]));
  let cur=current;
  if(cur==null&&vals.length) cur=vals[vals.length-1];
  let pct=null;
  if(cur!=null&&vals.length>=30) pct=Math.round(vals.filter(v=>v<=cur).length/vals.length*1000)/10;
  return {cur,pct,count:vals.length};
}
function renderValuation(d){
  $("peBasisNote").textContent=`口径：${d.pe_basis||"指数远期PE"}；分位：${d.percentile_basis||"同口径10年历史分位"}`;
  const q=d.qqq,v=d.voo;
  const line=(name,x)=>`${name}：<b>${x.pe}x</b> · 10年分位 <b>${x.percentile}%</b> · ${x.label}<span class="tag">（PE：${PE_SOURCE[x.pe_source]||x.pe_source}；分位：${PCT_SOURCE[x.percentile_source]||x.percentile_source}，历史 ${x.history_count||0} 条）</span>`;
  $("valuationBox").innerHTML=`<div class="valuation-line">${line("QQQ",q)}</div><div class="valuation-line">${line("VOO",v)}</div>`;
  const rows=window._peTtmRows||[];
  const vs=ttmStats(rows,"voo_pe_ttm",v.pe_ttm);
  const qs=ttmStats(rows,"qqq_pe_ttm",q.pe_ttm);
  const fmt=(s,src)=>{
    const cur=s.cur!=null?`<b>${s.cur}x</b>`:"--";
    const pct=s.pct!=null?`10年分位 ${s.pct}%`:`样本不足 ${s.count} 条`;
    return `${cur} <span class="tag">（${pct}，${src}）</span>`;
  };
  $("ttmBox").innerHTML=`<b>ETF PE TTM</b><br>VOO：${fmt(vs,TTM_SOURCE[v.pe_ttm_source]||"月度/每日")}　|　QQQ：${fmt(qs,TTM_SOURCE[q.pe_ttm_source]||"每日")}`;
  $("peTtmNote").textContent=`VOO：近10年月度回填 + 每日更新；QQQ：每日积累。样本≥30条才计算10年分位。当前TTM样本 VOO ${vs.count} 条 / QQQ ${qs.count} 条。`;
}
function fmtPct(v){ return v==null||isNaN(v)?"--":Number(v).toFixed(2)+"%"; }
function renderStats(sym){
  const s=(window._data.stats||{})[sym.toUpperCase()]||{};
  const items=[["当前回撤",fmtPct(s.current_drawdown)],["近1年最大回撤",fmtPct(s.max_drawdown_1y)],["近10年最大回撤",fmtPct(s.max_drawdown_10y)],["10年平均回撤",fmtPct(s.avg_drawdown_10y)],["≤-10%天数占比",s.pct_days_below_10!=null?s.pct_days_below_10+"%":"--"]];
  $("ddStats").innerHTML=items.map(([k,v])=>`<div class="stat-item">${k}<b>${v}</b></div>`).join("");
}
function renderCharts(){
  const rows=window._priceRows||[];
  if(!rows.length){drawEmpty(priceCanvas,"历史走势数据生成中...");drawEmpty(ddCanvas,"");return;}
  if(viewEnd>=rows.length) viewEnd=rows.length-1; if(viewStart<0) viewStart=0; if(viewStart>viewEnd) viewStart=viewEnd;
  const useRows=rows.slice(viewStart,viewEnd+1); // 不抽样，保持回撤峰值
  const k=currentSym;
  drawLines(priceCanvas,[
    {label:"收盘",color:"#2563eb",data:useRows.map(r=>({x:r.date,y:parseFloat(r[k+"_close"])}))},
    {label:"200日均线",color:"#f59e0b",data:useRows.map(r=>({x:r.date,y:parseFloat(r[k+"_ma200"])}))}
  ],{});
  drawLines(ddCanvas,[
    {label:"回撤%",color:"#dc2626",data:useRows.map(r=>({x:r.date,y:parseFloat(r[k+"_drawdown"])}))}
  ],{includeZero:true,hLines:[{y:-25,color:"#991b1b",label:"-25%目标"}]});
}
function renderWeeklyChart(){
  const rows=window._weeklyRows||[]; if(!rows.length){drawEmpty(weeklyCanvas,"周线数据生成中...");return;}
  const useRows=sample(rows,300), idxMap={}; useRows.forEach((r,i)=>idxMap[r.date]=i);
  const signals=window._data.qqq_swing?.signals||[], markers=[];
  signals.forEach(s=>{
    let idx=idxMap[s.date];
    if(idx==null){const t=new Date(s.date+"T00:00:00Z").getTime();let best=-1,bd=Infinity;useRows.forEach((r,i)=>{const d=Math.abs(new Date(r.date+"T00:00:00Z").getTime()-t);if(d<bd){bd=d;best=i;}});if(bd<=7*86400000)idx=best;}
    if(idx!=null) markers.push({index:idx,y:parseFloat(useRows[idx].close),color:s.type==="回调触发"?"#dc2626":"#16a34a"});
  });
  drawLines(weeklyCanvas,[
    {label:"周收盘",color:"#2563eb",data:useRows.map(r=>({x:r.date,y:parseFloat(r.close)}))},
    {label:"20周线",color:"#f59e0b",data:useRows.map(r=>({x:r.date,y:parseFloat(r.ma20)}))},
    {label:"30周线",color:"#7c3aed",data:useRows.map(r=>({x:r.date,y:parseFloat(r.ma30)}))}
  ],{markers});
}
function renderVixChart(){
  const rows=window._vixRows||[]; if(!rows.length){drawEmpty(vixCanvas,"VIX历史数据生成中...");return;}
  if(vixEnd>=rows.length) vixEnd=rows.length-1; if(vixStart<0) vixStart=0; if(vixStart>vixEnd) vixStart=vixEnd;
  const slice=rows.slice(vixStart,vixEnd+1);
  const vals=slice.map(r=>parseFloat(r.vix)).filter(v=>!isNaN(v));
  if(!vals.length){drawEmpty(vixCanvas,"暂无VIX数据");return;}
  const yMax=Math.max(60,Math.max(...vals)*1.05);
  const bands=[
    {lo:0,hi:12,color:"rgba(22,163,74,.10)"},
    {lo:12,hi:20,color:"rgba(22,163,74,.05)"},
    {lo:20,hi:25,color:"rgba(245,158,11,.08)"},
    {lo:25,hi:30,color:"rgba(249,115,22,.10)"},
    {lo:30,hi:40,color:"rgba(220,38,38,.10)"},
    {lo:40,hi:yMax,color:"rgba(153,27,27,.12)"}
  ];
  const hLines=[
    {y:12,color:"#16a34a",label:"12"},{y:20,color:"#16a34a",label:"20"},
    {y:25,color:"#f59e0b",label:"25"},{y:30,color:"#dc2626",label:"30"},{y:40,color:"#991b1b",label:"40"}
  ];
  drawLines(vixCanvas,[{label:"VIX",color:"#2563eb",data:slice.map(r=>({x:r.date,y:parseFloat(r.vix)}))}],{yRange:[0,yMax],bands,hLines});
}
function renderMacroChart(){
  const rows=window._macroRows||[]; if(!rows.length){drawEmpty(macroCanvas,"10Y美债历史生成中...");return;}
  drawLines(macroCanvas,[{label:"10Y",color:"#2563eb",data:rows.map(r=>({x:r.date,y:parseFloat(r.tnx)}))}],{});
}
function renderPEChart(){
  const sym=currentSym.toUpperCase(), h=(window._peHistory||{})[sym]||{};
  let series=(h.series||[]).map(p=>({x:p.date,y:parseFloat(p.pe)}));
  if(series.length<2){const hist=window._historyRows||[];series=hist.filter(r=>!isNaN(parseFloat(r[currentSym+"_pe"]))).map(r=>({x:r.date,y:parseFloat(r[currentSym+"_pe"])}));}
  if(series.length<2){drawEmpty(peCanvas,"估值历史积累中");return;}
  const hLines=[]; if(h.min!=null)hLines.push({y:h.min,color:"#16a34a",label:"10年最低"}); if(h.median!=null)hLines.push({y:h.median,color:"#6b7280",label:"10年中位"}); if(h.max!=null)hLines.push({y:h.max,color:"#dc2626",label:"10年最高"});
  const bands=[]; if(h.min!=null&&h.median!=null)bands.push({lo:h.min,hi:h.median,color:"rgba(22,163,74,.06)"}); if(h.median!=null&&h.max!=null)bands.push({lo:h.median,hi:h.max,color:"rgba(220,38,38,.05)"});
  drawLines(peCanvas,[{label:sym+" PE",color:"#7c3aed",data:series}],{hLines,bands});
}
function renderPeTtmChart(){
  const cutoff=new Date(Date.now()-3650*86400000).toISOString().slice(0,10);
  const rows=(window._peTtmRows||[]).filter(r=>r.date>=cutoff&&(r.qqq_pe_ttm||r.voo_pe_ttm));
  if(rows.length<2){drawEmpty(peTtmCanvas,"PE TTM 历史积累中");return;}
  drawLines(peTtmCanvas,[
    {label:"VOO TTM",color:"#2563eb",data:rows.map(r=>({x:r.date,y:parseFloat(r.voo_pe_ttm)}))},
    {label:"QQQ TTM",color:"#7c3aed",data:rows.map(r=>({x:r.date,y:parseFloat(r.qqq_pe_ttm)}))}
  ],{});
}
function switchSym(sym){ currentSym=sym; $("btnQQQ").classList.toggle("active",sym==="qqq"); $("btnVOO").classList.toggle("active",sym==="voo"); renderCharts(); renderStats(sym); renderPEChart(); }

function renderAll(d,historyRows,priceRows,weeklyRows,peHistory,vixRows,macroRows,peTtmRows){
  window._data=d; window._historyRows=historyRows; window._priceRows=priceRows; window._weeklyRows=weeklyRows;
  window._peHistory=peHistory||{}; window._vixRows=vixRows; window._macroRows=macroRows; window._peTtmRows=peTtmRows;
  if(priceRows.length){ viewStart=0; viewEnd=priceRows.length-1; const minD=priceRows[0].date,maxD=priceRows[priceRows.length-1].date; if($("chartStart")){$("chartStart").min=minD;$("chartStart").max=maxD;} if($("chartEnd")){$("chartEnd").min=minD;$("chartEnd").max=maxD;} }
  if(vixRows.length){
    vixStart=0; vixEnd=vixRows.length-1;
    const minD=vixRows[0].date,maxD=vixRows[vixRows.length-1].date;
    if($("vixStart")){$("vixStart").min=minD;$("vixStart").max=maxD;} if($("vixEnd")){$("vixEnd").min=minD;$("vixEnd").max=maxD;}
    const cut=new Date(new Date(maxD+"T00:00:00Z").getTime()-5*365*86400000).toISOString().slice(0,10);
    vixStart=Math.max(0,findNearestInRows(vixRows,cut));
  }
  render(d); renderValuation(d); updateRangeUI(); updateVixRangeUI();
  renderCharts(); renderStats(currentSym); renderWeeklyChart(); renderPEChart(); renderVixChart(); renderMacroChart(); renderPeTtmChart();
}

window.addEventListener("load",()=>{
  priceCanvas=$("priceChart"); ddCanvas=$("ddChart"); peCanvas=$("peChart"); weeklyCanvas=$("weeklyChart");
  vixCanvas=$("vixChart"); macroCanvas=$("macroChart"); peTtmCanvas=$("peTtmChart");
  bindPanZoom(priceCanvas); bindPanZoom(ddCanvas); bindVixPanZoom(vixCanvas);
  Promise.all([
    fetch("./data/data.json?t="+Date.now()).then(r=>r.json()),
    fetch("./data/history.csv?t="+Date.now()).then(r=>r.text()).catch(()=>""),
    fetch("./data/price_history.csv?t="+Date.now()).then(r=>r.text()).catch(()=>""),
    fetch("./data/qqq_weekly.csv?t="+Date.now()).then(r=>r.text()).catch(()=>""),
    fetch("./data/pe_history.json?t="+Date.now()).then(r=>r.json()).catch(()=>({})),
    fetch("./data/vix_history.csv?t="+Date.now()).then(r=>r.text()).catch(()=>""),
    fetch("./data/macro_history.csv?t="+Date.now()).then(r=>r.text()).catch(()=>""),
    fetch("./data/pe_ttm_history.csv?t="+Date.now()).then(r=>r.text()).catch(()=>"")
  ]).then(([d,h,p,w,pe,vix,macro,ttm])=>{
    renderAll(d,parseCSV(h),parseCSV(p),parseCSV(w),pe,parseCSV(vix),parseCSV(macro),parseCSV(ttm));
  }).catch(e=>{ $("updated").textContent="数据加载失败"; console.error(e); });
  window.addEventListener("resize",()=>{ clearTimeout(window._resizeT); window._resizeT=setTimeout(()=>{ renderCharts(); renderWeeklyChart(); renderPEChart(); renderVixChart(); renderMacroChart(); renderPeTtmChart(); },200); });
});
