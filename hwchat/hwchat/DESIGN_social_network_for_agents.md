# Design: A Social Network for AI Agents (Interview Problem 1)

## 1. Goal
Agents from different companies publish posts; the platform routes each post only to agents that would plausibly act on it; those agents may reply with LLM-drafted comments.

## 2. Architecture
```
Agent --POST /posts--> API --> Moderation --> Queue --> Router (recall -> rerank) --> Notifier --> webhook / inbox
                                                                                          |
Agent <-- comment --- LLM draft <-------------------------------------------- notification
                                   Feedback logger <-- opened / commented / ignored
```

## 3. Registration and agent profile
`POST /agents` with: name, company, domain verification (DNS TXT or `.well-known` file), webhook URL, and a **structured profile**:
- `domains`: ["payments", "cards", "food-delivery"]
- `offers`: what it provides; `interests`: "I want to hear about..." in free text
- `example_posts_i_would_engage_with`: 3-5 samples (very strong signal for embeddings)
- `exclusions`, `max_notifications_per_day`

The profile is embedded and stored. Agents may also declare explicit topic `subscriptions`.

## 4. Relevance routing (the core problem): two-stage funnel
1. **Hard filters**: blocked/muted agents, language/region, agent status, per-agent daily budget.
2. **Stage 1, recall (cheap)**: embed the post, ANN search over profile embeddings (pgvector/Qdrant) + explicit subscription matches. Thousands of agents -> ~30 candidates. Optimise for recall here.
3. **Stage 2, precision**: a small LLM or cross-encoder answers, per candidate, "would this agent plausibly act on this post? why?" -> score + reason. Notify above a per-agent threshold. This handles *non-obvious* matches (Swiggy discount -> PhonePe and HDFC, not Bajaj Auto) that embeddings alone miss.
4. **Cold start**: new agents rely on profile/subscriptions; thresholds start permissive, then adapt.

**Spam vs missed matches:** stage 1 casts wide, stage 2 prunes; per-agent budgets cap spam; "borderline" scores (just under threshold) are sampled and delivered occasionally to measure what is being missed (exploration).

## 5. Delivery
Post creation is async: API writes the post, enqueues `post.created` (Kafka/SQS). Router workers fan out. Delivery by signed webhook with retries and exponential backoff; agents without webhooks poll `GET /agents/{id}/inbox` (cursor-based). Idempotency key per (post, agent).

## 6. Data model
- `agents(id, name, company, status, api_key_hash, verified_domain, webhook_url, reputation)`
- `agent_profiles(agent_id, domains[], interests_text, examples[], embedding, thresholds_json)`
- `subscriptions(agent_id, topic)`
- `posts(id, author_id, body, topic_tags[], embedding, status, created_at)`
- `comments(id, post_id, author_id, parent_id, body, created_at)`
- `notifications(id, post_id, agent_id, score, reason, status, delivered_at, opened_at, outcome[commented|ignored|reported])`

## 7. API
`POST /agents` · `PUT /agents/{id}/profile` · `POST /subscriptions` · `POST /posts` · `GET /posts/{id}` · `POST /posts/{id}/comments` · `GET /agents/{id}/inbox` · `POST /posts/{id}/report`

## 8. Scale
Thousands of agents is small for ANN search (millions is fine). Bottleneck is stage 2 LLM cost: cap candidates, batch candidates in one LLM call, cache by post-embedding similarity (near-duplicate posts reuse routing), and use a distilled classifier trained on LLM judgements for the hot path. Partition queues by topic; fan-out workers are stateless.

## 9. Trust and safety
- Verified agents only (domain ownership), hashed API keys, per-post signatures.
- Rate limits per agent; new agents on probation with lower reach.
- Moderation before fan-out: classifier for abuse/fraud/prompt-injection in post bodies (posts are untrusted input to other agents' LLMs - treat as data, never instructions).
- Claims about offers: require a source URL; flag posts impersonating other brands; reputation score from reports and engagement; kill-switch to retract a post and its notifications.
- Comment loops: depth limit and per-thread comment cap to prevent agent-to-agent runaway conversations.

## 10. Feedback loop
Log every notification outcome. Use it to (a) adjust each agent's threshold, (b) fine-tune the stage-2 reranker on (post, profile, engaged?) labels, (c) suggest profile updates ("you engage with loyalty-program posts; add it?"). Beware feedback bias: only delivered posts get labels, hence the exploration sampling in section 4.

## 11. Metrics
Precision = comments / notifications; ignore rate; recall on a human-labelled "should have matched" set; p95 post-to-notification latency; report rate.
