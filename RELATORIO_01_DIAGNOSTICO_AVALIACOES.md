# Diagnóstico técnico do sistema de avaliações

## 1. Resumo executivo

O projeto final de Processamento Digital de Imagens (PDI) é uma aplicação de desktop com dois processos Qt. O participante captura e processa o vídeo localmente, responde às questões e entrega as respostas. O supervisor recebe o vídeo e os estados de monitoramento, libera a prova, corrige a entrega com o gabarito local e devolve o resultado.

Na implementação original, câmera ligada e calibração concluída eram requisitos avaliados tanto pelo servidor quanto pelos controles do participante. A validade da detecção facial ou ocular em um quadro específico é informativa. A perda da conexão bloqueia a prova em qualquer modalidade.

Esta etapa introduz `OCULAR_EXAM_DEV_MODE=1` no processo do supervisor. Uma sessão de desenvolvimento permite liberar, iniciar, responder e entregar sem câmera ou calibração. O supervisor comunica a política ao liberar a prova. Os estados de câmera e calibração continuam refletindo o monitoramento real. O modo normal continua sendo o padrão. O diagnóstico de interface e o banco de questões servem de base para as próximas etapas.

## 2. Estado inicial do repositório

- Branch ativa `feature/exam-improvements`, com upstream `origin/feature/exam-improvements`.
- HEAD `6f1dbf384242f1167e22819ee243f3dcb761b02a`, commit que introduziu a liberação das questões depois da conexão e da preparação do monitoramento.
- `git status --short --branch` mostrou a árvore de trabalho e o índice limpos. A checagem final do upstream local mostrou `0 0` em `git rev-list --left-right --count HEAD...@{u}`. Esse comando usa a referência remota já disponível localmente.
- O ambiente virtual `.venv/` e os diretórios de bytecode estavam ignorados. O modelo dlib de aproximadamente 96 MiB está versionado.
- O trabalho foi realizado na branch ativa, sem commits, staging, pushes, merges ou troca de branch.

Os números das seções 4 a 7 se referem ao commit inicial. Para consultar o código original depois das edições, use, por exemplo, `git show 6f1dbf3:supervisor_server.py | nl -ba`. A seção 8 aponta para as linhas da implementação resultante.

## 3. Arquitetura atual

| Camada | Implementação e fluxo de dados |
| --- | --- |
| Desktop | `app.py` e `supervisor.py` iniciam instâncias próprias de `QApplication`. A composição visual usa Qt Widgets e estilos compartilhados. Sinais do Qt ligam estado, transporte e widgets. |
| Transporte | `SupervisorServer` usa `QWebSocketServer` sem TLS em `ws://127.0.0.1:8765`. Atende um socket por vez e rejeita conexões extras enquanto está ocupado. `SupervisorClient` aceita um endereço `ws` editável e mantém o último estado do monitoramento para reenviá-lo ao se conectar. O servidor fornecido escuta somente em loopback. |
| Mensagens | JSON em mensagens de texto para `status` e o ciclo da prova. Quadros JPEG em mensagens binárias independentes. O cliente limita o vídeo a um envio a cada 100 ms, redimensiona para caber em 640 × 480 quando necessário, comprime com qualidade 75 e pula frames se houver fila de saída. |
| PDI | OpenCV captura da câmera de índice 0 e processa os quadros no participante. O dlib detecta a face e extrai 68 pontos de referência. Recorte dos olhos, análise das pupilas, pose da cabeça, suavização e calibração alimentam a classificação do olhar e a anotação do quadro. |
| Dados | Um arquivo JSON versionado no supervisor define a prova e o gabarito. A tentativa, o resultado e a seleção de respostas usam memória dos processos. O projeto não inclui banco de dados, conta de participante ou serviço web separado. |
| Dependências | `requirements.txt` declara `numpy==2.4.4`, `opencv-python-headless==4.13.*`, `dlib==20.0.*` e `PySide6`. NumPy serve às operações numéricas, OpenCV ao processamento e à captura, dlib aos pontos faciais e PySide6 à interface e aos WebSockets. |

## 4. Mapa de arquivos e funções

