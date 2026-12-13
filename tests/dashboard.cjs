const {chromium}=require("playwright");
const {pathToFileURL}=require('node:url');
const path=require('node:path'), fs=require('node:fs'),assert=require('node:assert/strict');
const report=path.resolve(process.argv[2]||'.work/report.html');
const out=path.resolve(process.argv[3]||'.work');
const number=s=>Number(s.replaceAll(',',''));
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROME_BIN,headless:true});
 try{
  const page=await browser.newPage({viewport:{width:1440,height:940},offline:true,acceptDownloads:true});
  const errors=[];
  page.on('pageerror',e=>{errors.push(e.message);console.log(e.message)});
  page.on('console',e=>{if(e.type()==='error')errors.push(e.text())});
  page.on('request',r=>{if(/^https?:/.test(r.url()))errors.push(r.url())});
  page.setDefaultTimeout(3500);
  await page.goto(pathToFileURL(report).href);
  const l=s=>page.locator(s),click=s=>l(s).click(),text=s=>l(s).textContent(),num=async s=>number(await text(s));
  const snap=async name=>page.screenshot({path:path.join(out,name+'.png'),fullPage:true,animations:'disabled'});
  await snap("desktop");
  console.log('initial',await text('#chosen'));
  assert.equal(await num('#chosen'),await num('#card-7d .number'));
  await click('#card-today');
  assert.equal(await l('.col').count(),24);
  assert.equal(await num('#chosen'),await num('#card-today .number'));
  await click('#exclude');await l('.col').first().hover();assert.ok(await l('#tip').isVisible());
  await click('#include');
  await click('#card-all');
  assert.equal(await num('#chosen'),await num('#card-all .number'));
  const total=await num('#chosen');
  let sum=0;
  for(const source of ['primary','agent','review']){
    await l('#source').selectOption(source);sum+=await num('#chosen');
  }
  assert.equal(sum,total);await click('#reset');
  await click('#pick');
  const day=await l('#end').inputValue();await l('#start').fill(day);await click('#apply');
  assert.equal(await num('#chosen'),await num('#card-today .number'));
  await click('#card-all');
  for(const k of ['model','project','session','day','source','thread']){
    await click('[data-g='+k+']');
    if(await l('#next').isEnabled()){await click('#next');await click('#prev')}
    await l('#head button').nth(1).click();await l('#head button').nth(1).click();
  }
  await click('[data-g=source]');
  if(total){
    const [dl]=await Promise.all([page.waitForEvent('download'),click('#csv')]);
    const lines=fs.readFileSync(await dl.path(),'utf8').trim().split(/\r?\n/);
    assert.equal(lines.length,await l('#body tr').count()+1);
    assert.equal(lines.slice(1).reduce((s,row)=>s+Number(row.split(',')[3].replaceAll('"','')),0),total);
    const dollars=lines.slice(1).reduce((s,row)=>s+Number(row.split(',')[11].replaceAll('"','')),0);
    const amount=(await text('#priceUSD')).replace(/[$,]/g,'');
    if(dollars>=.01)assert.ok(Math.abs(Number(amount)-dollars)<.00501);
    await click('#priceInfo');assert.ok(await l('#rates').isVisible());await page.keyboard.press('Escape');
  }
  await click('#about');await page.keyboard.press('Escape');
  await click('#card-7d');await click('[data-g=model]');
  for(const width of [1440,1150,960,780,415,390,320]){
    await page.setViewportSize({width,height:860});
    const issues=await page.evaluate(()=>({w:document.documentElement.scrollWidth,clipped:[...document.querySelectorAll('.number')].filter(el=>el.clientWidth<el.scrollWidth-1).length}));
    if(width===390)await snap('mobile');
    if(width===960)await snap('medium');
    assert.ok(issues.w<=width&&issues.clipped===0,JSON.stringify({width,issues}));
  }
  await click('#sidebarLink');
  assert.ok(await l('#periods').isVisible());
  await click('[data-period=all]');
  assert.equal(await num('#total'),total);
  await page.setViewportSize({width:375,height:800});
  await click('[data-period=today]');
  await snap('sidebar');
  assert.deepEqual(errors,[]);console.log('OK total, periods, hourly bars, sources, sorting, CSV, dates, six views, seven widths and offline behavior');
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1})
