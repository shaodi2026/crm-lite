# crm-lite

零依赖、单文件数据的轻量 CRM：给自由职业者与 1–20 人小销售团队的客户档案、跟进提醒、销售漏斗、管道流转分析、收入预测、客户健康分、去重合并与跟进序列——纯 Python 3.11+ 标准库，数据存一个 JSON 文件，不用装数据库、不用开服务器，脚本和命令行就能驱动。

## 3 步快速上手

```bash
# 1. 直接跑示例（不需要安装任何依赖）
PYTHONPATH=src python3 examples/demo.py

# 2. 建自己的客户库：加客户、记跟进、推进阶段
PYTHONPATH=src python3 -m crm_lite --db crm.json add-customer C001 张伟 --company 杭州云帆贸易 --stage lead --owner 小王 --expected 60000 --tags "华东;重点跟进"
PYTHONPATH=src python3 -m crm_lite --db crm.json add-followup F001 C001 "已发报价单" --date 2026-12-05 --next 2026-12-09 --channel phone
PYTHONPATH=src python3 -m crm_lite --db crm.json stage C001 negotiation --date 2026-12-08

# 3. 看报表：漏斗、管道分析、预测、提醒
PYTHONPATH=src python3 -m crm_lite --db crm.json funnel
PYTHONPATH=src python3 -m crm_lite --db crm.json pipeline
PYTHONPATH=src python3 -m crm_lite --db crm.json forecast
PYTHONPATH=src python3 -m crm_lite --db crm.json reminders --by-owner --ics reminders.ics
```

也可以 `pip install .` 后直接用 `crm-lite` 命令；作为库用时 `from crm_lite import CRMStore, Customer, Stage`。

## 功能表

| 功能 | 说明 |
|---|---|
| 客户档案 | 增删改查、关键词搜索、按阶段/标签/负责人筛选、标签计数与改名 |
| 阶段流转 | 每次阶段变更经校验并记录（成交为终态、流失仅可重开为线索、非法流转明确报错） |
| 跟进与提醒 | 跟进记录（渠道/结果）、逾期/今日到期/即将到期/长期未跟进四类提醒、逾期升级 L1–L3、按负责人汇总、ICS 日历导出 |
| 跟进序列 | 多步触达计划（天数偏移+渠道+模板）、客户入组、到期队列、完成一步自动记一条跟进 |
| 销售漏斗 | 五阶段加流失：各阶段数量、到达数、快照转化率、占比、成交率、流失率 |
| 管道流转分析 | 基于真实阶段历史：各阶段进入数、历史转化率、当前停留与已完成停留时长、流失点、瓶颈阶段 |
| 收入预测 | 按阶段概率加权的管道预测（Decimal 计算、标注估算）、已成交收入单列、缺预计金额的客户计数可见 |
| 客户健康分 | 0–100 分，公式全公开：最近互动 40 + 90 天互动频次 30 + 累计金额 30，分健康/观察/风险/危急四档 |
| 价值分层 | 按累计金额与成交次数分 A/B/C/D，规则可配置 |
| 去重合并 | 邮箱/电话精确匹配、姓名+公司模糊匹配打分分组；合并带审计（字段来源、冲突清单、跟进与历史迁移） |
| 互动时间线 | 单个客户的创建、跟进、阶段变更、活动日志按时间合并展示 |
| CSV 导入导出 | 中英表头别名、字段映射、坏行逐行报行号不中断整批、重复行 error/skip/merge 三策略、按标签/等级/阶段/负责人分群导出 |
| JSON 持久化 | 客户、跟进、阶段历史、活动、序列、合并审计存一个 JSON；0.1 旧格式文件可直接加载 |

## 基准（本机实测）

`PYTHONPATH=src python3 benchmarks/bench.py`，合成数据、固定种子、每项取 3 次最优，本机实测：

| 工作负载 | 时间 | 结果 |
|---|---|---|
| import_csv：5,000 行 | 253.6 ms | imported=5000 errors=0 |
| find_duplicates：2,000 客户 | 1,797.0 ms | groups=710（合成数据故意大量重名） |
| pipeline_report：5,000 客户+历史 | 103.5 ms | transitions=6002 |
| revenue_forecast：5,000 客户 | 13.1 ms | weighted=31702874.37 |
| health_report：5,000 客户 | 32.7 ms | 五档分布齐全 |
| generate_reminders：5,000 客户 | 26.6 ms | reminders=7589 |
| reminders_to_ics：全部提醒 | 285.6 ms | 1,846,172 bytes |

