# 潮谱 · 水写布课堂笔迹消退接席

槐井水写班把可重复使用的水写布分成独立练习条。助教过去按整张布估计何时可以换组，观察课结束时尚未消退的笔迹容易被漏算，临近条区的湿痕还会重新漫进空出的试写区。潮谱按条区预测笔迹消退、隔开跨界湿痕并记录后一组接席。布料、分组、可见度和等待记录均为合成数据。

```sh
cp .env.example .env
docker compose up -d --build --wait
curl -fsS http://127.0.0.1:18496/health
docker compose exec -T backend python -m scripts.seed_demo
```

网关、API、数据库端口为 18496、19496、17996。HTTP 契约见 `/openapi.json`。Nginx、FastAPI、worker、PostgreSQL 和 Redis 均有探活。端口、JWT、数据库密码和 seed 开关在 `.env`。

| 角色 | 演示密码 | 工作 |
|---|---|---|
| operator | `operator-hexin-demo` | 按条区开轮次，登记观察和隔条 |
| admin | `admin-hexin-demo` | 核对下一组和最新合格的消退记录后确认接席 |
| viewer | `viewer-hexin-demo` | 查询布条、等待概率、复查与交接 |

## 一轮练习

1. 09:00，查看同张布 `CLOTH-7` 的南、北区，各自记录排队和观测。北侧轮次 `WRITING-067` 绑定接收组 `GROUP-A04`。
2. 09:06，用 164 条参考估计达到 75% 消退概率的最早分钟。早于该刻的见证被拒。
3. 到建议时间，助教发现邻条湿痕跨界。工单回到复查，同条不能重排。
4. 助教安装模拟隔条 `DIV-STRIP-067`，并在隔开后再测三点对比值 71、78、75。合格后进入待接席。
5. 下一组人员编号出错时系统拒绝接席。管理员核对 `GROUP-A04` 后确认，北条释放。

模型把右删失历史展开成每分钟前仍未消退的人时行，逻辑回归估计离散风险，以 (1-\prod(1-h)) 输出消退累积概率。输入为观察分钟、布纹、通风和笔迹层数。右删失样本到退出为止保留风险行，退出刻不记消退事件。预测仅给出最早观测，实际交接还需同条区和同接收组核验。跨湿区的观测必须补隔条并在隔开后的另一分钟复测。

## 尺面刻度与补量

复查读数按尺面登记满刻度和各笔原始格数，判定前一律归一到千格对比值：`读数 ÷ 满刻度 × 1000`。同一块布换一把满刻度只有一半的尺，读数减半而结论不变（千格尺 140、150、160 与五百格尺 70、75、80 都归一到 140、150、160）。`POST /water-turns/{id}/fade` 接受 `readings`（尺面格数，可带 `ruler_code` / `full_scale`）或旧版 `contrasts`（已归一值）。

- 有残影的布照常拦下，干净的布照常签收；签收后详情里的 `signed_check` 给出凭的是哪一次复查、哪把尺、哪几笔原始读数。
- 满刻度看不清（`scale_legible=false`，或既无尺号也无满刻度）时读数可能代表残影：判为 `unverifiable`，班次进入 `ruler_review`，不能签收。
- 课间只有一个补量名额，由系统按“人数多者优先、同人数按预约先后”安排。`GET /water-turns/recheck-slots/{slot_key}` 给出本次课间谁去补量、谁等回单；各班查自己的预约单（详情里的 `recheck.next_step`）也能看到是 `recheck` 还是 `await_loan_record`。`POST /water-turns/{id}/recheck?slot=...` 只在轮到该班时受理，填写有误的补量不会烧掉名额。
- 等待器材室回单的班次用 `POST /water-turns/{id}/loan` 登记原尺领用记录（`loan_code` 幂等）。回单按原始格数补算归一千格值，只认原纸条；`check_id` 省略时自动归到那张满刻度看不清的原复查。
- 若接班人已凭补量结果签收，迟到的回单仍归原纸条，不改写签收凭据（`zone_transfers.check_id` 不变）；回单送达时断线重试（同一 `loan_code`）不新增回单，也不追加复查。

`/zones/{code}` 读条区，`/water-turns` 管预约、隔条、复查、补量、回单和确认。五组迁移保存券、曲线、笔迹复测、接席与尺面留痕。可本地安装 `backend/requirements.txt`，配置 PostgreSQL 与 Redis，使用 `uvicorn main:app`、`python -m core.queue_worker`。`pytest tests/` 跑不依赖数据库的规格测试，`python -m scripts.bench_rulers` 复算 64 张预约单的第 61 次用时（要求不超过 35 毫秒）。许可证见 `LICENSE`。
