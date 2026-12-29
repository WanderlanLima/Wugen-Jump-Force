# Envio completo contra um GitHub de mentira: python teste.py PASTA_VAZIA (com app/enviar_jump_force.py dentro)
import sys,os,json,threading,hashlib,io,zipfile,builtins,getpass,time
from http.server import *
from pathlib import Path
W=Path(sys.argv[1]).resolve(); sys.path.insert(0,str(W/'app')); import enviar_jump_force as J
C=J.long_path(W)/'MUGEN'/'Chars'; C.mkdir(parents=True)
def ch(p,name,author='x',enc='utf-8',extra=(),miss=False,spr=None):
    d=C.joinpath(*p.split('/')); d.mkdir(parents=True,exist_ok=True); n=d.name; spr=spr or 'a.sff'
    (d/f'{n}.def').write_bytes(f'; c\n[Info]\nname = "{name}"\ndisplayname="{name}" ; oi\nauthor = "{author}"\n[Files]\ncmd = a.cmd\nanim = a.air\nsprite = {spr}\n'.encode(enc))
    for f in ('a.cmd','a.air')+(() if miss else (spr,)): (d/f).write_bytes(os.urandom(300000))
    for e in extra:(d/e).write_bytes(b'x')
ch('Goku','Goku','Stardust Style',extra=['jogo.exe','Thumbs.db']); ch('Lúffy D','Luffy'); ch('grupo/Goku','Goku2'); ch('Falta','F',miss=True)
ch('Japa','悟空',enc='cp932',spr='悟空.sff'); ch('Velho','V'); os.utime(C/'Velho'/'a.cmd',(86400,86400)); os.utime(C/'Velho'/'a.air',(86400,86400))
(C/'Vazia').mkdir(); (C/'x.zip').write_bytes(b'a'); (C/'Palco').mkdir(); (C/'Palco'/'p.def').write_text('[StageInfo]\n[BGdef]\nspr=a\n')
deep=C/'Japa'
for k in range(6): deep=deep/('pasta-comprida-'*4+str(k))
deep.mkdir(parents=True); (deep/'fundo.txt').write_text('oi'); assert len(str(deep))>300
S=dict(readme=False,rels=[],n=0,cut=2,log=[],e500=1)
class H(BaseHTTPRequestHandler):
    protocol_version='HTTP/1.1'
    def log_message(s,*a):pass
    def out(s,c,o=None):
        b=b'' if o is None else json.dumps(o).encode(); s.send_response(c); s.send_header('Content-Length',str(len(b))); s.end_headers(); s.wfile.write(b)
    def go(s):
        m,p=s.command,s.path; base='/repos/'+J.REPO
        n=int(s.headers.get('Content-Length') or 0); up=p.startswith('/up/')
        if s.headers['Authorization']!='Bearer ghp_bom': s.rfile.read(n); return s.out(401,{'message':'Bad credentials'})
        if up:
            i=int(p.split('/')[2].split('?')[0]); name=p.split('name=')[1]; r=S['rels'][i]; S['n']+=1
            if S['n']==S['cut']:
                s.rfile.read(n//2); r['a'].append(dict(id=S['n'],name=name,size=0,state='starter',digest=None)); s.connection.close(); s.close_connection=True; return
            b=s.rfile.read(n)
            if any(a['name']==name for a in r['a']): return s.out(422,{'message':'Validation Failed','errors':[{'code':'already_exists'}]})
            a=dict(id=S['n'],name=name,size=len(b),state='uploaded',digest='sha256:'+hashlib.sha256(b).hexdigest()); r['a'].append(a); r['b'][name]=b; S['log'].append(name); return s.out(201,a)
        b=s.rfile.read(n); q=p[len(base):]
        if S['e500'] and '/assets?' in q: S['e500']-=1; return s.out(502,{'message':'x'})
        if q=='': return s.out(200,{'full_name':J.REPO,'permissions':{'push':True}})
        if q=='/contents/': return s.out(200,[]) if S['readme'] else s.out(404,{'message':'This repository is empty.'})
        if m=='PUT': S['readme']=True; return s.out(201,{})
        if q.startswith('/releases/tags/'):
            r=[r for r in S['rels'] if r['t']==q.split('/')[-1]]; return s.out(200,r[0]['j']) if r else s.out(404,{'message':'Not Found'})
        if m=='POST':
            if not S['readme']: return s.out(422,{'message':'Repository is empty.'})
            i=len(S['rels']); r=dict(t=json.loads(b)['tag_name'],a=[],b={},j=dict(id=i,upload_url=f'http://127.0.0.1:{P}/up/{i}{{?name,label}}')); S['rels'].append(r); return s.out(201,r['j'])
        if m=='DELETE':
            i=int(q.split('/')[-1])
            for r in S['rels']: r['a']=[a for a in r['a'] if a['id']!=i]
            return s.out(204)
        i=int(q.split('/')[2]); pg=int(q.split('page=')[-1]); return s.out(200,S['rels'][i]['a'][100*(pg-1):100*pg])
    do_GET=do_POST=do_PUT=do_DELETE=go
srv=ThreadingHTTPServer(('127.0.0.1',0),H); P=srv.server_port; threading.Thread(target=srv.serve_forever,daemon=True).start()
J.API=f'http://127.0.0.1:{P}'; J.PER_RELEASE=2; J.time.sleep=lambda s:None
def go(ans,tok=('ghp_bom',)):
    a=iter(ans);t=iter(tok); builtins.input=lambda q='':(print(q,end=''),next(a))[1]; getpass.getpass=lambda q='':next(t); S['log']=[]; r=J.main(); return r,list(S['log'])
f='"'+str(W/'MUGEN')+'"'; snap=lambda:sorted((str(x),x.stat().st_mtime_ns,x.stat().st_size) for x in C.rglob('*')); s0=snap()
assert go(['nada',f,'n'])==(0,[]) and not S['rels']
r,l=go([f,'s'],('\x16ghp_ruim','','ghp_bom\r')); assert r==0; print('ENVIADOS',l); assert len(l)==6 and not J.WORK.exists()
assert [x['t'] for x in S['rels']][:3]==['jump-force','jump-force-2','jump-force-3'] and all(len(x['a'])<=2 for x in S['rels'])
allz={k:v for x in S['rels'] for k,v in x['b'].items()}
z=zipfile.ZipFile(io.BytesIO(next(v for k,v in allz.items() if k.startswith('Goku-')))); print(z.namelist()); assert z.testzip() is None
assert not any(n.endswith(('.exe','.db')) for k,v in allz.items() if k.endswith('.zip') for n in zipfile.ZipFile(io.BytesIO(v)).namelist())
rep=json.loads(allz['relatorio.json']); print([(c['zip'],c['display'],c['author'],c['left_out']) for c in rep['chars']],rep['skipped']); assert str(W) not in allz['relatorio.json'].decode()
assert go([f,'s'])==(0,['relatorio.json'])
(C/'Velho'/'a.sff').write_bytes(b'novo'); r,l=go([f,'s']); assert l==['Velho.zip','relatorio.json'],l
J.SENT.unlink(); r,l=go([f,'s']); assert l==['relatorio.json'],l
s1=snap(); assert [x for x in s0 if 'Velho' not in x[0]]==[x for x in s1 if 'Velho' not in x[0]]
names=[a['name'] for x in S['rels'] for a in x['a']]; assert len(names)==len(set(names))==6 and all(a['state']=='uploaded' for x in S['rels'] for a in x['a'])
assert 'ghp_' not in ''.join(p.read_text(encoding='utf-8') for p in (W/'app').glob('*.json')); assert any(n.endswith('fundo.txt') for n in zipfile.ZipFile(io.BytesIO(allz['Japa.zip'])).namelist()); print('TUDO CERTO')
