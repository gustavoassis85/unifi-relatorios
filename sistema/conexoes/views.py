from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods

from auditoria.models import Acao
from auditoria.registro import registrar
from clientes.models import Cliente
from organizacoes import papeis
from organizacoes.permissoes import exige

from .forms import ChaveForm
from .models import ChaveUniFi


def chave_do_cliente(cliente):
    # Sempre pelo gerenciador filtrado pela organização (nunca pelo acesso reverso).
    return ChaveUniFi.objects.filter(cliente=cliente).first()


@exige(papeis.pode_gerenciar_chaves)
@sensitive_post_parameters("chave")
@require_http_methods(["GET", "POST"])
def salvar(request, pk):
    cliente = get_object_or_404(Cliente.objects, pk=pk)
    chave = chave_do_cliente(cliente)
    form = ChaveForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        nova = chave is None
        if nova:
            chave = ChaveUniFi(cliente=cliente)
        chave.definir(form.cleaned_data["chave"])
        chave.save()
        registrar(
            request,
            Acao.CHAVE_CADASTRADA if nova else Acao.CHAVE_TROCADA,
            cliente_id=cliente.pk,
            cliente=cliente.nome,
            final=chave.final,
        )
        # Já testa: a tela mostra os consoles da conta para escolher qual acompanhar.
        from .servicos import pedir_teste

        erro = pedir_teste(chave, request.user)
        salva = "Chave salva." if nova else "Chave trocada."
        if erro:
            messages.warning(request, f"{salva} {erro}")
        else:
            messages.success(request, f"{salva} Buscando os consoles da conta na UniFi.")
        return redirect("clientes:conexao", pk=cliente.pk)
    titulo = f"Trocar a chave da UniFi de {cliente.nome}" if chave else f"Cadastrar a chave da UniFi de {cliente.nome}"
    return render(
        request, "conexoes/chave_form.html", {"form": form, "cliente": cliente, "chave": chave, "titulo": titulo}
    )


@exige(papeis.pode_gerenciar_chaves)
@require_http_methods(["GET", "POST"])
def apagar(request, pk):
    cliente = get_object_or_404(Cliente.objects, pk=pk)
    chave = chave_do_cliente(cliente)
    if chave is None:
        return redirect("clientes:conexao", pk=cliente.pk)
    if request.method == "POST":
        final = chave.final
        chave.delete()
        registrar(request, Acao.CHAVE_APAGADA, cliente_id=cliente.pk, cliente=cliente.nome, final=final)
        messages.success(request, f"Chave de {cliente.nome} apagada.")
        return redirect("clientes:conexao", pk=cliente.pk)
    return render(request, "conexoes/chave_apagar.html", {"cliente": cliente, "chave": chave})


@exige(papeis.pode_testar_conexao)
@require_http_methods(["POST"])
def testar(request, pk):
    from .servicos import pedir_teste

    cliente = get_object_or_404(Cliente.objects, pk=pk)
    chave = chave_do_cliente(cliente)
    if chave is None:
        messages.error(request, "Cadastre a chave da UniFi antes de testar.")
        return redirect("clientes:conexao", pk=cliente.pk)
    erro = pedir_teste(chave, request.user)
    if erro:
        messages.error(request, erro)
    return redirect("clientes:conexao", pk=cliente.pk)


@exige(papeis.pode_ver_clientes)
@require_http_methods(["GET"])
def situacao_teste(request, pk):
    """Pedaço "Último teste" (a página consulta enquanto o teste roda). Ao terminar, recarrega a
    página inteira, porque a lista de consoles também mudou."""
    from django.http import HttpResponse

    cliente = get_object_or_404(Cliente.objects, pk=pk)
    chave = chave_do_cliente(cliente)
    if chave is None or not chave.teste_pendente:
        resposta = HttpResponse(status=204)
        resposta["HX-Refresh"] = "true"
        return resposta
    return render(request, "conexoes/_teste.html", {"cliente": cliente, "chave": chave})


def _acompanhados_em_outros(cliente, consoles):
    """hostId -> nome do outro cliente (da mesma organização) que já acompanha o console."""
    from .models import Console

    return dict(
        Console.objects.filter(acompanhar=True, host_id__in=[c.host_id for c in consoles])
        .exclude(cliente=cliente).values_list("host_id", "cliente__nome")
    )


def preparar_consoles(cliente, consoles):
    """Marca em cada console o que a tela de escolha mostra:
    - bloqueio: por que não dá para marcar ("" quando dá);
    - marcado: se a caixa vem marcada (o que já é acompanhado; na primeira escolha, o único
      console conectado e livre da conta).
    Devolve True se ainda falta escolher (há consoles e nenhum acompanhado)."""
    em_outros = _acompanhados_em_outros(cliente, consoles)
    for console in consoles:
        console.bloqueio = ""
        if not console.acompanhar:
            if not console.na_conta:
                console.bloqueio = "Não aparece mais na conta"
            elif console.host_id in em_outros:
                console.bloqueio = f"Acompanhado em {em_outros[console.host_id]}"
        console.marcado = console.acompanhar
    escolha_pendente = bool(consoles) and not any(c.acompanhar for c in consoles)
    if escolha_pendente:
        livres_conectados = [c for c in consoles if c.conectado and not c.bloqueio]
        if len(livres_conectados) == 1:
            livres_conectados[0].marcado = True
    return escolha_pendente


@exige(papeis.pode_testar_conexao)
@require_http_methods(["POST"])
def escolher(request, pk):
    """Grava quais consoles da conta este cliente acompanha (as caixas marcadas na Conexão).
    Só consoles do próprio cliente contam: qualquer outro número enviado é ignorado."""
    from django.db import IntegrityError, transaction

    from .models import Console

    cliente = get_object_or_404(Cliente.objects, pk=pk)
    marcados = {int(v) for v in request.POST.getlist("acompanhar") if v.isdecimal()}
    consoles = list(Console.objects.filter(cliente=cliente))
    em_outros = _acompanhados_em_outros(cliente, consoles)
    ligados, desligados = [], []
    # Desliga antes de ligar (False vem antes de True na ordenação).
    for console in sorted(consoles, key=lambda c: c.pk in marcados):
        ligar = console.pk in marcados
        nome = str(console)
        if ligar == console.acompanhar:
            continue
        if ligar and not console.na_conta:
            messages.error(request, f"{nome} não aparece mais na conta da UniFi deste cliente; não dá para acompanhar.")
            continue
        if ligar and console.host_id in em_outros:
            messages.error(request, f"{nome} já é acompanhado no cliente {em_outros[console.host_id]}. "
                                    "Deixe de acompanhar lá primeiro.")
            continue
        console.acompanhar = ligar
        try:
            with transaction.atomic():
                console.save(update_fields=["acompanhar"])
        except IntegrityError:  # outro usuário ligou o mesmo console ao mesmo tempo
            messages.error(request, f"{nome} já é acompanhado em outro cliente.")
            continue
        registrar(
            request,
            Acao.CONSOLE_ACOMPANHADO if ligar else Acao.CONSOLE_NAO_ACOMPANHADO,
            cliente_id=cliente.pk,
            cliente=cliente.nome,
            host_id=console.host_id,
            console=nome,
        )
        (ligados if ligar else desligados).append(nome)

    if ligados:
        messages.success(request, f"Passou a acompanhar: {', '.join(ligados)}. A primeira coleta roda no minuto 30.")
    if desligados:
        messages.success(request, f"Deixou de acompanhar: {', '.join(desligados)}.")
    return redirect("clientes:conexao", pk=cliente.pk)
