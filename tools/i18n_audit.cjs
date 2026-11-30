'use strict';
// Audit default translations without translating domains, file contents or package output.
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),assert=require('node:assert/strict');
const root=path.resolve(__dirname,'..'),source=fs.readFileSync(path.join(root,'static/i18n.js'),'utf8');
const context=vm.createContext({localStorage:{getItem:()=>null}});
vm.runInContext(source.slice(0,source.indexOf('function translateUI()')),context);
const dictionary=vm.runInContext('english',context);
const words=/\b(?:Anda|anda|tidak|Tidak|dengan|untuk|belum|sudah|Pilih|pilih|Masuk|masuk|Keluar|keluar|Batal|batal|Tutup|tutup|Pengaturan|pengaturan|Sertifikat|sertifikat|terpasang|selesai|tersimpan|dihapus|diperlukan|contoh|perubahan|Perubahan|unggah|Buat|buat|Lihat|lihat|Kosong|kosong|Tolak|tolak)\b/;
let checked=0;
for(const [id,en] of Object.entries(dictionary)){
 assert.equal(vm.runInContext('tr('+JSON.stringify(id)+')',context),en,id);
 assert.ok(!words.test(en),'Indonesian word in default translation: '+en);checked++;
}
// Backend errors are English at the source; Indonesian remains explicit opt-in.
const native=vm.runInContext('nativeIndonesian',context);
for(const [en,id] of Object.entries(native)){
 vm.runInContext("language='en'",context);
 assert.equal(vm.runInContext('tr('+JSON.stringify(en)+')',context),en);
 assert.ok(!words.test(en),'Indonesian word in native message: '+en);
 vm.runInContext("language='id'",context);
 assert.equal(vm.runInContext('tr('+JSON.stringify(en)+')',context),id);checked++;
}
vm.runInContext("language='en'",context);
for(const file of fs.readdirSync(path.join(root,'static')).filter(n=>n.endsWith('.js')&&n!=='i18n.js')){
 const text=fs.readFileSync(path.join(root,'static',file),'utf8');
 for(const match of text.matchAll(/\btr\(\s*('(?:\\.|[^'\\])*'|"(?:\\.|[^"\\])*")/g)){
  const value=vm.runInNewContext(match[1]);
  assert.ok(!words.test(vm.runInContext('tr('+JSON.stringify(value)+')',context)),file+': missing translation: '+value);checked++;
 }
}
// Exercise the actual dynamically rendered approval card in both panel languages.
context.esc=value=>String(value??'');context.jobLabels={file_action:'File action'};
vm.runInContext(fs.readFileSync(path.join(root,'static/nasai.js'),'utf8'),context);
vm.runInContext("nasaiMessages=[{role:'user',content:'Edit website'}];nasaiActions=[{id:'test-review',name:'nascp_file_action',arguments:{path:'public/index.html'}}]",context);
for(const [lang,reject,apply] of [['en','Reject','Apply'],['id','Tolak','Terapkan']]){
 vm.runInContext('language='+JSON.stringify(lang),context);
 const html=vm.runInContext('nasaiTranscript()',context);
 assert.match(html,new RegExp('data-nasai-decision="false"[^>]*>'+reject+'</button>'));
 assert.match(html,new RegExp('data-nasai-decision="true"[^>]*>'+apply+'</button>'));
}
vm.runInContext("language='en'",context);
for(const placeholder of ['contoh.com','admin@contoh.com','panel.contoh.com'])
 assert.ok(!vm.runInContext('tr('+JSON.stringify(placeholder)+')',context).includes('contoh'));
vm.runInContext("language='id'",context);
assert.equal(vm.runInContext("tr('Security Settings')",context),'Pengaturan keamanan');
assert.equal(vm.runInContext("tr('Cancel')",context),'Batal');
assert.equal(vm.runInContext("tr('Website example.test added')",context),'Website example.test ditambahkan');
assert.equal(vm.runInContext("tr('node 24 installed successfully (simulated)')",context),'node 24 berhasil dipasang (simulasi)');
assert.match(fs.readFileSync(path.join(root,'static/index.html'),'utf8'),/<html lang="en">/);
console.log('PASS English-default catalog/literal/placeholder audit ('+checked+' strings), Indonesian opt-in and initial English HTML.');
