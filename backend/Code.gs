/**
 * CONTROLE DE ESCRITURAS — backend (Google Apps Script Web App)
 * 1º Tabelionato de Notas de Toledo
 *
 * O que faz:
 *   - doGet  : confere se o servidor está no ar (?action=ping).
 *   - doPost : login | listar | adicionar | editar | usuários (listar/criar/atualizar) | trocar_senha | log_listar (histórico) | quem_sou (v2.8: usado pelo serviço ITBI).
 *   - Rotinas (agendadas por instalarRotinas): alertaPrazos (e-mail diário), backupSemanal, limparLogAntigo.
 *
 * ACESSO: usuário + senha, SEM verificação em duas etapas (sem código por e-mail/SMS).
 *   - O PRIMEIRO administrador é criado aqui no Apps Script, rodando criarAdmin('usuario', 'senha') (veja o GUIA.md).
 *   - Depois, qualquer administrador cria os outros usuários DENTRO DO SITE (botão "Usuários").
 *   - Senhas ficam nas "Propriedades do script" (não aparecem na planilha) e só como hash com sal.
 *   - Perfis: admin (tudo + gerencia usuários) | editor (lê, edita e adiciona) | leitor (só lê).
 *
 * CORS: Web Apps do Google não deixam definir cabeçalhos CORS. O truque que funciona é o site enviar o
 * POST como "text/plain" (um pedido "simples", sem pré-verificação) e o Google responder com
 * "Access-Control-Allow-Origin: *" na resposta final. Por isso aqui o corpo é lido de e.postData.contents.
 *
 * Ordem das colunas (A–Q) — A–P são EXATAMENTE as da sua planilha; Q (PROTOCOLO) é nova e opcional:
 *   A FICHA | B TIPO DE ESCRITURA | C STATUS | D CUSTAS | E FUNREJUS | F DATA DE LAVRATURA |
 *   G DATA DE ASSINATURA | H VÍDEO | I DÉBITOS | J ITBI/ITCMD | K DATA LIMITE PGTO ITBI/ITCMD |
 *   L PAGAMENTO ITBI/ITCMD | M REGISTRO DE IMÓVEL | N DATA LIMITE REGISTRO DE IMÓVEL |
 *   O PAGAMENTO REGISTRO DE IMÓVEIS | P OBSERVAÇÕES | Q PROTOCOLO
 */

const CFG = {
  VERSION: '2.8.0',
  ABA: 'Controle de escrituras',   // nome preferido da aba; se não achar, o script procura pela coluna FICHA
  ABA_OPCOES: 'AUX',               // aba (opcional) com as listas de opções
  ABA_LOG: 'LOG',                  // aba criada sozinha: quem adicionou/alterou o quê e quando
  LINHA_CABECALHO_PADRAO: 3,       // usado só se a palavra FICHA não for achada nas primeiras 25 linhas
  MAX_LINHAS: 20000,
  MAX_TEXTO: 500,
  TENTATIVAS_MAX: 8,               // senhas erradas seguidas para o MESMO usuário...
  BLOQUEIO_SEG: 600,               // ...bloqueiam novas tentativas dele por 10 minutos
  SESSAO_HORAS: 12,                // quanto tempo o login vale (depois pede usuário e senha de novo)
  SENHA_MIN: 6,
  HASH_VOLTAS: 1500,               // repetições do SHA-256 ao guardar a senha (senhas antigas, com 400, sobem sozinhas no próximo login)
  EXIGIR_TROCA_SENHA: true,        // senha criada/redefinida por um administrador é provisória: a pessoa precisa trocá-la no 1º acesso
  EMAILS_ALERTA: '',               // e-mails que recebem o alerta diário de prazos, separados por vírgula (vazio = o dono do script)
  BACKUP_PASTA: 'Backups - Controle de Escrituras',   // pasta do Drive (criada sozinha) onde ficam as cópias semanais
  BACKUP_GUARDAR: 8,               // quantas cópias manter (as mais antigas vão para a lixeira)
  DIAS_UTEIS_PREFEITURA: 5,        // a prefeitura leva este tanto de DIAS ÚTEIS para liberar o ITBI depois do pedido (protocolo colocado)
  DIAS_UTEIS_LANCAR: 3,            // depois de liberado, você tem este tanto de DIAS ÚTEIS para lançar o ITBI na planilha e enviar a guia
  FERIADOS: [],                    // feriados que não contam como dia útil, ex.: ['25/12/2026', '01/01/2027'] (sábado e domingo já não contam)
  STATUS_ENCERRADOS: ['FINALIZADO', 'CANCELADO', 'CANCELADA'],   // escrituras nestes status não entram na lista diária
  LOG_MESES: 24                    // registros da aba LOG mais velhos que isso são apagados (1x por mês) — decisão de privacidade (LGPD)
};
const PERFIS = ['admin', 'editor', 'leitor'];

// key = nome do campo no site; type: num | text | date | choice (choice = texto com lista de opções)
const COLS = [
  { key: 'ficha',             type: 'num'    },
  { key: 'tipo',              type: 'choice' },
  { key: 'status',            type: 'choice' },
  { key: 'custas',            type: 'choice' },
  { key: 'funrejus',          type: 'choice' },
  { key: 'dataLavratura',     type: 'date'   },
  { key: 'dataAssinatura',    type: 'date'   },
  { key: 'video',             type: 'choice' },
  { key: 'debitos',           type: 'choice' },
  { key: 'itbi',              type: 'text'   },
  { key: 'itbiLimite',        type: 'date'   },
  { key: 'itbiPagamento',     type: 'choice' },
  { key: 'registro',          type: 'text'   },
  { key: 'registroLimite',    type: 'date'   },
  { key: 'registroPagamento', type: 'choice' },
  { key: 'observacoes',       type: 'text'   },
  { key: 'protocolo',         type: 'proto'  }     // coluna Q (nova)
];

// ───────────────────────── entradas HTTP ─────────────────────────

function doGet(e) {
  const a = (e && e.parameter && e.parameter.action) || 'ping';
  try {
    if (a === 'ping') return resp_(ping_());
    return resp_({ ok: false, code: 'bad_request', message: 'Ação desconhecida. O site usa POST para tudo, exceto ping.' });
  } catch (err) { return erro_(err); }
}

function ping_() { return { ok: true, version: CFG.VERSION, semUsuarios: usuariosTodos_().length === 0 }; }