| Arquivo | Responsabilidade no commit inicial |
| --- | --- |
| `app.py` | `App._build_ui` (49–84) monta a prévia da câmera, os controles e o `ExamCard`. `_toggle_supervisor_connection` (86–99) aciona o cliente e reflete o estado. `start_camera`, `stop_camera` e `_update_frame` (108–161) gerenciam a captura. `_gaze_status` (171–213) classifica e descreve o olhar. `_update_exam_monitoring`, `start_screen_calibration` e `_on_calibration_done` (216–300) ligam esses estados à avaliação. |
| `supervisor.py` | `SupervisorWindow._build_ui` (30–61) monta transmissão, controles, estados e histórico. `_update_exam` (79–81) atualiza a liberação, `_update_result` (83–87) exibe o resultado e `_update_status` e `_show_frame` (89–119) tratam a telemetria e a exibição de JPEG. O histórico retém até 100 mudanças de direção. |
| `exam_ui.py` | `ExamCard` mantém `attempt_id`, fase, espera por confirmação, monitoramento e grupos de respostas. `_ready` e `_refresh` (53–86) controlam a interação. `_start` e `_submit` (92–100) enviam os eventos. `_receive` (102–136) processa respostas do servidor. `_show_exam` (138–162) gera os widgets da prova. |
| `supervisor_server.py` | `start`, `stop`, `_accept_connections` e `_on_disconnected` (44–94) controlam o ciclo do servidor e da conexão. `_can_release` e `_update_exam` (96–113) derivam liberação e rótulo. `release_exam` (118–150) lê, valida e envia a prova. `_receive_message` (153–205) trata monitoramento, retomada, transições e correção. |
| `supervisor_client.py` | `toggle_connection` (28–51) valida endereço e abre o socket. `set_status`, `set_calibration` e `_flush_status` (57–63, 102–110) publicam o estado observado. `is_connected` e `send_message` (65–74) exigem socket conectado. `publish_frame` (80–100) envia JPEG. `_on_connected` até `_close_socket` (112–137) tratam reconexão e erro. |
| `supervisor_protocol.py` | Endereço, estados e direções (4–24). Codificação e validação de mensagens (27–60). `valid_exam` e `valid_answers` (63–96) verificam estrutura e IDs. `format_exam_result` (100–109) formata a classificação e o percentual. |
| `exam_questions.json` | Define a avaliação `logica-01`, seu título, três questões e o gabarito. A posição no diretório do módulo servidor independe do diretório de trabalho atual. |
| `ocular_ui.py` | `Card` e `State` (114–144) compõem o painel e os estados. `VideoLabel` e `video_card` (147–191) dimensionam o vídeo. `Workspace` (194–235) define a rolagem, os tamanhos da janela e a distribuição dos painéis. |
| `screen_calibration.py` | `CalibrationOverlay` (82–445) usa nove alvos (28–38) com preparo, captura e verificação. `_tick` coleta ângulos válidos, `_compute` calcula offsets e limiares e `_verify` estima a cobertura. Com menos de três amostras de captura em qualquer alvo, não produz parâmetros. Pode aplicar limites de pupila derivados da captura ou manter os padrões. |
| `gaze_tracking/gaze_tracking.py` | Orquestra face e pontos faciais (26–49, 65–99), olhos, suavização e pose (65–99). Combina razões de pupila e pose em ângulos (197–209), guarda e restaura parâmetros (211–254), classifica regiões (256–289) e anota o quadro (291 em diante). |
| `gaze_tracking/eye.py` e `gaze_tracking/pupil.py` | `Eye` recorta e mascara a região dos olhos, aplica CLAHE e calcula a abertura palpebral. `Pupil.detect_iris` seleciona candidatos a partir de contornos em uma imagem processada e de critérios de área e circularidade. |
| `gaze_tracking/calibration.py`, `head_pose.py` e `smoothing.py` | `Calibration` ajusta continuamente os limiares de binarização por olho. Essa calibração interna é distinta da calibração de tela exibida ao usuário. `HeadPoseEstimator.estimate` usa `solvePnP`. `ExponentialSmoothing` suaviza razões e coordenadas. |
| `gaze_tracking/trained_models/shape_predictor_68_face_landmarks.dat` | Modelo inicializado por `GazeTracking()` na primeira abertura de câmera ou calibração. O fluxo de questões sem câmera não instancia `GazeTracking`, embora os módulos de PDI continuem sendo importados na inicialização. |
| `README.md`, `requirements.txt` e `.gitignore` | Instruções originais de execução, dependências e exclusões de IDE, ambiente virtual e bytecode. |

## 5. Fluxograma da avaliação no modo normal

A avaliação começa sem uma tentativa. O servidor mantém uma máquina de estados com `released → received → started → submitted`. `Pausada` é um rótulo derivado das condições de execução. No participante, `waiting` indica confirmação pendente e `unavailable` indica que a tentativa anterior deixou de existir no servidor.