去重是最重的一项（模糊匹配的固有成本）；其余报表在 5,000 客户量级都在百毫秒内。绝对数字随机器而变，脚本可复跑。

## 真实示例

下面是 `PYTHONPATH=src python3 examples/demo.py` 的真实输出，逐字摘录，未做任何改写：

```text
=== customers by tag ===
C001 张伟 杭州云帆贸易 [won]
C002 李娜 上海明州科技 [won]
C008 吴昊 南京金陵医药 [lost]
tag counts: {'华东': 3, '华中': 1, '华北': 2, '华南': 2, '展会线索': 2, '老客户': 2, '西北': 1, '西南': 1, '重点跟进': 2}

=== funnel ===
stage        count  reached  conversion  share
lead             2       10     100.00%  20.0%
contact          2        7      70.00%  20.0%
opportunity      1        5      71.43%  10.0%
negotiation      1        4      80.00%  10.0%
won              3        3      75.00%  30.0%
lost             1        -           -  10.0%
total=10 won_rate=30.00% lost_rate=10.00%

=== tiers ===
tier  count  total_amount  share
A         1     150000.00  10.0%
B         1      42000.00  10.0%
C         2      14500.00  20.0%
D         6          0.00  60.0%
A tier members: ['C001']

=== reminders (today=2026-12-09) ===
[overdue] C004 刘洋 2026-12-08 (overdue 1d): 演示了产品，约定下周二回访
[due] C003 王强 2026-12-09 (due today): 已发报价单，客户在走内部审批
[upcoming] C006 赵磊 2026-12-13 (in 4d): 展会扫码加微信，已发公司介绍
[stale] C002 李娜 2026-08-14 (stale 117d) [L3]: no follow-up since 2026-07-15
[stale] C009 郑爽 2026-09-02 (stale 98d) [L3]: no follow-up since 2026-08-03
[stale] C010 孙丽 2026-11-17 (stale 22d) [L3]: no follow-up since 2026-10-18
ICS export: 6 events, 1670 bytes

=== pipeline flow (stage history) ===
stage        current  entered  hist_conv  dwell_now  dwell_done  lost_from
lead               2       10    100.00%        3.5         2.0          0
contact            2        7     70.00%       29.0         0.0          0
opportunity        1        5     71.43%       19.0        32.0          0
negotiation        1        4     80.00%        5.0         0.0          0
won                3        3     75.00%      155.3         0.0          0
total=10
loss_points: unknown=1
bottleneck: contact

=== revenue forecast (estimate) ===
stage        count  unweighted  weighted
lead             2     8000.00    400.00
contact          2    57000.00   8550.00
opportunity      1    30000.00  10500.00
negotiation      1    60000.00  39000.00
won              3        0.00      0.00
weighted_pipeline=58450.00 unweighted_pipeline=155000.00
realized_won=198500.00 projected_total=256950.00
missing_expected=1 (pipeline customers with no expected_amount; counted as 0)
note: forecast is a probability-weighted estimate, not a guarantee

=== customer health (most at-risk first) ===
C009 郑爽 score=14.0 grade=critical days_since_contact=128
C010 孙丽 score=20.0 grade=critical days_since_contact=52
C002 李娜 score=22.0 grade=critical days_since_contact=147
grade counts: {'critical': 3, 'at_risk': 4, 'watch': 2, 'lost': 1}

=== timeline: C003 ===
2026-11-02 [created] customer created (王强) (initial stage opportunity)
2026-12-04 [stage_changed] stage opportunity -> negotiation (客户在走内部审批)
2026-12-05 [followup] follow-up: 已发报价单，客户在走内部审批 (next: 2026-12-09)

=== duplicate check ===
likely duplicates: ['C003', 'C011'] (max score 0.90)
merged C011 into C003: tags now ['华南', '展会线索', '重点跟进'], conflicts=1

=== follow-up sequence ===
[wechat] C006 赵磊 step 1 2026-12-06 (overdue 3d): 你好赵磊，我是小李，把武汉江城物流的资料发你了

=== segment export: 华东 + won ===
id,name,company,email,phone,tags,stage,total_amount,deal_count,created_at,owner,expected_amount,notes
C001,张伟,杭州云帆贸易,,,华东;老客户,won,150000.00,6,2026-06-01,小王,0.00,
C002,李娜,上海明州科技,,,华东,won,42000.00,3,2026-07-15,小王,0.00,

=== CSV export (first 3 lines) ===
id,name,company,email,phone,tags,stage,total_amount,deal_count,created_at,owner,expected_amount,notes
C001,张伟,杭州云帆贸易,,,华东;老客户,won,150000.00,6,2026-06-01,小王,0.00,
C002,李娜,上海明州科技,,,华东,won,42000.00,3,2026-07-15,小王,0.00,

=== CSV import with a bad row ===
imported: ['C101', 'C103']
error: line 3: unknown stage: 'unknown_stage'
```

