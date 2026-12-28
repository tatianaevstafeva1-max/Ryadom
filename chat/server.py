import os,json,hmac,time,threading
from http.server import ThreadingHTTPServer,BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlsplit
secret=os.environ.get("CHAT_PASSWORD","")
messages=[]
lock=threading.Lock()
class Handler(BaseHTTPRequestHandler):
 def reply(self,status,data,kind="application/json"):
  self.send_response(status); self.send_header("Content-Type",kind+"; charset=utf-8"); self.send_header("Cache-Control","no-store"); self.send_header("X-Content-Type-Options","nosniff"); self.end_headers(); self.wfile.write(data.encode())
 def auth(self):
  return bool(secret) and hmac.compare_digest(self.headers.get("Authorization","").encode(),("Bearer "+secret).encode())
 def do_GET(self):
  if urlsplit(self.path).path=="/health": return self.reply(200,"ok","text/plain")
  if urlsplit(self.path).path in ("/","/index.html",""): return self.reply(200,Path(__file__).with_name("index.html").read_text(),"text/html")
  if urlsplit(self.path).path=="/messages":
   if not self.auth(): return self.reply(401,"{}")
   with lock: return self.reply(200,json.dumps(messages,ensure_ascii=False))
  self.reply(404,"{}")
 def do_POST(self):
  if self.path!="/messages": return self.reply(404,"{}")
  if not self.auth(): return self.reply(401,"{}")
  try:
   n=int(self.headers.get("Content-Length","0"))
   if not 0<n<=16000: raise ValueError()
   d=json.loads(self.rfile.read(n)); name=d["name"].strip(); msg=d["text"].strip()
   if not 0<len(name)<=40 or not 0<len(msg)<=2000: raise ValueError()
   with lock:
    messages.append({"name":name,"text":msg,"time":int(time.time()*1000)})
    del messages[:-500]
   self.reply(200,"{}")
  except (ValueError,KeyError,TypeError,AttributeError): self.reply(400,"{}")
ThreadingHTTPServer(("0.0.0.0",int(os.environ.get("PORT","10000"))),Handler).serve_forever()