function doPost(e) {
  try {
    let req;
    try { req = JSON.parse((e && e.postData && e.postData.contents) || '{}'); }
    catch (_) { return resp_({ ok: false, code: 'bad_request', message: 'Pedido inválido.' }); }

    if (req.action === 'ping') return resp_(ping_());
    if (req.action === 'login') return resp_(login_(req));

    const u = autenticar_(req.token);                       // lança code 'auth' se o login não vale mais
    if (CFG.EXIGIR_TROCA_SENHA && u.trocar && req.action !== 'trocar_senha') throw falha_('must_change', 'Sua senha é provisória: troque-a para continuar.');
    const escreve = function (fn) {
      if (u.perfil === 'leitor') throw falha_('forbidden', 'Seu perfil é somente leitura.');
      return comTrava_(fn);
    };
    switch (req.action) {
      case 'listar':            return resp_(listar_(u, req));
      case 'adicionar':         return resp_(escreve(function () { return adicionar_(req, u); }));
      case 'editar':            return resp_(escreve(function () { return editar_(req, u); }));
      case 'trocar_senha':      return resp_(comTrava_(function () { return trocarSenha_(req, u); }));
      case 'usuarios_listar':   exigirAdmin_(u); return resp_(usuariosListar_());
      case 'usuario_criar':     exigirAdmin_(u); return resp_(comTrava_(function () { return usuarioCriar_(req, u); }));
      case 'usuario_atualizar': exigirAdmin_(u); return resp_(comTrava_(function () { return usuarioAtualizar_(req, u); }));
      case 'visao_salvar':      return resp_(comTrava_(function () { return visaoSalvar_(req, u); }));   // v2.6: visões salvas por login
      case 'visao_excluir':     return resp_(comTrava_(function () { return visaoExcluir_(req, u); }));
      case 'log_listar':        return resp_(logListar_(req, u));          // v2.1: histórico (aba LOG)
      case 'quem_sou':          return resp_({ ok: true, usuario: publico_(u) });   // v2.8: o serviço ITBI confere o login do site (só leitura)
      default:                  return resp_({ ok: false, code: 'bad_request', message: 'Ação desconhecida.' });
    }
  } catch (err) { return erro_(err); }
}

function resp_(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj)).setMimeType(ContentService.MimeType.JSON);
}
function erro_(err) {
  if (err && err.code) return resp_({ ok: false, code: err.code, message: err.message, atual: err.atual });
  Logger.log('ERRO: ' + (err && err.stack || err));
  return resp_({ ok: false, code: 'server_error', message: 'Erro no servidor: ' + (err && err.message || err) });
}
function falha_(code, message, extra) {
  const e = new Error(message); e.code = code; if (extra) e.atual = extra; return e;
}

// ───────────────────────── usuários, senhas e login (sem 2FA) ─────────────────────────
// Cada usuário é uma "Propriedade do script" chamada U:<usuario> (JSON). Não aparece na planilha.
// Registro: { usuario, nome, perfil, ativo, sal, hash, ver, criadoEm, criadoPor }
//   ver = "versão da senha": ao trocar/redefinir a senha, os logins antigos deixam de valer.

function props_() { return PropertiesService.getScriptProperties(); }
function usuarioGet_(id) { const s = props_().getProperty('U:' + id); return s ? JSON.parse(s) : null; }
function usuarioSet_(o) { props_().setProperty('U:' + o.usuario, JSON.stringify(o)); }
function usuariosTodos_() {
  const all = props_().getProperties(), out = [];
  Object.keys(all).forEach(function (k) { if (k.indexOf('U:') === 0) { try { out.push(JSON.parse(all[k])); } catch (_) { /* ignora lixo */ } } });
  return out.sort(function (a, b) { return a.usuario < b.usuario ? -1 : 1; });
}
function publico_(o) { return { usuario: o.usuario, nome: o.nome, perfil: o.perfil, ativo: !!o.ativo, criadoEm: o.criadoEm || '', criadoPor: o.criadoPor || '', trocar: !!o.trocar }; }

function hex_(bytes) {
  return bytes.map(function (b) { return ('0' + ((b < 0 ? b + 256 : b)).toString(16)).slice(-2); }).join('');
}
const VOLTAS_ANTIGAS_ = 400;                                 // usuários criados antes da v2.2 (sem o campo "it")
function voltasDe_(o) { return o.it || VOLTAS_ANTIGAS_; }
function hashSenha_(senha, sal, voltas) {
  let h = sal + ':' + senha;
  const n = voltas || CFG.HASH_VOLTAS;
  for (let i = 0; i < n; i++) h = hex_(Utilities.computeDigest(Utilities.DigestAlgorithm.SHA_256, h + sal));
  return h;
}
function iguais_(a, b) {                                     // comparação sem parar no primeiro caractere diferente
  a = String(a); b = String(b); let d = a.length ^ b.length;
  for (let i = 0; i < Math.max(a.length, b.length); i++) d |= (a.charCodeAt(i) || 0) ^ (b.charCodeAt(i) || 0);
  return d === 0;
}
function novoSal_() { return Utilities.getUuid().replace(/-/g, ''); }

function idUsuario_(v) {
  const id = String(v || '').trim().toLowerCase();
  if (!/^[a-z0-9._-]{3,30}$/.test(id)) throw falha_('validation', 'Usuário: 3 a 30 caracteres, só letras minúsculas, números, ponto, hífen ou sublinhado (sem espaços).');
  return id;
}
function checarSenhaNova_(s) {
  s = String(s || '');
  if (s.length < CFG.SENHA_MIN) throw falha_('validation', 'A senha precisa ter pelo menos ' + CFG.SENHA_MIN + ' caracteres.');
  if (s.length > 100) throw falha_('validation', 'Senha longa demais.');
}

// token do login = usuario~expira~ver~assinatura  (assinado com um segredo que só o script conhece)
function segredo_() {
  let s = props_().getProperty('SEGREDO');
  if (!s) { s = Utilities.getUuid() + Utilities.getUuid() + Utilities.getUuid(); props_().setProperty('SEGREDO', s); }
  return s;
}
function assinar_(txt) { return Utilities.base64EncodeWebSafe(Utilities.computeHmacSha256Signature(txt, segredo_())); }
function criarToken_(u) {
  const p = [u.usuario, Date.now() + CFG.SESSAO_HORAS * 3600000, u.ver || 1].join('~');
  return p + '~' + assinar_(p);
}
function autenticar_(token) {
  const bad = function () { return falha_('auth', 'Sessão expirada. Entre de novo com usuário e senha.'); };
  const t = String(token || '').split('~');
  if (t.length !== 4) throw bad();
  const p = t.slice(0, 3).join('~');
  if (!iguais_(assinar_(p), t[3])) throw bad();
  if (Number(t[1]) < Date.now()) throw bad();
  const u = usuarioGet_(t[0]);
  if (!u || !u.ativo || String(u.ver || 1) !== t[2]) throw bad();
  return u;
}

function login_(req) {
  const id = String(req.usuario || '').trim().toLowerCase();
  const senha = String(req.senha || '');
  const cache = CacheService.getScriptCache(), chave = 'falhas_' + id.slice(0, 40);
  const erros = Number(cache.get(chave) || 0);
  if (erros >= CFG.TENTATIVAS_MAX) throw falha_('locked', 'Muitas tentativas erradas para este usuário. Aguarde 10 minutos.');
  const u = /^[a-z0-9._-]{3,30}$/.test(id) ? usuarioGet_(id) : null;
  // mesma mensagem para "usuário não existe" e "senha errada" (não revela quais usuários existem)
  const ok = u && u.ativo && iguais_(hashSenha_(senha, u.sal, voltasDe_(u)), u.hash);
  if (!ok) {
    if (!u) hashSenha_(senha, 'x');                           // gasta o mesmo tempo
    cache.put(chave, String(erros + 1), CFG.BLOQUEIO_SEG);
    throw falha_('login', 'Usuário ou senha incorretos.');
  }
  cache.remove(chave);
  if (voltasDe_(u) < CFG.HASH_VOLTAS) { u.hash = hashSenha_(senha, u.sal); u.it = CFG.HASH_VOLTAS; usuarioSet_(u); }   // senha antiga ganha o hash mais forte
  return { ok: true, token: criarToken_(u), usuario: publico_(u), horas: CFG.SESSAO_HORAS };
}

function exigirAdmin_(u) { if (u.perfil !== 'admin') throw falha_('forbidden', 'Só administradores podem gerenciar usuários.'); }