## 与同类工具的差异

GitHub 上 topic `crm` 有 9,964 个仓库，头部是 twentyhq/twenty（62,102 星），需求热度分 85——CRM 是成熟赛道，头部产品是多用户 SaaS：Twenty、ERPNext 这类系统功能全面，但要部署服务器、数据库和账号体系，适合有 IT 支持的团队。

crm-lite 的定位不同，差异在三点：

- **零依赖、本地数据**：一个 JSON 文件加 CSV 导入导出就能跑，没有服务器、没有数据库、没有账号注册；数据在自己手里，可直接备份和版本管理。Twenty/ERPNext 是服务端多用户系统，部署和运维成本完全不在一个量级。
- **为脚本化使用而生**：每个功能都有库 API 和命令行子命令，适合接定时任务、周报脚本、机器人工作流；大 CRM 的自动化通常要走其插件或 API 平台。
- **口径全公开**：漏斗、历史转化、健康分、预测概率的公式都写在代码和文档里，可复算；不做黑盒评分。

诚实边界：crm-lite 不是多用户 SaaS 的替代品。没有并发写锁、没有权限体系、没有 Web 界面；团队超过约 20 人、多人同时改同一份数据、或需要移动端协作时，应该用 Twenty/ERPNext 这类系统，或把 crm-lite 当作报表与提醒引擎接在现有系统后面。

## 使用场景

- 自由职业者或小工作室用 Excel 管客户，经常漏跟进、不知道漏斗卡在哪一步。
- 展会、抖音、闲鱼等渠道来的线索需要先录进来打标签、入跟进序列，再按标签分配。
- 老板每周想看漏斗、管道瓶颈和收入预测报表，不想等销售手工做表。
- 从旧 Excel 或其他 CRM 迁移客户名单，需要批量导入并知道哪几行坏了、哪些是重复客户。
- 老客户分层维护：健康分低的自动进入激活名单，长期没跟进的自动提醒。

## 限制

- 单文件 JSON 存储，适合单机或小团队顺序使用；多人同时写同一个文件没有锁和冲突合并，团队协作请一人维护或按人拆文件。
- 漏斗快照转化率按当前阶段计算；历史转化率基于记录的阶段流转——直接导入到后期阶段的客户按「进入过该阶段及之前所有阶段」计，口径在 pipeline 模块文档中写明。
- 健康分与收入预测是透明启发式估算，不是流失预测或收入保证；预测概率可配置，缺预计金额的客户按 0 计并单独计数。
- 提醒是生成清单和 ICS 文件，不会自己发消息；推送到微信、钉钉、邮件需接外部脚本定时调用。
- CSV 导入要求表头能映射出 id 与 name 两列（支持中英别名与显式字段映射）；tags 支持 `;`、`；`、`,`、`、`、`|` 分隔。
- 客户量到十万级时内存模型仍可用，但 JSON 全量读写和去重会变慢，建议届时换数据库版本。

## FAQ

### 这个工具适合多大的销售团队？

适合自由职业者和 1 到 20 人左右的小团队，尤其是还在用 Excel 管客户的阶段。数据存一个 JSON 文件，单人或轮流维护没问题；团队超过 20 人、多人同时改客户资料时，建议看 Twenty、ERPNext 这类多用户系统，或把本工具当作报表和提醒引擎接在现有系统后面。

### 我现在的客户名单在 Excel 里，能导进来吗？

可以。在 Excel 里另存为 CSV 直接导入：表头可以用中文（客户编号、姓名、公司、手机号、阶段、成交金额……）或英文，金额带千分位和 ¥ 符号、日期写成 2026/3/5 都能识别。导不进去的行逐行报行号和原因（表头是第 1 行），好行照常导入；重复编号可选报错、跳过或自动合并。

