# Visual 2: página do cliente com menu próprio (antes da etapa 6)

## Objetivo
Pedido do Gustavo (29/11/2026): hoje a página do cliente empilha tudo (conexão, coletas, relatórios, agendamentos, higiene, consoles). Ao abrir um cliente, o painel lateral passa a mostrar o menu daquele cliente, e cada assunto ganha a sua tela:
- Conexão: chave, consoles e coletas juntos. Ao conectar pela API, a pessoa já escolhe qual console acompanhar, e ele fica ligado a este cliente.
- Dashboard no lugar de "Relatórios": o relatório aparece na própria tela, com "Exportar PDF" e "Exportar HTML", que baixam o arquivo.

Fora daqui: o conteúdo do relatório (o modelo é o mesmo), a tela de clientes em quadros, as telas da organização.

## Decisões propostas (para o Gustavo confirmar)

1. Menu do cliente no painel lateral, como dentro de um site no Site Manager:
   - No topo: "Todos os clientes" (volta para a lista), o nome do cliente e o ponto de situação.
   - Itens: Dashboard, Conexão, Agendamentos, Ajustes. O item aberto fica marcado.
   - A busca e o filtro de clientes saem do painel enquanto se está num cliente; voltam ao clicar em "Todos os clientes". Recolher o painel continua funcionando, e no celular o menu abre pelo mesmo botão.
   - Cada item é uma página própria (endereço próprio, botão voltar do navegador funciona):
     /clientes/7/ abre o Dashboard; /clientes/7/conexao/, /clientes/7/agendamentos/, /clientes/7/ajustes/.
   - Cliente sem chave da UniFi abre direto na Conexão (o Dashboard não teria o que mostrar). Cliente novo, depois de cadastrado, também.

2. Conexão (uma tela só):
   - Chave da API: final, datas, último teste, "Testar conexão", "Trocar chave", "Apagar chave".
   - Consoles da conta: lista com caixa de marcar "Acompanhar" em cada um.
   - Coletas: faixa das últimas 24 h, última coleta com as partes, "Coletar agora".
   - Fluxo de conectar: salvar a chave → o sistema testa sozinho (no trabalhador, segundos) → a tela mostra os consoles que a chave enxerga para escolher → "Acompanhar os marcados". Se a conta tem um console conectado só, ele já vem marcado; é só confirmar.
   - Muda uma regra de hoje: o teste deixa de ligar "acompanhar" sozinho em console novo. Nada é coletado antes de alguém escolher.
   - Console já acompanhado em outro cliente da organização aparece sem a caixa, com "acompanhado em Cliente X" (a trava do banco já existe).
   - Entendi "tenant" como o console da conta UniFi (o que o Site Manager lista em /v1/hosts), que é a unidade que o sistema já coleta. Todos os sites de rede dentro do console entram juntos, como hoje.
   - Pode marcar mais de um console (cliente com duas unidades, cada uma com o seu console); o caso comum é um.

3. Dashboard:
   - Escolher o período e "Gerar". A geração continua no trabalhador (leva segundos; a tela se atualiza sozinha) e o relatório aparece na própria página, numa moldura que ocupa a área principal e rola por dentro.
   - Ao abrir, já mostra o último relatório pronto, com o período e a data em que foi gerado. Sem nenhum, mostra só o "Gerar".
   - "Exportar PDF" e "Exportar HTML" baixam o arquivo daquele relatório (o mesmo que está na tela). Os dois ficam registrados na auditoria.
   - "Relatórios anteriores", abaixo: lista curta (período, quem pediu ou "Agendamento", data, envio por e-mail). Clicar mostra aquele relatório na tela; "Reenviar" fica aqui, como hoje.
   - Higiene da conta, abaixo do relatório, com o aviso de que só o MSP vê.

4. Agendamentos: tela própria, com o mesmo conteúdo de hoje.

5. Ajustes: editar o nome e apagar o cliente (hoje são botões no topo da página).

## Segurança
- A moldura do relatório é do próprio sistema (mesma origem) e com sandbox vazio: o relatório não roda script, não envia formulário, não navega a página de fora.
- A página do Dashboard libera só frame-src 'self'; a resposta do relatório passa de frame-ancestors 'none' para 'self'. O resto da CSP não muda.
- Exportar HTML: download com Content-Disposition attachment, nome do arquivo igual ao do PDF com .html, no-store.
- Mesmas permissões de hoje por papel (leitura vê; operador gera, escolhe consoles e coleta; admin cuida da chave).
- Testes novos: cada tela e ação com usuário de outra organização (404), papéis, escolha de consoles (inclusive console de outro cliente e de outra organização), exportar HTML, cabeçalhos da moldura.

## Partes (commit ao fim de cada uma)
1. Menu do cliente no painel e as quatro telas, com o conteúdo de hoje redistribuído (sem mudar comportamento). Redirecionamentos das ações para a tela certa.
2. Conexão: teste automático ao salvar a chave, escolha dos consoles, fim do "acompanhar" automático.
3. Dashboard: relatório na tela, exportar PDF e HTML, relatórios anteriores, higiene.
4. Passada visual (claro, escuro e celular, com capturas), revisão de segurança, README e CLAUDE.md.

Branch: visual-2-cliente. Ao mudar o código, reiniciar a tarefa "Dashboard UniFi - Trabalhador".
