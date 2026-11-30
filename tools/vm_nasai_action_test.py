"""Confirm a real Management mutation through NasAI, using the pending-test provider fixture."""
import http.cookiejar
import json
from pathlib import Path
import ssl
import time
import urllib.request


def main():
    client=json.loads(Path('/root/nascp-v014-ui.json').read_text());base=client['base']
    context=ssl.create_default_context(cafile='/etc/nascp/panel.crt');csrf=''
    opener=urllib.request.build_opener(urllib.request.HTTPSHandler(context=context),urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    def request(path,payload=None):
        r=urllib.request.Request(base+path,data=None if payload is None else json.dumps(payload).encode(),headers={'Content-Type':'application/json','Origin':base,'X-CSRF-Token':csrf})
        return json.load(opener.open(r,timeout=30))
    def finish(key):
        for _ in range(100):
            job=request('/api/jobs/'+key)
            if job['status']=='done':return
            if job['status']=='error':raise RuntimeError(job.get('error'))
            time.sleep(.2)
        raise TimeoutError('NasAI job did not finish')
    csrf=request('/api/login',{'username':'admin','password':client['password']})['csrf']
    domain='proposed.example.test';before=request('/api/state')['sites']
    assert not any(s['domain']==domain for s in before),'Fixture domain already exists; refusing to touch it'
    request('/api/mcp/mode',{'mode':'management','enabled':True});config=request('/api/nasai')
    settings={k:config[k] for k in ('provider','base_url','model','files','destructive')};settings.update(enabled=True,api_key='')
    request('/api/nasai/config',settings);site=None
    try:
        answer=request('/api/nasai/chat',{'messages':[{'role':'user','content':'propose new website'}]})
        card=answer['actions'][0];assert card['name']=='nascp_website_create' and card['arguments']['domain']==domain
        assert not any(s['domain']==domain for s in request('/api/state')['sites'])
        result=request('/api/nasai/action',{'id':card['id'],'approve':True});finish(result['result']['job'])
        site=next(s for s in request('/api/state')['sites'] if s['domain']==domain)
        assert site['status']=='active' and site['runtime']=='php' and site['version'] and Path('/srv/nascp',site['id'],'public/index.html').exists()
        assert any(db['site_id']==site['id'] for db in request('/api/state')['databases'])
        print('PASS real NasAI chat → exact review card → approval → MCP Management job → PHP website creation with installed-runtime default and linked database.',flush=True)
    finally:
        if site:finish(request('/api/action',{'op':'website_delete','id':site['id'],'confirm':domain,'delete_databases':True})['job'])
        request('/api/nasai/config',{**settings,'enabled':False})
        request('/api/mcp/mode',{'mode':'management','enabled':False})
    assert request('/api/state')['sites']==before
    print('NASAI_REAL_ACTION_TEST_OK — fixture website removed.',flush=True)


if __name__=='__main__':main()