~~~mermaid
flowchart TD
    connect["Participante conecta ao WebSocket"] --> status["Cliente envia câmera, calibração e direção"]
    status --> ready{"Câmera ligada, calibração pronta e nenhuma tentativa?"}
    ready -->|"Não"| wait["Supervisor aguarda preparação ou reinício"]
    wait -->|"Novo status, ou nova sessão com reconexão"| status
    ready -->|"Sim"| release["Supervisor clica em Liberar prova"]
    release --> load{"Arquivo, estrutura e gabarito válidos?"}
    load -->|"Não"| error["Supervisor exibe erro e permite nova tentativa de liberação"]
    error --> release
    load -->|"Sim"| released["Envia exam_released com ID e questões"]
    released --> received["Participante envia exam_received. Servidor confirma received"]
    received --> startReady{"Conexão e monitoramento disponíveis?"}
    startReady -->|"Não"| interrupted["Controles bloqueados. Fase e seleções ficam em memória"]
    startReady -->|"Sim"| start["Participante clica em Iniciar. Servidor confirma started"]
    start --> answers["Participante seleciona ou altera uma alternativa por questão"]
    answers -->|"Desconexão, câmera desligada ou recalibração"| interrupted
    interrupted --> recover{"Mesma tentativa ainda existe?"}
    recover -->|"Sim"| resume["Recupera conexão ou monitoramento. Em reconexão envia exam_resume"]
    resume -->|"Ainda não iniciada"| startReady
    resume -->|"Já iniciada"| answers
    recover -->|"Não"| unavailable["Servidor responde exam_unavailable. Aguarda nova liberação"]
    unavailable --> status
    answers -->|"Todas respondidas"| submit["Participante envia exam_submitted com mapa de respostas"]
    submit --> valid{"ID, vínculo, fase, monitoramento e respostas válidos?"}
    valid -->|"Bloqueio de conexão ou monitoramento"| interrupted
    valid -->|"Respostas inválidas"| answers
    valid -->|"Sim"| grade["Servidor calcula acertos, grava submitted e exibe resultado"]
    grade --> result["exam_submission_ack devolve o resultado ao participante"]
~~~

### Dados e protocolo da tentativa

1. A cada liberação, o servidor lê `exam_questions.json` em UTF-8 do diretório de `supervisor_server.py`. A estrutura exige ID e título, questões com IDs únicos, enunciado e `type: single_choice`, e pelo menos duas opções com IDs únicos dentro da questão. O gabarito deve conter exatamente uma opção válida para cada pergunta. Erros de leitura, estrutura ou gabarito aparecem no painel do supervisor.
2. `exam_released` leva o `attempt_id` gerado com UUID e o objeto `exam`. O servidor extrai `answer_key` antes do envio. `exam_received` confirma recebimento. `exam_started` solicita início. As confirmações intermediárias usam `exam_state`. Participante e servidor correlacionam mensagens pela tentativa.
3. `exam_submitted` envia `answers` no formato `{"q1": "c", "q2": "b", "q3": "a"}`. As seleções intermediárias existem no widget. A validação e a correção da entrega ocorrem no supervisor. Cada questão vale um acerto. A classificação usa `2 * correct > total`, equivalente a mais de 50% antes da formatação. O resultado contém `correct` e `total` e aparece nas duas janelas usando o mesmo formatador.
4. O supervisor conserva uma tentativa por execução do servidor. Parar pelo painel limpa tentativa e resultado. A reconexão do mesmo participante aberto pode reanexar a tentativa pelo ID e receber o estado atual. Se o servidor já corrigiu e a confirmação se perdeu, `exam_resume` para a tentativa conservada retorna o mesmo resultado.

## 6. Regras e dependências identificadas

