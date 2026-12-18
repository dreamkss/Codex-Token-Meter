// The live panel accepts a single same-origin operation. Exported files stay offline.
function attachRefresh(view, applySnapshot) {
 const live=location.protocol==='http:'&&location.hostname==='127.0.0.1'&&
   /^\/[A-Za-z0-9_-]{43}\/[^/]+$/.test(location.pathname);
 const btn=$('refresh'), label=$('refreshLabel'), status=$('refreshStatus');
 const interval=15*60*1000;
 let busy=false, last=0, timeout,timer;
 const say=(s,failed=false)=>{
   status.hidden=false;status.textContent=s;status.classList.toggle('failure',failed);
   clearTimeout(timeout);
   if(!failed)timeout=setTimeout(()=>status.hidden=true,2800);
 };
 if(!live){
   label.textContent='重读快照';
   btn.title='重读最新文件。在 Codex 中说「打开刻度侧栏」可直接重新统计。';
   btn.onclick=()=>location.reload();
   return;
 }
 const refresh=async manual=>{
   if(busy||(!manual&&(document.hidden||Date.now()-last<interval||document.querySelector('dialog[open]'))))return;
   busy=true;btn.disabled=true;btn.setAttribute('aria-busy','true');
   if(manual)label.textContent='更新中…';
   const abort=new AbortController(),timeoutId=setTimeout(()=>abort.abort(),30000);
   try{
     const r=await fetch('./refresh/'+view,{method:'POST',headers:{'X-Meter-Refresh':manual?'manual':'timer'},
       mode:'same-origin',credentials:'omit',cache:'no-store',redirect:'error',signal:abort.signal});
     if(!r.ok)throw Error('refresh');
     const next=await r.json();
     if(next.asOf!==data.asOf||manual)applySnapshot(next);
     last=Date.now();
     if(manual)say('用量已更新 · '+next.asOf.slice(11,19));
     else if(status.classList.contains('failure'))status.hidden=true;
   }catch{
     say('更新未完成，已保留原数据。可重试或在 Codex 说「打开刻度侧栏」。',true);
   }finally{
     clearTimeout(timeoutId);busy=false;btn.disabled=false;
     btn.removeAttribute('aria-busy');label.textContent='立即刷新';
     clearTimeout(timer);timer=setTimeout(tick,interval);
   }
 };
 btn.onclick=()=>refresh(true);
 btn.title='现在重新统计本机用量';
 function tick(){timer=setTimeout(tick,interval);refresh(false)}
 document.addEventListener('visibilitychange',()=>refresh(false));
 refresh(false);
}
