# 对接点说明（S2-SPACE / S2-CRM）

本仓库按需求「依赖其他工单的接口时，用接口桩或 mock 先行」执行：默认读 `data/site_demo.json`，
**不需要** PostgreSQL、Redis 或任何外部服务即可运行与测试。接真实环境时只替换两个实现，聚合逻辑不动。

## 1. 取数端口

| 端口 | 文件 | 责任 | 真实实现建议 |
| --- | --- | --- | --- |
| `SpaceRepository.get_site(site_id) -> SiteSnapshot` | `app/adapters/ports.py` | 一次读出站点、楼层、可租单元、租约 | SQLAlchemy 2 只读 Session，走 `docs/sql/001_space_readonly_views.sql` 的三个视图 |
| `CrmRepository.list_members(org_id) -> list[Member]` | `app/adapters/ports.py` | 会员主体（续约率按租约算，会员只用于展示） | S2-CRM 只读账号 |
| `LeaseQuery.leases_between(site_id, start, end)` | `app/adapters/ports.py` | 报表侧按区间补拉租约 | 同一只读 Session |

当前实现：`app/adapters/fixture_repo.py` 的 `FixtureSpaceRepository`（读 JSON）与
`InMemorySpaceRepository`（测试持有快照）。替换方式：

```python
from app.api.deps import set_space_repo

class SqlSpaceRepository:
    def __init__(self, session_factory): ...
    def get_site(self, site_id: str):
        # SELECT 组装 SiteSnapshot，不做任何 INSERT/UPDATE/DELETE
        ...

set_space_repo(SqlSpaceRepository(session_factory))
```

## 2. 字段映射

| SiteSnapshot 字段 | 来源表 | 说明 |
| --- | --- | --- |
| `units[].space_type` | `space_unit.space_type` | 枚举值必须与 `app/models/space.py:SpaceType` 一致 |
| `units[].capacity` | `space_unit.capacity` | 工位数，不是面积 |
| `leases[].seats` | `space_lease.seats` | 该租约占用的工位数 |
| `leases[].status` | `space_lease.status` | ACTIVE / RESERVED / ENDED / TERMINATED |
| `leases[].reserved_on` | `space_lease.reserved_on` | 预留起点，缺省按 `start_date` 处理 |

## 3. 与业务员工作台共用口径

口径计算函数全部在 `app/metrics/occupancy.py` 里用 `@metric(code, ...)` 注册，
业务员工作台直接 `from app.metrics import evaluate; evaluate("DASH-OCC-001", site=site, day=day)`，
拿到的是同一个函数、同一个 `CALIBER_VERSION`。两边若各自实现一遍，数字漂移不会被发现。

口径编码：

| code | 名称 | 单位 |
| --- | --- | --- |
| DASH-OCC-001 | 站点期末出租率 | ratio |
| DASH-OCC-002 | 站点月均出租率 | ratio |
| DASH-OCC-003 | 按楼层拆分工位状态 | seat |
| DASH-OCC-004 | 按空间类型拆分工位状态 | seat |
| DASH-OCC-005 | 到期工位数分桶 | seat |
| DASH-OCC-006 | 续约率 | ratio |
| DASH-OCC-007 | 近 12 个月出租率趋势 | ratio |

## 4. 缓存

`app/core/cache.py` 的 `TTLCache` 是进程内最小实现，键为
`(occupancy, CALIBER_VERSION, site_id, date)`。上生产换成 Redis 时保持键结构不变即可；
**键里必须带口径版本**，否则口径调整后两个面板会读到不同版本的缓存副本。
TTL 由环境变量 `OCCUPANCY_CACHE_TTL_SECONDS` 控制（默认 60 秒）。

## 5. 权限

`app/core/permissions.py` 的依赖桩要求 `X-Dash-Actor` 与 `X-Dash-Role` 两个头，
角色必须出现在 `DASH_ALLOWED_ROLES`（默认 `dash_read`）。接入平台 SSO 时把
`occupancy_reader` 换成读取真实 token 的依赖，角色→权限表 `ROLE_PERMISSIONS` 保持不变。

## 6. 配置项

| 环境变量 | 默认值 | 用途 |
| --- | --- | --- |
| `OCCUPANCY_DATASET` | `site_demo` | 夹具数据集名（`data/<name>.json`） |
| `OCCUPANCY_CACHE_TTL_SECONDS` | `60` | 缓存 TTL，0 表示关闭 |
| `DASH_ALLOWED_ROLES` | `dash_read` | 允许访问的角色，逗号分隔 |

密钥一律只从环境变量读取，仓库内不含任何凭证。
