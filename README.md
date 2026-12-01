# DesktopBuddy

Um companheiro de foco que vive no canto da tela. Clique nele para abrir o painel, iniciar um Pomodoro, acompanhar o tempo, cuidar das tarefas de um GitHub Project e controlar o Spotify.

Esta é a **v2**, em construção. Botões e comandos funcionam sem inteligência artificial. O Pomodoro não precisa de internet nem de chaves de API; as tarefas usam o GitHub e a música usa o Spotify. O agente, com chamada de funções pelo Gemini, é uma segunda forma opcional de usar o Buddy. A versão anterior está na branch `main`.

## Estado atual

| Etapa | Conteúdo | Situação |
|---|---|---|
| 1 | Bonequinho, painel, Pomodoro e ajustes | Pronta |
| 2 | Agente com chamada de função, como segunda forma de usar o Buddy | Pronta, com as funções de foco |
| 3 | GitHub Projects: telas e funções do agente | Pronta |
| 4 | Spotify: busca, controles, playlists e funções do agente | Implementada; consultas testadas na conta conectada, reprodução e alterações só com um Spotify simulado |
| 5 | Pastas locais, lembretes, resumo do dia, bandeja, atalho global e avisos de distração | Pendente |

A etapa 5 e outras ideias, além do que ainda falta testar, estão em [ROADMAP.md](ROADMAP.md).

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
| `tarefas`, `atualizar` | Abre a aba de tarefas, busca de novo no GitHub |
| `tarefa: Ligar para o banco` | Cria um rascunho no projeto |
| `musica` | Abre a aba de música |
| `tocar`, `silêncio`, `próxima`, `anterior` | Controla o Spotify (`pausar` é o do cronômetro) |
| `limpar` | Apaga a conversa com o agente |
| `config`, `ajuda`, `sair` | Ajustes, lista de comandos, fechar o app |

## Tarefas (GitHub Projects)

A aba **Tarefas** tem três filtros: **Hoje** (em andamento e prontas), **Backlog** e **Abertas** (todas as não concluídas). A ordem é: em andamento, depois prioridade, data-alvo e título.

| Ação | O que acontece |
|---|---|
| **▶ Iniciar** | Começa o Pomodoro na hora, se não houver um foco ativo, mostra a tarefa e a move para `In progress` |
| **✓ Concluir** | Pede um segundo clique e move para `Done` |
| **+ Criar** | Cria um rascunho em `Backlog`, sem precisar de um repositório |
| **Abrir** | Abre a issue no navegador (rascunhos não têm esse botão) |

O app altera campos do projeto; ele não fecha issues por conta própria. Automações configuradas no projeto podem reagir a uma mudança de status.

### Acesso

