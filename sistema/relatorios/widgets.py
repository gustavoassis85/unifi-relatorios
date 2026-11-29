"""Painéis do Dashboard: transforma os dados (relatorios.painel) no que a tela mostra.

Cada gráfico vira uma especificação em JSON (desenhada no navegador por static/js/graficos.js,
na largura do painel) e uma tabela com os mesmos números (acessível sem o gráfico e sem JS).
Todos os textos saem daqui já formatados; o navegador só desenha.
"""
from .achados import LIMITES
from .modelo.gerar import SEVERIDADE

SEM_VALOR = "—"


def numero(valor, casas=1):
    if valor is None:
        return SEM_VALOR
    texto = f"{valor:,.{casas}f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return texto


def unidade_de_bytes(maior):
    """(divisor, unidade) para mostrar bytes: GB a partir de 1 GB, senão MB."""
    return (1e9, "GB") if (maior or 0) >= 1e9 else (1e6, "MB")


def bytes_legiveis(valor):
    if valor is None:
        return SEM_VALOR
    divisor, unidade = unidade_de_bytes(valor)
    return f"{numero(valor / divisor, 1)} {unidade}"


def rotulo(balde, por_hora):
    return f"{balde:%d/%m %Hh}" if por_hora else f"{balde:%d/%m}"


def marcas(baldes, por_hora):
    """Rótulos candidatos do eixo X (o navegador mostra só os que cabem)."""
    if not por_hora:
        return [[i, f"{b:%d/%m}"] for i, b in enumerate(baldes)]
    if len(baldes) <= 48:
        return [[i, f"{b:%d/%m}" if b.hour == 0 else f"{b.hour}h"] for i, b in enumerate(baldes)]
    return [[i, f"{b:%d/%m}"] for i, b in enumerate(baldes) if b.hour == 0]


def _grafico(tipo, serie_baldes, por_hora, series, unidade="", casas=1, **extra):
    return {
        "tipo": tipo, "unidade": unidade, "casas": casas,
        "rotulos": [rotulo(b, por_hora) for b in serie_baldes],
        "marcas": marcas(serie_baldes, por_hora),
        "series": series, **extra,
    }


def _tabela(serie_baldes, por_hora, series, unidade, casas):
    """Cabeçalho e linhas da tabela do gráfico (só baldes com algum dado)."""
    sufixo = f" {unidade}" if unidade else ""
    linhas = []
    for i, balde in enumerate(serie_baldes):
        valores = [s["valores"][i] for s in series]
        if all(v is None for v in valores):
            continue
        linhas.append([rotulo(balde, por_hora)] + [
            SEM_VALOR if v is None else numero(v, casas) + sufixo for v in valores])
    return {"colunas": ["Período"] + [s["nome"] for s in series], "linhas": linhas}


def _widget(identificador, titulo, grafico, tabela, meta="", legenda=(), vazio=False):
    return {"id": identificador, "json_id": f"dados-{identificador}", "titulo": titulo, "meta": meta, "grafico": grafico, "tabela": tabela,
            "legenda": legenda, "vazio": vazio}


# Cada painel --------------------------------------------------------------------------------

ESTADOS = {"ok": "Estável", "atencao": "Instável", "critico": "Crítico", "parcial": "Poucos dados",
           "vazio": "Sem dado"}


def _saude(dados):
    serie = dados["link"]
    estados = dados["saude"]
    grafico = _grafico("faixa", serie.baldes, serie.por_hora, [], estados=estados,
                       nomes_estados=ESTADOS)
    linhas = [[rotulo(b, serie.por_hora), ESTADOS[e]] for b, e in zip(serie.baldes, estados) if e != "vazio"]
    meta = ", ".join(p for p in [dados["provedor"], _plano(dados["plano"])] if p)
    return _widget("saude", "Saúde do link " + ("por hora" if serie.por_hora else "por dia"), grafico,
                   {"colunas": ["Período", "Situação"], "linhas": linhas}, meta=meta,
                   legenda=[("ok", "Estável"), ("atencao", "Instável"), ("critico", "Crítico"), ("vazio", "Sem dado")],
                   vazio=not serie.tem_dado())


def _plano(plano):
    return f"{plano[0] // 1000}/{plano[1] // 1000} Mbps" if plano else ""


def _latencia(dados):
    serie = dados["link"]
    series = [{"nome": "Média", "slot": 1, "valores": serie.valores["latencia"]},
              {"nome": "Máxima", "slot": 2, "valores": serie.valores["latencia_max"]}]
    return _widget("latencia", "Latência", _grafico("linhas", serie.baldes, serie.por_hora, series, "ms", 1),
                   _tabela(serie.baldes, serie.por_hora, series, "ms", 1),
                   meta="média e máxima " + ("de cada hora" if serie.por_hora else "de cada dia"),
                   legenda=[("s1 linha", "Média"), ("s2 linha", "Máxima")], vazio=not serie.tem_dado())


def _perda(dados):
    serie = dados["link"]
    series = [{"nome": "Perda", "slot": 1, "valores": serie.valores["perda"]}]
    limite = LIMITES["perda_dia_instavel"]
    return _widget("perda", "Perda de pacote",
                   _grafico("colunas", serie.baldes, serie.por_hora, series, "%", 1,
                            limite={"valor": limite, "texto": f"limite {numero(limite)}%"}),
                   _tabela(serie.baldes, serie.por_hora, series, "%", 1),
                   meta="média " + ("de cada hora" if serie.por_hora else "de cada dia"), vazio=not serie.tem_dado())


