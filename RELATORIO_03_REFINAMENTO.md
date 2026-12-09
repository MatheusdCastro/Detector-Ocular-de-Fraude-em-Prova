# Refinamento do sistema de avaliações Ocular

## 1. Resumo executivo

A auditoria encontrou e corrigiu situações em que o participante podia ficar sem caminho claro de retomada, o supervisor precisava reiniciar o servidor para recuperar uma liberação ou preparar outra prova, e uma mensagem de confirmação inválida podia ocultar uma prova ainda em andamento. Em janelas lado a lado, vídeo e progresso do supervisor passaram a caber juntos na área inicial nas quatro resoluções auditadas.

O trabalho preservou o modo de desenvolvimento, o banco de 15 questões, o WebSocket, a exigência de responder a todas as questões e a aprovação estritamente acima de 50%. Os 19 testes passaram, incluindo os nove anteriores. As verificações de calibração e desempenho com webcam física permanecem pendentes.

## 2. Metodologia de auditoria

O trabalho começou em `feature/exam-improvements`, HEAD `6f1dbf384242f1167e22819ee243f3dcb761b02a`. A árvore já continha as alterações locais das etapas [01](RELATORIO_01_DIAGNOSTICO_AVALIACOES.md) e [02](RELATORIO_02_EVOLUCAO_AVALIACOES.md), que foram preservadas. As três avaliações independentes inspecionaram participante, supervisor e integração, respectivamente, sem editar o código. Cada avaliação executou widgets Qt reais em modo offscreen e inspecionou capturas. A execução principal repetiu o fluxo completo e comparou estados e dimensões.

Foi publicado o [relatório preliminar de auditoria](RELATORIO_03_AUDITORIA.md) antes das edições de implementação. Os testes novos reproduziram os bloqueios e métricas de visibilidade na linha de base. As duas janelas usaram WebSocket real em loopback e porta efêmera. Nos cenários que precisavam de vídeo foi transmitido um quadro sintético rotulado. O histórico de olhar foi avaliado como telemetria e não como evidência conclusiva de fraude.

## 3. Problemas por severidade

| Severidade | Problemas | Desfecho |
| --- | --- | --- |
| 4 | Nenhum observado nos fluxos executados. | — |
| 3 | PAR-01, recuperação fora da área visível. SUP-01, vídeo e progresso separados em janelas estreitas. INT-01, liberação perdida bloqueava a prova. INT-02, confirmação inválida podia fechar a prova sem nota. | Corrigidos e reexecutados. |
| 3 | OCU-01, calibração sintética de cobertura insuficiente aceita como pronta. OCU-03, leitura bloqueante e PDI no loop gráfico. | Investigados com dados sintéticos. Validação e tratamento dependem da etapa de monitoramento e de hardware. |
| 2 | PAR-02, foco invisível após navegação. PAR-03, índice e entrega abaixo da primeira área visível e pendência sem orientação explícita. SUP-02, tom positivo em erro. SUP-03, histórico residual. INT-03, reinício obrigatório para nova tentativa. INT-05, liberação repetida travava o início. | Corrigidos. A grade permanece acessível por rolagem em janelas menores, com atalho para localizá-la. |
| 2 | OCU-02, o overlay pode parar de progredir se a captura falhar. Achado complementar do supervisor, o último JPEG permanece visível durante silêncio do vídeo. | Registrados como limites anteriores à evolução da prova. |
| 1 | QST-01, classe `pé` ambígua no cenário de segmentação. | Corrigido no enunciado. |
| 0 | Resultado idempotente, retomada com o mesmo ID, validação do mapa completo e gabarito fora da mensagem pública. | Preservados. |

## 4. Correções realizadas

