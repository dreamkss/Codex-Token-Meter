(() => {
  'use strict';
  const root=document.documentElement, id='local-codex-meter';
  if(!root.dataset.dreamSkin)return false;
  globalThis.localMeter?.remove();
  const css=new CSSStyleSheet();
  css.replaceSync(/*STYLE*/);
  // Keep the existing Dream Skin player in place. These rules belong to the
  // document, while the meter's own stylesheet lives inside a shadow root.
  const shellCss=new CSSStyleSheet();
  const wallpaper='html[data-dream-skin="active"][data-dream-appearance~="wallpaper"]:not([data-dream-task-mode="off"])';
  const shell='main[data-app-shell-main-surface]';
  const dot=`${wallpaper} ${shell} .messaging-root.messaging-embedded:has(> .workspace > main.thread-pane > .messaging-root.messaging-embedded > .thread-pane)`;
  const pane=dot+' > .workspace > main.thread-pane';
  const inner=pane+' > .messaging-root.messaging-embedded';
  const covering=`body:has(> #${id}-page)`;
  shellCss.replaceSync(`
    /* Just the four structural backplates. Leave messages, compose, menus and dialogs alone. */
    ${dot}, ${pane}, ${inner}, ${inner} > .thread-pane {
      background-color:transparent!important;
    }
    /* Opacity hides even descendants with visibility:visible. Keep the layout
       and draft mounted. Removing the overlay also releases this rule. */
    ${covering} ${shell},
    ${covering} [data-app-shell-page-surface]:not([data-app-shell-frame]) > header:is([data-app-shell-titlebar],.app-header-tint) {
      transition:none!important;
      opacity:0!important;
      pointer-events:none!important;
    }
  `);
  function attachShellCss(){
    if(!document.adoptedStyleSheets.includes(shellCss))document.adoptedStyleSheets.push(shellCss);
  }
  attachShellCss();
  const periods={today:'今天','7d':'近 7 天','30d':'近 30 天',month:'本月',all:'累计'};
  const groups={model:'模型',project:'项目',source:'来源',day:'日期',session:'会话',thread:'线程'};
  const paths={
    meter:'M4 19v-5M10 19V5M16 19V9M22 19V2',
    refresh:'M20 5v6h-6M4 19v-6h6M20 11a8 8 0 0 0-14-5M4 13a8 8 0 0 0 14 5',
    close:'M6 6l12 12M18 6 6 18', left:'m15 6-6 6 6 6',right:'m9 6 6 6-6 6',
    info:'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0ZM12 11v5m0-9v.4',
    download:'M12 3v12m-5-5 5 5 5-5M4 16v4h16v-4',
  };
  const visible=e=>e && e.getBoundingClientRect().width>0 && e.getBoundingClientRect().height>0;
  const current=()=>[...document.querySelectorAll('main[data-app-shell-main-surface]')].find(visible);
  const fmt=n=>n.toLocaleString('en-US');
  const price=x=>x.api_usd==null?'暂无报价':x.api_usd>0&&x.api_usd<.01?'< $0.01':x.api_usd.toLocaleString('en-US',{style:'currency',currency:'USD'});
  const ratio=(a,b)=>b?(a*100/b).toFixed(1)+'%':'—';
  function el(tag,cls='',text){
    const node=document.createElement(tag);
    if(cls)node.className=cls;
    if(text!=null)node.textContent=text;
    return node;
  }
  function icon(name,size=16){
    const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');
    const path=document.createElementNS(svg.namespaceURI,'path');
    for(const [k,v] of Object.entries({width:size,height:size,viewBox:'0 0 24 24',fill:'none',stroke:'currentColor',
        'stroke-width':1.8,'stroke-linecap':'round','stroke-linejoin':'round','aria-hidden':'true'}))svg.setAttribute(k,v);
    path.setAttribute('d',paths[name]);svg.append(path);return svg;
  }
  function action(title,fn,symbol){
    const b=el('button');b.type='button';b.title=title;b.setAttribute('aria-label',title);
    b.append(symbol?icon(symbol):title);b.onclick=fn;return b;
  }
  function field(parent,key,tag='span',cls=''){
    const n=el(tag,cls);n.id=key;parent.append(n);return n;
  }
  const by=key=>tree.getElementById(key);
  const on=(target,event,handler,opts={})=>target.addEventListener(event,handler,{...opts,signal:life.signal});
  const life=new AbortController();
  let testBusy=null;
  const autoMs=15*60*1000;
  let entry,container,host,tree,main,oldInert,view,resize,auto,deadline,waiting,queued,removed=false;
  let period='today',group='model',page=0,exclude=false,focusBefore;
  const mutation=new MutationObserver(()=>queueMicrotask(sync));
  function findSlot(){
    // Limit matching to built-in navigation rows. Never inspect conversation titles.
    const nav=document.querySelectorAll('aside.app-shell-left-panel .gap-nav-row-gap');
    for(const box of nav){
      const buttons=[...box.querySelectorAll(':scope > button:not(#'+id+')')];
      const find=re=>buttons.find(b=>re.test(b.textContent.trim()));
      const finance=find(/^(Finances|财务|财务管理|金融)$/i), more=find(/^(More|更多)$/i);
      const plugins=find(/^(Plugins|插件)$/i);
      if(!finance&&!plugins)continue;
      const ref=finance||plugins;
      return {box,ref,before:more||ref.nextElementSibling};
    }
  }
  function highlight(){
    if(!entry)return;
    if(host)entry.setAttribute('aria-current','page');else entry.removeAttribute('aria-current');
    entry.style.backgroundColor=host?'color-mix(in srgb,currentColor 12%,transparent)':'';
  }
  function sync(){
    if(removed)return;
    if(!root.dataset.dreamSkin){remove();return}
    attachShellCss();
    if(host&&(!main.isConnected||current()!==main))close();
    if(host)position();
    const slot=findSlot();
    if(!slot)return;
    const {box,ref,before}=slot;
    if(entry?.isConnected&&container===box&&(before===entry||entry.nextElementSibling===before))return;
    mutation.disconnect();
    entry?.remove();
    container=box;
    entry=el('button',ref.className);
    entry.id=id;entry.type='button';entry.title='刻度 · Token 用量';entry.setAttribute('aria-label','刻度');
    entry.style.setProperty('-webkit-app-region','no-drag');
    const line=el('div',ref.firstElementChild?.className||'flex items-center gap-2');
    const slotIcon=el('span','flex icon-leading-slot min-w-[var(--icon-leading-size)] shrink-0 items-center justify-center');
    slotIcon.append(icon('meter'));line.append(slotIcon,el('span','text-fade-truncate','刻度'));entry.append(line);
    entry.onclick=e=>{if(!e.isTrusted)return;e.preventDefault();e.stopPropagation();host?close():show()};
    entry.addEventListener('mouseenter',()=>{if(!host)entry.style.backgroundColor='color-mix(in srgb,currentColor 8%,transparent)'});
    entry.addEventListener('mouseleave',highlight);
    if(before?.parentNode===box)box.insertBefore(entry,before);else ref.after(entry);
    highlight();
    mutation.observe(box,{childList:true});
    mutation.observe(box.closest('aside'),{childList:true});
  }
  function position(){
    if(!host)return;
    const r=main.getBoundingClientRect();
    if(!r.width||!r.height){close();return}
    Object.assign(host.style,{left:r.x+'px',top:r.y+'px',width:r.width+'px',height:r.height+'px'});
    host.toggleAttribute('data-light',!root.classList.contains('dark') &&
      (root.classList.contains('light')||getComputedStyle(root).colorScheme==='light'));
    // Fail closed if a future shell overrides our masking rule.
    host.toggleAttribute('data-wallpaper',root.matches(wallpaper)&&getComputedStyle(main).opacity==='0');
  }
  function emit(value){
    if(['paper','grade'].includes(queued?.kind) && value && ['select','refresh'].includes(value.kind))return;
    if(waiting){const send=waiting;waiting=null;send(value)}else queued=value;
  }
  function next(){
    clearTimeout(deadline);
    if(removed)return 'stop';
    deadline=setTimeout(remove,35000);
    sync();
    if(queued){const v=queued;queued=null;return v}
    return new Promise(resolve=>{
      const timeout=setTimeout(()=>{waiting=null;resolve('idle')},5000);
      waiting=value=>{clearTimeout(timeout);resolve(value)};
    });
  }
  function read(kind='select',automatic=false){
    if(!host)return;
    if(testBusy)return;
    if(kind==='refresh'){
      by('refresh').disabled=true;
      by('refresh').setAttribute('aria-busy','true');
      by('stamp').textContent='正在更新…';
    }
    emit({kind,period,group,page,automatic});
  }
  function scheduleRefresh(){
    clearTimeout(auto);
    if(!host||document.hidden)return;
    auto=setTimeout(()=>{
      if(!host||document.hidden)return;
      if(!by('refresh').disabled&&!testBusy)read('refresh',true);
      scheduleRefresh();
    },autoMs);
  }
  function close(){
    if(!host)return;
    clearTimeout(auto);resize?.disconnect();host.remove();
    if(main&&!oldInert)main.inert=false;
    host=tree=main=view=testBusy=null;highlight();emit('closed');
    if(focusBefore?.isConnected)focusBefore.focus({preventScroll:true});
    focusBefore=null;
  }
  function remove(){
    if(removed)return;
    removed=true;close();clearTimeout(deadline);mutation.disconnect();life.abort();entry?.remove();
    const sheets=document.adoptedStyleSheets;
    const at=sheets.indexOf(shellCss);
    if(at!==-1)sheets.splice(at,1);
    emit('stop');delete globalThis.localMeter;
  }
  function tabs(target,values,selected,change){
    const bar=field(target,selected,'div','tabs');
    bar.setAttribute('role','group');bar.setAttribute('aria-label',selected==='period'?'时间范围':'用量分组');
    for(const [k,label] of Object.entries(values)){
      const btn=action(label,()=>change(k));btn.dataset.key=k;bar.append(btn);
    }
  }
  function selectTab(name,value){
    for(const b of by(name).children)b.setAttribute('aria-pressed',String(b.dataset.key===value));
  }
  function qualityPanel(body){
    const panel=el('details','quality'),summary=el('summary');
    summary.append(el('strong','','模型表现'));
    field(summary,'signalHint','span','muted').textContent='本机信号与六维测验';
    panel.append(summary);
    const section=el('div','qualityInner');
    const filter=el('div','between bfilter');
    filter.append(el('h2','','六维测验'));
    const pick=field(filter,'profile','select');pick.setAttribute('aria-label','模型和推理档位');
    pick.onchange=()=>{by('reply').value='';by('gradeMsg').textContent='';showResults()};
    const intro=el('div','muted bhelp','请选择实际答题的模型和推理档位。每组前 5 次新会话成绩建立基准，已有会话只供对照。');
    section.append(filter,intro);
    const grid=el('div','benchmarkGrid'),left=el('div'),right=el('div');
    field(left,'verdict','div','verdict');
    field(left,'testTitle','strong','testNumber');
    field(left,'baseline','div','muted');
    field(left,'testToday','div');
    field(left,'threshold','div','muted');
    field(left,'testErrors','div','muted');
    field(right,'dimTitle','div','muted');
    field(right,'dimensions','div');
    grid.append(left,right);section.append(grid);
    const history=field(section,'testHistory','div','line');
    history.setAttribute('aria-label','最近十次测验，按时间顺序排列');
    const box=el('div','paperBox'),row=el('div','line bfilter');
    const mode=field(row,'testMode','select');mode.setAttribute('aria-label','卷面使用场景');
    for(const [key,title] of [['fresh','新会话 · 标准测验'],['context','已有会话 · 仅作对照']]){
      const opt=el('option','',title);opt.value=key;mode.append(opt);
    }
    mode.onchange=()=>{
      const paper=selectedGroup()?.pending;
      by('gradeMsg').textContent=paper&&paper.mode!==mode.value?'选择的新场景在换卷后生效，当前试卷的场景不变。':'';
    };
    const generate=action('生成试卷',e=>{
      if(!e.isTrusted||!host||testBusy)return;
      const g=selectedGroup();if(!g)return;
      runTest({kind:'paper',profile:g.key,previous:g.pending?.id||null,mode:mode.value});
    });
    generate.id='makeQuiz';
    const copy=action('复制题目',async e=>{
      const g=selectedGroup();
      if(!e.isTrusted||!g?.pending)return;
      const text=by('quiz'),hint=by('gradeMsg');
      try{await navigator.clipboard.writeText(g.pending.prompt);hint.textContent='已复制，请在选定设置的会话里手动发送。'}
      catch{text.hidden=false;text.select();hint.textContent='题目已选中，请按 Ctrl+C 复制。'}
    });
    copy.id='copyQuiz';row.append(generate,copy);box.append(row);
    field(box,'paperLabel','div','muted');
    const quiz=field(box,'quiz','textarea');quiz.hidden=true;quiz.readOnly=true;quiz.rows=5;
    quiz.setAttribute('aria-label','动态试卷');
    const line=el('div','line');
    const reply=field(line,'reply','input');reply.placeholder='粘贴含卷号的整行回复';reply.maxLength=1024;
    reply.autocomplete='off';reply.spellcheck=false;reply.setAttribute('aria-label','测试答案');
    const grade=action('本地评分',e=>{
      if(!e.isTrusted||!host||testBusy)return;
      if(!reply.value.trim()){by('gradeMsg').textContent='请先粘贴含卷号的答案';reply.focus();return}
      runTest({kind:'grade',profile:pick.value,reply:reply.value});
    });
    grade.id='grade';line.append(grade);box.append(line);
    field(box,'gradeMsg','div','muted').setAttribute('role','status');
    box.append(el('div','muted bhelp','手动发题会消耗用量。不会自动发送消息。换卷会使本组未评分的旧卷失效。'));
    section.append(box);
    const tips=el('details','others');
    tips.append(el('summary','','评分依据与旧版成绩'),
      el('p','muted','每套 20 题，每题 5 分。均值置信区间采用 t 分布近似，仅描述基准均值的不确定性。低于基准至少 10 分且达到 2 个样本标准差，连续两次才预警。测试结果受题目、上下文及答题设置影响，不能证明服务端换模。'));
    field(tips,'legacy','div','muted');section.append(tips);
    section.append(el('h2','','最近主会话'),el('div','muted','每 15 分钟随用量刷新。同一会话的模型、档位或上下文变化单独列出，不参与测验评分。'));
    field(section,'signalList','div');
    panel.append(section);body.append(panel);
  }
  function runTest(request){
    if(by('refresh').disabled||queued){by('gradeMsg').textContent='正在刷新，请稍后再试';return}
    testBusy=request.kind;
    for(const key of ['grade','makeQuiz','profile','testMode','copyQuiz','reply'])by(key).disabled=true;
    by('gradeMsg').textContent=request.kind==='grade'?'正在核对…':'正在生成…';
    emit(request);
  }
  function selectedGroup(){
    return view?.bench?.groups?.find(g=>g.key===by('profile').value);
  }
  function showResults(){
    const b=view?.bench,g=selectedGroup();
    const pending=g?.pending;
    const reply=by('reply'),quiz=by('quiz');
    for(const key of ['makeQuiz','profile','testMode'])by(key).disabled=!!testBusy||!g;
    for(const key of ['grade','reply','copyQuiz'])by(key).disabled=!!testBusy||!pending;
    const status=by('verdict');status.textContent=g?.status||b?.problem||'暂无可用记录';
    status.classList.toggle('caution',!!g?.streak);
    by('testTitle').textContent=g?.caption||'';
    by('baseline').textContent=g?.reference||'';
    by('threshold').textContent=g?.threshold||'';
    by('testToday').textContent=g?.today||'';
    by('testErrors').textContent=g?.errors||'';
    by('legacy').textContent=b?.legacy?.length?'旧版八题 · 仅存档，未纳入基准\n'+b.legacy.join('\n'):'暂无旧版八题成绩';
    const dims=by('dimensions');dims.replaceChildren();
    by('dimTitle').textContent=g?.current!=null?(g.delta!=null?'最近一次答对题数 · 竖线为分项基准':'最近一次答对题数'):'题量与权重 · 每套 20 题';
    for(const d of g?.dimensions||[]){
      const row=el('div','dimRow'),track=el('div','dimTrack');
      const bar=el('div','dimFill');bar.style.width=(d.hits==null?0:100*d.hits/d.n)+'%';
      track.append(bar);
      if(d.baseline!=null){
        const mark=el('span','dimMark');mark.style.left=d.baseline+'%';track.append(mark);
        row.title='分项基准正确率 '+d.baseline+'%';
      }
      row.append(el('span','',d.name),el('span','muted',d.weight+'%'),track,el('b','',d.hits==null?d.n+' 题':d.hits+' / '+d.n));
      dims.append(row);
    }
    const history=by('testHistory');history.replaceChildren();
    for(const item of g?.history||[]){
      const point=el('span','scorePoint',item.score+'');point.title=item.at+' · '+item.kind+' · '+item.score+' 分';
      point.dataset.kind=item.kind;point.setAttribute('aria-label',point.title);
      history.append(point);
    }
    const make=by('makeQuiz');make.textContent=pending?'换一套':'生成试卷';
    make.title=make.textContent;make.setAttribute('aria-label',make.textContent);
    if(quiz.dataset.ticket!==(pending?.id||'')){
      quiz.dataset.ticket=pending?.id||'';quiz.hidden=true;quiz.value=pending?.prompt||'';
      reply.value='';
      if(pending)by('testMode').value=pending.mode;
    }
    by('paperLabel').textContent=pending?'待评分 · '+pending.id+' · '+(pending.mode==='fresh'?'新会话':'已有会话')+' · 复制题目后手动发给待测模型。':'选择场景，生成试卷后复制题目。';
  }
  function signals(x){
    const items=x.signals||[],latest=items[0],groups=x.bench?.groups||[];
    const pick=by('profile'),prior=pick.value;pick.replaceChildren();
    for(const g of groups){const opt=el('option','',g.label);opt.value=g.key;pick.append(opt)}
    const chosen=groups.find(g=>g.key===prior)||groups.find(g=>g.pending)||groups[0];
    if(chosen)pick.value=chosen.key;
    const alert=groups.find(g=>g.alert);
    by('signalHint').textContent=alert?alert.label+' · '+alert.status:(latest?latest.summary.split(' · 最近输入')[0]+' · 六维测验':'六维测验与主会话记录');
    const list=by('signalList');const expanded=list.querySelector('details')?.open;
    list.replaceChildren();
    if(!latest)list.append(el('p','muted','未读到主会话设置记录。'));
    const other=el('details','others');other.open=!!expanded;
    other.append(el('summary','','查看其他主会话（'+(items.length-1)+'）'));
    for(const item of items){
      const box=el('div','signal');
      box.append(el('div','muted',item.title),el('strong','',item.summary));
      for(const message of item.changes)box.append(el('div','',message));
      (item===latest?list:other).append(box);
    }
    if(items.length>1)list.append(other);
    showResults();
  }

  function show(){
    if(removed||host||!entry?.isConnected||!current())return false;
    main=current();oldInert=main.inert;focusBefore=document.activeElement;
    host=el('div');host.id=id+'-page';
    host.style.cssText='position:fixed;z-index:40;isolation:isolate;display:block;overflow:hidden;-webkit-app-region:no-drag;';
    tree=host.attachShadow({mode:'closed'});tree.adoptedStyleSheets=[css];
    const frame=el('div','frame');
    frame.setAttribute('role','region');frame.setAttribute('aria-label','刻度 · Token 用量');
    const top=el('header'),tools=el('div','tools'),refresh=action('立即刷新',()=>read('refresh'),'refresh');
    refresh.id='refresh';
    const back=action('返回原页面 (Esc)',close,'close');back.id='back';
    tools.append(el('span','muted',''),refresh,back);tools.firstChild.id='stamp';
    const title=el('div','line');title.append(icon('meter',17),el('strong','','刻度'));
    top.append(title,tools);
    const scroller=el('div','scroll');scroller.tabIndex=0;
    const body=el('div','content'),heading=el('div','between heading');
    heading.append(el('h1','','Token 用量'));
    tabs(heading,periods,'period',key=>{period=key;page=0;selectTab('period',key);read()});
    body.append(heading);
    field(body,'range','div','muted');
    const warn=field(body,'warn','p','warn');warn.hidden=true;warn.setAttribute('role','status');
    qualityPanel(body);
    const overview=el('section','overview');
    const left=el('div','trend'),right=el('div','composition');
    const nums=el('div','between');
    const primary=el('div'),amount=el('div','cost');
    primary.append(el('span','muted','已用 Token'));field(primary,'total','strong','large').textContent='—';
    amount.append(el('span','muted','API 等价估算'));field(amount,'price','strong','large').textContent='—';
    nums.append(primary,amount);left.append(nums);
    const legend=el('div','between chart-head');
    field(legend,'plotLabel','span','muted');
    const toggle=action('扣除缓存',()=>{exclude=!exclude;chart()});toggle.id='toggle';legend.append(toggle);
    left.append(legend);
    field(left,'bars','div','bars');
    field(left,'ticks','div','between ticks');
    right.append(el('h2','','用量构成'));
    for(const [name,txt,cls] of [['input','输入',''],['cached','其中缓存命中','sub'],['output','输出',''],['reasoning','其中推理','sub'],['rate','缓存命中率','rate']]){
      const item=el('div','between stat '+cls);item.append(el('span','',txt));field(item,name,'b').textContent='—';right.append(item);
    }
    const track=el('div','track');field(track,'hit','div');right.append(track);
    const net=el('div','between sub net');net.append(el('span','','扣除缓存后'));field(net,'net');right.append(net);
    overview.append(left,right);body.append(overview);
    const section=el('section','details'),head=el('div','between');
    head.append(el('h2','','用量明细'));
    tabs(head,groups,'group',key=>{group=key;page=0;selectTab('group',key);read()});
    section.append(head);
    const wrap=el('div','wrap');field(wrap,'table','table');section.append(wrap);
    const footer=el('div','between foot');field(footer,'count','span','muted');
    const pages=field(footer,'pages','div','line');
    pages.append(action('上一页',()=>{page--;read()},'left'),el('span','muted',''),action('下一页',()=>{page++;read()},'right'));
    section.append(footer);body.append(section);
    field(body,'note','p','muted note');
    scroller.append(body);frame.append(top,scroller);tree.append(frame);
    document.body.append(host);main.inert=true;
    resize=new ResizeObserver(position);resize.observe(main);position();highlight();
    selectTab('period',period);selectTab('group',group);
    scroller.focus({preventScroll:true});read('refresh',true);
    scheduleRefresh();
    return true;
  }
  function chart(){
    if(!view)return;
    const values=view.bars.map(([,n,c])=>n-(exclude?c:0)),max=Math.max(...values,0);
    const peak=values.indexOf(max),bars=by('bars'),ticks=by('ticks'),label=by('plotLabel');
    const describe=i=>label.textContent=(i==null?'峰值  ':'')+view.bars[i??peak][0]+'  ·  '+fmt(values[i??peak]);
    const toggle=by('toggle');toggle.setAttribute('aria-pressed',String(exclude));
    toggle.title='仅切换趋势图的统计口径';describe();
    const count=values.length;
    bars.replaceChildren();ticks.replaceChildren();
    for(const [i,n] of values.entries()){
      const col=action(view.bars[i][0]+' · '+fmt(n)+' tokens',()=>describe(i));
      col.replaceChildren();col.tabIndex=i===0?0:-1;
      col.onmouseenter=col.onfocus=()=>describe(i);
      col.onmouseleave=col.onblur=()=>describe();
      col.onkeydown=e=>{
        if(!['ArrowLeft','ArrowRight'].includes(e.key))return;
        e.preventDefault();
        const next=bars.children[i+(e.key==='ArrowLeft'?-1:1)];
        if(next){col.tabIndex=-1;next.tabIndex=0;next.focus()}
      };
      const fill=el('i',n?'':'empty');fill.style.height=(100*n/Math.max(max,1))+'%';
      col.append(fill);bars.append(col);
      const mark=el('span');
      if(count<=7||i%Math.ceil(count/6)===0)mark.textContent=view.bars[i][0].split(' – ')[0];
      ticks.append(mark);
    }
  }
  function table(){
    const t=by('table'),thead=el('thead'),tbody=el('tbody'),tr=el('tr');
    for(const name of [groups[group],'总量','输入','缓存命中','输出','推理','API 等价估算','占比'])tr.append(el('th','',name));
    thead.append(tr);
    for(const r of view.rows){
      const row=el('tr'),name=el('td','',r.name);
      name.title=r.name;row.append(name);
      for(const k of ['total','input','cached','output','reasoning'])row.append(el('td',k,fmt(r[k])));
      const cost=el('td','',price(r)+(r.unpriced_tokens&&r.api_usd!=null?' *':''));
      if(r.unpriced_tokens)cost.title=fmt(r.unpriced_tokens)+' tokens 未计价';
      const share=el('td','',ratio(r.total,view.total.total));
      row.append(cost,share);tbody.append(row);
    }
    t.replaceChildren(thead,tbody);
    const pages=by('pages');pages.hidden=view.count<=8;
    pages.children[0].disabled=page<=0;pages.children[1].textContent=(page+1)+' / '+Math.ceil(view.count/8);
    pages.children[2].disabled=(page+1)*8>=view.count;
    by('count').textContent=view.count?'共 '+fmt(view.count)+' 项':'这段时间没有用量记录';
  }
  function display(x){
    if(!host)return;
    if(x.action){
      if(!view||x.action!==testBusy)return;
      testBusy=null;
      if(x.problem){by('gradeMsg').textContent=x.problem;showResults()}
      else{
        view.bench=x.bench;by('reply').value='';signals(view);
        by('gradeMsg').textContent=x.action==='grade'?'已在本机评分并保存':'试卷已生成，请复制题目。';
      }
      if(view.period!==period||view.group!==group||view.page!==page)read();
      return;
    }
    if(by('refresh').disabled)scheduleRefresh();
    by('refresh').disabled=false;by('refresh').removeAttribute('aria-busy');
    if(x.error){
      by('stamp').textContent='更新失败';
      by('warn').textContent='未能读取本机用量，请点击右上角重试。';by('warn').hidden=false;return;
    }
    if(x.period!==period||x.group!==group)return;
    view=x;page=x.page;
    const a=x.total;
    by('range').textContent=(x.first===x.last?x.first:x.first+'  –  '+x.last)+'   ·   '+fmt(a.sessions)+' 个会话';
    by('stamp').textContent=x.asOf.slice(11,19)+' 更新';
    const warnings=[...x.warnings];
    if(a.unpriced_tokens)warnings.push(fmt(a.unpriced_tokens)+' tokens 未计价');
    by('warn').textContent=warnings.join(' · ');by('warn').hidden=!warnings.length;
    for(const key of ['total','input','cached','output','reasoning'])by(key).textContent=fmt(a[key]);
    by('net').textContent=fmt(a.excluding_cache);
    by('rate').textContent=ratio(a.cached,a.input);by('hit').style.width=(a.input?100*a.cached/a.input:0)+'%';
    by('price').textContent=price(a);
    by('note').textContent='本机统计 · 每 15 分钟自动更新。按 '+x.priceDate+' 的 API 标准价估算美元金额，仅供参考。';
    signals(x);chart();table();position();
  }
  on(window,'resize',position);
  on(document,'keydown',e=>{
    if(host&&e.key==='Escape'){
      e.preventDefault();e.stopPropagation();close();
    }
  },{capture:true});
  on(document,'click',e=>{
    if(host&&e.target instanceof Element&&!entry?.contains(e.target)&&e.target.closest('aside.app-shell-left-panel'))close();
  },{capture:true});
  on(window,'popstate',close);
  if(window.navigation)on(window.navigation,'navigate',close);
  on(window,'pagehide',remove);
  on(document,'visibilitychange',()=>{
    if(!host)return;
    scheduleRefresh();
    if(!document.hidden&&view&&!by('refresh').disabled&&Date.now()-Date.parse(view.asOf)>=autoMs)read('refresh',true);
  });
  function status(){
    return {installed:!!entry?.isConnected,visible:!!visible(entry),inPlace:!!entry?.nextElementSibling&&/^(More|更多)$/i.test(entry.nextElementSibling.textContent.trim()),
            opened:!!host,loaded:!!view,groups:tree?.getElementById('group')?.childElementCount||0,
            wallpaper:!!host?.hasAttribute('data-wallpaper'),masked:!!main&&getComputedStyle(main).opacity==='0',
            fits:!host||by('total').closest('.scroll').scrollWidth<=host.clientWidth+1};
  }
  globalThis.localMeter={next,display,remove,show,close,status};
  sync();
  return true;
})()
