// Local synthetic shell and counters only. Never drive a live ChatGPT session.
const {chromium}=require('playwright'),fs=require('node:fs'),assert=require('node:assert/strict');
const js=fs.readFileSync('desktop/surface.js','utf8').replace('/*STYLE*/',()=>JSON.stringify(fs.readFileSync('desktop/surface.css','utf8'))).replace("mode:'closed'","mode:'open'");
const x={sessions:8,input:2667512,cached:2320876,output:41238,reasoning:29510,total:2708750,excluding_cache:387874,api_usd:8.76,unpriced_tokens:0};
const fake={period:'today',group:'model',page:0,count:1,asOf:'2026-12-14T20:11:12-05:00',first:'2026-12-14',last:'2026-12-14',priceDate:'2026-12-13',warnings:[],total:x,rows:[{...x,name:'gpt-6.2-astra'}],bars:Array.from({length:24},(_,i)=>[String(i).padStart(2,'0')+':00',[22,7,0,0,0,0,0,47,56,98,79,40,10,10,67,91,43,120,85,46,14,0,0,0][i]*1900,i*3])};
(async()=>{
const browser=await chromium.launch({executablePath:process.env.CHROME_BIN,headless:true});
try{
 const page=await browser.newPage({viewport:{width:1500,height:925},offline:true});
 const errors=[];page.on('pageerror',e=>errors.push(e.message));
 page.setDefaultTimeout(3000);
 await page.setContent('<html class="dark" data-dream-skin="1"><style>body{margin:0;background:#10111b;color:white;font:14px system-ui;display:flex}aside{width:235px;padding:12px}button{font:inherit;display:block;background:transparent;padding:6px 8px;color:inherit;border:0}aside button{width:100%;text-align:left;border-radius:7px}.line{display:flex;align-items:center;gap:10px}main{flex:1;height:100vh}</style><body><aside class="app-shell-left-panel"><div class="gap-nav-row-gap"><button>Plugins</button><button><div class="line">Finances</div></button><button>More</button></div></aside><main data-app-shell-main-surface hidden></main><main data-app-shell-main-surface><textarea>draft</textarea></main></body></html>');
 const art=process.env.METER_WALLPAPER;
 const backdrop=art?'linear-gradient(#0008,#0008),url(data:image/jpeg;base64,'+fs.readFileSync(art).toString('base64')+') center/cover':'linear-gradient(130deg,#102036,#364468)';
 await page.evaluate(backdrop=>{
   const root=document.documentElement;
   root.dataset.dreamSkin='active';root.dataset.dreamAppearance='sidebar wallpaper';root.dataset.dreamTaskMode='ambient';
   document.body.style.background=backdrop;
   const m=document.querySelector('main:not([hidden])');
   const page=document.createElement('div');page.style.display='contents';page.dataset.appShellPageSurface='';
   m.before(page);
   page.innerHTML='<header data-app-shell-titlebar style="position:fixed;left:300px;top:8px">Test header</header>';
   page.append(m);
   m.insertAdjacentHTML('beforeend','<div class="messaging-root messaging-embedded"><div class="workspace"><main class="thread-pane"><div class="messaging-root messaging-embedded"><div class="thread-pane"><article data-dot-message style="background-color:rgb(23, 24, 25)">card</article></div></div></main></div></div><div class="thread-pane other">other</div>');
   const sheet=new CSSStyleSheet();
   sheet.replaceSync('.messaging-embedded,.thread-pane{background:#181818} main[data-app-shell-main-surface]{overflow:hidden}');
   document.adoptedStyleSheets.push(sheet);
 },backdrop);
 await page.evaluate(()=>{
   const nativeTimeout=window.setTimeout.bind(window);
   window.setTimeout=(cb,ms,...args)=>{
     if(ms===900000)window.refreshDue=cb;
     return nativeTimeout(cb,ms,...args)
   };
 });
 const checkPaint=()=>page.evaluate(()=>[...document.querySelectorAll('.messaging-root,.thread-pane,article')].map(e=>getComputedStyle(e).backgroundColor));
 const before=await checkPaint();
 const probeScript=fs.readFileSync('desktop/compat_probe.js','utf8');
 const probe=()=>page.evaluate(probeScript);
 await page.evaluate(()=>delete document.documentElement.dataset.dreamSkin);
 assert.deepEqual(await probe(),{window:'unskinned'});
 await page.evaluate(()=>document.querySelector('aside').style.display='none');
 assert.deepEqual(await probe(),{window:'layout-changed'});
 await page.evaluate(()=>{
   document.querySelector('aside').style.display='';
   document.documentElement.dataset.dreamSkin='active';
 });
 assert.deepEqual(await probe(),{window:'ok',wallpaper:'static',navigation:'missing',dot:'opaque',meterPage:'closed'});
 assert.ok(await page.evaluate(js));
 assert.deepEqual(await probe(),{window:'ok',wallpaper:'static',navigation:'ok',dot:'ok',meterPage:'closed'});
 await page.emulateMedia({reducedMotion:'reduce'});
 assert.equal((await probe()).wallpaper,'reduced');
 await page.emulateMedia({reducedMotion:'no-preference'});
 await page.evaluate(()=>document.querySelector('aside').style.display='none');
 assert.equal((await probe()).navigation,'collapsed');
 await page.evaluate(()=>document.querySelector('aside').style.display='');
 const clear='rgba(0, 0, 0, 0)';
 assert.deepEqual(await checkPaint(),[clear,clear,clear,clear,'rgb(23, 24, 25)','rgb(24, 24, 24)']);
 await page.evaluate(()=>document.documentElement.dataset.dreamTaskMode='off');
 assert.deepEqual(await checkPaint(),before);
 await page.evaluate(()=>document.documentElement.dataset.dreamTaskMode='ambient');
 const state=()=>page.evaluate(()=>localMeter.status()),read=()=>page.evaluate(()=>localMeter.next());
 const send=async data=>page.evaluate(data=>localMeter.display(data),data);
 const item=page.locator('#local-codex-meter');
 assert.ok((await state()).inPlace);
 await item.click();const initial=await read();assert.equal(initial.kind,'refresh');assert.equal(initial.automatic,true);await send(fake);
 const opacities=()=>page.evaluate(()=>[...document.querySelectorAll('header[data-app-shell-titlebar],main[data-app-shell-main-surface]:not([hidden]),aside')].map(e=>getComputedStyle(e).opacity));
 assert.deepEqual(await opacities(),['1','0','0']);
 assert.ok((await state()).wallpaper && (await state()).masked);
 assert.deepEqual(await probe(),{window:'ok',wallpaper:'static',navigation:'ok',dot:'ok',meterPage:'ok'});
 assert.match(await page.locator('.frame').evaluate(e=>getComputedStyle(e).backgroundImage),/gradient/);
 assert.equal(await page.locator('#total').textContent(),'2,708,750');
 const profile='example@high';
 const g={key:profile,label:'测试模型 · 高 (high)',caption:'暂无成绩',status:'建立基准中 · 0/5',
   reference:'使用同一设置完成 5 次新会话测验后开始比较。',today:'今天暂无基准建立后的新会话成绩',threshold:'',errors:'',
   dimensions:['编程与纠错','逻辑推理','数学建模','长上下文','指令遵循','提取与记忆'].map((name,i)=>({name,n:[6,4,3,3,2,2][i],weight:[30,20,15,15,10,10][i]})),history:[]};
 const quality={...fake,signals:[{title:'主会话 …abcd1234 · 12-14 21:00',summary:'模型 A · 推理档位 高 · 最近输入 8,000 / 窗口 100,000',changes:['12-14 20:11  最近一次上下文压缩']}],bench:{groups:[g]}};
 await send(quality);
 await page.locator('.quality > summary').click();
 assert.match(await page.locator('#signalList').innerText(),/压缩/);
 assert.equal(await page.locator('.dimRow').count(),6);
 assert.ok(await page.locator('#grade').isDisabled());
 await page.evaluate(()=>window.refreshDue());
 const auto=await read();assert.equal(auto.kind,'refresh');assert.equal(auto.automatic,true);
 await send(quality);
 await page.locator('#makeQuiz').click();
 assert.deepEqual(await read(),{kind:'paper',profile,previous:null,mode:'fresh'});
 g.pending={id:'K0123456789',prompt:'Synthetic prompt',mode:'fresh'};
 await send({action:'paper',bench:quality.bench});
 await page.locator('#copyQuiz').click();
 assert.equal(await page.locator('#quiz').inputValue(),'Synthetic prompt');
 const reply=g.pending.id+'|1'.repeat(20);
 await page.locator('#reply').fill(reply);
 await send(quality);
 assert.equal(await page.locator('#reply').inputValue(),reply);
 await page.locator('#grade').click();
 assert.deepEqual(await read(),{kind:'grade',profile,reply});
 await send({action:'grade',problem:'卷号不符'});
 assert.equal(await page.locator('#reply').inputValue(),reply);
 await page.locator('#grade').click();await read();
 Object.assign(g,{pending:null,status:'连续 2 次偏低 · 建议复测',alert:true,streak:2,
   caption:'新会话 · 75 / 100 · 较基准 -15.0 分',current:75,delta:-15,errors:'错题 1、2、4、5、6',
   reference:'基准均分 90.0 · 标准差 5.0 · 均值的近似 95% 置信区间 83.8–96.2',
   today:'今天 2 次新会话均分 77.5 · 较基准 -12.5 分',threshold:'新会话分数 ≤ 80.0 计为偏低。连续 2 次才提示。',
   history:[95,85,85,95,90,80,75].map((score,i)=>({at:'12-14 21:00',score,kind:i<5?'基准':'新会话'})),
   dimensions:g.dimensions.map((d,i)=>({...d,baseline:i?100:66.7,hits:i?d.n:1}))});
 await send({action:'grade',bench:quality.bench});
 assert.equal(await page.locator('#reply').inputValue(),'');
 assert.match(await page.locator('#testTitle').textContent(),/75 \/ 100/);
 assert.equal(await page.locator('.dimMark').count(),6);
 assert.match(await page.locator('#signalHint').textContent(),/连续 2/);
 assert.equal(await page.locator('.scorePoint').count(),7);
 await page.locator('.quality').evaluate(e=>e.scrollIntoView({block:'start'}));
 await page.screenshot({path:'.work/bench-view.png'});
 await page.setViewportSize({width:690,height:810});await page.waitForTimeout(100);
 assert.ok((await state()).fits);await page.setViewportSize({width:1500,height:925});
 await page.locator('.quality > summary').click();
 assert.ok((await state()).fits);
 await page.screenshot({path:'.work/main-view.png'});
 await page.locator('#toggle').click();
 await page.locator('#group [data-key=project]').click();
 assert.equal((await read()).group,'project');
 await send({...fake,group:'project',rows:[{...x,name:'<img onerror=alert()>'}]});
 assert.equal(await page.locator('td img').count(),0);
 await page.locator('#period [data-key="7d"]').click();
 assert.equal((await read()).period,'7d');
 await page.locator('#refresh').click();const manual=await read();assert.equal(manual.kind,'refresh');assert.equal(manual.automatic,false);
 await send({...fake,period:'7d',group:'project'});
 await page.setViewportSize({width:690,height:810});await page.waitForTimeout(150);assert.ok((await state()).fits);
 await page.keyboard.press('Escape');
 assert.equal((await read()),'closed');assert.equal((await state()).opened,false);
 assert.deepEqual(await opacities(),['1','1','1']);
 assert.equal(await page.locator('textarea').inputValue(),'draft');
 assert.equal(await page.locator('textarea').evaluate(e=>e.closest('main').inert),false);
 await item.click();await read();await page.locator('aside button').first().click();assert.equal((await read()),'closed');
 await page.evaluate(()=>document.getElementById('local-codex-meter').remove());
 await item.waitFor();
 await item.click();await read();
 await page.evaluate(()=>localMeter.remove());
 assert.deepEqual(await opacities(),['1','1','1']);
 assert.deepEqual(await checkPaint(),before);
 assert.equal(await page.evaluate(()=>document.adoptedStyleSheets.length),1);
 assert.equal(await item.count(),0);assert.deepEqual(errors,[]);
 console.log('PASS navigation, chart, data, refresh, filters, width, escape, draft, reinsertion, removal');
}finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
