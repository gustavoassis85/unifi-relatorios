"""Dashboard do cliente: relatório na tela (moldura), exportar PDF e HTML, aviso de geração."""
import pytest
from django.urls import reverse
from django.utils import timezone

from auditoria.models import Acao, EventoOrganizacao
from clientes.models import Cliente
from conexoes.models import ChaveUniFi
from organizacoes.isolamento import contexto
from relatorios.models import Relatorio

pytestmark = pytest.mark.django_db


def relatorio(org, cliente, rotulo="Outubro de 2026", situacao="pronto", html="<html><body>Relatório pronto</body></html>"):
    with contexto(organizacao_id=org.pk):
        return Relatorio.objects.create(
            cliente=cliente, inicio=timezone.now(), fim=timezone.now(), rotulo=rotulo, situacao=situacao,
            pronto_em=timezone.now() if situacao == "pronto" else None, html=html, pdf=b"%PDF-1.7 teste")


def com_chave(org, cliente):
    with contexto(organizacao_id=org.pk):
        chave = ChaveUniFi(cliente=cliente)
        chave.definir("chave-de-teste-abcd-1234")
        chave.save()


def dashboard(client, cliente, **params):
    return client.get(reverse("clientes:detalhe", args=[cliente.pk]), params)


def moldura(html):
    """O <iframe> do relatório na página, ou "" se não há."""
    if "<iframe" not in html:
        return ""
    inicio = html.index("<iframe")
    return html[inicio:html.index(">", inicio) + 1]


def url_ver(cliente, r):
    return reverse("relatorios_cliente:ver", args=[cliente.pk, r.pk])


# Relatório na tela ------------------------------------------------------------------

def test_mostra_o_ultimo_relatorio_pronto_numa_moldura_sem_permissoes(msps, entrar_como):
    relatorio(msps.org_a, msps.cliente_a, "Setembro de 2026")
    novo = relatorio(msps.org_a, msps.cliente_a, "Outubro de 2026")
    relatorio(msps.org_a, msps.cliente_a, "Últimos 7 dias", situacao="falhou")
    html = dashboard(entrar_como(msps.leitor_a), msps.cliente_a).content.decode()
    iframe = moldura(html)
    assert f'src="{url_ver(msps.cliente_a, novo)}"' in iframe
    assert " sandbox" in iframe and "sandbox=" not in iframe     # sandbox vazio: nenhuma permissão
    assert reverse("relatorios_cliente:baixar", args=[msps.cliente_a.pk, novo.pk]) in html
    assert reverse("relatorios_cliente:baixar_html", args=[msps.cliente_a.pk, novo.pk]) in html
    assert "Exportar PDF" in html and "Exportar HTML" in html


def test_relatorio_anterior_pela_lista(msps, entrar_como):
    antigo = relatorio(msps.org_a, msps.cliente_a, "Setembro de 2026")
    relatorio(msps.org_a, msps.cliente_a, "Outubro de 2026")
    client = entrar_como(msps.admin_a)
    html = dashboard(client, msps.cliente_a).content.decode()
    assert f"?relatorio={antigo.pk}" in html                     # "Ver na tela" na lista
    html = dashboard(client, msps.cliente_a, relatorio=antigo.pk).content.decode()
    assert f'src="{url_ver(msps.cliente_a, antigo)}"' in moldura(html)


def test_pedido_de_relatorio_que_nao_serve_cai_no_ultimo_pronto(msps, entrar_como):
    ultimo = relatorio(msps.org_a, msps.cliente_a)
    falhou = relatorio(msps.org_a, msps.cliente_a, situacao="falhou")
    do_b = relatorio(msps.org_b, msps.cliente_b, html="<html>segredo do B</html>")
    with contexto(organizacao_id=msps.org_a.pk):
        filial = Cliente.objects.create(nome="Filial do A")
    da_filial = relatorio(msps.org_a, filial)
    client = entrar_como(msps.admin_a)
    for pedido in (falhou.pk, do_b.pk, da_filial.pk, "abc", "-1", "²", "99999999999999999999"):
        resposta = dashboard(client, msps.cliente_a, relatorio=pedido)
        assert resposta.status_code == 200
        assert f'src="{url_ver(msps.cliente_a, ultimo)}"' in moldura(resposta.content.decode()), pedido


def test_sem_relatorio_pronto_mostra_como_gerar(msps, entrar_como):
    com_chave(msps.org_a, msps.cliente_a)
    html = dashboard(entrar_como(msps.admin_a), msps.cliente_a).content.decode()
    assert moldura(html) == "" and "Nenhum relatório pronto ainda" in html and "Gerar relatório" in html


def test_pagina_libera_moldura_so_do_proprio_sistema(msps, entrar_como):
    relatorio(msps.org_a, msps.cliente_a)
    csp = dashboard(entrar_como(msps.admin_a), msps.cliente_a)["Content-Security-Policy"]
    assert "frame-src 'self'" in csp and "frame-ancestors 'none'" in csp


