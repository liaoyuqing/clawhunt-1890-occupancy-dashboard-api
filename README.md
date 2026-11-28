# 出租率面板聚合接口（按工位口径）

会员空间平台 · 管理驾驶舱模块 · 工单 S3-DASH-019 的交付实现。
FastAPI + 口径库计算函数注册 + 虚构数据集 + 测试 + OpenAPI 片段。

核心接口：`GET /api/dash/occupancy?site_id=&date=`

## 口径

**出租率 = 已租工位 ÷ 可租工位**，单位为「工位（seat）」而不是面积、也不是房间数。

- 计入分母：独立办公室（`PRIVATE_OFFICE`）、开放工位区（`OPEN_DESK`）
- **不计入分母**：会议室、洽谈室、多功能厅、录音间等共享空间（连分子也不计）
- 单元三态满足不变量 `leased + reserved + vacant == capacity`，逐单元、逐层、全站三级都成立
- 预留区间为 `[reserved_on, start_date)`，到 `start_date` 当天自动转为已租，不会双算也不会出现空窗
- 到期分桶：`delta = (end_date - as_of).days`，闭区间 `0..30` / `31..60` / `61..90`，`delta < 0` 与 `delta > 90` 不入桶
- 月均 = 各日已租工位之和 ÷ 各日可租工位之和（按日加权，未来日期不参与）

## 依赖与运行

Python 3.11+（实测 3.11.9）。**不需要** PostgreSQL、Redis 或任何外部服务：默认数据集是仓库内的 JSON 夹具。

```bash
python -m pip install -r requirements.txt
python -m pytest -q            # 预期末行：69 passed
uvicorn app.main:app --port 8000
```

起服务后打开 `/docs` 可交互调试；`/openapi.json` 是机器可读的接口描述。

取一次完整面板数据（服务已启动，路径为 `/api/dash/occupancy`，查询参数 `site_id` 与 `date`，
两个请求头 `X-Dash-Actor` / `X-Dash-Role` 必填）：

```bash
curl -s -H "X-Dash-Actor: actor-demo" -H "X-Dash-Role: dash_read" \
  "<服务地址>/api/dash/occupancy?site_id=0b1f2c3d-0000-4000-8000-000000000001&date=2026-11-30"
```

不起服务也能取到同一份响应（走 TestClient）：

```bash
python scripts/dump_payload.py     # 完整 JSON，落在 reports/payload.json 的那一份就是它
```

## 一键复现全部检查

```bash
python scripts/run_checks.py
```

它会依次跑 pytest、导入检查、`compileall`、样例响应导出，并把实测数字写进 `reports/summary.json`。
本次交付的实测结果：

| 项目 | 结果 | 证据文件 |
| --- | --- | --- |
| pytest | `69 passed`，退出码 0 | `reports/pytest.log` |
| 用例函数 / 参数化装饰器 | 52 个 `def test_` + 3 处 `parametrize`（展开 69 个用例） | `reports/summary.json` |
| 导入检查 | `import app.main` 退出码 0 | `reports/import-check.log` |
| 语法编译 | `compileall` 退出码 0 | `reports/compileall.log` |
| 样例响应 | 5704 字节，退出码 0 | `reports/payload.json` |
| Python 源码行数 | 2469 行（app 1504 / tests 764 / scripts 187 / conftest 14） | `reports/summary.json` |

## 目录

```
app/
  main.py                 应用装配、统一信封异常处理、请求 ID 中间件
  api/deps.py             仓库 / 缓存 / 日期参数依赖
  api/occupancy.py        GET /api/dash/occupancy、口径目录、缓存统计
  metrics/caliber.py      口径常量：空间类型、分桶窗口、保留位数
  metrics/registry.py     口径库注册表（code -> 函数）
  metrics/occupancy.py    7 个口径计算函数（全部纯函数）
  models/space.py         S2-SPACE / S2-CRM 只读模型
  adapters/ports.py       取数端口（Protocol）
  adapters/fixture_repo.py JSON 夹具实现
  core/envelope.py        统一响应信封
  core/cache.py           带口径版本的 TTL 缓存
  core/permissions.py     权限依赖
data/site_demo.json       虚构房态数据（含共享空间、软删除、换约）
data/boundary_site.json   到期分桶边界专用夹具
tests/                    69 个用例，按 AC 分组
docs/openapi.yaml|json    OpenAPI 3.1 片段
docs/sql/001_space_readonly_views.sql  只读取数视图（对接真实库时用）
docs/integration.md       对接点、字段映射、口径编码表
reports/                  测试日志与实测数字
```

## 接口响应结构

```json
{
  "ok": true,
  "data": {
    "site_id": "...", "site_name": "...", "as_of": "2026-11-30",
    "caliber": {"version": "2026.11.1", "definition": "...", "shared_space_types": ["..."]},
    "summary": {"end_of_period": {"capacity": 124, "leased": 110, "reserved": 5, "vacant": 9, "rate": 0.8871},
                 "month_average": {"month": "2026-11", "days": 30, "rate": 0.8871}},
    "by_floor": [...], "by_space_type": [...],
    "expiry": {"buckets": [...], "cumulative": {"within_30": 8, "within_60": 26, "within_90": 46}},
    "renewal": {"expired_leases": 3, "renewed_leases": 1, "rate": 0.3333},
    "trend": [{"month": "2025-12", "average_rate": 0.1667}, ... 12 项，末项 2026-11 = 0.8871]
  },
  "meta": {"request_id": "req_...", "caliber_version": "2026.11.1", "cache": "miss"}
}
```

## 与业务员工作台共用口径

7 个口径全部用 `@metric(code, ...)` 注册在 `app/metrics/registry.py`，
驾驶舱走 HTTP、业务员工作台走 `evaluate("DASH-OCC-001", site=..., day=...)`，
两边是同一个函数与同一个 `CALIBER_VERSION`。缓存键也带口径版本，口径一改旧缓存自然失效。

## 数据与保密

数据全部虚构：站点名、会员编号（MB-0001 形式）、行业标签都是编造的，不含任何真实企业或个人信息。
仓库内无任何凭证；配置项只从环境变量读取（见 `docs/integration.md` 第 6 节）。

## 只读保证

聚合服务只读 S2-SPACE 与 S2-CRM：接口只注册 GET，取数走 `docs/sql/001_space_readonly_views.sql`
里的三张 VIEW，不对任何业务表做写操作。
