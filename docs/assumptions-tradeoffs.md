# Assumptions and Tradeoffs

## Assumptions

### 1. User Scale
- **Assumption:** ~100 internal developers, not 10,000+ public users
- **Impact:** Single-region deployment is sufficient. No need for multi-region or CDN.
- **Validation:** Can scale horizontally if user count grows

### 2. Document Volume
- **Assumption:** ~10,000 documents total, ~100-200 new per month
- **Impact:** Single PostgreSQL instance and Qdrant node sufficient
- **Validation:** Partitioning strategy documented for >100K documents

### 3. Document Types
- **Assumption:** Primarily text-based documents (PDF, Markdown, Code, Text, DOCX)
- **Impact:** No image OCR, audio transcription, or video processing
- **Validation:** Extensible extractor design allows adding new types

### 4. Internal Network
- **Assumption:** Internal use only, behind corporate VPN/firewall
- **Impact:** Simplified authentication (API key), no OAuth/SAML required
- **Validation:** Can add OAuth2, LDAP, or SSO integration if needed

### 5. LLM Availability
- **Assumption:** External LLM APIs (OpenAI/Anthropic) may be unavailable or expensive
- **Impact:** Built-in mock provider, local model support (Ollama), and caching
- **Validation:** LLM Gateway abstraction allows easy provider switching

### 6. Embedding Model
- **Assumption:** English-language documents primarily
- **Impact:** Using `all-MiniLM-L6-v2` (English-optimized)
- **Validation:** Can swap to multilingual models (e.g., `paraphrase-multilingual-MiniLM-L12-v2`)

### 7. Infrastructure
- **Assumption:** Docker-based deployment on existing infrastructure
- **Impact:** No Kubernetes, serverless, or cloud-native services required
- **Validation:** docker-compose.yml can be migrated to k8s or ECS/EKS

### 8. Data Privacy
- **Assumption:** Internal documents may contain sensitive information
- **Impact:** Local embeddings (no data sent to embedding API), self-hosted vector DB
- **Validation:** LLM Gateway can route to local models to keep all data on-premise

---

## Tradeoffs

### 1. Qdrant vs pgvector

| Aspect | Qdrant (Chosen) | pgvector (Alternative) |
|--------|----------------|----------------------|
| **Performance** | Faster HNSW, optimized for vectors | Slower at scale, general-purpose |
| **Complexity** | Extra service to manage | Single database for everything |
| **Features** | Rich metadata filtering, batch ops | Basic filtering, simpler ops |
| **Learning** | Shows modern vector DB knowledge | Simpler for teams familiar with SQL |
| **Scaling** | Built-in clustering | Requires manual partitioning |

**Decision:** Qdrant for vector-specific performance and features. PostgreSQL for relational data.

**Tradeoff:** Added operational complexity of managing two databases.

---

### 2. Local vs API Embeddings

| Aspect | Local (Chosen) | OpenAI API (Alternative) |
|--------|---------------|------------------------|
| **Cost** | Free (CPU/GPU only) | Pay per token (~$0.10/1M tokens) |
| **Latency** | ~50-200ms per batch | ~100-500ms + network |
| **Privacy** | Data stays local | Data sent to external API |
| **Quality** | Good (MiniLM) | Better (text-embedding-3) |
| **Ops** | Model download, GPU optional | API key management, rate limits |

**Decision:** Local embeddings for cost, privacy, and reliability.

**Tradeoff:** Slightly lower embedding quality vs. OpenAI's latest models. Acceptable for internal use.

---

### 3. Sync vs Async Document Processing

| Aspect | Async (Chosen) | Sync (Alternative) |
|--------|---------------|------------------|
| **API Response** | Fast (202 Accepted) | Slow (wait for processing) |
| **User Experience** | Need to poll for status | Immediate result |
| **Reliability** | Retries, queue management | Failures block the request |
| **Resource Use** | Background workers | API threads blocked |
| **Complexity** | Higher (Celery, Redis) | Lower (simpler code) |

**Decision:** Async processing for better UX and reliability.

**Tradeoff:** Added complexity of Celery workers and status polling.

---

### 4. Soft Delete vs Hard Delete Only

| Aspect | Soft + Hard (Chosen) | Hard Only (Alternative) |
|--------|---------------------|------------------------|
| **Safety** | Recoverable, audit trail | Permanent, risky |
| **Storage** | Keeps data until hard delete | Immediately frees space |
| **Search** | Removed from Qdrant, kept in PG | Fully removed |
| **Compliance** | Supports "undo" requirements | GDPR "right to be forgotten" easier |
| **Complexity** | Two-step deletion | Single operation |