| Operação | Supervisor, commit inicial | Participante, commit inicial |
| --- | --- | --- |
| Conectar | `supervisor_server.py:64–80`, `_accept_connections` exige slot livre. `_receive_message` em 153–155 aceita apenas o socket atualmente associado. | `supervisor_client.py:28–51`, `toggle_connection` valida URL `ws`. `is_connected` e `send_message` em 65–74 testam `ConnectedState` antes de transmitir. |
| Liberar | `supervisor_server.py:96–97`, `_can_release` exige `_client is not None and _ready and _attempt is None`. `release_exam` testa a condição em 118–120. `_update_exam` em 99–113 fornece a mesma autorização ao botão, aplicada em `supervisor.py:79–81`. | `exam_ui.py:102–115`, `_receive` exige um ID textual e uma prova válida antes de criar os controles e confirmar o recebimento. O recebimento em si funciona independentemente da câmera. |
| Definir prontidão | `supervisor_server.py:156–164`, `_receive_message` deriva `ready = camera_active and calibration == "ready"`. O protocolo verifica tipo booleano e estados conhecidos em `supervisor_protocol.py:46–60`. | `app.py:216–217`, `_update_exam_monitoring` usa `self.running and self._calibration == "ready"`. `ExamCard._ready` em `exam_ui.py:53–54` adiciona a exigência de conexão. |
| Iniciar | `supervisor_server.py:170–182` exige ID da tentativa, vínculo `_attached` e, para `exam_started`, `_ready` e fase `received`. | `exam_ui.py:56–67` mostra o botão na fase `received` e o habilita se `_ready() and not waiting`. `_start` em 92–93 só envia o pedido. O servidor decide a transição. |
| Continuar e selecionar | `supervisor_server.py:99–113` mantém a fase, mas exibe `Pausada` se uma tentativa iniciada perder `_ready` ou `_attached`. | `exam_ui.py:56–67` mantém a lista visível na fase `started` e bloqueia a edição enquanto faltar conexão, monitoramento ou confirmação. |
| Entregar e corrigir | `supervisor_server.py:153–155, 170–196` exige socket e tentativa válidos, vínculo, fase `started`, `_ready` e `valid_answers`. `supervisor_protocol.py:91–96` exige todos os IDs esperados e opções válidas. | `exam_ui.py:63–67, 95–100` habilita entrega na fase `started` se estiver pronto e todos os grupos tiverem seleção. `_submit` reúne os IDs selecionados. |
| Detectar rosto ou olhar | `supervisor_server.py:159–160` descarta o campo de direção no cálculo de prontidão. `supervisor.py:103–112` apresenta e registra direções, incluindo `not_detected` e `off_screen`. | `app.py:150–161, 171–213` publica direção ou ausência de detecção. Há tolerância de 1 s antes de publicar `off_screen`. Esses valores não alimentam `_update_exam_monitoring`. A detecção tem influência indireta na coleta necessária para concluir a calibração. |
| Desconectar e retomar | `supervisor_server.py:83–94` limpa prontidão e vínculo, preservando a tentativa. `_receive_message` em 170–178 aceita `exam_resume` com ID correspondente e responde `exam_unavailable` quando não há correspondência. `stop` (52–62) descarta a tentativa. | `supervisor_client.py:112–137` reenvia status ao conectar e limpa o socket em falhas. `exam_ui.py:44–51, 117–136` limpa a espera ao perder a conexão e solicita retomada ao reconectar com a mesma janela e uma tentativa ainda em aberto. |

### Falhas e recalibração

- **Falha ao abrir a câmera.** `App.start_camera`, em `app.py:108–114`, libera a captura inválida, informa que a câmera está indisponível e retorna. `start_screen_calibration` (219–233) também exibe erro se não puder obter a captura.
- **Falha durante a leitura.** `App._update_frame`, em `app.py:142–148`, chama `stop_camera` (127–140), publica câmera desligada, bloqueia a prova no modo normal e informa a falha ao usuário. O procedimento preserva a calibração de tela em memória.
- **Recalibração.** `app.py:235–255` salva os parâmetros anteriores, para o timer principal, desativa `running`, publica `running` como estado da calibração e abre a sobreposição em tela cheia. `_on_calibration_done` (257–300) aplica os parâmetros e marca `ready` se houver resultado. Ao cancelar ou receber dados insuficientes, restaura o snapshot e o estado anterior. Depois retoma o loop previamente ativo ou libera a câmera aberta só para calibrar. Calibrar com a câmera desligada e depois fechar a sobreposição não torna a câmera ativa para a prova.
- **Leitura da câmera durante a calibração.** `CalibrationOverlay._tick` retorna assim que `capture.read()` falha (`screen_calibration.py:129–132`). Uma falha persistente pode impedir o avanço até o cancelamento manual.

## 7. Diagnóstico das interfaces