- **Participante, PAR-01 e PAR-02.** Os mesmos controles de endereço e conexão aparecem no início da preparação e junto do aviso de interrupção. Ao recuperar a tentativa o participante volta à questão em que estava, com suas escolhas. Mudar de questão revela e foca o número da questão, e `Tab` chega às alternativas correspondentes.
- **Participante, PAR-03.** Em uma coluna, **Ir para questões e entrega** desloca a área até o navegador e os controles de entrega. O painel explica que a entrega depende das pendências. O botão e a validação no servidor continuam exigindo o preenchimento completo.
- **Supervisor, SUP-01 a SUP-03.** A transmissão mantém o painel principal em janela ampla e preserva a proporção do quadro. Quando empilhada, a altura máxima do vídeo é 165 px para que o progresso seja visível. Conexão, câmera, calibração e olhar resumidos ficam junto ao vídeo. Erros e pausas recebem tom de aviso. O histórico é separado ao encerrar o servidor ou preparar uma tentativa nova e permanece disponível na retomada da mesma tentativa.
- **Protocolo, INT-01 e INT-05.** Depois de reconectar, o operador pode reenviar uma liberação ainda não confirmada. O reenvio conserva o ID e a cópia pública da prova original. O servidor trata a confirmação `exam_received` repetida de forma idempotente, devolvendo o estado conhecido para que o participante saia da espera.
- **Entrega, INT-02.** O participante só aceita confirmação de entrega em uma tentativa iniciada, com acertos válidos e total correspondente. Uma fase antiga não reabre a prova entregue. Se a confirmação inválida chegar durante a entrega, as respostas permanecem protegidas e o participante pode reenviar para receber a correção já calculada. O teste verificou que o servidor corrigiu uma única vez.
- **Nova tentativa, INT-03.** **Preparar nova tentativa** aparece após a entrega confirmada. A ação limpa o resultado, as contagens e o histórico no supervisor sem derrubar a conexão. O participante vê o resultado anterior até a liberação seguinte. Só a próxima liberação gera outro ID e limpa as escolhas.
- **Banco, QST-01.** `pdi-10` agora usa solo, tronco e copa como classes no cenário de segmentação. A revisão dos demais itens não encontrou correções obrigatórias. O gabarito é idêntico ao anterior, com distribuição A 4, B 4, C 3 e D 4.

As correções reutilizam tipos de mensagem existentes, sem novo formato de protocolo. A preparação de uma nova tentativa é uma ação local do servidor. O reenvio usa `exam_released` e a confirmação usa `exam_received`, `exam_state` ou `exam_submission_ack`.

## 5. Correções não realizadas e justificativas

- **Qualidade da calibração.** Dados sintéticos sem amostras de verificação produziram cobertura de 0% e foram aceitos. Dados idênticos nos nove alvos produziram 100% porque todos os ângulos reservados ficaram dentro do retângulo. A cobertura mede contenção, com alcance distinto de acurácia por alvo. Alterar o critério ou o algoritmo exige coleta com hardware e avaliação específica, fora das mudanças da prova.
- **Leitura do overlay e thread Qt.** Uma captura artificialmente bloqueante atrasou eventos do Qt e uma leitura sempre falsa impediu avanço do overlay. Mover captura e análise para worker ou alterar a política de falhas requer validação com webcam, de latência e de encerramento de recursos. Esses trechos foram preservados.
- **Atualidade do vídeo.** O avaliador independente observou que o último JPEG e a última direção ainda apareciam após dois segundos sem novo quadro em uma conexão ativa. A auditoria não estabeleceu um prazo aceitável de atualização com hardware. A ausência de um indicador de atualização permanece registrada.
- **Entrega parcial e persistência.** A entrega completa evita ausência acidental de respostas e define uma correção uniforme. Em um cenário com tempo limitado pode estimular chutes ou impedir a entrega parcial deliberada. A política foi mantida, assim como a retomada em memória. Persistência, identidade de participantes e mudança na política de avaliação seriam ampliações de escopo.

## 6. Comparação visual antes e depois

Capturas dos mesmos estados em [antes](docs/auditoria-03/antes/) e [depois](docs/auditoria-03/depois/). As composições de duas janelas foram montadas a partir de capturas simultâneas dos widgets Qt, sem decoração de janela. As medidas correspondem a pixels lógicos.

