const fs=require('node:fs'),os=require('node:os'),path=require('node:path'),cp=require('node:child_process'),assert=require('node:assert/strict');
const profile=fs.mkdtempSync(path.join(os.tmpdir(),'nascp-scroll-chrome-'));let browser,ws,id=0;const pending=new Map(),errors=[];
const delay=ms=>new Promise(r=>setTimeout(r,ms));
const send=(method,params={})=>new Promise((resolve,reject)=>{const n=++id;pending.set(n,{resolve,reject});ws.send(JSON.stringify({id:n,method,params}));});
async function evaluate(expression){const r=await send('Runtime.evaluate',{expression,awaitPromise:true,returnByValue:true});if(r.exceptionDetails)throw new Error(r.exceptionDetails.exception?.description||r.exceptionDetails.text);return r.result.value;}
async function wait(expression){for(let n=0;n<100;n++){if(await evaluate(expression))return;await delay(100);}throw new Error('Wait failed: '+expression);}
async function main(){
 const log=fs.openSync('/tmp/nascp-scroll-browser.log','w');browser=cp.spawn('/usr/bin/google-chrome',['--headless=new','--ignore-certificate-errors','--remote-debugging-port=0','--user-data-dir='+profile,'--no-first-run','--disable-background-networking','--disable-dev-shm-usage','--window-size=1440,1000','about:blank'],{stdio:['ignore',log,log]});
 for(let n=0;n<100&&!fs.existsSync(path.join(profile,'DevToolsActivePort'));n++)await delay(100);
 const port=fs.readFileSync(path.join(profile,'DevToolsActivePort'),'utf8').split('\n')[0];
 const target=await(await fetch('http://127.0.0.1:'+port+'/json/new?'+encodeURIComponent((process.env.NASCP_TEST_URL||'http://127.0.0.1:4957/websites')),{method:'PUT'})).json();
 ws=new WebSocket(target.webSocketDebuggerUrl);await new Promise((r,j)=>{ws.onopen=r;ws.onerror=j});ws.onmessage=e=>{const m=JSON.parse(e.data);if(m.id){const p=pending.get(m.id);pending.delete(m.id);m.error?p.reject(new Error(m.error.message)):p.resolve(m.result);}else if(m.method==='Runtime.exceptionThrown')errors.push(m.params.exceptionDetails.text);};
 await send('Page.enable');await send('Runtime.enable');await wait('document.readyState==="complete" && document.querySelector("#login")?.hidden===false');

 await send('Emulation.setDeviceMetricsOverride',{width:1050,height:600,deviceScaleFactor:1,mobile:false});
 await evaluate(`
  window.fixtureState={metrics:{cores:2,load:0.02,memoryUsed:100000000,memoryTotal:2000000000,diskUsed:3000000000,diskTotal:20000000000},demo:false,panel:{addresses:['192.0.2.10']},sites:Array.from({length:12},(_,i)=>({id:'nas_test'+i,domain:'example'+i+'.test',runtime:'node',version:'24',status:'active',document_root:'public',node:{mode:'npm',script:'start',cwd:''},tls:{enabled:false},backup:{enabled:false,files:true,databases:false,exclude:[],custom_exclude:[]}})),databases:[],runtimes:[{kind:'node',version:'24'},{kind:'mariadb',version:'11.8'}],catalog:{node:['24','22'],php:['8.5'],mariadb:['11.8']},events:[],jobs:[],phpmyadmin:{installed:false}};
  fixtureState.databases=fixtureState.sites.map((s,i)=>({id:'db'+i,site_id:s.id,name:'example_db'+i,user:'example_user'+i}));
  window.fixtureSecurity={totp_enabled:false,passkeys:[],passkey_available:false,passkey_reason:'Use a trusted HTTPS domain to register a passkey.'};
  api=async(name,payload)=>{await new Promise(r=>setTimeout(r,name==='security'?350:20));if(name==='state'){fixtureState.metrics.load+=0.001;return structuredClone(fixtureState);}if(name==='security')return structuredClone(fixtureSecurity);if(name==='action'&&payload.op==='website_detail')return {log:'Example output',node_state:'inactive'};throw Error('Unexpected fixture API '+name);};
  authenticated=true;state=structuredClone(fixtureState);showShell();
 `);
 async function route(path){await evaluate(`history.replaceState(null,'',${JSON.stringify(path)});pageDirty=false;render();`);await delay(500);}
 async function scroll(){await evaluate(`document.activeElement.blur();window.scrollTo(0,Math.min(450,document.documentElement.scrollHeight-innerHeight-20));window.savedScroll=scrollY;`);assert.ok(await evaluate('savedScroll>100'),'fixture page must scroll');}
 async function check(label,seconds=0){
  if(seconds){for(let n=0;n<seconds*10;n++){await delay(100);assert.ok(await evaluate('Math.abs(scrollY-savedScroll)<=1'),label+' shifted during background refresh');}}
  else{for(let n=0;n<4;n++){await evaluate('refresh()');await delay(450);assert.ok(await evaluate('Math.abs(scrollY-savedScroll)<=1'),label+' shifted during refresh');}}
  console.log('PASS '+label+' retains document scroll');
 }
 await route('/settings');await scroll();await check('Settings across timer polls and delayed security requests',9);
 await evaluate(`fixtureState.panel.domain='panel.example.test'`);await check('Settings after panel data changes');
 await route('/runtimes');await scroll();await check('Runtime & Services');
 await route('/databases');await scroll();await check('Databases');
 await route('/');await scroll();await check('Overview with changing live metrics');
 await route('/website/nas_test0/app');await scroll();await check('Website app tab');
 assert.deepEqual(errors,[]);
 console.log('PASS no JavaScript exceptions');
}
main().catch(e=>{console.error(e.stack);process.exitCode=1}).finally(async()=>{if(ws)ws.close();if(browser){browser.kill('SIGTERM');await delay(1000)}fs.rmSync(profile,{recursive:true,force:true,maxRetries:5,retryDelay:200})});