function usuariosListar_() { return { ok: true, usuarios: usuariosTodos_().map(publico_), perfis: PERFIS }; }

function usuarioCriar_(req, quem) {
  const id = idUsuario_(req.usuario);
  const nome = String(req.nome || '').trim();
  const perfil = String(req.perfil || '').trim();
  if (nome.length < 2 || nome.length > 60) throw falha_('validation', 'Informe o nome da pessoa (2 a 60 letras).');
  if (PERFIS.indexOf(perfil) < 0) throw falha_('validation', 'Perfil inválido.');
  checarSenhaNova_(req.senha);
  if (usuarioGet_(id)) throw falha_('validation', 'Já existe o usuário "' + id + '".');
  const sal = novoSal_();
  const o = { usuario: id, nome: nome, perfil: perfil, ativo: true, sal: sal, hash: hashSenha_(String(req.senha), sal), it: CFG.HASH_VOLTAS, ver: 1,
    trocar: !!CFG.EXIGIR_TROCA_SENHA, criadoEm: fmtData_(new Date()), criadoPor: quem.usuario };
  usuarioSet_(o);
  registrar_(quem.usuario, 'CRIOU USUÁRIO', '', id + ' (' + perfil + ')');
  return { ok: true, usuario: publico_(o) };
}

function adminsAtivos_(exceto) {
  return usuariosTodos_().filter(function (x) { return x.perfil === 'admin' && x.ativo && x.usuario !== exceto; }).length;
}

/** { usuario, perfil?, ativo?, senha? } — só administradores. */
function usuarioAtualizar_(req, quem) {
  const id = idUsuario_(req.usuario);
  const o = usuarioGet_(id);
  if (!o) throw falha_('not_found', 'Usuário não encontrado.');
  const mudou = [];
  if (req.perfil !== undefined && req.perfil !== o.perfil) {
    if (PERFIS.indexOf(req.perfil) < 0) throw falha_('validation', 'Perfil inválido.');
    if (id === quem.usuario) throw falha_('validation', 'Você não pode mudar o seu próprio perfil (peça a outro administrador).');
    if (o.perfil === 'admin' && o.ativo && adminsAtivos_(id) < 1) throw falha_('validation', 'Precisa sobrar pelo menos um administrador ativo.');
    mudou.push('perfil ' + o.perfil + ' → ' + req.perfil); o.perfil = req.perfil;
  }
  if (req.ativo !== undefined && !!req.ativo !== !!o.ativo) {
    if (!req.ativo && id === quem.usuario) throw falha_('validation', 'Você não pode desativar o seu próprio usuário.');
    if (!req.ativo && o.perfil === 'admin' && adminsAtivos_(id) < 1) throw falha_('validation', 'Precisa sobrar pelo menos um administrador ativo.');
    o.ativo = !!req.ativo; mudou.push(o.ativo ? 'ativado' : 'desativado');
  }
  if (req.senha !== undefined && req.senha !== '') {
    checarSenhaNova_(req.senha);
    o.sal = novoSal_(); o.hash = hashSenha_(String(req.senha), o.sal); o.it = CFG.HASH_VOLTAS; o.ver = (o.ver || 1) + 1; o.trocar = !!CFG.EXIGIR_TROCA_SENHA && id !== quem.usuario; mudou.push('senha redefinida' + (o.trocar ? ' (provisória)' : ''));
    CacheService.getScriptCache().remove('falhas_' + id);
  }
  if (!mudou.length) return { ok: true, usuario: publico_(o) };
  usuarioSet_(o);
  registrar_(quem.usuario, 'ALTEROU USUÁRIO', '', id + ': ' + mudou.join('; '));
  return { ok: true, usuario: publico_(o) };
}

/** { atual, nova } — qualquer usuário troca a própria senha. Devolve um token novo (o antigo deixa de valer). */
function trocarSenha_(req, quem) {
  const o = usuarioGet_(quem.usuario);
  if (!iguais_(hashSenha_(String(req.atual || ''), o.sal, voltasDe_(o)), o.hash)) throw falha_('login', 'A senha atual está incorreta.');
  checarSenhaNova_(req.nova);
  if (String(req.nova) === String(req.atual)) throw falha_('validation', 'A nova senha precisa ser diferente da atual.');
  o.sal = novoSal_(); o.hash = hashSenha_(String(req.nova), o.sal); o.it = CFG.HASH_VOLTAS; o.trocar = false; o.ver = (o.ver || 1) + 1;
  usuarioSet_(o);
  registrar_(o.usuario, 'TROCOU A PRÓPRIA SENHA', '', '');
  return { ok: true, token: criarToken_(o) };
}

/**
 * RODE NO EDITOR (uma vez) para criar o PRIMEIRO administrador — ou para recuperar o acesso se todos esquecerem a senha.
 * Edite os dois textos abaixo antes de rodar, ou chame criarAdmin('meuusuario', 'minhasenha') por outro atalho.
 */
function criarAdminAgora() {
  const USUARIO = 'admin', SENHA = 'TROQUE-ESTA-SENHA';        // <<< troque os dois antes de rodar
  if (SENHA === 'TROQUE-ESTA-SENHA') throw new Error('Antes de rodar, troque o texto TROQUE-ESTA-SENHA (linha acima) pela senha que você quer.');
  criarAdmin(USUARIO, SENHA);
}
function criarAdmin(usuario, senha) {
  const id = idUsuario_(usuario); checarSenhaNova_(senha);
  const antigo = usuarioGet_(id), sal = novoSal_();
  const o = { usuario: id, nome: antigo ? antigo.nome : 'Administrador', perfil: 'admin', ativo: true, sal: sal, hash: hashSenha_(String(senha), sal), it: CFG.HASH_VOLTAS,
    ver: antigo ? (antigo.ver || 1) + 1 : 1, criadoEm: antigo ? antigo.criadoEm : fmtData_(new Date()), criadoPor: antigo ? antigo.criadoPor : 'editor do script' };
  usuarioSet_(o);
  Logger.log((antigo ? 'Administrador redefinido: ' : 'Administrador criado: ') + id + '. Agora é só entrar no site com esse usuário e senha.');
}

// ───────────────────────── histórico (aba LOG) ─────────────────────────
function registrar_(usuario, acao, ficha, detalhe) {
  try {
    const ss = SpreadsheetApp.getActive();
    let sh = ss.getSheetByName(CFG.ABA_LOG);
    if (!sh) { sh = ss.insertSheet(CFG.ABA_LOG); sh.appendRow(['QUANDO', 'USUÁRIO', 'AÇÃO', 'FICHA', 'DETALHE']); }
    sh.appendRow([new Date(), usuario, acao, ficha === '' || ficha == null ? '' : String(ficha), String(detalhe || '').slice(0, 900)]);
  } catch (e) { Logger.log('Não consegui gravar no LOG: ' + e); }
}

