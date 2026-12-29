import base64, hashlib, hmac, io, os, re, secrets, sqlite3, time
from contextlib import contextmanager, asynccontextmanager
from pathlib import Path
from datetime import datetime, timezone
from fastapi import FastAPI, Request, HTTPException, Response
from fastapi.responses import HTMLResponse, JSONResponse
from PIL import Image, ImageOps

ROOT=Path(__file__).parent
URL=os.getenv('DATABASE_URL')
LOCAL=os.getenv('RYADOM_LOCAL_TEST')=='1'
COOKIE='ryadom_session'
Image.MAX_IMAGE_PIXELS=20_000_000
if not URL and not LOCAL: raise RuntimeError('DATABASE_URL is required')
if URL:
 import psycopg
 from psycopg.rows import dict_row
@contextmanager
def db():
 if URL: c=psycopg.connect(URL, row_factory=dict_row, connect_timeout=8)
 else:
  c=sqlite3.connect(os.getenv('TEST_DB','test.sqlite3'), timeout=10); c.row_factory=sqlite3.Row; c.execute('PRAGMA foreign_keys=ON'); c.execute('BEGIN IMMEDIATE')
 try: yield c; c.commit()
 except BaseException: c.rollback(); raise
 finally: c.close()
def q(c,sql,*args): return c.execute(sql if URL else sql.replace('%s','?'),args)
def digest(s): return hashlib.sha256(s.encode()).digest()
def hash_password(p):
 salt=secrets.token_hex(16); return salt+':'+hashlib.scrypt(p.encode(),salt=bytes.fromhex(salt),n=16384,r=8,p=1).hex()
def matches(p,h):
 try:
  salt,value=h.split(':'); return hmac.compare_digest(value,hashlib.scrypt(p.encode(),salt=bytes.fromhex(salt),n=16384,r=8,p=1).hex())
 except (ValueError,TypeError): return False
DUMMY=hash_password(secrets.token_hex(24))
# Local SQLite is for automated tests only. The production instance uses PostgreSQL.
def initialize():
 s=(ROOT/'schema.sql').read_text()
 with db() as c:
  if URL:
   q(c,'SELECT pg_advisory_xact_lock(412881)')
   for statement in s.replace('BEGIN;','').replace('COMMIT;','').split(';'):
    if statement.strip(): q(c,statement)
  else: c.executescript(s.replace('bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY','INTEGER PRIMARY KEY AUTOINCREMENT').replace('bigint','INTEGER').replace('timestamptz','TEXT').replace('bytea','BLOB').replace('DEFAULT now()','DEFAULT CURRENT_TIMESTAMP').replace('octet_length(photo)','length(photo)'))
@asynccontextmanager
async def lifespan(app):
 initialize(); yield
app=FastAPI(lifespan=lifespan,docs_url=None,redoc_url=None,openapi_url=None)
@app.middleware('http')
async def guard(req,call_next):
 if req.method=='POST':
  if not req.headers.get('content-type','').startswith('application/json'): return JSONResponse({'detail':'Неверный формат запроса'},415)
  origin=req.headers.get('origin'); host=req.headers.get('host','')
  if origin and origin not in ('https://'+host,'http://'+host if LOCAL else ''): return JSONResponse({'detail':'Запрос отклонён'},403)
  try: size=int(req.headers.get('content-length','0'))
  except ValueError: size=-1
  if not 0<size<=3_100_000: return JSONResponse({'detail':'Файл слишком большой'},413)
  if len(await req.body())>3_100_000: return JSONResponse({'detail':'Файл слишком большой'},413)
 res=await call_next(req); res.headers['Cache-Control']='no-store'; res.headers['X-Content-Type-Options']='nosniff'; res.headers['Referrer-Policy']='no-referrer'; res.headers['X-Frame-Options']='DENY'; res.headers['Content-Security-Policy']="default-src 'self'; img-src 'self' blob: data:; script-src 'self'; style-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"; return res
@app.exception_handler(HTTPException)
async def errors(req, exc): return JSONResponse({'detail':exc.detail},status_code=exc.status_code)
def fail(msg,code=400): raise HTTPException(code,msg)
def user(c,req):
 token=req.cookies.get(COOKIE,'')
 if len(token)>100: fail('Войдите снова',401)
 row=q(c,'SELECT u.id,u.username,u.display_name FROM sessions s JOIN users u ON u.id=s.user_id WHERE token_hash=%s AND expires_at> CURRENT_TIMESTAMP',digest(token)).fetchone()
 if not row: fail('Войдите в чат',401)
 return dict(row)
def member(c,uid,cid):
 row=q(c,'SELECT role FROM memberships WHERE user_id=%s AND chat_id=%s',uid,cid).fetchone()
 if not row: fail('Чат не найден',404)
 return row['role']
