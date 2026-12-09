# Evolução do sistema de avaliações Ocular

## 1. Resumo executivo

O participante passou a responder uma questão por vez, com navegação numerada, progresso de respostas, confirmação de entrega e resultado acadêmico. A questão ocupa cerca de 75% da área horizontal em uma janela ampla. A prévia da câmera, a conexão, o monitoramento e os controles de entrega ficam no painel auxiliar. Em janelas estreitas, os painéis são empilhados com a questão primeiro.

A prova padrão tem 15 questões de Processamento Digital de Imagens e Visão Computacional. O supervisor acompanha a quantidade de respostas e corrige a prova com o gabarito local. A aprovação continua a exigir aproveitamento estritamente superior a 50%. Eventos de olhar aparecem no painel de monitoramento e não interferem na nota.

A suíte executada terminou com nove testes aprovados. As capturas foram feitas em modo de desenvolvimento com o Qt offscreen. A validação com webcam física ficou pendente.

## 2. Estado inicial

O trabalho começou na branch `feature/exam-improvements`, com HEAD `6f1dbf384242f1167e22819ee243f3dcb761b02a`. O upstream local era `origin/feature/exam-improvements`. Quatro arquivos rastreados já tinham mudanças locais da etapa 1 (`exam_ui.py`, `supervisor.py`, `supervisor_protocol.py` e `supervisor_server.py`), totalizando 48 inserções e 17 exclusões. O relatório anterior e a suíte `tests/test_exam_flow.py` estavam fora do índice. Os três testes iniciais passaram antes da implementação.

O [diagnóstico anterior](RELATORIO_01_DIAGNOSTICO_AVALIACOES.md) registrou a câmera no painel principal, três questões de lógica em uma lista única e ausência de indicadores de respostas. O modo de desenvolvimento já permitia entregar sem câmera e calibração. Essa política, a retomada via `attempt_id` e a validação de respostas completas serviram de base para a etapa 2.

## 3. Alterações de interface

| Estado | Participante | Supervisor |
| --- | --- | --- |
| Antes da liberação | Câmera em destaque e controles de conexão, câmera e calibração disponíveis. | Transmissão em destaque, situação da prova e ação de liberação. |
| Liberada | Título, descrição, instruções, quantidade de questões, critério de aprovação e início após a confirmação de recebimento. | Total da prova, contagem inicial, percentual e entrega aguardada. |
| Em andamento | Uma questão por vez, alternativas exclusivas com quebra de linha, anterior/próxima e acesso por número. O painel lateral marca com ✓ as respondidas e com contorno a questão atual. | Atualização da quantidade respondida e pendente, percentual e situação da prova. Câmera e eventos continuam em área própria. |
| Entrega | O botão habilita com todas as questões respondidas. A confirmação mostra as duas contagens. **Revisar** é a opção padrão e permite voltar à prova. | O servidor confirma a entrega somente depois de verificar a tentativa, o monitoramento aplicável e todas as respostas. |
| Resultado | Resumo com situação, aproveitamento, total, acertos e erros. As questões e as ações de edição ficam indisponíveis. | Situação entregue, 100% das questões respondidas e resultado acadêmico. O histórico de olhar continua no painel de monitoramento. |

A barra progride quando uma questão passa a ter resposta. Navegar, voltar ou trocar uma alternativa mantém a contagem. A prova preserva a seleção e a questão atual na janela do participante durante pausas e reconexões. Como a regra existente exige todas as respostas, uma entrega aceita tem zero questões não respondidas.

## 4. Arquivos, funções e decisões arquiteturais

