import os,tempfile,base64,io
from PIL import Image
from fastapi.testclient import TestClient
os.environ['RYADOM_LOCAL_TEST']='1'
os.environ['SETUP_CODE']='local-only-test'
with tempfile.TemporaryDirectory() as work:
 os.environ['TEST_DB']=work+'/test.sqlite3'
 from app import app
 with TestClient(app) as a,TestClient(app) as b,TestClient(app) as outsider:
  def post(c,path,data,status=200):
   r=c.post('/api/'+path,json=data); assert r.status_code==status,(path,r.status_code,r.text);return r.json()
  def get(c,path,status=200):
   r=c.get('/api/'+path); assert r.status_code==status,(path,r.status_code,r.text);return r.json()
  assert a.get('/health').status_code==200
  assert a.get('/').status_code==200
  get(outsider,'state',401)
  post(a,'register',{'name':'Таня','username':'tanya','password':'Test Password 12','code':'local-only-test'})
  cid=get(a,'state')['chats'][0]['id']
  code=post(a,f'chats/{cid}/invite',{})['code']
  post(b,'register',{'name':'Федя','username':'fedor','password':'Test Password 34','code':code})
  post(outsider,'register',{'name':'Другой','username':'someone','password':'Test Password 56','code':code},403)
  get(outsider,f'chats/{cid}/messages',401)
  assert len(get(b,f'chats/{cid}/members'))==2
  post(b,f'chats/{cid}/invite',{},403)
  other=post(b,'chats',{'title':'Отдельный чат'})['id']
  get(a,f'chats/{other}/messages',404)
  post(a,f'chats/{other}/messages',{'text':'blocked'},404)
  post(a,f'chats/{cid}/messages',{'text':'Привет!'}) 
  assert get(b,f'chats/{cid}/messages')[0]['body']=='Привет!'
  im=Image.new('RGB',(20,20),'green'); buf=io.BytesIO(); im.save(buf,format='JPEG')
  mid=post(b,f'chats/{cid}/messages',{'photo':base64.b64encode(buf.getvalue()).decode()})['id']
  assert a.get(f'/api/chats/{cid}/photos/{mid}').status_code==200
  assert outsider.get(f'/api/chats/{cid}/photos/{mid}').status_code==401
  post(a,'logout',{})
  get(a,'state',401)
  post(a,'login',{'username':'tanya','password':'bad'},401)
  post(a,'login',{'username':'tanya','password':'Test Password 12'})
  assert len(get(a,f'chats/{cid}/messages'))==2
 with TestClient(app) as fresh:
  post(fresh,'login',{'username':'tanya','password':'Test Password 12'})
  assert len(get(fresh,f'chats/{cid}/messages'))==2
 print('PASS: first account, invitation, auth, group isolation, messaging, photo, logout, login and persisted history')
