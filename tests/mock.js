// Simulador mínimo do Google Apps Script, só para testar o Code.gs aqui (não usa a internet).
const fs = require('fs'), vm = require('vm'), path = require('path'), crypto = require('crypto');
class Sheet {
  constructor(name){ this.name=name; this.d=[]; }
  _g(r,c){ const row=this.d[r-1]; return row&&row[c-1]!==undefined?row[c-1]:''; }
  _s(r,c,v){ while(this.d.length<r)this.d.push([]); const row=this.d[r-1]; while(row.length<c)row.push(''); row[c-1]=v; }
  getName(){return this.name;}
  getMaxColumns(){ return 26; }
  insertColumnsAfter(){}
  deleteRows(r,n){ this.d.splice(r-1,n); }
  appendRow(r){ this.d.push(r.slice()); }
  getLastRow(){ let n=0; this.d.forEach((r,i)=>{ if(r&&r.some(x=>x!==''&&x!==null&&x!==undefined)) n=i+1; }); return n; }
  getLastColumn(){ return Math.max(1,...this.d.map(r=>r?r.length:0)); }
  getRange(r,c,nr=1,nc=1){ const sh=this; const rg={
    getValues:()=>Array.from({length:nr},(_,i)=>Array.from({length:nc},(_,j)=>sh._g(r+i,c+j))),
    setValues:(v)=>{ v.forEach((row,i)=>row.forEach((x,j)=>sh._s(r+i,c+j,x))); return rg; },
    setValue:(x)=>{ sh._s(r,c,(sh.fmt&&sh.fmt[r+','+c]==='@'&&typeof x==='string')?x:(typeof x==='string'&&/^\d+$/.test(x)?Number(x):x)); return rg; },
    setNumberFormat:(f)=>{ sh.fmt=sh.fmt||{}; sh.fmt[r+','+c]=f; return rg; },
    copyTo:()=>rg } ; return rg; }
}
function createEnv(){
  const env_tz={v:'America/Sao_Paulo'}; const sheets={}; const props={}; const cache={}; const logs=[]; const mails=[];
  const ss={ getName:()=>'Planilha de teste', getSpreadsheetTimeZone:()=>(env_tz.v),
    getSheets:()=>Object.values(sheets), getSheetByName:n=>sheets[n]||null, insertSheet:n=>sheets[n]=new Sheet(n) };
  const ctx={ console, Date, JSON, Math, Number, String, Object, Array, RegExp, Error, Boolean,
    Session:{getScriptTimeZone:()=>'America/Sao_Paulo',getEffectiveUser:()=>({getEmail:()=>'dono@teste.com'})},
    MailApp:{sendEmail:o=>mails.push(o)},
    Logger:{log:m=>logs.push(String(m))},
    SpreadsheetApp:{getActive:()=>ss, CopyPasteType:{PASTE_FORMAT:1}},
    ContentService:{MimeType:{JSON:'json'}, createTextOutput:s=>({s,setMimeType(){return this;}})},
    LockService:{getScriptLock:()=>({tryLock:()=>true,releaseLock(){}})},
    CacheService:{getScriptCache:()=>({get:k=>cache[k]===undefined?null:cache[k],put:(k,v)=>{cache[k]=v;},remove:k=>{delete cache[k];}})},
    PropertiesService:{getScriptProperties:()=>({getProperty:k=>props[k]===undefined?null:props[k],setProperty:(k,v)=>{props[k]=v;},deleteProperty:k=>{delete props[k];},getProperties:()=>Object.assign({},props)})},
    Utilities:{DigestAlgorithm:{SHA_256:'sha256'},
      newBlob:(c,tp,n)=>({getAs:()=>({setName(x){this.name=x;return this;}})}),
      computeDigest:(a,t)=>[...crypto.createHash('sha256').update(t).digest()].map(b=>b>127?b-256:b),
      computeHmacSha256Signature:(t,k)=>[...crypto.createHmac('sha256',k).update(t).digest()].map(b=>b>127?b-256:b),
      base64EncodeWebSafe:b=>Buffer.from(b.map(x=>x&255)).toString('base64').replace(/\+/g,'-').replace(/\//g,'_'),
      parseDate:(v,tz,f)=>{const [d,mo,y]=v.split('/').map(Number);return new Date(y,mo-1,d);},
      getUuid:()=>crypto.randomUUID(),
      formatDate:(d,tz,f)=>{const p=n=>String(n).padStart(2,'0');return `${p(d.getDate())}/${p(d.getMonth()+1)}/${d.getFullYear()}`;}} };
  vm.createContext(ctx);
  vm.runInContext(fs.readFileSync(path.join(__dirname,'..','backend','Code.gs'),'utf8'),ctx);
  const post=(obj)=>JSON.parse(vm.runInContext('doPost',ctx)({postData:{contents:JSON.stringify(obj)}}).s);
  const get=(params)=>JSON.parse(vm.runInContext('doGet',ctx)({parameter:params}).s);
  const login=(u,p)=>post({action:'login',usuario:u,senha:p});
  const as=(token)=>(obj)=>post(Object.assign({token},obj));
  return { tz:env_tz, ctx, sheets, props, cache, logs, mails, post, get, login, as, mk:n=>sheets[n]=new Sheet(n), run:n=>vm.runInContext(n,ctx) };
}
function seed(env, total=255){
  const esc=env.mk('Controle de escrituras');
  esc.d[0]=['LOGO','CONTROLE DE ESCRITURAS - ALESSANDRA']; esc.d[1]=[];
  esc.d[2]=['FICHA','TIPO DE ESCRITURA','STATUS','CUSTAS','FUNREJUS','DATA DE LAVRATURA','DATA DE ASSINATURA','VÍDEO','DÉBITOS','ITBI/ITCMD','DATA LIMITE PGTO ITBI/ITCMD','PAGAMENTO ITBI/ITCMD','REGISTRO DE IMÓVEL','DATA LIMITE REGISTRO DE IMÓVEL','PAGAMENTO REGISTRO DE IMÓVEIS','OBSERVAÇÕES'];
  const T='ESCRITURA PÚBLICA DE COMPRA E VENDA';
  esc.d.push([42802,T,'ASSINADO','PAGAMENTO PARCIAL','QUITADO',new Date(2026,6,16),new Date(2026,9,2),'NÃO NECESSÁRIO','POSI/NEG','','','','','','','PEDIR ITBI']);
  esc.d.push([46072,T,'AGUARDANDO ASSINATURA','','','','','','NOTIFICADO','','','','','','','DEPOIS DE QUITADO OS DÉBITOS. PEDIR ITBI.']);
  esc.d.push([45746,T,'AGUARDANDO ASSINATURA','PAGAMENTO PARCIAL','QUITADO',new Date(2026,10,17),'','NÃO NECESSÁRIO','POSITIVO','','','','','','','PEDIR ITBI']);
  for(let i=0;i<total-3;i++) esc.d.push([40000+i,T,['FINALIZADO','ASSINADO','DILIGÊNCIA PENDENTE'][i%3],'PAGAMENTO CONCLUÍDO','QUITADO',new Date(2026,0,1+(i%27)),new Date(2026,1,1+(i%27)),'CONCLUÍDO','NEGATIVO','GUIA '+i,'','PAGO','','','',i%5?'':'OBS '+i]);
  const aux=env.mk('AUX'); aux.d=[['Status','Custas'],['AGUARDANDO ASSINATURA','AGUARDANDO PAGAMENTO'],['ASSINADO','PAGAMENTO PARCIAL'],['DILIGÊNCIA PENDENTE','PAGAMENTO CONCLUÍDO'],['FINALIZADO','']];
  return esc;
}
module.exports={createEnv,seed};
