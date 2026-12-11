"""Depois do envio: coloca o protocolo na FICHA da planilha (coluna PROTOCOLO) pelo próprio Apps Script,
com o login de quem autorizou o envio (o LOG da planilha mostra quem foi). Nunca apaga um protocolo que
já esteja na ficha: o Code.gs recusa (conflito) e o robô só avisa."""
import calendar
import json
from datetime import date

import requests

from .config import cfg


def _mais_um_mes(d: date) -> date:
    ano, mes = (d.year + 1, 1) if d.month == 12 else (d.year, d.month + 1)
    return date(ano, mes, min(d.day, calendar.monthrange(ano, mes)[1]))


def _editar(token, ficha, alteracoes, base):
    corpo = {"action": "editar", "token": token, "ficha": str(ficha), "alteracoes": alteracoes, "base": base}
    r = requests.post(cfg.APPS_SCRIPT_URL, data=json.dumps(corpo).encode(),
                      headers={"Content-Type": "text/plain;charset=utf-8"}, timeout=40, allow_redirects=True)
    return r.json()


def gravar_protocolo(token, ficha, protocolo, hoje=None):
    """Devolve (ok, mensagem)."""
    if not ficha or not protocolo:
        return False, "Sem ficha ou sem protocolo: nada foi colocado na planilha."
    if cfg.AUTH_MODO == "dev":
        return True, f"[teste] O protocolo {protocolo} seria colocado na ficha {ficha}."
    if not token or not cfg.APPS_SCRIPT_URL:
        return False, f"Não consegui falar com a planilha. Coloque o protocolo {protocolo} na ficha {ficha} à mão."
    limite = _mais_um_mes(hoje or date.today()).strftime("%d/%m/%Y")
    try:
        j = _editar(token, ficha, {"protocolo": protocolo, "itbiLimite": limite}, {"protocolo": "", "itbiLimite": ""})
        if not j.get("ok") and j.get("code") == "conflict":
            # a ficha já tinha data limite (ou protocolo): tenta só o protocolo, sem mexer na data
            j = _editar(token, ficha, {"protocolo": protocolo}, {"protocolo": ""})
            if j.get("ok"):
                return True, f"Protocolo {protocolo} colocado na ficha {ficha} (a data limite que já estava lá foi mantida)."
        if j.get("ok"):
            return True, f"Protocolo {protocolo} colocado na ficha {ficha}; data limite do ITBI sugerida: {limite}."
        if j.get("code") == "conflict":
            return False, f"A ficha {ficha} já tem outro protocolo; não alterei. Confira e coloque {protocolo} à mão se for o caso."
        return False, f"A planilha recusou ({j.get('message') or j.get('code') or 'erro'}). Coloque o protocolo {protocolo} na ficha {ficha} à mão."
    except Exception:
        return False, f"Não consegui falar com a planilha. Coloque o protocolo {protocolo} na ficha {ficha} à mão."


def _chamar(corpo):
    r = requests.post(cfg.APPS_SCRIPT_URL, data=json.dumps(corpo).encode(),
                      headers={"Content-Type": "text/plain;charset=utf-8"}, timeout=60, allow_redirects=True)
    return r.json()


def anotar_observacao(token, ficha, texto):
    """Acrescenta 'texto' nas Observações da ficha (sem apagar o que já está). Devolve (ok, mensagem)."""
    if cfg.AUTH_MODO == "dev":
        return True, f"[teste] Anotaria na ficha {ficha}: {texto}"
    if not token or not cfg.APPS_SCRIPT_URL:
        return False, "Sem login para falar com a planilha."
    try:
        j = _chamar({"action": "listar", "token": token})
        linha = next((l for l in j.get("linhas") or [] if str(l.get("ficha") or "").strip() == str(ficha)), None)
        if not j.get("ok") or linha is None:
            return False, f"Não achei a ficha {ficha} na planilha."
        atual = str(linha.get("observacoes") or "")
        if texto in atual:
            return True, f"A ficha {ficha} já tinha essa anotação."
        novo = (atual.rstrip() + " | " if atual.strip() else "") + texto
        e = _editar(token, ficha, {"observacoes": novo}, {"observacoes": atual})
        if e.get("ok"):
            return True, f"Anotado em Observações da ficha {ficha}."
        return False, f"A planilha recusou ({e.get('message') or e.get('code') or 'erro'})."
    except Exception:
        return False, "Não consegui falar com a planilha."
