"""Dados dos painéis do Dashboard de um cliente: números e séries de um console no período.

Lê pela Fonte do relatório (só consoles do cliente, sob a RLS) e reaproveita os cálculos do
relatório, para a tela e o PDF contarem a mesma história. Hora ou dia sem dado vira None
(buraco no gráfico), nunca zero.

Granularidade:
- link e clientes: por hora em 24 h e 7 dias; por dia em 30 dias e nos meses;
- consumo: por hora em 24 h; por dia nos outros (o consumo diário é o número oficial do console).
"""
from collections import defaultdict
from dataclasses import dataclass
from datetime import timedelta
from statistics import mean

from .achados import FUSO, LIMITES, _dt, avaliar
from .fonte import Fonte
from .modelo.gerar import _dados_aplicativos, _dados_equipamentos, _dados_link, _dados_pico, _dias

UMA_HORA = timedelta(hours=1)


@dataclass
class Serie:
    """Valores de um gráfico, um por balde (hora ou dia); None = sem dado."""
    baldes: list          # datetime (hora local) ou date (dia)
    por_hora: bool
    valores: dict         # nome -> [valor ou None]

    def tem_dado(self):
        return any(v is not None for lista in self.valores.values() for v in lista)


def baldes_por_hora(inicio, fim):
    """Horas cheias (no fuso de Brasília) de inicio a fim. A primeira é a hora cheia seguinte ao início
    quando ele não cai na hora exata (a métrica daquela hora começou antes do período)."""
    hora = _dt(inicio).replace(minute=0, second=0, microsecond=0)
    if hora < _dt(inicio):
        hora += UMA_HORA
    lista, ultimo = [], _dt(fim)
    while hora <= ultimo:
        lista.append(hora)
        hora = (hora + UMA_HORA).astimezone(FUSO)
    return lista


def baldes_por_dia(inicio, fim):
    dia, ultimo = _dias(inicio, fim)
    lista = []
    while dia <= ultimo:
        lista.append(dia)
        dia += timedelta(days=1)
    return lista


def _chave_hora(momento):
    return _dt(momento).replace(minute=0, second=0, microsecond=0)


def _media(valores):
    validos = [v for v in valores if v is not None]
    return mean(validos) if validos else None


def _maximo(valores):
    validos = [v for v in valores if v is not None]
    return max(validos) if validos else None


def estado_da_hora(perda):
    """Saúde do link numa hora: crítico com perda grave, instável acima do limite do dia."""
    if perda is None:
        return "vazio"
    if perda >= LIMITES["perda_hora_alta"]:
        return "critico"
    if perda >= LIMITES["perda_dia_instavel"]:
        return "atencao"
    return "ok"


# Séries --------------------------------------------------------------------------------

def _serie_link(fonte, host_id, inicio, fim, por_hora, link):
    horas = fonte.wan_horas(host_id, inicio, fim)
    grupos = defaultdict(list)
    for h in horas:
        grupos[_chave_hora(h["horario"]) if por_hora else _dt(h["horario"]).date()].append(h)
    baldes = baldes_por_hora(inicio, fim) if por_hora else baldes_por_dia(inicio, fim)
    valores = {"latencia": [], "latencia_max": [], "perda": []}
    for balde in baldes:
        hs = grupos.get(balde, [])
        valores["latencia"].append(_media(h["latencia_media"] for h in hs))
        valores["latencia_max"].append(_maximo(h["latencia_max"] for h in hs))
        valores["perda"].append(_media(h["perda_pct"] for h in hs))
    serie = Serie(baldes, por_hora, valores)
    # Saúde: por hora, pela perda da hora; por dia, a mesma classificação do relatório.
    if por_hora:
        saude = [estado_da_hora(p) for p in valores["perda"]]
    else:
        por_dia = {d["dia"]: d["estado"] for d in (link or {}).get("dias", [])}
        saude = [por_dia.get(dia, "vazio") for dia in baldes]
    return serie, saude


