"""Escolher quais consoles da conta o cliente acompanha (caixas de marcar na tela de Conexão)."""
import pytest
from django.urls import reverse

from auditoria.models import Acao, EventoOrganizacao
from clientes.models import Cliente
from conexoes.models import Console
from organizacoes.isolamento import contexto

pytestmark = pytest.mark.django_db


def criar_console(org, cliente, host_id, nome, acompanhar=False, na_conta=True, conectado=None):
    with contexto(organizacao_id=org.pk):
        return Console.objects.create(
            cliente=cliente, host_id=host_id, nome=nome,
            conectado=na_conta if conectado is None else conectado,
            acompanhar=acompanhar, na_conta=na_conta,
        )


def recarregar(org, console):
    with contexto(organizacao_id=org.pk):
        return Console.objects.get(pk=console.pk)


def escolher(client, cliente, *consoles, follow=True):
    """Envia a escolha com estes consoles marcados (os outros do cliente ficam desmarcados)."""
    return client.post(
        reverse("conexoes:escolher", args=[cliente.pk]),
        {"acompanhar": [str(c.pk) for c in consoles]},
        follow=follow,
    )


def pagina(client, cliente):
    return client.get(reverse("clientes:conexao", args=[cliente.pk])).content.decode()


def eventos(org):
    with contexto(organizacao_id=org.pk):
        return list(
            EventoOrganizacao.objects.filter(
                acao__in=[Acao.CONSOLE_ACOMPANHADO, Acao.CONSOLE_NAO_ACOMPANHADO]
            ).order_by("criado_em")
        )


def caixa(html, console):
    """O <input> de caixa de marcar do console, ou "" se a tela não mostra caixa para ele."""
    marca = f'id="console-{console.pk}"'
    if marca not in html:
        return ""
    inicio = html.rindex("<input", 0, html.index(marca))
    return html[inicio:html.index(">", inicio) + 1]


@pytest.fixture
def cenario(msps):
    msps.udr = criar_console(msps.org_a, msps.cliente_a, "udr:1", "UDR Lab", acompanhar=True)
    msps.antigo = criar_console(msps.org_a, msps.cliente_a, "antigo:2", "Console antigo")
    msps.sumido = criar_console(msps.org_a, msps.cliente_a, "sumido:3", "Console sumido", na_conta=False)
    msps.do_b = criar_console(msps.org_b, msps.cliente_b, "escola:9", "Console da Escola", acompanhar=True)
    return msps


@pytest.mark.parametrize("quem", ["admin_a", "operador_a"])
def test_troca_a_escolha_numa_vez_so(cenario, entrar_como, quem):
    client = entrar_como(getattr(cenario, quem))
    html = escolher(client, cenario.cliente_a, cenario.antigo).content.decode()
    assert "Passou a acompanhar: Console antigo." in html
    assert "Deixou de acompanhar: UDR Lab." in html
    assert recarregar(cenario.org_a, cenario.antigo).acompanhar is True
    assert recarregar(cenario.org_a, cenario.udr).acompanhar is False

    desligou, ligou = eventos(cenario.org_a)   # desliga antes de ligar
    assert desligou.acao == Acao.CONSOLE_NAO_ACOMPANHADO
    assert ligou.acao == Acao.CONSOLE_ACOMPANHADO
    assert ligou.detalhes == {
        "cliente_id": cenario.cliente_a.pk, "cliente": "Padaria do A",
        "host_id": "antigo:2", "console": "Console antigo",
    }


def test_pode_marcar_mais_de_um(cenario, entrar_como):
    escolher(entrar_como(cenario.admin_a), cenario.cliente_a, cenario.udr, cenario.antigo)
    assert recarregar(cenario.org_a, cenario.udr).acompanhar is True
    assert recarregar(cenario.org_a, cenario.antigo).acompanhar is True


def test_desmarcar_tudo_para_de_acompanhar(cenario, entrar_como):
    escolher(entrar_como(cenario.admin_a), cenario.cliente_a)
    assert recarregar(cenario.org_a, cenario.udr).acompanhar is False


def test_mandar_o_que_ja_esta_nao_registra_nada(cenario, entrar_como):
    escolher(entrar_como(cenario.admin_a), cenario.cliente_a, cenario.udr)
    assert eventos(cenario.org_a) == []


def test_volta_para_a_conexao(cenario, entrar_como):
    resposta = escolher(entrar_como(cenario.admin_a), cenario.cliente_a, cenario.udr, follow=False)
    assert resposta.status_code == 302
    assert resposta["Location"] == reverse("clientes:conexao", args=[cenario.cliente_a.pk])


def test_console_que_sumiu_da_conta_nao_pode_ser_ligado(cenario, entrar_como):
    client = entrar_como(cenario.admin_a)
    html = escolher(client, cenario.cliente_a, cenario.udr, cenario.sumido).content.decode()
    assert "não aparece mais na conta" in html
    assert recarregar(cenario.org_a, cenario.sumido).acompanhar is False
    assert caixa(pagina(client, cenario.cliente_a), cenario.sumido) == ""


def test_console_que_sumiu_pode_ser_desligado(cenario, entrar_como):
    with contexto(organizacao_id=cenario.org_a.pk):
        Console.objects.filter(pk=cenario.udr.pk).update(na_conta=False)
    client = entrar_como(cenario.admin_a)
    assert "checked" in caixa(pagina(client, cenario.cliente_a), cenario.udr)
    escolher(client, cenario.cliente_a)
    assert recarregar(cenario.org_a, cenario.udr).acompanhar is False