def session(c,uid,res):
 t=secrets.token_urlsafe(32); exp=datetime.fromtimestamp(time.time()+30*86400,timezone.utc).strftime('%Y-%m-%d %H:%M:%S')
 q(c,'INSERT INTO sessions(token_hash,user_id,expires_at) VALUES(%s,%s,%s)',digest(t),uid,exp)
 res.set_cookie(COOKIE,t,max_age=30*86400,httponly=True,secure=not LOCAL,samesite='strict',path='/')
def string(d,k,maxlen):
 v=d.get(k,''); return v.strip() if isinstance(v,str) and len(v)<=maxlen else ''
# Limit repeated login and registration attempts, keyed by proxy client address or direct peer.
from collections import defaultdict,deque
from threading import Lock
attempts=defaultdict(deque); limiter=Lock()
def throttle(req):
 ip=req.client.host if req.client else 'unknown'; now=time.monotonic()
 with limiter:
  if len(attempts)>10000: attempts.clear()
  a=attempts[ip]
  while a and a[0]<now-60: a.popleft()
  if len(a)>=20: fail('Слишком много попыток. Подождите минуту.',429)
  a.append(now)
@app.get('/')
@app.get('/index.html')
def page(): return HTMLResponse((ROOT/'index.html').read_text())
@app.get('/app.js')
def js(): return Response((ROOT/'app.js').read_text(),media_type='application/javascript')
@app.get('/style.css')
def css(): return Response((ROOT/'style.css').read_text(),media_type='text/css')
@app.get('/health')
def health():
 with db() as c: q(c,'SELECT 1').fetchone()
 return {'ok':True}
@app.get('/api/state')
def state(req:Request):
 with db() as c:
  u=user(c,req); chats=[dict(r) for r in q(c,'SELECT chats.id,title,kind,role FROM chats JOIN memberships ON chats.id=chat_id WHERE user_id=%s ORDER BY chats.id',u['id'])]; return {'user':u,'chats':chats}
@app.post('/api/register')
def register(req:Request,d:dict,res:Response):
 throttle(req); name=string(d,'name',80); login=string(d,'username',64).lower(); p=d.get('password',''); code=string(d,'code',160)
 if not name or not re.fullmatch(r'[a-z0-9_.-]{3,64}',login) or not isinstance(p,str) or not 12<=len(p)<=128: fail('Укажите имя, логин латиницей и пароль от 12 символов.')
 with db() as c:
  if URL: q(c,'SELECT pg_advisory_xact_lock(412882)')
  first=q(c,'SELECT COUNT(*) AS n FROM users').fetchone()['n']==0
  bootstrap=os.getenv('SETUP_CODE','')
  if first:
   if not bootstrap or not hmac.compare_digest(code.encode(),bootstrap.encode()): fail('Неверный код первого входа',403)
  else:
   invite=q(c,'SELECT chat_id FROM invitations WHERE token_hash=%s AND used_at IS NULL AND expires_at>CURRENT_TIMESTAMP',digest(code)).fetchone()
   if not invite: fail('Приглашение недействительно или уже использовано',403)
  if q(c,'SELECT id FROM users WHERE username=%s',login).fetchone(): fail('Этот логин уже занят',409)
  uid=q(c,'INSERT INTO users(username,display_name,password_hash) VALUES(%s,%s,%s) RETURNING id',login,name,hash_password(p)).fetchone()['id']
  if first: cid=q(c,"INSERT INTO chats(title,kind,created_by) VALUES(%s,'group',%s) RETURNING id",'Наша семья',uid).fetchone()['id']; role='admin'
  else: cid=invite['chat_id']; role='member'; q(c,'UPDATE invitations SET used_at=CURRENT_TIMESTAMP WHERE token_hash=%s',digest(code))
  q(c,'INSERT INTO memberships(chat_id,user_id,role) VALUES(%s,%s,%s)',cid,uid,role); session(c,uid,res)
 return {'ok':True}
@app.post('/api/login')
def login(req:Request,d:dict,res:Response):
 throttle(req); login=string(d,'username',64).lower(); p=d.get('password','')
 if not isinstance(p,str) or len(p)>128: fail('Неверный логин или пароль',401)
 with db() as c:
  r=q(c,'SELECT id,password_hash FROM users WHERE username=%s',login).fetchone(); ok=matches(p,r['password_hash'] if r else DUMMY)
  if not r or not ok: fail('Неверный логин или пароль',401)
  session(c,r['id'],res)
 return {'ok':True}
@app.post('/api/logout')
def logout(req:Request,d:dict,res:Response):
 with db() as c: q(c,'DELETE FROM sessions WHERE token_hash=%s',digest(req.cookies.get(COOKIE,'')))
 res.delete_cookie(COOKIE,path='/'); return {'ok':True}