def _serie_clientes(fonte, host_id, inicio, fim, por_hora):
    # Uma coleta traz uma linha por site: soma os sites de cada coleta, depois tira a média do balde.
    por_coleta = defaultdict(lambda: [0, 0, 0])
    for linha in fonte.contagem_clientes(host_id, inicio, fim):
        soma = por_coleta[linha["coletado_em"]]
        soma[0] += linha["total"] or 0
        soma[1] += linha["cabo"] or 0
        soma[2] += linha["wifi"] or 0
    grupos = defaultdict(list)
    for momento, soma in por_coleta.items():
        grupos[_chave_hora(momento) if por_hora else _dt(momento).date()].append(soma)
    baldes = baldes_por_hora(inicio, fim) if por_hora else baldes_por_dia(inicio, fim)
    valores = {"total": [], "cabo": [], "wifi": []}
    for balde in baldes:
        somas = grupos.get(balde, [])
        for i, nome in enumerate(("total", "cabo", "wifi")):
            valores[nome].append(_media(s[i] for s in somas))
    ultima = por_coleta[max(por_coleta)] if por_coleta else None
    return Serie(baldes, por_hora, valores), ultima


def _serie_consumo(fonte, host_id, inicio, fim, por_hora):
    if por_hora:
        grupos = defaultdict(lambda: [None, None])
        for linha in fonte.internet_por_hora(host_id, inicio, fim):
            soma = grupos[_chave_hora(linha["hora"])]
            for i, campo in enumerate(("download_bytes", "upload_bytes")):
                if linha[campo] is not None:
                    soma[i] = (soma[i] or 0) + linha[campo]
        baldes = baldes_por_hora(inicio, fim)
    else:
        grupos = {l["dia"]: [l["d"], l["u"]] for l in fonte.internet_por_dia(host_id, *_dias(inicio, fim))}
        baldes = baldes_por_dia(inicio, fim)
    valores = {"download": [], "upload": []}
    for balde in baldes:
        d, u = grupos.get(balde, (None, None))
        valores["download"].append(d)
        valores["upload"].append(u)
    return Serie(baldes, por_hora, valores)


# Tudo junto -------------------------------------------------------------------------------

def dados_do_painel(cliente, console, periodo):
    """Números e séries do console no período (relatorios.periodos.PeriodoPainel)."""
    fonte = Fonte(cliente, [console])
    host_id, inicio, fim = console.host_id, periodo.inicio, periodo.fim
    hora_a_hora = periodo.valor in ("24h", "7d")

    link = _dados_link(fonte, host_id, inicio, fim)
    serie_link, saude = _serie_link(fonte, host_id, inicio, fim, hora_a_hora, link)
    serie_clientes, ultima_contagem = _serie_clientes(fonte, host_id, inicio, fim, hora_a_hora)
    consumo = _serie_consumo(fonte, host_id, inicio, fim, periodo.valor == "24h")
    equipamentos = _dados_equipamentos(fonte, host_id, inicio, fim)
    totais_clientes = [v for v in serie_clientes.valores["total"] if v is not None]
    achados, _higiene, _erros = avaliar(fonte, inicio, fim)

    return {
        "numeros": {
            "disponibilidade": link["disponibilidade"] if link else None,
            "horas_com_dado": (link["presentes"], link["esperadas"]) if link else None,
            "perda_media": link["perda_media"] if link else None,
            "latencia_media": link["latencia_media"] if link else None,
            "equipamentos": (sum(1 for e in equipamentos if e["estado"] == "ONLINE"), len(equipamentos)),
            "clientes_agora": ultima_contagem[0] if ultima_contagem else None,
            "clientes_pico": max(totais_clientes) if totais_clientes else None,
            "download": sum(v or 0 for v in consumo.valores["download"]) if consumo.tem_dado() else None,
            "upload": sum(v or 0 for v in consumo.valores["upload"]) if consumo.tem_dado() else None,
        },
        "provedor": link["provedor"] if link else "",
        "plano": link["plano"] if link else None,
        "link": serie_link,
        "saude": saude,
        "clientes": serie_clientes,
        "consumo": consumo,
        "pico": _dados_pico(fonte, host_id, inicio, fim),
        "aplicativos": _dados_aplicativos(fonte, host_id, inicio, fim),
        "equipamentos": equipamentos,
        "achados": achados,
    }
