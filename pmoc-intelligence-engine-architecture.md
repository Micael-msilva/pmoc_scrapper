# PMOC Intelligence Engine
## Documento de Arquitetura — v2.0

> **Contexto de decisão:** Sistema solo, escopo inicial Foz do Iguaçu, objetivo de gerar leads reais o mais rápido possível com uma base que escale sem reescrever.

---

## 1. Objetivo do Sistema

Identificar automaticamente estabelecimentos com **alta probabilidade de não possuir PMOC** ou que foram **notificados pela Vigilância Sanitária nos últimos 30 dias**, transformando dados públicos em leads comerciais priorizados.

O produto final para o usuário é uma **lista rankeada de leads com score explicado** — não um dashboard, não um relatório. Um lead acionável.

---

## 2. Decisão Arquitetural Principal: Monólito Modular

### Por que NÃO microserviços agora

O documento anterior propunha 5 serviços separados. Para um dev solo em escopo local, isso é **overengineering que vai te travar**:

| Problema | Impacto Real |
|---|---|
| 5 Dockerfiles, 5 requirements.txt | Overhead de manutenção alto |
| Comunicação entre serviços (HTTP/fila) | Complexidade sem ganho nenhum agora |
| Deploy e debug distribuído | Horas perdidas sem necessidade |
| Sem ganho de escala para Foz do Iguaçu | Volume não justifica |

### O que vamos construir

Um **monólito modular**: um único processo Python, com módulos internos bem separados por responsabilidade. Quando (e se) precisar escalar, cada módulo vira um serviço independente sem reescrever lógica.

```
pmoc-engine/
├── app/
│   ├── collectors/       ← coleta de dados externos
│   ├── normalizers/      ← limpeza, dedup, fuzzy match
│   ├── signals/          ← detecção de eventos/sinais
│   ├── scoring/          ← motor de score e ranking
│   ├── exporters/        ← geração de leads (TXT, CSV, futuramente outros)
│   ├── scheduler/        ← orquestração do pipeline (cron/APScheduler)
│   ├── db/               ← models SQLAlchemy + migrations Alembic
│   ├── config/           ← settings, variáveis de ambiente
│   └── main.py           ← entrypoint
│
├── tests/
│   ├── unit/
│   └── integration/
│
├── alembic/
├── docker-compose.yml
├── Dockerfile
├── requirements.txt
├── .env.example
└── README.md
```

**Regra de ouro:** módulos se comunicam via funções Python e banco de dados — não via HTTP. Quando virar microserviço, a fronteira já está definida.

---

## 3. Pipeline de Processamento

```
[FONTES EXTERNAS]
       │
       ▼
  [COLLECTORS]          ← scraping Google Maps, VigilanciaSanitaria-PR,
       │                   BrasilAPI/ReceitaWS, Diário Oficial
       ▼
[RAW STORAGE - DB]      ← salva tudo sem processar (raw_establishments,
       │                   raw_reviews, raw_official_mentions)
       ▼
  [NORMALIZERS]         ← limpa, padroniza CNPJ/CNAE, fuzzy match de nomes
       │
       ▼
[SIGNAL DETECTOR]       ← analisa dados normalizados, gera sinais com peso
       │
       ▼
 [SCORING ENGINE]       ← soma pesos, calcula score 0-100, classifica risco
       │
       ▼
   [EXPORTER]           ← gera TXT/CSV de leads rankeados com explicação
       │
       ▼
  [LEADS OUTPUT]        ← arquivo + (futuro) Telegram/dashboard
```

**Ponto crítico:** nunca misturar coleta com processamento no mesmo passo. Se o scraping falhar, os dados já coletados devem estar seguros no banco.

---

## 4. Stack Tecnológica — Decisões Fundamentadas

### Backend
| Tecnologia | Versão | Motivo |
|---|---|---|
| Python | 3.12+ | Ecossistema de scraping + data + AI sem competidor |
| FastAPI | latest | API futura para dashboard; não é prioridade agora |
| SQLAlchemy | 2.x | ORM com suporte a async, tipagem, migrations |
| Alembic | latest | Migrations versionadas — sem isso você perde rastreabilidade do schema |
| Pydantic v2 | latest | Validação de dados na entrada de cada coletor |

### Banco de Dados
**PostgreSQL** — único banco, sem exceções na Fase 1.

Motivo: dados relacionais (estabelecimento → signals → scores) com histórico temporal. PostgreSQL suporta JSON para dados semi-estruturados quando precisar, tem full-text search nativo para os textos das reviews e notificações, e não tem custo de aprendizado adicional.

