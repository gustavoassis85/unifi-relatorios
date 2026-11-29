"""Períodos que o MSP pode escolher: últimos 7 dias, últimos 30 dias ou um mês fechado."""
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from django.utils import timezone

FUSO = ZoneInfo("America/Sao_Paulo")
MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro",
         "outubro", "novembro", "dezembro"]
MESES_NA_LISTA = 13   # dados agregados ficam 13 meses


class PeriodoInvalido(ValueError):
    pass


def _mes_anterior(ano, mes):
    return (ano - 1, 12) if mes == 1 else (ano, mes - 1)


def opcoes(agora=None):
    """[(valor, rótulo)], com o mês anterior primeiro (é o padrão)."""
    local = timezone.localtime(agora or timezone.now(), FUSO)
    lista, ano, mes = [], local.year, local.month
    for _ in range(MESES_NA_LISTA):
        ano, mes = _mes_anterior(ano, mes)
        lista.append((f"mes:{ano}-{mes:02d}", f"{MESES[mes - 1].capitalize()} de {ano}"))
    return lista[:1] + [("30d", "Últimos 30 dias"), ("7d", "Últimos 7 dias")] + lista[1:]


def resolver(valor, agora=None):
    """Devolve (início, fim, rótulo). Só aceita os valores oferecidos em opcoes()."""
    agora = agora or timezone.now()
    if valor in ("7d", "30d"):
        dias = int(valor[:-1])
        return agora - timedelta(days=dias), agora, f"Últimos {dias} dias"
    if valor not in dict(opcoes(agora)):
        raise PeriodoInvalido("Período inválido.")
    ano, mes = (int(x) for x in re.fullmatch(r"mes:(\d{4})-(\d{2})", valor).groups())
    inicio = datetime(ano, mes, 1, tzinfo=FUSO)
    proximo = datetime(ano + (mes == 12), mes % 12 + 1, 1, tzinfo=FUSO)
    return inicio, proximo - timedelta(seconds=1), f"{MESES[mes - 1].capitalize()} de {ano}"


# Dashboard ---------------------------------------------------------------------------
# Além dos períodos do relatório, o Dashboard mostra as últimas 24 horas e o mês corrente (até agora).

PADRAO_PAINEL = "7d"
RAPIDOS = [("24h", "24 h"), ("7d", "7 dias"), ("30d", "30 dias")]


@dataclass(frozen=True)
class PeriodoPainel:
    valor: str
    inicio: datetime
    fim: datetime
    rotulo: str
    vira_relatorio: bool     # o relatório só sai para 7 dias, 30 dias e mês fechado


def meses_do_painel(agora=None):
    """[(valor, rótulo)] do mês corrente para trás, 13 meses ao todo."""
    local = timezone.localtime(agora or timezone.now(), FUSO)
    lista, ano, mes = [], local.year, local.month
    for _ in range(MESES_NA_LISTA):
        lista.append((f"mes:{ano}-{mes:02d}", f"{MESES[mes - 1].capitalize()} de {ano}"))
        ano, mes = _mes_anterior(ano, mes)
    return lista


def periodo_do_painel(valor, agora=None):
    """O período pedido no endereço (?periodo=). Qualquer valor fora da lista vira o padrão."""
    agora = agora or timezone.now()
    meses = dict(meses_do_painel(agora))
    if valor not in dict(RAPIDOS) and valor not in meses:
        valor = PADRAO_PAINEL
    if valor == "24h":
        return PeriodoPainel(valor, agora - timedelta(hours=24), agora, "Últimas 24 horas", False)
    if valor in ("7d", "30d"):
        inicio, fim, rotulo = resolver(valor, agora)
        return PeriodoPainel(valor, inicio, fim, rotulo, True)
    ano, mes = (int(x) for x in re.fullmatch(r"mes:(\d{4})-(\d{2})", valor).groups())
    inicio = datetime(ano, mes, 1, tzinfo=FUSO)
    proximo = datetime(ano + (mes == 12), mes % 12 + 1, 1, tzinfo=FUSO)
    fechado = proximo <= agora
    fim = proximo - timedelta(seconds=1) if fechado else agora
    return PeriodoPainel(valor, inicio, fim, meses[valor], fechado)
