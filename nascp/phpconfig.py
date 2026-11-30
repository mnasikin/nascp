"""Validated PHP pool settings and version-scoped packaged extensions."""
import os
import re
import subprocess
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

OPERATIONS={'php_settings','php_extensions','php_extension'}
# Finite bounds keep accidental inputs reviewable; these are PHP limits, not VPS quotas.
FIELDS={
 'memory_limit_mb':(96,16,4096), 'upload_max_filesize_mb':(2,1,2048),
 'post_max_size_mb':(8,1,2048), 'max_execution_time':(30,0,3600),
 'max_input_time':(60,0,3600), 'max_input_vars':(1000,100,50000),
 'max_file_uploads':(20,1,200), 'request_terminate_timeout':(0,0,3600),
 'fastcgi_read_timeout':(60,1,3600), 'pm_max_children':(2,1,20),
 'pm_max_requests':(300,1,10000), 'pm_process_idle_timeout':(10,1,300),
 'session_gc_maxlifetime':(1440,60,604800),
}
DEFAULTS={key:value[0] for key,value in FIELDS.items()}
DEFAULTS.update(display_errors=False,log_errors=True,file_uploads=True,timezone='UTC')
EXTENSIONS={
 'apcu':['apcu'], 'bcmath':['bcmath'], 'bz2':['bz2'], 'curl':['curl'],
 'dba':['dba'], 'enchant':['enchant'], 'gd':['gd'], 'gmp':['gmp'],
 'igbinary':['igbinary'], 'imagick':['imagick'], 'imap':['imap'],
 'intl':['intl'], 'ldap':['ldap'], 'mbstring':['mbstring'],
 'memcached':['memcached'], 'mongodb':['mongodb'],
 'mysql':['mysqlnd','mysql','mysqli','pdo_mysql'], 'odbc':['odbc','pdo_odbc'],
 'opcache':['opcache'], 'pgsql':['pgsql','pdo_pgsql'], 'pspell':['pspell'],
 'redis':['redis'], 'soap':['soap'], 'sqlite3':['sqlite3','pdo_sqlite'],
 'tidy':['tidy'], 'xml':['dom','simplexml','xml','xmlreader','xmlwriter','xsl'],
 'yaml':['yaml'], 'zip':['zip'],
}


def settings(site, supplied=None):
    current=site.get('php',{})
    if not isinstance(current,dict):raise ValueError('Invalid PHP configuration.')
    value={**DEFAULTS,**current}
    if supplied is not None:
        if not isinstance(supplied,dict) or set(supplied)-set(DEFAULTS):raise ValueError('PHP option is not allowed.')
        value.update(supplied)
    if set(value)-set(DEFAULTS):raise ValueError('PHP option is not allowed.')
    for key,(_,low,high) in FIELDS.items():
        if type(value[key]) is not int or not low<=value[key]<=high:raise ValueError('Nilai PHP di luar batas: '+key)
    for key in ('display_errors','log_errors','file_uploads'):
        if type(value[key]) is not bool:raise ValueError('PHP option must be a boolean: '+key)
    if not value['upload_max_filesize_mb']<value['post_max_size_mb']<=value['memory_limit_mb']:
        raise ValueError('Upload size must be smaller than POST size; POST must not exceed the memory limit.')
    timezone=value['timezone']
    if not isinstance(timezone,str) or len(timezone)>80 or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_+./-]*',timezone):raise ValueError('Invalid PHP timezone.')
    try:ZoneInfo(timezone)
    except (ValueError,ZoneInfoNotFoundError):raise ValueError('Invalid PHP timezone.') from None
    return value


def pool_values(site):
    v=settings(site)
    lines=[f'pm.max_children = {v["pm_max_children"]}',f'pm.max_requests = {v["pm_max_requests"]}',
           f'pm.process_idle_timeout = {v["pm_process_idle_timeout"]}s',f'request_terminate_timeout = {v["request_terminate_timeout"]}s']
    for key in ('memory_limit','upload_max_filesize','post_max_size'):
        lines.append(f'php_admin_value[{key}] = {v[key+"_mb"]}M')
    for key in ('max_execution_time','max_input_time','max_input_vars','max_file_uploads'):
        lines.append(f'php_admin_value[{key}] = {v[key]}')
    lines += [f'php_admin_value[session.gc_maxlifetime] = {v["session_gc_maxlifetime"]}',f'php_admin_value[date.timezone] = {v["timezone"]}']
    for key in ('display_errors','log_errors','file_uploads'):
        lines.append(f'php_admin_flag[{key}] = {"on" if v[key] else "off"}')
    return '\n'.join(lines)+'\n'


def versions(a,state):
    result={r['version'] for r in state['runtimes'] if r['kind']=='php' and r['version'] in a.CATALOG['php']}
    if state.get('pma_installed'):result.add(a.management.PMA_PHP)
    return sorted(result,key=lambda v:tuple(map(int,v.split('.'))),reverse=True)


def validate_version(a,state,version):
    if not isinstance(version,str) or version not in versions(a,state):raise ValueError('Choose an installed PHP version.')


def metadata(a,state):
    return {'versions':versions(a,state),'defaults':DEFAULTS,'fields':{k:{'min':v[1],'max':v[2]} for k,v in FIELDS.items()}}


def extension_blocker(a,state,version,name,command):
    if command not in ('disable','uninstall'):return ''
    if version==a.management.PMA_PHP and state.get('pma_installed') and name in ('mysql','mbstring','xml'):
        return 'This extension is required by phpMyAdmin.'
    if name=='opcache' and command=='uninstall':return 'OPcache is part of the runtime; use Disable if needed.'
    if name=='mysql' and any(s['runtime']=='php' and s['version']==version and any(db['site_id']==s['id'] for db in state.get('databases',[])) for s in state['sites']):
        return 'MySQL extensions are used by a website database on this PHP version.'
    return ''