Não usar SQLite: sem suporte adequado a concorrência quando o scheduler rodar múltiplos jobs.

### Coleta
| Tecnologia | Uso |
|---|---|
| `httpx` | HTTP assíncrono (substitui `requests` com suporte a async) |
| `BeautifulSoup4` | Parse de HTML estático |
| `Playwright` | Sites com JavaScript obrigatório (substitui Selenium — mais estável, melhor API) |
| `tenacity` | Retry automático com backoff exponencial |

> **Remova Selenium do stack.** Playwright faz tudo que Selenium faz, com API mais moderna e modo headless mais estável.

### Processamento
| Tecnologia | Uso |
|---|---|
| `rapidfuzz` | Fuzzy matching de nomes de estabelecimentos |
| `unidecode` | Normalização de caracteres (acentos → ASCII para comparação) |
| `pandas` | Apenas para transformações em batch; não como ORM |

### Agendamento
`APScheduler` no lugar de cron puro.

Motivo: cron exige acesso ao sistema operacional, não tem observabilidade, não tem retry. APScheduler roda dentro do processo Python, tem logs, e suporta múltiplos schedules com configuração por código. Quando escalar, migra para Celery sem mudar a lógica dos jobs.

### Logs
`structlog` — logs estruturados em JSON desde o início. Quando (não se) você precisar depurar um scraping que falhou às 3h da manhã, vai agradecer ter logs com campos pesquisáveis.

---

## 5. Modelo de Dados

### Filosofia
- **Nunca sobrescrever dados coletados** — apenas adicionar.
- **Separar raw de processed** — o que foi coletado e o que foi interpretado são coisas diferentes.
- **Score é histórico** — cada execução do scoring gera um novo registro.

### Schema

```sql
-- Tabela central: um registro por estabelecimento real (pós-dedup)
CREATE TABLE establishments (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    nome            TEXT NOT NULL,
    nome_normalizado TEXT NOT NULL,         -- lowercase, sem acento, sem LTDA/ME
    cnpj            VARCHAR(18) UNIQUE,
    cnae_principal  VARCHAR(10),
    categoria       TEXT,                   -- ex: "hotel", "clinica", "academia"
    telefone        TEXT,
    site            TEXT,
    logradouro      TEXT,
    bairro          TEXT,
    cidade          TEXT NOT NULL,
    estado          CHAR(2) NOT NULL DEFAULT 'PR',
    cep             VARCHAR(9),
    latitude        NUMERIC(10, 7),
    longitude       NUMERIC(10, 7),
    google_place_id TEXT UNIQUE,
    fonte_origem    TEXT,                   -- "google_maps", "receita_federal", etc
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Reviews e textos públicos coletados
CREATE TABLE reviews (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    establishment_id    UUID NOT NULL REFERENCES establishments(id),
    fonte               TEXT NOT NULL,      -- "google_maps", "tripadvisor"
    nota                NUMERIC(3,1),        -- 4.2, 3.0, etc
    texto               TEXT,
    autor               TEXT,
    data_review         DATE,
    raw_data            JSONB,              -- dado original completo
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Menções em fontes oficiais (Diário Oficial, VISA, etc)
CREATE TABLE official_mentions (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    establishment_id    UUID NOT NULL REFERENCES establishments(id),
    fonte               TEXT NOT NULL,      -- "diario_oficial_pr", "visa_foz"
    tipo                TEXT NOT NULL,      -- "notificacao", "autuacao", "embargo"
    texto               TEXT,
    url_referencia      TEXT,
    data_publicacao     DATE,
    raw_data            JSONB,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Sinais detectados — um por evidência encontrada
CREATE TABLE signals (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    establishment_id    UUID NOT NULL REFERENCES establishments(id),
    tipo                TEXT NOT NULL,      -- "review_negativa_climatizacao", "cnae_saude", "notificacao_visa"
    descricao           TEXT,               -- texto humanizado para explicação do score
    valor               TEXT,               -- o trecho exato que gerou o sinal
    peso                INTEGER NOT NULL,   -- o peso desse sinal no score
    fonte               TEXT NOT NULL,
    confianca           NUMERIC(4,3),       -- 0.0 a 1.0 — certeza do sinal
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Histórico de scores — nunca deletar, nunca sobrescrever
CREATE TABLE scores (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    establishment_id    UUID NOT NULL REFERENCES establishments(id),
    score               INTEGER NOT NULL CHECK (score BETWEEN 0 AND 100),
    nivel_risco         TEXT NOT NULL,      -- "baixo", "moderado", "alto", "critico"
    score_breakdown     JSONB NOT NULL,     -- {"cnae_saude": 25, "review_mofo": 15, ...}
    explicacao          TEXT NOT NULL,      -- texto humanizado completo
    versao_regras       TEXT NOT NULL,      -- "v1.0.0" — rastrear qual versão gerou o score
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Notificações/leads exportados
CREATE TABLE lead_exports (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    establishment_id    UUID NOT NULL REFERENCES establishments(id),
    score_id            UUID NOT NULL REFERENCES scores(id),
    canal               TEXT NOT NULL,      -- "txt", "csv", "telegram"
    status              TEXT NOT NULL,      -- "exportado", "enviado", "erro"
    exported_at         TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
```

