'use strict';
let phpExtensionVersion='',phpExtensionCache={},phpExtensionLoading=false;
const phpLabels={memory_limit_mb:'Memory limit (MiB)',upload_max_filesize_mb:'Maksimal upload per file (MiB)',post_max_size_mb:'Maksimal POST (MiB)',max_execution_time:'Waktu eksekusi (detik)',max_input_time:'Waktu input (detik)',fastcgi_read_timeout:'Timeout Nginx/FastCGI (detik)',request_terminate_timeout:'Batas request FPM (detik)',max_input_vars:'Maksimal variabel input',max_file_uploads:'Maksimal jumlah file upload',pm_max_children:'Maksimal worker FPM',pm_max_requests:'Request sebelum worker didaur ulang',pm_process_idle_timeout:'Worker idle timeout (detik)',session_gc_maxlifetime:'Masa berlaku sesi (detik)'};
function phpInput(name,value){const bounds=state.php?.fields?.[name]||{};return `<label>${tr(phpLabels[name])}<input type="number" name="${name}" value="${esc(value)}" min="${bounds.min??0}" max="${bounds.max??4096}" step="1" required></label>`;}
function phpSettingsPanel(site){
 const values={...state.php?.defaults,...site.php},primary=['memory_limit_mb','upload_max_filesize_mb','post_max_size_mb','max_execution_time','max_input_time','fastcgi_read_timeout'];
 return `<div id="website-panel-php" role="tabpanel" aria-labelledby="website-tab-php" data-website-panel="php" hidden><section class="panel settings-card"><h2>${tr('Konfigurasi PHP website')}</h2><p>${tr('Berlaku hanya untuk pool FPM website ini. Konfigurasi CLI dan website lain tidak berubah.')}</p><form id="php-settings" data-managed-form><input type="hidden" name="id" value="${site.id}"><div class="form-grid">${primary.map(name=>phpInput(name,values[name])).join('')}</div><p class="muted">${tr('Upload harus lebih kecil dari POST; POST tidak melebihi memory limit. Batas Nginx disesuaikan otomatis.')}</p><details class="php-advanced"><summary>${tr('Pengaturan lanjutan PHP & FPM')}</summary><div class="form-grid">${Object.keys(phpLabels).filter(name=>!primary.includes(name)).map(name=>phpInput(name,values[name])).join('')}<label>${tr('Timezone PHP')}<input name="timezone" value="${esc(values.timezone||'UTC')}" placeholder="Asia/Makassar" maxlength="80" required></label></div></details><div class="php-flags">${[['file_uploads','Izinkan upload PHP'],['log_errors','Catat error PHP'],['display_errors','Tampilkan error di website']].map(([name,label])=>`<label class="checkbox-label"><input type="checkbox" name="${name}" ${values[name]?'checked':''}><span>${tr(label)}</span></label>`).join('')}</div><p class="muted">${tr('Nilai timeout PHP/FPM 0 menonaktifkan batas terkait. Worker dan memory limit yang tinggi meningkatkan penggunaan RAM VPS.')}</p><div class="dialog-actions"><span id="php-dirty" class="muted" hidden>${tr('Perubahan belum disimpan.')}</span><button type="submit" class="button primary" ${busy()?'disabled':''}>${tr('Simpan konfigurasi PHP')}</button></div></form></section></div>`;
}
function phpExtensionsPage(){
 const versions=state.php?.versions||state.runtimes.filter(r=>r.kind==='php').map(r=>r.version);
 if(!versions.length)return '';
 if(!versions.includes(phpExtensionVersion))phpExtensionVersion=versions[0];
 return `<section class="panel settings-card php-extensions"><div class="panel-head inline-panel-head"><div><h2>${tr('Ekstensi PHP per versi')}</h2><p>${tr('Perubahan ekstensi berlaku untuk seluruh website dengan versi PHP ini, termasuk CLI.')}</p></div><button class="button subtle" data-action="php-extensions-refresh">${icon('refresh')} ${tr('Perbarui')}</button></div><label>${tr('Versi PHP terpasang')}<select id="php-extension-version">${versions.map(version=>`<option value="${esc(version)}" ${version===phpExtensionVersion?'selected':''}>PHP ${esc(version)}${version==='8.3'&&state.phpmyadmin?.installed?' · phpMyAdmin':''}</option>`).join('')}</select></label><div id="php-extension-list">${phpExtensionRows()}</div><p class="muted">${tr('Modul bawaan PHP tetap dikelola paket runtime. Hanya paket ekstensi dari repository resmi yang digunakan; progres tersedia di Notifikasi.')}</p></section>`;
}
function phpExtensionRows(){
 const data=phpExtensionCache[phpExtensionVersion];
 if(!data)return `<p class="muted">${tr('Memuat ekstensi PHP…')}</p>`;
 if(data.error)return `<p class="form-error">${esc(tr(data.error))}</p>`;
 return `<div class="table-wrap"><table><thead><tr><th>${tr('EKSTENSI')}</th><th>FPM</th><th>CLI</th><th>${tr('KELOLA')}</th></tr></thead><tbody>${data.extensions.map(extension=>{const enabled=extension.fpm&&extension.cli,command=enabled?'disable':'enable',blocker=enabled?extension.disable_blocker:'',disabled=busy();return `<tr><td><strong>${esc(extension.name)}</strong>${!extension.installed?`<small class="cell-note">${tr(extension.available?'Belum terpasang':'Tidak tersedia untuk versi ini')}</small>`:''}${extension.disable_blocker?`<small class="cell-note">${esc(tr(extension.disable_blocker))}</small>`:''}</td><td><span class="badge ${extension.fpm?'':'paused'}">${tr(extension.fpm?'Aktif':'Nonaktif')}</span></td><td><span class="badge ${extension.cli?'':'paused'}">${tr(extension.cli?'Aktif':'Nonaktif')}</span></td><td><div class="database-actions">${extension.installed?`<button class="button subtle" data-action="php-extension" data-extension="${extension.name}" data-command="${command}" ${disabled||blocker?'disabled':''}>${tr(enabled?'Nonaktifkan':'Aktifkan')}</button><button class="button subtle danger" data-action="php-extension" data-extension="${extension.name}" data-command="uninstall" title="${esc(tr(extension.uninstall_blocker||''))}" ${disabled||extension.uninstall_blocker?'disabled':''}>Uninstall</button>`:`<button class="button" data-action="php-extension" data-extension="${extension.name}" data-command="install" ${disabled||!extension.available?'disabled':''}>${tr('Pasang')}</button>`}</div></td></tr>`;}).join('')}</tbody></table></div>`;
}
async function loadPHPExtensions(force=false){
 if(page()!=='runtimes'||!$('#php-extension-list')||phpExtensionLoading||busy())return;
 const version=phpExtensionVersion,cached=phpExtensionCache[version];
 if(!force&&cached&&Date.now()-cached.loaded<60000)return;
 phpExtensionLoading=true;
 try{const result=await api('action',{op:'php_extensions',version});phpExtensionCache[version]={...result,loaded:Date.now()};}
 catch(error){phpExtensionCache[version]={error:error.message,loaded:Date.now()};}
 finally{phpExtensionLoading=false;if(page()==='runtimes'&&$('#php-extension-list')){$('#php-extension-list').innerHTML=phpExtensionRows();if(version!==phpExtensionVersion)loadPHPExtensions();}}
}
function bindPHPForms(){
 document.addEventListener('change',event=>{if(event.target.id==='php-extension-version'){phpExtensionVersion=event.target.value;$('#php-extension-list').innerHTML=phpExtensionRows();loadPHPExtensions();}});
 document.addEventListener('click',event=>{
  const button=event.target.closest('[data-action]');if(!button)return;
  if(button.dataset.action==='php-extensions-refresh')loadPHPExtensions(true);
  if(button.dataset.action==='php-extension'){
   const version=phpExtensionVersion,extension=button.dataset.extension,command=button.dataset.command;
   confirmDialog(tr('Ubah ekstensi PHP?'),`PHP ${version} · ${extension} · ${command}. `+tr('Perubahan berlaku untuk FPM dan CLI pada versi ini. Website yang memakai versi PHP ini dapat terdampak.'),async()=>{await action({op:'php_extension',version,extension,command});delete phpExtensionCache[version];});
  }
 });
 document.addEventListener('submit',event=>{
  if(event.target.getAttribute('id')!=='php-settings')return;
  event.preventDefault();const values=new FormData(event.target),settings={};
  Object.keys(phpLabels).forEach(name=>settings[name]=Number(values.get(name)));
  for(const name of ['file_uploads','log_errors','display_errors'])settings[name]=values.get(name)==='on';
  settings.timezone=values.get('timezone');const id=values.get('id');
  confirmDialog(tr('Simpan konfigurasi PHP?'),tr('Pool FPM website dan konfigurasi Nginx akan diperbarui. Website lain mempertahankan pengaturannya.'),async()=>{
   await api('action',{op:'php_settings',id,settings});pageDirty=false;delete websiteLive[id];toast(tr('Pekerjaan dimulai. Status diperbarui otomatis.'));await refresh(true);
  });
 });
}
