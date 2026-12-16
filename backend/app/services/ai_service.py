"""Serviço de IA (Gemini) para análise de seletividade alimentar.

Os dados enviados ao modelo são anonimizados: nome da criança e do
responsável nunca saem do backend; apenas idade e estatísticas.
"""
import json
import os
import time
import urllib.error
import urllib.request
from collections import defaultdict
from datetime import date
from typing import List

from fastapi import HTTPException
from sqlmodel import Session, select

from app.models.domain import Alimento, Crianca, FeedingLog, SensoryFeedback

GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash")
# Modelo principal + reserva (usado se o principal estiver indisponível).
MODELOS = [GEMINI_MODEL, "gemini-3.8-flash"]

REACOES = {1: "aceitou", 2: "rejeitou", 3: "neutro"}

SYSTEM_PROMPT = """Você é um assistente de apoio a profissionais de saúde \
(nutricionistas, fonoaudiólogos, terapeutas ocupacionais) que acompanham \
crianças não verbais com seletividade alimentar. Os dados vêm de um piano \
IoT onde a criança aperta botões para indicar sua reação a cada alimento.

Regras:
- Responda em português do Brasil, de forma clara e objetiva.
- Baseie-se SOMENTE nos dados fornecidos. Nunca invente padrões.
- Para padrões sensoriais, compare a TAXA de rejeição (pctRejeicao) com a \
taxa geral da criança, nunca contagens brutas: um atributo muito comum no \
catálogo terá muitas ocorrências sem ser um padrão. Só aponte como padrão \
atributos com pelo menos 5 registros e taxa claramente diferente da geral.
- Use "totaisPorReacao" e "periodoDosRegistros" ao citar totais e datas.
- Informe o nível de confiança: poucos registros (menos de 3 por alimento \
ou menos de 30 no total) significam confiança baixa; diga isso.
- Ao sugerir alimentos, prefira os do catálogo; se sugerir fora dele, \
deixe claro que é sugestão baseada em atributos sensoriais similares \
(food chaining: mudanças graduais em cor, textura, sabor, cheiro, temperatura).
- Respeite as restrições médicas/alergias informadas; nunca sugira \
alimentos que as violem.
- Você é apoio à decisão: a avaliação clínica do especialista prevalece. \
Não faça diagnósticos."""


_SINONIMOS = {
    "branco": "branca", "branca": "branca",
    "amarelo": "amarela", "vermelho": "vermelha", "roxo": "roxa",
    "temperatura ambiente": "ambiente",
}


def _norm(valor: str) -> str:
    v = (valor or "").strip().lower()
    return _SINONIMOS.get(v, v)


def _idade(nascimento: date) -> str:
    hoje = date.today()
    anos = hoje.year - nascimento.year - (
        (hoje.month, hoje.day) < (nascimento.month, nascimento.day)
    )
    return f"{anos} anos"


