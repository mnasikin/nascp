'use strict';
const fs=require('node:fs'),os=require('node:os'),path=require('node:path'),crypto=require('node:crypto'),cp=require('node:child_process'),assert=require('node:assert/strict');
const clientFile=process.argv.slice(2).find(arg=>!arg.startsWith('--'))||process.env.NASCP_TEST_CLIENT;
const caFile=process.env.NASCP_TEST_CA;
if(process.argv.includes('--help')){console.log('Usage: NASCP_TEST_CA=/path/to/test-panel.crt node tools/browser_vm_test.cjs /path/to/disposable-client.json [--security-only]');process.exit(0);}
if(!clientFile||!caFile)throw new Error('Set an explicit disposable test client file and NASCP_TEST_CA. Use --help for usage.');
const client=JSON.parse(fs.readFileSync(clientFile,'utf8'));
client.securityOnly=process.argv.includes('--security-only');
const cert=fs.readFileSync(caFile);
const pub=cp.execFileSync('openssl',['x509','-pubkey','-noout'],{input:cert});
const der=cp.execFileSync('openssl',['pkey','-pubin','-outform','DER'],{input:pub});
const pin=crypto.createHash('sha256').update(der).digest('base64');
const profile=fs.mkdtempSync(path.join(os.tmpdir(),'nascp-chrome-'));let browser,ws;let sequence=0;const pending=new Map(),errors=[];let dialogAnswer=true,dialogs=0;
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
function send(method,params={}){return new Promise((resolve,reject)=>{const id=++sequence;pending.set(id,{resolve,reject});ws.send(JSON.stringify({id,method,params}));});}
async function evaluate(expression){const value=await send('Runtime.evaluate',{expression,awaitPromise:true,returnByValue:true,userGesture:true});if(value.exceptionDetails)throw new Error(value.exceptionDetails.text+' '+value.exceptionDetails.exception?.description);return value.result.value;}
async function wait(expression,timeout=30000){const deadline=Date.now()+timeout;while(Date.now()<deadline){try{if(await evaluate(expression))return;}catch{}await sleep(200);}throw new Error('Browser wait failed: '+expression);}
async function go(route){await send('Page.navigate',{url:client.base+route});await wait('document.readyState==="complete" && document.querySelector("#shell")?.hidden===false');await wait('document.querySelector("#main")?.textContent.trim() && !document.querySelector("#main .loading")');}
async function click(selector){await evaluate(`document.querySelector(${JSON.stringify(selector)}).click()`);}
async function contextMenu(name){await evaluate(`document.querySelector('[data-file-row=${JSON.stringify(name)}]').scrollIntoView({block:'center'})`);const box=await evaluate(`(()=>{const r=document.querySelector('[data-file-row=${JSON.stringify(name)}]').getBoundingClientRect();return {x:r.left+40,y:r.top+r.height/2};})()`);await send('Input.dispatchMouseEvent',{type:'mousePressed',...box,button:'right',clickCount:1});await send('Input.dispatchMouseEvent',{type:'mouseReleased',...box,button:'right',clickCount:1});await wait('document.querySelector("#fm-context-menu").hidden===false');}
async function main(){
 const logfile=fs.openSync('/tmp/nascp-browser.log','w');
 browser=cp.spawn('/usr/bin/google-chrome',['--headless=new','--remote-debugging-port=0','--user-data-dir='+profile,'--ignore-certificate-errors-spki-list='+pin,'--no-first-run','--disable-background-networking','--disable-dev-shm-usage','--window-size=1440,1000',...(client.domainBase?['--host-resolver-rules=MAP panel.nascp.test '+client.host+',EXCLUDE localhost','--no-proxy-server']:[]),'about:blank'],{stdio:['ignore',logfile,logfile]});
 for(let n=0;n<100&&!fs.existsSync(path.join(profile,'DevToolsActivePort'));n++)await sleep(100);
 const port=fs.readFileSync(path.join(profile,'DevToolsActivePort'),'utf8').split('\n')[0];
 const target=await (await fetch('http://127.0.0.1:'+port+'/json/new?'+encodeURIComponent(client.base+'/website/'+client.site+'/files'),{method:'PUT'})).json();
 ws=new WebSocket(target.webSocketDebuggerUrl);await new Promise((r,j)=>{ws.onopen=r;ws.onerror=j;});
 ws.onmessage=event=>{const message=JSON.parse(event.data);if(message.id){const item=pending.get(message.id);pending.delete(message.id);message.error?item.reject(new Error(message.error.message)):item.resolve(message.result);}else if(message.method==='Runtime.exceptionThrown')errors.push(message.params.exceptionDetails.exception?.description||message.params.exceptionDetails.text);else if(message.method==='Page.javascriptDialogOpening'){dialogs++;send('Page.handleJavaScriptDialog',{accept:dialogAnswer}).catch(()=>{});}};
 await send('Page.enable');await send('Runtime.enable');
 await wait('document.querySelector("#login")?.hidden===false');
 await evaluate(`document.querySelector('#login-form [name=username]').value='admin';document.querySelector('#login-form [name=password]').value=${JSON.stringify(client.password)};document.querySelector('#login-form').requestSubmit()`);
 await wait('document.querySelector("#file-list .fm-table")');
 if(!client.securityOnly){
 assert.equal(await evaluate('document.querySelector("#file-site")===null'),true);
 assert.equal(await evaluate('document.querySelector("[data-page=files]")===null'),true);
 assert.equal(await evaluate('document.querySelector("#file-path").textContent'),'/public');
 await evaluate(`window.testEvents=[];for(const type of ['contextmenu','scroll','click','blur'])document.addEventListener(type,event=>testEvents.push(type+':'+(event.target.id||event.target.tagName)),true)`);
 await contextMenu('index.php');
 for(const action of ['fm-rename','fm-copy-selected','fm-cut-selected','fm-compress','fm-chmod','fm-delete'])assert.equal(await evaluate(`Boolean(document.querySelector('#fm-context-menu [data-action="${action}"]'))`),true);
 await click('#fm-context-menu [data-action="fm-delete"]');await wait('document.querySelector("#fm-operation-dialog").open');
 assert.equal(await evaluate('document.querySelector("#fm-operation-form [name=permanent]").checked'),false);
 await click('#fm-operation-no');await wait('!document.querySelector("#fm-operation-dialog").open');
 const upload='/tmp/nascp-browser-upload.txt';fs.writeFileSync(upload,'NASC P BROWSER UPLOAD EXACT');
 const doc=await send('DOM.getDocument');const input=await send('DOM.querySelector',{nodeId:doc.root.nodeId,selector:'#fm-upload-input'});
 await send('DOM.setFileInputFiles',{nodeId:input.nodeId,files:[upload]});
 await wait('Boolean(document.querySelector("[data-file-row=\\"nascp-browser-upload.txt\\"]"))');
 await click('[data-file-row="nascp-browser-upload.txt"] [data-action="open-file"]');
 await wait('document.querySelector("#editor").value.includes("BROWSER UPLOAD EXACT")');
 const picture=await send('Page.captureScreenshot',{format:'png',captureBeyondViewport:false});fs.writeFileSync('/tmp/nascp-filemanager-test.png',Buffer.from(picture.data,'base64'));
 console.log('PASS real Chrome scoped File Manager, default document root, right-click actions, Yes/No trash confirmation and upload/editor.');
 await go('/website/'+client.site+'/config');await sleep(4500);assert.equal(await evaluate('document.querySelector("#toast").hidden'),true);
 await evaluate(`const input=document.querySelector('#website-settings [name=document_root]');input.value='public/unsaved';input.dispatchEvent(new Event('input',{bubbles:true}))`);
 dialogAnswer=false;await click('a[data-page=databases]');await sleep(300);assert.equal(await evaluate('location.pathname'),'/website/'+client.site+'/config');
 dialogAnswer=true;await click('a[data-page=databases]');await wait('location.pathname==="/databases" && document.querySelector("#main table")');await sleep(4500);assert.equal(await evaluate('document.querySelector("#toast").hidden'),true);assert.ok(dialogs>=2);
 console.log('PASS real browser navigation suppresses historical save toasts; Stay and Discard work.');
 await go('/website/'+client.site+'/logs');await wait('document.querySelector("#website-log").textContent.includes("log-fixture-")');
 await evaluate(`window.logElement=document.querySelector('#website-log');logElement.focus({preventScroll:true});logElement.scrollTop=120`);
 const scroll=await evaluate('logElement.scrollTop');await sleep(13000);
 assert.equal(await evaluate('logElement===document.querySelector("#website-log")'),true);assert.equal(await evaluate('document.querySelector("#website-log").scrollTop'),scroll);
 console.log('PASS log focus/scroll survives multiple real background refreshes.');
 if(client.node){await go('/website/'+client.node+'/app');assert.equal(await evaluate('Boolean(document.querySelector(".node-build-task [data-action=node-build]"))'),true);assert.equal(await evaluate('Boolean(document.querySelector(".node-app-remove [data-action=node-remove]"))'),true);}
 await go('/backups');await wait('document.querySelector("#backup-settings-form")');assert.equal(await evaluate('document.querySelectorAll(".backup-location input").length'),0);
 await go('/website/'+client.site+'/backup');await wait('document.querySelector("#backup-site-form")');assert.equal(await evaluate('document.querySelector("#backup-site-form [name=enabled]").checked'),true);assert.equal(await evaluate('document.querySelector("#backup-site-form [value=\\"node_modules\\"]").checked'),true);
 await go('/settings');assert.equal(await evaluate('document.querySelector("#mcp-settings-content")===null'),true);
 await go('/mcp');await wait('document.querySelector("[data-action=mcp-mode][data-mode=management]")');
 assert.equal(await evaluate(`(()=>{const list=[...document.querySelectorAll('a[data-page]')].map(e=>e.dataset.page);return list.indexOf('mcp')===list.indexOf('ai-assistant')+1})()`),true);
 if(await evaluate('document.querySelector("[data-action=mcp-mode][data-mode=management]").dataset.enabled==="false"'))await click('[data-action=mcp-mode][data-mode=management]');
 await wait('document.querySelector("[data-action=mcp-mode][data-mode=management]").dataset.enabled==="true"');
 await go('/ai-assistant');await wait('document.querySelector("#nasai-config-form")');assert.equal(await evaluate('document.querySelector("#nasai-config-form [name=enabled]").disabled'),true);
 await evaluate(`const toggle=document.querySelector('#nasai-config-form [name=enabled]');toggle.disabled=false;toggle.checked=true;document.querySelector('#nasai-config-form').requestSubmit()`);
 await wait('document.querySelector("#nasai-config-error").textContent.includes("MCP Management")');
 console.log('PASS real browser backup forms, dedicated MCP menu, NasAI disabled control and backend activation rejection.');

 }
 if(client.security){
  await go('/settings');await wait('document.querySelector("[data-security-operation=\\"totp/begin\\"]")');
  assert.equal(await evaluate('document.querySelector("[data-security-operation=\\"passkey/begin\\"]").disabled'),true);
  await click('[data-action="panel-domain"]');await wait('document.querySelector("#panel-domain-dialog").open');
  assert.equal(await evaluate(`document.querySelector('#panel-domain-form [name=domain]').placeholder`),'panel.example.com');
  assert.equal(await evaluate(`document.querySelector('#panel-domain-form [name=email]').placeholder`),'admin@example.com');
  assert.doesNotMatch(await evaluate(`document.querySelector('#panel-domain-dialog').textContent`),/contoh|Saya menyetujui|Batal|Tutup/);
  await evaluate(`document.querySelector('#panel-domain-dialog').close()`);
  await click('[data-action="notification-preview"]');await wait('document.querySelector("#notification-preview").open');
  assert.ok(await evaluate('document.querySelectorAll("#notification-preview-list .notification-item").length<=5'));
  assert.equal(await evaluate('document.querySelector("a[data-page=notifications]")===null'),true);
  await evaluate('document.querySelector("#notification-preview").close()');
  await go('/ai-assistant');
  assert.match(await evaluate('document.querySelector(".nasai-history-notice strong").textContent'),/not saved|tidak disimpan/);
  const markdown='**Bold text**\n\n1. First item\n2. Second item\n\n<script>window.markdownInjection=true</script>\n[unsafe](javascript:alert(1))';
  await evaluate(`nasaiMessages=[{role:'assistant',content:${JSON.stringify(markdown)}}];renderNasAITranscript()`);
  assert.equal(await evaluate('Boolean(document.querySelector(".nasai-content strong"))'),true);
  assert.equal(await evaluate('document.querySelectorAll(".nasai-content ol li").length'),2);
  assert.equal(await evaluate('Boolean(window.markdownInjection)'),false);
  assert.equal(await evaluate('document.querySelector(".nasai-content a[href^=javascript]")===null'),true);
  assert.equal(await evaluate('Boolean(document.querySelector("link[rel=icon][href=\\"/favicon.svg\\"]"))'),true);
  console.log('PASS notification latest-five modal, hidden sidebar, bold transient-chat notice, safe Markdown and favicon.');
  // A mapped DNS origin still connects to the VM IP; Chrome trusts only its pinned key.
  client.base=client.domainBase;await send('Page.navigate',{url:client.base+'/settings'});
  await wait('document.querySelector("#login")?.hidden===false');
  await evaluate(`document.querySelector('#login-form [name=username]').value='admin';document.querySelector('#login-form [name=password]').value=${JSON.stringify(client.password)};document.querySelector('#login-form').requestSubmit()`);
  await wait('document.querySelector("[data-security-operation=\\"passkey/begin\\"]")&&!document.querySelector("[data-security-operation=\\"passkey/begin\\"]").disabled');
  await send('Page.bringToFront');
  await send('WebAuthn.enable',{enableUI:false});
  await send('WebAuthn.addVirtualAuthenticator',{options:{protocol:'ctap2',ctap2Version:'ctap2_1',transport:'internal',hasResidentKey:true,hasUserVerification:true,isUserVerified:true,automaticPresenceSimulation:true}});
  await click('[data-security-operation="passkey/begin"]');
  await evaluate(`document.querySelector('#security-verify-form [name=password]').value=${JSON.stringify(client.password)};document.querySelector('#security-verify-form [name=label]').value='Browser test passkey';document.querySelector('#security-verify-form').requestSubmit()`);
  await wait('document.querySelector(".security-passkeys")?.textContent.includes("Browser test passkey")',135000);
  await click('#logout-top');await wait('!document.querySelector("#login").hidden&&!document.querySelector("#login-passkey").hidden');
  await click('#login-passkey');await wait('!document.querySelector("#shell").hidden');
  await go('/settings');await wait('document.querySelector("[data-security-operation=\\"totp/begin\\"]")');
  await click('[data-security-operation="totp/begin"]');
  await evaluate(`document.querySelector('#security-verify-form [name=password]').value=${JSON.stringify(client.password)};document.querySelector('#security-verify-form').requestSubmit()`);
  await wait('document.querySelector("#security-totp-dialog").open');
  const secret=await evaluate('document.querySelector("#security-totp-secret").value');
  function otp(offset=0){const alphabet='ABCDEFGHIJKLMNOPQRSTUVWXYZ234567';let bits='',bytes=[];for(const c of secret)bits+=alphabet.indexOf(c).toString(2).padStart(5,'0');for(let n=0;n+8<=bits.length;n+=8)bytes.push(parseInt(bits.slice(n,n+8),2));const counter=Buffer.alloc(8);counter.writeBigUInt64BE(BigInt(Math.floor(Date.now()/30000)+offset));const h=crypto.createHmac('sha1',Buffer.from(bytes)).update(counter).digest(),index=h[h.length-1]&15;return String((h.readUInt32BE(index)&0x7fffffff)%1000000).padStart(6,'0');}
  await evaluate(`document.querySelector('#security-totp-form [name=code]').value=${JSON.stringify(otp(-1))};document.querySelector('#security-totp-form').requestSubmit()`);
  await wait('document.querySelector("[data-security-operation=\\"totp/disable\\"]")');
  await click('#logout-top');await wait('!document.querySelector("#login").hidden');await click('#login-passkey');
  await wait('document.querySelector("#security-login-2fa-dialog").open');
  assert.equal(await evaluate('document.querySelector("#shell").hidden'),true);
  await evaluate(`document.querySelector('#security-login-2fa-form [name=code]').value=${JSON.stringify(otp())};document.querySelector('#security-login-2fa-form').requestSubmit()`);
  await wait('!document.querySelector("#shell").hidden');
  console.log('PASS real Chrome WebAuthn registration/passwordless login and passkey + mandatory TOTP login through the VM.');
 }
 assert.deepEqual(errors,[]);console.log('BROWSER_VM_TEST_OK — no JavaScript exceptions.');
}
main().catch(async error=>{console.error(error.stack);try{console.error('Diagnostics',JSON.stringify(await evaluate('({path:location.pathname,securityError:document.getElementById("security-verify-error")?.textContent,focus:document.hasFocus(),events:window.testEvents,menuHidden:document.querySelector("#fm-context-menu")?.hidden})')),JSON.stringify(errors));const image=await send('Page.captureScreenshot',{format:'png'});fs.writeFileSync('/tmp/nascp-browser-failure.png',Buffer.from(image.data,'base64'));}catch{}process.exitCode=1;}).finally(async()=>{if(ws)ws.close();if(browser){browser.kill('SIGTERM');await sleep(1500);}try{fs.rmSync(profile,{recursive:true,force:true,maxRetries:5,retryDelay:200});}catch{}});
