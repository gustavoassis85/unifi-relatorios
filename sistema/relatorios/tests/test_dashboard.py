"""Dashboard do cliente: relatórios (ver em aba nova, exportar PDF e HTML, excluir) e aviso de geração."""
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


def url_ver(cliente, r):
    return reverse("relatorios_cliente:ver", args=[cliente.pk, r.pk])


def url_excluir(cliente, r):
    return reverse("relatorios_cliente:excluir", args=[cliente.pk, r.pk])


# Relatórios na lista ----------------------------------------------------------------

def test_relatorio_pronto_tem_ver_em_aba_nova_pdf_e_html(msps, entrar_como):
    r = relatorio(msps.org_a, msps.cliente_a)
    html = dashboard(entrar_como(msps.leitor_a), msps.cliente_a).content.decode()
    assert f'href="{url_ver(msps.cliente_a, r)}" target="_blank" rel="noopener"' in html
    assert reverse("relatorios_cliente:baixar", args=[msps.cliente_a.pk, r.pk]) in html
    assert reverse("relatorios_cliente:baixar_html", args=[msps.cliente_a.pk, r.pk]) in html
    assert "<iframe" not in html


def test_nenhuma_tela_aceita_moldura(msps, entrar_como):
    r = relatorio(msps.org_a, msps.cliente_a)
    client = entrar_como(msps.admin_a)
    for url in (reverse("clientes:detalhe", args=[msps.cliente_a.pk]), url_ver(msps.cliente_a, r),
                reverse("clientes:lista")):
        resposta = client.get(url)
        assert resposta["X-Frame-Options"] == "DENY", url
        assert "frame-ancestors 'none'" in resposta["Content-Security-Policy"], url
    assert "frame-src" not in client.get(reverse("clientes:detalhe", args=[msps.cliente_a.pk]))["Content-Security-Policy"]


def test_pagina_do_relatorio_sem_script(msps, entrar_como):
    r = relatorio(msps.org_a, msps.cliente_a)
    csp = entrar_como(msps.admin_a).get(url_ver(msps.cliente_a, r))["Content-Security-Policy"]
    assert "default-src 'none'" in csp and "script-src" not in csp


def test_sem_relatorio_mostra_lista_vazia(msps, entrar_como):
    com_chave(msps.org_a, msps.cliente_a)
    html = dashboard(entrar_como(msps.admin_a), msps.cliente_a).content.decode()
    assert "Nenhum relatório gerado ainda" in html and "Gerar relatório" in html


# Excluir ----------------------------------------------------------------------------

def test_excluir_pede_confirmacao_com_o_nome(msps, entrar_como):
    r = relatorio(msps.org_a, msps.cliente_a, "Setembro de 2026")
    client = entrar_como(msps.operador_a)
    assert url_excluir(msps.cliente_a, r) in dashboard(client, msps.cliente_a).content.decode()
    html = client.get(url_excluir(msps.cliente_a, r)).content.decode()
    assert "Excluir o relatório Setembro de 2026?" in html
    with contexto(organizacao_id=msps.org_a.pk):
        assert Relatorio.objects.filter(pk=r.pk).exists()        # só a confirmação não exclui


def test_excluir_apaga_o_relatorio_os_envios_e_audita(msps, entrar_como):
    from envios.models import Envio

    r = relatorio(msps.org_a, msps.cliente_a, "Setembro de 2026")
    fica = relatorio(msps.org_a, msps.cliente_a, "Outubro de 2026")
    with contexto(organizacao_id=msps.org_a.pk):
        Envio.objects.create(cliente=msps.cliente_a, relatorio=r, destinatarios=["a@exemplo.com"])
    client = entrar_como(msps.admin_a)
    resposta = client.post(url_excluir(msps.cliente_a, r), follow=True)
    assert "Relatório excluído: Setembro de 2026." in resposta.content.decode()
    with contexto(organizacao_id=msps.org_a.pk):
        assert list(Relatorio.objects.filter(cliente=msps.cliente_a).values_list("pk", flat=True)) == [fica.pk]
        assert not Envio.objects.filter(relatorio_id=r.pk).exists()
        (evento,) = EventoOrganizacao.objects.filter(acao=Acao.RELATORIO_EXCLUIDO)
    assert evento.usuario == msps.admin_a and evento.detalhes["periodo"] == "Setembro de 2026"
    assert client.get(url_ver(msps.cliente_a, r)).status_code == 404


def test_relatorio_que_falhou_tambem_pode_ser_excluido(msps, entrar_como):
    r = relatorio(msps.org_a, msps.cliente_a, situacao="falhou")
    entrar_como(msps.admin_a).post(url_excluir(msps.cliente_a, r))
    with contexto(organizacao_id=msps.org_a.pk):
        assert not Relatorio.objects.filter(pk=r.pk).exists()


def test_relatorio_gerando_nao_pode_ser_excluido(msps, entrar_como):
    r = relatorio(msps.org_a, msps.cliente_a, situacao="gerando")
    client = entrar_como(msps.admin_a)
    assert url_excluir(msps.cliente_a, r) not in dashboard(client, msps.cliente_a).content.decode()
    html = client.post(url_excluir(msps.cliente_a, r), follow=True).content.decode()
    assert "ainda está sendo gerado" in html
    with contexto(organizacao_id=msps.org_a.pk):
        assert Relatorio.objects.filter(pk=r.pk).exists()


def test_leitura_nao_exclui_nem_ve_o_botao(msps, entrar_como):
    r = relatorio(msps.org_a, msps.cliente_a)
    client = entrar_como(msps.leitor_a)
    assert url_excluir(msps.cliente_a, r) not in dashboard(client, msps.cliente_a).content.decode()
    assert client.get(url_excluir(msps.cliente_a, r)).status_code == 403
    assert client.post(url_excluir(msps.cliente_a, r)).status_code == 403
    with contexto(organizacao_id=msps.org_a.pk):
        assert Relatorio.objects.filter(pk=r.pk).exists()


def test_admin_de_a_nao_exclui_relatorio_de_b(msps, entrar_como):
    do_b = relatorio(msps.org_b, msps.cliente_b)
    with contexto(organizacao_id=msps.org_a.pk):
        filial = Cliente.objects.create(nome="Filial do A")
    da_filial = relatorio(msps.org_a, filial)
    client = entrar_como(msps.admin_a)
    assert client.post(url_excluir(msps.cliente_b, do_b)).status_code == 404
    assert client.post(url_excluir(msps.cliente_a, do_b)).status_code == 404
    assert client.post(url_excluir(msps.cliente_a, da_filial)).status_code == 404   # outro cliente do A
    with contexto(organizacao_id=msps.org_b.pk):
        assert Relatorio.objects.filter(pk=do_b.pk).exists()
    with contexto(organizacao_id=msps.org_a.pk):
        assert Relatorio.objects.filter(pk=da_filial.pk).exists()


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
