"""Painéis na tela do Dashboard: números, gráficos (JSON escapado), tabelas e isolamento."""
import json
import re
from datetime import date, datetime, timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from coletas.models import AplicativoDia, Catalogo, EquipamentoAmostra, WanHora
from conexoes.models import ChaveUniFi, Console
from organizacoes.isolamento import contexto
from relatorios.periodos import FUSO
from relatorios.widgets import bytes_legiveis, marcas, numero

pytestmark = pytest.mark.django_db


@pytest.fixture
def cenario(msps):
    for org, cliente, nome in ((msps.org_a, msps.cliente_a, "udr"), (msps.org_b, msps.cliente_b, "udr_b")):
        with contexto(organizacao_id=org.pk):
            chave = ChaveUniFi(cliente=cliente)
            chave.definir("chaveDeTeste-0123456789-abcd")
            chave.save()
            setattr(msps, nome, Console.objects.create(cliente=cliente, host_id="udr:1", nome="UDR", acompanhar=True))
    return msps


def dashboard(client, cliente, **params):
    return client.get(reverse("clientes:detalhe", args=[cliente.pk]), params).content.decode()


def dados_do_grafico(html, identificador):
    achado = re.search(rf'<script id="dados-{identificador}" type="application/json">(.*?)</script>', html, re.S)
    return json.loads(achado.group(1)) if achado else None


def hora_cheia(horas_atras):
    agora = timezone.now().astimezone(FUSO).replace(minute=0, second=0, microsecond=0)
    return agora - timedelta(hours=horas_atras)


# Formatação ---------------------------------------------------------------------------------

def test_numeros_no_jeito_brasileiro():
    assert numero(1234.56) == "1.234,6" and numero(None) == "—" and numero(3, 0) == "3"
    assert bytes_legiveis(1_500_000_000) == "1,5 GB" and bytes_legiveis(2_500_000) == "2,5 MB"


def test_marcas_do_eixo():
    dias = [date(2026, 11, d) for d in (1, 2)]
    assert marcas(dias, False) == [[0, "01/11"], [1, "02/11"]]
    horas = [datetime(2026, 11, 28, 23, tzinfo=FUSO), datetime(2026, 11, 29, 0, tzinfo=FUSO)]
    assert marcas(horas, True) == [[0, "23h"], [1, "29/11"]]


# Tela -----------------------------------------------------------------------------------------

def test_painel_com_dados_do_link(cenario, entrar_como):
    m = cenario
    with contexto(organizacao_id=m.org_a.pk):
        for h, perda in ((5, 0.0), (4, 3.0), (2, 25.0)):
            WanHora.objects.create(cliente=m.cliente_a, console=m.udr, site_id="s1", horario=hora_cheia(h),
                                   perda_pct=perda, latencia_media=10.0, latencia_max=20.0, provedor="V.tal")
    html = dashboard(entrar_como(m.leitor_a), m.cliente_a, periodo="24h")
    assert "Disponibilidade estimada" in html and "75,0%" in html          # 3 de 4 horas com dado
    perda = dados_do_grafico(html, "perda")
    assert perda["tipo"] == "colunas" and perda["unidade"] == "%" and len(perda["rotulos"]) == 24
    assert [v for v in perda["series"][0]["valores"] if v is not None] == [0.0, 3.0, 25.0]
    assert perda["limite"]["valor"] == 1.5
    saude = dados_do_grafico(html, "saude")
    assert saude["estados"].count("critico") == 1 and saude["estados"].count("vazio") == 21
    assert "Ver tabela" in html and "<td>25,0 %</td>" in html
    assert "js/graficos.js" in html


def test_painel_sem_dados_mostra_aviso_e_nao_quebra(cenario, entrar_como):
    html = dashboard(entrar_como(cenario.admin_a), cenario.cliente_a, periodo="30d")
    assert "Sem dados neste período." in html and dados_do_grafico(html, "latencia") is None
    assert "Nenhum ponto de atenção neste período." in html


def test_nomes_vindos_da_unifi_nao_viram_codigo(cenario, entrar_como):
    m = cenario
    Catalogo.objects.create(tipo="dpi_aplicativo", id_unifi=7, nome='</script><img src=x onerror=alert(1)>')
    hoje = timezone.localdate(timezone=FUSO)
    with contexto(organizacao_id=m.org_a.pk):
        AplicativoDia.objects.create(cliente=m.cliente_a, console=m.udr, site="default", dia=hoje, categoria_id=5,
                                     aplicativo_id=7, download_bytes=3_000_000, upload_bytes=1_000_000)
        EquipamentoAmostra.objects.create(cliente=m.cliente_a, console=m.udr, site_id="s1", device_id="d1",
                                          nome="<b>Switch</b>", estado="ONLINE")
    html = dashboard(entrar_como(m.admin_a), m.cliente_a, periodo="7d")
    assert "<img src=x" not in html and "<b>Switch</b>" not in html
    assert "&lt;b&gt;Switch&lt;/b&gt;" in html
    apps = dados_do_grafico(html, "aplicativos")
    assert apps["rotulos"] == ['</script><img src=x onerror=alert(1)>']       # chega intacto só como dado


def test_console_de_outro_msp_nunca_entra(cenario, entrar_como):
    m = cenario
    with contexto(organizacao_id=m.org_b.pk):
        WanHora.objects.create(cliente=m.cliente_b, console=m.udr_b, site_id="s1", horario=hora_cheia(2),
                               perda_pct=99.0, latencia_media=999.0, provedor="Provedor do B")
    html = dashboard(entrar_como(m.admin_a), m.cliente_a, periodo="24h", console=m.udr_b.pk)
    assert "Provedor do B" not in html and "999" not in html
    assert dados_do_grafico(html, "perda") is None                            # o console do A está sem dado


def test_painel_de_cliente_de_outro_msp_da_404(cenario, entrar_como):
    resposta = entrar_como(cenario.admin_a).get(reverse("clientes:detalhe", args=[cenario.cliente_b.pk]))
    assert resposta.status_code == 404


def test_erro_nos_paineis_nao_derruba_a_pagina(cenario, entrar_como, monkeypatch):
    def quebra(*args, **kwargs):
        raise ValueError("dado estranho")

    monkeypatch.setattr("relatorios.painel.dados_do_painel", quebra)
    resposta = entrar_como(cenario.admin_a).get(reverse("clientes:detalhe", args=[cenario.cliente_a.pk]))
    assert resposta.status_code == 200
    html = resposta.content.decode()
    assert "Não deu para montar os painéis agora." in html and "Relatórios" in html
