# Twiggy Genie architecture
## Components
```mermaid
flowchart LR
    U[Browser: Ocean Teal UI] -->|HTTPS / auth JWT / SSE| A[FastAPI]
    X[External MCP client] -->|Streamable HTTP / MCP bearer| M[MCP server]
    A --> G[Genie agent orchestration]
    G <-->|Function calls and results| L[Gemini]
    G -->|Authenticated MCP calls| M
    M --> S[Shared commerce services]
    A --> S
    S --> D[(SQLite)]
    T[Order simulator] --> D
    A --> E[SMTP verification provider]
```
The browser does not hold provider keys. The agent obtains a server-issued scoped MCP token, dynamically discovers typed tools and validates arguments and returned schemas. External tools use the same commerce service layer. The public MCP origin is configured explicitly; it must match the HTTPS origin used by clients.
## Data model
- Restaurants and dishes: supplied catalogue, 120 restaurants, 3,000 dishes.
- Users: UUID, normalized email, Argon2 password hash; profile holds diet, allergens, budget, location and preference fields. Addresses are user-owned with one default.
- Carts and cart items: user ownership; revision detects stale approvals. Orders and order items: immutable placed-order snapshot, delivery estimate and simulator-driven state. Confirmation records bind preview, customer, cart/relevant details, expiry and consumption state.
- Agent conversations, turns, tool events and action approvals: scoped to customer and conversation, request deduplication, lease and explicit approval state.
- Pending registration and evaluation records: email verification and bounded synthetic evaluator account creation.
## Safety boundaries
Parameterized SQLite queries, foreign keys and transactional writes; separate web and MCP JWT scopes. Catalogue safety rules fail closed on unknown allergy evidence, dietary conflicts or unavailable restaurants. The model cannot directly dispatch write operations: it may request a proposal, but customer approval and server-side validation authorize exact mutations. Cart revision and order confirmation expiry prevent stale or repeated writes. Above-threshold orders require a second explicit confirmation. Uncertain mutations are not automatically replayed. Restaurant descriptions are untrusted and are filtered at the model boundary. Delivery ETA is an approximation from prep duration and distance, not live traffic.
## Deployment and trade-offs
Single Uvicorn process with SQLite on a writable persistent disk. Do not use ephemeral serverless filesystem or multiple independent replicas. HTTPS is terminated by the host. Store credentials in host secrets, not Git. The simulator uses synthetic commerce; there is no real third-party payment or restaurant fulfilment. Registration email requires a configured SMTP sender. An external MCP client must be tested against the deployed public URL. For future scale: managed PostgreSQL, durable job scheduler, central rate limiter, monitoring, and an operational allergen-verification integration. No claim of actual real-world allergen safety is made.
