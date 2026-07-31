# Base de dados — Brasileirão Série A

Coleta automática de estatísticas de jogo a partir da API interna do Sofascore.
Roda sozinho no GitHub Actions, guarda tudo em CSV neste repositório.

## Como colocar de pé

1. Crie um repositório **público** no GitHub e suba estes arquivos.
2. Em `Settings → Actions → General → Workflow permissions`, marque **Read and write permissions**. Sem isso o commit automático falha.
3. Vá na aba `Actions`, escolha o workflow `coleta` e clique em **Run workflow** para a primeira carga. A temporada inteira leva 40–60 minutos por causa das pausas entre requisições.
4. A partir daí ele roda sozinho todo dia às 03:00 de Brasília e só baixa jogo novo.

**Rode uma vez na sua máquina antes de subir.** Se o IP do runner do GitHub for bloqueado, você descobre isso com o script já testado e sabe que o problema é o IP, não o código.

```bash
pip install -r requirements.txt
python scraper.py --rodadas 1 2 3
```

## Os arquivos

| Arquivo | Um registro por |
|---|---|
| `data/partidas.csv` | jogo — placar, placar do 1º tempo, árbitro, estádio |
| `data/time_jogo.csv` | estatística de time **por período** (`ALL`, `1ST`, `2ND`) |
| `data/jogador_jogo.csv` | jogador em cada jogo — chutes, faltas, minutos, rating |
| `data/eventos.csv` | incidente — gol, cartão, substituição, com o minuto |

## Consultas prontas

```bash
python analise.py chutes "Pedro"              # últimos 10 jogos, com odd justa por linha
python analise.py chutes "Pedro" --n 20
python analise.py escanteios --periodo 1ST    # escanteios por time no 1º tempo
python analise.py arbitros --min-jogos 10     # média de amarelos por árbitro
python analise.py cartoes "Ramon Abatti"      # jogo a jogo de um árbitro
```

A saída de `chutes` e `cartoes` inclui a **odd justa** de cada linha — é o número que você compara com a odd da casa. Se a casa paga acima da odd justa, existe valor; se paga abaixo, não existe. Só lembre que sua odd justa vem de uma amostra pequena e a da casa vem de um modelo com muito mais dado.

## Limites que você precisa conhecer

- A API do Sofascore **não é documentada nem oficialmente aberta**. Pode mudar sem aviso e quebrar o scraper. Tecnicamente, contraria os termos de uso deles — para uso pessoal e volume baixo, é o que é.
- Ritmo de requisição está em 1,5–3s. **Não diminua.** É o que mantém o scraper vivo.
- GitHub desativa workflow agendado após 60 dias sem atividade no repositório. O commit automático costuma segurar; se cair, é só entrar na aba Actions e reativar.
- Amostra de árbitro no Brasileirão é de 15–25 jogos por temporada. Média é instável nesse volume — olhe a mediana junto e acumule temporadas.

## O que falta para virar operação de verdade

Este repositório resolve o dado histórico. Ele **não** resolve as duas coisas que separam operação de palpite:

1. **Histórico de odds.** Sem registrar a odd no momento da entrada e a odd de fechamento, não dá para saber se seu modelo funciona. Resultado de 50 apostas não diz nada; bater a linha de fechamento consistentemente diz tudo.
2. **Log de apostas.** Data, mercado, linha, odd, stake, resultado. Sem feedback loop não existe correção de rota.

Enquanto essas duas tabelas não existirem, trate qualquer sequência boa ou ruim como ruído.
