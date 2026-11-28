-- 聚合接口只读的取数视图（对接 S2-SPACE / S2-CRM 时使用）
-- 只建 VIEW，不改任何业务表结构；聚合服务对数据库的全部权限应为 SELECT。
-- PostgreSQL 16。

CREATE OR REPLACE VIEW dash_v_rentable_unit AS
SELECT
    u.id            AS unit_id,
    u.org_id,
    u.site_id,
    u.floor_id,
    u.code          AS unit_code,
    u.space_type,
    u.capacity      AS seats_capacity,
    u.deleted_at
FROM space_unit u
WHERE u.space_type IN ('PRIVATE_OFFICE', 'OPEN_DESK')
  AND u.capacity > 0;

CREATE OR REPLACE VIEW dash_v_active_lease AS
SELECT
    l.id            AS lease_id,
    l.org_id,
    l.site_id,
    l.unit_id,
    l.member_id,
    l.seats,
    l.start_date,
    l.end_date,
    l.status,
    l.renewal_of
FROM space_lease l
WHERE l.status IN ('ACTIVE', 'RESERVED', 'ENDED');

-- 单元级三态：一条 SQL 即可复核「已租 + 预留 + 空置 = 可租」
CREATE OR REPLACE VIEW dash_v_unit_state AS
SELECT
    u.unit_id,
    u.site_id,
    u.floor_id,
    u.space_type,
    u.seats_capacity,
    COALESCE(SUM(CASE
        WHEN l.status IN ('ACTIVE', 'ENDED')
         AND CURRENT_DATE BETWEEN l.start_date AND l.end_date
        THEN l.seats END), 0) AS leased,
    COALESCE(SUM(CASE
        WHEN l.status = 'RESERVED'
         AND CURRENT_DATE >= COALESCE(l.reserved_on, l.start_date)
         AND CURRENT_DATE <  l.start_date
        THEN l.seats END), 0) AS reserved,
    u.seats_capacity
      - COALESCE(SUM(CASE
            WHEN l.status IN ('ACTIVE', 'ENDED')
             AND CURRENT_DATE BETWEEN l.start_date AND l.end_date
            THEN l.seats END), 0)
      - COALESCE(SUM(CASE
            WHEN l.status = 'RESERVED'
             AND CURRENT_DATE >= COALESCE(l.reserved_on, l.start_date)
             AND CURRENT_DATE <  l.start_date
            THEN l.seats END), 0) AS vacant
FROM dash_v_rentable_unit u
LEFT JOIN dash_v_active_lease l ON l.unit_id = u.unit_id
GROUP BY u.unit_id, u.site_id, u.floor_id, u.space_type, u.seats_capacity;

-- 自检：任何一行返回即代表三态之和不等于可租工位（应为 0 行）
-- SELECT * FROM dash_v_unit_state
--  WHERE leased + reserved + vacant <> seats_capacity;
