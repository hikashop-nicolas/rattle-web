# Rattle Web

**Research proposal · 19 December 2026**

Build a web server, application framework and content management system in Rattle. Start at the Linux socket interface and follow each request through parsing, authorization, database access and server-rendered HTML to the bytes written back to the client. Include the administration interface in the same design.

The first deliverable should be a small, locally tested HTTP server with a precise statement of what has been proved. The longer-term goal is a single executable that can serve existing CMS content and eventually manage it directly.

## 1. The central research question

> For every sequence of incoming bytes, can we prove that the server only writes authorized responses to the intended connections and only issues database operations allowed by the application policy?

Consider an editor who may save drafts but cannot publish. The HTTP parser must recognize one operation, the router must select the correct handler, the session must identify the editor, and the database command must preserve the draft status. The public cache, feeds, search results and previews must all respect that status.

Owning the whole application in Rattle lets us express the relationship between those steps. The critical work is proving that the steps fit together and that actual I/O follows the decisions made by the application.

### Design decisions

- Write the application in Rattle, including TCP handling, HTTP, routing, sessions, permissions, rendering, caching and database clients. Exclude Axum, Tokio, Hyper, PHP and Node.js from the application runtime.
- Generate both public and administrative HTML on the server. Core editorial workflows must work with JavaScript disabled. Use HTML forms and CSS, with optional progressive enhancement later.
- Keep external database engines behind explicit contracts. Separate database protocols from the conventions of each CMS.
- Prefer one executable with site configuration and assets. Explore compiling templates, routes, permissions and schemas into specialized site builds. Ordinary content changes should require no recompilation.
- Keep the initial experiment on loopback with synthetic data. HTTPS, database authentication and production deployment each require separate review. (Update, December 2026: HTTPS was reviewed and is now written in Rattle; see the status section.)

## 2. What Rattle supports today