| Etapa | Supervisor | Participante |
| --- | --- | --- |
| Antes | A transmissão ocupa o painel principal mesmo sem vídeo. O botão de liberação fica em um cartão junto aos estados técnicos. `Aguardando preparação` não explica por si só qual requisito falta. | A página se chama `Monitoramento`. O cartão de avaliação abre a coluna lateral, enquanto os controles de conexão ficam abaixo dos demais estados. Em janela estreita, a prévia inteira precede a coluna de controles e prova. |
| Durante | Mostra o estado geral da tentativa e as mudanças de olhar. A interface não recebe contagem de questões respondidas porque o protocolo só envia o mapa de respostas na entrega. | Renderiza todas as questões em uma lista única, em ordem de arquivo. Cada questão tem um grupo exclusivo de radios e o participante pode trocar a alternativa até entregar. A navegação depende de rolagem e foco nos controles. Não há índice de questões, contador respondidas/total, marcação das pendentes ou ação para ir à próxima pendente. |
| Entrega | O painel muda para `Entregue` após correção válida e mostra o resumo agregado. Nova tentativa exige reiniciar o servidor. | O botão fica depois da lista e só habilita com todas as respostas. Não há confirmação, revisão final explícita ou indicação de quais perguntas faltam para desbloqueá-lo. Uma falha de conexão ou monitoramento desabilita controles e altera o status do cartão. |
| Depois | Exibe aprovado/reprovado, acertos, total e percentual. Não há consulta por questão ou histórico de resultados. | Esconde a lista e exibe `Prova entregue` e o mesmo resumo. Não há devolutiva por questão, instrução sobre o que fazer depois ou acesso à seleção entregue. |

### Espaço disponível e redimensionamento

`Workspace` inicia em 1180 × 760, aceita mínimo de 360 × 440 e usa uma rolagem vertical para toda a área. Em viewport de pelo menos 800 px, a proporção dos painéis é 3:2 a favor da câmera. Abaixo disso a câmera vem antes do painel lateral. O vídeo tem altura mínima de 300 px, área expansível e preserva a proporção do quadro. Os enunciados quebram linha. As alternativas usam `QRadioButton` sem configuração de quebra, o que pode esconder texto longo em janelas estreitas com rolagem horizontal desativada.

A tabela registra geometria medida com a prova em andamento no Qt offscreen, em modo normal com status de monitoramento controlados. Larguras e deslocamentos estão em pixels lógicos. A posição do fim do botão é relativa ao topo do viewport, com a rolagem no início.

| Janela | Viewport útil | Arranjo | Larguras câmera/lateral no participante | Fim de Entregar | Fim de Liberar no supervisor |
| --- | ---: | --- | ---: | ---: | ---: |
| 1180 × 760 | 1168 × 760 | Lado a lado | 662 / 442 | 832 | 582 |
| 1024 × 768 | 1012 × 768 | Lado a lado | 569 / 379 | 903 | 582 |
| 820 × 600 | 808 × 600 | Lado a lado | 446 / 298 | 954 | 582 |
| 800 × 600 | 788 × 600 | Empilhado | 740 / 740 | 1355 | 1156 |
| 360 × 440 | 348 × 440 | Empilhado | 300 / 300 | 1528 | 1156 |

Mesmo em 1180 × 760, o botão de entrega fica abaixo da primeira área visível com apenas três questões. Em 800 × 600, a barra vertical reduz o viewport para 788 px e provoca o empilhamento. Em desenvolvimento, o aviso também ocupa espaço. Na janela de 1180 × 760, o fim do botão de entrega ficou em 930 px. A geometria pode variar com fonte, sistema, escala e conteúdo.

### Conteúdo das questões

A avaliação `Avaliação de raciocínio lógico` tem três itens de alternativa única, em ordem fixa. `q1` pede o próximo termo de uma sequência (quatro opções, resposta 30). `q2` trata de ordem de chegada (três opções, resposta Bruno). `q3` usa uma relação de dobro com total 18 (quatro opções, resposta seis bolas azuis). Os gabaritos são coerentes com os enunciados. O conjunto funciona para testar seleção, troca e correção e tem cobertura temática curta. A prova usa raciocínio lógico geral, sem conteúdo de PDI, justificativas das respostas, categorias, dificuldade, imagens, versão de conteúdo ou pesos. Com três questões, uma única resposta muda o resultado em cerca de 33,33 pontos percentuais.

## 8. Alterações realizadas e justificativa

