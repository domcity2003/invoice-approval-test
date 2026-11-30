-- The event snapshots preserve what the reviewer saw, even when later evidence changes.
CREATE OR REPLACE VIEW review_exceptions AS
SELECT e.id AS event_id, e.case_id, e.action AS review_action, e.reviewer, e.created_at,
       f.value->>'code' AS finding_code, f.value->>'action' AS policy_action,
       f.value->>'message' AS finding_message,
       (f.value->'evidence_ids')::VARCHAR[] AS evidence_ids,
       (e.snapshot::JSON->'result'->>'unsupported_cents')::BIGINT AS case_unsupported_cents
FROM events AS e, LATERAL json_each(e.snapshot::JSON->'result'->'findings') AS f
WHERE e.action <> 'EVIDENCE_ADDED';

CREATE OR REPLACE VIEW exception_summary AS
SELECT finding_code, policy_action, COUNT(*) AS finding_count,
       COUNT(DISTINCT event_id) AS review_count, COUNT(DISTINCT case_id) AS case_count
FROM review_exceptions
GROUP BY finding_code, policy_action;