**Índices críticos:**
```sql
CREATE INDEX idx_establishments_cnpj ON establishments(cnpj);
CREATE INDEX idx_establishments_cidade ON establishments(cidade);
CREATE INDEX idx_signals_establishment ON signals(establishment_id);
CREATE INDEX idx_scores_establishment_created ON scores(establishment_id, created_at DESC);
CREATE INDEX idx_reviews_establishment ON reviews(establishment_id);
-- Full-text search em reviews (usado pelo detector de sinais)
CREATE INDEX idx_reviews_texto_fts ON reviews USING gin(to_tsvector('portuguese', texto));
```

---

## 6. Motor de Sinais

### Conceito
Um **sinal** é qualquer evidência pública que aumenta ou diminui a probabilidade de um estabelecimento precisar de PMOC. Sinais têm peso, fonte e confiança.

### Catálogo de Sinais v1.0

| Tipo de Sinal | Peso | Fonte | Lógica de Detecção |
|---|---|---|---|
| `cnae_saude` | +25 | ReceitaWS | CNAE começa com 86, 87 (saúde humana) |
| `cnae_hospedagem` | +20 | ReceitaWS | CNAE 5510 (hotéis), 5590 |
| `cnae_educacao` | +15 | ReceitaWS | CNAE 85xx (educação) |
| `review_climatizacao_negativa` | +15 | Google Maps | Keywords: mofo, abafado, cheiro ruim, calor, ar condicionado |
| `notificacao_visa_30d` | +40 | VISA/Diário Oficial | Menção nos últimos 30 dias |
| `ausencia_evidencia_pmoc` | +30 | Todos | Nenhuma menção a PMOC no site/redes |
| `regiao_turistica` | +10 | Config | Bairros: Centro, Vila A, Porto Meira, Cataratas |
| `estabelecimento_grande` | +10 | Google Maps | +50 reviews OU menção a "andares", "unidades" |
| `notificacao_visa_historica` | +20 | Diário Oficial | Menção há mais de 30 dias |
| `evidencia_pmoc_encontrada` | -40 | Site/redes | Menção explícita a PMOC no site do estabelecimento |

### Exemplo de Execução

```
Estabelecimento: Hotel das Cataratas Ltda

Sinais detectados:
  ✓ cnae_hospedagem          (+20) — CNAE 5510-8/01
  ✓ review_climatizacao      (+15) — "ar condicionado com cheiro de mofo"
  ✓ notificacao_visa_30d     (+40) — Diário Oficial 12/06/2025
  ✓ regiao_turistica         (+10) — bairro: Vila Yolanda
  ✓ ausencia_evidencia_pmoc  (+30) — nenhuma menção encontrada

Score final: 100 (capped) → nível: CRÍTICO
```

---

## 7. Regras do Motor de Score

```python
SCORE_CAP = 100
SCORE_FLOOR = 0

NIVEIS = {
    (0,  30):  "baixo",
    (31, 60):  "moderado",
    (61, 80):  "alto",
    (81, 100): "critico",
}

def calcular_nivel(score: int) -> str:
    for (low, high), nivel in NIVEIS.items():
        if low <= score <= high:
            return nivel
```

**Versioning de regras:** cada conjunto de pesos tem uma versão (ex: `v1.0.0`). Quando mudar pesos, incrementa a versão. O campo `versao_regras` na tabela `scores` permite comparar resultados históricos e auditar impacto de mudanças.

---

## 8. Formato de Output de Leads

### TXT (Fase 1)

