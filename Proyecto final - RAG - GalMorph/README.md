# Proyecto final: GalMorph

Un sistema RAG que responde preguntas de investigación sobre morfología de galaxias.

| Equipo  GalMorph | 
|------------------|
| Castillo Aranda Ángel Ricardo |
|--|
| Lara Andrade Luis |
|--|

## Organización del proyecto

```
GalMorph-RAG/
│
├── app/
│   ├── __init__.py
│   ├── main.py
│   ├── config.py
│   ├── schemas.py
│   ├── orchestrator.py
│   │
│   ├── ingestion/
│   │   ├── loader.py
│   │   ├── preprocessor.py
│   │   ├── chunker.py
│   │   └── pipeline.py
│   │
│   ├── retrieval/
│   │   ├── embeddings.py
│   │   ├── vector_store.py
│   │   └── retriever.py
│   │
│   ├── generation/
│   │   ├── context_builder.py
│   │   ├── llm_client.py
│   │   ├── prompts.py
│   │   └── generator.py
│   │
│   ├── decision/
│   │   ├── relevance.py
│   │   ├── abstention.py
│   │   └── validator.py
│   │
│   ├── conversation/
│   │   └── manager.py
│   │
│   └── storage/
│       ├── database.py
│       └── filesystem.py
│
├── ui/
│   └── streamlit_app.py
│
├── data/
│   └── documents/
│
├── storage/
│   ├── chroma/
│   └── galmorph.db
│
├── tests/
│   ├── test_chunker.py
│   ├── test_retrieval.py
│   ├── test_abstention.py
│   ├── test_citations.py
│   └── test_api.py
│
├── evaluation/
│   └── questions.json
│
├── .env.example
├── requirements.txt
└── README.md
```
## Módulos del proyecto

# Build

```
python3 -m venv venv

# source venv/bin/activate.{extension predeterminada para cliente de terminal (en caso de que no sea bash): fish | ps1 | csh}
# fish
source venv/bin/activate.fish
# bash
source venv/bin/activate.bash

# instalar dependencias necesarias
python3 -m pip install -r requirements.txt
```

## Usar tu propia clave API de Google AI studio 

# Referencias

- Alammar, J., & Grootendorst, M. (2024). Hands-on large language models: Language understanding and generation. O'Reilly Media.

- Mendelevitch, O., & Bao, F. S. (2026). Hands-on RAG for production: Design, develop, and deploy production-ready RAG applications. O'Reilly Media.

- Chip Huyen (2024). AI engineering: building applications with foundation models. O'Reilly Media. 