// v2.1 — Lê o histórico da aba LOG (só leitura; não altera nada na planilha).
//   - com "ficha": qualquer pessoa logada vê o histórico daquela escritura;
//   - sem "ficha": só administrador (últimos registros de tudo).
// Devolve no máximo 200 itens, do mais novo para o mais antigo (olha só as últimas 3000 linhas do LOG).
function logListar_(req, u) {
  const ficha = req.ficha == null ? '' : String(req.ficha).trim();
  if (!ficha) exigirAdmin_(u);
  const sh = SpreadsheetApp.getActive().getSheetByName(CFG.ABA_LOG);
  if (!sh || sh.getLastRow() < 2) return { ok: true, itens: [] };
  const ultima = sh.getLastRow(), de = Math.max(2, ultima - 2999);
  const vals = sh.getRange(de, 1, ultima - de + 1, 5).getValues();
  const tz = fuso_(), itens = [];
  for (let i = vals.length - 1; i >= 0 && itens.length < 200; i--) {
    const r = vals[i];
    if (ficha && String(r[3]) !== ficha) continue;
    itens.push({
      quando: r[0] instanceof Date ? Utilities.formatDate(r[0], tz, 'dd/MM/yyyy HH:mm') : String(r[0]),
      usuario: String(r[1]), acao: String(r[2]), ficha: String(r[3]), detalhe: String(r[4])
    });
  }
  return { ok: true, itens: itens };
}

// ───────────────────────── rotinas automáticas (v2.2) ─────────────────────────
// RODE instalarRotinas() UMA VEZ no editor (e autorize). Ela agenda: alerta diário às 7h, backup toda segunda às 6h e limpeza do LOG todo dia 1º.

