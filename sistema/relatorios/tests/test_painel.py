"""Dados dos painéis do Dashboard: baldes por hora e por dia, buracos, somas e isolamento."""
from datetime import date, datetime, timedelta, timezone as tz

import pytest

from coletas.models import ClientesAmostra, InternetDia, InternetHora, WanHora
from conexoes.models import Console
from organizacoes.isolamento import contexto
from relatorios.painel import baldes_por_dia, baldes_por_hora, dados_do_painel, estado_da_hora
from relatorios.periodos import FUSO, periodo_do_painel

pytestmark = pytest.mark.django_db

AGORA = datetime(2026, 11, 29, 18, 7, tzinfo=tz.utc)        # 15:07 em Brasília


def local(dia, hora):
    return datetime(2026, 11, dia, hora, tzinfo=FUSO)


@pytest.fixture
def cenario(msps):
    with contexto(organizacao_id=msps.org_a.pk):
        msps.udr = Console.objects.create(cliente=msps.cliente_a, host_id="udr:1", nome="UDR", acompanhar=True)
    with contexto(organizacao_id=msps.org_b.pk):
        msps.udr_b = Console.objects.create(cliente=msps.cliente_b, host_id="udr:1", nome="UDR do B", acompanhar=True)
    return msps


def wan(org, cliente, console, momento, perda=0.0, latencia=10.0):
    with contexto(organizacao_id=org.pk):
        WanHora.objects.create(cliente=cliente, console=console, site_id="s1", horario=momento,
                               perda_pct=perda, latencia_media=latencia, latencia_max=latencia * 2,
                               provedor="V.tal", download_kbps=400000, upload_kbps=300000)


def painel(m, valor):
    with contexto(organizacao_id=m.org_a.pk):
        return dados_do_painel(m.cliente_a, m.udr, periodo_do_painel(valor, AGORA))


# Baldes ---------------------------------------------------------------------------------

def test_24_horas_sao_24_horas_cheias_no_fuso_de_brasilia():
    p = periodo_do_painel("24h", AGORA)
    baldes = baldes_por_hora(p.inicio, p.fim)
    assert len(baldes) == 24
    assert baldes[0] == local(28, 16) and baldes[-1] == local(29, 15)


def test_dias_do_mes_fechado():
    p = periodo_do_painel("mes:2026-10", AGORA)
    baldes = baldes_por_dia(p.inicio, p.fim)
    assert baldes[0] == date(2026, 10, 1) and baldes[-1] == date(2026, 10, 31) and len(baldes) == 31


def test_estado_da_hora():
    assert [estado_da_hora(p) for p in (None, 0, 1.4, 1.5, 19.9, 20)] == [
        "vazio", "ok", "ok", "atencao", "atencao", "critico"]


# Séries ---------------------------------------------------------------------------------

def test_link_por_hora_com_buraco(cenario):
    m = cenario
    wan(m.org_a, m.cliente_a, m.udr, local(29, 12), perda=0.0, latencia=10)
    wan(m.org_a, m.cliente_a, m.udr, local(29, 14), perda=25.0, latencia=30)    # 13h sem dado
    dados = painel(m, "24h")
    serie = dados["link"]
    i = serie.baldes.index(local(29, 12))
    assert serie.valores["latencia"][i:i + 3] == [10, None, 30]
    assert serie.valores["perda"][i:i + 3] == [0.0, None, 25.0]
    assert dados["saude"][i:i + 3] == ["ok", "vazio", "critico"]
    assert dados["numeros"]["horas_com_dado"] == (2, 3)            # a hora sem dado conta como possível queda
    assert dados["provedor"] == "V.tal" and dados["plano"] == (400000, 300000)


def test_link_por_dia_em_30_dias(cenario):
    m = cenario
    for hora in range(24):
        wan(m.org_a, m.cliente_a, m.udr, local(20, hora), perda=0.0)
    dados = painel(m, "30d")
    serie = dados["link"]
    assert not serie.por_hora and len(serie.baldes) == 31
    i = serie.baldes.index(date(2026, 11, 20))
    assert serie.valores["latencia"][i] == 10 and serie.valores["latencia"][i - 1] is None


def test_clientes_soma_os_sites_de_cada_coleta(cenario):
    m = cenario
    with contexto(organizacao_id=m.org_a.pk):
        for site, total, cabo, wifi in (("s1", 10, 4, 6), ("s2", 5, 5, 0)):
            ClientesAmostra.objects.create(cliente=m.cliente_a, console=m.udr, site_id=site, total=total,
                                           cabo=cabo, wifi=wifi, coletado_em=local(29, 14) + timedelta(minutes=30))
    dados = painel(m, "24h")
    i = dados["clientes"].baldes.index(local(29, 14))
    assert dados["clientes"].valores["total"][i] == 15 and dados["clientes"].valores["wifi"][i] == 6
    assert dados["numeros"]["clientes_agora"] == 15 and dados["numeros"]["clientes_pico"] == 15


def test_consumo_por_hora_em_24h_e_por_dia_em_7_dias(cenario):
    m = cenario
    with contexto(organizacao_id=m.org_a.pk):
        InternetHora.objects.create(cliente=m.cliente_a, console=m.udr, site="default", hora=local(29, 10),
                                    download_bytes=2_000_000_000, upload_bytes=500_000_000)
        InternetDia.objects.create(cliente=m.cliente_a, console=m.udr, site="default", dia=date(2026, 11, 27),
                                   download_bytes=9_000_000_000, upload_bytes=1_000_000_000)
    dados = painel(m, "24h")
    assert dados["consumo"].por_hora and dados["numeros"]["download"] == 2_000_000_000
    dados = painel(m, "7d")
    consumo = dados["consumo"]
    assert not consumo.por_hora
    assert consumo.valores["download"][consumo.baldes.index(date(2026, 11, 27))] == 9_000_000_000
    assert dados["numeros"]["download"] == 9_000_000_000


def test_sem_dado_nenhum(cenario):
    dados = painel(cenario, "7d")
    assert dados["numeros"]["disponibilidade"] is None and dados["numeros"]["download"] is None
    assert not dados["link"].tem_dado() and not dados["clientes"].tem_dado()
    assert set(dados["saude"]) == {"vazio"} and dados["equipamentos"] == []


def test_dado_do_mesmo_host_em_outro_msp_nao_entra(cenario):
    m = cenario
    wan(m.org_b, m.cliente_b, m.udr_b, local(29, 12), perda=50.0, latencia=999)
    dados = painel(m, "24h")
    assert not dados["link"].tem_dado() and dados["numeros"]["perda_media"] is None
