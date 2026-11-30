'use strict';
// Exercise UI state transitions without a browser dependency or network access.
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const path=require('node:path'),root=path.resolve(__dirname,'..');
function element(){return {dataset:{},classList:{toggle(){}},value:'',hidden:false,disabled:false,innerHTML:'',textContent:'',scrollTop:0,scrollHeight:100,clientHeight:100,setAttribute(k,v){this[k]=v;}};}
const elements=new Map();
const document={querySelector(s){return elements.get(s)||null;},querySelectorAll(s){return elements.get(s)||[];}};
const context=vm.createContext({console,URL,URLSearchParams,document,location:{hash:'',pathname:'/website/nas_test/config',search:'',assign(url){this.assigned=url;},hostname:'panel.example.test',href:'https://panel.example.test/',origin:'https://panel.example.test'},history:{replaceState(a,b,hash){context.location.hash=hash;}},tr:v=>v,language:'id',setTimeout,clearTimeout});
vm.runInContext(fs.readFileSync(path.join(root,'static/files.js'),'utf8'),context);
vm.runInContext(fs.readFileSync(path.join(root,'static/php.js'),'utf8'),context);
vm.runInContext(fs.readFileSync(path.join(root,'static/mcp.js'),'utf8'),context);
vm.runInContext(fs.readFileSync(path.join(root,'static/nasai.js'),'utf8'),context);
vm.runInContext(fs.readFileSync(path.join(root,'static/backups.js'),'utf8'),context);
vm.runInContext(fs.readFileSync(path.join(root,'static/manage.js'),'utf8'),context);
let source=fs.readFileSync(path.join(root,'static/app.js'),'utf8');
source=source.slice(0,source.indexOf("document.addEventListener('click'"));
vm.runInContext(source,context);
const run=code=>vm.runInContext(code,context);
async function main(){
 run(`state={panel:{addresses:['192.0.2.10']},sites:[{id:'nas_test',domain:'example.test',runtime:'node',version:'26',node:{mode:'npm',script:'start'},status:'active',document_root:'public/dist'}],runtimes:[{kind:'node',version:'26'}],catalog:{node:['26','4']},deprecated:{node:['4']},runtime_blockers:{node:{'26':'','4':''}},databases:[],phpmyadmin:{installed:true},jobs:[]};`);
 assert.equal(run('panelAddress()'),'https://192.0.2.10:3907');
 for(const sel of ['#version-node','[data-runtime-button="node"]','#runtime-note-node'])elements.set(sel,element());
 elements.get('#version-node').value='26';run("updateRuntimeButton('node')");
 assert.equal(elements.get('[data-runtime-button="node"]').dataset.action,'uninstall');
 elements.get('#version-node').value='4';run("updateRuntimeButton('node')");
 assert.equal(elements.get('[data-runtime-button="node"]').dataset.action,'install');
 assert.match(elements.get('#runtime-note-node').textContent,/Deprecated/);
 run("state.runtime_blockers.node['26']='In use';");elements.get('#version-node').value='26';run("updateRuntimeButton('node')");
 assert.equal(elements.get('[data-runtime-button="node"]').disabled,true);
 assert.doesNotMatch(run('panelSettings()'),/IP-VPS|IP:3907/);
 const page=run('websiteDetail()');
 for(const tab of ['config','app','databases','logs','danger'])assert.ok(page.includes('website-panel-'+tab));
 const panels=['config','app'].map(key=>({...element(),dataset:{websitePanel:key}}));
 const tabs=['config','app'].map(key=>({...element(),dataset:{tab:key}}));
 elements.set('[data-website-panel]',panels);elements.set('.website-tabs [role="tab"]',tabs);
 elements.set('[data-website-panel="app"]',panels[1]);run("selectWebsiteTab('app',false);selectWebsiteTab('app',true)");
 assert.equal(panels[0].hidden,true);assert.equal(panels[1].hidden,false);assert.equal(tabs[1]['aria-selected'],'true');assert.equal(context.location.assigned,'/website/nas_test/app');
 // Completing a job while its dialog is open must retain its complete log.
 for(const sel of ['#job-dialog','#job-title','#job-detail','#job-log'])elements.set(sel,element());
 elements.get('#job-dialog').open=true;
 context.fetch=async()=>({ok:true,json:async()=>({id:'job1',label:'install · node 4',status:'running',log:'Downloading...\n'})});
 run("openJob='job1'");await run('refreshJobDetail()');
 context.fetch=async()=>({ok:true,json:async()=>({id:'job1',label:'install · node 4',status:'done',log:'Downloading...\nFinished\n'})});
 await run('refreshJobDetail()');assert.match(elements.get('#job-detail').innerHTML,/id="job-log"/);assert.match(elements.get('#job-log').textContent,/Finished/);
 // Reserve the new tab synchronously, before fetching a one-use signon ticket.
 const order=[],tab={opener:{},location:{replace(url){order.push('navigate');assert.equal(url,'https://panel.example.test/database-admin/signon?ticket=one-use');}},close(){order.push('close');}};
 context.window={open(){order.push('open');return tab;}};
 context.fetch=async()=>{order.push('fetch');return {ok:true,json:async()=>({url:'/database-admin/signon?ticket=one-use'})};};
 context.target={dataset:{action:'database-login',database:'db1'},disabled:false};
 await run('managementAction(target)');assert.deepEqual(order,['open','fetch','navigate']);assert.equal(tab.opener,null);
 assert.equal(context.target.disabled,false);
 // Access can be disabled independently from database management.
 assert.match(run('phpmyadminSettings()'),/id="pma-enabled"[^>]*checked/);
 run("state.phpmyadmin.enabled=false;state.runtimes.push({kind:'mariadb',version:'13.1'});state.databases=[{id:'db1',name:'db1',user:'db1',site_id:'nas_test'}]");
 assert.doesNotMatch(run('phpmyadminSettings()'),/id="pma-enabled"[^>]*checked/);
 const disabledPma=run('databaseSection()');
 assert.match(disabledPma,/data-action="database-login"[^>]*disabled/);
 assert.doesNotMatch(disabledPma,/data-action="database-password"[^>]*disabled/);
 assert.doesNotMatch(disabledPma,/data-action="database-new"[^>]*disabled/);
 run("state.phpmyadmin.enabled=true;state.databases=[]");
 // PHP settings are a separate scoped domain tab; limits come from backend metadata.
 run(`state.php={versions:['8.6'],defaults:{memory_limit_mb:96,upload_max_filesize_mb:2,post_max_size_mb:8,max_execution_time:30,max_input_time:60,fastcgi_read_timeout:60},fields:{memory_limit_mb:{min:16,max:4096}}};state.sites[0].runtime='php';state.sites[0].version='8.6';state.sites[0].php={memory_limit_mb:128};`);
 const phpPage=run('websiteDetail()');assert.match(phpPage,/website-tab-php/);assert.match(phpPage,/name="memory_limit_mb" value="128"/);assert.doesNotMatch(phpPage,/website-panel-app/);
 run(`phpExtensionVersion='8.6';phpExtensionCache['8.6']={extensions:[{name:'mysql',installed:true,fpm:true,cli:true,disable_blocker:'Required by phpMyAdmin',uninstall_blocker:'Required by phpMyAdmin'}]};`);
 const extensions=run('phpExtensionRows()');assert.match(extensions,/data-command="disable" disabled/);assert.match(extensions,/data-command="uninstall"[^>]* disabled/);
 // The domain File Manager shortcut must open its configured document root.
 assert.doesNotMatch(fs.readFileSync(path.join(root,'static/app.js'),'utf8'),/function confirm\(/);
 const full=fs.readFileSync(path.join(root,'static/app.js'),'utf8');
 const clickStart=full.indexOf("document.addEventListener('click', ")+"document.addEventListener('click', ".length;
 const boundary=full.indexOf("\ndocument.addEventListener('input'",clickStart);
 const handler=vm.runInContext('('+full.slice(clickStart,boundary).replace(/;\s*$/,'').slice(0,-1)+')',context);
 context.fileAction=async()=>{};context.confirmDiscardEditor=()=>true;context.fileSelection=new Set();context.pendingFile='';
 await handler({target:{closest(){return {dataset:{action:'site-files',id:'nas_test'}};}}});
 assert.equal(context.location.assigned,'/website/nas_test/files');
 // Installer credentials enter management directly, including a stale legacy flag.
 for(const name of ['#login','#shell','#main'])elements.set(name,element());
 const originalRefresh=context.refresh;let entered=0;context.refresh=async()=>{entered++;};
 run("renderedPageKey='old-page';renderedPageHTML='old-markup'");
 await run("enterSession({csrf:'login-csrf',first_login:true})");
 assert.equal(elements.get('#shell').hidden,false);assert.equal(elements.get('#login').hidden,true);
 assert.equal(run('authenticated'),true);assert.equal(run('csrf'),'login-csrf');assert.equal(entered,1);
 assert.equal(run('renderedPageHTML'),'');context.refresh=originalRefresh;
 assert.doesNotMatch(fs.readFileSync(path.join(root,'static/index.html'),'utf8'),/first-login-dialog/);
 // MCP configuration exposes separate role endpoints and no browser deploy button.
 run("mcpState={modes:{management:false,development:false},tokens:[],proposals:[],audit:[]}");
 const mcpPage=run('mcpSettingsContent()');assert.match(mcpPage,/\/mcp\/management/);assert.match(mcpPage,/\/mcp\/development/);assert.match(mcpPage,/name="destructive"/);assert.doesNotMatch(mcpPage,/data-action="(?:mcp-apply|dev-apply)"/);
 // File deletion is a Yes/No choice with an unchecked permanent option, no typed path.

 for(const sel of ['#fm-operation-form','#fm-operation-title','#fm-operation-source','#fm-operation-error','#fm-operation-overwrite','[name="destination"]','#fm-operation-destination','#fm-operation-permanent','#fm-operation-no','#fm-operation-yes','#fm-operation-label','#fm-operation-note','#fm-operation-dialog'])elements.set(sel,element());
 elements.get('#fm-operation-form').reset=()=>{};elements.get('#fm-operation-form').querySelector=s=>document.querySelector(s);
 elements.get('#fm-operation-no').focus=()=>{};
 elements.get('[name="destination"]').focus=()=>{};
 elements.get('#fm-operation-dialog').showModal=()=>{};
 run("fileSite='nas_test';uploadState.active=false;state.jobs=[];openFileDialog('delete',['public/file'])");
 assert.equal(elements.get('#fm-operation-destination').hidden,true);
 assert.equal(elements.get('[name="destination"]').required,false);
 assert.equal(elements.get('#fm-operation-permanent').hidden,false);
 assert.equal(elements.get('#fm-operation-no').textContent,'Tidak');
 assert.equal(elements.get('#fm-operation-yes').textContent,'Ya');
 assert.match(elements.get('#fm-operation-note').textContent,/30 hari/);
 context.window.confirm=()=>false;run('pageDirty=true');run("navigate('/databases')");assert.notEqual(context.location.assigned,'/databases');context.window.confirm=()=>true;run("navigate('/databases')");assert.equal(context.location.assigned,'/databases');assert.equal(run('pageDirty'),false);
 // File Manager is scoped to website details and exposes native context actions.
 context.location.pathname='/website/nas_test/files';
 run("state.jobs=[];fileSite='nas_test';fileSelection.clear();fileSelection.add('archive.zip')");
 assert.equal(run('isFileManagerPage()'),true);
 assert.doesNotMatch(run('fileManagerPage()'),/id="file-site"/);
 assert.match(run('websiteDetail()'),/website-panel-files/);
 const fileMenu=run("fileItemMenu({name:'archive.zip',directory:false,symlink:false},true)");
 for(const action of ['fm-copy-selected','fm-cut-selected','fm-rename','fm-extract','fm-compress','fm-chmod','fm-delete'])assert.ok(fileMenu.includes(action));
 const linkMenu=run("fileItemMenu({name:'link',directory:false,symlink:true},true)");
 assert.doesNotMatch(linkMenu,/href="\/api\/files\/download/);
 assert.match(linkMenu,/data-action="open-file"[^>]*disabled/);
 assert.equal(run("fileManagerURL('nas_test')"),'/website/nas_test/files');
 // Log updates preserve reading position and focus even when new output arrives.
 const websiteLog=element();Object.assign(websiteLog,{textContent:'old output',scrollTop:120,scrollLeft:8,scrollHeight:1000,clientHeight:300,matches:()=>true,contains:()=>false});elements.set('#website-log',websiteLog);
 context.window.getSelection=()=>({isCollapsed:true});run("updateWebsiteLog('new output')");assert.equal(websiteLog.scrollTop,120);assert.equal(websiteLog.scrollLeft,8);
 // Loading a fresh page seeds old completion history without emitting save toasts.
 for(const sel of ['#notification-count','#notification-dot','#notification-preview'])elements.set(sel,element());
 const notices=[];context.toast=(message,error)=>notices.push({message,error});context.document.activeElement={tagName:'BODY'};
 context.render=()=>{};context.location.pathname='/databases';
 const past={id:'past-completed',status:'done',label:'website_update'};
 context.api=async()=>({jobs:[past],sites:[]});run("authenticated=true;openJob='';jobsInitialized=false;seenJobs.clear();state={jobs:[]}");
 await run('refresh()');assert.equal(notices.length,0);
 const next={id:'new-work',status:'running',label:'website_update'};context.api=async()=>({jobs:[past,next],sites:[]});await run('refresh()');
 next.status='done';await run('refresh()');assert.equal(notices.length,1);
 console.log('PASS UI runtime toggle, dependency blocker, real IP, domain tabs, completed log retention phpMyAdmin new tab and direct post-login entry');
}
main().catch(error=>{console.error(error);process.exitCode=1;});