| Cena | Antes | Depois |
| --- | --- | --- |
| Preparação | [1280 × 720](docs/auditoria-03/antes/01-preparacao.png) | [1280 × 720](docs/auditoria-03/depois/01-preparacao.png) |
| Prova liberada | [Instruções](docs/auditoria-03/antes/02-prova-liberada.png) | [Instruções](docs/auditoria-03/depois/02-prova-liberada.png) |
| Demonstração lado a lado | [1366 × 768](docs/auditoria-03/antes/03-janelas-lado-a-lado.png) | [1366 × 768](docs/auditoria-03/depois/03-janelas-lado-a-lado.png) |
| Progresso no participante | [Pendências](docs/auditoria-03/antes/04-progresso-e-pendencias.png) | [Pendências e instrução de entrega](docs/auditoria-03/depois/04-progresso-e-pendencias.png) |
| Transmissão e acompanhamento | [Quadro sintético](docs/auditoria-03/antes/05-supervisor-video-e-progresso.png) | [Quadro e estados operacionais](docs/auditoria-03/depois/05-supervisor-video-e-progresso.png) |
| Queda de conexão | [Pausa do participante](docs/auditoria-03/antes/06-desconexao.png) | [Pausa e ação Reconectar](docs/auditoria-03/depois/06-desconexao.png) |
| Pausa vista pelo supervisor | [Antes](docs/auditoria-03/antes/07-supervisor-pausa.png) | [Depois](docs/auditoria-03/depois/07-supervisor-pausa.png) |
| Resultado do participante | [Antes](docs/auditoria-03/antes/08-resultado.png) | [Depois](docs/auditoria-03/depois/08-resultado.png) |
| Entrega no supervisor | [Antes](docs/auditoria-03/antes/09-supervisor-entrega.png) | [Depois](docs/auditoria-03/depois/09-supervisor-entrega.png) |
| Preparação da prova seguinte | [Após reiniciar e reconectar](docs/auditoria-03/antes/10-nova-tentativa.png) | [Na mesma conexão](docs/auditoria-03/depois/10-nova-tentativa.png) |

| Área total | Lado a lado por janela | Vídeo e progresso juntos no supervisor, antes → depois | Corte horizontal após as correções |
| --- | --- | --- | --- |
| 1024 × 768 | 512 × 768 | Não → Sim | 0 px nas duas janelas |
| 1280 × 720 | 640 × 720 | Não → Sim | 0 px nas duas janelas |
| 1366 × 768 | 683 × 768 | Não → Sim | 0 px nas duas janelas |
| 1920 × 1080 | 960 × 1080 | Sim → Sim | 0 px nas duas janelas |

Nas quatro resoluções individuais, o vídeo e a barra já estavam visíveis juntos e continuaram visíveis. Nas três menores configurações lado a lado a grade do participante continua abaixo da primeira área visível. O atalho reduz o caminho até a grade e entrega. A rolagem vertical do participante aumentou nesses cenários pela inclusão da instrução de pendência e do atalho. No supervisor, a rolagem máxima na composição 1366 × 768 caiu de 987 para 756 px, preservando a área de eventos abaixo. O limite mínimo de janela permaneceu 360 × 440. O teste em 360 × 440 da etapa anterior e as medições da auditoria preliminar confirmaram quebra das alternativas. Escala de DPI, decorações e gerenciamento de janelas do desktop físico não foram medidos.

## 7. Resultados dos testes

**Executados com sucesso.**

- **Suíte existente e regressões.** 19 testes no Qt offscreen em WebSocket real e portas efêmeras, 9 anteriores e 10 novos. Os novos cobrem liberação perdida e reenvio, confirmação repetida, confirmação de resultado inválida, repetição idempotente da entrega após confirmação inválida, foco por teclado, atalho e pendências, reconexão acessível, vídeo e progresso simultâneos, tom de falha, nova tentativa e limites de aprovação. O ambiente usou Python 3.12.3. Os avisos de propagação de tamanho do plugin offscreen não interromperam a suíte.
- **Fluxo completo antes e depois.** Início do servidor, conexão, liberação, leitura da preparação, início, seleção em sequência, salto, retorno, troca de alternativa, navegador numerado, bloqueio de entrega parcial, perda da conexão, retorno à mesma questão e progresso, entrega e resultado. Reenvio de submissão com escolhas diferentes retornou a nota original. A reconexão após entrega preservou o resultado da janela. A tentativa seguinte abriu com outro ID e zero respostas. Depois das correções, a preparação preservou a conexão. O fluxo usou as 15 questões do banco.
- **Validação técnica.** Liberação e entrega duplicadas, perda injetada de liberação, perda injetada de ACK seguida de retomada, reinicialização, JSON malformado ou de tipo incorreto, resposta incompleta ou alternativa inválida, progresso inválido e projeção pública do banco. O gabarito não apareceu no payload observado. Testou-se o corte em 1, 2, 3, 4, 14, 15 e 16 questões. Para tamanhos pares, 50% resultou em reprovação e o primeiro acerto acima do limite resultou em aprovação.
- **Monitoramento sintético.** O avaliador técnico usou uma fonte sintética com o pipeline real de dlib e JPEG no modo normal. Confirmou recebimento de vídeo e `not_detected`, atualização de progresso, pausa por recalibração e retomada após cancelar. Os testes de regressão mantiveram também as restrições internas do modo normal.
- **Checagens auxiliares.** `pip check`, `git diff --check`, compilação sintática, leitura dos arquivos PNG e links dos relatórios. O banco permanece com 15 itens e gabarito inalterado.