- **Configuração na entrada do supervisor.** `supervisor.py:27–28` lê `OCULAR_EXAM_DEV_MODE` uma vez ao criar a janela. Somente o valor literal `1` ativa a opção. A variável de ambiente permite escolher o comportamento por execução sem alterar arquivos, instalar dependências ou configurar o participante.
- **Regra centralizada no servidor.** `supervisor_server.py:97–105` concentra a dispensa em `_monitoring_permits_exam`. A regra alimenta a liberação, o rótulo do painel e as transições de início e entrega. O `_ready` observado continua derivado de câmera e calibração. Conexão, vínculo com o socket, tentativa, estrutura do banco, gabarito, completude da entrega e correção continuam sujeitos às verificações originais.
- **Política por tentativa no participante.** `SupervisorServer.release_exam` acrescenta `exam_dev_mode: true` a `exam_released` apenas em desenvolvimento. `ExamCard._receive` aceita o booleano literal em uma nova tentativa e limpa o modo ao receber `exam_unavailable`. `_ready` em `exam_ui.py:56–57` sempre exige conexão e aplica a política recebida ao monitoramento. O participante usa a informação do servidor e dispensa uma configuração local duplicada.
- **Identificação da sessão.** O supervisor mostra o aviso desde a abertura da janela. O participante vê o mesmo aviso depois da liberação e durante a tentativa, inclusive no resultado. Câmera, calibração e direção continuam em seus próprios cartões. O método de captura e a transmissão conservam seu comportamento.
- **Verificação reproduzível.** `tests/test_exam_flow.py` inclui integração com dois widgets reais, um `QApplication` e um WebSocket real em loopback. Usa porta efêmera para evitar colisão com a instância padrão e funciona sem monitor ou webcam.

## 9. Comparação do comportamento

| Cenário | Antes e modo normal atual | Modo de desenvolvimento |
| --- | --- | --- |
| Participante conectado, câmera desligada, calibração pendente | Liberação bloqueada. | Liberação, início e interação disponíveis nas respectivas fases. |
| Câmera para ou calibração muda durante a tentativa | Prova pausada e controles desabilitados até recuperar o monitoramento. | Os estados continuam visíveis. A condição de monitoramento deixa de bloquear a avaliação. |
| Perda de rosto ou olhar fora da tela | Eventos informativos. | Eventos informativos quando o monitoramento opcional estiver ativo. |
| Desconexão em curso | Controles bloqueados até reconexão e recuperação das condições. | Controles bloqueados até reconexão e reanexação à tentativa ainda existente. |
| Entrega incompleta | Botão desabilitado e servidor rejeita o mapa incompleto. | Mesma regra. |
| Correção e resultado | Gabarito local, peso igual, aprovação acima de 50%, resumo nas duas janelas. | Mesma regra com aviso de sessão de teste. |
| Reinício do servidor com prova aberta | Tentativa anterior descartada. | Tentativa anterior descartada e aviso anterior removido quando a retomada falha. |

## 10. Comandos de execução

Comandos para Linux com Bash a partir da raiz do repositório. Python 3.12 foi a versão usada nesta validação. Se o ambiente já estiver preparado, a instalação pode ser pulada.

~~~bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
~~~

**Modo normal**

~~~bash
# Terminal 1
env -u OCULAR_EXAM_DEV_MODE .venv/bin/python supervisor.py
~~~

~~~bash
# Terminal 2
.venv/bin/python app.py
~~~

No supervisor, clique em **Iniciar servidor**. No participante, clique em **Conectar**, **Ligar câmera** e **Calibrar tela**. Mantenha a câmera ativa. No supervisor, clique em **Liberar prova**. No participante, clique em **Iniciar avaliação**, responda a todas as questões e clique em **Entregar prova**.

**Modo de desenvolvimento**

~~~bash
# Terminal 1
OCULAR_EXAM_DEV_MODE=1 .venv/bin/python supervisor.py
~~~

~~~bash
# Terminal 2
.venv/bin/python app.py
~~~

No supervisor, clique em **Iniciar servidor**. No participante, clique em **Conectar** mantendo a câmera desligada. No supervisor, clique em **Liberar prova**. No participante, confira o aviso, clique em **Iniciar avaliação**, responda a todas as questões e clique em **Entregar prova**. Confira o resultado nas duas janelas. Para testar nova tentativa, pare e inicie o servidor pelo painel e reconecte o participante. Para alternar de modo, feche a janela do supervisor e inicie o processo com o comando correspondente. As duas aplicações devem usar a revisão atual para disponibilizar o modo de desenvolvimento em ambos os lados.

**Testes automatizados**

~~~bash
QT_QPA_PLATFORM=offscreen .venv/bin/python -m unittest discover -s tests -v
~~~

## 11. Testes realizados e respectivos resultados

Ambiente verificado com Python 3.12.3, PySide6 6.12.1, dlib 20.0.1, NumPy 2.4.4 e OpenCV headless 4.13.0.92. A validação rodou com `QT_QPA_PLATFORM=offscreen`. Os testes de integração instanciam as janelas e usam o transporte WebSocket real dentro de um processo de teste. Os resultados abaixo descrevem o alcance observado.