### 漏斗转化率和管道历史转化率有什么区别？

漏斗是当前快照：到达数指现在处于该阶段或更后阶段的客户数，适合看「现在盘子卡在哪」。管道分析用真实阶段历史：客户哪怕后来退回过，也算进入过他到过的最远阶段，并给出各阶段平均停留天数和流失发生在哪个阶段，适合看「流转效率和卡点」。两个口径在代码里都有明确定义。

### 收入预测准吗？

它是概率加权估算，不是保证：默认概率线索 5%、接触 15%、商机 35%、谈判 65%，乘以每个客户的预计金额求和，已成交收入单独列出。没填预计金额的客户按 0 计并在报表里计数提醒。你可以按自己行业的真实转化率改概率。

### 客户健康分是怎么算的？能改吗？

满分 100：最近一次互动在 7 天内 40 分、30 天内 30 分、60 天内 20 分、90 天内 10 分；90 天内跟进次数按 6 次封顶折 30 分；累计金额 10 万以上 30 分、3 万以上 22 分、5000 以上 14 分、有成交 7 分。75 分以上健康、50 以上观察、25 以上风险、以下危急，流失客户记 0 分。公式写在 health 模块里，阈值是常量，可按需改。

### 去重合并会不会把两个不同客户误合并？

不会自动合并：`find_duplicates` 只按分数分组提示（同邮箱 1.0、同电话 0.95、姓名+公司高度相似 0.85–0.90），合并必须显式调用并生成审计记录，写清哪些字段来自被合并方、哪些冲突值被丢弃。跟进记录、阶段历史和活动日志会迁移到保留的客户名下，不会丢。

### 分层规则能改吗？我们客单价很低，默认门槛太高了。

能改。默认 A 层是累计金额满 10 万且成交满 5 次，低客单价行业可以把门槛降到自己的量级，例如 A 层金额满 5000 且成交满 3 次。用 `TierConfig` 传自己的规则列表即可，层名也可以换成 VIP、普通、新客等说法。

### 提醒能同步到手机日历吗？

能。`reminders --ics reminders.ics` 生成标准 iCalendar 文件，每条提醒一个全天事件，可导入手机或电脑日历；也可以按负责人分组输出清单接自己的推送脚本。

## 变现对接

这个仓库本身免费开源（MIT）。围绕它可以卖的是销售自动化服务，典型说法：

- CRM 搭建与迁移服务：帮客户把 Excel 或旧 CRM 的客户名单清洗、去重后批量导入、定好标签体系和分层规则、培训销售录入跟进，按次收费。导入坏行报行号和去重审计正好是迁移验收的抓手。
- 跟进提醒订阅：用定时任务每天生成逾期和今日到期清单（可按负责人拆分、带升级标记），推送到客户的微信群、钉钉或邮箱，或同步日历，按月订阅收费。核心卖点是漏跟进率下降。
- 漏斗与预测周报自动化：每周自动产出漏斗转化、管道瓶颈、收入预测和健康分变化报表发给老板，替代手工做表，按月收费。
- 客户分层维护包：按 A/B/C/D 分层和健康分设计回访节奏与跟进序列，A 类客户专人维护提醒、危急健康客户自动进入激活名单，适合做增值服务打包。
- 定制集成：把 crm-lite 接到客户现有的表单、企微、短信平台上，线索自动入库打标签入序列，按项目报价。

交付形态可以是命令行加定时脚本起步，客户量上来后再升级为带界面的托管版；开源核心保证客户数据可导出，不锁死。

## 路线图

- 提醒推送插件：邮件、钉钉、飞书、企业微信 webhook 推送。
- 多人协作：SQLite 存储加简单权限，按销售员拆分客户归属。
- 报表导出：漏斗、管道和分层报表导出为 Markdown 或 HTML 周报。
- Web 界面：轻量本地网页版，看板式拖拽漏斗。
- 导入更多格式：Excel 直读、vCard 联系人导入。

## 开发

```bash
PYTHONPATH=src:. python3 -m unittest discover -s tests -v
PYTHONPATH=src python3 examples/demo.py
PYTHONPATH=src python3 benchmarks/bench.py
```

测试含随机对照测试：用独立写的朴素参考实现对漏斗、分层、提醒、去重分组、健康分、收入预测、管道流转和序列到期队列做随机数据对照（种子固定，可复现）。

## 许可证

MIT，见 LICENSE。