**Falhas encontradas durante a execução.** As reproduções anteriores à correção falharam pelo comportamento documentado. O primeiro ajuste de altura no supervisor ainda deixava a barra abaixo de 768 px. Foram conferidas as coordenadas, reorganizados os estados e repetidas as quatro medições. Um teste adicional mostrou que apenas ignorar o ACK inválido deixava o participante aguardando. A recuperação por nova solicitação foi adicionada e o teste passou sem segunda correção.

**Inspeção ou limite ambiental.** O projeto foi inspecionado para separação acadêmica e ocular, exposição do gabarito em disco, dependências de geometria e manutenção das APIs de transporte. Não havia dispositivo `/dev/video*`. Precisão real, recuperação de falha física, custo do vídeo ao vivo, comportamento com escala nativa, múltiplos monitores e taxa de quadros sob carga da apresentação não foram testados.

## 8. Impactos na integração com monitoramento ocular

Os alvos da calibração são posições normalizadas na sobreposição de tela cheia. O estimador usa pontos faciais em coordenadas do quadro, tamanho do quadro, razões das pupilas e ângulos de cabeça. A calibração transforma essa relação em offsets e limiares angulares. A região do olhar se refere à tela calibrada. A aplicação não identifica se um desvio ocorreu para outro aplicativo ou para uma área específica da prova.

Ao entrar na avaliação ou redimensionar a janela, a UI reorganiza cartões e escala a imagem com a proporção original. O pipeline não recebe as dimensões do caderno. Foi verificado que sete funções de câmera, detecção, estado e calibração em `app.py` mantiveram AST idêntico ao início da etapa. `screen_calibration.py`, `gaze_tracking/` e `supervisor_client.py` ficaram intactos. A configuração física, o monitor calibrado e a distância da câmera continuam influenciando o resultado do monitoramento.

## 9. Arquivos modificados

| Arquivo | Responsabilidade da etapa |
| --- | --- |
| [app.py](app.py) | Posicionamento dos controles de recuperação, atalho e sincronia de foco e rolagem. |
| [exam_ui.py](exam_ui.py) | Validação de confirmação e fase, retentativa, orientação de pendências e ordem de foco. |
| [ocular_ui.py](ocular_ui.py) | Notificação de empilhamento, tamanho de vídeo e foco visível no número da questão. |
| [supervisor.py](supervisor.py) | Resumo operacional, progresso em janela empilhada, modo de aviso, preparação e limpeza do histórico. |
| [supervisor_server.py](supervisor_server.py) | Reenvio da liberação não confirmada, confirmação idempotente e reset da tentativa após entrega. |
| [exam_questions.json](exam_questions.json) | Especificação mais precisa das classes em `pdi-10`. |
| [README.md](README.md) | Execução em desenvolvimento, retomada e preparação do próximo participante. |
| [tests/test_exam_refinement.py](tests/test_exam_refinement.py) | Dez testes de regressão e de fronteira. A suíte da etapa 2 foi preservada. |
| Relatórios e capturas | `RELATORIO_03_AUDITORIA.md`, `RELATORIO_03_REFINAMENTO.md` e 20 imagens em `docs/auditoria-03/`. |

## 10. Riscos remanescentes

