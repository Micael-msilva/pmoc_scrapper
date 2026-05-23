# Mapa de IA — PMOC Intelligence Engine

---

## Resumo de Oportunidades

| # | Oportunidade | Impacto | Complexidade | Custo | Fase |
|---|---|---|---|---|---|
| A | NLP em reviews | Alto | Média | Baixo a médio | Fase 3 |
| B | Extração Diário Oficial | Alto | Média | Médio | Fase 2 / 3 |
| C | Matching de entidades | Alto | Média-alta | Baixo | Fase 2 |
| D | Explicação do score | Médio | Baixa | Médio | Fase 4 |
| E | Score preditivo | Muito alto no longo prazo | Alta | Baixo em inferência / alto em treinamento | Fase 4+ |
| F | Classificação de categoria | Médio-alto | Média | Baixo | Fase 3 |

---

## C. Matching de entidades

**Onde implementar:** [app/normalizers/dedup.py](app/normalizers/dedup.py) e um módulo novo de vetores em [app/normalizers/](app/normalizers)

**O que a IA faz:** calcula similaridade semântica entre nomes, endereços e descrições para resolver casos difíceis como “Hotel das Cataratas” vs “Cataratas Palace Hotel”.

**Por que regra não resolve:** `rapidfuzz` funciona bem em variações lexicais, mas falha quando a ordem das palavras muda bastante ou quando há sinônimos e abreviações.

**Impacto no negócio:** reduz duplicatas, melhora o vínculo entre menções oficiais e estabelecimentos e aumenta a qualidade do score por entidade.

**Implementação sugerida:**
```python
embedding_novo = embed(nome + endereco + cidade)
embedding_candidatos = carregar_embeddings_existentes()

if rapidfuzz_score < 90 and cosine_similarity > 0.82:
    tratar_como_duplicata_probável()
```

**Modelo recomendado:** `text-embedding-3-small` para embeddings + `rapidfuzz` como primeira camada.

**Estimativa de custo:** 1 embedding por entidade nova ou ambígua; zero chamadas de chat no caminho normal.

**Quando implementar:** Fase 2, antes de ampliar para mais fontes oficiais.

**Risco:** falso positivo de dedupe se a heurística de endereço for fraca.

---

## A. NLP em reviews

**Onde implementar:** [app/signals/detectors.py](app/signals/detectors.py) ou um novo [app/ai/reviews.py](app/ai/reviews.py)

**O que a IA faz:** classifica sentimento e tópico das reviews, distinguindo contexto positivo e negativo de climatização, limpeza e manutenção.

**Por que regra não resolve:** keyword matching erra em frases ambíguas como “climatização excelente, sempre muito fresco” ou “o ar é forte, mas o quarto continua abafado”.

**Impacto no negócio:** melhora a precisão do sinal `review_climatizacao_negativa` e reduz falsos positivos, aumentando a qualidade do lead.

**Implementação sugerida:**
```python
resultado = classificar_reviews(
    reviews_recentes,
    topics=["climatizacao", "limpeza", "manutencao"],
)

if resultado["climatizacao"] == "negativo":
    gerar_sinal("review_climatizacao_negativa")
```

**Modelo recomendado:** embeddings + classificador leve para produção; `gpt-4o-mini` só como fallback de bootstrap.

**Estimativa de custo:** 1 embedding por review novo; 1 chamada curta de chat por estabelecimento com reviews ambíguas, algo como 800 a 1.500 tokens.

**Quando implementar:** Fase 3.

**Risco:** se usar chat direto para cada review, o custo cresce rápido com volume.

---

## F. Classificação de categoria

**Onde implementar:** [app/normalizers/pipeline.py](app/normalizers/pipeline.py) ou um novo classificador em [app/normalizers/category.py](app/normalizers/category.py)

**O que a IA faz:** transforma categorias livres do Google Maps em categorias internas mais úteis para o catálogo de sinais.

**Por que regra não resolve:** texto livre como “hotel boutique”, “clínica de estética” e “escola de idiomas” varia demais e muitas vezes não bate com CNAE.

**Impacto no negócio:** melhora o roteamento de sinais quando não existe CNPJ e ajuda a inferir risco estrutural do estabelecimento.

**Implementação sugerida:**
```python
categoria = classificar_categoria(texto_livre)
if categoria in {"hotel", "clinica", "academia", "escola"}:
    enriquecer_estabelecimento(categoria)
```

**Modelo recomendado:** `gpt-4o-mini` para bootstrap; depois, classificador fine-tuned com exemplos rotulados.

**Estimativa de custo:** 1 chamada curta só para categorias desconhecidas, cerca de 300 a 800 tokens por caso.

