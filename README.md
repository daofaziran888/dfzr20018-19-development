# 中药材种植溯源管理平台

种植户、质检员和采购商协作管理中药材从种源选育、田间管理、采收加工到流通溯源的全链条数据，确保每批药材可追溯至具体地块与农事操作。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
│   ├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/views/AccompanyDocView.vue   随货溯源文件专用视图（箱级签发/补印/签领/核销）
│   ├── src/data/modules.ts              业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/routers/accompany_doc.py 随货溯源文件专用接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 种源管理 | `seed_source` | 种源档案 | 品种名称、种源产地、供应单位 |
| 地块台账 | `plot` | 种植地块 | 地块编号、面积亩数、土壤类型 |
| 农事记录 | `cultivation` | 农事台账 | 操作类型、操作日期、使用农资 |
| 农药施用 | `pesticide` | 施药记录 | 农药名称、稀释倍数、施用面积 |
| 施肥管理 | `fertilizer` | 施肥记录 | 肥料名称、施用量、施用方式 |
| 灌溉排涝 | `irrigation` | 灌溉记录 | 灌溉方式、用水量、灌溉时段 |
| 生长观测 | `growth` | 观测记录 | 观测日期、株高厘米、叶片数 |
| 采收记录 | `harvest` | 采收批次 | 采收日期、采收部位、鲜重公斤 |
| 产地加工 | `processing` | 加工记录 | 加工方法、加工日期、成品名称 |
| 质量检测 | `quality_test` | 检测报告 | 检测项目、检测标准、检测结果 |
| 仓储管理 | `warehouse` | 入库记录 | 批次编号、入库数量、仓储条件 |
| 溯源码 | `trace_code` | 溯源码 | 溯源码号、关联批次、生成日期 |
| 随货溯源文件 | `accompany_doc` | 盖章联 | 随车编号、指定车辆、车封编号、当前版本 |
| 认证管理 | `certification` | 认证档案 | 认证类型、认证机构、发证日期 |
| 采购订单 | `purchase` | 订单 | 采购商、药材品种、订购数量 |
| 出库发运 | `shipment` | 发运单 | 发运批次、承运单位、发运日期 |
| 退货处理 | `return_order` | 退货单 | 退货原因、退货数量、申请日期 |
| 行情监测 | `price_trend` | 行情数据 | 药材品种、市场报价、报价日期 |
| 产量年报 | `annual_output` | 年报统计 | 统计年度、总产量公斤、平均亩产 |

## 随货溯源文件（盖章联）

随货签发的检测文件，挂在溯源码与出库发运之间，状态流转为
`草稿 → 已签发 → 已签领 → 已核销`（可撤回）。每份盖章联对应一辆车（一个车封），
逐箱写明实际车封、装箱溯源码（标签）和采信检测报告（样品）。

| 接口 | 说明 |
| --- | --- |
| `POST /api/accompany_doc/by-no/{随车编号}/issue` | 签发，逐箱固化车封/标签/样品与初次签发快照 |
| `POST /api/accompany_doc/by-no/{随车编号}/reprint` | 补印更正某箱采信报告，旧版快照保留，版本递增 |
| `POST /api/accompany_doc/by-no/{随车编号}/sign` | 司机持纸联签领，逐箱核对车封、标签与报告覆盖 |
| `POST /api/accompany_doc/by-no/{随车编号}/write-off` | 出库核销，箱/码/样品写入车封回执 |
| `GET /api/accompany_doc/verify?doc_no=&box_no=` | 旧联+新标时判断原联能否验本箱，还是需取续联 |
| `GET /api/accompany_doc/by-no/{随车编号}/snapshot` | 以原随车编号取回初次签发样品与标签 |
| `GET /api/accompany_doc/export-vehicle?seal=` | 车队按指定车辆（车封）导出随货证明，只含本车箱 |

关键规则：

- 同批货分两车时各自签发盖章联，每份只覆盖进入本车的箱；同一物理箱不得跨车封重复装车
  （溯源码为批次级，多箱可共用同一码号，互斥以箱号为准）。
- 检测报告须「实际覆盖」该箱：报告已确认，且为标签绑定报告或同采收批次的复检报告；
  补印只能更正到确实覆盖本箱的报告，不能借补印采信无关报告。
- 补印后当前版本才是有效签领凭据，旧联仅用于对照当时交接；签领时旧纸联报告会被拒收。
- 核销只把签领通过的箱写入车封回执。

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。
- 资源路由中的固定路径（`cross/refs/trace/chains`）必须排在动态路径
  `/{module}/{entry_id}` 之前，否则两段式静态路径会被动态路由抢先匹配。