```
========================================
PMOC INTELLIGENCE ENGINE — LEADS
Gerado em: 2025-06-15 08:00:00
Cidade: Foz do Iguaçu/PR
Versão regras: v1.0.0
Total de leads críticos: 3 | altos: 7
========================================

[CRÍTICO] Score: 97
Nome: Hotel Iguassu Grand
CNPJ: 12.345.678/0001-90
Telefone: (45) 3521-0000
Endereço: Av. das Cataratas, 1000 — Vila Yolanda
Google Maps: https://maps.google.com/?q=...

Motivos:
  (+40) Notificação VISA nos últimos 30 dias
  (+20) CNAE hospedagem (5510-8/01)
  (+20) Notificação VISA histórica
  (+15) Review: "ar com cheiro de mofo no quarto 203"
  (+10) Região turística

----------------------------------------

[ALTO] Score: 70
Nome: Clínica Médica Alpha
...
```

### CSV (Fase 2 — para importar em CRM)

```
id,nome,cnpj,telefone,score,nivel_risco,cidade,motivos,exportado_em
```

---

## 9. Fontes de Coleta e Estratégia

### Google Maps (Fase 1 — principal)
- **O que coletar:** nome, categoria, telefone, endereço, nota média, reviews recentes
- **Como:** Playwright (busca por categoria + "Foz do Iguaçu") → parsing de resultados
- **Cuidados:** rate limiting, rotação de user-agent, pausas aleatórias entre requisições
- **Categorias alvo:** hotéis, clínicas, academias, escolas, restaurantes grandes, shoppings

### BrasilAPI / ReceitaWS (Fase 1)
- **O que coletar:** CNPJ, CNAE, razão social, situação cadastral
- **Como:** API REST simples, dado o CNPJ encontrado no Google Maps
- **Limite:** BrasilAPI é gratuita e sem autenticação; ReceitaWS tem plano free

### Vigilância Sanitária — PR (Fase 1 — crítico)
- **O que coletar:** estabelecimentos notificados/autuados em Foz do Iguaçu
- **Onde:** Portal SINESP PR / site da VISA Foz / Diário Oficial do Município
- **Como:** scraping periódico (diário), matching por nome/CNPJ com `establishments`
- **Atenção:** verificar se o portal tem API; se não, BeautifulSoup4 no HTML estático

### Diário Oficial do Município de Foz do Iguaçu (Fase 2)
- **URL:** https://www.pmfi.pr.gov.br/diariooficial
- **O que coletar:** menções a VISA, notificações, autos de infração sanitária
- **Como:** download de PDF + extração de texto + NLP para identificar nomes

---

## 10. Agendamento do Pipeline

```python
# scheduler/jobs.py — usando APScheduler

SCHEDULE = [
    # Coleta Google Maps: 1x por semana (dado estável)
    {"job": "collect_google_maps",    "cron": "0 2 * * 1"},   # segunda, 02h

    # Coleta VISA/Diário Oficial: diariamente (dado crítico e sensível ao tempo)
    {"job": "collect_visa_mentions",  "cron": "0 3 * * *"},    # todo dia, 03h

    # Normalização: logo após coleta
    {"job": "run_normalization",      "cron": "0 4 * * *"},    # todo dia, 04h

    # Scoring: após normalização
    {"job": "run_scoring",            "cron": "0 5 * * *"},    # todo dia, 05h

    # Export de leads: manhã cedo
    {"job": "export_leads",           "cron": "0 6 * * *"},    # todo dia, 06h
]
```

---

## 11. Observabilidade

### Logs estruturados (structlog)

Todo evento relevante deve logar:
- `job_name`, `establishment_id`, `duration_ms`, `status`, `error` (se houver)

Exemplo:
```json
{
  "event": "score_calculated",
  "establishment_id": "uuid-aqui",
  "nome": "Hotel Iguassu Grand",
  "score": 97,
  "nivel": "critico",
  "signals_count": 5,
  "duration_ms": 12,
  "timestamp": "2025-06-15T05:01:23Z"
}
```

### Métricas mínimas a logar por execução de pipeline
- Total de estabelecimentos coletados
- Total de duplicatas resolvidas
- Total de sinais gerados
- Distribuição de scores (quantos críticos, altos, etc.)
- Total de leads exportados
- Erros por módulo

---

## 12. Infraestrutura Docker

```yaml
# docker-compose.yml

services:
  postgres:
    image: postgres:16-alpine
    environment:
      POSTGRES_DB: pmoc_engine
      POSTGRES_USER: pmoc
      POSTGRES_PASSWORD: ${POSTGRES_PASSWORD}
    volumes:
      - postgres_data:/var/lib/postgresql/data
    ports:
      - "5432:5432"

  app:
    build: .
    depends_on:
      - postgres
    environment:
      DATABASE_URL: postgresql+asyncpg://pmoc:${POSTGRES_PASSWORD}@postgres:5432/pmoc_engine
      LOG_LEVEL: INFO
    volumes:
      - ./outputs:/app/outputs      # leads exportados
      - ./logs:/app/logs
    command: python -m app.main

volumes:
  postgres_data:
```

