# 岬岚索具·试压电缆余料交接

基础设施 / 数据库 · SQL 多重集差与实物交接 · 小型纯后端服务

岬岚索具的 8 人试压班把短电缆送到分工位，夜班逐段清点回收入库。纸单上的同款等长短段经常被表格去重，未贴色封会漏对，拿错工位时也常被总米数掩盖。交接岗给各工位签发余料差异。

## 模块

1. 工位领料逐段清单
2. 夜班实收登记
3. 多重集对账
4. 缺料与串位交接
5. 月末分页交接核对

## 核心机制

在 PostgreSQL 用双向 EXCEPT ALL 保留重复和空色封的差异，Python 用多重集独立对照，并为缺件和错位安排复查。

长度为整数米。错位提示只由等长同款同封的跨工位差异推导，需要实物确认。

## 月末分页交接

月底一张交接单有几千段电缆，领料（dispatch）和实收（receipt）分别按页上报。页码可以乱序到达；收齐两边各自报定的页数后才开始核对。

- `POST /api/handoffs` 用 `{"label","dispatch_pages","receipt_pages"}` 开立交接单并声明两边页数。
- `POST /api/handoffs/{id}/pages` 用 `{"side","page","lines"}` 上报一页，`lines` 与整批输入的单段结构相同。
- 同一页重试不重复计件：内容（按多重集）相同返回 `200` 且 `duplicate=true`；内容有出入返回 `409` 退回该页；页码超出报定页数返回 `422`。
- 页内相同的短段照样逐件算，不去重。
- 同工位、同款、同长、同封的件跨页也能抵消，无封（`seal=null`）照算。
- 页数收齐后交接单进入 `reconciling`，由 worker 逐页折算（fold）并落检查点；核对中断后续跑时，已算完的页不再读原始记录。两边算齐才写入差异结果，状态变为 `succeeded`。
- `GET /api/handoffs/{id}` 查看进度（已收/缺失页）和差异证据；`GET /api/handoffs/{id}/export` 在核对完成前返回 `409`，完成后下载 JSON。

每页折算批大小由 `HANDOFF_FOLD_BATCH` 控制（默认 25）。差异证据结构与整批运行一致：`missing`、`surplus`、`relocations`、`action`，并附两边报定页数与总件数。

```json
{
  "side": "dispatch",
  "page": 2,
  "lines": [
    {"bay": "B1", "cable": "H07", "meters": 6, "seal": null},
    {"bay": "B1", "cable": "H07", "meters": 6, "seal": null}
  ]
}
```


## 启动

```bash
cp .env.example .env
docker compose up --build -d --wait
docker compose exec -T backend python -m scripts.seed_demo
```

API 网关 `http://127.0.0.1:18260`。直接后端端口为 `19260`，数据库端口为 `17760`。
查看 `/health`、`/api/profile` 和 `/openapi.json`。各端口默认仅监听本地回环地址。

| 服务 | 职责 |
|---|---|
| gateway | NGINX API 反向代理 |
| backend | Python 3.11、FastAPI、Pydantic、SQLAlchemy |
| worker | SQL 持久队列、业务执行和运行证据 |
| db | PostgreSQL 16 / 输入、任务、证据和审计 |
| redis | Worker 心跳与依赖健康 |

## 演示权限

三个账户共用本地演示密码 `Xuzhe-lab-2026`。关闭 `SEED_DEMO` 后启动时跳过演示种子。
如需接入其他客户端，使用实际配置覆盖示例签名密钥及数据库口令。

| 账户 | 能力 |
|---|---|
| `viewer@demo.local` | 读取输入、任务和下载已完成证据 |
| `operator@demo.local` | 读取并提交输入和执行任务 |
| `admin@demo.local` | 以上权限及读取审计记录 |

## 业务交班剧本

1. 访问 `http://127.0.0.1:18260/health`，确认数据库与 worker 就绪。
2. POST `/api/auth/login` 取得操作员 JWT。随后的鉴权请求使用 `Authorization: Bearer <access_token>`。
3. GET `/api/batches` 获取交班样本 ID，再 GET `/api/batches/{id}` 读取输入和校验和。
4. POST `/api/batches` 保存这次交班快照，请求示例如下。
5. POST `/api/runs` 携带 `{"input_id":"<新批次 ID>"}` 创建后台执行。
6. GET `/api/runs/{id}` 直到状态为 `succeeded`。据交班样本逐段上传 B1、B2 发料和 B1、B3 实收，复查 H07 的 6 米无封段缺 1 件，以及 B3 的 4 米红封段调回 B2 的线索。
7. GET `/api/runs/{id}/export` 下载 JSON。管理员可以从 `/api/audit` 查到创建、排队和完成记录。

```json
{
  "label": "交班验证",
  "data": {
    "dispatch": [
      {
        "bay": "B1",
        "cable": "H07",
        "meters": 6,
        "seal": null
      },
      {
        "bay": "B1",
        "cable": "H07",
        "meters": 6,
        "seal": null
      },
      {
        "bay": "B1",
        "cable": "G12",
        "meters": 9,
        "seal": "blue"
      },
      {
        "bay": "B2",
        "cable": "H07",
        "meters": 4,
        "seal": "red"
      }
    ],
    "receipt": [
      {
        "bay": "B1",
        "cable": "H07",
        "meters": 6,
        "seal": null
      },
      {
        "bay": "B1",
        "cable": "G12",
        "meters": 9,
        "seal": "blue"
      },
      {
        "bay": "B3",
        "cable": "H07",
        "meters": 4,
        "seal": "red"
      }
    ]
  }
}
```

## 目录与配置

- `backend/src/domain/` 包含业务规格、输入、样本和机制实现。
- `backend/src/routes/`、`services/`、`repositories/` 对应接口、执行和存取。
- `backend/src/models.py` 定义用户、批次、任务、运行证据与审计表。
- `backend/src/constants.py` 和 OpenAPI 定义角色与运行状态。任务状态依次为 queued、running、succeeded 或 failed。
- `.env.example` 包含回环端口、数据库驱动、Redis 地址、JWT 与 seed 配置。
- 开发时可以用 `docker compose up -d --build backend worker` 单独迭代 Python 服务。BI 或其他下游可读取导出的 JSON。
- 停止并清除本次演示数据使用 `docker compose down -v --remove-orphans`。

## 许可证

本批项目使用 MIT License，见 LICENSE。
