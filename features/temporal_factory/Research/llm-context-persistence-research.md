# Persisting Data as Context for LLMs: Research Notes

*Initial exploration, Nov 29 2026. Intended as a starting point for further investigation.*

## Core framing

- **Plain RAG optimizes read-time relevance**: retrieval alone is a stateless lookup.
- **Memory** = persistent external state with a **write policy, a retrieval policy and an update policy**.
- 2026 trend: the focus is shifting from *retrieving* memory to *forming, consolidating and personalizing* it.
- Survey taxonomy (arXiv 2512.13564): memory has three **forms** (token-level, parametric and latent) and three **functions** (factual, experiential and working).

## Approaches

| # | Approach | How it works | Best for | Key tools / refs |
|---|----------|--------------|----------|------------------|
| 1 | **Vector RAG** | Chunk → embed → vector DB → top-k at query time | Large, mostly static corpora | pgvector, Pinecone, Qdrant, Weaviate |
| 2 | **GraphRAG / knowledge graphs** | Extract entities and relations into a graph; retrieve through multi-hop traversal, often combined with vector search | Multi-hop reasoning, provenance, enterprise knowledge | Microsoft GraphRAG, Neo4j, Cognee, RAPTOR |
| 3 | **Agent memory layers** | Write / update / consolidate loop on top of retrieval | Personalization, cross-session continuity | Mem0, Zep/Graphiti, Letta, LangMem, Supermemory |
| 4 | **Markdown files + agentic search** | Versioned plain-text knowledge that the agent reads and writes, optionally with a semantic index | Inspectable, governable team/project knowledge | CLAUDE.md-style memory files |
| 5 | **Long context / CAG** | Preload the whole knowledge base into the context window and cache it; no retrieval step | Small-to-medium, stable knowledge | "Don't Do RAG" (arXiv 2412.15605) |
| 6 | **Persistent KV cache** | Save and reload computed attention state instead of reprocessing the text | Latency/cost of repeated context, edge devices | LMCache, llama.cpp `/slot/save`, prefix caching (vLLM, SGLang) |
| 7 | **Parametric memory** | Fine-tune or train LoRA adapters so knowledge lives in the weights | Stable domain knowledge, style/behavior | LoRA/PEFT, continual learning |
| 8 | **Learned retrieval policies** | Learn retrieval itself (e.g. with RL) instead of using fixed top-k | Research frontier | MemRL |

## Memory layer comparison

| Tool | Storage model | Retrieval | Pick when |
|------|---------------|-----------|-----------|
| **Mem0** | Facts extracted from conversations, stored as vector embeddings (graph optional) | Semantic similarity | Fastest path to user/personalization memory |
| **Zep / Graphiti** | Temporal knowledge graph (tracks when facts are valid) | Hybrid vector + graph, time-aware | Facts change over time; entity/CRM-style agents |
| **Letta (ex-MemGPT)** | OS-style tiers: core memory always in context, archival memory paged in | The agent manages its own memory via tools | Long-running, autonomous agents |
| **Cognee** | Knowledge graph built first | Graph + vector | Knowledge-graph-centric RAG pipelines |
| **LangMem** | Tied to the LangGraph ecosystem | Varies | You're already on LangChain/LangGraph |

**Caveat:** most published LoCoMo / LongMemEval scores are vendors benchmarking their own systems, so they are not independent.

## Decision heuristics (starting hypotheses to validate)

- Corpus fits in context and changes rarely → **CAG / prompt caching** before building RAG.
- Large corpus, simple lookups → **vector RAG** (add hybrid BM25 + reranking).
- Relationships and multi-hop questions matter → **GraphRAG**.
- Agent must remember users/sessions and facts evolve → **memory layer** (Zep for temporal facts, Mem0 for simplicity, Letta for autonomy).
- Need auditability and human editing → **markdown files + search**.
- Need lower latency for the same repeated context → **KV/prefix caching**.
- In practice, production systems combine several of these.

## Open questions for further investigation

