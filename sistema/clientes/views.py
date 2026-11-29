import logging

from django.contrib import messages
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods

from auditoria.models import Acao
from auditoria.registro import registrar
from organizacoes import papeis
from organizacoes.permissoes import exige

from .forms import ClienteForm
from .models import Cliente

logger = logging.getLogger(__name__)


def _cliente_da_organizacao(pk):
    # Cliente.objects só enxerga a organização atual: de outra organização dá 404.
    return get_object_or_404(Cliente.objects, pk=pk)


@exige(papeis.pode_ver_clientes)
def lista(request):
    from .situacao import FILTROS, filtrar, situacao_dos_clientes

    visao = "lista" if request.GET.get("visao") == "lista" else "quadros"
    filtro = request.GET.get("situacao") if request.GET.get("situacao") in dict(FILTROS) else "todos"
    busca = request.GET.get("busca", "")
    todas = situacao_dos_clientes(Cliente.objects.all())
    return render(request, "clientes/lista.html", {
        "situacoes": filtrar(todas, filtro, busca), "total": len(todas), "visao": visao,
        "filtro": filtro, "busca": busca,
    })


@exige(papeis.pode_ver_clientes)
@require_http_methods(["GET"])
def painel(request):
    """Lista do painel lateral, filtrada (a busca e o filtro do painel pedem este pedaço)."""
    from .situacao import FILTROS, filtrar, situacao_dos_clientes

    filtro = request.GET.get("situacao") if request.GET.get("situacao") in dict(FILTROS) else "todos"
    busca = request.GET.get("busca", "")
    atual = request.GET.get("atual", "")
    situacoes = filtrar(situacao_dos_clientes(Cliente.objects.all(), completo=False), filtro, busca)
    return render(request, "clientes/_lista_painel.html", {
        "situacoes": situacoes, "filtrado": filtro != "todos" or bool(busca.strip()),
        "cliente": {"pk": int(atual)} if atual.isdecimal() else None,
    })


def _paineis(cliente, console, periodo):
    """Painéis do Dashboard. Um dado inesperado não derruba a página: o erro vai para o log e a tela avisa."""
    if console is None:
        return None
    from relatorios.painel import dados_do_painel
    from relatorios.widgets import montar

    try:
        with transaction.atomic():
            return montar(dados_do_painel(cliente, console, periodo))
    except Exception:  # noqa: BLE001
        logger.exception("Painéis do cliente %s não montaram", cliente.pk)
        return {"erro": True}


def _situacao(cliente):
    from .situacao import situacao_dos_clientes

    return situacao_dos_clientes([cliente], completo=False)[0]


@exige(papeis.pode_ver_clientes)
@require_http_methods(["GET"])
def detalhe(request, pk):
    """Dashboard do cliente. Sem chave da UniFi e sem relatório não há o que mostrar: vai para a Conexão."""
    from conexoes.views import chave_do_cliente
    from relatorios.models import Relatorio
    from relatorios.views_cliente import contexto_relatorios

    cliente = _cliente_da_organizacao(pk)
    if chave_do_cliente(cliente) is None and not Relatorio.objects.filter(cliente=cliente).exists():
        return redirect("clientes:conexao", pk=cliente.pk)
    from coletas.models import ExecucaoColeta
    from coletas.painel import coleta_pendente
    from relatorios.periodos import RAPIDOS, meses_do_painel, periodo_do_painel

    from .dashboard import consoles_do_painel, escolher_console

    consoles = consoles_do_painel(cliente)
    periodo = periodo_do_painel(request.GET.get("periodo"))
    console = escolher_console(consoles, request.GET.get("console"))
    return render(request, "clientes/dashboard.html", {
        "cliente": cliente,
        "periodo": periodo,
        "paineis": _paineis(cliente, console, periodo),
        "rapidos": RAPIDOS,
        "meses": meses_do_painel(),
        "consoles": consoles,
        "console": console,
        "ultima_execucao": ExecucaoColeta.objects.filter(cliente=cliente).first(),
        "coleta_pendente": coleta_pendente(cliente),
        **contexto_relatorios(cliente),
    })


@exige(papeis.pode_ver_clientes)
@require_http_methods(["GET"])
def conexao(request, pk):
    """Chave da UniFi, consoles da conta e coletas, numa tela só."""
    from coletas.painel import situacao_das_coletas
    from conexoes.models import Console
    from conexoes.views import chave_do_cliente, preparar_consoles

    cliente = _cliente_da_organizacao(pk)
    consoles = list(Console.objects.filter(cliente=cliente))
    return render(request, "clientes/conexao.html", {
        "cliente": cliente,
        "situacao": _situacao(cliente),
        "chave": chave_do_cliente(cliente),
        "consoles": consoles,
        "escolha_pendente": preparar_consoles(cliente, consoles),
        **situacao_das_coletas(cliente, consoles),
    })


@exige(papeis.pode_ver_clientes)
@require_http_methods(["GET"])
def agendamentos(request, pk):
    from envios.views_cliente import contexto_agendamentos

    cliente = _cliente_da_organizacao(pk)
    return render(request, "clientes/agendamentos.html", {"cliente": cliente, **contexto_agendamentos(cliente)})


@exige(papeis.pode_editar_clientes)
@require_http_methods(["GET", "POST"])
def novo(request):
    form = ClienteForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        cliente = form.save()
        registrar(request, Acao.CLIENTE_CRIADO, cliente_id=cliente.pk, nome=cliente.nome)
        messages.success(request, f"Cliente {cliente.nome} cadastrado.")
        return redirect("clientes:conexao", pk=cliente.pk)
    return render(request, "clientes/form.html", {"form": form, "titulo": "Novo cliente"})


@exige(papeis.pode_editar_clientes)
@require_http_methods(["GET", "POST"])
def ajustes(request, pk):
    """Nome do cliente e o caminho para apagar."""
    cliente = _cliente_da_organizacao(pk)
    nome_antes = cliente.nome  # a validação do formulário já altera o objeto
    form = ClienteForm(request.POST or None, instance=cliente)
    if request.method == "POST" and form.is_valid():
        form.save()
        if cliente.nome != nome_antes:
            registrar(
                request,
                Acao.CLIENTE_ALTERADO,
                cliente_id=cliente.pk,
                nome_antes=nome_antes,
                nome_depois=cliente.nome,
            )
        messages.success(request, "Nome do cliente atualizado.")
        return redirect("clientes:ajustes", pk=cliente.pk)
    return render(request, "clientes/ajustes.html", {"form": form, "cliente": cliente})


@exige(papeis.pode_editar_clientes)
@require_http_methods(["GET", "POST"])
def apagar(request, pk):
    from conexoes.views import chave_do_cliente

    cliente = _cliente_da_organizacao(pk)
    chave = chave_do_cliente(cliente)
    if request.method == "POST":
        nome, cliente_id = cliente.nome, cliente.pk
        cliente.delete()  # a chave da UniFi do cliente vai junto
        registrar(
            request, Acao.CLIENTE_APAGADO, cliente_id=cliente_id, nome=nome, conexao_unifi=chave is not None
        )
        messages.success(request, f"Cliente {nome} apagado.")
        return redirect("clientes:lista")
    return render(request, "clientes/apagar.html", {"cliente": cliente, "chave": chave})
