"""Para todo template: em que parte do menu se está e o que o painel lateral mostra.

Fora de um cliente, o painel mostra a lista de clientes; dentro de um cliente, o menu dele
(Dashboard, Conexão, Agendamentos, Ajustes). Lista e cliente só são calculados se o template
usar (objetos preguiçosos): os pedaços que a página atualiza sozinha (HTMX) não pagam essas
consultas.
"""
from django.utils.functional import SimpleLazyObject

from organizacoes import papeis

from .situacao import FILTROS

SECOES = {
    "clientes": "clientes", "conexoes": "clientes", "coletas": "clientes",
    "relatorios_cliente": "clientes", "envios_cliente": "clientes",
    "usuarios": "usuarios", "relatorios": "marca", "envios": "email", "mfa": "conta",
}

# Item do menu do cliente marcado em cada tela (por namespace; algumas telas de "clientes" à parte).
ABAS_POR_NAMESPACE = {
    "relatorios_cliente": "dashboard", "conexoes": "conexao", "coletas": "conexao",
    "envios_cliente": "agendamentos",
}
ABAS_DE_CLIENTES = {
    "detalhe": "dashboard", "conexao": "conexao", "agendamentos": "agendamentos",
    "ajustes": "ajustes", "apagar": "ajustes",
}


def _lista_do_painel():
    from .models import Cliente
    from .situacao import situacao_dos_clientes

    return situacao_dos_clientes(Cliente.objects.all(), completo=False)


def _situacao_do_cliente(pk):
    from .models import Cliente
    from .situacao import situacao_dos_clientes

    # Pelo gerenciador da organização: cliente de outra organização não aparece (a tela dá 404).
    cliente = Cliente.objects.filter(pk=pk).first()
    return situacao_dos_clientes([cliente], completo=False)[0] if cliente else None


def aba_do_cliente(combinacao):
    """O item do menu do cliente da tela atual, ou "" se a tela não é de um cliente."""
    if combinacao is None or "pk" not in combinacao.kwargs:
        return ""
    if combinacao.namespace == "clientes":
        return ABAS_DE_CLIENTES.get(combinacao.url_name, "")
    return ABAS_POR_NAMESPACE.get(combinacao.namespace, "")


def menu_e_painel(request):
    vinculo = getattr(request, "vinculo", None)
    if vinculo is None:
        return {}
    combinacao = getattr(request, "resolver_match", None)
    secao = SECOES.get(combinacao.namespace if combinacao else "", "")
    mostrar = secao == "clientes" and papeis.pode_ver_clientes(vinculo.papel)
    aba = aba_do_cliente(combinacao) if mostrar else ""
    contexto = {
        "secao_menu": secao,
        "mostrar_painel": mostrar,
        "aba_cliente": aba,
        "filtros_painel": FILTROS,
    }
    if aba:
        pk = combinacao.kwargs["pk"]
        contexto["cliente_painel"] = SimpleLazyObject(lambda: _situacao_do_cliente(pk))
        contexto["painel_clientes"] = []
    else:
        contexto["painel_clientes"] = SimpleLazyObject(_lista_do_painel) if mostrar else []
    return contexto
