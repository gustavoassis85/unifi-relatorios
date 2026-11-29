"""Barra do topo do Dashboard: última coleta, "Coletar agora", período e console."""
from datetime import datetime, timezone as tz

import pytest
from django.urls import reverse

from coletas.models import ExecucaoColeta
from coletas.tarefas import TIPO
from conexoes.models import ChaveUniFi, Console
from organizacoes.isolamento import contexto
from relatorios.periodos import FUSO, meses_do_painel, periodo_do_painel
from tarefas.models import Situacao, Tarefa

pytestmark = pytest.mark.django_db


def preparar(org, cliente, host_id="udr:1", nome="UDR Lab"):
    with contexto(organizacao_id=org.pk):
        if not ChaveUniFi.objects.filter(cliente=cliente).exists():
            chave = ChaveUniFi(cliente=cliente)
            chave.definir("chaveDeTeste-0123456789-" + host_id[:4])
            chave.save()
        return Console.objects.create(cliente=cliente, host_id=host_id, nome=nome, conectado=True, acompanhar=True)


@pytest.fixture
def cenario(msps):
    msps.udr = preparar(msps.org_a, msps.cliente_a)
    msps.udr_b = preparar(msps.org_b, msps.cliente_b)
    return msps


def dashboard(client, cliente, **params):
    return client.get(reverse("clientes:detalhe", args=[cliente.pk]), params).content.decode()


# Períodos -------------------------------------------------------------------------------

AGORA = datetime(2026, 11, 29, 15, 0, tzinfo=tz.utc)


def test_periodo_fora_da_lista_vira_7_dias():
    for valor in (None, "", "1d", "mes:2020-01", "mes:2026-13", "7d' or 1=1", "²"):
        assert periodo_do_painel(valor, AGORA).valor == "7d", valor


def test_periodos_do_painel():
    p = periodo_do_painel("24h", AGORA)
    assert (p.fim - p.inicio).total_seconds() == 24 * 3600 and not p.vira_relatorio
    assert periodo_do_painel("30d", AGORA).vira_relatorio
    corrente = periodo_do_painel("mes:2026-11", AGORA)
    assert corrente.inicio == datetime(2026, 11, 1, tzinfo=FUSO) and corrente.fim == AGORA
    assert not corrente.vira_relatorio and corrente.rotulo == "Novembro de 2026"
    fechado = periodo_do_painel("mes:2025-11", AGORA)                 # 12 meses atrás ainda está na lista
    assert fechado.vira_relatorio and fechado.fim.astimezone(FUSO).day == 30
    assert periodo_do_painel("mes:2025-10", AGORA).valor == "7d"     # 13 meses atrás, não


# Barra ----------------------------------------------------------------------------------

def test_padrao_e_7_dias_e_os_botoes_mantem_o_periodo(cenario, entrar_como):
    html = dashboard(entrar_como(cenario.admin_a), cenario.cliente_a)
    assert 'href="?periodo=7d" aria-current="page"' in html
    assert 'href="?periodo=24h"' in html and 'href="?periodo=30d"' in html
    assert "Dashboard <span class=\"nota\">· Últimos 7 dias</span>" in html


def test_mes_escolhido_aparece_marcado(cenario, entrar_como):
    mes, rotulo = meses_do_painel()[2]
    html = dashboard(entrar_como(cenario.admin_a), cenario.cliente_a, periodo=mes)
    assert f'<option value="{mes}" selected>{rotulo}</option>' in html
    assert 'aria-current="page">7 dias' not in html


def test_em_24_horas_nao_gera_relatorio(cenario, entrar_como):
    client = entrar_como(cenario.admin_a)
    html = dashboard(client, cenario.cliente_a, periodo="24h")
    assert "O relatório sai para 7 dias, 30 dias ou mês fechado." in html
    assert 'disabled aria-describedby="sem-relatorio">Gerar relatório' in html
    html = client.post(reverse("relatorios_cliente:gerar", args=[cenario.cliente_a.pk]), {"periodo": "24h"},
                       follow=True).content.decode()
    assert "Escolha um deles no topo" in html


def test_gerar_volta_ao_dashboard_com_o_periodo(cenario, entrar_como):
    resposta = entrar_como(cenario.admin_a).post(
        reverse("relatorios_cliente:gerar", args=[cenario.cliente_a.pk]), {"periodo": "30d", "console": cenario.udr.pk})
    assert resposta["Location"] == (reverse("clientes:detalhe", args=[cenario.cliente_a.pk])
                                    + f"?periodo=30d&console={cenario.udr.pk}")


