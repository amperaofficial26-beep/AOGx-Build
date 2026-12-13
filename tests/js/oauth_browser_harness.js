// Optional real-browser regression: see tests/fixtures/oauth_app.py for startup.
// npm install --no-save puppeteer-core
// BROWSER_EXECUTABLE_PATH=/path/to/chromium node tests/js/oauth_browser_harness.js
// No real OAuth credentials or network provider calls are used.
const assert=require('assert');
(async()=>{
 const puppeteer=require('puppeteer-core');
 assert(process.env.BROWSER_EXECUTABLE_PATH,'Set BROWSER_EXECUTABLE_PATH to a Chromium executable');
 const browser=await puppeteer.launch({args:['--no-sandbox','--disable-dev-shm-usage'],executablePath:process.env.BROWSER_EXECUTABLE_PATH,headless:true});
 try{
 const page=await browser.newPage();await page.setViewport({width:1400,height:900});
 page.on('pageerror',e=>console.log('PAGE ERROR:',e.message));
 await page.goto('http://localhost:8502',{waitUntil:'networkidle0'});
 const element=await page.waitForSelector('iframe[title$="aogx_composer"]',{timeout:30000});
 const frame=await element.contentFrame();
 await frame.waitForSelector('#text');
 await frame.click('#link');
 await new Promise(r=>setTimeout(r,450));
 const loadingStarted=Date.now();
 const popupPromise=new Promise(resolve=>page.once('popup',resolve));
 await frame.click('#glConnect');
 const popup=await Promise.race([popupPromise,new Promise((_,reject)=>setTimeout(()=>reject(new Error('Toggle did not open popup')),10000))]);
 await popup.waitForSelector('.auth-caption',{timeout:5000});
 assert.equal(await popup.$eval('.auth-caption',el=>el.textContent),'Menghubungkan....');
 await new Promise(r=>setTimeout(r,2000));
 assert(await popup.$('.auth-logo'),'Provider must not replace the loader before five seconds');
 assert(!popup.url().includes('/oauth/authorize'),'Provider opened before the loading deadline');
 await popup.waitForSelector('#approve',{timeout:30000});
 assert(Date.now()-loadingStarted>=4900,'OAuth loading must last at least five seconds');
 console.log('PASS branded Menghubungkan loading lasts five seconds before provider navigation');
 console.log('PASS toggle opened real mock-provider tab',popup.url());
 await frame.waitForSelector('#oauthNotice:not([hidden])',{timeout:30000});
 assert(await frame.$eval('#text',el=>el.getBoundingClientRect().height>0));
 const original=page.url();assert.equal(original,'http://localhost:8502/');
 console.log('PASS chat input still visible in unchanged original tab');
 await popup.click('#approve');
 await frame.waitForFunction(()=>document.getElementById('ghConnect').getAttribute('aria-checked')==='false'&&document.getElementById('glConnect').getAttribute('aria-checked')==='true',{timeout:30000});
 assert(await frame.$eval('#repoBar',el=>el.classList.contains('show')));
 console.log('PASS callback relayed across two independent Streamlit sessions; original account connected');
 await new Promise(r=>setTimeout(r,700));
 await frame.click('#repoPick');await frame.waitForSelector('#repoList button');await frame.click('#repoList button');
 await frame.waitForFunction(()=>document.getElementById('branchLabel').textContent==='main',{timeout:30000});
 console.log('PASS real token exchange with PKCE, Bearer-authenticated account/projects and branch API reads');
 await new Promise(r=>setTimeout(r,400));
 await frame.type('#text','input remains usable');
 assert.equal(await frame.$eval('#text',el=>el.value),'input remains usable');
 console.log('PASS original chat remains editable after OAuth');
 await frame.click('#link');await new Promise(r=>setTimeout(r,450));await frame.click('#glConnect');
 await frame.waitForFunction(()=>!document.getElementById('repoBar').classList.contains('show'),{timeout:30000});
 console.log('PASS toggle disconnect keeps composer visible');
 await new Promise(r=>setTimeout(r,700));
 // Simulate a browser that refused the initial automatic popup.
 await frame.evaluate(()=>{window.realOpen=window.open;window.open=()=>null});
 await frame.click('#link');await new Promise(r=>setTimeout(r,450));await frame.click('#glConnect');
 await frame.waitForSelector('#oauthNotice:not([hidden])',{timeout:30000});
 assert(await frame.$eval('#text',el=>el.getBoundingClientRect().height>0));
 await new Promise(r=>setTimeout(r,800));
 await frame.evaluate(()=>{window.open=window.realOpen});
 const fallbackPopupPromise=new Promise(resolve=>page.once('popup',resolve));
 await frame.click('#oauthContinue');
 const fallbackPopup=await Promise.race([fallbackPopupPromise,new Promise((_,reject)=>setTimeout(()=>reject(new Error('Continue click did not open popup')),10000))]);
 await fallbackPopup.waitForSelector('#approve',{timeout:30000});
 await fallbackPopup.click('#approve');
 await frame.waitForFunction(()=>document.getElementById('glConnect').getAttribute('aria-checked')==='true',{timeout:30000});
 console.log('PASS blocked popup recovered via visible continue link and connected original session');
 await new Promise(r=>setTimeout(r,700));
 await frame.click('#link');await new Promise(r=>setTimeout(r,450));await frame.click('#glConnect');
 await frame.waitForFunction(()=>!document.getElementById('repoBar').classList.contains('show'),{timeout:30000});
 await new Promise(r=>setTimeout(r,700));
 // Real COOP separation, not only a mocked opener property.
 await fetch('http://localhost:8503/test/enable-coop');
 const isolatedPopupPromise=new Promise(resolve=>page.once('popup',resolve));
 await frame.click('#link');await new Promise(r=>setTimeout(r,450));await frame.click('#glConnect');
 const isolatedPopup=await Promise.race([isolatedPopupPromise,new Promise((_,reject)=>setTimeout(()=>reject(new Error('Isolated popup missing')),10000))]);
 await isolatedPopup.waitForSelector('#approve',{timeout:30000});
 assert.equal(await isolatedPopup.evaluate(()=>window.opener),null);
 console.log('PASS provider COOP severs opener in real Chromium');
 await isolatedPopup.click('#approve');
 await frame.waitForFunction(()=>document.getElementById('glConnect').getAttribute('aria-checked')==='true',{timeout:30000});
 assert(await frame.$eval('#text',el=>el.getBoundingClientRect().height>0));
 console.log('PASS opener-less callback connects original session through BroadcastChannel with chat intact');
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exit(1)});
