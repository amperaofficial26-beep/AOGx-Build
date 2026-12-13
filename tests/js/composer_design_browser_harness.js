// Optional Chromium UI regression. Start tests/fixtures/oauth_app.py first.
// BROWSER_EXECUTABLE_PATH=/path/to/chromium node tests/js/composer_design_browser_harness.js
const assert=require('assert');
(async()=>{
  const puppeteer=require('puppeteer-core');
  assert(process.env.BROWSER_EXECUTABLE_PATH,'Set BROWSER_EXECUTABLE_PATH to a Chromium executable');
  const browser=await puppeteer.launch({executablePath:process.env.BROWSER_EXECUTABLE_PATH,args:['--no-sandbox','--disable-dev-shm-usage'],headless:true});
  try{
    const bootstrap=await browser.newPage();await bootstrap.goto('http://localhost:8502');
    await bootstrap.waitForSelector('iframe[title$="aogx_composer"]',{timeout:30000});
    const source=await bootstrap.$eval('iframe[title$="aogx_composer"]',el=>el.src);
    const args={repo_connected:true,repo_host:'GitHub',repo_login:'test',repo_selected:'amperaofficial26-beep/AOGx-Build',branch_selected:'main',repo_options:['amperaofficial26-beep/AOGx-Build'],branch_options:['main','develop']};
    for(const width of [1000,710,375,288]){
      const page=await browser.newPage();await page.setViewport({width,height:600});await page.goto(source);await page.waitForSelector('#text');
      const render=a=>page.evaluate(a=>window.postMessage({type:'streamlit:render',args:a},'*'),a);
      for(const working of [false,true]){
        await render({...args,show_pills:!working,new_branch:working?'aogi/create-calculator-1213-0710':''});
        await page.waitForFunction(w=>document.getElementById('repoBar').classList.contains('working')===w,{},working);
        const result=await page.evaluate(()=>{
          const rect=id=>document.getElementById(id).getBoundingClientRect();
          const header=rect('repoBar'),input=rect('text'),repo=rect('repoPick');
          const branch=rect(document.getElementById('branchPick').hidden?'repoNew':'branchPick');
          return {overflow:document.documentElement.scrollWidth>innerWidth,headerBeforeText:header.bottom<=input.top,aligned:Math.abs((repo.y+repo.height/2)-(branch.y+branch.height/2))<1,label:document.getElementById('repoLabel').textContent};
        });
        assert(!result.overflow && result.headerBeforeText && result.aligned,JSON.stringify({width,working,result}));
        assert.equal(result.label,working?'AOGx-Build':args.repo_selected);
        await page.click('#repoPick');
        const menu=await page.evaluate(()=>{const m=document.getElementById('repos').getBoundingClientRect(),b=document.querySelector('.box').getBoundingClientRect();return m.left>=b.left&&m.right<=b.right&&m.bottom<=b.bottom});
        assert(menu,'Dropdown must stay inside composer');await page.click('#repoPick');
        await page.click('#repoSettings');
        const settings=await page.evaluate(()=>{const m=document.getElementById('repoMenu').getBoundingClientRect(),b=document.querySelector('.box').getBoundingClientRect();return m.left>=b.left&&m.right<=b.right&&m.bottom<=b.bottom&&document.getElementById('repoMenu').classList.contains('open')&&!document.getElementById('settings').classList.contains('open')});
        assert(settings,'Gear opens a contained repository menu, not chat settings');
        await new Promise(r=>setTimeout(r,180));
        if(process.env.UI_SCREENSHOT_DIR)await page.screenshot({path:`${process.env.UI_SCREENSHOT_DIR}/composer-${width}-${working?'working':'ready'}.png`});
        await page.click('#repoManage');
        assert(await page.$eval('#repos',el=>el.classList.contains('open')));
        await page.click('#repoPick');
      }
      console.log(`PASS ${width}px: full selectors before chat, compact working branch after chat, contained dropdowns, no overflow`);
      await page.close();
    }
    const page=await browser.newPage();await page.setViewport({width:1000,height:700});await page.goto(source);await page.waitForSelector('#text');
    await page.click('#link');await new Promise(r=>setTimeout(r,450));
    const popupPromise=new Promise(resolve=>page.once('popup',resolve));await page.click('#ghConnect');
    const popup=await Promise.race([popupPromise,new Promise((_,reject)=>setTimeout(()=>reject(new Error('Loading popup did not open')),10000))]);
    await popup.waitForFunction(()=>document.querySelector('.auth-logo')?.naturalWidth>0);
    const before=await popup.$eval('.auth-logo',el=>{const r=el.getBoundingClientRect();return {x:r.x,y:r.y,w:r.width,h:r.height}});
    await new Promise(r=>setTimeout(r,1000));
    const after=await popup.$eval('.auth-logo',el=>{const r=el.getBoundingClientRect();return {x:r.x,y:r.y,w:r.width,h:r.height}});
    assert.deepEqual(before,after,'Logo must not move');
    assert.equal(await popup.$eval('.auth-sheen',el=>getComputedStyle(el).animationName),'auth-flow');
    assert.equal(await popup.$eval('.auth-logo',el=>getComputedStyle(el).animationName),'none');
    if(process.env.UI_SCREENSHOT_DIR)await popup.screenshot({path:`${process.env.UI_SCREENSHOT_DIR}/authorize-loading.png`});
    await popup.emulateMediaFeatures([{name:'prefers-reduced-motion',value:'reduce'}]);
    assert.equal(await popup.$eval('.auth-sheen',el=>getComputedStyle(el).animationName),'none');
    console.log('PASS authorize: local logo loaded, logo stationary, abstract glow animated, reduced-motion respected');
    await popup.close();
    await page.evaluate(()=>window.postMessage({type:'streamlit:render',args:{oauth_callback:{code:'fake',state:'ui-test-state'}}},'*'));
    await page.waitForSelector('#aogxAuthLoading .auth-logo');
    await page.evaluate(()=>{for(let i=0;i<12;i++)relayOAuth()});
    assert(await page.$eval('#aogxAuthLoading .auth-retry',el=>!el.hidden));
    await page.click('#aogxAuthLoading .auth-retry');
    assert(await page.$eval('#aogxAuthLoading .auth-retry',el=>el.hidden));
    console.log('PASS callback uses same fullscreen loader and timeout retry remains clickable');
  }finally{await browser.close()}
})().catch(error=>{console.error(error);process.exit(1)});
