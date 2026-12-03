# 溪桥社区合奏排练服务

领练员先把纸谱录成试排校样，核对每小节的入声点和预计时长，再签出可开练的冻结谱。学员用本地节拍器领拍，暂停讲解后从原位置继续。值班员课后核收实响和换速首执，领练员按封存号复盘。

## 运行

需要 Python 3.11 及其标准库。在项目根目录运行。

```sh
python3 -B -m sessions.http --db rehearsal.sqlite3 --port 8765
python3 -B check_project.py
python3 -B demo.py
```

第一条命令启动 `127.0.0.1` 上的服务。后两条命令可以独立运行，业务回归和演示使用各自的临时库。演示通过 HTTP 提交两小节样例，分别完成单速暂停和边界换速，最后重开同库领取原册。应用启动只建缺失的表，已有草稿、现场和排练册继续可用。样例由演示显式提交。

## JSON HTTP 接口

POST 请求用 JSON 对象。GET 参数放在查询字符串。成功、待核和待结均返回 HTTP 200。标识符为非空字符串，区分大小写。

| 方法与路径 | 输入 | 结果 |
| --- | --- | --- |
| `POST /preview` | `draft_id`, `title`, `bars`, `beat_length` | 校样号 `proof_id`、修订号、拍序 `beat_map`、强拍偏移 `bar_starts`、`total_beats`、`duration` |
| `POST /publish` | `proof_id`, `publish_id` | 冻结谱 `edition_id` 及其完整校样内容 |
| `POST /open` | `edition_id`, `opening_id` | `run_id`、当前 `state`、固定 `edition` |
| `POST /local` | `run_id`, `action`, `at` | 现场 `position` 和本次 `cues`。动作可为 `advance`、`pause` 或 `resume` |
| `POST /change` | `run_id`, `order_id`, `beat_length` | `state` 为 `pending` 或 `confirmed`，以及 `receipt` |
| `GET /status?order_id=…` | 换速原号 | 待核或原首执。查单只取证，续投沿用 `change` |
| `GET /heard?run_id=…` | 排练号 | `run_id` 和按实响顺序保存的 `cues` |
| `POST /close` | `run_id`, `close_id` | `state` 为 `waiting` 或 `closed`，并返回 `book_id` 和 `book`。待结时两者为空 |
| `GET /book?book_id=…` | 封存号 | 固定排练册，含 `edition`、`cues` 和 `receipts` |

以下样例可作为 `/preview` 的请求体。

```json
{"draft_id":"river-song","title":"溪桥练习曲","bars":[{"meter":"3/4","beats":3},{"meter":"3/4","beats":3}],"beat_length":4}
```

拍号分子是正整数，分母是正的二次幂。每小节实排拍数 `beats` 是正整数，由排练安排给出。每小节首拍为强拍。小节首拍偏移等于前置拍数乘拍长，预计时长等于总拍数乘拍长。拍长和时刻可用 JSON 整数或形如 `"3/2"` 的整数比输入。时刻须非负，拍长须为正。输出时值为既约分数字符串，整值如 `"4"`。布尔、浮点、空值和零分母均拒绝。拍序、小节号和小节内拍号从 1 起算，相位 `phase` 为当前拍已走比例，未起拍的 `beat` 为 0。

复投相同规范内容的草稿返回当前校样。内容变化会生成新修订，旧校样无法用于新发布。已成功的发布原号仍可复领原冻结谱。开场原号同谱复用已有排练和现场。开场创建空现场，首次进行有效推进时从时刻 0 结算第一拍。`local` 用指定时刻推进本地时钟。暂停先结算到点拍，暂停期间只移动本地水位。恢复沿用暂停时的相位。同刻重复操作无重复提示，谱尾后的推进无新增提示。

正常换速在运行中的实际主拍到点时办理。服务默认在节拍器当前水位投递，先调用 `local` 到主拍时刻即可用 HTTP 办理。服务装配也可注入独立的设备受理时钟。普通换速先按旧速度结算当拍，后续采用新拍长。受理时未到主拍则保持待核，可在下一次到点时以原号续投。首执含 `order_id`、`run_id`、`beat_length`、`at`、`beat`、`phase` 和 `application_seq`。同号同场且拍长等价视为同参。实响含 `seq`、`at`、谱号、谱内拍号、强弱和 `source`，出处包含当时使用的拍长及换速原号。初始速度出处的 `order_id` 为空。

结课核对冻结谱、实响顺序和实际换速出处。仍有待核原单时，现场继续办理本地动作。成功结课后，结课原号重投或同场再结均返回已有固定册。未起拍场次可结课并领取空实响列表。

HTTP 400 表示输入非法或本地时刻倒退，404 表示对象或路径未知，409 表示过期校样、同号异参、现场已关闭等状态冲突。错误对象包含 `error` 和 `detail`，拒绝的业务事务保留原记录。服务采用同一 SQLite 库内的独立控台登记、设备履行和控台查结事务。本地推进只依赖设备可用。相位推进和提示落库一起提交，收场核对和关闭现场也一起提交。
