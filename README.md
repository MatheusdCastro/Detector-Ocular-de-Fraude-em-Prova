# Detector-Ocular-de-Fraude-em-Prova
Projeto final da disciplina de PDI. Sistema de Rastreamento Ocular para Detecção de Fraude em Provas

## Executar

Com o ambiente virtual ativo e as dependências de `requirements.txt` instaladas,
abra dois terminais na pasta do projeto.

1. No primeiro terminal, execute `python supervisor.py` e clique em **Iniciar servidor**.
2. No segundo terminal, execute `python app.py`. Clique em **Conectar** e em **Ligar câmera**.
3. No participante, clique em **Calibrar tela** e conclua a calibração. O painel
   do supervisor mostra o vídeo, a calibração e as últimas 100 mudanças de olhar.
4. Com o participante conectado, a câmera ligada e a calibração concluída,
   clique em **Liberar prova** no supervisor.
5. No participante, clique em **Iniciar avaliação**, marque uma alternativa por
   questão e clique em **Entregar prova**. O resultado final aparece nas duas telas.

As duas janelas rodam no mesmo computador. O supervisor atende um usuário por
vez em `ws://127.0.0.1:8765`. A câmera local funciona sem o supervisor e pode
ser ligada antes de conectar. Se a conexão falhar, verifique se o servidor foi
iniciado. Durante a avaliação, use **Reconectar** junto do aviso da pausa.

Para demonstrar a avaliação sem câmera ou calibração, inicie o supervisor com
`OCULAR_EXAM_DEV_MODE=1 python supervisor.py` e execute `python app.py` em outro
terminal. As interfaces identificam a sessão de teste e a conexão continua
obrigatória.

## Avaliação simulada

As questões de alternativa única ficam em `exam_questions.json`, lido pelo
supervisor a cada liberação. Use IDs únicos por questão e por alternativa.
O campo `answer_key` associa o ID de cada questão à alternativa correta.
O supervisor envia as questões ao participante pelo WebSocket e usa o gabarito
local para corrigir a entrega. Cada questão vale o mesmo. O participante é
aprovado somente se acertar **mais de 50%** da prova, antes de arredondar o
percentual exibido.

Durante a prova, uma desconexão pausa a avaliação. No modo normal, uma falha de
câmera ou uma recalibração também pausa a interação. Para retomar, restabeleça
as condições da tentativa com as mesmas janelas abertas. As respostas ficam em
memória.

Após uma entrega confirmada, clique em **Preparar nova tentativa** no supervisor
para limpar o resultado e o histórico da sessão, preservando a conexão. Use
**Liberar prova** quando estiver pronto para iniciar a próxima tentativa.