The inspected [source revision](https://github.com/anthropics/rattle/tree/3237c1496bb7566637d2bacf51c67d8c984d4e56) includes TCP listeners, incoming connections, TCP streams, UDP sockets, IPv4 and IPv6 addresses. The TCP implementation exposes bind, accept, connect, read, write and timeout operations. Linux still implements the underlying network stack.

- [Networking module](https://github.com/anthropics/rattle/blob/main/rattle/library/std/src/net.rt)
- [TCP implementation](https://github.com/anthropics/rattle/blob/main/rattle/library/third_party/rust/std/src/net/tcp.rt)
- [Linux socket proof files](https://github.com/anthropics/rattle/blob/main/rattle/library/std/proofs/System/Linux/Sockets.antt)
- [Network address specifications](https://github.com/anthropics/rattle/blob/main/rattle/library/std/specs/System/Net.antt)

The important constraint is visible on the socket methods themselves. Rattle marks them `#[unconfined]`. According to the [language guide](https://github.com/anthropics/rattle/blob/main/rattle/docs/GUIDE.md), such functions may exit and perform arbitrary I/O. An unconfined main cannot carry the ordinary postcondition that would be useful for the whole server.

| Construct | What it expresses |
|---|---|
| `requires` | Preconditions that callers must establish |
| `ensures` | A property that holds when the function returns |
| `#[never_panics]` | The function cannot panic |
| `#[total]` | No panic and termination under the stated scheduling assumptions. Blocking I/O is excluded |
| `#[unconfined]` | Arbitrary I/O and possible exit |

The existence of socket proofs alone cannot establish that the correct authorized bytes reached a particular client. A proof about a response buffer and a proof about the system calls made with that buffer are separate achievements.

### Current limits on assurance

The [repository](https://github.com/anthropics/rattle), [language README](https://github.com/anthropics/rattle/blob/main/rattle/README.md) and [threat model](https://github.com/anthropics/rattle/blob/main/rattle/docs/THREAT_MODEL.md) document several constraints.

- The project is an unmaintained, unaudited research preview with known gaps. Plan for the cost of maintaining a pinned toolchain or fork.
- The current target is x86-64 Linux. The language and standard library are incomplete. A Mac development machine may need a separate compatible Linux build host.
- The verified compiler backend still depends on a trusted frontend, proof checker, bootstrap and build environment. The hardware and Linux models rest on assumptions about real machines.
- Calling foreign code introduces axioms about its behavior and weakens the compilation guarantee. Inventory those assumptions in every build.
- The existing guarantees exclude timing, side channels and general resource bounds. Even verified programs can exhaust resources. Unproved builds carry no Rattle guarantees.
- An I/O contract about a system call cannot by itself prove remote delivery, database durability or browser behavior.

The earlier Rust architecture would be a different product with a larger unverified application runtime. It is outside this project's design. Toolchain dependencies used to build Rattle should be documented separately from dependencies linked into the server.

## 3. Architecture

```text
Browser
  │
  ▼
Linux TCP socket
  │
  ▼
Rattle connection handler ── transport security boundary
  │
  ▼
Bounded HTTP parser → route → session → authorization
  │                                      │
  │                        ┌─────────────┴────────────┐
  │                        ▼                          ▼
  │                  Public handler             Admin handler
  │                        └─────────────┬────────────┘
  │                                      ▼
  │                         Content and publication rules
  │                                      │
  │                         CMS schema adapter
  │                                      │
  │                         Typed database operations
  │                                      │
  │                         Database protocol client ↔ External DB
  │                                      │
  ▼                                      ▼
Public cache ← eligible output ← HTML renderer
  │                                      │
  └───────────────→ HTTP serializer ←────┘
                          │
                          ▼
                Write to same connection
```

A cache hit is legal only when the request and cached representation satisfy the same visibility, site, language and freshness rules. Private responses bypass shared caches.

### A small I/O layer around a verified state machine

Represent each connection as explicit state. The logical core receives events and produces a new state plus a restricted list of actions. Only the I/O layer may execute those actions. The following is design notation, not compilable Rattle.

```text
step(state, event) → (new_state, allowed_actions)

Events
    Accepted(connection)
    Received(connection, bytes)
    DatabaseReply(operation_id, result)
    Written(connection, byte_count)
    TimedOut(connection)
    Closed(connection)

Actions
    ReadUpTo(connection, limit)
    Execute(operation_id, authorized_query)
    Write(connection, authorized_bytes)
    Close(connection)
```

A partial write advances only by the confirmed byte count. A disconnect invalidates outstanding work for that connection. A later client that reuses the same operating-system descriptor must never receive the earlier client's database reply. Use a distinct connection generation and operation identity to make that property expressible.

The proof plan has three levels.

1. Prove that each pure transition preserves the application invariants.
2. Prove that any sequence of transitions emits only permitted actions, including after errors, retries and interleaved requests.
3. Establish that actual Linux calls implement exactly those actions. Investigate Rattle's lower-level system-call specifications. If this remains out of reach, explicitly list the I/O layer as trusted.

The third level is the major feasibility test. A proof covering only the first two levels must be described as such.

### HTTPS and authentication

The project started with local plaintext HTTP. External TLS termination would add a separate unproved service, and linking a foreign library would turn its functions into axioms on the Rattle side, so in December 2026 TLS 1.3 was written in Rattle instead (see "Decision (2026-12-19)" in [HTTP-PLAN.md](../plans/done/HTTP-PLAN.md)). Verified implementations such as Project Everest serve as blueprints, not dependencies. It now runs in the live server, with the scope and proofs listed in the status section.

Apply the same discipline to secure randomness, password handling, session credentials and database authentication. Keep keys, tokens and sensitive content out of logs.

## 4. Security properties to specify

| Area | Candidate property |
|---|---|
| HTTP parsing | Each accepted byte sequence has one interpretation within the supported grammar. Invalid or oversized messages cannot reach a handler. |
| Routing | Canonicalization is deterministic. Every administrative action requires the designated permission. |
| Files | Asset resolution stays within approved storage, including when filesystem links are present. |
| Sessions | Expired or revoked sessions cannot authorize mutations under the defined clock and revocation model. |
| Authorization | Each write is authorized for its actor, action, site and resource at the relevant transaction point. |
| Database | Values remain separate from query structure. Read-only handlers cannot issue writes. Malformed results fail validation. |
| HTML | Ordinary fields are encoded for their output context. Rich text uses a restricted representation and explicit sanitization policy. |
| HTTP output | User values cannot create extra headers. Body framing agrees with the serialized response under the supported HTTP rules. |
| Caching | Shared entries contain only public data and are scoped by site, route, language and applicable variants. |
| Editing | Invalid form submissions issue no content mutation. Stale edits cannot silently overwrite a newer revision. |
| Connections | A response or deferred database result cannot be delivered to an unrelated connection. |

### A stronger confidentiality goal

Take two database snapshots with identical public information but different protected draft text. For an anonymous request and equivalent public inputs, the observable response bytes should be identical. Include headers, errors, feeds, search results, static files and shared cache entries in the observation model.

This tests whether hidden data influences public output, even indirectly. Specify permitted disclosures separately, such as a deliberately public publication count. Timing remains outside this initial property. The guarantee depends on the adapter correctly identifying what is public.

Formal verification establishes specified properties under assumptions. It cannot justify a blanket promise of zero vulnerabilities. See [Anthropic's discussion of specification limits](https://www.anthropic.com/research/formal-verification) and [OWASP's guidance on output encoding and sanitization](https://cheatsheetseries.owasp.org/cheatsheets/Cross_Site_Scripting_Prevention_Cheat_Sheet.html).

## 5. Storage and CMS compatibility

### Layer A: database engines

Implement protocol clients in Rattle where feasible. Begin with one tested version of MySQL or MariaDB, then qualify the other and add PostgreSQL. Cover connection setup, authentication, prepared statements, type conversion, result decoding, transactions, error handling and eventual pooling.

SQLite is embedded. Linking its C implementation would introduce foreign code. A compatible storage engine written in Rattle would be its own project.

Use a typed representation for queries. Restrict table and column identifiers to approved schema definitions and bind data as parameters. Require authorization evidence before constructing a mutation. Preserve transaction boundaries so that a permission change between checking and writing cannot silently invalidate the decision.

### Layer B: content schemas

Define a shared content record with a source and stable ID, site, type, title, slug, structured body, author, publication state, visibility policy, locale, revisions, taxonomy, media, metadata and publication dates. Retain source-specific fields where conversion would lose information.

Core adapter operations include resolving a route, loading a revision, listing visible content, retrieving navigation, evaluating access and enumerating changes. Make writing, revision control and workflow support explicit capabilities. Reject unsupported operations and exclude content with uncertain visibility.

| Source | Mapping and compatibility limits |
|---|---|
| WordPress | Map posts, post metadata, users, terms, relationships, attachments and options. Handle configurable prefixes. Dynamic blocks, shortcodes, page builders and plugin access rules may require code outside the database. |
| Joomla | Map articles, categories, menus, fields, assets, modules and language associations. Respect menu context, view levels, publication windows and workflows. |
| Drupal | Map entities, bundles, configurable fields, relationships, translations and revisions. Entity and field access may depend on module code. Start with a narrowly defined installation profile. |
| Astro | Support content collections through explicit file or export formats. Astro has no universal CMS database schema. Arbitrary MDX and Astro components require additional execution semantics. |
| Native | Own the schema, constraints, revisions, transactions and permission rules. Establish verified writing here first. |

Database-only operation limits compatibility with sites whose behavior lives in plugins. Native CMS APIs can serve as test references on isolated fixtures without becoming runtime dependencies. Compare the proposed public output against what an anonymous visitor can actually see. Unsupported features should appear in a compatibility report.

Relevant platform documentation includes [WordPress dynamic blocks](https://developer.wordpress.org/block-editor/getting-started/fundamentals/static-dynamic-rendering/), [Joomla web services](https://manual.joomla.org/docs/next/web-services-api/), [Drupal JSON:API access control](https://www.drupal.org/docs/core-modules-and-themes/core-modules/jsonapi-module/security-considerations) and [Astro content collections](https://docs.astro.build/en/guides/content-collections/).

### Three adoption modes

1. **Accelerator.** Keep the existing editor and database. Give Rattle Web read-only access and replace public delivery for supported routes. Isolate the original administration system from public visitors.
2. **Replacement.** Use Rattle's administration pages with an existing schema. Enable writes only for supported configurations with tested transaction, revision, invalidation and extension behavior.
3. **Native CMS.** Own the complete schema and editing lifecycle. Offer migration from compatible sources while preserving URLs and content identities.

## 6. Server-rendered administration and extensions

Build login, dashboards, article lists, editing, previews, media uploads, navigation, user management and permissions with HTML forms, links and CSS. All validation and authorization happen on the server. The following sketch assumes server-generated, context-escaped values.

```html
<form method="post" action="/admin/articles/42">
  <input type="hidden" name="csrf" value="{{ csrf_token }}">
  <input type="hidden" name="revision" value="{{ revision }}">
  <label>Title <input name="title" value="{{ title }}"></label>
  <label>Content <textarea name="body">{{ body }}</textarea></label>
  <button name="action" value="save">Save draft</button>
  <button name="action" value="publish">Publish</button>
</form>
```

Check the session, CSRF token, form schema, current revision and permission for the specific action on every submission. A hidden button or field provides no authorization. Keep previews private and outside shared caches.

Prefer declarative extensions for content types, relationships, forms, routes, permissions, templates, workflows and queries. For example, a proposed extension format could express a product catalog as follows.

```toml
[content.product]
label = "Product"
route = "/products/{slug}"

[content.product.fields.name]
type = "text"
required = true

[content.product.fields.price]
type = "decimal"
minimum = 0

[content.product.fields.description]
type = "richtext"

[permissions.product]
read = "public"
create = "editor"
update = "editor"
delete = "administrator"
```

Validate declarations against site policy before activation. Do not let an extension grant itself privileges. Defer executable third-party extensions. The current Rattle toolchain explicitly warns against verifying hostile code.

## 7. Delivery and performance

Use precomputed routes, compiled templates, bounded buffers, persistent database connections and precompressed public responses where measurements justify them. Keep dynamic pages available for administration and personalized content.

Record dependencies as pages render. Editing an article may affect its URL, homepage, category pages, author archive, related articles, feeds, sitemap and search index. Regenerate affected outputs and publish a consistent version. Treat withdrawal of public access as urgent. Block stale public delivery while invalidation is pending, including at any CDN, or state the maximum stale exposure explicitly.

### Benchmark plan

Compare identical sites with 1,000, 10,000 and 100,000 articles. Include WordPress without a page cache, WordPress with an object cache, full-page caching, Rattle dynamic rendering and Rattle pre-generated responses. Compare like-for-like transport, hardware, content and cache conditions. Measure both cold and warm runs.

| Metric | Initial target, unmeasured |
|---|---:|
| Cached public response, server processing | Under 1 ms |
| Simple in-memory dynamic page | Under 5 ms |
| Dynamic page with local database access | Under 20 ms |
| Database queries per cached public hit | 0 |
| Single-page regeneration | Under 100 ms |
| Small publication change visible | Under 2 seconds |

Report median, p95 and p99 latency, throughput, CPU, peak memory, errors, build duration, publication lag, withdrawal lag and rendering fidelity. Test slow clients, interrupted writes and database failures. Record proof-checking time separately. Anthropic's preliminary compression benchmark provides no CMS speed estimate.

Existing references include [Simply Static](https://wordpress.org/plugins/simply-static/) for WordPress export, [Astro](https://astro.build/) for content-driven rendering, [Hugo](https://gohugo.io/) and [Zola](https://www.getzola.org/) for native generation, and [Directus](https://directus.io/) for existing SQL databases. The research opportunity is to combine compatibility and delivery performance with explicitly proved application properties.

## 8. Repository structure

The code today:

```text
rattle-web/
├── http/          HTTP/1.1 library: reader, parser, framing, replies (src/, specs/, proofs/)
├── web/           the plain HTTP demo server (Milestone 1, loopback)
├── tls/           TLS 1.3: ChaCha20-Poly1305, AES-GCM, X25519, ML-KEM-768 (the server's half), SHA-3, P-256, P-384 (checks only), SHA-256, SHA-384, certificate chains, handshake (and the client's side of it), records, resumption, ALPN
├── tlsweb/        the HTTPS server: event loop, connections, timeouts, files, PHP, logs
├── port80/        the plain HTTP program: redirects and certificate challenges
├── certs/         the program that gets and renews certificates
├── authority/     its connection to the certificate authority, and its work in order
├── acme/          what is said to the authority, and heard (ACME)
├── h2/            HTTP/2: frames, connection engine, HPACK, served by tlsweb
├── fcgi/          FastCGI, for PHP through PHP-FPM
├── gzip/          compression
├── garden/        echo server for the HTTP Garden differential tests (never deployed)
├── conformance/   requirements matrix and external suite results
├── tests/         end-to-end socket tests
├── rigs/          WordPress and Joomla behind the server and behind nginx, compared
├── plans/         plans, and the progress log in done/HTTP-PLAN.md
├── docs/          the guide, the configuration, the list of proofs, how to work on it
└── tools/         build, checks and release
```

The structure proposed for the full project:

```text
rattle-web/
├── runtime/       network, connections, HTTP, routing, compression, cache
├── security/      authentication, sessions, permissions, validation
├── database/      typed queries, transactions, MySQL and PostgreSQL clients
├── rendering/     HTML, templates, forms, assets and escaping
├── cms/           content, taxonomy, media, users, revisions, publishing
├── adapters/      WordPress, Joomla, Drupal, Astro imports, native schema
├── admin/         dashboard, editor and settings
├── proofs/        specifications, invariants and integration theorems
└── tests/         protocol fixtures, compatibility cases and benchmarks
```

Keep the server usable independently of the web framework, and the framework independently of the CMS. These are proposed modules; the first block above is what exists.

## 9. Milestones and decision points

1. **Prove a local HTTP round trip.** Pin the toolchain on compatible Linux. Bind to 127.0.0.1:8080, accept one connection, read a bounded HTTP/1.1 subset, serve one GET route, handle partial writes and close. Reject unsupported framing and ambiguity. Prove parser termination for bounded inputs, route selection and response serialization. Record exactly where the proof stops at I/O.
2. **Build an in-memory editorial workflow.** Implement forms, draft and published views, an authorization model and a revision check. Prove that an editor without publication rights cannot cause a public transition. Test two interleaved clients and failed submissions.
3. **Add persistent storage.** Implement a narrow database protocol subset and a native schema. Verify query construction and reply decoding. Document database transaction assumptions. Test rollback, connection loss and stale permissions.
4. **Serve a WordPress fixture read-only.** Preserve standard posts, pages, media, taxonomy, permalinks, feeds and supported blocks. Compare anonymous output with WordPress. Include password-protected posts, scheduled articles, private content and unsupported plugins.
5. **Complete native administration.** Add authenticated editing, media handling, previews, workflow transitions, audit records and safe publication invalidation. Evaluate Joomla, Drupal and Astro adapters against representative fixtures.
6. **Review deployment readiness.** Resolve transport security, credential handling, resource exhaustion, toolchain maintenance, outstanding proof gaps and independent audit findings. Keep the system experimental while the underlying toolchain remains unsuitable for deployment.

The earlier time estimates for a Rust-based accelerator do not apply to this research program. Estimate the larger project after the first two milestones establish proof effort and the cost of extending Rattle's I/O model.

### Definition of success for the first experiment

Deliver a reproducible build, a local HTTP demonstration, checked proofs, negative tests and an inventory of trusted assumptions. For each claim, identify the specification, supporting proof, tests and uncovered behavior. The most valuable result is knowing whether the theorem ends at an authorized response buffer or reaches the actual write on the intended connection.