1. How do memory systems handle **conflicts, staleness and forgetting** (update and delete policies)?
2. Independent benchmarks: LoCoMo, LongMemEval, and how valid they are.
3. Cost, latency and quality trade-offs: long context vs RAG at 1M+ token windows.
4. Graph construction cost and freshness for GraphRAG under streaming updates.
5. Governance: PII, multi-tenant isolation, right to deletion, EU AI Act.
6. Multi-agent shared memory: consistency and access control.
7. Latent memory and KV reuse in production: does non-prefix KV reuse preserve quality?
8. When does fine-tuning beat retrieval for knowledge injection?

## Sources

**Surveys and papers**
- [Memory for Autonomous LLM Agents: Mechanisms, Evaluation, Frontiers (arXiv 2603.07670)](https://arxiv.org/html/2603.07670)
- [Memory in the LLM Era: Modular Architectures (arXiv 2604.01707)](https://arxiv.org/html/2604.01707v1) · [code](https://github.com/Yanchen398/Memory-in-the-LLM-Era)
- [Agent memory survey: forms, functions, dynamics (arXiv 2512.13564)](https://arxiv.org/pdf/2512.13564)
- [Anatomy of Agentic Memory (arXiv 2602.19320)](https://arxiv.org/html/2602.19320)
- [Beyond RAG for Agent Memory (arXiv 2602.02007)](https://arxiv.org/pdf/2602.02007)
- [MemGraphRAG (KDD 2026, arXiv 2606.00610)](https://arxiv.org/html/2606.00610)
- [Memory is Reconstructed, Not Retrieved: Graph Memory (arXiv 2606.06036)](https://arxiv.org/pdf/2606.06036)
- [PersonalAI: KG storage & retrieval for personalized agents (arXiv 2506.17001)](https://arxiv.org/pdf/2506.17001)
- [Don't Do RAG: Cache-Augmented Generation (arXiv 2412.15605)](https://arxiv.org/abs/2412.15605) · [code](https://github.com/hhhuang/CAG)
- [Context Recycling for Long-Horizon Inference (arXiv 2606.26105)](https://arxiv.org/pdf/2606.26105)
- [Persistent Q4 KV Cache for Multi-Agent Edge Inference (arXiv 2603.04428)](https://arxiv.org/pdf/2603.04428)
- [Persistent Memory in Multi-Agent LLM Inference (arXiv 2610.07782)](https://arxiv.org/pdf/2610.07782)
- [KV-Repurpose: Non-Prefix KV-Cache Reuse (arXiv 2610.13060)](https://arxiv.org/pdf/2610.13060)

**Industry / comparisons**
- [Knowledge and Memory Beyond RAG: write path (Medium)](https://medium.com/@Micheal-Lanham/knowledge-and-memory-beyond-rag-why-2026-agents-need-a-write-path-not-just-a-retriever-ae2547b7ffe9)
- [State of AI Agent Memory 2026 (Mem0 report summary)](https://dev.to/ponmiledaniel/state-of-ai-agent-memory-2026-where-ai-memory-is-heading-78c)
- [Mem0 vs Letta vs Zep](https://dev.to/plur9/mem0-vs-letta-vs-zep-which-should-you-use-for-agent-memory-1n8m)
- [Letta vs Zep/Graphiti vs Mem0: architecture guide](https://dev.to/agdex_ai/letta-vs-zepgraphiti-vs-mem0-choosing-an-ai-agent-memory-architecture-155a)
- [Best AI Agent Memory Frameworks 2026 (Atlan)](https://atlan.com/know/best-ai-agent-memory-frameworks-2026/)
- [Agent memory & knowledge systems compared (incl. markdown approach)](https://dev.to/sebastian_chedal/agent-memory-038-knowledge-systems-compared-2026-guide-568p)
- [5 memory systems with LoCoMo data](https://dev.to/varun_pratapbhardwaj_b13/5-ai-agent-memory-systems-compared-mem0-zep-letta-supermemory-superlocalmemory-2026-benchmark-59p3)
- [Letta forum: Letta vs Mem0 vs Zep vs Cognee](https://forum.letta.com/t/agent-memory-letta-vs-mem0-vs-zep-vs-cognee/88)
- [Neo4j NODES 26: From Vector RAG to GraphRAG](https://neo4j.com/nodes/agenda/from-vector-rag-to-graphrag-building-context-graphs-as-durable-memory-for-production-ai-agents/)
