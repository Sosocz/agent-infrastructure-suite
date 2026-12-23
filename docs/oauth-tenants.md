# Multi-user OAuth boundary (design and offline prototype)

The existing local gateway remains single-principal with exact Host and Origin checks and one product-scoped upstream key. It has no route to TenantPolicy. The separate prototype in integrations/oauth_tenants.py has no listener, client registration, token endpoint or upstream key. It is intentionally excluded from source distributions.

## Request path

1. Configure a separate HTTPS resource and one approved issuer, client and scope per policy. The resource server validates the signed access token before resolving a subject. An unverified kid only selects a local public key. An unknown key fails closed. Provision a bounded snapshot from approved issuer metadata, with atomic rollover and expiry. The prototype uses an injected map and performs no network refresh.
2. Resolve issuer and subject through a trusted account registry on each invocation. Require exactly one active organization binding for this policy. For multiple organizations use a server-managed selection with explicit membership checks. Never infer an organization from tool arguments, an alias or an arbitrary claim.
3. At dispatch, recheck membership, role, product, quotas and revocation inside the backend transaction before setting the tenant context. Bind idempotency to organization, actor and operation. Never forward the incoming bearer, share a manager key or cache an authorization decision across calls. A Grant is an internal decision object and cannot authenticate a network request.
4. A future adapter must reject duplicate headers, validate Host and every supplied Origin, and define an explicit native client policy. Preserve the private profile's mandatory Origin. Delegate authorization code, PKCE, callback issuer and refresh checks to the configured client and authorization server.

## Remaining integration gates

The registry callback, JWKS lifecycle, backend transactional identity, audit logging, client interoperability, bounded revocation latency and real IdP flows need integration review. The local tests cover two subjects, spoofed organization claims, membership withdrawal and manual key rollover. They do not authorize a public listener.