// Prazos que pedem atenção: vencidos e nos últimos 5 dias (mesma regra do site; já pagos/registrados ficam de fora).
function prazosParaAlerta_() {
  const linhas = lerLinhas_(localizar_()), hoje = new Date(); hoje.setHours(0, 0, 0, 0);
  const QUAIS = [['ITBI/ITCMD', 'itbiLimite', 'itbiPagamento', 'PAGO'], ['Registro de imóvel', 'registroLimite', 'registroPagamento', 'REGISTRADO AVERBADO']];
  const itens = [];
  linhas.forEach(function (l) {
    QUAIS.forEach(function (q) {
      const d = parseData_(l[q[1]]); if (!d) return;
      if (norm_(l[q[2]]) === q[3]) return;
      const rest = Math.round((d - hoje) / 86400000);
      if (rest <= 4) itens.push({ ficha: l.ficha, tipo: l.tipo, o: q[0], limite: l[q[1]], rest: rest, protocolo: l.protocolo });
    });
  });
  itens.sort(function (a, b) { return a.rest - b.rest; });
  return itens;
}
// ── Lista diária do que fazer (e-mail + PDF) ──
function feriadosMapa_() { const m = {}; (CFG.FERIADOS || []).forEach(function (f) { const d = parseData_(f); if (d) m[d.getTime()] = 1; }); return m; }
function ehUtil_(d, fer) { const w = d.getDay(); return w !== 0 && w !== 6 && !fer[d.getTime()]; }
function addUteis_(d, n, fer) {                              // data n dias úteis depois de d
  const r = new Date(d.getFullYear(), d.getMonth(), d.getDate()); let k = 0;
  while (k < n) { r.setDate(r.getDate() + 1); if (ehUtil_(r, fer)) k++; }
  return r;
}
function uteisEntre_(a, b, fer) {                            // quantos dias úteis passaram depois de a, até b
  const r = new Date(a.getFullYear(), a.getMonth(), a.getDate()); let k = 0;
  while (r < b) { r.setDate(r.getDate() + 1); if (ehUtil_(r, fer)) k++; }
  return k;
}
// Dia em que o protocolo foi colocado (= ITBI pedido), lido do LOG; sem LOG, usa "data limite do ITBI menos 1 mês".
function datasPedidoItbi_() {
  const sh = SpreadsheetApp.getActive().getSheetByName(CFG.ABA_LOG), mapa = {};
  if (!sh || sh.getLastRow() < 2) return mapa;
  const ultima = sh.getLastRow(), de = Math.max(2, ultima - 4999);
  sh.getRange(de, 1, ultima - de + 1, 5).getValues().forEach(function (r) {
    const quando = r[0], acao = String(r[2]), ficha = String(r[3]), det = String(r[4]);
    if (!(quando instanceof Date) || !ficha || mapa[ficha]) return;
    const pediu = acao === 'ADICIONOU' ? /^protocolo: (?!—)/.test(det) : acao === 'ALTEROU' ? /(^|\| )protocolo: — → (?!—)/.test(det) : false;
    if (pediu) mapa[ficha] = new Date(quando.getFullYear(), quando.getMonth(), quando.getDate());
  });
  return mapa;
}
function tarefasDoDia_() {
  const linhas = lerLinhas_(localizar_()), fer = feriadosMapa_(), pedidos = datasPedidoItbi_();
  const hoje = new Date(); hoje.setHours(0, 0, 0, 0);
  const T = { vencidos: [], atrasoGuia: [], verificar: [], ultimos5: [], pedir: [], aguardando: [], proximos: [], maisAtrasados: [] };
  const enc = (CFG.STATUS_ENCERRADOS || []).map(norm_);
  const f = function (d) { return fmtData_(d); };
  linhas.forEach(function (l) {
    if (enc.indexOf(norm_(l.status)) >= 0) return;
    const base = { ficha: l.ficha, tipo: l.tipo || '', protocolo: l.protocolo || '' };
    // 1) prazos de pagamento (ITBI/ITCMD e registro): vencidos e últimos 5 dias
    [['ITBI/ITCMD', 'itbiLimite', 'itbiPagamento', 'PAGO'], ['Registro de imóvel', 'registroLimite', 'registroPagamento', 'REGISTRADO AVERBADO']].forEach(function (q) {
      const d = parseData_(l[q[1]]); if (!d || norm_(l[q[2]]) === q[3]) return;
      const rest = Math.round((d - hoje) / 86400000);
      if (rest < 0) T.vencidos.push(Object.assign({ urg: -rest, atrasoDias: -rest, texto: 'Prazo de pagamento do ' + q[0] + ' VENCIDO há ' + (-rest) + ' dia(s) (limite ' + l[q[1]] + ')' }, base));
      else T.proximos.push(Object.assign({ urg: 1000 - rest, texto: 'Prazo de pagamento do ' + q[0] + ' vence em ' + l[q[1]] + ' (' + (rest === 0 ? 'HOJE' : 'faltam ' + rest + ' dia(s)') + ')' }, base));
      if (rest >= 0 && rest <= 4) T.ultimos5.push(Object.assign({ urg: 100 - rest, texto: 'Prazo de pagamento do ' + q[0] + ': ' + (rest === 0 ? 'vence HOJE' : 'faltam ' + rest + ' dia(s)') + ' (limite ' + l[q[1]] + ')' }, base));
    });
    // 2) caminho do ITBI: pedir → esperar a prefeitura (dias úteis) → verificar, lançar na planilha e enviar a guia
    if (norm_(l.itbiPagamento) === 'PAGO') return;
    const prot = String(l.protocolo || '').trim(), temGuia = String(l.itbi || '').trim() !== '';
    if (!prot && !temGuia) {
      const d0 = parseData_(l.dataLavratura) || parseData_(l.dataAssinatura), dias = d0 ? Math.round((hoje - d0) / 86400000) : null;
      T.pedir.push(Object.assign({ urg: dias === null ? 0 : dias, texto: 'Pedir o ITBI' + (dias !== null && dias >= 0 ? ' — escritura lavrada há ' + dias + ' dia(s)' : '') }, base));
    } else if (prot && !temGuia) {
      let pedido = pedidos[String(l.ficha)];
      if (!pedido) { const lim = parseData_(l.itbiLimite); if (lim) { pedido = new Date(lim.getFullYear(), lim.getMonth() - 1, lim.getDate()); } }
      if (!pedido) { T.verificar.push(Object.assign({ urg: 0, texto: 'Verificar o ITBI na prefeitura, lançar na planilha e enviar a guia (a data do pedido não está registrada)' }, base)); return; }
      const libera = addUteis_(pedido, CFG.DIAS_UTEIS_PREFEITURA, fer), ate = addUteis_(libera, CFG.DIAS_UTEIS_LANCAR, fer);
      if (hoje < libera) T.aguardando.push(Object.assign({ urg: -uteisEntre_(hoje, libera, fer), texto: 'ITBI pedido em ' + f(pedido) + ' — prefeitura libera a partir de ' + f(libera) }, base));
      else if (hoje <= ate) T.verificar.push(Object.assign({ urg: 50 - uteisEntre_(hoje, ate, fer), texto: 'Verificar o ITBI na prefeitura, lançar na planilha e enviar a guia — pedido em ' + f(pedido) + ', liberado desde ' + f(libera) + ', fazer até ' + f(ate) }, base));
      else { const atraso = uteisEntre_(ate, hoje, fer); T.atrasoGuia.push(Object.assign({ urg: atraso, atrasoDias: Math.round((hoje - ate) / 86400000), texto: 'ATRASADO: lançar o ITBI e enviar a guia — pedido em ' + f(pedido) + ', o prazo era ' + f(ate) + ' (há ' + atraso + ' dia(s) útil(eis) de atraso)' }, base)); }
    }
  });
  Object.keys(T).forEach(function (k) { T[k].sort(function (a, b) { return b.urg - a.urg; }); });
  T.maisAtrasados = T.vencidos.concat(T.atrasoGuia).sort(function (a, b) { return b.atrasoDias - a.atrasoDias; }).slice(0, 10);   // os 10 mais atrasados de todos
  T.proximos = T.proximos.slice(0, 10);                                                                                           // os 10 prazos que vencem primeiro
  return T;
}
const CHAVES_TOTAL_ = ['vencidos', 'atrasoGuia', 'verificar', 'ultimos5', 'pedir', 'aguardando'];   // (os 10 mais atrasados e os próximos prazos só repetem itens destas)
const SECOES_ = [
  ['maisAtrasados', 'OS 10 MAIS ATRASADOS', '#b42318'],
  ['vencidos', 'PRAZO DE PAGAMENTO VENCIDO', '#b42318'], ['atrasoGuia', 'ITBI ATRASADO — LANÇAR NA PLANILHA E ENVIAR A GUIA', '#b42318'],
  ['verificar', 'ITBI — VERIFICAR NA PREFEITURA, LANÇAR E ENVIAR A GUIA (no prazo)', '#c2610c'], ['ultimos5', 'PRAZO DE PAGAMENTO — ÚLTIMOS 5 DIAS', '#c2610c'],
  ['pedir', 'PEDIR O ITBI', '#1d5a85'], ['aguardando', 'AGUARDANDO A PREFEITURA (ainda no prazo de dias úteis)', '#5a6a73'],
  ['proximos', 'PRÓXIMOS PRAZOS A VENCER (os 10 mais perto)', '#1d5a85']
];
function esc_(t) { return String(t === null || t === undefined ? '' : t).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;'); }
function htmlRelatorioDia_(T, hojeTxt) {
  let h = '<html><head><meta charset="utf-8"><style>body{font-family:Arial,sans-serif;font-size:10px;color:#1b2a33}h1{font-size:16px;margin:0 0 2px;color:#003c5c}' +
    'h2{font-size:12px;margin:16px 0 4px;padding:4px 8px;color:#1b2a33;background:#f3f1ea;border-left:8px solid #999}table{width:100%;border-collapse:collapse}th{text-align:left;background:#eee;padding:3px 5px;font-size:9px}' +
    'td{border-bottom:1px solid #ddd;padding:3px 5px;vertical-align:top}.f{font-weight:bold;white-space:nowrap}</style></head><body>' +
    '<h1>Controle de Escrituras — o que fazer hoje</h1><div>' + esc_(hojeTxt) + ' · 1º Tabelionato de Notas · Toledo – PR</div>';
  SECOES_.forEach(function (sc) {
    const it = T[sc[0]]; if (!it.length) return;
    h += '<h2 style="border-left-color:' + sc[2] + '">' + esc_(sc[1]) + ' (' + it.length + ')</h2><table><tr><th>Ficha</th><th>Protocolo</th><th>Tipo</th><th>O que fazer</th></tr>';
    it.forEach(function (x) { h += '<tr><td class="f">' + esc_(x.ficha) + '</td><td>' + esc_(x.protocolo) + '</td><td>' + esc_(x.tipo) + '</td><td>' + esc_(x.texto) + '</td></tr>'; });
    h += '</table>';
  });
  return h + '</body></html>';
}
function alertaPrazos() {
  const T = tarefasDoDia_(), total = CHAVES_TOTAL_.reduce(function (n, k) { return n + T[k].length; }, 0);   // sempre envia, mesmo sem pendência
  const para = String(CFG.EMAILS_ALERTA || '').trim() || Session.getEffectiveUser().getEmail();
  const hojeTxt = Utilities.formatDate(new Date(), fuso_(), 'dd/MM/yyyy'), urgentes = T.vencidos.length + T.atrasoGuia.length;
  let corpo = 'Controle de Escrituras — o que fazer hoje (' + hojeTxt + ')\n' + (total ? '' : '\nNenhuma pendência hoje.\n') + (urgentes ? '' : '\nNada atrasado hoje.\n');
  SECOES_.forEach(function (sc) {
    const it = T[sc[0]]; if (!it.length) return;
    corpo += '\n' + sc[1] + ' (' + it.length + '):\n' + it.slice(0, 8).map(function (x) { return '• Ficha ' + x.ficha + (x.protocolo ? ' (protocolo ' + x.protocolo + ')' : '') + ' — ' + x.texto; }).join('\n');
    if (it.length > 8) corpo += '\n  … e mais ' + (it.length - 8) + ' (veja todas no PDF anexo)';
    corpo += '\n';
  });
  const msg = { to: para, subject: 'Escrituras ' + hojeTxt + ': ' + (urgentes ? urgentes + ' atrasada(s) · ' : 'nada atrasado · ') + (total ? total + ' pendência(s) no total' : 'nenhuma pendência'), body: corpo };
  try { msg.attachments = [Utilities.newBlob(htmlRelatorioDia_(T, hojeTxt), 'text/html', 'pendencias.html').getAs('application/pdf').setName('escrituras-' + Utilities.formatDate(new Date(), fuso_(), 'yyyy-MM-dd') + '.pdf')]; }
  catch (e) { msg.body += '\n(Não consegui gerar o PDF desta vez; a lista acima é um resumo.)'; Logger.log('PDF: ' + e); }
  MailApp.sendEmail(msg);
  registrar_('rotina', 'LISTA DIÁRIA', '', total + ' pendência(s) (' + urgentes + ' atrasadas) enviadas para ' + para);
  return total;
}
function backupSemanal() {
  const ss = SpreadsheetApp.getActive(), arq = DriveApp.getFileById(ss.getId());
  const it = DriveApp.getFoldersByName(CFG.BACKUP_PASTA), pasta = it.hasNext() ? it.next() : DriveApp.createFolder(CFG.BACKUP_PASTA);
  const nome = ss.getName() + ' — backup ' + Utilities.formatDate(new Date(), fuso_(), 'yyyy-MM-dd');
  arq.makeCopy(nome, pasta);
  const todos = [], fs = pasta.getFiles(); while (fs.hasNext()) todos.push(fs.next());
  todos.sort(function (a, b) { return b.getDateCreated() - a.getDateCreated(); });
  todos.slice(CFG.BACKUP_GUARDAR).forEach(function (f) { f.setTrashed(true); });
  registrar_('rotina', 'BACKUP', '', nome);
  return nome;
}
function limparLogAntigo() {
  const sh = SpreadsheetApp.getActive().getSheetByName(CFG.ABA_LOG);
  if (!sh || sh.getLastRow() < 2) return 0;
  const corte = new Date(); corte.setMonth(corte.getMonth() - CFG.LOG_MESES);
  const datas = sh.getRange(2, 1, sh.getLastRow() - 1, 1).getValues();
  let n = 0; while (n < datas.length && datas[n][0] instanceof Date && datas[n][0] < corte) n++;      // o LOG é cronológico
  if (n > 0) { sh.deleteRows(2, n); registrar_('rotina', 'LIMPEZA DO LOG', '', n + ' registro(s) com mais de ' + CFG.LOG_MESES + ' meses apagados'); }
  return n;
}
function instalarRotinas() {
  ['alertaPrazos', 'backupSemanal', 'limparLogAntigo'].forEach(function (nome) {
    ScriptApp.getProjectTriggers().forEach(function (t) { if (t.getHandlerFunction() === nome) ScriptApp.deleteTrigger(t); });
  });
  ScriptApp.newTrigger('alertaPrazos').timeBased().everyDays(1).atHour(7).create();
  ScriptApp.newTrigger('backupSemanal').timeBased().onWeekDay(ScriptApp.WeekDay.MONDAY).atHour(6).create();
  ScriptApp.newTrigger('limparLogAntigo').timeBased().onMonthDay(1).atHour(5).create();
  Logger.log('Rotinas instaladas: alerta de prazos (todo dia, ~7h), backup (segunda, ~6h) e limpeza do LOG (dia 1º). Para testar agora, rode alertaPrazos e backupSemanal uma vez.');
}

// ───────────────────────── visões salvas por login (v2.6) ─────────────────────────
// Cada pessoa guarda suas visões (busca + filtros + ordem) na própria conta: valem em qualquer computador ou celular.
// Ficam nas "propriedades do script" (uma chave por usuário, até ~8 mil caracteres ≈ 25 visões); não mexem na planilha.
function visoesChave_(u) { return 'visoes:' + String(u.usuario).toLowerCase(); }
function visoesDe_(u) { try { return JSON.parse(PropertiesService.getScriptProperties().getProperty(visoesChave_(u)) || '{}') || {}; } catch (e) { return {}; } }
function visoesGravar_(u, v) {
  const t = JSON.stringify(v);
  if (t.length > 8000) throw falha_('validation', 'Você já tem visões demais salvas. Exclua alguma e tente de novo.');
  PropertiesService.getScriptProperties().setProperty(visoesChave_(u), t);
}
function limparVisao_(e) {                                    // aceita só os campos esperados, com tamanho limitado
  e = e && typeof e === 'object' ? e : {};
  const f = {};
  Object.keys(e.f || {}).slice(0, 20).forEach(function (k) {
    const a = [].concat(e.f[k]).map(function (x) { return String(x).slice(0, 80); }).slice(0, 30);
    if (a.length && /^[A-Za-z]+$/.test(k)) f[k] = a;
  });
  return { f: f, obs: String(e.obs || '').slice(0, 80), visao: String(e.visao || '').slice(0, 30), busca: String(e.busca || '').slice(0, 80), ordem: e.ordem ? String(e.ordem).slice(0, 30) : null, dir: e.dir === -1 ? -1 : 1 };
}
function visaoSalvar_(req, u) {
  const nome = String(req.nome || '').trim().slice(0, 40);
  if (!nome) throw falha_('validation', 'Dê um nome para a visão.');
  const v = visoesDe_(u); v[nome] = limparVisao_(req.estado); visoesGravar_(u, v);
  return { ok: true, visoes: v };
}
function visaoExcluir_(req, u) {
  const v = visoesDe_(u); delete v[String(req.nome || '')]; visoesGravar_(u, v);
  return { ok: true, visoes: v };
}

function comTrava_(fn) {
  const lock = LockService.getScriptLock();
  if (!lock.tryLock(20000)) throw falha_('busy', 'O sistema está ocupado. Tente de novo em instantes.');
  try { return fn(); } finally { lock.releaseLock(); }
}

// ───────────────────────── localizar aba e cabeçalho ─────────────────────────
function norm_(s) {
  return String(s === null || s === undefined ? '' : s).normalize('NFD').replace(/[̀-ͯ]/g, '')
    .toUpperCase().replace(/[^A-Z0-9]+/g, ' ').trim();
}

function acharCabecalho_(sh) {
  const n = Math.min(25, Math.max(sh.getLastRow(), 1));
  const a = sh.getRange(1, 1, n, 1).getValues();
  for (let i = 0; i < n; i++) if (norm_(a[i][0]) === 'FICHA') return i + 1;
  return 0;
}

function localizar_() {
  const ss = SpreadsheetApp.getActive();
  const todas = ss.getSheets();
  let sh = ss.getSheetByName(CFG.ABA);
  if (!sh) sh = todas.filter(function (x) { return norm_(x.getName()) === norm_(CFG.ABA); })[0];
  if (!sh) sh = todas.filter(function (x) { return x.getName() !== CFG.ABA_OPCOES && acharCabecalho_(x) > 0; })[0];
  if (!sh) throw falha_('server_error', 'Não encontrei a aba de escrituras. Rode testar() no editor para ver as abas.');
  const h = acharCabecalho_(sh) || CFG.LINHA_CABECALHO_PADRAO;
  if (sh.getMaxColumns && sh.getMaxColumns() < COLS.length) sh.insertColumnsAfter(sh.getMaxColumns(), COLS.length - sh.getMaxColumns());   // garante até a coluna Q
  return { sh: sh, cab: h, primeira: h + 1 };
}

// ───────────────────────── leitura ─────────────────────────
/** Fuso horário para datas: o da planilha; se vier vazio (acontece em algumas cópias), o do script; por fim Brasília. */
function fuso_() {
  let z = null;
  try { z = SpreadsheetApp.getActive().getSpreadsheetTimeZone(); } catch (_) { /* tenta o próximo */ }
  if (!z || typeof z !== 'string') { try { z = Session.getScriptTimeZone(); } catch (_) { z = null; } }
  return (z && typeof z === 'string') ? z : 'America/Sao_Paulo';
}
function fmtData_(v) {
  if (v instanceof Date && !isNaN(v)) return Utilities.formatDate(v, fuso_(), 'dd/MM/yyyy');
  return v === null || v === undefined ? '' : String(v);
}

function lerLinhas_(L) {
  const ultima = Math.min(L.sh.getLastRow(), L.primeira + CFG.MAX_LINHAS);
  if (ultima < L.primeira) return [];
  const n = ultima - L.primeira + 1;
  const vals = L.sh.getRange(L.primeira, 1, n, COLS.length).getValues();
  const out = [];
  for (let i = 0; i < vals.length; i++) {
    if (vals[i][0] === '' || vals[i][0] === null) continue;          // linha sem FICHA: ignora
    const o = { linha: L.primeira + i };
    for (let j = 0; j < COLS.length; j++) o[COLS[j].key] = COLS[j].type === 'date' ? fmtData_(vals[i][j]) : (vals[i][j] === null ? '' : String(vals[i][j]));
    out.push(o);
  }
  return out;
}

function listar_(u, req) {
  const L = localizar_(), linhas = lerLinhas_(L), opc = opcoes_();
  // "ver" = impressão digital dos dados. Se o site já tem esta versão, responde só "igual" (planilhas grandes: nada a baixar nem a redesenhar).
  const ver = hex_(Utilities.computeDigest(Utilities.DigestAlgorithm.SHA_256, JSON.stringify([linhas, opc]))).slice(0, 24);
  if (req && req.ver && String(req.ver) === ver) return { ok: true, igual: true, ver: ver, version: CFG.VERSION, eu: publico_(u), visoes: visoesDe_(u) };
  return { ok: true, version: CFG.VERSION, aba: L.sh.getName(), linhas: linhas, opcoes: opc, eu: publico_(u), ver: ver, visoes: visoesDe_(u) };
}

// Listas de opções: aba AUX (cada coluna = uma lista, título na 1ª célula preenchida).
const AUX_CAMPOS_ = [
  ['tipo', ['TIPO DE ESCRITURA', 'TIPOS DE ESCRITURA', 'TIPO', 'TIPOS']],
  ['status', ['STATUS']],
  ['custas', ['CUSTAS']],
  ['funrejus', ['FUNREJUS']],
  ['video', ['VIDEO', 'VIDEOS']],
  ['debitos', ['DEBITOS', 'DEBITO']],
  ['itbiPagamento', ['PAGAMENTO ITBI ITCMD', 'PAGAMENTO ITBI', 'ITBI PAGAMENTO']],
  ['registroPagamento', ['PAGAMENTO REGISTRO DE IMOVEIS', 'PAGAMENTO REGISTRO DE IMOVEL', 'PAGAMENTO REGISTRO', 'REGISTRO SITUACAO']]
];
function opcoes_() {
  const out = {};
  try {
    const sh = SpreadsheetApp.getActive().getSheetByName(CFG.ABA_OPCOES);
    if (!sh) return out;
    const nr = Math.min(Math.max(sh.getLastRow(), 1), 500), nc = Math.min(Math.max(sh.getLastColumn(), 1), 40);
    const v = sh.getRange(1, 1, nr, nc).getValues();
    for (let c = 0; c < nc; c++) {
      const col = [];
      for (let r = 0; r < nr; r++) { const x = String(v[r][c] === null ? '' : v[r][c]).trim(); if (x) col.push(x); }
      if (col.length < 2) continue;
      const t = norm_(col[0]);
      for (let k = 0; k < AUX_CAMPOS_.length; k++) {
        if (AUX_CAMPOS_[k][1].indexOf(t) >= 0 && !out[AUX_CAMPOS_[k][0]]) {
          out[AUX_CAMPOS_[k][0]] = col.slice(1).filter(function (x, i, a) { return a.indexOf(x) === i; });
        }
      }
    }
  } catch (e) { /* sem AUX legível: o site usa as listas padrão */ }
  return out;
}

// ───────────────────────── validação e conversão ─────────────────────────
function parseData_(s) {
  const m = /^(\d{2})\/(\d{2})\/(\d{4})$/.exec(String(s).trim());
  if (!m) return null;
  const d = new Date(+m[3], +m[2] - 1, +m[1]);
  return (d.getFullYear() === +m[3] && d.getMonth() === +m[2] - 1 && d.getDate() === +m[1]) ? d : null;
}

/** Valida UM campo e devolve o valor que vai para a célula. */
function valorCelula_(col, bruto) {
  const v = bruto === null || bruto === undefined ? '' : String(bruto).trim();
  if (v === '') return '';
  if (col.type === 'num') {
    if (!/^\d{1,9}$/.test(v)) throw falha_('validation', 'FICHA deve conter só números.');
    return Number(v);
  }
  if (col.type === 'proto') {
    const p = v.toUpperCase();
    if (!/^[A-Z0-9][A-Z0-9\/.\-]{0,29}$/.test(p)) throw falha_('validation', 'PROTOCOLO: até 30 caracteres, só letras, números, / . e - (ex.: 2026/001234).');
    return p;
  }
  if (col.type === 'date') {
    if (!parseData_(v)) throw falha_('validation', 'Data inválida em ' + col.key + ' (use dd/mm/aaaa).');
    // meia-noite no fuso da PLANILHA (evita cair um dia antes/depois se o fuso do script for outro)
    return Utilities.parseDate(v, fuso_(), 'dd/MM/yyyy');
  }
  if (v.length > CFG.MAX_TEXTO) throw falha_('validation', 'Texto muito longo em ' + col.key + '.');
  if (/^[=@]/.test(v) || /^[+-]\s*[A-Za-z(]/.test(v)) throw falha_('validation', 'O texto de ' + col.key + ' não pode começar com =, + ou - (risco de fórmula).');
  return v.toUpperCase();                                  // a planilha é toda em MAIÚSCULAS
}

function regrasEntreCampos_(c) {
  // c = valores finais (texto) da linha
  const l = parseData_(c.dataLavratura || ''), a = parseData_(c.dataAssinatura || '');
  if (l && a && a < l) throw falha_('validation', 'A data de assinatura não pode ser anterior à data de lavratura.');
  const st = String(c.status || '').toUpperCase();
  if ((st === 'ASSINADO' || st === 'FINALIZADO') && !c.dataAssinatura) {
    throw falha_('validation', 'Informe a data de assinatura quando o status for ' + st + '.');
  }
}

// ───────────────────────── gravação ─────────────────────────
// "042802", "42802" e 42802 são a MESMA ficha (a célula guarda número).
function chaveFicha_(v) {
  const t = String(v === null || v === undefined ? '' : v).trim();
  return /^\d+$/.test(t) ? String(Number(t)) : t.toUpperCase();
}
function acharPorFicha_(L, ficha) {
  const ultima = Math.min(L.sh.getLastRow(), L.primeira + CFG.MAX_LINHAS);
  if (ultima < L.primeira) return 0;
  const a = L.sh.getRange(L.primeira, 1, ultima - L.primeira + 1, 1).getValues();
  const alvo = chaveFicha_(ficha);
  for (let i = 0; i < a.length; i++) if (chaveFicha_(a[i][0]) === alvo) return L.primeira + i;
  return 0;
}
function acharPorProtocolo_(L, protocolo) {
  const ultima = Math.min(L.sh.getLastRow(), L.primeira + CFG.MAX_LINHAS), col = COLS.length;
  if (ultima < L.primeira) return 0;
  const a = L.sh.getRange(L.primeira, col, ultima - L.primeira + 1, 1).getValues();
  for (let i = 0; i < a.length; i++) if (String(a[i][0]).trim().toUpperCase() === String(protocolo).trim().toUpperCase()) return L.primeira + i;
  return 0;
}
/** Cria o título "PROTOCOLO" na coluna Q (com o mesmo visual do título da coluna P) se ainda não existir. */
function garantirCabecalhoProtocolo_(L) {
  const c = COLS.length, cel = L.sh.getRange(L.cab, c);
  if (String(cel.getValues()[0][0] || '').trim() !== '') return;
  cel.setValue('PROTOCOLO');
  try { L.sh.getRange(L.cab, c - 1).copyTo(cel, SpreadsheetApp.CopyPasteType.PASTE_FORMAT, false); } catch (_) { /* só o visual; ok se falhar */ }
}
// Protocolo é gravado como TEXTO para não perder zeros à esquerda (ex.: 000123).
function gravarCelula_(L, row, idx, valor) {
  const r = L.sh.getRange(row, idx + 1);
  if (COLS[idx].type === 'proto') r.setNumberFormat('@');
  r.setValue(valor);
}
function proximaLinhaLivre_(L) {
  const ultima = Math.min(L.sh.getLastRow(), L.primeira + CFG.MAX_LINHAS);
  if (ultima < L.primeira) return L.primeira;
  const a = L.sh.getRange(L.primeira, 1, ultima - L.primeira + 1, 1).getValues();
  let last = -1;
  for (let i = 0; i < a.length; i++) if (a[i][0] !== '' && a[i][0] !== null) last = i;
  return L.primeira + last + 1;
}
function linhaObj_(L, row) {
  const v = L.sh.getRange(row, 1, 1, COLS.length).getValues()[0], o = { linha: row };
  for (let j = 0; j < COLS.length; j++) o[COLS[j].key] = COLS[j].type === 'date' ? fmtData_(v[j]) : (v[j] === null ? '' : String(v[j]));
  return o;
}

function adicionar_(req, u) {
  const d = req.dados || {};
  const L = localizar_();
  if (!String(d.ficha || '').trim()) throw falha_('validation', 'Informe o número da FICHA.');
  const celulas = COLS.map(function (c) { return valorCelula_(c, d[c.key]); });
  const texto = {}; COLS.forEach(function (c, i) { texto[c.key] = c.type === 'date' ? fmtData_(celulas[i]) : String(celulas[i]); });
  regrasEntreCampos_(texto);
  if (acharPorFicha_(L, d.ficha)) throw falha_('validation', 'Já existe uma escritura com a FICHA ' + d.ficha + '.');
  if (!texto.tipo) throw falha_('validation', 'Escolha o TIPO DE ESCRITURA.');
  if (texto.protocolo && acharPorProtocolo_(L, texto.protocolo)) throw falha_('validation', 'Já existe uma escritura com o PROTOCOLO ' + texto.protocolo + '.');
  const row = proximaLinhaLivre_(L);
  if (row - L.primeira >= CFG.MAX_LINHAS) throw falha_('validation', 'Limite de linhas atingido.');
  garantirCabecalhoProtocolo_(L);
  L.sh.getRange(row, 1, 1, COLS.length - 1).setValues([celulas.slice(0, COLS.length - 1)]);
  gravarCelula_(L, row, COLS.length - 1, celulas[COLS.length - 1]);
  registrar_(u.usuario, 'ADICIONOU', texto.ficha, 'protocolo: ' + (texto.protocolo || '—') + '; tipo: ' + texto.tipo);
  return { ok: true, escritura: linhaObj_(L, row) };
}

/**
 * editar: { ficha, alteracoes: {campo: novoValor}, base: {campo: valorQueOUsuárioViu} }
 * Só grava os campos alterados. Se alguém mudou o MESMO campo desde que o usuário abriu, devolve "conflict".
 */
function editar_(req, u) {
  const L = localizar_();
  const alt = req.alteracoes || {}, base = req.base || {};
  const row = acharPorFicha_(L, req.ficha);
  if (!row) throw falha_('not_found', 'FICHA ' + req.ficha + ' não encontrada (foi apagada ou alterada?).');
  const atual = linhaObj_(L, row);
  const campos = Object.keys(alt);
  if (!campos.length) return { ok: true, escritura: atual };
  const final = {}; COLS.forEach(function (c) { final[c.key] = atual[c.key]; });
  const novos = {};
  campos.forEach(function (k) {
    const idx = COLS.map(function (c) { return c.key; }).indexOf(k);
    if (idx < 0) throw falha_('bad_request', 'Campo desconhecido: ' + k);
    if (k === 'ficha') throw falha_('validation', 'A FICHA não pode ser alterada aqui.');
    if (k in base && String(base[k]) !== String(atual[k]) && String(alt[k]).trim().toUpperCase() !== String(atual[k])) {
      throw falha_('conflict', 'Outra pessoa alterou "' + k + '" enquanto você editava.', atual);
    }
    novos[k] = valorCelula_(COLS[idx], alt[k]);
    if (k === 'protocolo' && String(novos[k]) && String(novos[k]) !== String(atual.protocolo)) {
      const outra = acharPorProtocolo_(L, novos[k]);
      if (outra && outra !== row) throw falha_('validation', 'Já existe uma escritura com o PROTOCOLO ' + novos[k] + '.');
    }
    final[k] = COLS[idx].type === 'date' ? fmtData_(novos[k]) : String(novos[k]);
  });
  // Regras entre campos só quando o usuário mexeu nelas (linhas antigas com texto livre não travam edições alheias).
  if (campos.some(function (k) { return k === 'status' || k === 'dataLavratura' || k === 'dataAssinatura'; })) regrasEntreCampos_(final);
  garantirCabecalhoProtocolo_(L);
  campos.forEach(function (k) {
    const idx = COLS.map(function (c) { return c.key; }).indexOf(k);
    gravarCelula_(L, row, idx, novos[k]);
  });
  registrar_(u.usuario, 'ALTEROU', req.ficha, campos.map(function (k) { return k + ': ' + (atual[k] || '—') + ' → ' + (final[k] || '—'); }).join(' | '));
  return { ok: true, escritura: linhaObj_(L, row) };
}

// ───────────────────────── ajuda no editor ─────────────────────────
/** Rode no editor (▶) e leia o Registro: mostra o que o script enxerga na planilha. */
function testar() {
  const ss = SpreadsheetApp.getActive();
  Logger.log('Planilha: ' + ss.getName());
  Logger.log('Abas: ' + ss.getSheets().map(function (s) { return s.getName(); }).join(' | '));
  const L = localizar_();
  const linhas = lerLinhas_(L);
  Logger.log('Aba usada: "' + L.sh.getName() + '" | cabeçalho na linha ' + L.cab + ' | dados a partir da linha ' + L.primeira);
  Logger.log('Cabeçalhos lidos: ' + L.sh.getRange(L.cab, 1, 1, COLS.length).getValues()[0].join(' | '));
  Logger.log('Escrituras lidas: ' + linhas.length + (linhas.length ? ' (primeira ficha ' + linhas[0].ficha + ', última ' + linhas[linhas.length - 1].ficha + ')' : ''));
  Logger.log('Listas da aba AUX: ' + JSON.stringify(opcoes_()));
  const us = usuariosTodos_();
  Logger.log('Usuários cadastrados: ' + us.length + (us.length ? ' (' + us.map(function (x) { return x.usuario + '/' + x.perfil + (x.ativo ? '' : '/inativo'); }).join(', ') + ')' : ' — NENHUM: rode criarAdmin(...) para criar o primeiro administrador.'));
  Logger.log('Coluna PROTOCOLO (Q) no cabeçalho: ' + (String(L.sh.getRange(L.cab, COLS.length).getValues()[0][0]).trim() || 'ainda não existe — será criada no primeiro cadastro'));
  return linhas.length;
}