def test_relatorio_so_entra_em_moldura_do_proprio_sistema(msps, entrar_como):
    r = relatorio(msps.org_a, msps.cliente_a)
    resposta = entrar_como(msps.admin_a).get(url_ver(msps.cliente_a, r))
    assert resposta["X-Frame-Options"] == "SAMEORIGIN"
    csp = resposta["Content-Security-Policy"]
    assert "frame-ancestors 'self'" in csp and "script-src" not in csp and "default-src 'none'" in csp


def test_outras_telas_continuam_sem_moldura(msps, entrar_como):
    resposta = entrar_como(msps.admin_a).get(reverse("clientes:lista"))
    assert resposta["X-Frame-Options"] == "DENY"
    assert "frame-ancestors 'none'" in resposta["Content-Security-Policy"]


# Exportar HTML ----------------------------------------------------------------------

def test_exportar_html_baixa_o_arquivo_e_audita(msps, entrar_como):
    with contexto(organizacao_id=msps.org_a.pk):
        msps.cliente_a.nome = 'Padaria "São João"/../x'
        msps.cliente_a.save()
    r = relatorio(msps.org_a, msps.cliente_a)
    resposta = entrar_como(msps.leitor_a).get(reverse("relatorios_cliente:baixar_html", args=[msps.cliente_a.pk, r.pk]))
    assert resposta.status_code == 200
    assert resposta["Content-Type"] == "text/html; charset=utf-8"
    assert resposta["Content-Disposition"] == (
        'attachment; filename="saude-da-rede-padaria-sao-joao-x-outubro-de-2026.html"')
    assert "Relatório pronto" in resposta.content.decode()
    assert "no-store" in resposta["Cache-Control"]
    with contexto(organizacao_id=msps.org_a.pk):
        (evento,) = EventoOrganizacao.objects.filter(acao=Acao.RELATORIO_BAIXADO)
    assert evento.usuario == msps.leitor_a and evento.detalhes["formato"] == "html"


def test_exportar_pdf_registra_o_formato(msps, entrar_como):
    r = relatorio(msps.org_a, msps.cliente_a)
    entrar_como(msps.admin_a).get(reverse("relatorios_cliente:baixar", args=[msps.cliente_a.pk, r.pk]))
    with contexto(organizacao_id=msps.org_a.pk):
        (evento,) = EventoOrganizacao.objects.filter(acao=Acao.RELATORIO_BAIXADO)
    assert evento.detalhes["formato"] == "pdf"


def test_exportar_html_de_outra_organizacao_ou_nao_pronto_da_404(msps, entrar_como):
    do_b = relatorio(msps.org_b, msps.cliente_b)
    gerando = relatorio(msps.org_a, msps.cliente_a, situacao="gerando")
    client = entrar_como(msps.admin_a)
    assert client.get(reverse("relatorios_cliente:baixar_html", args=[msps.cliente_b.pk, do_b.pk])).status_code == 404
    assert client.get(reverse("relatorios_cliente:baixar_html", args=[msps.cliente_a.pk, do_b.pk])).status_code == 404
    assert client.get(reverse("relatorios_cliente:baixar_html", args=[msps.cliente_a.pk, gerando.pk])).status_code == 404


# Gerando ----------------------------------------------------------------------------

def test_enquanto_gera_mostra_o_aviso_que_se_atualiza(msps, entrar_como):
    com_chave(msps.org_a, msps.cliente_a)
    client = entrar_como(msps.admin_a)
    html = client.post(reverse("relatorios_cliente:gerar", args=[msps.cliente_a.pk]), {"periodo": "7d"},
                       follow=True).content.decode()
    assert "Gerando o relatório de últimos 7 dias" in html
    assert f'hx-get="{reverse("relatorios_cliente:situacao", args=[msps.cliente_a.pk])}"' in html

    resposta = client.get(reverse("relatorios_cliente:situacao", args=[msps.cliente_a.pk]))
    assert resposta.status_code == 200 and "Gerando o relatório" in resposta.content.decode()


def test_quando_fica_pronto_a_pagina_recarrega(msps, entrar_como):
    relatorio(msps.org_a, msps.cliente_a)
    resposta = entrar_como(msps.admin_a).get(reverse("relatorios_cliente:situacao", args=[msps.cliente_a.pk]))
    assert resposta.status_code == 204 and resposta["HX-Refresh"] == "true"


def test_aviso_de_geracao_de_outra_organizacao_da_404(msps, entrar_como):
    relatorio(msps.org_b, msps.cliente_b, situacao="gerando")
    resposta = entrar_como(msps.admin_a).get(reverse("relatorios_cliente:situacao", args=[msps.cliente_b.pk]))
    assert resposta.status_code == 404