def test_mostra_a_ultima_coleta(cenario, entrar_como):
    with contexto(organizacao_id=cenario.org_a.pk):
        ExecucaoColeta.objects.create(cliente=cenario.cliente_a, resultado="parcial",
                                      iniciada_em=datetime(2026, 11, 29, 17, 30, tzinfo=tz.utc))
    html = dashboard(entrar_como(cenario.leitor_a), cenario.cliente_a)
    assert "Última coleta <strong>29/11 14:30</strong> · Parte falhou" in html
    assert "Coletar agora" not in html                               # leitura não pede coleta


def test_escolha_do_console_so_entre_os_do_cliente(cenario, entrar_como):
    outro = preparar(cenario.org_a, cenario.cliente_a, "usg:2", "Gateway da loja")
    client = entrar_como(cenario.admin_a)
    html = dashboard(client, cenario.cliente_a, console=outro.pk)
    assert f'<option value="{outro.pk}" selected>Gateway da loja</option>' in html
    for pedido in (cenario.udr_b.pk, "abc", "²", "99999999999999999999"):
        html = dashboard(client, cenario.cliente_a, console=pedido)
        assert f'<option value="{outro.pk}" selected>' in html, pedido   # o primeiro em ordem de nome


def test_um_console_so_nao_mostra_a_lista(cenario, entrar_como):
    assert 'name="console"' not in dashboard(entrar_como(cenario.admin_a), cenario.cliente_a).split("filtros-dashboard")[1]


def test_sem_console_acompanhado_aponta_para_a_conexao(msps, entrar_como):
    with contexto(organizacao_id=msps.org_a.pk):
        chave = ChaveUniFi(cliente=msps.cliente_a)
        chave.definir("chaveDeTeste-0123456789-x")
        chave.save()
    html = dashboard(entrar_como(msps.admin_a), msps.cliente_a)
    assert "Nenhum console acompanhado" in html and "Coletar agora" not in html


# Coletar agora pelo Dashboard -------------------------------------------------------------

def test_coletar_agora_volta_ao_dashboard_com_periodo_e_console(cenario, entrar_como):
    resposta = entrar_como(cenario.operador_a).post(
        reverse("coletas:coletar_agora", args=[cenario.cliente_a.pk]),
        {"voltar": "dashboard", "periodo": "24h", "console": cenario.udr.pk})
    assert resposta["Location"] == (reverse("clientes:detalhe", args=[cenario.cliente_a.pk])
                                    + f"?periodo=24h&console={cenario.udr.pk}")
    assert Tarefa.objects.filter(tipo=TIPO, cliente_id=cenario.cliente_a.pk).count() == 1


def test_voltar_so_aceita_valores_conferidos(cenario, entrar_como):
    resposta = entrar_como(cenario.admin_a).post(
        reverse("coletas:coletar_agora", args=[cenario.cliente_a.pk]),
        {"voltar": "dashboard", "periodo": "https://exemplo.com", "console": "//exemplo.com"})
    assert resposta["Location"] == reverse("clientes:detalhe", args=[cenario.cliente_a.pk]) + "?periodo=7d"
    resposta = entrar_como(cenario.admin_a).post(
        reverse("coletas:coletar_agora", args=[cenario.cliente_a.pk]), {"voltar": "https://exemplo.com"})
    assert resposta["Location"] == reverse("clientes:conexao", args=[cenario.cliente_a.pk])


def test_coletando_mostra_aviso_que_se_atualiza(cenario, entrar_como):
    client = entrar_como(cenario.admin_a)
    client.post(reverse("coletas:coletar_agora", args=[cenario.cliente_a.pk]), {"voltar": "dashboard"})
    html = dashboard(client, cenario.cliente_a)
    assert f'hx-get="{reverse("coletas:situacao", args=[cenario.cliente_a.pk])}"' in html
    assert "Coleta na fila desde" in html
    resposta = client.get(reverse("coletas:situacao", args=[cenario.cliente_a.pk]))
    assert resposta.status_code == 200 and "Coleta na fila desde" in resposta.content.decode()

    Tarefa.objects.filter(tipo=TIPO, cliente_id=cenario.cliente_a.pk).update(situacao=Situacao.FEITA)
    resposta = client.get(reverse("coletas:situacao", args=[cenario.cliente_a.pk]))
    assert resposta.status_code == 204 and resposta["HX-Refresh"] == "true"


def test_situacao_da_coleta_de_outra_organizacao_da_404(cenario, entrar_como):
    resposta = entrar_como(cenario.admin_a).get(reverse("coletas:situacao", args=[cenario.cliente_b.pk]))
    assert resposta.status_code == 404
