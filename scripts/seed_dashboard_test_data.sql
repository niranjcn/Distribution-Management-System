-- Idempotent test data for the dashboard distribution analytics.
-- Adds "available" (in-hand) devices for two sub-distributors so the
-- distributed / remaining split has non-zero values in both buckets.
-- Safe to re-run: only rows with the TEST-DMS- prefix are replaced.

DELETE FROM devices WHERE device_id LIKE 'TEST-DMS-%';

INSERT INTO devices (
    device_id, device_type, model, serial_number, mac_address, manufacturer,
    status, current_location, current_holder_id, current_holder_name,
    current_holder_type, created_at, updated_at
)
SELECT
    CONCAT('TEST-DMS-', LPAD(n.n, 4, '0')),
    CASE
        WHEN n.n <= 65 THEN 'Switch'
        WHEN n.n <= 110 THEN 'ONT'
        WHEN n.n <= 130 THEN 'Router'
        ELSE 'Access Point'
    END,
    'TEST-MODEL',
    CONCAT('TEST-SN-', LPAD(n.n, 4, '0')),
    CONCAT('02:00:00:00:', LPAD(HEX(FLOOR(n.n / 256)), 2, '0'), ':', LPAD(HEX(n.n % 256), 2, '0')),
    CASE
        WHEN n.n <= 40 THEN 'Cisco'
        WHEN n.n <= 65 THEN 'MikroTik'
        WHEN n.n <= 95 THEN 'TP-Link'
        WHEN n.n <= 110 THEN 'GX'
        WHEN n.n <= 130 THEN 'Cisco'
        ELSE 'Netgear'
    END,
    'available',
    CASE WHEN n.n <= 110 THEN 'sub1' ELSE 'sub2' END,
    CASE WHEN n.n <= 110 THEN 5 ELSE 6 END,
    CASE WHEN n.n <= 110 THEN 'sub1' ELSE 'sub2' END,
    'sub_distributor',
    NOW(), NOW()
FROM (
    SELECT a.n + b.n * 10 + c.n * 100 + 1 AS n
    FROM (SELECT 0 AS n UNION ALL SELECT 1 UNION ALL SELECT 2 UNION ALL SELECT 3 UNION ALL SELECT 4
          UNION ALL SELECT 5 UNION ALL SELECT 6 UNION ALL SELECT 7 UNION ALL SELECT 8 UNION ALL SELECT 9) a
    CROSS JOIN (SELECT 0 AS n UNION ALL SELECT 1 UNION ALL SELECT 2 UNION ALL SELECT 3 UNION ALL SELECT 4
          UNION ALL SELECT 5 UNION ALL SELECT 6 UNION ALL SELECT 7 UNION ALL SELECT 8 UNION ALL SELECT 9) b
    CROSS JOIN (SELECT 0 AS n UNION ALL SELECT 1 UNION ALL SELECT 2 UNION ALL SELECT 3 UNION ALL SELECT 4
          UNION ALL SELECT 5 UNION ALL SELECT 6 UNION ALL SELECT 7 UNION ALL SELECT 8 UNION ALL SELECT 9) c
) n
WHERE n.n <= 140;

SELECT current_holder_name, device_type, manufacturer, COUNT(*) AS total
FROM devices
WHERE device_id LIKE 'TEST-DMS-%'
GROUP BY current_holder_name, device_type, manufacturer
ORDER BY current_holder_name, device_type, total DESC;
