import sqlite3
import json
from datetime import datetime, timedelta

DB_PATH = "incident_brain.db"


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_db()
    c = conn.cursor()

    c.executescript("""
        CREATE TABLE IF NOT EXISTS incidents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            severity TEXT NOT NULL CHECK(severity IN ('critical','warning','info')),
            status TEXT NOT NULL CHECK(status IN ('active','resolved','investigating')),
            service TEXT NOT NULL,
            created_at TEXT NOT NULL,
            resolved_at TEXT,
            description TEXT
        );

        CREATE TABLE IF NOT EXISTS incident_analysis (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            incident_id INTEGER NOT NULL,
            root_cause TEXT,
            confidence_pct INTEGER,
            suspected_deployment TEXT,
            suspected_engineer TEXT,
            engineer_avatar_initials TEXT,
            log_excerpts TEXT,
            suggested_fix TEXT,
            similar_incident_id INTEGER,
            similar_incident_resolution TEXT,
            FOREIGN KEY (incident_id) REFERENCES incidents(id)
        );

        CREATE TABLE IF NOT EXISTS postmortems (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            incident_id INTEGER NOT NULL,
            content TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY (incident_id) REFERENCES incidents(id)
        );

        CREATE TABLE IF NOT EXISTS integrations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            icon_class TEXT,
            status TEXT NOT NULL CHECK(status IN ('connected','disconnected')),
            last_sync TEXT
        );
    """)
    conn.commit()

    # Check if already seeded
    existing = c.execute("SELECT COUNT(*) FROM incidents").fetchone()[0]
    if existing > 0:
        conn.close()
        return

    now = datetime.utcnow()

    def ts(minutes_ago=0, hours_ago=0, days_ago=0):
        delta = timedelta(minutes=minutes_ago, hours=hours_ago, days=days_ago)
        return (now - delta).strftime("%Y-%m-%d %H:%M:%S")

    # ── Incidents ──────────────────────────────────────────────────────────────
    incidents = [
        (
            "Payment Service Latency Spike",
            "critical", "active", "payment-service",
            ts(minutes_ago=47),
            None,
            "P99 latency on the payment service has spiked to 8.4 seconds, up from a baseline of 120ms. "
            "Transaction success rate has dropped to 61%. Customers are experiencing checkout failures."
        ),
        (
            "Auth Token Validation Failures",
            "critical", "investigating", "auth-service",
            ts(hours_ago=2),
            None,
            "Approximately 43% of authentication requests are failing with JWT signature validation errors. "
            "Users are being logged out unexpectedly and unable to re-authenticate."
        ),
        (
            "Database Connection Pool Exhausted",
            "warning", "investigating", "postgres-primary",
            ts(hours_ago=3),
            None,
            "The PostgreSQL primary instance has reached max_connections (100/100). "
            "New connection attempts are being rejected, causing cascading failures in dependent services."
        ),
        (
            "CDN Cache Miss Rate Elevated",
            "warning", "resolved", "cdn-edge",
            ts(hours_ago=6),
            ts(hours_ago=4),
            "CDN cache miss rate climbed to 98%, up from a normal 12%. "
            "Origin servers are receiving full traffic load, causing elevated response times globally."
        ),
        (
            "Memory Leak in Recommendation Engine",
            "warning", "resolved", "ml-recommender",
            ts(days_ago=1),
            ts(hours_ago=20),
            "The ML recommendation service is exhibiting a memory leak. "
            "Pod memory usage is growing at approximately 50MB/hour and pods are OOMKilled every 6-8 hours."
        ),
        (
            "S3 Bucket Access Denied Errors",
            "info", "resolved", "media-storage",
            ts(days_ago=2),
            ts(days_ago=1, hours_ago=22),
            "Media upload and retrieval operations are returning 403 Access Denied errors from S3. "
            "User profile images and media attachments are failing to load."
        ),
        (
            "API Gateway 502 Errors",
            "critical", "resolved", "api-gateway",
            ts(days_ago=3),
            ts(days_ago=2, hours_ago=21),
            "The API Gateway is returning 502 Bad Gateway errors for approximately 35% of requests. "
            "Downstream services are unreachable intermittently."
        ),
        (
            "Redis Cache Eviction Rate High",
            "warning", "resolved", "cache-layer",
            ts(days_ago=4),
            ts(days_ago=3, hours_ago=20),
            "Redis is evicting cache entries at an abnormally high rate due to memory pressure. "
            "Cache hit rate has dropped from 94% to 31%, causing increased database load."
        ),
    ]

    c.executemany(
        "INSERT INTO incidents (title, severity, status, service, created_at, resolved_at, description) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        incidents
    )
    conn.commit()

    # ── Analysis ───────────────────────────────────────────────────────────────
    analyses = [
        # INC-001
        (
            1,
            "Database query performance degradation caused by missing index on transactions table after schema migration. "
            "Queries that previously executed in <10ms are now performing full table scans averaging 2.3 seconds.",
            94,
            "deploy-payment-v2.4.1 (commit a3f8c2d)",
            "Sarah Chen",
            "SC",
            json.dumps([
                "[ERROR] 2024-01-15 14:23:11 payment-service: Query timeout after 30000ms - SELECT * FROM transactions WHERE user_id=? AND status='pending'",
                "[WARN]  2024-01-15 14:23:09 payment-service: Slow query detected (2847ms): transactions table scan",
                "[ERROR] 2024-01-15 14:22:58 payment-service: Connection pool exhausted - waiting for available connection (pool_size=20, active=20)",
                "[INFO]  2024-01-15 14:20:01 deploy-agent: Migration 0042_add_payment_metadata applied successfully"
            ]),
            "Add a composite index on the transactions table:\n\nCREATE INDEX CONCURRENTLY idx_transactions_user_status ON transactions(user_id, status);\n\nThis should restore query performance to baseline. Additionally, roll back migration 0042 if the index creation takes more than 5 minutes, as the table lock may worsen the incident.",
            7,
            "INC-007 was resolved by adding a missing index on the orders table after a similar schema migration. Resolution time was 23 minutes."
        ),
        # INC-002
        (
            2,
            "JWT secret key rotation was partially applied — 3 of 7 auth service pods are still using the old signing key, "
            "causing token validation failures for ~43% of authentication requests.",
            89,
            "deploy-auth-v3.1.0 (commit b7d4e91)",
            "Marcus Rodriguez",
            "MR",
            json.dumps([
                "[ERROR] 2024-01-15 12:45:33 auth-service-pod-3: JWT validation failed: signature verification failed for token issued by auth-service-pod-1",
                "[ERROR] 2024-01-15 12:45:31 auth-service-pod-5: Invalid token signature - key_id: jwt-key-v2, expected: jwt-key-v3",
                "[WARN]  2024-01-15 12:44:12 k8s-controller: Rolling update paused - 3/7 pods pending restart",
                "[INFO]  2024-01-15 12:40:00 vault-agent: Secret rotation initiated for jwt-signing-key"
            ]),
            "Force restart the remaining 3 auth service pods to pick up the new JWT signing key from Vault.\n\nRun: kubectl rollout restart deployment/auth-service -n production\n\nMonitor pod startup and verify all 7 pods report jwt-key-v3 in their health endpoint before closing the incident.",
            3,
            "A similar partial secret rotation occurred last quarter. Was resolved by forcing a full deployment rollout. Resolution time was 18 minutes."
        ),
        # INC-003
        (
            3,
            "Unoptimized ORM query in the reporting module is holding database connections open for extended periods "
            "(avg 45 seconds) due to missing connection.close() calls in error handling paths.",
            78,
            "deploy-reporting-v1.8.3 (commit c2a1f55)",
            "Priya Patel",
            "PP",
            json.dumps([
                "[ERROR] 2024-01-15 11:30:44 postgres-primary: max_connections reached (100/100) - rejecting new connections",
                "[WARN]  2024-01-15 11:30:40 reporting-service: Database query executing for 45234ms - report_id: RPT-8821",
                "[ERROR] 2024-01-15 11:29:55 api-gateway: 503 Service Unavailable - upstream postgres-primary connection refused",
                "[DEBUG] 2024-01-15 11:28:00 reporting-service: Starting large report generation for enterprise client acme-corp"
            ]),
            "Immediately run the following to free stuck connections:\n\nSELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE state = 'idle in transaction' AND query_start < NOW() - INTERVAL '5 minutes';\n\nThen deploy hotfix to reporting service to add proper connection cleanup in exception handlers. Consider reducing max report size or adding async processing for large reports.",
            None,
            "Similar connection pool exhaustion occurred 6 weeks ago due to a long-running analytics query. Was resolved by killing idle connections and adding a query timeout of 30 seconds. Resolution time was 31 minutes."
        ),
        # INC-004
        (
            4,
            "Cache-Control headers were accidentally removed from API responses during a middleware refactor, "
            "causing CDN to treat all responses as non-cacheable and forward every request to origin.",
            97,
            "deploy-api-v5.2.0 (commit f9e3b44)",
            "James Liu",
            "JL",
            json.dumps([
                "[WARN]  2024-01-15 08:12:44 cdn-edge: Cache miss rate exceeded threshold (98.2%) - origin shield activated",
                "[ERROR] 2024-01-15 08:12:40 origin-lb: Request rate 4200 req/s exceeds capacity (3000 req/s) - throttling",
                "[INFO]  2024-01-15 08:10:01 deploy-agent: deploy-api-v5.2.0 rolled out to production (100% traffic)",
                "[DEBUG] 2024-01-15 08:09:55 api-middleware: ResponseHeaderMiddleware refactored - cache headers module removed"
            ]),
            "Re-add Cache-Control headers to the API middleware. The headers were removed in the middleware refactor. "
            "Deploy a hotfix that restores: Cache-Control: public, max-age=300 for static resources and Cache-Control: private, no-cache for authenticated endpoints. "
            "CDN cache should warm up within 5-10 minutes after the fix is deployed.",
            None,
            "Resolved by re-adding Cache-Control headers to the API middleware and redeploying. CDN cache warmed up within 8 minutes. Resolution time was 22 minutes."
        ),
        # INC-005
        (
            5,
            "Python object reference cycle in the feature vector cache preventing garbage collection. "
            "The LRU cache holds references back to the objects that reference the cache, creating a cycle that CPython's "
            "reference counter cannot break. Memory usage growing at ~50MB/hour.",
            85,
            "deploy-ml-v0.9.7 (commit d5c8a12)",
            "Aisha Johnson",
            "AJ",
            json.dumps([
                "[WARN]  2024-01-14 09:45:22 ml-recommender-pod-2: Memory usage at 87% (1.74GB/2GB) - approaching OOM threshold",
                "[ERROR] 2024-01-14 09:45:20 ml-recommender-pod-1: OOMKilled - memory limit exceeded (2GB)",
                "[WARN]  2024-01-14 09:44:00 ml-recommender-pod-2: GC cycle completed but heap not reduced - possible reference cycle",
                "[INFO]  2024-01-14 08:00:01 deploy-agent: deploy-ml-v0.9.7 deployed - feature vector caching enabled"
            ]),
            "Use weakref.WeakValueDictionary instead of a standard dict for the feature vector cache to break the reference cycle. "
            "Alternatively, explicitly call cache.clear() in the object destructor. "
            "Deploy the fix and monitor memory growth rate — it should drop to near-zero after the next GC cycle.",
            None,
            "Resolved by replacing the LRU cache with a WeakValueDictionary and adding explicit cache invalidation. Memory growth rate dropped to 0.2MB/hour. Resolution time was 4 hours 15 minutes."
        ),
        # INC-006
        (
            6,
            "IAM role policy for the media-storage service was inadvertently overwritten during a Terraform apply, "
            "removing the s3:GetObject and s3:PutObject permissions from the service role.",
            92,
            "terraform-apply-infra-v1.4.2 (commit e8b2c77)",
            "Devon Park",
            "DP",
            json.dumps([
                "[ERROR] 2024-01-13 16:22:11 media-storage: S3 AccessDenied: User arn:aws:iam::123456789:role/media-svc is not authorized to perform s3:GetObject",
                "[ERROR] 2024-01-13 16:22:09 media-storage: Failed to retrieve media asset - key: uploads/user-avatars/usr_8821.jpg",
                "[WARN]  2024-01-13 16:20:00 terraform-runner: IAM policy media-storage-s3-policy updated - 2 statements removed",
                "[INFO]  2024-01-13 16:19:55 terraform-runner: terraform apply completed - 3 resources changed"
            ]),
            "Restore the IAM policy by re-running Terraform with the correct policy definition, or manually add the missing permissions via AWS Console: "
            "s3:GetObject, s3:PutObject, s3:DeleteObject on arn:aws:s3:::media-storage-prod/*. "
            "Review the Terraform state diff before the next apply to prevent recurrence.",
            None,
            "Resolved by restoring the IAM policy via Terraform with the correct permissions. Media uploads and retrievals resumed immediately. Resolution time was 47 minutes."
        ),
        # INC-007
        (
            7,
            "Missing database index on the orders table after a schema migration caused query times to spike from 8ms to 4.2 seconds. "
            "The API Gateway upstream health checks began failing, triggering 502 responses.",
            96,
            "deploy-orders-v4.0.1 (commit 9f1d3a8)",
            "Tyler Brooks",
            "TB",
            json.dumps([
                "[ERROR] 2024-01-12 10:15:44 api-gateway: Upstream health check failed for orders-service (timeout after 5000ms)",
                "[ERROR] 2024-01-12 10:15:40 orders-service: Query timeout: SELECT * FROM orders WHERE customer_id=? ORDER BY created_at DESC LIMIT 20",
                "[WARN]  2024-01-12 10:14:22 orders-service: Slow query (4218ms) - orders table sequential scan detected",
                "[INFO]  2024-01-12 10:10:00 deploy-agent: Migration 0089_add_order_fulfillment_fields applied"
            ]),
            "Add the missing index on the orders table:\n\nCREATE INDEX CONCURRENTLY idx_orders_customer_created ON orders(customer_id, created_at DESC);\n\nThis will restore query performance. The API Gateway health checks should pass within 30 seconds of the index being created.",
            None,
            "Resolved by creating the missing composite index on the orders table. Query times returned to 8ms baseline. API Gateway health checks resumed passing. Resolution time was 23 minutes."
        ),
        # INC-008
        (
            8,
            "Redis maxmemory policy set to allkeys-lru with insufficient memory allocation (512MB) for the current dataset size (1.8GB). "
            "Redis is aggressively evicting hot keys to stay within the memory limit.",
            88,
            "deploy-infra-redis-v2.1.0 (commit 7c4e9b1)",
            "Nadia Okonkwo",
            "NO",
            json.dumps([
                "[WARN]  2024-01-11 14:33:55 cache-layer: Eviction rate 8420 keys/sec - memory pressure critical",
                "[ERROR] 2024-01-11 14:33:50 cache-layer: Cache hit rate dropped to 31% (baseline: 94%) - database fallback active",
                "[WARN]  2024-01-11 14:32:00 redis-exporter: used_memory 511MB approaching maxmemory 512MB",
                "[INFO]  2024-01-11 14:00:00 deploy-agent: Redis maxmemory updated to 512MB via config change"
            ]),
            "Increase Redis maxmemory to 2GB to accommodate the current dataset:\n\nredis-cli CONFIG SET maxmemory 2gb\n\nAlso consider changing the eviction policy to volatile-lru to only evict keys with TTLs set, protecting hot session data. "
            "Long-term: evaluate Redis Cluster or adding a replica to distribute memory load.",
            None,
            "Resolved by increasing Redis maxmemory to 2GB and changing eviction policy to volatile-lru. Cache hit rate recovered to 91% within 15 minutes. Resolution time was 38 minutes."
        ),
    ]

    c.executemany(
        "INSERT INTO incident_analysis "
        "(incident_id, root_cause, confidence_pct, suspected_deployment, suspected_engineer, "
        "engineer_avatar_initials, log_excerpts, suggested_fix, similar_incident_id, similar_incident_resolution) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        analyses
    )
    conn.commit()

    # ── Postmortem for INC-001 ─────────────────────────────────────────────────
    postmortem_content = """# Postmortem: Payment Service Latency Spike (INC-001)

**Severity:** Critical  
**Status:** Active  
**Date:** January 15, 2024  
**Duration:** Ongoing (47+ minutes at time of writing)  
**Author:** AI-Generated via Incident Brain  
**Reviewed by:** On-call SRE Team

---

## Executive Summary

At 14:20 UTC on January 15, 2024, the payment service began experiencing severe latency degradation following the deployment of `deploy-payment-v2.4.1`. P99 latency spiked from a baseline of 120ms to over 8.4 seconds within three minutes of the deployment completing. Transaction success rates dropped to 61%, resulting in significant customer-facing checkout failures.

Root cause analysis with 94% confidence identifies a missing composite index on the `transactions` table introduced by migration `0042_add_payment_metadata`. Queries that previously used an index and completed in under 10ms are now performing full sequential table scans averaging 2.3 seconds each, exhausting the connection pool and causing cascading timeouts.

---

## Timeline

| Time (UTC) | Event |
|---|---|
| 14:20:01 | `deploy-payment-v2.4.1` deployment completes; migration `0042_add_payment_metadata` applied |
| 14:20:15 | First slow query alerts fire (P95 latency crosses 500ms threshold) |
| 14:22:58 | Connection pool exhaustion begins (pool_size=20, active=20) |
| 14:23:09 | Slow query warnings flood logs — transactions table full scan detected |
| 14:23:11 | Query timeouts begin (30,000ms threshold exceeded) |
| 14:24:00 | PagerDuty alert fires — payment service P99 > 5s |
| 14:25:30 | On-call engineer acknowledges alert |
| 14:27:00 | Initial investigation begins; deployment correlation identified |
| 14:31:00 | AI root cause analysis completes — missing index identified with 94% confidence |
| 14:35:00 | Incident escalated to payment team lead (Sarah Chen) |
| 14:40:00 | Remediation plan approved — index creation initiated |
| 14:47:00 | Incident Brain postmortem auto-generated |

---

## Root Cause Analysis

### Primary Cause

Migration `0042_add_payment_metadata` added two new columns to the `transactions` table (`payment_metadata JSONB`, `processor_reference VARCHAR(128)`) but did not include a corresponding index update. The existing index `idx_transactions_user_id` covered single-column lookups on `user_id`, but the application's primary query pattern filters on both `user_id` AND `status`:

```sql
SELECT * FROM transactions 
WHERE user_id = ? AND status = 'pending'
ORDER BY created_at DESC;
```

After the migration, the query planner determined that the single-column index was insufficiently selective given the new data distribution introduced by the migration statistics refresh, and fell back to a sequential scan of the full `transactions` table (currently 47.3 million rows).

### Contributing Factors

1. **No query performance testing in staging** — The staging environment has only 50,000 rows in the transactions table, making the performance regression invisible pre-deployment.
2. **Migration review gap** — The migration PR was reviewed for correctness but not for index impact.
3. **No slow query alerting pre-deployment** — There is no automated check that validates query plans before a migration is applied to production.
4. **Connection pool too small** — A pool size of 20 connections is insufficient to absorb the latency spike; a larger pool would have provided more buffer time before cascading failures.

---

## Impact Assessment

| Metric | Baseline | During Incident | Impact |
|---|---|---|---|
| P99 Latency | 120ms | 8,400ms | +6,900% |
| P50 Latency | 45ms | 2,300ms | +4,900% |
| Transaction Success Rate | 99.7% | 61.0% | -38.7% |
| Connection Pool Utilization | 35% | 100% | Exhausted |
| Estimated Failed Transactions | 0/min | ~840/min | — |
| Estimated Revenue Impact | — | ~$12,600/min | — |

**Affected Users:** Approximately 38% of users attempting checkout during the incident window experienced failures or severe degradation.

**Geographic Impact:** Global — all regions affected equally as the issue is at the database layer.

---

## Resolution Steps

1. **Immediate mitigation:** Kill idle-in-transaction connections to free pool capacity:
   ```sql
   SELECT pg_terminate_backend(pid) 
   FROM pg_stat_activity 
   WHERE state = 'idle in transaction' 
   AND query_start < NOW() - INTERVAL '2 minutes';
   ```

2. **Primary fix:** Create the missing composite index concurrently (non-blocking):
   ```sql
   CREATE INDEX CONCURRENTLY idx_transactions_user_status 
   ON transactions(user_id, status);
   ```

3. **Verification:** Confirm query plan uses the new index:
   ```sql
   EXPLAIN ANALYZE SELECT * FROM transactions 
   WHERE user_id = 12345 AND status = 'pending';
   ```
   Expected: `Index Scan using idx_transactions_user_status`

4. **Monitor recovery:** Watch P99 latency and connection pool utilization return to baseline over 5-10 minutes.

5. **Rollback option:** If index creation takes >5 minutes and the table lock worsens the incident, roll back migration 0042 using `flask db downgrade`.

---

## Action Items

| Priority | Action | Owner | Due Date |
|---|---|---|---|
| P0 | Create composite index on transactions(user_id, status) | Sarah Chen | Immediate |
| P1 | Add migration review checklist item for index impact analysis | Platform Team | Jan 17, 2024 |
| P1 | Set up staging environment with production-scale data (or representative sample) | Infrastructure | Jan 22, 2024 |
| P2 | Implement pre-migration query plan validation in CI pipeline | Platform Team | Jan 29, 2024 |
| P2 | Increase payment service connection pool size from 20 to 50 | Sarah Chen | Jan 17, 2024 |
| P3 | Add slow query alerting that fires before deployment completes | Observability Team | Feb 5, 2024 |
| P3 | Document index naming conventions and required index patterns for common query shapes | Platform Team | Feb 12, 2024 |

---

## Lessons Learned

### What Went Well
- **Fast detection:** PagerDuty alert fired within 4 minutes of the deployment completing.
- **AI correlation:** Incident Brain correctly identified the deployment-to-incident correlation and root cause within 11 minutes, significantly faster than manual investigation.
- **Clear escalation path:** The on-call runbook was followed correctly and escalation to the service owner happened promptly.

### What Went Poorly
- **Staging data gap:** The most critical gap is that staging has <0.1% of production data volume. Performance regressions of this type are essentially invisible in staging.
- **Migration review process:** Migrations are reviewed for logical correctness but not for performance impact. A simple `EXPLAIN ANALYZE` on the affected queries in a production-like environment would have caught this.
- **Connection pool sizing:** The pool size of 20 is a legacy configuration that hasn't been revisited as transaction volume has grown 3x over the past year.

### Process Improvements
- Establish a "migration performance review" step in the deployment checklist for any migration touching tables with >1M rows.
- Require `EXPLAIN ANALYZE` output for the top 5 queries on any migrated table to be included in the migration PR.
- Schedule a quarterly review of connection pool sizes against observed peak utilization.

---

*This postmortem was auto-generated by Incident Brain AI. Please review and edit before publishing to the team wiki.*
"""

    c.execute(
        "INSERT INTO postmortems (incident_id, content, created_at) VALUES (?, ?, ?)",
        (1, postmortem_content, ts(minutes_ago=5))
    )
    conn.commit()

    # ── Integrations ──────────────────────────────────────────────────────────
    integrations = [
        ("GitHub",        "fab fa-github",     "connected",    "2 minutes ago"),
        ("Slack",         "fab fa-slack",      "connected",    "1 minute ago"),
        ("AWS CloudWatch","fab fa-aws",         "connected",    "30 seconds ago"),
        ("Datadog",       "fas fa-dog",         "connected",    "45 seconds ago"),
        ("PagerDuty",     "fas fa-bell",        "connected",    "3 minutes ago"),
        ("Jira",          "fab fa-jira",        "disconnected", None),
        ("Splunk",        "fas fa-search",      "disconnected", None),
        ("OpsGenie",      "fas fa-shield-alt",  "disconnected", None),
    ]

    c.executemany(
        "INSERT INTO integrations (name, icon_class, status, last_sync) VALUES (?, ?, ?, ?)",
        integrations
    )
    conn.commit()
    conn.close()