**Dois contêineres, não cinco.** `app` contém toda a lógica; `postgres` é o banco. Simples, debugável, deployável em qualquer VPS de R$50/mês.

---

## 13. Tratamento de Erros e Resiliência

### Coleta
- **Retry com backoff:** `tenacity` com 3 tentativas, espera exponencial (1s, 2s, 4s)
- **Circuit breaker manual:** se fonte falhar 5x seguidas, pular e logar alerta
- **Dados parciais são válidos:** se conseguiu Google Maps mas CNPJ não resolveu, salva o que tem

### Banco de dados
- **Upsert por CNPJ ou google_place_id** — nunca duplicar o mesmo estabelecimento
- **Transações por estabelecimento** — falha em um não derruba o batch todo

### Pipeline
- **Cada etapa é idempotente** — pode rodar duas vezes sem corromper dados
- **Timestamp de última execução** — retoma de onde parou se cair

---

## 14. Roadmap Revisado

### Fase 1 — Pipeline Funcional (semanas 1-3)
**Meta:** primeiro lead gerado em TXT.

- [ ] Setup do projeto, Docker, banco, Alembic
- [ ] Collector Google Maps (Playwright) — hotéis e clínicas de Foz
- [ ] Normalização básica (nome, CNPJ via BrasilAPI)
- [ ] Detector de sinais: CNAE + keywords em reviews
- [ ] Scoring engine v1.0
- [ ] Exporter TXT

**Critério de sucesso:** rodar `python -m app.main` e ter um TXT com leads reais de Foz do Iguaçu.

---

### Fase 2 — Vigilância Sanitária (semanas 4-6)
**Meta:** detectar notificações dos últimos 30 dias.

- [ ] Collector VISA Foz / Portal SINESP PR
- [ ] Collector Diário Oficial Municipal (PDF)
- [ ] Signal `notificacao_visa_30d` com alta confiança
- [ ] Fuzzy matching robusto (rapidfuzz) para correlacionar nome da VISA com estabelecimento
- [ ] Score v1.1 com peso máximo para notificações

**Critério de sucesso:** sistema detecta uma notificação real e aumenta o score do estabelecimento correspondente.

---

### Fase 3 — Inteligência de Texto (semanas 7-10)
**Meta:** NLP nas reviews e menções oficiais.

- [ ] Classificador de reviews (sentiment + topic: climatização, limpeza, saúde)
- [ ] Integração OpenAI API para análise contextual de textos longos
- [ ] Explicação de score gerada por LLM (texto humanizado)
- [ ] Signal `ausencia_evidencia_pmoc` (verificar site do estabelecimento)

---

### Fase 4 — Automação e Escala (semanas 11+)
**Meta:** zero intervenção manual.

- [ ] Notificação Telegram (lead crítico novo → mensagem imediata)
- [ ] Múltiplas cidades do Paraná
- [ ] Dashboard simples (Next.js ou Streamlit)
- [ ] API REST para consulta de leads (FastAPI)
- [ ] Migração de jobs pesados para Celery + Redis (se volume justificar)

---

## 15. Decisões Técnicas Explícitas

| Decisão | Escolhido | Descartado | Motivo |
|---|---|---|---|
| Arquitetura | Monólito modular | Microserviços | Solo dev, Foz do Iguaçu não precisa de distribuição |
| Scraping JS | Playwright | Selenium | Mais estável, API melhor, modo async nativo |
| HTTP | httpx | requests | Async nativo, mesma API |
| Agendamento | APScheduler | cron puro / Celery | Visibilidade + Python-native; Celery para escala futura |
| Banco | PostgreSQL | SQLite / MongoDB | Relacional, concorrência, FTS nativo, sem custo adicional |
| Score | Histórico imutável | Sobrescrever | Auditoria, comparação de versões de regras |
| Logs | structlog JSON | print / loguru | Pesquisável, estruturado, pronto para ELK futuramente |

---

## 16. O que Este Sistema NÃO é

- **Não é monitoramento em tempo real** — roda em batch diário.
- **Não é substituto de visita comercial** — é um priorizador de esforço.
- **Não é infalível** — score é probabilístico; estabelecimento com score 90 pode já ter PMOC não documentado publicamente.
- **Não depende de IA** — as fases 1 e 2 funcionam 100% com regras determinísticas. IA é incremento, não fundação.

---

*PMOC Intelligence Engine — Arquitetura v2.0*
*Revisado para: dev solo, escopo Foz do Iguaçu, foco em valor rápido com base escalável.*