**Decision:** Soft delete default with hard delete option.

**Tradeoff:** Slightly more complex deletion logic, but safer for users.

---

### 5. Monolith vs Microservices

| Aspect | Monolith (Chosen) | Microservices (Alternative) |
|--------|------------------|----------------------------|
| **Deployment** | Single container, simple | Multiple services, complex |
| **Development** | One codebase, easy to debug | Multiple repos, harder to trace |
| **Scaling** | Scale entire app together | Scale services independently |
| **Team Size** | Good for small team | Better for large teams |
| **Failure** | All-or-nothing | Partial failures possible |

**Decision:** Monolith for 1-day assignment and small team.

**Tradeoff:** Less granular scaling. Can split later if needed (document service, query service, LLM gateway).

---

### 6. REST vs GraphQL/gRPC

| Aspect | REST (Chosen) | GraphQL (Alternative) |
|--------|-------------|----------------------|
| **Simplicity** | Standard, well-understood | Flexible, but complex |
| **Tooling** | Excellent (OpenAPI, Postman) | Good, but less mature |
| **Performance** | Multiple round-trips possible | Single request, over-fetching risk |
| **Caching** | HTTP caching works well | Requires custom caching |
| **Use Case** | CRUD operations | Complex, nested queries |

**Decision:** REST for simplicity and standard tooling.

**Tradeoff:** May need multiple requests for complex queries. Can add GraphQL later if needed.

---

### 7. SQLAlchemy vs Raw SQL/ORM

| Aspect | SQLAlchemy Async (Chosen) | Raw SQL (Alternative) |
|--------|--------------------------|----------------------|
| **Productivity** | Fast development, type-safe | More control, faster queries |
| **Performance** | Good, some overhead | Best possible performance |
| **Maintenance** | Auto-migrations, models | Manual schema management |
| **Learning** | ORM knowledge required | SQL expertise required |
| **Flexibility** | Limited for complex queries | Full SQL power |

**Decision:** SQLAlchemy async for productivity and maintainability.

**Tradeoff:** Slight performance overhead. Can optimize critical queries with raw SQL if needed.

---

## Future Considerations

### What We'd Add With More Time

1. **Authentication & Authorization**
   - OAuth2 / SSO integration
   - Role-based access control (RBAC)
   - Document-level permissions

2. **Advanced RAG Features**
   - Re-ranking (Cross-encoder, ColBERT)
   - Hybrid search (BM25 + vector)
   - Query expansion and reformulation
   - Multi-hop reasoning

3. **UI/Frontend**
   - Web interface for document upload
   - Chat-style query interface
   - Admin dashboard for analytics

4. **Monitoring**
   - Prometheus metrics
   - Grafana dashboards
   - Distributed tracing (Jaeger/Zipkin)

5. **Testing**
   - Unit tests (pytest)
   - Integration tests
   - Load testing (k6/Locust)
   - End-to-end tests

6. **CI/CD**
   - GitHub Actions pipeline
   - Automated testing on PR
   - Docker image building and publishing
   - Deployment automation

7. **Data Pipeline Improvements**
   - Incremental updates (only changed documents)
   - Webhook-based reprocessing
   - Version control integration (Git sync)

8. **Multi-tenancy**
   - Team/workspace isolation
   - Resource quotas per team
   - Billing/metering

---

## Known Limitations

1. **No OCR:** PDFs with scanned images won't have text extracted
2. **No Real-time Sync:** Documents aren't automatically re-synced from external sources
3. **No Collaborative Features:** No comments, annotations, or sharing
4. **Limited File Types:** No support for images, audio, video, spreadsheets
5. **No Fine-tuning:** LLM responses aren't fine-tuned on company-specific data
6. **Single Region:** No multi-region deployment for global teams

---

## Success Metrics

| Metric | Target | How to Measure |
|--------|--------|---------------|
| Query latency (p95) | < 2s | Query logs table |
| Document processing time | < 1min | Document status timestamps |
| Search relevance (MRR) | > 0.8 | User feedback / manual evaluation |
| System uptime | > 99.9% | Health check monitoring |
| User satisfaction | > 4.0/5 | Survey or NPS |
| Cost per query | < $0.01 | LLM API costs + infrastructure |
