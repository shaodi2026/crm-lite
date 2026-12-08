# crm-lite

轻量客户管理工具，给小销售团队用：客户档案与标签、跟进记录与提醒、销售漏斗统计、客户价值分层、CSV 导入导出。零依赖，纯 Python 3.11+ 标准库，数据存一个 JSON 文件就能跑，不用装数据库、不用开服务器。

## 使用场景

- 3-20 人的小销售团队还在用 Excel 管客户，经常漏跟进、不知道漏斗卡在哪一步。
- 展会、抖音、闲鱼等渠道来的线索需要先录进来打标签，再按标签分配和筛选。
- 老板每周想看一份漏斗和客户分层报表，不想等销售手工做表。
- 从旧 Excel 或其他 CRM 迁移客户名单，需要批量导入并知道哪几行坏了。
- 个人销售或小工作室想给老客户做分层维护：A 类重点维护，长期没跟进的自动提醒。

## 功能

- 客户档案：增删改查、关键词搜索、按阶段筛选。
- 标签管理：给客户打标签、按标签筛选（任一命中或全部命中）、标签计数、标签改名。
- 跟进记录与提醒：记录每次跟进内容和下次跟进日期，自动生成逾期、今日到期、7 天内即将到期、长期未跟进（默认 30 天）四类提醒；已流失客户不进入长期未跟进提醒。
- 销售漏斗：线索到接触、商机、谈判、成交五阶段加流失，输出各阶段数量、到达数、阶段转化率、占比、成交率和流失率。转化率口径见下文限制一节。
- 客户价值分层：按累计成交金额和成交次数分 A/B/C/D 四层，规则可配置（两个条件同时满足才命中该层，按顺序取第一个命中的层）。
- CSV 导入导出：导出全部客户；导入时坏行不中断整批，逐行报行号和原因（表头为第 1 行，第一条数据为第 2 行）。
- 命令行：`crm-lite` 子命令覆盖加客户、列表、加跟进、漏斗、分层、提醒、导入、导出。
- JSON 持久化：客户和跟进记录存一个 JSON 文件，可直接备份和版本管理。

## 安装

不需要安装第三方依赖。两种用法：

```bash
# 方式一：直接用源码（推荐试用）
PYTHONPATH=src python3 examples/demo.py

# 方式二：安装为包
pip install .
crm-lite --help
```

要求 Python 3.11 或更高版本。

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
[stale] C002 李娜 2026-08-14 (stale 117d): no follow-up since 2026-07-15
[stale] C009 郑爽 2026-09-02 (stale 98d): no follow-up since 2026-08-03
[stale] C010 孙丽 2026-11-17 (stale 22d): no follow-up since 2026-10-18

=== CSV export (first 3 lines) ===
id,name,company,email,phone,tags,stage,total_amount,deal_count,created_at,notes
C001,张伟,杭州云帆贸易,,,华东;老客户,won,150000.00,6,2026-06-01,
C002,李娜,上海明州科技,,,华东,won,42000.00,3,2026-07-15,

=== CSV import with a bad row ===
imported: ['C101', 'C103']
error: line 3: unknown stage: 'unknown_stage'
```

命令行用法示例：

```bash
crm-lite --db crm.json add-customer C001 张伟 --company 杭州云帆贸易 --stage won --amount 150000 --deals 6 --tags "华东;老客户"
crm-lite --db crm.json add-followup F001 C001 "回访确认续约意向" --date 2026-11-28 --next 2026-12-20
crm-lite --db crm.json funnel
crm-lite --db crm.json tiers
crm-lite --db crm.json reminders --today 2026-12-09
crm-lite --db crm.json export customers.csv
crm-lite --db crm.json import customers.csv
```

作为库使用：

```python
from datetime import date
from crm_lite import CRMStore, Customer, Stage, funnel_stats

store = CRMStore()
store.add_customer(Customer(id="C001", name="张伟", stage=Stage.WON,
                            total_amount=150000.0, deal_count=6, tags={"华东"}))
