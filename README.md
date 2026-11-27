# Foi dito na Câmara?

Sistema que verifica se um trecho de áudio foi dito no Plenário da Câmara dos Deputados, comparando o *fingerprint* do áudio enviado com o das gravações públicas das sessões. Método: pares de picos espectrais com *hashing* (Wang, 2003), com uma etapa de segmentação temporal para detectar edições.

A **única entrada é o arquivo de áudio** (MP3, OGG do WhatsApp, M4A ou WAV, até 20 MB e 120 s). Não é preciso informar quem falou nem quando. A saída é um de três vereditos:

| Veredito | Significado | O que o sistema mostra |
|---|---|---|
| **Contido** | O trecho inteiro aparece, de forma contínua, em uma sessão da base. | Sessão, data, horário de origem e orador. |
| **Editado** | Partes do trecho vêm de momentos diferentes, ou há áudio que não é da sessão. | A origem de cada parte e os pontos de corte. |
| **Não encontrado nesta base** | Nada corresponde às sessões indexadas. | A lista de sessões consultadas. **Isso não prova que nunca foi dito.** |

## Fonte dos dados

Gravações do [Arquivo Sonoro da Câmara dos Deputados](https://imagem.camara.leg.br/internet/audio/). Fonte: Câmara dos Deputados. O banco guarda apenas *hashes* e metadados; o áudio não pode ser reconstruído a partir deles, e os MP3 baixados são apagados depois da indexação.

Este é um projeto acadêmico e **não é um serviço oficial da Câmara dos Deputados**.

## Requisitos

- Python 3.11
- Node.js 20 ou mais recente (testado com 23)
- Docker, opcional, para o Postgres local dos testes `pg`
- O `ffmpeg` vem embutido no pacote `imageio-ffmpeg`; não é preciso instalá-lo à parte.

## Instalação

```bash
python -m venv .venv
# Windows (Git Bash): source .venv/Scripts/activate   |   Linux/macOS: source .venv/bin/activate
pip install -e "backend[dev]"

cd frontend
npm install
cd ..

cp .env.example .env
```

O `.env` não é versionado. Para rodar tudo localmente, deixe `INDEX_BACKEND=memory`.

## Reprodução dos resultados

Os comandos abaixo recriam `data/` (não versionado) e os arquivos de `results/` (versionados). Os tempos são aproximados e dependem principalmente da rede, porque o Arquivo Sonoro é consultado com 2 s de intervalo entre requisições.

| Passo | Comando | Tempo aproximado |
|---|---|---|
| 1. Catalogar as sessões deliberativas do Plenário | `audio-id catalog --start 2025-05-01 --end 2025-06-30` | 1–2 min |
| 2. Separar base (8 mais recentes) e fora da base (3 seguintes) | `audio-id assign-splits --base 8 --holdout 3` | segundos |
| 3. Baixar em blocos de 10 min, gerar os *fingerprints* e apagar os MP3 | `audio-id index --split base --max-sessions 8` | algumas horas (≈46 h de áudio) |
| 4. Gerar as 160 consultas de teste e calibração | `python backend/experiments/generate_queries.py --out data/queries --seed 42` | 10–20 min |
| 5. Calibrar os limiares (grade de 448 combinações) | `python backend/experiments/calibrate.py` | alguns minutos |
| 6. Medir acurácia e localização de cortes | `python backend/experiments/run_accuracy.py` | alguns minutos |
| 7. Medir crescimento com 1, 2, 4, 6 e 8 sessões (10 repetições) | `python backend/experiments/run_scaling.py` | 10–20 min |
| 8. Medir DFT × FFT e o tempo de extração | `python backend/experiments/run_fft.py` | 5–10 min |
| 9. Gerar as figuras e os ajustes | `python backend/experiments/plots.py` | segundos |

`results/README.md` descreve cada arquivo gerado. O passo 3 aceita `--max-sessions` menor para quem tem pouco espaço em disco: cada sessão ocupa de 8 a 83 MB de *fingerprints*.

## Como rodar a demo

### Com o índice em memória (padrão)

```bash
audio-id serve               # API em http://127.0.0.1:8000, lê o .env
cd frontend && npm run dev   # tela em http://localhost:5173
```

A API carrega as 8 sessões da base em memória (cerca de 0,5 GB de RAM e 6 s de carga).

### Com Postgres (Supabase ou local)

1. Crie um banco Postgres. No Supabase, use a URL do modo **Session pooler** (porta 5432).
2. No `.env`, defina `INDEX_BACKEND=postgres` e `DATABASE_URL=<sua URL>`.
3. Carregue as sessões que cabem no banco. As três abaixo somam 6,4 milhões de *hashes* e ocupam 355 MB, dentro do plano gratuito do Supabase (0,5 GB):

   ```bash
   audio-id load-postgres --sessions 575866 575804 575810
   ```

   O comando lê a URL do `.env`, cria o esquema e copia sessões, roteiros e *fingerprints*. Rodar de novo substitui as sessões indicadas.
4. Rode `audio-id serve` e `npm run dev` como acima.

Com o banco na nuvem, cada consulta leva de 3 a 9 s; com o banco local, menos de 1 s.

## Estrutura do repositório

```
backend/
  src/audio_id/
    ingestion/     coleta no Arquivo Sonoro (catálogo, roteiro, download em blocos)
    fingerprint/   decodificação, STFT, picos, pares e hashes
    index/         tabela hash em memória e índice em Postgres (schema.sql)
    metadata/      sessões, roteiros e gravações (SQLite e Postgres)
    matching/      votação por deslocamento, segmentação e decisão do veredito
    evaluation/    consultas sintéticas, métricas e ajustes de curva
    api/           FastAPI: POST /api/query e GET /api/coverage
    cli.py         comando audio-id
  experiments/     scripts que geram results/
  tests/
frontend/          tela em React + TypeScript (Vite)
results/           CSVs e figuras dos experimentos
docs/              diagrama da arquitetura (Mermaid)
```

## Testes

```bash
pytest backend                       # unidade e integração (sem rede e sem Postgres)
pytest backend -m network            # testes contra o site da Câmara
pytest backend -m data               # testes com as sessões baixadas em data/
export TEST_DATABASE_URL=postgresql://postgres:audioid@localhost:5432/audioid
pytest backend -m pg                 # testes do índice Postgres
cd frontend && npx vitest run        # testes da tela
```

Para os testes `pg`, suba um Postgres local:

```bash
docker run --name audioid-pg -e POSTGRES_PASSWORD=audioid -e POSTGRES_DB=audioid -p 5432:5432 -d postgres:16
```

## Autores

Carlos Eduardo Cardoso Silva, Gabriel Costa de Miranda, João Pedro Silva da Silva e Yago Patrick Schnorr Pinto.

Projeto da disciplina de Análise de Algoritmos, Centro Universitário do Estado do Pará (CESUPA), Belém, 2026.

## Licença

Apache 2.0. Veja [LICENSE](LICENSE).
