# DesktopBuddy

Um companheiro de foco que vive no canto da tela. Clique nele para abrir o painel, iniciar um Pomodoro e acompanhar o tempo.

Esta é a **v2**, em construção. Botões e comandos funcionam sem inteligência artificial, sem internet e sem chaves de API. O agente, com chamada de funções pelo Gemini, é uma segunda forma opcional de usar o Buddy. A versão anterior está na branch `main`.

## Estado atual

| Etapa | Conteúdo | Situação |
|---|---|---|
| 1 | Bonequinho, painel, Pomodoro e ajustes | Pronta |
| 2 | Agente com chamada de função, como segunda forma de usar o Buddy | Pronta, com as funções de foco |
| 3 | GitHub Projects: telas e funções do agente | Pendente |
| 4 | Spotify: busca, controles, playlists e funções do agente | Pendente |
| 5 | Pastas locais, lembretes, resumo do dia, bandeja, atalho global e avisos de distração | Pendente |

## Como usar

Requer Windows e Python 3.11 ou mais recente.

```powershell
python -m venv venv
```

```powershell
.\venv\Scripts\python.exe -m pip install -r requirements.txt
```

```powershell
.\venv\Scripts\pythonw.exe main.py
```

Com `pythonw.exe` o app abre sem janela de terminal. Para ver mensagens de erro, use `python.exe`.

- **Clique** no Buddy para abrir ou fechar o painel (`Esc` também fecha).
- **Arraste** para mudá-lo de lugar. A posição é lembrada.
- **Clique com o botão direito** para o menu rápido e para sair.

Enquanto há um foco em andamento, o tempo fica visível abaixo do Buddy. No último ciclo, o Pomodoro termina junto com o foco, sem uma pausa extra.

## Comandos

| Comando | Efeito |
|---|---|
| `foco` | Foco livre, contando o tempo decorrido |
| `foco 50` | Foco de 50 minutos, com a pausa e os ciclos dos ajustes |
| `foco 50 10 3` | 50 de foco, 10 de pausa, 3 ciclos (`0` ciclos repete sem fim) |
| `pomodoro` | Usa os tempos dos ajustes |
| `pausar`, `continuar`, `parar` | Controla o tempo |
| `status` | Mostra a fase e o tempo |
| `pular`, `+5` | Encerra a fase atual ou acrescenta minutos |
| `limpar` | Apaga a conversa com o agente |
| `config`, `ajuda`, `sair` | Ajustes, lista de comandos, fechar o app |

## Agente

O que não for um comando vai para o agente. Por exemplo: *"quero focar 50 minutos com 10 de descanso, duas vezes"*. Por enquanto, ele usa só as funções de foco: consultar, iniciar, pausar, retomar, parar, pular e estender.

Para ativar, coloque a chave no arquivo `.env`, na raiz do projeto:

```env
GEMINI_API_KEY=sua_chave
```

- O painel mostra cada função executada. **Cancelar** impede as próximas; o que já foi feito continua valendo.
- Botões e comandos continuam funcionando enquanto o agente responde.
- A conversa guarda os últimos 6 pedidos concluídos e é esquecida após 10 minutos sem uso.
- Cada pedido faz no máximo 6 chamadas ao modelo. Um pedido com uma função costuma usar duas, o que conta no limite de uso da sua chave.
- **O que é enviado ao Google:** o texto do pedido, a conversa recente, a descrição das funções e os resultados delas. O agente só roda quando você pede.
- Para desligá-lo, desmarque **Usar o agente (Gemini)** nos ajustes. O modelo e o limite de passos ficam em `agent`, no `config.json`.

## Configuração

Os padrões estão em [`config.json`](config.json). O que você muda pela tela de ajustes é salvo em `%APPDATA%\DesktopBuddy\settings.json` e tem prioridade sobre os padrões.

A seção `github` do `config.json` já aponta para o projeto que será usado na etapa 3. Ela ainda não é lida pelo app.

## Estrutura

```
main.py              ponto de entrada
buddy/
  app.py             liga o cronômetro, as preferências e as janelas
  actions.py         registro das funções do sistema
  focus_actions.py   funções de foco, usadas por botões, comandos e agente
  agent/             laço do agente, Gemini e execução em segundo plano
  pomodoro.py        cronômetro, sem dependência da interface
  commands.py        interpretação local dos comandos
  config.py          config.json e preferências do usuário
  sprites.py         carrega cada GIF uma única vez
  winapi.py          DPI e área útil dos monitores
  ui/                bonequinho, painel, avisos e tema
tests/               testes da lógica
```

## Testes

```powershell
.\venv\Scripts\python.exe -m unittest discover -s tests -t .
```
