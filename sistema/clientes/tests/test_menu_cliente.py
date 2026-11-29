"""Página do cliente em telas (planos/visual-2-cliente.md): menu no painel lateral, cada
assunto com o seu endereço, isolamento entre MSPs e papéis."""
import pytest
from django.urls import reverse

from conexoes.models import ChaveUniFi
from organizacoes.isolamento import contexto

pytestmark = pytest.mark.django_db

TELAS = ["clientes:detalhe", "clientes:conexao", "clientes:agendamentos", "clientes:ajustes"]


def com_chave(org, cliente):
    with contexto(organizacao_id=org.pk):
        chave = ChaveUniFi(cliente=cliente)
        chave.definir("chave-de-teste-abcd")
        chave.save()


def menu(html):
    """O trecho do menu do cliente no painel lateral."""
    assert 'class="menu-cliente"' in html
    return html.split('class="menu-cliente"')[1].split("</ul>")[0]


@pytest.mark.parametrize("tela", TELAS)
def test_cada_tela_de_cliente_de_outra_organizacao_da_404(msps, entrar_como, tela):
    com_chave(msps.org_b, msps.cliente_b)
    assert entrar_como(msps.admin_a).get(reverse(tela, args=[msps.cliente_b.pk])).status_code == 404


def test_cada_tela_abre_com_o_menu_e_marca_o_item_certo(msps, entrar_como):
    com_chave(msps.org_a, msps.cliente_a)
    client = entrar_como(msps.admin_a)
    marcados = {"clientes:detalhe": "Dashboard", "clientes:conexao": "Conexão",
                "clientes:agendamentos": "Agendamentos", "clientes:ajustes": "Ajustes"}
    for tela, item in marcados.items():
        resposta = client.get(reverse(tela, args=[msps.cliente_a.pk]))
        assert resposta.status_code == 200, tela
        html = resposta.content.decode()
        trecho = menu(html)
        atual = trecho.split('aria-current="page"')[1].split("</a>")[0]
        assert item in atual and trecho.count('aria-current="page"') == 1, tela
        assert "Todos os clientes" in html and "Padaria do A" in html
        assert "{#" not in html and "#}" not in html  # comentário de template vazando na página
        # dentro de um cliente, a lista de clientes (busca e filtro) sai do painel
        assert 'id="lista-painel"' not in html and 'id="busca-cliente"' not in html


def test_telas_de_acao_tambem_mostram_o_menu_no_item_certo(msps, entrar_como):
    com_chave(msps.org_a, msps.cliente_a)
    client = entrar_como(msps.admin_a)
    for url, item in [
        (reverse("conexoes:chave", args=[msps.cliente_a.pk]), "Conexão"),
        (reverse("envios_cliente:novo", args=[msps.cliente_a.pk]), "Agendamentos"),
        (reverse("clientes:apagar", args=[msps.cliente_a.pk]), "Ajustes"),
    ]:
        trecho = menu(client.get(url).content.decode())
        assert item in trecho.split('aria-current="page"')[1].split("</a>")[0], url


def test_menu_nao_mostra_nada_de_outra_organizacao(msps, entrar_como):
    com_chave(msps.org_a, msps.cliente_a)
    html = entrar_como(msps.admin_a).get(reverse("clientes:conexao", args=[msps.cliente_a.pk])).content.decode()
    assert "Escola do B" not in html


def test_dashboard_sem_chave_e_sem_relatorio_vai_para_a_conexao(msps, entrar_como):
    resposta = entrar_como(msps.admin_a).get(reverse("clientes:detalhe", args=[msps.cliente_a.pk]))
    assert resposta.status_code == 302
    assert resposta["Location"] == reverse("clientes:conexao", args=[msps.cliente_a.pk])


def test_cliente_novo_vai_para_a_conexao(msps, entrar_como):
    resposta = entrar_como(msps.admin_a).post(reverse("clientes:novo"), {"nome": "Oficina"})
    assert resposta.status_code == 302 and resposta["Location"].endswith("/conexao/")


def test_leitura_nao_ve_ajustes(msps, entrar_como):
    com_chave(msps.org_a, msps.cliente_a)
    client = entrar_como(msps.leitor_a)
    html = client.get(reverse("clientes:conexao", args=[msps.cliente_a.pk])).content.decode()
    assert "Ajustes" not in menu(html)
    assert client.get(reverse("clientes:ajustes", args=[msps.cliente_a.pk])).status_code == 403


def test_ajustes_salva_o_nome_e_volta_para_ajustes(msps, entrar_como):
    url = reverse("clientes:ajustes", args=[msps.cliente_a.pk])
    resposta = entrar_como(msps.operador_a).post(url, {"nome": "Padaria Nova"})
    assert resposta.status_code == 302 and resposta["Location"] == url
    with contexto(organizacao_id=msps.org_a.pk):
        msps.cliente_a.refresh_from_db()
    assert msps.cliente_a.nome == "Padaria Nova"


def test_novo_agendamento_volta_para_agendamentos(msps, entrar_como):
    com_chave(msps.org_a, msps.cliente_a)
    resposta = entrar_como(msps.admin_a).post(
        reverse("envios_cliente:novo", args=[msps.cliente_a.pk]),
        {"frequencia": "mensal", "dia_do_mes": 1, "dia_da_semana": 0, "hora": 8, "destinatarios": ""})
    assert resposta.status_code == 302
    assert resposta["Location"] == reverse("clientes:agendamentos", args=[msps.cliente_a.pk])
