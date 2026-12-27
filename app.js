const $=id=>document.getElementById(id);
const STATE=["极度贪婪","正常市场","轻度恐慌","明显恐慌","高度恐慌","极端恐慌"];
const PE_SRC={history_of_market:"History of Market",config_fallback:"配置兜底"};
const PCT_SRC={history_of_market:"10年历史库",config_fallback:"配置兜底"};
const TTM_SRC={live:"实时",cache:"缓存",unavailable:"暂不可用"};
let sym="qqq",pStart=0,pEnd=0,vStart=0,vEnd=0;
let cPrice,cDD,cPe,cWeekly,cVix,cMacro,cTtm;
let rowsPrice=[],rowsVix=[],rowsMacro=[],rowsTtm=[],rowsWeekly=[],rowsHist=[],peHist={},appData={};

function csv(t){
  if(!t||!t.trim()) return [];
  const l=t.trim().split(/\r?\n/),h=l[0].split(",");
  return l.slice(1).filter(x=>x.trim()).map(x=>{
    const v=x.split(","),o={};
    h.forEach((k,i)=>o[k.trim()]=(v[i]||"").trim());
    return o;
  });
}
function setup(c){
  const d=window.devicePixelRatio||1,w=c.clientWidth||320,h=c.clientHeight||160;
  c.width=w*d;c.height=h*d;
  const ctx=c.getContext("2d");ctx.setTransform(d,0,0,d,0,0);
  return{ctx,w,h};
}
function empty(c,txt){
  const{ctx,w,h}=setup(c);ctx.clearRect(0,0,w,h);
  ctx.fillStyle="#9ca3af";ctx.font="12px sans-serif";ctx.textAlign="center";
  ctx.fillText(txt||"暂无数据",w/2,h/2);ctx.textAlign="left";
}
function draw(c,series,opt={}){
  const{ctx,w,h}=setup(c);ctx.clearRect(0,0,w,h);
  let ys=[];
  series.forEach(s=>s.data.forEach(p=>{if(p.y!=null&&!isNaN(p.y))ys.push(p.y)}));
  if(opt.hLines)opt.hLines.forEach(l=>{if(l.y!=null&&!isNaN(l.y))ys.push(l.y)});
  if(!ys.length&&!opt.yRange){empty(c,"暂无历史数据");return;}
  const pad={l:42,r:12,t:10,b:24},pw=w-pad.l-pad.r,ph=h-pad.t-pad.b;
  let mn,mx;
  if(opt.yRange){mn=opt.yRange[0];mx=opt.yRange[1];}
  else{
    mn=Math.min(...ys);mx=Math.max(...ys);
    if(opt.zero){mn=Math.min(mn,0);mx=Math.max(mx,0);}
    if(mn===mx){mn--;mx++;}
    const py=(mx-mn)*.08;mn-=py;mx+=py;
  }
  const n=Math.max(...series.map(s=>s.data.length));
  const xf=i=>pad.l+(n<=1?0:i/(n-1))*pw;
  const yf=v=>pad.t+(1-(v-mn)/(mx-mn))*ph;
  if(opt.bands)opt.bands.forEach(b=>{
    const y1=yf(b.hi),y2=yf(b.lo);
    ctx.fillStyle=b.color;ctx.fillRect(pad.l,Math.min(y1,y2),pw,Math.abs(y2-y1));
  });
  ctx.strokeStyle="#e5e7eb";ctx.lineWidth=1;ctx.font="10px sans-serif";ctx.fillStyle="#9ca3af";
  for(let i=0;i<=4;i++){
    const y=pad.t+ph*i/4;
    ctx.beginPath();ctx.moveTo(pad.l,y);ctx.lineTo(w-pad.r,y);ctx.stroke();
    ctx.fillText((mx-(mx-mn)*i/4).toFixed(1),2,y+3);
  }
  if(opt.hLines)opt.hLines.forEach(l=>{
    if(l.y==null||isNaN(l.y))return;
    const y=yf(l.y);
    ctx.strokeStyle=l.color||"#dc2626";ctx.setLineDash([5,4]);
    ctx.beginPath();ctx.moveTo(pad.l,y);ctx.lineTo(w-pad.r,y);ctx.stroke();
    ctx.setLineDash([]);ctx.fillStyle=l.color||"#dc2626";ctx.fillText(l.label,pad.l+4,y-4);
  });
  series.forEach(s=>{
    ctx.strokeStyle=s.color;ctx.lineWidth=s.width||1.8;ctx.beginPath();
    let st=false;
    s.data.forEach((p,i)=>{
      if(p.y==null||isNaN(p.y))return;
      const x=xf(i),y=yf(p.y);
      if(!st){ctx.moveTo(x,y);st=true;}else ctx.lineTo(x,y);
    });
    ctx.stroke();
  });
  if(opt.markers)opt.markers.forEach(m=>{
    if(m.index==null||m.index<0)return;
    const x=xf(m.index),y=yf(m.y);if(isNaN(y))return;
    ctx.fillStyle=m.color;ctx.beginPath();ctx.arc(x,y,4,0,7);ctx.fill();
    ctx.strokeStyle="#fff";ctx.stroke();
  });
  const ds=series[0]?.data.map(p=>p.x)||[];
  if(ds.length){
    ctx.fillStyle="#9ca3af";
    const my=ds[0].slice(0,4)!==ds[ds.length-1].slice(0,4);
    [0,(ds.length-1)>>1,ds.length-1].forEach(i=>{
      if(!ds[i])return;
      ctx.textAlign=i===0?"left":i===ds.length-1?"right":"center";
      ctx.fillText(my?ds[i].slice(0,7):ds[i].slice(5),xf(i),h-6);
    });
    ctx.textAlign="left";
  }
}
function nearest(rows,d){
  if(!rows.length)return 0;
  if(d<=rows[0].date)return 0;
  if(d>=rows[rows.length-1].date)return rows.length-1;
  let l=0,h=rows.length-1;
  while(l<=h){
    const m=(l+h)>>1;
    if(rows[m].date<d)l=m+1;
    else if(rows[m].date>d)h=m-1;
    else return m;
  }
  const i1=Math.min(rows.length-1,l),i0=Math.max(0,l-1);
  const t=new Date(d+"T00:00:00Z").getTime();
  return Math.abs(new Date(rows[i1].date+"T00:00:00Z")-t)<Math.abs(new Date(rows[i0].date+"T00:00:00Z")-t)?i1:i0;
}
function bindPanZoom(cv,getRows,getRange,setRange,redraw,updateUI){
  if(!cv)return;
  cv.style.touchAction="none";
  let mode=null,x0=0,s0=0,e0=0,pd0=0,pl0=0,pc0=0,raf=null;
  const req=()=>{if(!raf)raf=requestAnimationFrame(()=>{raf=null;updateUI();redraw();});};
  cv.addEventListener("touchstart",e=>{
    const R=getRows();if(!R.length)return;
    const[a,b]=getRange();
    if(e.touches.length===1){mode="pan";x0=e.touches[0].clientX;s0=a;e0=b;}
    else if(e.touches.length>=2){
      mode="pinch";
      const t1=e.touches[0],t2=e.touches[1];
      pd0=Math.hypot(t1.clientX-t2.clientX,t1.clientY-t2.clientY)||1;
      pl0=b-a+1;pc0=(a+b)/2;
    }
    e.preventDefault();
  },{passive:false});
  cv.addEventListener("touchmove",e=>{
    const R=getRows(),T=R.length;if(!T)return;
    const w=cv.clientWidth||320;
    if(mode==="pan"&&e.touches.length===1){
      const dx=e.touches[0].clientX-x0,len=e0-s0+1;
      let ns=s0+Math.round(-dx/w*len),ne=ns+len-1;
      if(ns<0){ns=0;ne=len-1;}if(ne>=T){ne=T-1;ns=ne-len+1;}
      setRange(Math.max(0,ns),Math.min(T-1,ne));req();
    }else if(mode==="pinch"&&e.touches.length>=2){
      const t1=e.touches[0],t2=e.touches[1];
      const sc=(Math.hypot(t1.clientX-t2.clientX,t1.clientY-t2.clientY)||1)/pd0;
      let nl=Math.max(20,Math.min(T,Math.round(pl0/sc)));
      let ns=Math.round(pc0-nl/2),ne=ns+nl-1;
      if(ns<0){ns=0;ne=nl-1;}if(ne>=T){ne=T-1;ns=ne-nl+1;}
      setRange(Math.max(0,ns),Math.min(T-1,ne));req();
    }
    e.preventDefault();
  },{passive:false});
  cv.addEventListener("touchend",e=>{
    if(e.touches&&e.touches.length===1){
      const[a,b]=getRange();mode="pan";x0=e.touches[0].clientX;s0=a;e0=b;
    }else mode=null;
  });
  cv.addEventListener("mousedown",e=>{
    const[a,b]=getRange();mode="pan";x0=e.clientX;s0=a;e0=b;e.preventDefault();
  });
  window.addEventListener("mousemove",e=>{
    if(mode!=="pan")return;
    const T=getRows().length;if(!T)return;
    const len=e0-s0+1,w=cv.clientWidth||320;
    let ns=s0+Math.round(-(e.clientX-x0)/w*len),ne=ns+len-1;
    if(ns<0){ns=0;ne=len-1;}if(ne>=T){ne=T-1;ns=ne-len+1;}
    setRange(Math.max(0,ns),Math.min(T-1,ne));req();
  });
  window.addEventListener("mouseup",()=>{if(mode==="pan")mode=null;});
  cv.addEventListener("wheel",e=>{
    const T=getRows().length;if(!T)return;e.preventDefault();
    const[a,b]=getRange(),cl=b-a+1,rect=cv.getBoundingClientRect();
    const ratio=Math.min(1,Math.max(0,(e.clientX-rect.left)/(rect.width||1)));
    let nl=Math.max(20,Math.min(T,Math.round(cl*(e.deltaY>0?1.2:0.83))));
    const anc=a+ratio*cl;let ns=Math.round(anc-ratio*nl),ne=ns+nl-1;
    if(ns<0){ns=0;ne=nl-1;}if(ne>=T){ne=T-1;ns=ne-nl+1;}
    setRange(Math.max(0,ns),Math.min(T-1,ne));updateUI();redraw();
  },{passive:false});
}
function updPriceUI(){
  if(!rowsPrice.length)return;
  const s=rowsPrice[pStart],e=rowsPrice[pEnd];
  if($("chartStart"))$("chartStart").value=s.date;
  if($("chartEnd"))$("chartEnd").value=e.date;
  if($("rangeInfo"))$("rangeInfo").textContent=`当前区间：${s.date} ~ ${e.date}（${pEnd-pStart+1} 个交易日）`;
}
function updVixUI(){
  if(!rowsVix.length)return;
  const s=rowsVix[vStart],e=rowsVix[vEnd];
  if($("vixStart"))$("vixStart").value=s.date;
  if($("vixEnd"))$("vixEnd").value=e.date;
  if($("vixRangeInfo"))$("vixRangeInfo").textContent=`当前区间：${s.date} ~ ${e.date}（${vEnd-vStart+1} 个交易日）`;
}
function applyPreset(r){
  if(!rowsPrice.length)return;
  if(r==="all"){pStart=0;pEnd=rowsPrice.length-1;}
  else{
    const y=r==="10y"?10:r==="5y"?5:1;
    const cut=new Date(new Date(rowsPrice[rowsPrice.length-1].date+"T00:00:00Z").getTime()-y*365*86400000).toISOString().slice(0,10);
    pStart=nearest(rowsPrice,cut);pEnd=rowsPrice.length-1;
  }
  updPriceUI();renderCharts();
}
function zoomChart(f){
  const T=rowsPrice.length;if(!T)return;
  const cl=pEnd-pStart+1,nl=Math.max(20,Math.min(T,Math.round(cl*f)));
  const c=(pStart+pEnd)/2;let ns=Math.round(c-nl/2),ne=ns+nl-1;
  if(ns<0){ns=0;ne=nl-1;}if(ne>=T){ne=T-1;ns=ne-nl+1;}
  pStart=ns;pEnd=ne;updPriceUI();renderCharts();
}
function onDateInputChange(w){
  if(!rowsPrice.length)return;
  let si=$("chartStart").value?nearest(rowsPrice,$("chartStart").value):pStart;
  let ei=$("chartEnd").value?nearest(rowsPrice,$("chartEnd").value):pEnd;
  if(si>ei){if(w==="start")ei=si;else si=ei;}
  pStart=Math.max(0,Math.min(si,rowsPrice.length-1));
  pEnd=Math.max(pStart,Math.min(ei,rowsPrice.length-1));
  updPriceUI();renderCharts();
}
function applyVixPreset(r){
  if(!rowsVix.length)return;
  if(r==="all"){vStart=0;vEnd=rowsVix.length-1;}
  else{
    const y=r==="10y"?10:r==="5y"?5:1;
    const cut=new Date(new Date(rowsVix[rowsVix.length-1].date+"T00:00:00Z").getTime()-y*365*86400000).toISOString().slice(0,10);
    vStart=nearest(rowsVix,cut);vEnd=rowsVix.length-1;
  }
  updVixUI();renderVixChart();
}
function zoomVix(f){
  const T=rowsVix.length;if(!T)return;
  const cl=vEnd-vStart+1,nl=Math.max(20,Math.min(T,Math.round(cl*f)));
  const c=(vStart+vEnd)/2;let ns=Math.round(c-nl/2),ne=ns+nl-1;
  if(ns<0){ns=0;ne=nl-1;}if(ne>=T){ne=T-1;ns=ne-nl+1;}
  vStart=ns;vEnd=ne;updVixUI();renderVixChart();
}
function onVixDateChange(w){
  if(!rowsVix.length)return;
  let si=$("vixStart").value?nearest(rowsVix,$("vixStart").value):vStart;
  let ei=$("vixEnd").value?nearest(rowsVix,$("vixEnd").value):vEnd;
  if(si>ei){if(w==="start")ei=si;else si=ei;}
  vStart=Math.max(0,Math.min(si,rowsVix.length-1));
  vEnd=Math.max(vStart,Math.min(ei,rowsVix.length-1));
  updVixUI();renderVixChart();
}
function color(el,v){el.className="metric-val "+(v>=0?"red":"green");}
function renderQuality(d){
  const q=d.data_quality||{ok:true,issues:[]};
  if(q.ok)$("warnBanner").style.display="none";
  else{$("warnBanner").style.display="block";$("warnBanner").innerHTML=`<b>⚠️ 数据质量警示</b><br>`+q.issues.map(x=>`• ${x}`).join("<br>");}
}
function renderVixTerm(d){
  const t=d.vix_term||{};
  $("termVix").textContent=t.vix!=null?t.vix.toFixed(1):"--";
  $("termVix3m").textContent=t.vix3m!=null?t.vix3m.toFixed(1):"--";
  $("termSpread").textContent=t.spread!=null?(t.spread>0?"+":"")+t.spread.toFixed(2):"--";
  $("termSpread").className="term-val "+(t.spread==null?"":t.spread>0?"green":"red");
  const b=$("termBadge");b.textContent=t.state||"--";
  b.className="badge "+(t.code==="contango"?"badge-normal":t.code==="backwardation"?"badge-trigger":"badge-wait");
  $("termNote").textContent=t.interpretation||"";
}
function renderMacro(d){
  const m=d.macro||{},tnx=m.tnx||{};
  if(tnx.current!=null){
    $("macroTnx").textContent=`${tnx.current}%`;
    if(tnx.change_30d_bp!=null){
      const sg=tnx.change_30d_bp>0?"+":"";
      $("macroTnxChg").textContent=`30日变化 ${sg}${tnx.change_30d_bp} bp`;
      $("macroTnxChg").className="tag "+(tnx.change_30d_bp>0?"red":"green");
    }
  }
  const f=m.fomc||{};
  if(f.next_date){
    $("macroFomc").textContent=f.next_date;
    $("macroFomcDays").textContent=f.days_until!=null?`还有 ${f.days_until} 天`:"";
  }else $("macroFomc").textContent="日历待更新";
}
function renderSwing(d){
  const sw=d.qqq_swing;
  if(!sw){$("swingStateBadge").textContent="暂无波段数据";return;}
  const b=$("swingStateBadge");b.textContent="当前状态："+sw.state;
  b.className="badge "+(sw.state.includes("回调触发")?"badge-trigger":sw.state.includes("等待重新入场")?"badge-wait":"badge-normal");
  $("swingWeekInfo").textContent=`最近完成周：${sw.current_week_date} | 周收盘 $${sw.current_close} | 20周线 $${sw.ma20} | 30周线 $${sw.ma30}`;
  const ck=sw.checklist||{};
  const it=(lb,ok,ex="")=>`<li><span>${lb}${ex?`（${ex}）`:""}</span><span class="${ok?'ok':'no'}">${ok?"满足":"未满足"}</span></li>`;
  const chg=ck.chg_3w_pct;
  $("callbackChecklist").innerHTML=
    it("第一周收盘低于20周线",ck.week1_below_ma20)+
    it("第二周收盘低于20周线",ck.week2_below_ma20)+
    it("第三周收盘低于20周线",ck.week3_below_ma20)+
    it("三周累计下跌超过5%",chg!=null&&chg<=-5,chg!=null?`${chg}%`:"--")+
    it("回调条件同时成立",ck.trigger_condition_met);
  $("reentryChecklist").innerHTML=
    it("周收盘站上20/30周线",ck.close_above_ma20_ma30)+
    it("重新入场条件满足",ck.reentry_condition_met);
  const dm=sw.drawdown_monitor;
  if(dm.reached_target){
    $("ddMonitorText").innerHTML=`当前回撤 <b class="red">${dm.current_drawdown_pct}%</b>，已触及/超过 25% 最大回撤目标。`;
    $("ddProgress").style.width="100%";
  }else{
    $("ddMonitorText").innerHTML=`当前回撤 <b>${dm.current_drawdown_pct}%</b>；距 -25% 目标还差 <b>${dm.gap_to_target_pct_points} 个百分点</b>；目标价 $${dm.target_price}，还需再跌 <b>${Math.abs(dm.further_drop_needed_pct).toFixed(2)}%</b>。`;
    $("ddProgress").style.width=Math.min(100,Math.max(0,Math.abs(dm.current_drawdown_pct)/25*100)).toFixed(1)+"%";
  }
  const list=sw.signals||[];
  $("signalList").innerHTML=list.length?list.slice().reverse().map(s=>{
    const cl=s.type==="回调触发"?"signal-type-trigger":"signal-type-reentry";
    return `<div class="signal-item"><span class="${cl}">${s.type}</span> · ${s.date} · $${s.price}<div class="tag">${s.detail||""}</div></div>`;
  }).join(""):"暂无触发记录";
}
function render(d){
  appData=d;
  renderQuality(d);renderVixTerm(d);renderMacro(d);
  $("updated").textContent="更新："+d.updated_at;
  $("cnnVal").textContent=d.cnn;
  $("cnnState").innerHTML=STATE[d.level]+"（综合档位）"+(d.cnn_status==="fallback"?" <span class='fallback-text'>（兜底值）</span>":"");
  const vw=d.vix_status==="fallback",xw=d.vxn_status==="fallback";
  $("vixVxn").innerHTML=`<span class="${vw?'fallback-text':''}">${d.vix}</span> / <span class="${xw?'fallback-text':'orange'}">${d.vxn}</span>`+(vw||xw?` <span class="fallback-text" style="font-size:12px">（含兜底）</span>`:"");
  $("coeff").textContent=`当前档位：${d.state} · 观察系数：${d.coefficient}倍`;
  $("qqqBrief").textContent=`QQQ 年线 ${d.qqq.ma_dev_pct}% | 回撤 ${d.qqq.drawdown_pct}%`;
  document.querySelectorAll("#gradeBody tr").forEach(tr=>tr.classList.toggle("active",Number(tr.dataset.lv)===d.level));
  const q=d.qqq,v=d.voo;
  $("qqqPrice").innerHTML=`$${q.price} <small class="${q.change_pct>=0?'red':'green'}">${q.change_pct>=0?'+':''}${q.change_pct}%</small>`;
  $("qqqMa").textContent=q.ma_dev_pct+"%";color($("qqqMa"),q.ma_dev_pct);
  $("qqqMaTag").textContent=Math.abs(q.ma_dev_pct)<3?"贴近200日均线震荡":"偏离200日均线";
  $("qqqDd").textContent=q.drawdown_pct+"%";$("qqqDd").className="metric-val green";
  const qa=Math.abs(q.drawdown_pct);$("qqqDdTag").textContent=qa<10?"常规回调区 (0~10%)":qa<20?"中度回撤区 (10%~20%)":"深度回撤区";
  $("qqqPe").textContent=`${q.pe}x · ${q.percentile}%`;
  const qf=q.pe_source==="config_fallback";
  $("qqqPeTag").innerHTML=`<span class="${qf?'fallback-text':'blue'}">${q.label} · ${PE_SRC[q.pe_source]||""}${qf?"（兜底）":""}</span>`;
  $("qqqBar").style.width=q.percentile+"%";
  $("vooPrice").innerHTML=`$${v.price} <small class="${v.change_pct>=0?'red':'green'}">${v.change_pct>=0?'+':''}${v.change_pct}%</small>`;
  $("vooMa").textContent=v.ma_dev_pct+"%";color($("vooMa"),v.ma_dev_pct);
  $("vooMaTag").textContent=Math.abs(v.ma_dev_pct)<3?"贴近200日均线震荡":"偏离200日均线";
  $("vooDd").textContent=v.drawdown_pct+"%";$("vooDd").className="metric-val green";
  const va=Math.abs(v.drawdown_pct);$("vooDdTag").textContent=va<10?"常规回调区 (0~10%)":va<20?"中度回撤区 (10%~20%)":"深度回撤区";
  $("vooPe").textContent=`${v.pe}x · ${v.percentile}%`;
  const vf=v.pe_source==="config_fallback";
  $("vooPeTag").innerHTML=`<span class="${vf?'fallback-text':'blue'}">${v.label} · ${PE_SRC[v.pe_source]||""}${vf?"（兜底）":""}</span>`;
  $("vooBar").style.width=v.percentile+"%";
  renderSwing(d);
}
function ttmStat(key,cur){
  const cut=new Date(Date.now()-3650*86400000).toISOString().slice(0,10);
  const vs=rowsTtm.filter(r=>r.date>=cut&&r[key]&&!isNaN(parseFloat(r[key]))).map(r=>parseFloat(r[key]));
  let c=cur;
  if(c==null&&vs.length)c=vs[vs.length-1];
  let pct=null;
  if(c!=null&&vs.length>=30)pct=Math.round(vs.filter(x=>x<=c).length/vs.length*1000)/10;
  return{cur:c,pct,count:vs.length};
}
function renderValuation(d){
  $("peBasisNote").textContent=`口径：${d.pe_basis||"指数远期PE"}；分位：${d.percentile_basis||"同口径10年历史分位"}`;
  const q=d.qqq,v=d.voo;
  const ln=(n,x)=>`${n}：<b>${x.pe}x</b> · 10年分位 <b>${x.percentile}%</b> · ${x.label}<span class="tag">（PE：${PE_SRC[x.pe_source]||x.pe_source}；分位：${PCT_SRC[x.percentile_source]||x.percentile_source}，历史 ${x.history_count||0} 条）</span>`;
  $("valuationBox").innerHTML=`<div class="valuation-line">${ln("QQQ",q)}</div><div class="valuation-line">${ln("VOO",v)}</div>`;
  const vst=ttmStat("voo_pe_ttm",v.pe_ttm),qst=ttmStat("qqq_pe_ttm",q.pe_ttm);
  const fmt=(s,src)=>`${s.cur!=null?`<b>${s.cur}x</b>`:"--"} <span class="tag">（${s.pct!=null?`10年分位 ${s.pct}%`:`样本不足 ${s.count} 条`}，${src}）</span>`;
  $("ttmBox").innerHTML=`<b>ETF PE TTM</b><br>VOO：${fmt(vst,TTM_SRC[v.pe_ttm_source]||"月度/每日")}　|　QQQ：${fmt(qst,TTM_SRC[q.pe_ttm_source]||"每日")}`;
  $("peTtmNote").textContent=`VOO：近10年月度回填 + 每日更新；QQQ：每日积累。样本≥30条才计算10年分位。当前样本 VOO ${vst.count} / QQQ ${qst.count}。`;
}
function fp(v){return v==null||isNaN(v)?"--":Number(v).toFixed(2)+"%";}
function renderStats(s){
  const st=(appData.stats||{})[s.toUpperCase()]||{};
  const it=[["当前回撤",fp(st.current_drawdown)],["近1年最大回撤",fp(st.max_drawdown_1y)],["近10年最大回撤",fp(st.max_drawdown_10y)],["10年平均回撤",fp(st.avg_drawdown_10y)],["≤-10%天数占比",st.pct_days_below_10!=null?st.pct_days_below_10+"%":"--"]];
  $("ddStats").innerHTML=it.map(([k,v])=>`<div class="stat-item">${k}<b>${v}</b></div>`).join("");
}
function renderCharts(){
  if(!rowsPrice.length){empty(cPrice,"历史走势数据生成中...");empty(cDD,"");return;}
  pEnd=Math.min(pEnd,rowsPrice.length-1);
  pStart=Math.max(0,Math.min(pStart,pEnd));
  const sl=rowsPrice.slice(pStart,pEnd+1),k=sym;
  draw(cPrice,[
    {color:"#2563eb",data:sl.map(r=>({x:r.date,y:parseFloat(r[k+"_close"])}))},
    {color:"#f59e0b",data:sl.map(r=>({x:r.date,y:parseFloat(r[k+"_ma200"])}))}
  ],{});
  draw(cDD,[
    {color:"#dc2626",data:sl.map(r=>({x:r.date,y:parseFloat(r[k+"_drawdown"])}))}
  ],{zero:true,hLines:[{y:-25,color:"#991b1b",label:"-25%目标"}]});
}
function renderWeeklyChart(){
  if(!rowsWeekly.length){empty(cWeekly,"周线数据生成中...");return;}
  const ur=rowsWeekly.length>300?rowsWeekly.filter((_,i)=>i%Math.ceil(rowsWeekly.length/300)===0||i===rowsWeekly.length-1):rowsWeekly;
  const mp={};ur.forEach((r,i)=>mp[r.date]=i);
  const sig=(appData.qqq_swing?.signals||[]),mk=[];
  sig.forEach(s=>{
    let ix=mp[s.date];
    if(ix==null){
      const t=new Date(s.date+"T00:00:00Z").getTime();
      let b=-1,bd=Infinity;
      ur.forEach((r,i)=>{const d=Math.abs(new Date(r.date+"T00:00:00Z")-t);if(d<bd){bd=d;b=i;}});
      if(bd<=7*86400000)ix=b;
    }
    if(ix!=null)mk.push({index:ix,y:parseFloat(ur[ix].close),color:s.type==="回调触发"?"#dc2626":"#16a34a"});
  });
  draw(cWeekly,[
    {color:"#2563eb",data:ur.map(r=>({x:r.date,y:parseFloat(r.close)}))},
    {color:"#f59e0b",data:ur.map(r=>({x:r.date,y:parseFloat(r.ma20)}))},
    {color:"#7c3aed",data:ur.map(r=>({x:r.date,y:parseFloat(r.ma30)}))}
  ],{markers:mk});
}
function renderVixChart(){
  if(!rowsVix.length){empty(cVix,"VIX历史数据生成中...");return;}
  vEnd=Math.min(vEnd,rowsVix.length-1);
  vStart=Math.max(0,Math.min(vStart,vEnd));
  const sl=rowsVix.slice(vStart,vEnd+1);
  const vs=sl.map(r=>parseFloat(r.vix)).filter(x=>!isNaN(x));
  if(!vs.length){empty(cVix,"暂无VIX数据");return;}
  const ym=Math.max(60,Math.max(...vs)*1.05);
  draw(cVix,[{color:"#2563eb",data:sl.map(r=>({x:r.date,y:parseFloat(r.vix)}))}],{
    yRange:[0,ym],
    bands:[
      {lo:0,hi:12,color:"rgba(22,163,74,.10)"},
      {lo:12,hi:20,color:"rgba(22,163,74,.05)"},
      {lo:20,hi:25,color:"rgba(245,158,11,.08)"},
      {lo:25,hi:30,color:"rgba(249,115,22,.10)"},
      {lo:30,hi:40,color:"rgba(220,38,38,.10)"},
      {lo:40,hi:ym,color:"rgba(153,27,27,.12)"}
    ],
    hLines:[
      {y:12,color:"#16a34a",label:"12"},{y:20,color:"#16a34a",label:"20"},
      {y:25,color:"#f59e0b",label:"25"},{y:30,color:"#dc2626",label:"30"},{y:40,color:"#991b1b",label:"40"}
    ]
  });
}
function renderMacroChart(){
  if(!rowsMacro.length){empty(cMacro,"10Y美债历史生成中...");return;}
  draw(cMacro,[{color:"#2563eb",data:rowsMacro.map(r=>({x:r.date,y:parseFloat(r.tnx)}))}],{});
}
function renderPEChart(){
  const s=sym.toUpperCase(),h=peHist[s]||{};
  let sr=(h.series||[]).map(p=>({x:p.date,y:parseFloat(p.pe)}));
  if(sr.length<2)sr=rowsHist.filter(r=>!isNaN(parseFloat(r[sym+"_pe"]))).map(r=>({x:r.date,y:parseFloat(r[sym+"_pe"])}));
  if(sr.length<2){empty(cPe,"估值历史积累中");return;}
  const hl=[];
  if(h.min!=null)hl.push({y:h.min,color:"#16a34a",label:"10年最低"});
  if(h.median!=null)hl.push({y:h.median,color:"#6b7280",label:"10年中位"});
  if(h.max!=null)hl.push({y:h.max,color:"#dc2626",label:"10年最高"});
  const bd=[];
  if(h.min!=null&&h.median!=null)bd.push({lo:h.min,hi:h.median,color:"rgba(22,163,74,.06)"});
  if(h.median!=null&&h.max!=null)bd.push({lo:h.median,hi:h.max,color:"rgba(220,38,38,.05)"});
  draw(cPe,[{color:"#7c3aed",data:sr}],{hLines:hl,bands:bd});
}
function renderPeTtmChart(){
  const cut=new Date(Date.now()-3650*86400000).toISOString().slice(0,10);
  const r=rowsTtm.filter(x=>x.date>=cut&&(x.qqq_pe_ttm||x.voo_pe_ttm));
  if(r.length<2){empty(cTtm,"PE TTM 历史积累中");return;}
  draw(cTtm,[
    {color:"#2563eb",data:r.map(x=>({x:x.date,y:parseFloat(x.voo_pe_ttm)}))},
    {color:"#7c3aed",data:r.map(x=>({x:x.date,y:parseFloat(x.qqq_pe_ttm)}))}
  ],{});
}
function switchSym(s){
  sym=s;
  $("btnQQQ").classList.toggle("active",s==="qqq");
  $("btnVOO").classList.toggle("active",s==="voo");
  renderCharts();renderStats(s);renderPEChart();
}
function renderAll(d,h,p,w,pe,v,m,ttm){
  appData=d;rowsHist=h;rowsPrice=p;rowsWeekly=w;peHist=pe||{};rowsVix=v;rowsMacro=m;rowsTtm=ttm;
  if(p.length){
    pStart=0;pEnd=p.length-1;
    const mn=p[0].date,mx=p[p.length-1].date;
    if($("chartStart")){$("chartStart").min=mn;$("chartStart").max=mx;}
    if($("chartEnd")){$("chartEnd").min=mn;$("chartEnd").max=mx;}
  }
  if(v.length){
    vStart=0;vEnd=v.length-1;
    const mn=v[0].date,mx=v[v.length-1].date;
    if($("vixStart")){$("vixStart").min=mn;$("vixStart").max=mx;}
    if($("vixEnd")){$("vixEnd").min=mn;$("vixEnd").max=mx;}
    const cut=new Date(new Date(mx+"T00:00:00Z").getTime()-5*365*86400000).toISOString().slice(0,10);
    vStart=nearest(v,cut);
  }
  render(d);renderValuation(d);updPriceUI();updVixUI();
  renderCharts();renderStats(sym);renderWeeklyChart();renderPEChart();renderVixChart();renderMacroChart();renderPeTtmChart();
}
window.addEventListener("load",()=>{
  cPrice=$("priceChart");cDD=$("ddChart");cPe=$("peChart");cWeekly=$("weeklyChart");
  cVix=$("vixChart");cMacro=$("macroChart");cTtm=$("peTtmChart");
  bindPanZoom(cPrice,()=>rowsPrice,()=>[pStart,pEnd],(a,b)=>{pStart=a;pEnd=b;},renderCharts,updPriceUI);
  bindPanZoom(cDD,()=>rowsPrice,()=>[pStart,pEnd],(a,b)=>{pStart=a;pEnd=b;},renderCharts,updPriceUI);
  bindPanZoom(cVix,()=>rowsVix,()=>[vStart,vEnd],(a,b)=>{vStart=a;vEnd=b;},renderVixChart,updVixUI);
  Promise.all([
    fetch("./data/data.json?t="+Date.now()).then(r=>r.json()),
    fetch("./data/history.csv?t="+Date.now()).then(r=>r.text()).catch(()=>""),
    fetch("./data/price_history.csv?t="+Date.now()).then(r=>r.text()).catch(()=>""),
    fetch("./data/qqq_weekly.csv?t="+Date.now()).then(r=>r.text()).catch(()=>""),
    fetch("./data/pe_history.json?t="+Date.now()).then(r=>r.json()).catch(()=>({})),
    fetch("./data/vix_history.csv?t="+Date.now()).then(r=>r.text()).catch(()=>""),
    fetch("./data/macro_history.csv?t="+Date.now()).then(r=>r.text()).catch(()=>""),
    fetch("./data/pe_ttm_history.csv?t="+Date.now()).then(r=>r.text()).catch(()=>"")
  ]).then(([d,h,p,w,pe,v,m,ttm])=>{
    renderAll(d,csv(h),csv(p),csv(w),pe,csv(v),csv(m),csv(ttm));
  }).catch(e=>{$("updated").textContent="数据加载失败";console.error(e);});
  window.addEventListener("resize",()=>{
    clearTimeout(window._rt);
    window._rt=setTimeout(()=>{renderCharts();renderWeeklyChart();renderPEChart();renderVixChart();renderMacroChart();renderPeTtmChart();},200);
  });
});