| Arquivo | Pontos relevantes |
| --- | --- |
| [app.py](app.py) | `_build_ui` reúne os componentes da preparação e da área auxiliar. `_update_exam_layout` reaproveita os mesmos widgets de câmera e monitoramento ao mudar de etapa e altera a proporção dos painéis. `_reveal_question` traz o enunciado para a área visível quando a navegação muda de posição. `_update_monitor_summary` mostra estados já observados. |
| [exam_ui.py](exam_ui.py) | `ExamCard._show_exam` monta páginas a partir do banco. `_show_question` alterna a visibilidade sem recriar as páginas. Cada `QButtonGroup` guarda sua seleção exclusiva. `_answers` extrai as escolhas, `_refresh` aplica as regras de interação e `_submit` confirma a entrega e revalida a tentativa após o diálogo. `_publish_progress` envia somente a contagem. `ExamOption` combina botão marcável, foco nativo e texto com quebra. |
| [ocular_ui.py](ocular_ui.py) | `Workspace.set_panels` e `_arrange_panels` reapresentam os mesmos widgets conforme o viewport. `VideoLabel.set_compact` reduz a altura da prévia durante a prova. `_fit_frame` mantém a escala proporcional. O tema escuro ganhou estilos para escolha, foco, progresso e confirmação. |
| [supervisor.py](supervisor.py) | `_build_ui` cria uma área acadêmica separada dos eventos. `_update_exam_progress` usa os totais do servidor e informa a entrega. `_update_result` mantém o formato acadêmico compartilhado. |
| [supervisor_server.py](supervisor_server.py) | `release_exam` lê o banco, conserva o gabarito e gera o conteúdo público. `_receive_message` usa a máquina de estados existente e encaminha contagens a `_receive_exam_progress`. O sinal `exam_progress_changed` atualiza a interface somente quando há mudança relevante. |
| [supervisor_protocol.py](supervisor_protocol.py) | `public_exam` seleciona explicitamente campos públicos, inclusive dentro de questões e opções. `EXAM_PASS_RULE` descreve o critério na preparação. `valid_answers` e `format_exam_result` mantêm validação e aprovação originais. |
| [exam_questions.json](exam_questions.json) | Novo banco de 15 questões. Os metadados pedagógicos são locais ao supervisor. |
| [tests/test_exam_flow.py](tests/test_exam_flow.py) | Mantém as três regressões da etapa 1 com o [banco de teste de três questões](tests/fixtures/exam_three_questions.json). Acrescenta integração do novo banco, da navegação, do progresso, do vídeo sintético e do redimensionamento, além do teste do limite de aprovação. |

A implementação preserva os dois processos Qt, as transições da tentativa e o WebSocket. O estado de resposta fica nos grupos de seleção da janela aberta. O supervisor conserva apenas a contagem antes da entrega e recebe o mapa de escolhas quando o participante confirma. Essa divisão permite acompanhar a prova sem transmitir opções marcadas a cada interação. Não houve alteração nos algoritmos de captura, detecção facial, rastreamento ocular ou calibração, nem dependências novas. Em `app.py`, os ganchos adicionados à câmera atualizam apenas o resumo de interface.

## 5. Evolução do protocolo WebSocket

### Progresso do participante para o supervisor

~~~json
{"type": "exam_progress", "attempt_id": "<id-da-tentativa>", "answered": 5}
~~~

- O participante envia o total respondido quando a quantidade muda e o reapresenta quando recebe a confirmação do estado `started`, incluindo a retomada.
- O supervisor aceita um inteiro de zero até o total de questões, vinculado ao socket e à tentativa atuais. A fase precisa ser `started` e o monitoramento precisa autorizar a interação conforme o modo da sessão. Booleanos, valores fora da faixa, IDs diferentes e contagens repetidas são ignorados.
- O total é derivado do banco carregado no servidor. O progresso é informativo. A confirmação da entrega depende de `exam_submitted` com o mapa completo de escolhas válidas. Depois da correção, a contagem final vem da prova entregue.
- `exam_progress` é opcional e não requer confirmação própria. Um supervisor anterior ignora a mensagem desconhecida. Com um participante anterior, o supervisor novo não recebe contagens durante a prova e o acompanhamento fica no valor inicial até a entrega. As combinações de versões foram avaliadas por leitura do código.
- `exam_released` preserva `attempt_id`, `exam` e `exam_dev_mode` opcional. `description` e `instructions` são opcionais. Bancos com a estrutura anterior recebem textos padrão no participante novo.
- `exam_received`, `exam_started`, `exam_state`, `exam_resume`, `exam_unavailable`, `exam_submitted` e `exam_submission_ack` mantêm o contrato. O JSON de progresso e o JPEG usam o mesmo socket com seus tipos de mensagem próprios. A política anterior de descarte de quadros quando há fila de saída continua em vigor.

