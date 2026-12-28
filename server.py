import os, json
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlsplit

PAGE = '''<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Рядом — проверка связи</title><style>body{font:20px system-ui;background:#edf3ef;color:#234c3d;padding:24px}main{max-width:560px;margin:8vh auto;background:white;padding:28px;border-radius:24px}button{font:inherit;background:#285b4c;color:white;border:0;border-radius:14px;padding:18px;width:100%}p{line-height:1.6}small{font-size:16px}</style><main><h1>Рядом ♡</h1><p>Проверим связь. Регистрация и пароль не нужны.</p><button id="check">Проверить связь</button><p id="result" role="status">Нажмите кнопку и дождитесь результата.</p><small>Это пока не чат. Личные сообщения и фотографии здесь не собираются. После простоя загрузка может занять около минуты.</small></main><script src="/check.js" defer></script></html>'''
JS = '''const b=document.getElementById('check'),r=document.getElementById('result');b.onclick=async()=>{b.disabled=true;r.textContent='Проверяем…';let good=0;for(let i=0;i<3;i++){const c=new AbortController(),timer=setTimeout(()=>c.abort(),15000);try{const response=await fetch('/health?t='+Date.now(),{cache:'no-store',signal:c.signal});if(response.ok&&(await response.json()).ok===true)good++;}catch(e){}finally{clearTimeout(timer);}r.textContent='Ответов: '+good+' из '+(i+1);}r.textContent=good===3?'Связь работает: 3 ответа из 3. Сообщите результат близким.':'Ответов: '+good+' из 3. Попробуйте ещё раз или через другую сеть.';b.disabled=false;};'''
class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        path=urlsplit(self.path).path
        if path=='/': body,kind=PAGE,'text/html; charset=utf-8'
        elif path=='/check.js': body,kind=JS,'application/javascript; charset=utf-8'
        elif path=='/health': body,kind=json.dumps({'ok':True}),'application/json'
        else: self.send_error(404);return
        data=body.encode();self.send_response(200);self.send_header('Content-Type',kind);self.send_header('Content-Length',str(len(data)));self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.end_headers();self.wfile.write(data)
    def log_message(self,*args): pass
if __name__=='__main__': HTTPServer(('0.0.0.0',int(os.environ.get('PORT','10000'))),Handler).serve_forever()