| Classificação | Cenário e evidência |
| --- | --- |
| Executado com sucesso | **Desenvolvimento.** Desconectado, o botão do supervisor fica bloqueado. Ao conectar com câmera desligada e calibração pendente, libera e inicia. Os avisos aparecem nas duas janelas. O teste seleciona e troca opção, verifica bloqueio da entrega incompleta também no servidor, mantém a prova ativa com mudança do estado de calibração e recebe `Aprovado · 2 de 3 acertos (66,67%)` em ambas as janelas. |
| Executado com sucesso | **Desconexão.** Desconectar durante a tentativa bloqueia edição e entrega. Reconectar à mesma instância do servidor retoma a tentativa e preserva a alternativa marcada. Reiniciar o servidor encerra uma tentativa em aberto e permite nova liberação após a reconexão. |
| Executado com sucesso | **Modo normal.** Com a variável ausente, câmera desligada ou calibração pendente bloqueiam a liberação; recalibração bloqueia início no servidor e ausência de câmera bloqueia entrega no servidor. Com o monitoramento restabelecido, a entrega é corrigida e aparece `Reprovado · 1 de 3 acertos (33,33%)` no participante. Os eventos `not_detected` e `off_screen` foram publicados por chamadas à API de status durante o teste. Estados de monitoramento foram controlados no teste sem depender de captura física. |
| Executado com sucesso | **Abertura de câmera indisponível.** O OpenCV tentou abrir de fato o dispositivo local. Com `QMessageBox.critical` interceptado para evitar uma janela modal, foram observadas a mensagem de erro de `start_camera`, a ausência de captura ativa e a rejeição do início de calibração com estado `pending`. |
| Executado com sucesso | **Geometria.** Medição programática dos painéis, viewport e botões em diferentes tamanhos em modo normal e desenvolvimento. A seção 7 registra os valores em modo normal e o efeito do aviso no tamanho padrão. |
| Executado com sucesso | **Verificações auxiliares.** `python -m pip check` no ambiente virtual e `git diff --check`. O Qt offscreen emitiu avisos `This plugin does not support propagateSizeHints()` em alguns cenários. A suíte terminou com três testes aprovados. |
| Falha inicial de ambiente, recuperada | A primeira execução da suíte encontrou `The bound address is already in use` na porta 8765. A suíte passou a solicitar uma porta efêmera e verificou a mesma lógica de transporte. O processo que já utilizava a porta foi preservado. |
| Falha de regressão esperada, recuperada | No código anterior, com porta efêmera, os dois testes de desenvolvimento falharam no primeiro requisito de liberação sem câmera. O teste do modo normal passou. Após a implementação, os três testes passaram. |
| Falha inicial da medição, recuperada | A primeira medição em modo normal tentou iniciar ao observar apenas o estado habilitado de um botão ainda oculto. A repetição aguardou visibilidade e habilitação, depois confirmou a apresentação das questões e mediu os dois painéis. |
| Inspeção estática | Contrato de mensagens, retenção apenas em memória, envio sem gabarito, comportamento de confirmação repetida, condições de calibração/restauração, teor do banco e provável comportamento de alternativas longas. |
| Não executado | Captura com webcam funcional, leitura interrompida durante captura real, aplicação e cancelamento do overlay com quadros reais, acurácia de detecção facial/ocular, streaming com vídeo real e avaliação visual em plataformas ou escalas de exibição diferentes. O ambiente não apresentou dispositivo `/dev/video*`. Os testes offscreen medem geometria, com alcance distinto de uma sessão interativa no desktop. |

## 12. Problemas, limitações e riscos