A projeção pública transmite apenas ID, título, textos introdutórios e questões com enunciado e alternativas. `answer_key`, `topic` e `difficulty` ficam no documento local. O resultado devolve os totais de acertos e questões, sem indicar o gabarito.

## 6. Banco de questões

O arquivo contém uma prova `pdi-vc-01`. Os IDs das questões vão de `pdi-01` a `pdi-15`. Cada questão tem `type` igual a `single_choice`, enunciado, quatro opções identificadas por `a`–`d` e uma entrada correspondente em `answer_key`. Os campos `description` e `instructions` descrevem o fluxo. `topic` e `difficulty` organizam o conteúdo. Os gabaritos distribuem-se em quatro respostas A, quatro B, três C e quatro D.

| Faixa | Conteúdos |
| --- | --- |
| 1–5 | Representação, pixels e resolução, amostragem e quantização, HSV e histogramas. |
| 6–10 | Equalização global, filtro de média, ruído sal e pimenta, Sobel e segmentação semântica. |
| 11–15 | Morfologia, limiarização adaptativa, pontos faciais, rastreamento ocular e medição de defeitos por máscaras. |

As questões alternam fundamentos, interpretação e aplicação. O banco fixa a ordem para reproduzir as tentativas. A quantidade de itens deriva do JSON recebido, como mostram os testes com três e 15 questões. A estrutura original continua válida.

## 7. Comparação visual e capturas

Na etapa 1, a câmera ocupava o painel maior durante a avaliação e as três questões apareciam em sequência na coluna lateral. Na etapa 2, o caderno ocupa o painel maior e a barra representa resolução. O supervisor ganhou contagem e percentual sem retirar a transmissão do seu painel principal.

A tabela compara a largura dos painéis do participante em fase ativa. As medidas são em pixels lógicos. Os números anteriores são do modo normal medido na etapa 1. Os atuais foram medidos no modo de desenvolvimento com as duas janelas abertas.

| Janela | Prova antes | Prova / lateral agora | Arranjo atual |
| --- | ---: | ---: | --- |
| 1180 × 760 | 442 | 828 / 276 | Lado a lado |
| 1024 × 768 | 379 | 711 / 237 | Lado a lado |
| 820 × 600 | 298 | 547 / 197 | Lado a lado |
| 800 × 600 | 740 | 740 / 740 | Empilhado, questão primeiro |
| 360 × 440 | 300 | 300 / 300 | Empilhado, questão primeiro |

O viewport desconta a barra de rolagem. Por isso, na janela de 800 px o conteúdo disponível tinha 788 px e os painéis ficaram empilhados. Os painéis de ambas as janelas couberam horizontalmente em todos esses tamanhos. Em 360 px, a rolagem vertical é necessária. Foi verificada a altura de texto das 60 alternativas, uma questão por vez, nessa largura.

### Etapa 1

- [Participante com a lista de questões](docs/avaliacao-capturas/ocular-etapa-1-participante.png)
- [Supervisor antes dos indicadores de progresso](docs/avaliacao-capturas/ocular-etapa-1-supervisor.png)

### Etapa 2

- [Monitoramento e conexão antes da liberação](docs/avaliacao-capturas/participante-01-monitoramento.png)
- [Preparação com título, instruções e critério](docs/avaliacao-capturas/participante-02-liberada.png)
- [Janela estreita de 360 × 640](docs/avaliacao-capturas/participante-04-janela-estreita.png)
- [Confirmação da entrega](docs/avaliacao-capturas/participante-05-confirmacao.png)
- [Resultado no participante](docs/avaliacao-capturas/participante-06-resultado.png)
- [Progresso no supervisor](docs/avaliacao-capturas/supervisor-01-progresso.png)
- [Entrega e resultado no supervisor](docs/avaliacao-capturas/supervisor-02-entrega.png)

![Participante em andamento com 5 de 15 questões respondidas e alternativa B selecionada](docs/avaliacao-capturas/participante-03-em-andamento.png)

