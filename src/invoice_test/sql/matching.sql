-- One validated case enters as JSON. The query returns control flags and receipt-backed balances.
WITH input AS (SELECT ?::JSON AS body),
header AS (
    SELECT body, (body->>'as_of') AS cutoff,
           (body->'po'->>'id') AS po_id, (body->'po'->>'vendor_id') AS po_vendor,
           body->'invoice' AS invoice
    FROM input
),
po_lines AS (
    SELECT (line.value->>'id') AS id, (line.value->>'item') AS item,
           (line.value->>'unit') AS unit, ((line.value->>'quantity'))::BIGINT AS quantity,
           ((line.value->>'unit_price_cents'))::BIGINT AS price
    FROM header, LATERAL json_each(body->'po'->'lines') AS line
),
invoice_lines AS (
    SELECT line.key::INTEGER AS ordinal, (line.value->>'po_line_id') AS po_line_id,
           (line.value->>'item') AS item, (line.value->>'unit') AS unit,
           ((line.value->>'quantity'))::BIGINT AS quantity,
           ((line.value->>'unit_price_cents'))::BIGINT AS price
    FROM header, LATERAL json_each(invoice->'lines') AS line
),
receipt_rows AS (
    SELECT r.key::INTEGER AS ordinal, (r.value->>'po_line_id') AS po_line_id,
           ((r.value->>'quantity'))::BIGINT AS quantity, (r.value->>'recorded_at') <= cutoff AS visible,
           (p.id IS NULL OR (r.value->>'po_id') <> h.po_id OR (r.value->>'vendor_id') <> h.po_vendor
               OR (r.value->>'item') <> p.item OR (r.value->>'unit') <> p.unit) AS conflict
    FROM header AS h
    CROSS JOIN LATERAL json_each(h.body->'receipts') AS r
    LEFT JOIN po_lines AS p ON ((r.value->>'po_line_id')) = p.id
),
prior_rows AS (
    SELECT p.key::INTEGER AS ordinal, p.value->'invoice' AS prior_invoice,
           (p.value->>'recorded_at') <= cutoff AS visible,
           (p.value->>'status') = 'APPROVED' AND (p.value->'invoice'->>'po_id') = h.po_id AS approved_po,
           (p.value->>'status') <> 'VOID' AND (p.value->'invoice'->>'vendor_id') = (h.invoice->>'vendor_id')
               AS duplicate_candidate,
           (p.value->'invoice'->>'vendor_id') = h.po_vendor AS po_vendor_matches,
           (p.value->'invoice'->>'po_id') = (h.invoice->>'po_id')
               AND (p.value->'invoice'->>'total_cents') = (h.invoice->>'total_cents')
               AND (p.value->'invoice'->>'date') = (h.invoice->>'date') AS same_po_total_date
    FROM header AS h, LATERAL json_each(h.body->'prior_invoices') AS p
),
prior_lines AS (
    SELECT r.ordinal, (l.value->>'po_line_id') AS po_line_id,
           ((l.value->>'quantity'))::BIGINT AS quantity,
           (p.id IS NULL OR (l.value->>'item') <> p.item OR (l.value->>'unit') <> p.unit) AS conflict
    FROM prior_rows AS r
    CROSS JOIN LATERAL json_each(r.prior_invoice->'lines') AS l
    LEFT JOIN po_lines AS p ON ((l.value->>'po_line_id')) = p.id
    WHERE r.visible AND r.approved_po
),
prior_conflicts AS (
    SELECT ordinal, BOOL_OR(conflict) AS conflict FROM prior_lines GROUP BY ordinal
),
prior_flags AS (
    SELECT r.ordinal,
           r.visible, r.duplicate_candidate
               AND r.ordinal IN (SELECT UNNEST(?::INTEGER[])) AS exact_duplicate,
           r.duplicate_candidate AND r.same_po_total_date AS possible_duplicate,
           r.approved_po AND (NOT r.po_vendor_matches OR COALESCE(l.conflict, false))
               AS conflict
    FROM prior_rows AS r LEFT JOIN prior_conflicts AS l USING (ordinal)
),
invoice_flags AS (
    SELECT i.ordinal, p.id IS NULL AS missing,
           i.item <> p.item OR i.unit <> p.unit AS item_conflict,
           i.price <> p.price AS price_mismatch
    FROM invoice_lines AS i LEFT JOIN po_lines AS p ON i.po_line_id = p.id
),
received AS (
    SELECT po_line_id, SUM(quantity) AS quantity FROM receipt_rows
    WHERE visible AND NOT conflict GROUP BY po_line_id
),
approved AS (
    SELECT l.po_line_id, SUM(l.quantity) AS quantity
    FROM prior_lines AS l JOIN prior_rows AS r USING (ordinal)
    WHERE r.po_vendor_matches GROUP BY l.po_line_id
),
billed AS (
    SELECT po_line_id, SUM(quantity) AS quantity, MIN(ordinal) AS first_line
    FROM invoice_lines GROUP BY po_line_id
),
balances AS (
    SELECT p.id AS line_id, p.item, p.quantity AS ordered,
           COALESCE(r.quantity, 0) AS received, COALESCE(a.quantity, 0) AS previously_approved,
           GREATEST(0, LEAST(p.quantity, COALESCE(r.quantity, 0)) - COALESCE(a.quantity, 0)) AS available,
           b.quantity AS billed, GREATEST(0, billed - available) * p.price AS unsupported_cents,
           b.first_line
    FROM billed AS b JOIN po_lines AS p ON b.po_line_id = p.id
    LEFT JOIN received AS r ON b.po_line_id = r.po_line_id
    LEFT JOIN approved AS a ON b.po_line_id = a.po_line_id
),
invoice_totals AS (
    SELECT SUM(quantity * price) AS line_total FROM invoice_lines
)
SELECT (invoice->>'currency') <> 'USD' OR ((invoice->>'other_charges_cents'))::BIGINT <> 0 AS scope_conflict,
       (invoice->>'vendor_id') <> po_vendor OR (invoice->>'po_id') <> po_id AS reference_conflict,
       line_total + ((invoice->>'other_charges_cents'))::BIGINT AS calculated_total,
       ((invoice->>'total_cents'))::BIGINT <> calculated_total AS total_mismatch,
       (SELECT LIST(STRUCT_PACK(visible := visible, exact_duplicate := exact_duplicate,
                                possible_duplicate := possible_duplicate, conflict := conflict)
                    ORDER BY ordinal) FROM prior_flags) AS priors,
       (SELECT LIST(STRUCT_PACK(visible := visible, conflict := conflict) ORDER BY ordinal)
        FROM receipt_rows) AS receipts,
       (SELECT LIST(STRUCT_PACK(missing := missing, item_conflict := item_conflict,
                                price_mismatch := price_mismatch) ORDER BY ordinal)
        FROM invoice_flags) AS lines,
       (SELECT LIST(STRUCT_PACK(line_id := line_id, item := item, ordered := ordered,
                                received := received, previously_approved := previously_approved,
                                available := available, billed := billed, unsupported_cents := unsupported_cents)
                    ORDER BY first_line) FROM balances) AS line_balances
FROM header CROSS JOIN invoice_totals;