Instale o [GitHub CLI](https://cli.github.com/), entre na conta indicada em `github.account` e libere o acesso a Projects:

```powershell
gh auth login
```

```powershell
gh auth refresh -s project
```

O app pede ao `gh` o token dessa conta, mesmo que outra esteja ativa, e o mantém só na memória. Esse token pode ter outras permissões, como acesso a repositórios; o app só faz chamadas relacionadas ao Projects. Para limitar o acesso, defina `DESKTOPBUDDY_GITHUB_TOKEN` no `.env` com um token que tenha apenas o necessário para Projects.

### Cópia local

A rede roda em segundo plano. A última lista é salva em `%APPDATA%\DesktopBuddy\github_cache.json`, **com títulos e descrições em texto simples**. O painel a mostra enquanto atualiza e quando não há conexão. Alterações precisam de internet. A lista é buscada de novo ao abrir a aba se tiver mais de um minuto.

## Música (Spotify)

A aba **Música** mostra o que está tocando e tem controles, volume, ordem aleatória, repetição e busca de músicas, artistas, álbuns e playlists. Também mostra suas playlists, a fila, as músicas recentes, as mais ouvidas e os aparelhos. Nos resultados dá para tocar, pôr na fila, salvar, abrir no Spotify ou escolher a **playlist de foco**.

- **Pausar a música no intervalo** (nos ajustes) pausa no intervalo e, no foco seguinte, retoma só o que o próprio intervalo pausou. Vem desligado.
- Enquanto há música, o Buddy usa as animações com música.
- Sem login, a aba oferece apenas as teclas de mídia do Windows.

### Acesso

Crie um app em [developer.spotify.com](https://developer.spotify.com/dashboard), cadastre o endereço de retorno e preencha o `.env`:

```env
SPOTIPY_CLIENT_ID=seu_client_id
SPOTIPY_CLIENT_SECRET=seu_client_secret
SPOTIPY_REDIRECT_URI=http://127.0.0.1:3000
```

Depois, clique em **Conectar ao Spotify** e autorize no navegador. As permissões pedidas cobrem reprodução, playlists, salvar músicas e histórico de escuta. O token fica em `%APPDATA%\DesktopBuddy\spotify_token.json`; **Desconectar** o apaga. Em modo de desenvolvimento, o Spotify exige que o dono do app tenha Premium e limita a busca a 10 resultados por página. As faixas só aparecem em playlists suas ou colaborativas.

### O agente não recebe conteúdo do Spotify

A [política para desenvolvedores](https://developer.spotify.com/policy) (III.14) proíbe inserir conteúdo do Spotify em modelos de IA. Por isso o agente **age sem ver**:

- ele envia a intenção ("busque jazz", "toque o item 2") e recebe de volta apenas uma confirmação genérica ou o motivo da falha;
- nomes, listas e o que está tocando aparecem só para você, e se referem a itens pela posição na tela;
- ele não consegue comparar ou escolher resultados por conta própria, por exemplo "a mais calma".

Um teste automático confere que nada vindo do Spotify entra na conversa com o modelo. Essa separação é uma medida técnica do projeto, não uma avaliação jurídica. O que **você** digita, inclusive nomes de artistas, é enviado ao Google. A lista na tela não é salva em disco; só o identificador da playlist de foco fica nas preferências.

Criar playlist, adicionar a uma playlist e salvar música pedidos ao agente exigem **Confirmar**. Se a lista mudar depois da pergunta, nada é feito. Controles de reprodução rodam direto.

## Agente

O que não for um comando vai para o agente. Por exemplo: *"quero focar 50 minutos com 10 de descanso, duas vezes"*. Ele também entende pedidos como *"começa minha tarefa mais prioritária com 50 minutos de foco"*.

| Área | Funções |
|---|---|
| Foco | consultar, iniciar Pomodoro ou foco livre, pausar, retomar, parar, pular, estender |
| Tarefas, leitura | atualizar, listar com filtro e busca, ler detalhes |
| Tarefas, escrita | iniciar, concluir, mudar status, prioridade ou data, criar rascunho |
| Música | buscar, tocar, fila, controles, aparelhos, mostrar listas, playlist de foco |
| Música, alterações na conta | criar playlist, adicionar música a ela, salvar música |

**Toda escrita no GitHub pedida ao agente exige o seu clique em Confirmar.** A pergunta é montada pelo app a partir dos dados da tarefa, não pelo modelo. Isso vale mesmo que o texto de uma issue tente dar instruções a ele.

Para ativar, coloque a chave no arquivo `.env`, na raiz do projeto:

```env
GEMINI_API_KEY=sua_chave
```

- O painel mostra cada função executada. **Cancelar** impede as próximas; o que já foi feito continua valendo.
- Botões e comandos continuam funcionando enquanto o agente responde.
- A conversa guarda os últimos 6 pedidos concluídos e é esquecida após 10 minutos sem uso.
- Cada pedido faz no máximo 6 chamadas ao modelo. Um pedido com uma função costuma usar duas, o que conta no limite de uso da sua chave.
- **O que é enviado ao Google:** o texto do pedido, a conversa recente, a descrição das funções e os resultados delas. Quando o agente consulta tarefas, isso inclui títulos, status, prioridades e datas; ao ler os detalhes, também a descrição. O agente só roda quando você pede.
- Para desligá-lo, desmarque **Usar o agente (Gemini)** nos ajustes. O modelo e o limite de passos ficam em `agent`, no `config.json`.

## Configuração

Os padrões estão em [`config.json`](config.json). O que você muda pela tela de ajustes é salvo em `%APPDATA%\DesktopBuddy\settings.json` e tem prioridade sobre os padrões.

A seção `github` define a conta, o número do projeto (o que aparece na URL) e os nomes dos campos e status. Para usar outro projeto, ajuste todos esses nomes ao que existe nele. O projeto precisa pertencer a uma conta pessoal; projetos de organizações ainda não são aceitos.

## Estrutura

```
main.py              ponto de entrada
buddy/
  app.py             liga o cronômetro, as preferências e as janelas
  actions.py         registro das funções do sistema
  focus_actions.py   funções de foco, usadas por botões, comandos e agente
  task_actions.py    funções de tarefas e confirmações
  spotify_actions.py funções de música; separa o que vai ao agente do que vai à tela
  spotify/           login e operações do Spotify
  github/            cliente GraphQL, tarefas e cópia local
  agent/             laço do agente e ligação com o Gemini
  background.py      trabalho de rede fora da thread da interface
  env.py             leitura de chaves no .env
  pomodoro.py        cronômetro, sem dependência da interface
  commands.py        interpretação local dos comandos
  config.py          config.json e preferências do usuário
  sprites.py         carrega cada GIF uma única vez
  winapi.py          DPI e área útil dos monitores
  ui/                bonequinho, painel, abas, avisos e tema
tests/               testes da lógica
```

## Testes

```powershell
.\venv\Scripts\python.exe -m unittest discover -s tests -t .
```
