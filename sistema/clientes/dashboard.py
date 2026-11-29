"""Dashboard do cliente: período e console escolhidos no endereço (?periodo=7d&console=N)."""
from urllib.parse import urlencode

from django.shortcuts import redirect
from django.urls import reverse

from relatorios.periodos import periodo_do_painel


def consoles_do_painel(cliente):
    """Os consoles acompanhados do cliente, na ordem em que a lista mostra."""
    from conexoes.models import Console

    return list(Console.objects.filter(cliente=cliente, acompanhar=True).order_by("nome", "pk"))


def escolher_console(consoles, pedido):
    """O console pedido, se for um dos acompanhados deste cliente; senão, o primeiro (ou None)."""
    if str(pedido or "").isdecimal():
        for console in consoles:
            if console.pk == int(pedido):
                return console
    return consoles[0] if consoles else None


def endereco(cliente_pk, periodo=None, console=None):
    """Endereço do Dashboard com o período e o console. Só entram valores conferidos."""
    parametros = {}
    if periodo:
        parametros["periodo"] = periodo_do_painel(periodo).valor
    if str(console or "").isdecimal():
        parametros["console"] = int(console)
    url = reverse("clientes:detalhe", args=[cliente_pk])
    return f"{url}?{urlencode(parametros)}" if parametros else url


def voltar_ao_dashboard(cliente_pk, dados):
    """Redireciona para o Dashboard mantendo o período e o console que vieram no formulário."""
    return redirect(endereco(cliente_pk, dados.get("periodo"), dados.get("console")))
