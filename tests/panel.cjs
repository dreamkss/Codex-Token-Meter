// Browser integration with a private, short-lived panel and synthetic logs only.
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const {spawn}=require('node:child_process');
const {setTimeout:delay}=require('node:timers/promises');
const fs=require('node:fs');
const path=require('node:path');
const root=path.resolve(__dirname,'..');
const script=path.join(root,'plugins/codex-token-meter/skills/codex-usage/scripts/panel.py');

function session(home,id,model,source='cli'){
  const counts={input_tokens:100000,cached_input_tokens:80000,cache_write_input_tokens:5000,
    output_tokens:2000,reasoning_output_tokens:1500,total_tokens:102000};
  const rows=[
    {type:'session_meta',payload:{id,cwd:'/test/project',source}},
    {type:'turn_context',payload:{model}},
    {type:'event_msg',timestamp:new Date().toISOString(),payload:{type:'token_count',
      info:{last_token_usage:counts,total_token_usage:counts}}}
  ];
  fs.writeFileSync(path.join(home,'sessions',id+'.jsonl'),rows.map(r=>JSON.stringify(r)).join('\n')+'\n');
}

async function check(page,origin,base,home){
  const errors=[];
  page.setDefaultTimeout(6000);
  page.on('pageerror',error=>errors.push(error.message));
  await page.route('**/*',route=>{
    if(new URL(route.request().url()).origin===origin)return route.continue();
    errors.push('Unexpected external request');
    return route.abort();
  });
  const sidebar=base+encodeURIComponent('用量侧栏.html');
  const dashboard=base+encodeURIComponent('用量看板.html');
  const input=selector=>page.locator(selector);
  const text=selector=>input(selector).textContent();
  const tokens=async selector=>Number((await text(selector)).replaceAll(',',''));
  const amount=async (selector,expected)=>{
    const value=await text(selector);
    assert.match(value,/\$|USD/);
    assert.equal(Number(Number(value.match(/[\d.]+/)[0]).toFixed(2)),expected);
  };
  let loads=0;
  page.on('load',()=>loads++);
  async function refresh(view,action,trigger){
    const before=loads;
    const [response]=await Promise.all([
      page.waitForResponse(r=>r.url()===base+'refresh/'+view&&r.request().method()==='POST'
        &&r.request().headers()['x-meter-refresh']===action),
      trigger()
    ]);
    assert.equal(response.status(),200);
    await response.finished();
    assert.equal(loads,before,'refresh must update in place');
  }
  // The panel must never serve its directory, cache, or another origin's refresh.
  for(const url of [origin+'/ping',base+'usage.cache',base+'.meter-panel.json',base+'refresh/sidebar']){
    assert.equal((await page.request.get(url)).status(),404);
  }
  for(const headers of [{Origin:origin},{Origin:'null','X-Meter-Refresh':'manual'}]){
    assert.equal((await page.request.post(base+'refresh/sidebar',{headers})).status(),403);
  }
  await page.clock.install();
  assert.equal((await page.goto(sidebar)).status(),200);
  assert.equal(await tokens('#total'),204000);
  await amount('#cost',.28);
  assert.match(await text('#unpriced'),/102,000/);
  assert.equal(await input('#dashboard').evaluate(a=>a.href),dashboard);
  assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=300),'sidebar overflow');
  const all=input('#periods button[data-period="all"]');
  await all.click();
  session(home,'new-sol','gpt-6.2-sol');
  await refresh('sidebar','manual',()=>input('#refresh').click());
  await page.waitForFunction(()=>document.getElementById('total').textContent==='306,000');
  assert.equal(await tokens('#total'),306000);
  await amount('#cost',.35);
  assert.equal(await all.getAttribute('aria-pressed'),'true');
  let timers=0;
  page.on('request',req=>{if(req.headers()['x-meter-refresh']==='timer')timers++});
  await page.clock.fastForward(14*60*1000);
  assert.equal(timers,0,'no automatic refresh before 15 minutes');
  await refresh('sidebar','timer',()=>page.clock.fastForward(61000));
  assert.equal(timers,1);
  assert.equal(await all.getAttribute('aria-pressed'),'true');

  await page.setViewportSize({width:1240,height:940});
  await Promise.all([page.waitForURL(dashboard),input('#dashboard').click()]);
  await input('#card-all').click();
  await input('#source').selectOption('primary');
  assert.equal(await tokens('#chosen'),204000);
  await amount('#priceUSD',.35);
  session(home,'new-astra','gpt-6.2-astra');
  await refresh('dashboard','manual',()=>input('#refresh').click());
  await page.waitForFunction(()=>document.getElementById('chosen').textContent==='306,000');
  assert.equal(await input('#source').inputValue(),'primary');
  assert.equal(await input('#card-all').getAttribute('aria-pressed'),'true');
  await amount('#priceUSD',.63);
  assert.deepEqual(errors,[]);
  console.log('OK private panel, 300px, price coverage, manual refresh, timer, dashboard filters');
}

(async()=>{
  const work=path.join(root,'.work');
  fs.mkdirSync(work,{recursive:true,mode:0o700});
  const dir=fs.mkdtempSync(path.join(work,'panel-test-'));
  const home=path.join(dir,'home'),out=path.join(dir,'reports');
  const state=path.join(out,'.meter-panel.json');
  let browser,proc,done;
  try{
    fs.mkdirSync(path.join(home,'sessions'),{recursive:true});
    session(home,'main','gpt-6.2-astra');
    session(home,'agent','unknown-test-model','subagent');
    proc=spawn('python3',['-B',script,'--serve','--dir',out,'--tz','UTC'],{
      cwd:dir,env:{...process.env,HOME:dir,CODEX_HOME:home},stdio:['ignore','ignore','inherit']
    });
    done=new Promise(resolve=>{
      proc.once('error',resolve);
      proc.once('exit',code=>resolve(new Error('panel exited with status '+code)));
    });
    for(let i=0;i<200&&!fs.existsSync(state);i++){
      const failure=await Promise.race([delay(50),done]);
      if(failure)throw failure;
    }
    assert.ok(fs.existsSync(state),'temporary panel failed to start');
    const {port,key}=JSON.parse(fs.readFileSync(state,'utf8'));
    assert.ok(Number.isInteger(port)&&port>1023&&port<=65535);
    assert.match(key,/^[\w-]{43}$/);
    const origin='http://127.0.0.1:'+port;
    browser=await chromium.launch({executablePath:process.env.CHROME_BIN,headless:true});
    const page=await browser.newPage({viewport:{width:300,height:920},serviceWorkers:'block'});
    await check(page,origin,origin+'/'+key+'/',home);
  }finally{
    if(proc){
      proc.kill();
      await done;
    }
    try{await browser?.close()}finally{fs.rmSync(dir,{recursive:true,force:true})}
  }
})().catch(error=>{console.error(error);process.exitCode=1});