print(funnel_stats(store.list_customers()).format_table())
```

## 限制

- 单文件 JSON 存储，适合单机或小团队顺序使用；多人同时写同一个文件没有锁和冲突合并，团队协作请一人维护或按人拆文件。
- 漏斗转化率按当前阶段快照计算：到达数指当前处于该阶段或更后阶段的客户数，流失客户只计入线索到达数，不计入后续阶段。它反映当前盘子结构，不等于历史真实流转转化；要算严格的阶段流转率需要阶段变更历史，本工具暂不记录。
- 分层规则是金额与次数双门槛，规则可配置，但不做 RFM、流失预测等模型。
- 提醒是生成清单，不会自己发消息；要推送到微信、钉钉、邮件需接外部脚本定时调用（见变现对接）。
- CSV 导入要求表头含 id 和 name 两列；tags 用英文分号分隔；stage 可用英文值（lead/contact/opportunity/negotiation/won/lost）或中文标签（线索/接触/商机/谈判/成交/流失）。
- 客户量到十万级时内存模型仍可用，但 JSON 全量读写会变慢，建议届时换数据库版本。

## 变现对接

这个仓库本身免费开源（MIT）。围绕它可以卖的是销售自动化服务，典型说法：

- CRM 搭建与迁移服务：帮客户把 Excel 或旧 CRM 的客户名单清洗后批量导入、定好标签体系和分层规则、培训销售录入跟进，按次收费。导入坏行报行号正好是迁移验收的抓手。
- 跟进提醒订阅：用定时任务每天生成逾期和今日到期清单，推送到客户的微信群、钉钉或邮箱，按月订阅收费。核心卖点是漏跟进率下降。
- 漏斗周报自动化：每周自动产出漏斗转化和分层变化报表发给老板，替代手工做表，按月收费，可加环比对比。
- 客户分层维护包：按 A/B/C/D 分层设计回访节奏，A 类客户专人维护提醒、长期未跟进客户自动进入激活名单，适合做增值服务打包。
- 定制集成：把 crm-lite 接到客户现有的表单、企微、短信平台上，线索自动入库打标签，按项目报价。

交付形态可以是命令行加定时脚本起步，客户量上来后再升级为带界面的托管版；开源核心保证客户数据可导出，不锁死。

## 路线图

- 阶段变更历史：记录每次阶段流转，输出真实流转转化率和平均停留天数。
- 提醒推送插件：邮件、钉钉、飞书、企业微信 webhook 推送。
- 多人协作：SQLite 存储加简单权限，按销售员拆分客户归属。
- 报表导出：漏斗和分层报表导出为 Markdown 或 HTML 周报。
- 去重合并：按手机号、邮箱识别疑似重复客户并合并。
- Web 界面：轻量本地网页版，看板式拖拽漏斗。

## FAQ

### 这个工具适合多大的销售团队？

适合 1 到 20 人左右的小团队，尤其是还在用 Excel 管客户的阶段。数据存一个 JSON 文件，单人或轮流维护没问题；团队超过 20 人、多人同时改客户资料时，建议看路线图里的 SQLite 多人版方向，或把本工具当作报表和提醒引擎接在现有系统后面。

### 我现在的客户名单在 Excel 里，能导进来吗？

可以。在 Excel 里把名单另存为 CSV，保证有 id 和 name 两列，tags 用英文分号分隔，stage 用 lead、contact、opportunity、negotiation、won、lost 或中文阶段名，然后运行 `crm-lite import 名单.csv`。导不进去的行会逐行报行号和原因，改好那几行重新导即可，不会整批失败。

### 漏斗转化率是怎么算的？和我手工算的对不上怎么办？

转化率按当前阶段快照算：某阶段的到达数是当前处于该阶段或更后阶段的客户数，转化率是本阶段到达数除以上一阶段到达数。手工按历史流转算的转化率会不同，因为快照法不追溯客户走过的路。两种口径各有用途：快照法看当前盘子卡在哪，历史法看真实流转效率，后者已列入路线图。

### 分层规则能改吗？我们客单价很低，默认门槛太高了。

能改。默认 A 层是累计金额满 10 万且成交满 5 次，低客单价行业可以把门槛降到自己的量级，例如 A 层金额满 5000 且成交满 3 次。用 `TierConfig` 传自己的规则列表即可，层名也可以换成 VIP、普通、新客等说法。

## 开发

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
PYTHONPATH=src python3 examples/demo.py
```

测试含随机对照测试：用独立写的暴力参考实现对漏斗、分层、提醒结果做随机数据对照（种子固定，可复现）。

## 许可证

MIT，见 LICENSE。