def test_console_acompanhado_em_outro_cliente_aparece_sem_caixa_e_avisa_qual(cenario, entrar_como):
    with contexto(organizacao_id=cenario.org_a.pk):
        filial = Cliente.objects.create(nome="Filial do A")
    repetido = criar_console(cenario.org_a, filial, "udr:1", "UDR Lab")
    client = entrar_como(cenario.admin_a)
    html = pagina(client, filial)
    assert caixa(html, repetido) == "" and "Acompanhado em Padaria do A" in html

    # Mesmo forçando o envio, não liga.
    html = escolher(client, filial, repetido).content.decode()
    assert "UDR Lab já é acompanhado no cliente Padaria do A." in html
    assert recarregar(cenario.org_a, repetido).acompanhar is False

    # Depois de desligar no primeiro cliente, dá para ligar no segundo.
    escolher(client, cenario.cliente_a)
    escolher(client, filial, repetido)
    assert recarregar(cenario.org_a, repetido).acompanhar is True


def test_leitura_nao_muda_nem_ve_as_caixas(cenario, entrar_como):
    client = entrar_como(cenario.leitor_a)
    assert escolher(client, cenario.cliente_a, cenario.antigo, follow=False).status_code == 403
    assert recarregar(cenario.org_a, cenario.antigo).acompanhar is False
    html = pagina(client, cenario.cliente_a)
    assert 'type="checkbox"' not in html and "Acompanhar os marcados" not in html


def test_so_por_post(cenario, entrar_como):
    url = reverse("conexoes:escolher", args=[cenario.cliente_a.pk])
    assert entrar_como(cenario.admin_a).get(url).status_code == 405


# Primeira escolha ----------------------------------------------------------------

def test_primeira_escolha_pede_para_marcar_e_sugere_o_unico_conectado(msps, entrar_como):
    udr = criar_console(msps.org_a, msps.cliente_a, "udr:1", "UDR Lab")
    antigo = criar_console(msps.org_a, msps.cliente_a, "antigo:2", "Console antigo", conectado=False)
    html = pagina(entrar_como(msps.admin_a), msps.cliente_a)
    assert "Nada é coletado até lá" in html
    assert "checked" in caixa(html, udr)
    assert "checked" not in caixa(html, antigo)


def test_primeira_escolha_com_dois_conectados_nao_sugere_nenhum(msps, entrar_como):
    um = criar_console(msps.org_a, msps.cliente_a, "um:1", "Matriz")
    dois = criar_console(msps.org_a, msps.cliente_a, "dois:2", "Filial")
    html = pagina(entrar_como(msps.admin_a), msps.cliente_a)
    assert "checked" not in caixa(html, um) and "checked" not in caixa(html, dois)


def test_com_console_acompanhado_nao_pede_escolha(cenario, entrar_como):
    assert "Nada é coletado até lá" not in pagina(entrar_como(cenario.admin_a), cenario.cliente_a)


# Isolamento ------------------------------------------------------------------------

def test_numero_de_console_de_outra_organizacao_e_ignorado(cenario, entrar_como):
    client = entrar_como(cenario.admin_a)
    escolher(client, cenario.cliente_a, cenario.udr, cenario.do_b)
    assert recarregar(cenario.org_b, cenario.do_b).acompanhar is True
    assert eventos(cenario.org_b) == []


def test_admin_de_a_nao_escolhe_pelo_cliente_de_b(cenario, entrar_como):
    resposta = escolher(entrar_como(cenario.admin_a), cenario.cliente_b, follow=False)
    assert resposta.status_code == 404
    assert recarregar(cenario.org_b, cenario.do_b).acompanhar is True


def test_console_de_outro_cliente_da_mesma_organizacao_e_ignorado(cenario, entrar_como):
    with contexto(organizacao_id=cenario.org_a.pk):
        filial = Cliente.objects.create(nome="Filial do A")
    filial_console = criar_console(cenario.org_a, filial, "filial:5", "Console da filial")
    # Pela URL da filial, mandando o console da Padaria: nada muda na Padaria.
    escolher(entrar_como(cenario.admin_a), filial, cenario.udr)
    assert recarregar(cenario.org_a, cenario.udr).acompanhar is True
    assert recarregar(cenario.org_a, filial_console).acompanhar is False


def test_aviso_de_outro_cliente_nunca_cita_cliente_de_outra_organizacao(cenario, entrar_como):
    # O MSP B acompanha um console com o mesmo hostId; para o A, isso não existe.
    criar_console(cenario.org_b, cenario.cliente_b, "antigo:2", "Console antigo", acompanhar=True)
    client = entrar_como(cenario.admin_a)
    assert "Escola do B" not in pagina(client, cenario.cliente_a)
    html = escolher(client, cenario.cliente_a, cenario.udr, cenario.antigo).content.decode()
    assert "Escola do B" not in html
    assert recarregar(cenario.org_a, cenario.antigo).acompanhar is True


def test_valor_estranho_nas_caixas_e_ignorado_sem_erro(cenario, entrar_como):
    url = reverse("conexoes:escolher", args=[cenario.cliente_a.pk])
    resposta = entrar_como(cenario.admin_a).post(url, {"acompanhar": ["²", "abc", "99999999999999999999", ""]})
    assert resposta.status_code == 302
    assert recarregar(cenario.org_a, cenario.udr).acompanhar is False
