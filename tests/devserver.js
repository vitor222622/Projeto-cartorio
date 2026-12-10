// Sobe o simulador (API em :8787) e o site (:8080) para testar no navegador  Login de teste: admin / senha123.
// v2.8: com ITBI_URL=http://127.0.0.1:PORTA o itbi.js aponta para um serviço ITBI local.
const http=require('http'),fs=require('fs'),path=require('path'); const {createEnv,seed}=require('./mock');
const env=createEnv(); seed(env); if(process.env.TROCA_OBRIGATORIA!=='1') env.run('CFG').EXIGIR_TROCA_SENHA=false; env.run('criarAdmin')('admin','senha123');   // 1º administrador (no mundo real: criarAdmin no Apps Script)
const cors={'Access-Control-Allow-Origin':'*','Access-Control-Allow-Headers':'*'};
http.createServer((req,res)=>{
  if(req.method==='OPTIONS'){res.writeHead(204,cors);return res.end();}
  let out;
  if(req.method==='POST'){let b='';req.on('data',c=>b+=c);req.on('end',()=>{
      out=env.ctx.doPost({postData:{contents:b}}).s; res.writeHead(200,{...cors,'Content-Type':'application/json'});res.end(out);});return;}
  const u=new URL(req.url,'http://x'); out=env.ctx.doGet({parameter:Object.fromEntries(u.searchParams)}).s;
  res.writeHead(200,{...cors,'Content-Type':'application/json'});res.end(out);
}).listen(8787);
const WEB=path.join(__dirname,'..','site');
http.createServer((req,res)=>{
  let p=req.url.split('?')[0]; if(p==='/')p='/index.html'; const f=path.join(WEB,p);
  if(!f.startsWith(WEB)||!fs.existsSync(f)){res.writeHead(404);return res.end();}
  let body=fs.readFileSync(f); const ext=path.extname(f);
  if(p==='/app.js') body=Buffer.from(body.toString().replace(/const API_URL = '[^']*'/,"const API_URL = 'http://127.0.0.1:8787/'").replace('ATUALIZAR_A_CADA_MS = 30000','ATUALIZAR_A_CADA_MS = 1500'));
  if(p==='/itbi.js'&&process.env.ITBI_URL) body=Buffer.from(body.toString().replace(/const ITBI_API_URL = '[^']*'/,"const ITBI_API_URL = '"+process.env.ITBI_URL+"'"));
  res.writeHead(200,{'Content-Type':{'.html':'text/html;charset=utf-8','.js':'text/javascript','.css':'text/css','.png':'image/png','.webmanifest':'application/manifest+json'}[ext]||'application/octet-stream'});res.end(body);
}).listen(8080);
setInterval(()=>{},1e6); console.log('pronto');
