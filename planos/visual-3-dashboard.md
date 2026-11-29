# Visual 3: Dashboard em painéis e exclusão de relatórios

Pedido do Gustavo (29/11/2026): excluir os relatórios anteriores um a um; o Dashboard do cliente vira uma tela de painéis, no estilo do Grafana, com os gráficos como widgets; no topo, a data da última coleta com "Coletar agora" e os períodos 24 h, 7 dias, 30 dias e cada mês.

## Decisões

1. O Dashboard passa a mostrar os dados coletados, direto do banco, no período escolhido. Hoje ele mostra o relatório pronto numa moldura. A moldura sai: "Ver" abre o relatório numa aba nova, como era antes. Com isso volta a valer "nenhuma página aceita moldura", sem exceção.
2. Barra do topo:
   - Esquerda: "Última coleta: 29/11 14:30", com a cor da situação, e o botão "Coletar agora". Enquanto a coleta roda, aparece um aviso, e a página recarrega sozinha quando ela termina.
   - Direita: os botões 24 h, 7 dias e 30 dias, e uma lista com os 13 meses guardados.
   - O período fica no endereço (?periodo=7d): dá para recarregar a página e mandar o link para um colega. O padrão é 7 dias.
3. Com mais de um console acompanhado, aparece uma lista para escolher qual mostrar. O padrão é o primeiro.
4. Gerar relatório: o botão "Gerar relatório" usa o período da barra do topo. O seletor de período próprio sai. Em 24 h, o botão fica desligado, porque o relatório é feito por dia; ele continua para 7 dias, 30 dias e meses. O relatório pronto entra na lista "Relatórios", com Ver, PDF e HTML.
5. Excluir relatório:
   - Quem pode: admin e operador, os mesmos que geram e reenviam. O papel leitura não exclui.
   - Cada linha da lista ganha um "Excluir", que pede confirmação com o nome do relatório: "Excluir o relatório Outubro de 2026? Não dá para desfazer."
   - Um relatório que ainda está sendo gerado não pode ser excluído.
   - Somem o HTML, o PDF e o registro dos envios por e-mail dele. A auditoria guarda quem excluiu, qual e quando.
6. Gráficos desenhados no servidor, em SVG, aproveitando relatorios/modelo/graficos.py: nenhuma biblioteca nova e a CSP continua igual. Passar o mouse num ponto mostra o valor, pelo título nativo do SVG. As cores seguem o tema claro e escuro do sistema.
7. Granularidade:
   - 24 h: por hora.
   - 7 dias: por hora para o link e os clientes, por dia para o consumo.
   - 30 dias e meses: por dia.
   - A métrica do link que coletamos é de hora em hora. A de 5 em 5 minutos não é coletada, então 24 h tem 24 pontos.
   - Hora sem dado aparece como buraco, nunca como zero (mesma regra do relatório).

## Widgets (em grade, como painéis do Grafana)

- Linha de números: disponibilidade estimada, perda média, latência média, equipamentos online (x de y), clientes agora e no pico, e consumo da internet no período.
- Saúde do link: faixa por dia, ou por hora em 24 h.
- Latência (média e máxima) e perda de pacote ao longo do período.
- Consumo da internet: download e upload.
- Clientes conectados ao longo do período (cabo e Wi-Fi).
- Horário de pico: consumo por hora do dia.
- Aplicativos mais usados, no total da rede (LGPD: nunca por pessoa).
- Equipamentos: estado, CPU e memória da última coleta.
- Pontos de atenção do período.
- Higiene da conta e "Relatórios" ficam embaixo.

Sem dado no período, o widget mostra "Sem dados neste período" no lugar do gráfico.

## Segurança

- As consultas passam pela Fonte do relatório (relatorios/fonte.py), que já filtra por organização e cliente sob RLS. O console escolhido no endereço só vale se for deste cliente e acompanhado; senão, vale o primeiro.
- O período no endereço só aceita os valores oferecidos. Qualquer outro valor cai no padrão, sem erro.
- Excluir só por POST, com CSRF e o papel conferido. Um relatório de outro cliente ou de outro MSP dá 404. Fica registrado na auditoria.
- Testes de isolamento: o admin do MSP A não vê os painéis nem exclui relatório do MSP B.

## Partes (commit ao fim de cada uma)

1. Excluir relatório, "Ver" em aba nova, a moldura sai e a exceção de moldura também.
2. Barra do topo: última coleta, "Coletar agora", períodos e escolha do console. "Gerar relatório" passa a usar o período da barra.
3. Dados dos widgets: séries por período e granularidade, com testes (buracos, fuso de Brasília, isolamento).
4. Widgets em grade, no claro, no escuro e no celular, com testes.
5. Passada visual, revisão de segurança, README e CLAUDE.md; merge na main.