def inventory(a,state,version):
    validate_version(a,state,version)
    packages=['php'+version+'-'+name for name in EXTENSIONS]
    installed=set();available=set()
    if not a.DEMO:
        result=subprocess.run(['dpkg-query','-W','-f=${Package} ${db:Status-Status}\n',*packages],text=True,capture_output=True,timeout=30)
        installed={line.split()[0] for line in result.stdout.splitlines() if line.endswith(' installed')}
        output=a.run('env','LC_ALL=C','apt-cache','policy',*packages)
        package=''
        for line in output.splitlines():
            if line and not line[0].isspace():package=line.rstrip(':').split(':')[0]
            elif line.strip().startswith('Candidate:') and line.split(':',1)[1].strip()!='(none)':available.add(package)
    result=[]
    for name,modules in EXTENSIONS.items():
        package='php'+version+'-'+name
        present=package in installed if not a.DEMO else name in state.get('php_extensions',{}).get(version,{'mysql':True,'opcache':True})
        configs=[m for m in modules if (Path('/etc/php')/version/'mods-available'/(m+'.ini')).is_file()] if not a.DEMO else modules
        status={}
        for sapi in ('fpm','cli'):
            status[sapi]=present and bool(configs) and all(any(p.is_symlink() and p.resolve()==Path('/etc/php')/version/'mods-available'/(m+'.ini') for p in (Path('/etc/php')/version/sapi/'conf.d').glob('*-'+m+'.ini')) for m in configs) if not a.DEMO else present and state.get('php_extensions',{}).get(version,{}).get(name,True)
        result.append({'name':name,'installed':present,'available':package in available or a.DEMO,'modules':configs,**status,
                       'disable_blocker':extension_blocker(a,state,version,name,'disable'),'uninstall_blocker':extension_blocker(a,state,version,name,'uninstall')})
    return {'version':version,'extensions':result}


def reload_fpm(a,version):
    a.run('php-fpm'+version,'-t')
    if list((Path('/etc/php')/version/'fpm/pool.d').glob('*.conf')):a.run('systemctl','reload-or-restart','php'+version+'-fpm')


def change_extension(a,state,request):
    version,name,command=(request.get(k) for k in ('version','extension','command'))
    validate_version(a,state,version)
    if not isinstance(name,str) or name not in EXTENSIONS or command not in ('install','uninstall','enable','disable'):raise ValueError('Invalid PHP extension operation.')
    blocker=extension_blocker(a,state,version,name,command)
    if blocker:raise ValueError(blocker)
    item=next(e for e in inventory(a,state,version)['extensions'] if e['name']==name)
    if command!='install' and not item['installed']:raise ValueError('The PHP extension is not installed.')
    if a.DEMO:
        extensions=state.setdefault('php_extensions',{}).setdefault(version,{'mysql':True,'opcache':True})
        if command=='uninstall':extensions.pop(name,None)
        else:extensions[name]=command!='disable'
        return
    package='php'+version+'-'+name
    if command=='install':
        os.environ['DEBIAN_FRONTEND']='noninteractive'
        a.run('apt-get','update')
        if not next(e for e in inventory(a,state,version)['extensions'] if e['name']==name)['available']:raise ValueError('The extension package is unavailable for this PHP version.')
        a.run('apt-get','install','-y','--no-install-recommends','--no-remove',package)
        item=next(e for e in inventory(a,state,version)['extensions'] if e['name']==name)
    if command=='uninstall':
        preview=a.run('env','LC_ALL=C','apt-get','-s','remove',package)
        removed={line.split()[1] for line in preview.splitlines() if line.startswith('Remv ')}
        if removed-{package}:raise ValueError('Other extensions depend on this package. Remove those extensions first.')
        a.run('apt-get','remove','-y',package)
        reload_fpm(a,version)
        return
    if not item['modules']:raise ValueError('Extension module configuration was not found.')
    # Restore exact conf.d entries if the toggled configuration cannot reload.
    previous={}
    for sapi in ('fpm','cli'):
        directory=Path('/etc/php')/version/sapi/'conf.d'
        previous[sapi]={p.name:('link',os.readlink(p),None) if p.is_symlink() else ('file',p.read_bytes(),p.stat().st_mode&0o777) for p in directory.glob('*.ini')}
    try:
        for sapi in ('fpm','cli'):a.run('phpdismod' if command=='disable' else 'phpenmod','-v',version,'-s',sapi,*item['modules'])
        reload_fpm(a,version)
    except Exception:
        for sapi,entries in previous.items():
            directory=Path('/etc/php')/version/sapi/'conf.d'
            for path in directory.glob('*.ini'):path.unlink()
            for filename,(kind,value,mode) in entries.items():
                path=directory/filename
                if kind=='link':path.symlink_to(value)
                else:path.write_bytes(value);path.chmod(mode)
        reload_fpm(a,version)
        raise


def dispatch(a,state,request):
    op=request['op']
    if op=='php_extensions':return inventory(a,state,request.get('version'))
    if op=='php_settings':
        site=a.management.site_for(state,request)
        if site['runtime']!='php':raise ValueError('This website does not use PHP.')
        if not isinstance(request.get('settings'),dict):raise ValueError('Invalid PHP configuration.')
        value=settings(site,request['settings'])
        a.management.update_website(a,state,site,{'php':value})
    else:change_extension(a,state,request)
    label=site['domain'] if op=='php_settings' else request['version']+' · '+request['extension']+' · '+request['command']
    state['events'].insert(0,op+' · '+label)
    state['events']=state['events'][:30];a.save(state)
    return {'ok':True}