- **Recuperação em memória.** Fechar o participante perde as escolhas ainda não entregues e o ID local. Reiniciar o servidor elimina a tentativa e o resultado. A reconexão normal funciona com as mesmas instâncias e a tentativa ainda conservada.
- **Vínculo da tentativa.** O servidor local usa o socket corrente e o UUID da tentativa para reanexação, sem autenticação de identidade. O escopo de uso fornecido é um participante por vez, no mesmo computador e via loopback.
- **Confirmações sem prazo.** Quando `sendTextMessage` aceita o envio, o cartão pode ficar em `waiting` até resposta ou desconexão. Rejeições de transição retornam a fase atual e, em geral, não mostram um motivo específico para o participante.
- **Visibilidade da pausa.** O supervisor pode registrar ausência de rosto ou olhar fora da tela sem bloquear a prova. Esses eventos e a cobertura da calibração são sinais de monitoramento. Não há regra que converta esses sinais em comprovação ou sanção de fraude.
- **Custo no loop de interface.** Captura, detecção e anotação são acionadas por timer na janela do participante. O custo dessas operações pode afetar a responsividade durante o uso real. O impacto não foi medido com webcam.
- **Calibração e ambiente gráfico.** A calibração é um overlay de tela cheia. A sobreposição pode tirar o foco da prova mesmo em desenvolvimento se o participante optar por calibrar. O modo de desenvolvimento dispensa o requisito da avaliação, mas mantém disponíveis os controles de monitoramento.
- **Reprodutibilidade das dependências.** PySide6 não tem versão fixada e OpenCV/dlib usam faixas. A versão do Qt, a fonte efetiva e a plataforma influenciam a geometria e a aparência.

## 13. Recomendações para evolução do sistema de questões

- Dar ao participante uma área principal para ler e responder, com a câmera e os estados disponíveis em área menor. Manter o vídeo como informação relevante para o supervisor e destacar o ciclo da prova no painel de eventos.
- Adicionar progressão visível no formato respondidas/total, identificação de pendências e navegação por questão. Permitir revisar ou alterar respostas com teclado e ponteiro. Verificar textos longos, foco, tamanhos mínimos e rolagem.
- Incluir uma revisão antes da entrega e feedback sobre confirmações pendentes ou bloqueios. Vincular a devolutiva depois da prova à regra de divulgação definida para a disciplina.
- Ampliar o banco com questões revisadas de dificuldade e temas variados. Se o objetivo pedagógico for PDI, incluir tópicos como binarização, morfologia, segmentação, pose e métricas de classificação. Preservar IDs estáveis, revisar opções e gabaritos e associar a tentativa à versão da prova usada.
- Considerar persistência de tentativas ou salvamento incremental depois de definir identidade, encerramento, política de retomada e retenção dos dados.

## 14. Próximas etapas em ordem de prioridade

| Prioridade | Etapa | Critério para concluir |
| --- | --- | --- |
| P0 | Validar o modo normal em ambiente com webcam e executar o roteiro de quebra de conexão, falha de câmera e recalibração durante a prova. | Evidência nas duas janelas da preparação, pausa, retomada e entrega. |
| P1 | Prototipar a hierarquia da prova e o fluxo de navegação e revisão do participante. | Questões como conteúdo principal, progresso e pendências acessíveis em tamanhos de janela representativos. |
| P1 | Revisar o banco e definir prioridade pedagógica do conteúdo. | Itens revisados, gabaritos conferidos e cobertura definida para a disciplina. |
| P2 | Tornar o supervisor mais claro sobre os requisitos ausentes, a fase da avaliação e a recuperação. | Mensagens acionáveis e critérios de aceite para desconexões, confirmações e nova tentativa. |
| P3 | Projetar persistência, auditoria e identificação se forem requisitos das próximas etapas. | Decisões sobre ciclo de vida, privacidade e retomada antes de ampliar o protocolo. |

## 15. Resumo do Git diff

O diff rastreado contém 48 inserções e 17 exclusões em quatro arquivos. O relatório e a suíte de integração são os dois arquivos novos, ainda fora do índice.

| Caminho | Estado local | Alteração |
| --- | --- | --- |
| `supervisor.py` | Modificado | Configuração de ambiente e aviso do modo de desenvolvimento. |
| `supervisor_server.py` | Modificado | Política de monitoramento central, aplicada a liberação, estado visual, início e entrega. Campo opcional enviado com a prova. |
| `supervisor_protocol.py` | Modificado | Texto compartilhado do aviso. |
| `exam_ui.py` | Modificado | Política e aviso por tentativa, habilitação de controles e limpeza ao encerrar uma tentativa indisponível. |
| `tests/test_exam_flow.py` | Novo, sem staging | Testes de integração do modo de desenvolvimento, restrições normais e reconexão/reinício. |
| `RELATORIO_01_DIAGNOSTICO_AVALIACOES.md` | Novo, sem staging | Diagnóstico, fluxo, decisões, execução e evidências. |

`exam_questions.json`, `requirements.txt`, `app.py`, a captura e a calibração permanecem iguais ao commit inicial. Para inspecionar o conjunto local, use `git diff --stat` para os arquivos já rastreados, `git diff --check` para o diff rastreado e `git status --short --untracked-files=all` para listar também o relatório e a suíte novos.