As imagens são capturas dos widgets Qt pelo método `grab()`, com câmera desligada e as duas aplicações usando o modo de desenvolvimento. A janela estreita é uma captura da primeira área visível de uma página com rolagem.

## 8. Resultados dos testes

A suíte usou widgets Qt reais e WebSocket local em porta efêmera. Os cenários de monitoramento normal controlaram os estados pela API para reproduzir pausas sem webcam. O JPEG do teste de transporte foi codificado e transmitido pela aplicação a partir de um quadro sintético.

| Cenários solicitados | Validação realizada |
| --- | --- |
| 1–2. Liberação, início e 15 questões | A prova de PDI foi liberada, recebida e iniciada. O teste inspecionou os 15 itens e as quatro alternativas de cada um. |
| 3–6. Anterior/próxima, acesso direto, seleção, alteração e persistência | Foram acionados anterior, próxima e botões numerados. A alteração por teclado com Espaço foi verificada. Voltar à primeira questão manteve a alternativa marcada. |
| 7–8. Progresso nas duas janelas | Navegar manteve zero. Marcar e editar a primeira questão manteve uma resposta. A contagem e o total foram conferidos no supervisor e chegaram a 15. Mensagens com contagem inválida ou ID divergente não mudaram os indicadores. |
| 9. Entrega com pendências | O botão permaneceu desabilitado e o servidor rejeitou um mapa incompleto. O diálogo exibiu respondidas e pendentes e permitiu cancelar antes da entrega válida. |
| 10–11. Correção, resultado e bloqueio após a entrega | O cenário da prova de 15 questões confirmou 4 acertos, 11 erros e 26,67%, com reprovação em ambas as janelas. Os controles ficaram indisponíveis. O teste unitário confirmou reprovação em exatamente 50%. As capturas também registraram uma tentativa aprovada com 11 de 15. |
| 12–14. Desconexão, desenvolvimento e modo normal | Os três cenários da etapa 1 continuaram passando com o banco de três questões. A mesma janela reteve escolhas e progresso após desconexão. Reiniciar o servidor invalidou a tentativa. O modo normal manteve as travas internas de liberação, início e entrega. |
| 15. Quantidades diferentes | Fluxos completos com 3 e 15 questões. Os totais do navegador e do servidor são derivados das questões recebidas. |
| 16. Redimensionamento | As duas janelas foram testadas em 1180 × 760, 820 × 600 e 360 × 440. A medição adicional cobriu 1024 × 768 e 800 × 600. A prévia compacta manteve proporção 4:3 para quadro sintético e o viewport comportou os textos. |
| 17. Gabarito | A mensagem `exam_released` foi interceptada no cliente de teste. Foram verificados os campos exatos permitidos na prova, nas questões e nas opções. O gabarito não estava no payload. |

### Falhas encontradas e resolvidas

- Antes da implementação, os testes novos detectaram o banco de três questões, a ausência dos controles de navegação e a câmera como painel principal. As três regressões da etapa 1 já passavam.
- Durante a implementação, uma checagem detectou três pixels de corte na largura mínima do supervisor. A quebra de linha no cabeçalho resolveu o excesso. Os testes passaram após a correção.
- O teste de vídeo inicialmente publicou o quadro enquanto a mensagem de progresso ainda estava na fila. O cliente descarta quadros nesse caso. A execução final confirmou progresso e JPEG no mesmo socket respeitando essa política.
- A suíte emitiu avisos do plugin offscreen sobre propagação de tamanhos. Os nove testes, `pip check` e `git diff --check` encerraram com sucesso.

### Inspeção estática e limites do ambiente

A interoperabilidade entre binários de revisões diferentes, a separação do gabarito no empacotamento e a conservação dos algoritmos de monitoramento foram analisadas por inspeção. O ambiente não tinha `/dev/video*`. Captura física, calibração real, qualidade da detecção, taxa de quadros sob carga contínua e validação visual em outras plataformas, fontes ou escalas permanecem sem teste nesta etapa.

## 9. Problemas, limitações e possíveis regressões