**Quando implementar:** Fase 3.

**Risco:** categorias genéricas demais reduzem utilidade prática.

---

## B. Extração Diário Oficial

**Onde implementar:** [app/collectors/diario_oficial.py](app/collectors/diario_oficial.py)

**O que a IA faz:** extrai nome, CNPJ, endereço e tipo de ocorrência a partir de texto de PDF/OCR com estrutura irregular.

**Por que regra não resolve:** a janela de 100 caracteres e regex simples falham com quebras de linha, OCR ruim e formatação inconsistente.

**Impacto no negócio:** liga as notificações oficiais ao estabelecimento certo com muito mais precisão.

**Implementação sugerida:**
```python
json_saida = extrair_campos_pdf(texto_pdf)
if json_saida["confianca"] < 0.8:
    revisar_com_llm(texto_pdf)
```

**Modelo recomendado:** `gpt-4o-mini` com prompt estruturado apenas nos trechos ambíguos; regex e parsing continuam como primeira camada.

**Estimativa de custo:** 1 chamada por PDF ambíguo ou por bloco relevante, em geral 1.000 a 2.000 tokens.

**Quando implementar:** Fase 2 ou início da Fase 3.

**Risco:** OCR muito ruim pode exigir validação humana em casos extremos.

---

## D. Geração de explicação do score

**Onde implementar:** [app/scoring/engine.py](app/scoring/engine.py) ou um módulo novo de copy em [app/scoring/explanations.py](app/scoring/explanations.py)

**O que a IA faz:** transforma a lista de sinais em uma explicação comercial mais persuasiva e legível para o vendedor.

**Por que regra não resolve:** o template atual é correto, mas pouco convincente para ação comercial.

**Impacto no negócio:** aumenta a taxa de leitura e a conversão dos leads com score alto.

**Implementação sugerida:**
```python
if score >= 80:
    explicacao = gerar_texto_comercial(sinais, estabelecimento)
else:
    explicacao = explicacao_deterministica(sinais)
```

**Modelo recomendado:** `gpt-4o-mini` com prompt curto e somente para leads de alto valor.

**Estimativa de custo:** 1 chamada por lead crítico/alto, algo como 500 a 900 tokens por lead.

**Quando implementar:** Fase 4.

**Risco:** o texto pode soar exagerado se não houver guarda determinística antes da IA.

---

## E. Score preditivo

**Onde implementar:** um módulo novo em [app/scoring/](app/scoring/)

**O que a IA faz:** aprende, com histórico, a prever quais estabelecimentos têm maior probabilidade de virar notificação futura.

**Por que regra não resolve:** regras fixas explicam o passado, mas não capturam bem interação entre CNAE, região, sazonalidade e histórico temporal.

**Impacto no negócio:** melhora o ranking e prioriza contatos com maior chance de fechamento ou risco regulatório.

**Implementação sugerida:**
```python
features = montar_features_historicas(estabelecimento)
probabilidade = modelo.predict_proba(features)
score_final = combinar_regras_com_modelo(probabilidade, score_deterministico)
```

**Modelo recomendado:** regressão logística como baseline, depois gradient boosting; LLM não é a ferramenta principal aqui.

**Estimativa de custo:** inferência sem chamadas de chat; custo computacional baixo. O custo real está no treinamento e rotulagem.

**Quando implementar:** Fase 4+, quando houver volume histórico suficiente.

**Risco:** sem pelo menos alguns meses de dados rotulados, o modelo vai superajustar.

---

## Roadmap de IA recomendado

1. Matching de entidades, porque reduz duplicatas e melhora o encaixe das fontes com custo baixo.
2. Classificação de categoria, porque ajuda quando não há CNPJ e é barata de ativar.
3. NLP em reviews, porque melhora diretamente um sinal de alto valor e ainda usa pouco custo recorrente.
4. Extração do Diário Oficial, porque aumenta recall e precisão das menções oficiais.
5. Geração de explicação do score, porque melhora conversão, mas não muda a decisão principal.
6. Score preditivo, porque é a aposta mais complexa e depende de histórico real.

---

## O que NÃO implementar com IA

- Validação de CNPJ, porque é determinística e deve continuar em regra pura.
- Cálculo de score cap/floor, porque a matemática do motor precisa ser auditável.
- Retry, timeout e tratamento de erro de I/O, porque isso é infraestrutura e não problema de IA.
- Upsert de estabelecimento, porque a chave natural e a lógica de dedupe devem ser previsíveis.
- Exportação TXT/CSV, porque IA não traz ganho real nesse formato.
- Regras simples de `pmoc` presente/ausente, porque regex e busca textual são mais baratas e rastreáveis.