@app.post('/api/chats')
def create_chat(req:Request,d:dict):
 title=string(d,'title',120)
 if not title: fail('Введите название')
 with db() as c:
  u=user(c,req); cid=q(c,"INSERT INTO chats(title,kind,created_by) VALUES(%s,'group',%s) RETURNING id",title,u['id']).fetchone()['id']; q(c,"INSERT INTO memberships(chat_id,user_id,role) VALUES(%s,%s,'admin')",cid,u['id']); return {'id':cid}
@app.get('/api/chats/{cid}/members')
def members(req:Request,cid:int):
 with db() as c:
  u=user(c,req); member(c,u['id'],cid); return [dict(r) for r in q(c,'SELECT display_name,role FROM users JOIN memberships ON users.id=user_id WHERE chat_id=%s ORDER BY display_name',cid)]
@app.post('/api/chats/{cid}/invite')
def invite(req:Request,cid:int,d:dict):
 with db() as c:
  u=user(c,req)
  if member(c,u['id'],cid)!='admin': fail('Только администратор может приглашать',403)
  code=secrets.token_urlsafe(24); expires=datetime.fromtimestamp(time.time()+7*86400,timezone.utc).strftime('%Y-%m-%d %H:%M:%S'); q(c,'INSERT INTO invitations(token_hash,chat_id,created_by,expires_at) VALUES(%s,%s,%s,%s)',digest(code),cid,u['id'],expires); return {'code':code}
@app.post('/api/chats/{cid}/join')
def bad_join(req:Request,cid:int,d:dict): fail('Используйте приглашение',404)
@app.post('/api/join')
def join(req:Request,d:dict):
 code=string(d,'code',160)
 with db() as c:
  u=user(c,req)
  if URL: q(c,'SELECT pg_advisory_xact_lock(412882)')
  r=q(c,'SELECT chat_id FROM invitations WHERE token_hash=%s AND used_at IS NULL AND expires_at>CURRENT_TIMESTAMP',digest(code)).fetchone()
  if not r: fail('Приглашение недействительно',403)
  cid=r['chat_id']; q(c,"INSERT INTO memberships(chat_id,user_id,role) VALUES(%s,%s,'member') ON CONFLICT DO NOTHING",cid,u['id']); q(c,'UPDATE invitations SET used_at=CURRENT_TIMESTAMP WHERE token_hash=%s',digest(code)); return {'id':cid}
@app.get('/api/chats/{cid}/messages')
def list_messages(req:Request,cid:int,before:int=0):
 with db() as c:
  u=user(c,req); member(c,u['id'],cid); rows=q(c,'SELECT m.id,m.sender_id,COALESCE(u.display_name,\'Удалённый участник\') AS name,m.body,m.photo IS NOT NULL AS has_photo,m.created_at FROM messages m LEFT JOIN users u ON u.id=m.sender_id WHERE m.chat_id=%s AND (%s=0 OR m.id<%s) ORDER BY m.id DESC LIMIT 100',cid,before,before).fetchall(); result=[]
  for r in reversed(rows):
   a=dict(r); t=a['created_at']; a['created_at']=(t.replace(tzinfo=timezone.utc).isoformat() if t.tzinfo is None else t.isoformat()) if isinstance(t,datetime) else t.replace(' ','T')+'Z'; result.append(a)
  return result
@app.post('/api/chats/{cid}/messages')
def send(req:Request,cid:int,d:dict):
 raw=d.get('text',''); photo=d.get('photo'); content=None; mime=None
 if not isinstance(raw,str) or len(raw)>4000: fail('Сообщение слишком длинное')
 raw=raw.strip()
 with db() as c:
  u=user(c,req); member(c,u['id'],cid)
  if photo is not None:
   try:
    if not isinstance(photo,str): raise ValueError()
    b=base64.b64decode(photo,validate=True)
    if len(b)>2097152: raise ValueError()
    im=Image.open(io.BytesIO(b)); im.verify(); im=Image.open(io.BytesIO(b)); im=ImageOps.exif_transpose(im).convert('RGB'); im.thumbnail((1600,1600)); out=io.BytesIO(); im.save(out,format='JPEG',quality=82); content=out.getvalue(); mime='image/jpeg'
    if len(content)>2097152: raise ValueError()
   except Exception: fail('Не удалось обработать фото. Выберите изображение до 2 МБ.')
  if not raw and not content: fail('Напишите сообщение или добавьте фото')
  mid=q(c,'INSERT INTO messages(chat_id,sender_id,body,photo,photo_type) VALUES(%s,%s,%s,%s,%s) RETURNING id',cid,u['id'],raw or None,content,mime).fetchone()['id']; return {'id':mid}
@app.get('/api/chats/{cid}/photos/{mid}')
def get_photo(req:Request,cid:int,mid:int):
 with db() as c:
  u=user(c,req); member(c,u['id'],cid); row=q(c,'SELECT photo,photo_type FROM messages WHERE chat_id=%s AND id=%s',cid,mid).fetchone()
  if not row or not row['photo']: fail('Фото не найдено',404)
  return Response(bytes(row['photo']),media_type=row['photo_type'])