def _consumo(dados):
    serie = dados["consumo"]
    totais = [(d or 0) + (u or 0) for d, u in zip(serie.valores["download"], serie.valores["upload"])]
    divisor, unidade = unidade_de_bytes(max(totais, default=0))

    def em(valores):
        return [None if v is None else v / divisor for v in valores]

    series = [{"nome": "Download", "slot": 1, "valores": em(serie.valores["download"])},
              {"nome": "Upload", "slot": 2, "valores": em(serie.valores["upload"])}]
    return _widget("consumo", "Consumo da internet",
                   _grafico("colunas", serie.baldes, serie.por_hora, series, unidade, 1, empilhado=True),
                   _tabela(serie.baldes, serie.por_hora, series, unidade, 1),
                   meta="por hora" if serie.por_hora else "por dia",
                   legenda=[("s1", "Download"), ("s2", "Upload")], vazio=not serie.tem_dado())


def _clientes(dados):
    serie = dados["clientes"]
    series = [{"nome": "Cabo", "slot": 1, "valores": serie.valores["cabo"]},
              {"nome": "Wi-Fi", "slot": 2, "valores": serie.valores["wifi"]}]
    return _widget("clientes", "Clientes conectados",
                   _grafico("colunas", serie.baldes, serie.por_hora, series, "", 0, empilhado=True),
                   _tabela(serie.baldes, serie.por_hora, series, "", 0),
                   meta="média " + ("de cada hora" if serie.por_hora else "de cada dia"),
                   legenda=[("s1", "Cabo"), ("s2", "Wi-Fi")], vazio=not serie.tem_dado())


def _pico(dados):
    pico = dados["pico"] or {}
    consumo = pico.get("consumo")
    horas = list(range(24))
    rotulos = [f"{h}h" for h in horas]
    if consumo:
        series = [{"nome": "Download médio", "slot": 1, "valores": consumo}]
        unidade, casas, meta = "MB", 0, "download médio em cada hora do dia"
    else:
        series = [{"nome": "Clientes", "slot": 1, "valores": pico.get("clientes") or [None] * 24}]
        unidade, casas, meta = "", 0, "clientes conectados, em média, em cada hora do dia"
    grafico = {"tipo": "colunas", "unidade": unidade, "casas": casas, "rotulos": rotulos,
               "marcas": [[h, r] for h, r in zip(horas, rotulos)], "series": series}
    sufixo = f" {unidade}" if unidade else ""
    linhas = [[r, numero(v, casas) + sufixo] for r, v in zip(rotulos, series[0]["valores"]) if v is not None]
    return _widget("pico", "Horário de pico", grafico, {"colunas": ["Hora", series[0]["nome"]], "linhas": linhas},
                   meta=meta, vazio=not any(v is not None for v in series[0]["valores"]))


def _aplicativos(dados):
    apps = (dados["aplicativos"] or {}).get("apps", [])[:8]
    totais = [a["download"] + a["upload"] for a in apps]
    divisor, unidade = unidade_de_bytes(max(totais, default=0))
    grafico = {"tipo": "barras_h", "unidade": unidade, "casas": 1,
               "rotulos": [a["nome"] for a in apps],
               "series": [{"nome": "Consumo", "slot": 1, "valores": [t / divisor for t in totais]}]}
    linhas = [[a["nome"], a["categoria"], bytes_legiveis(t), f"{numero(a['pct'])}%"] for a, t in zip(apps, totais)]
    return _widget("aplicativos", "Aplicativos mais usados", grafico,
                   {"colunas": ["Aplicativo", "Categoria", "Consumo", "Do total"], "linhas": linhas},
                   meta="total da rede, download e upload", vazio=not apps)


# Tudo junto ----------------------------------------------------------------------------------

def montar(dados):
    """Os números do topo, os painéis com gráfico, os equipamentos e os pontos de atenção."""
    n = dados["numeros"]
    online, total = n["equipamentos"]
    horas = n["horas_com_dado"]
    numeros = [
        ("Disponibilidade estimada", SEM_VALOR if n["disponibilidade"] is None else f"{numero(n['disponibilidade'])}%",
         f"{horas[0]} de {horas[1]} horas com dados" if horas else "sem métrica do link"),
        ("Perda de pacote média", SEM_VALOR if n["perda_media"] is None else f"{numero(n['perda_media'])}%", ""),
        ("Latência média", SEM_VALOR if n["latencia_media"] is None else f"{numero(n['latencia_media'])} ms", ""),
        ("Equipamentos online", f"{online} de {total}" if total else SEM_VALOR, ""),
        ("Clientes agora", numero(n["clientes_agora"], 0),
         f"pico de {numero(n['clientes_pico'], 0)} no período" if n["clientes_pico"] is not None else ""),
        ("Consumo da internet", bytes_legiveis(n["download"]),
         f"{bytes_legiveis(n['upload'])} de upload" if n["upload"] is not None else ""),
    ]
    achados = [{"severidade": SEVERIDADE.get(a.severidade, (a.severidade, "neutro")), "area": a.area,
                "titulo": a.titulo, "evidencia": a.evidencia} for a in dados["achados"]]
    return {
        "numeros": numeros,
        "saude": _saude(dados),
        "graficos": [_latencia(dados), _perda(dados), _consumo(dados), _clientes(dados), _pico(dados),
                     _aplicativos(dados)],
        "equipamentos": dados["equipamentos"],
        "achados": achados,
    }