- Respostas e tentativa continuam em memória. Fechar o participante perde o trabalho local. Reiniciar o servidor elimina a tentativa. A retomada testada mantém ambos os processos abertos e reconecta a janela do participante.
- A contagem é declarada pelo participante. O servidor verifica valores, estado e vínculo, mas só conhece as alternativas na entrega. O progresso serve para acompanhamento, enquanto a correção é autoritativa.
- O gabarito permanece no arquivo lido pelo supervisor. Uma instalação que entregue o mesmo diretório de código ao participante disponibiliza o arquivo por meio do sistema de arquivos. Para separar as funções em máquinas distintas, o empacotamento do participante deve excluir o banco com gabarito e o servidor precisa de uma configuração de rede apropriada.
- Em resoluções estreitas, câmera, reconexão, navegação direta e entrega ficam abaixo da questão. A guia numerada e os controles continuam disponíveis por rolagem e teclado. Uma prova muito extensa aumenta a altura da grade.
- Fontes e escalas diferentes podem mudar o ponto de empilhamento e a altura do texto. É necessário testar em um desktop representativo. O indicador de monitoramento pode justificar verificação humana, mas um desvio do olhar isolado não estabelece fraude.

## 10. Próxima etapa

1. Executar uma rodada presencial com webcam, incluindo pausas por recalibração, desconexão e retomada durante a prova. Observar responsividade quando vídeo e atualização de progresso coincidirem.
2. Fazer uma revisão pedagógica com docentes de PDI e testar a navegação com usuários em tela estreita e teclado.
3. Definir persistência de respostas, política de recuperação de tentativa, distribuição segura do banco e retenção dos eventos antes de ampliar o uso para máquinas distintas.

## 11. Comandos de execução

Na raiz do repositório, com Bash e Python 3.12. Se `.venv` já estiver configurado, pule a instalação.

~~~bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
~~~

**Modo normal**

~~~bash
# Terminal do supervisor
env -u OCULAR_EXAM_DEV_MODE .venv/bin/python supervisor.py

# Terminal do participante
.venv/bin/python app.py
~~~

Clique em **Iniciar servidor** no supervisor. No participante, clique em **Conectar**, **Ligar câmera** e **Calibrar tela**. Depois de concluir a calibração com a câmera ativa, libere a prova pelo supervisor.

**Modo de desenvolvimento**

~~~bash
# Terminal do supervisor
OCULAR_EXAM_DEV_MODE=1 .venv/bin/python supervisor.py

# Terminal do participante
.venv/bin/python app.py
~~~

Inicie o servidor, conecte o participante e libere a prova. Use **Iniciar avaliação**, responda às questões e confirme a entrega. As duas janelas exibem o aviso de desenvolvimento. Para uma nova tentativa, pare e reinicie o servidor pelo painel e reconecte o participante.

**Testes**

~~~bash
QT_QPA_PLATFORM=offscreen .venv/bin/python -m unittest discover -s tests -v
.venv/bin/python -m pip check
git diff --check
~~~

## 12. Resumo do Git diff

O diff rastreado em relação ao HEAD inclui as duas etapas, já que a primeira chegou a esta etapa como alterações locais. São sete arquivos rastreados alterados, com 922 inserções e 129 exclusões. O relatório anterior permanece presente. Também ficam fora do índice o relatório desta etapa, a suíte atualizada, o banco de três questões usado nos testes e as dez capturas.

| Grupo | Arquivos |
| --- | --- |
| Interface e ciclo de avaliação | `app.py`, `exam_ui.py`, `ocular_ui.py`, `supervisor.py` |
| Servidor, mensagens e banco | `supervisor_server.py`, `supervisor_protocol.py`, `exam_questions.json` |
| Testes e evidências | `tests/test_exam_flow.py`, `tests/fixtures/exam_three_questions.json`, `docs/avaliacao-capturas/` |
| Relatórios | `RELATORIO_01_DIAGNOSTICO_AVALIACOES.md`, `RELATORIO_02_EVOLUCAO_AVALIACOES.md` |

O trabalho permaneceu na branch `feature/exam-improvements`. Não houve commit, push, merge, troca de branch ou alteração no índice.