def montar_contexto(session: Session, crianca: Crianca) -> str:
    logs: List[FeedingLog] = session.exec(
        select(FeedingLog).where(FeedingLog.criancaId == crianca.id)
    ).all()
    alimentos = {a.id: a for a in session.exec(select(Alimento)).all()}

    log_ids = [l.id for l in logs]
    feedbacks = []
    if log_ids:
        feedbacks = session.exec(
            select(SensoryFeedback).where(SensoryFeedback.feedingLogId.in_(log_ids))
        ).all()

    por_alimento = defaultdict(lambda: {"aceitou": 0, "rejeitou": 0, "neutro": 0})
    for l in logs:
        nome = alimentos[l.alimentoId].nome if l.alimentoId in alimentos else f"alimento#{l.alimentoId}"
        por_alimento[nome][REACOES.get(l.reacao, "neutro")] += 1

    log_por_id = {l.id: l for l in logs}
    por_atributo = defaultdict(lambda: {"gostou": 0, "nao_gostou": 0})
    for fb in feedbacks:
        por_atributo[fb.atributo]["gostou" if fb.gostou else "nao_gostou"] += 1

    # taxa de rejeição por atributo (aceitou/rejeitou; neutros ficam de fora)
    contagem = defaultdict(lambda: {"aceitou": 0, "rejeitou": 0})
    for l in logs:
        a = alimentos.get(l.alimentoId)
        if not a or l.reacao not in (1, 2):
            continue
        chave = "aceitou" if l.reacao == 1 else "rejeitou"
        for campo in ("categoria", "cor", "textura", "sabor", "cheiro", "temperatura"):
            contagem[f"{campo}={_norm(getattr(a, campo))}"][chave] += 1
    taxa_por_atributo = {}
    for k, v in sorted(contagem.items()):
        total = v["aceitou"] + v["rejeitou"]
        taxa_por_atributo[k] = {
            **v, "total": total, "pctRejeicao": round(100 * v["rejeitou"] / total),
        }

    totais = {"aceitou": 0, "rejeitou": 0, "neutro": 0}
    for l in logs:
        totais[REACOES.get(l.reacao, "neutro")] += 1
    datas = [l.timestamp for l in logs]
    periodo = (
        f"{min(datas):%d/%m/%Y} a {max(datas):%d/%m/%Y}" if datas else "sem registros"
    )

    catalogo = [
        {
            "nome": a.nome, "categoria": a.categoria, "cor": _norm(a.cor),
            "textura": a.textura, "sabor": a.sabor, "cheiro": a.cheiro,
            "temperatura": _norm(a.temperatura),
        }
        for a in alimentos.values()
    ]

    dados = {
        "crianca": {
            "idade": _idade(crianca.dataNascimento),
            "temasPreferidos": crianca.temasPreferidos,
            "restricoesMedicas": crianca.restricoesMedicas or "nenhuma informada",
        },
        "totalRegistros": len(logs),
        "totaisPorReacao": totais,
        "periodoDosRegistros": periodo,
        "reacoesPorAlimento": por_alimento,
        "feedbackSensorialPorAtributo": por_atributo,
        "taxaDeRejeicaoPorAtributo": taxa_por_atributo,
        "catalogoDisponivel": catalogo,
    }
    return json.dumps(dados, ensure_ascii=False, default=dict)


def chamar_gemini(contexto: str, historico: List[dict], instrucao: str) -> str:
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise HTTPException(503, "IA não configurada (GEMINI_API_KEY ausente).")

    contents = [
        {"role": "user", "parts": [{"text": f"DADOS DA CRIANÇA (JSON):\n{contexto}"}]},
        {"role": "model", "parts": [{"text": "Dados recebidos. Como posso ajudar?"}]},
    ]
    contents += [
        {"role": "user" if m["papel"] == "user" else "model",
         "parts": [{"text": m["conteudo"]}]}
        for m in historico
    ]
    contents.append({"role": "user", "parts": [{"text": instrucao}]})

    corpo = json.dumps({
        "system_instruction": {"parts": [{"text": SYSTEM_PROMPT}]},
        "contents": contents,
        "generationConfig": {"temperature": 0.4},
    }).encode()

    ultimo_erro = "Não foi possível obter resposta da IA."
    for modelo in MODELOS:
        url = (
            "https://generativelanguage.googleapis.com/v1beta/models/"
            f"{modelo}:generateContent"
        )
        for tentativa in range(2):
            req = urllib.request.Request(
                url, data=corpo, method="POST",
                headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
            )
            try:
                with urllib.request.urlopen(req, timeout=90) as resp:
                    data = json.loads(resp.read())
                return data["candidates"][0]["content"]["parts"][0]["text"]
            except urllib.error.HTTPError as e:
                ultimo_erro = f"Erro do Gemini ({e.code})."
                if e.code in (429, 500, 503):
                    time.sleep(2 * (tentativa + 1))
                    continue
                break  # erro definitivo neste modelo: tenta o próximo
            except (urllib.error.URLError, KeyError, IndexError, TimeoutError):
                break
    raise HTTPException(502, ultimo_erro)


INSTRUCOES_RELATORIO = {
    "resumo": "Gere um resumo clínico curto: panorama de aceitação, alimentos mais aceitos e mais rejeitados, padrões sensoriais e nível de confiança.",
    "dieta": "Sugira um plano de introdução alimentar: alimentos prováveis de aceitação, alimentos a evitar por ora e próximos passos graduais (food chaining), com justificativa nos dados.",
    "completo": "Gere um relatório completo com: 1) resumo, 2) padrões sensoriais, 3) alimentos aceitos/rejeitados, 4) sugestões de dieta, 5) limitações dos dados e recomendações.",
}