- Tentativas, escolhas e histórico são mantidos em memória. A ação de preparar nova tentativa limpa o resultado anterior no supervisor. Para fins acadêmicos, registre o resultado necessário antes de preparar a seguinte.
- O servidor atual atende um socket por vez e não autentica identidade. O reenvio é explícito e limitado à liberação ainda não confirmada. O operador deve conferir a janela conectada.
- Sem mensagens de status ou vídeo novas, um socket conectado pode manter a última imagem e direção. Um quadro estático, a ausência de detecção ou o desvio de olhar exigem verificação do operador.
- O pacote distribuído ao participante deve excluir arquivos locais com gabarito se houver separação de papéis em máquinas distintas. Na demonstração em loopback, o protocolo não inclui gabarito.
- Um pedido sem nenhuma confirmação e com socket aparentemente ativo pode continuar em espera até ocorrer reconexão. A retentativa desta etapa cobre liberação não confirmada após reconexão e ACK semanticamente inválido.

## 11. Checklist manual com webcam física

- [ ] Abrir o modo normal com o ambiente virtual ativo. Confirmar que a prova não libera antes de câmera e calibração estarem prontas.
- [ ] Calibrar no monitor em que a prova será aplicada. Verificar cobertura e resposta ao centro e às quatro bordas.
- [ ] Liberar e iniciar. Mover e redimensionar a janela no mesmo monitor sem deslocar fisicamente a câmera. Verificar se o olhar estável mantém a classificação e se o vídeo conserva a proporção.
- [ ] Testar a apresentação com as duas janelas lado a lado. Conferir o vídeo, conexão, calibração, direção e progresso remoto.
- [ ] Durante uma questão respondida, interromper a câmera ou recalibrar. Confirmar a pausa, restaurar o monitoramento e conferir a resposta e o progresso mantidos.
- [ ] Interromper a conexão, retomar pelo comando visível e entregar. Conferir nota e histórico nas duas telas.
- [ ] Testar a interrupção física da câmera durante a calibração. Observar o overlay e o tempo de resposta antes de cancelar.
- [ ] Preparar outra tentativa, conferir o reset do painel acadêmico e liberar novamente. Verificar que a sessão começa na primeira questão com zero respostas.

## 12. Recomendações para a apresentação acadêmica

1. Ensaiar em 1920 × 1080 lado a lado, ou em 1366 × 768 se esse for o projetor disponível. Na configuração menor, use o atalho para apresentar o navegador e a entrega.
2. Validar iluminação, posição da câmera, webcam selecionada e estágio de calibração no computador da demonstração. Manter a mesma tela calibrada durante a prova.
3. Demonstrar separadamente um desvio de olhar como evento de monitoramento e o resultado como avaliação das respostas. Mostrar a retomada após uma desconexão e preparar outra tentativa no próprio painel.
4. Manter prontos os comandos de desenvolvimento para demonstrar a avaliação se a câmera física estiver indisponível, com a sessão de teste identificada.

## 13. Comandos atualizados de execução

Na raiz do projeto. A instalação é necessária apenas se o ambiente virtual ainda não estiver pronto.

~~~bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
~~~

**Modo normal**, em dois terminais.

~~~bash
# Supervisor
env -u OCULAR_EXAM_DEV_MODE .venv/bin/python supervisor.py

# Participante
.venv/bin/python app.py
~~~

Inicie o servidor, conecte o participante, ligue a câmera, calibre a tela e libere a prova.

**Modo de desenvolvimento**, em dois terminais.

~~~bash
# Supervisor
OCULAR_EXAM_DEV_MODE=1 .venv/bin/python supervisor.py

# Participante
.venv/bin/python app.py
~~~

Inicie, conecte e libere. Depois da entrega, use **Preparar nova tentativa** e **Liberar prova** para abrir outra.

**Testes locais.**

~~~bash
QT_QPA_PLATFORM=offscreen .venv/bin/python -m unittest discover -s tests -v
.venv/bin/python -m pip check
git diff --check
~~~

## 14. Resumo do Git diff

Comparada com a cópia local do início da auditoria, a etapa 3 modificou sete arquivos existentes, com 183 inserções e 43 exclusões. O comparativo exclui os arquivos novos da etapa. Em relação ao HEAD, que também precede as etapas 1 e 2, o diff rastreado tem oito arquivos, 1080 inserções e 147 exclusões. Os dois relatórios desta etapa, a nova suíte e as capturas aparecem como arquivos novos. O índice ficou sem alterações. Todo o trabalho permaneceu na branch `feature/exam-improvements`, sem commits, pushes, merges ou troca de branch.
