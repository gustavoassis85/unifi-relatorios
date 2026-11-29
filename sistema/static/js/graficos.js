/* Gráficos do Dashboard (relatorios/widgets.py manda os dados em JSON; aqui só se desenha).
   Desenha em SVG na largura de cada painel e redesenha quando ela muda. Passar o mouse (ou usar
   as setas com o gráfico em foco) mostra os valores daquele ponto. Textos entram por textContent:
   nada do JSON vira HTML. Sem JavaScript, a tabela de cada painel mostra os mesmos números. */
(function () {
  "use strict";
  var NS = "http://www.w3.org/2000/svg";
  var ALTURA = 200, TOPO = 12, BASE = 24, LETRA = 6.6;

  function el(nome, atributos, pai) {
    var e = document.createElementNS(NS, nome);
    for (var k in atributos) e.setAttribute(k, atributos[k]);
    if (pai) pai.appendChild(e);
    return e;
  }

  function texto(pai, x, y, conteudo, classe, ancora) {
    var t = el("text", { x: x, y: y, "class": classe || "eixo", "text-anchor": ancora || "start" }, pai);
    t.textContent = conteudo;
    return t;
  }

  function formatar(valor, casas, unidade) {
    if (valor === null || valor === undefined) return "—";
    var t = valor.toLocaleString("pt-BR", { minimumFractionDigits: casas, maximumFractionDigits: casas });
    return unidade ? t + " " + unidade : t;
  }

  /* Teto "redondo" e passo do eixo Y (1, 2 ou 5 × 10^n), com 3 a 5 linhas. */
  function escala(maximo) {
    if (!(maximo > 0)) return { teto: 1, passo: 0.25 };
    var bruto = maximo / 4, potencia = Math.pow(10, Math.floor(Math.log10(bruto)));
    var passo = [1, 2, 5, 10].map(function (m) { return m * potencia; }).find(function (p) { return p >= bruto; });
    return { teto: Math.ceil(maximo / passo) * passo, passo: passo };
  }

  function casasDoPasso(passo) { return passo >= 1 ? 0 : Math.min(2, Math.ceil(-Math.log10(passo))); }

  /* Coluna com o topo arredondado (4px) e a base reta. */
  function coluna(x, y, largura, altura, arredondar) {
    var r = arredondar ? Math.min(4, largura / 2, altura) : 0;
    return "M" + x + "," + (y + altura) + "V" + (y + r) +
      (r ? "Q" + x + "," + y + " " + (x + r) + "," + y : "") +
      "H" + (x + largura - r) +
      (r ? "Q" + (x + largura) + "," + y + " " + (x + largura) + "," + (y + r) : "") +
      "V" + (y + altura) + "Z";
  }

  /* Rótulos do eixo X: só os que cabem sem encostar no anterior. */
  function eixoX(svg, spec, posicao, y) {
    var maior = spec.marcas.reduce(function (m, c) { return Math.max(m, c[1].length); }, 0);
    var distancia = maior * LETRA + 14, ultimo = -Infinity;
    spec.marcas.forEach(function (marca) {
      var x = posicao(marca[0]);
      if (x - ultimo < distancia) return;
      texto(svg, x, y, marca[1], "eixo", "middle");
      ultimo = x;
    });
  }

  /* Dica (tooltip): uma por gráfico, com o período e cada série. */
  function criarDica(caixa) {
    var dica = document.createElement("div");
    dica.className = "dica";
    dica.hidden = true;
    caixa.appendChild(dica);
    return dica;
  }

  function mostrarDica(caixa, dica, titulo, linhas, x) {
    dica.textContent = "";
    var cabeca = document.createElement("div");
    cabeca.className = "dica-titulo";
    cabeca.textContent = titulo;
    dica.appendChild(cabeca);
    linhas.forEach(function (l) {
      var linha = document.createElement("div");
      linha.className = "dica-linha";
      var chave = document.createElement("span");
      chave.className = "chave linha " + l.classe;
      var valor = document.createElement("strong");
      valor.textContent = l.valor;
      var nome = document.createElement("span");
      nome.textContent = l.nome;
      linha.appendChild(chave);
      linha.appendChild(valor);
      linha.appendChild(nome);
      dica.appendChild(linha);
    });
    dica.hidden = false;
    var largura = dica.offsetWidth, limite = caixa.clientWidth;
    var esquerda = x + 12 + largura > limite ? x - 12 - largura : x + 12;
    dica.style.left = Math.max(0, esquerda) + "px";
    dica.style.top = "4px";
  }

  /* Camada que recebe o mouse e as setas e chama mostrar(i). */
  function interacao(caixa, svg, area, n, posicao, mostrar, esconder) {
    var alvo = el("rect", { x: area.x, y: area.y, width: area.largura, height: area.altura,
      "class": "alvo", tabindex: "0" }, svg);
    var atual = -1;
    function indice(evento) {
      var caixaSvg = svg.getBoundingClientRect();
      var x = evento.clientX - caixaSvg.left;
      return Math.max(0, Math.min(n - 1, Math.floor((x - area.x) / (area.largura / n))));
    }
    alvo.addEventListener("pointermove", function (e) { atual = indice(e); mostrar(atual); });
    alvo.addEventListener("pointerleave", function () { esconder(); });
    alvo.addEventListener("blur", function () { esconder(); });
    alvo.addEventListener("keydown", function (e) {
      if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
      e.preventDefault();
      atual = atual < 0 ? 0 : Math.max(0, Math.min(n - 1, atual + (e.key === "ArrowRight" ? 1 : -1)));
      mostrar(atual);
    });
    return posicao;
  }

  /* Linhas e colunas (simples ou empilhadas), num eixo só. */
  function plano(caixa, spec, largura) {
    var n = spec.rotulos.length, series = spec.series;
    var empilhado = spec.tipo === "colunas" && spec.empilhado;
    var maximo = 0;
    for (var i = 0; i < n; i++) {
      var soma = 0;
      series.forEach(function (s) {
        var v = s.valores[i];
        if (v === null) return;
        if (empilhado) soma += v; else maximo = Math.max(maximo, v);
      });
      maximo = Math.max(maximo, soma);
    }
    if (spec.limite) maximo = Math.max(maximo, spec.limite.valor * 1.2);
    var esc = escala(maximo);
    // Contagens (casas = 0) só têm linhas em números inteiros.
    if (spec.casas === 0 && esc.passo < 1) esc = { teto: Math.max(1, Math.ceil(maximo)), passo: 1 };
    var casasEixo = casasDoPasso(esc.passo);
    var rotulosY = [];
    for (var v = 0; v <= esc.teto + esc.passo / 2; v += esc.passo) rotulosY.push(v);
    var esquerda = 8 + Math.max.apply(null, rotulosY.map(function (r) {
      return formatar(r, casasEixo).length; })) * LETRA;
    var direita = spec.tipo === "linhas" && series.length > 1 ? 64 : 8;
    var area = { x: esquerda, y: TOPO, largura: largura - esquerda - direita, altura: ALTURA - TOPO - BASE };
    var banda = area.largura / n;
    var svg = el("svg", { width: largura, height: ALTURA, viewBox: "0 0 " + largura + " " + ALTURA,
      "aria-hidden": "true" });

    function y(valor) { return area.y + area.altura - (valor / esc.teto) * area.altura; }
    function x(i) { return area.x + banda * (i + 0.5); }

    rotulosY.forEach(function (r) {
      el("line", { x1: area.x, x2: area.x + area.largura, y1: y(r), y2: y(r), "class": "grade" }, svg);
      texto(svg, area.x - 6, y(r) + 4, formatar(r, casasEixo), "eixo", "end");
    });
    eixoX(svg, spec, x, ALTURA - 6);

    var realce = el("rect", { x: 0, y: area.y, width: banda, height: area.altura, "class": "realce" }, svg);
    realce.style.display = "none";

    if (spec.tipo === "colunas") {
      var grossura = Math.max(1, Math.min(24, banda - 2));
      for (var c = 0; c < n; c++) {
        var base = 0, segmentos = [];
        series.forEach(function (s) {
          var val = s.valores[c];
          if (val === null || val <= 0) return;
          segmentos.push({ de: base, ate: empilhado ? base + val : val, slot: s.slot });
          if (empilhado) base += val;
        });
        segmentos.forEach(function (seg, k) {
          var topo = y(seg.ate), fundo = y(seg.de) - (k > 0 ? 2 : 0);   // 2px de folga entre segmentos
          var altura = Math.max(1, fundo - topo);
          el("path", { d: coluna(x(c) - grossura / 2, topo, grossura, altura, k === segmentos.length - 1),
            "class": "marca s" + seg.slot }, svg);
        });
      }
    } else {
      var rotulosFim = [];
      series.forEach(function (s) {
        var caminho = "", isolados = [], ultimo = null;
        s.valores.forEach(function (val, i) {
          if (val === null) return;
          var anterior = i > 0 ? s.valores[i - 1] : null, proximo = i < n - 1 ? s.valores[i + 1] : null;
          caminho += (anterior === null ? "M" : "L") + x(i) + "," + y(val);
          if (anterior === null && proximo === null) isolados.push(i);
          ultimo = i;
        });
        if (caminho) el("path", { d: caminho, "class": "traco s" + s.slot }, svg);
        isolados.forEach(function (i) {
          el("circle", { cx: x(i), cy: y(s.valores[i]), r: 4, "class": "ponto-serie s" + s.slot }, svg);
        });
        if (series.length > 1 && ultimo !== null) {
          rotulosFim.push({ x: x(ultimo) + 8, y: y(s.valores[ultimo]) + 4, nome: s.nome });
        }
      });
      // Nomes no fim das linhas: afasta os que ficariam um em cima do outro (14px no mínimo).
      rotulosFim.sort(function (a, b) { return a.y - b.y; });
      for (var r = 1; r < rotulosFim.length; r++) {
        if (rotulosFim[r].y - rotulosFim[r - 1].y < 14) rotulosFim[r].y = rotulosFim[r - 1].y + 14;
      }
      var excesso = rotulosFim.length ? rotulosFim[rotulosFim.length - 1].y - (ALTURA - BASE) : 0;
      rotulosFim.forEach(function (l) { texto(svg, l.x, l.y - Math.max(0, excesso), l.nome, "rotulo-serie"); });
    }

    if (spec.limite) {
      el("line", { x1: area.x, x2: area.x + area.largura, y1: y(spec.limite.valor), y2: y(spec.limite.valor),
        "class": "limite" }, svg);
      texto(svg, area.x + area.largura, y(spec.limite.valor) - 4, spec.limite.texto, "eixo rotulo-limite", "end");
    }

    var mira = el("line", { y1: area.y, y2: area.y + area.altura, "class": "mira" }, svg);
    mira.style.display = "none";
    caixa.appendChild(svg);
    var dica = criarDica(caixa);

    interacao(caixa, svg, area, n, x, function (i) {
      if (spec.tipo === "colunas") {
        realce.setAttribute("x", area.x + banda * i);
        realce.setAttribute("width", banda);
        realce.style.display = "";
      } else {
        mira.setAttribute("x1", x(i));
        mira.setAttribute("x2", x(i));
        mira.style.display = "";
      }
      var linhas = series.slice().reverse().map(function (s) {
        return { classe: "s" + s.slot, valor: formatar(s.valores[i], spec.casas, spec.unidade), nome: s.nome };
      });
      if (empilhado) {
        var total = 0, algum = false;
        series.forEach(function (s) { if (s.valores[i] !== null) { total += s.valores[i]; algum = true; } });
        linhas.push({ classe: "total", valor: algum ? formatar(total, spec.casas, spec.unidade) : "—", nome: "Total" });
      }
      mostrarDica(caixa, dica, spec.rotulos[i], linhas, x(i));
    }, function () {
      realce.style.display = "none";
      mira.style.display = "none";
      dica.hidden = true;
    });
  }

  /* Faixa de saúde: um bloco por hora ou por dia, na cor da situação. */
  function faixa(caixa, spec, largura) {
    var n = spec.estados.length, altura = 56, area = { x: 0, y: 4, largura: largura, altura: 28 };
    var banda = largura / n, folga = banda > 6 ? 2 : (banda > 3 ? 1 : 0);
    var svg = el("svg", { width: largura, height: altura, viewBox: "0 0 " + largura + " " + altura,
      "aria-hidden": "true" });
    spec.estados.forEach(function (estado, i) {
      el("rect", { x: banda * i, y: area.y, width: Math.max(1, banda - folga), height: area.altura,
        rx: banda > 10 ? 4 : 1, "class": "estado " + estado }, svg);
    });
    eixoX(svg, spec, function (i) { return Math.min(largura - 20, Math.max(20, banda * (i + 0.5))); }, altura - 4);
    var realce = el("rect", { y: 0, height: area.altura + 8, "class": "contorno" }, svg);
    realce.style.display = "none";
    caixa.appendChild(svg);
    var dica = criarDica(caixa);
    interacao(caixa, svg, area, n, null, function (i) {
      realce.setAttribute("x", banda * i);
      realce.setAttribute("width", Math.max(1, banda - folga));
      realce.style.display = "";
      var estado = spec.estados[i];
      mostrarDica(caixa, dica, spec.rotulos[i],
        [{ classe: "estado-" + estado, valor: spec.nomes_estados[estado], nome: "" }], banda * (i + 0.5));
    }, function () { realce.style.display = "none"; dica.hidden = true; });
  }

  /* Barras deitadas com o nome à esquerda e o valor na ponta (aplicativos). */
  function barrasDeitadas(caixa, spec, largura) {
    var valores = spec.series[0].valores, linha = 30, n = valores.length;
    var nomes = Math.min(Math.round(largura * 0.4), 200), valorLargura = 72;
    var maximo = Math.max.apply(null, valores.concat([0])) || 1;
    var util = Math.max(20, largura - nomes - valorLargura - 8);
    var svg = el("svg", { width: largura, height: n * linha, viewBox: "0 0 " + largura + " " + n * linha,
      "aria-hidden": "true" });
    var caber = Math.floor((nomes - 8) / LETRA);
    valores.forEach(function (v, i) {
      var nome = spec.rotulos[i], y = i * linha;
      var t = texto(svg, 0, y + 19, nome.length > caber ? nome.slice(0, caber - 1) + "…" : nome, "eixo-forte");
      if (nome.length > caber) el("title", {}, t).textContent = nome;
      var comprimento = Math.max(2, (v / maximo) * util);
      el("path", { d: coluna(0, 0, 14, comprimento, true), "class": "marca s1",
        transform: "translate(" + (nomes + comprimento) + "," + (y + 8) + ") rotate(90)" }, svg);
      texto(svg, nomes + comprimento + 6, y + 19, formatar(v, spec.casas, spec.unidade), "eixo");
    });
    caixa.appendChild(svg);
  }

  function desenhar(caixa) {
    var fonte = document.getElementById(caixa.getAttribute("data-grafico"));
    var largura = Math.floor(caixa.clientWidth);
    if (!fonte || !largura) return;
    if (caixa._largura === largura) return;
    caixa._largura = largura;
    var spec = JSON.parse(fonte.textContent);
    caixa.textContent = "";
    if (spec.tipo === "faixa") faixa(caixa, spec, largura);
    else if (spec.tipo === "barras_h") barrasDeitadas(caixa, spec, largura);
    else plano(caixa, spec, largura);
  }

  var observador = "ResizeObserver" in window ? new ResizeObserver(function (entradas) {
    entradas.forEach(function (e) { desenhar(e.target); });
  }) : null;

  function iniciar(raiz) {
    (raiz || document).querySelectorAll("[data-grafico]").forEach(function (caixa) {
      desenhar(caixa);
      if (observador) observador.observe(caixa);
    });
  }

  document.addEventListener("DOMContentLoaded", function () { iniciar(document); });
  document.addEventListener("htmx:load", function (e) { iniciar(e.detail && e.detail.elt); });
})();
