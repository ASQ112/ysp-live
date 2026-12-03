# CCTV 央视频直播：bk 403、卫视高清替代源、“有声无画”与 2025–2026 新动态

> 研究时间：2026-12-03（CST）。报告语言：中文。检索范围：GitHub（含 issue / commit / release / README）、Docker Hub、论坛（恩山、虎扑、LINUX DO）、技术博客与聚合列表，中英文关键词均已检索；Telegram 频道（Gary's Club、iFansClub 等）仅在公开页面中被提及为首发/公告渠道，未能直接打开验证其内容，下文凡涉 Telegram 均注明。
>
> 关键结论先说：**bk 403 的主因更可能是 CDN 按出口 IP 限频，而不是单一的 bk 签名过期；但两者是并存的——签名过期确实会产生 403/401/404，各项目也都把它当作“过期地址”立即重取。** 区分两者的关键不在“会不会 403”，而在“重取票能不能立刻恢复、是不是全台同时坏、换出口（IPv6/换网）有没有用”。**没有任何公开项目内置“轮换 IP”；轮换设备 GUID 只针对 HTTP 400，不针对 403。**

## Summary（结论总览）

| 问题 | 结论（置信度） |
|---|---|
| 1. bk 403：IP 限流 vs 签名过期 | **主因是 IP 限频（高置信度，来自项目维护者的日志分析）；签名过期是并存的次要机制（中置信度）。** “25 分钟必 403”这一具体时长只见于一条 2026-11-17 的用户报告，未见任何官方或项目文档公布 bk 签名 TTL 为 25 分钟，**不要把 25 分钟当作 bk 的固定有效期**。 |
| 1. 各项目如何应对 | akiralereal/iptv：冷却 30 秒 + 批量探测拦截（10 秒内 ≥6 台）+ 换票 + 主备 CDN 切换 + 切咪咕同名频道；**不轮换 IP、不轮换 GUID**。ysp-live（funwukong / Gary's Club / wuenci514 打包）：403/404/401 立即重签重取、主备线路切换、换台防抖 10 秒、JCE 限流冷却 60→900 秒、**HTTP 400 时才自动换新设备身份（5 分钟限 1 次、每日最多 5 次）**、删 `device-state-rs.json` 可手动重注册；**IPv6 是 akiralereal 维护者给出的建议，不是 ysp-live 的内置功能**。my-tv（lizongying）：未找到任何处理 bk 403 的公开证据，它只是一个调用央视频 JCE/播放接口的 Android 播放器。 |
| 2. 卫视 1080p/4K 替代源 | **没有一条免费公开 IPTV 列表能稳定提供全部卫视 1080p。** 最可靠的免费路径是各台官方 App（芒果TV、Z视介、看东方、ai荔枝、北京时间、四川观察等）+ 咪咕视频免费档（最高 720p，1080p 蓝光/原画与 4K 需 VIP）+ 运营商 IPTV/有线（GITV/百视通，地域限制强）。**真正的卫视 4K 只能走有线/IPTV 与官方 App**，2025-09-28 六家卫视 4K 频道已在这些渠道上线，bk/JCE 匿名接口最高只有 1080p。 |
| 3. 有声无画 | **最有证据的两条成因是：(a) H.265/HEVC 解码不兼容；(b) 央视频会员流/部分省台加密分片未经解扰就交给普通播放器。** “过期 playlist/过期分片导致只有音频”在本轮检索中**没有直接证据**，只能作为待验证的推断；版权黑屏（只有声音、提示无网络直播版权）是另一条独立成因。修复优先级：关 H.265 → 换播放器/软解 → 用网关全代理（relay=2）或解扰桥 → 切咪咕/官方源。 |
| 4. 2025–2026 新动态 | **未见 CCTV 关闭 bk 或 JCE 端点的证据。** 已确认的变化是：JCE 回看接口近期对任意频道/时间窗返回空地址（直播不受影响）；ysp-live 从 JCE+bk 双栈演进为 YSPTP 设备协议单栈（v11.3），卫视改走 bk 直播，限流退避与 400 换身份机制不断加码；akiralereal 侧则加了批量探测拦截与会员解扰桥。 |

---

## Findings

### 1. bk API（bkliveinfo.ysp.cctv.cn）403：IP 限流 vs 票据/签名过期

#### 1.1 现象：约 25 分钟、快速切台后 403

- 用户报告（2026-11-17）：「央视频源每播 25 分钟左右必 403，登录和不登录一样的」；另一用户同日跟帖「播不了几分钟就显示源站返回异常」。维护者 akiralereal 当日回复三点：「1、确认不开代理；2、切换 ipv6；3、换个播放器」，11 月 20 日以 completed 关闭该 issue。来源：https://github.com/akiralereal/iptv/issues/238
- 同一现象在 akiralereal 的另一处日志分析中被量化为：一位网友共享实例的日志，44 个客户端、两天 1487 次「主、备用 CDN 均不可用…403」。来源：https://github.com/akiralereal/iptv/commit/ec2b5df27c296dbfb69cece51b6a4cbb18e726e5
- ysp-live 侧把 403 与 401、404 并列为「过期地址」的信号：v20261124「403 / 404 / 401 过期地址立即重新取源」；v9.9.3「BK 空响应 403 优先回退本地清单」。来源：https://hub.docker.com/r/wuenci514/ysp-live
- funwukong/ysp-live 的补丁说明也称「部分 CDN 边缘节点会间歇返回截断响应或 403，本仓库的补丁会自动重签换路」。来源：https://github.com/funwukong/ysp-live

**注意：**「25 分钟」只出现在上述一条 issue 的标题式描述中。本轮检索没有找到第二处独立报告复现「25 分钟」这个精确时长，也没有找到 bk 签名有效期的官方或逆向文档。相邻的类比数字是：广东荔枝网纪录片 `auth_key` 签名 30 分钟有效、杭州广电签名 2 小时、宁波 1 小时、天津 10 分钟——这些都是 akiralereal README 中**其他平台**的签名有效期，不能套用到 bk 上。来源：https://github.com/akiralereal/iptv

#### 1.2 区分证据：IP 限流 vs 签名过期

两种机制都会返回 403，但可观测行为不同。下表是根据本轮找到的证据整理的鉴别方法，其中「已证实」指有项目日志或维护者陈述支撑，「未证实」指本轮未找到直接证据：

| 鉴别点 | 若是 IP 限流（CDN 按出口 IP 限频） | 若是签名/票据过期 | 本轮证据指向 |
|---|---|---|---|
| 登录与否是否影响 | 无关：匿名与登录同一出口都被限 | 登录态过期只影响需登录的频道；公开频道匿名票也应有自己的过期节奏 | Issue #238 明确「登录和不登录一样的」→ 倾向限流。来源：https://github.com/akiralereal/iptv/issues/238 |
| 是单台坏还是全台同时坏 | 同一出口下多台、主备 CDN 同时 403 | 某一台的地址过期，其他台不受影响 | akiralereal 日志：「主、备用 CDN 均不可用…403」，44 客户端两天 1487 次 → 倾向限流。来源：https://github.com/akiralereal/iptv/commit/ec2b5df27c296dbfb69cece51b6a4cbb18e726e5 |
| 立即重取票能否恢复 | 不能：冷却期内重取仍 403，且重试会延长限流 | 能：重签/重取后立即恢复 | akiralereal 的对策是「换票后主备仍全部 403，就冷却 30 秒不再向官方请求」；ysp-live 则把 403 当过期立即重取——两者并存，说明**两种 403 都存在**，项目用「先重取一次，不行再冷却」来兼顾。来源：同上两条 |
| 换出口（IPv6 / 换网 / 关代理）是否有效 | 有效：换了出口 IP 即换了限流计数器 | 无效：签名与出口 IP 无关 | 维护者首选建议就是「确认不开代理、切换 ipv6」；wuenci514 亦警告「不要在数据中心/云服务器上跑」「不要同时运行多个实例，容易触发央视频频控（HTTP 400）」。来源：https://github.com/akiralereal/iptv/issues/238；https://hub.docker.com/r/wuenci514/ysp-live |
| 触发模式 | 短时间高频请求：批量探测、快速切台、失败后毫秒级重试 | 时间驱动：固定时长后过期，与请求频率无关 | akiralereal：「不少播放器的刷新预览图/检测源可用性/失败自动换台会在几十秒内把 63 个公开频道逐一 GET 一遍」；「被限后播放器毫秒级连环重试，每次重试又是六到八个上游请求」；v4.6.0 修复「选线探测成功后立刻二次取清单，会被官方 CDN 按短间隔重复请求拒绝（403）」。来源：https://github.com/akiralereal/iptv/commit/ec2b5df27c296dbfb69cece51b6a4cbb18e726e5；https://github.com/akiralereal/iptv/commit/df6d70aed7314c158b8bd7f7cc2b2eff90625122 |
| 响应特征 | CDN 侧限流通常有迹可循（如 `Retry-After`、或特定错误头），但本轮未找到央视频返回头的实测记录 | 签名过期通常是 URL 中的时间参数（如 `txTime`/`expire`/`auth_key` 中的时间戳）到期 | **未证实**：没有公开抓包记录给出 bk 403 响应头或 bk URL 的过期时间戳字段。本轮只找到类比：腾讯云文档称 HLS 鉴权 URL 过期后后续 m3u8 请求会被拒绝（通用 CDN 鉴权原理，非央视频实测）。 |

**综合判断：** 现有最强的直接证据是 akiralereal 维护者基于真实共享日志的分析，结论是「本机出口被官方 CDN 按 IP 限频」，并据此做了冷却与探测拦截。签名过期机制同样真实存在——bk 本身就需要 TEA cKey 签名（funwukong：「bkliveinfo：央视备用直播接口，需要 TEA cKey 签名」；「1080p 线路：bkliveinfo + TEA cKey 签名（H.264 1080p）」），且各项目都把 403/401/404 当作过期信号重取——但**没有证据表明 bk 签名有效期是 25 分钟**。更合理的解释是：日常播放中两种 403 交织出现；「播 25 分钟必 403」可能是限流计数在持续轮询 playlist 的过程中累积触发，也可能是播放器在某个时间点集中刷新导致，单凭用户报告无法定性为签名 TTL。

#### 1.3 各项目如何处理 / 规避

| 项目 | 换 IP / 换出口 | 轮换设备 GUID | 刷新签名 / 重取票 | IPv6 | 切咪咕同名频道 | 其他 |
|---|---|---|---|---|---|---|
| **akiralereal/iptv**（自托管聚合网关，当前 v5.5.0） | 无内置换 IP；建议用户关代理、控制共享人数（「多人共用一个出口仍可能被限」） | 未提及轮换 GUID | 有：公开频道「匿名动态取票、自动切换备用 CDN」；「主备全失败时提前换票」；会员频道服务端自动续签（SDK 刷新令牌 48 小时有效，每 6 小时静默续期） | 有（建议层）：Issue #238「切换 ipv6」；百视通模块有「IPv6 直连并转发视频」模式，可绕过 IPv4 的 403 | 有：明确写「卡的时候切『央视』组里咪咕的同名频道」；回看亦建议切同名咪咕线路；咪咕模块覆盖 CCTV/卫视 + 体育赛事 + EPG | 核心是**少打上游**：同一频道换票后主备仍 403 → 冷却 30 秒；同一客户端 10 秒内连续请求 ≥6 个不同央视频频道 → 判批量探测，本地拒绝、停止探测 5 秒后恢复；探测成功后直接下发已取回的清单，不再二次取清单。来源：https://github.com/akiralereal/iptv；https://github.com/akiralereal/iptv/commit/ec2b5df27c296dbfb69cece51b6a4cbb18e726e5；https://github.com/akiralereal/iptv/commit/df6d70aed7314c158b8bd7f7cc2b2eff90625122 |
| **funwukong/ysp-live**（纯 Python，v11.3） | 无 | 手动：删 `device-state-rs.json` 会重新注册新设备；无自动轮换的说明 | 有：`bk_refresh` 任意失败进入第二轮并重新签发 `bk_urls`；CDN 截断响应重试一次；起播分片预热失败不再作废整个地址（原来单次 403 就把有效 m3u8 判死） | 未提及 | 未提及（本项目只做央视频） | v11.3 为 YSPTP 单栈重写：设备协议 `App start → 云注册 → live/v1 → vdn getstream`；`--links-per-device 6` 限制单设备并发；回看走 JCE。来源：https://github.com/funwukong/ysp-live |
| **Gary's Club 原版 / wuenci514 打包**（Docker，v20261124-New-G） | 无内置换 IP；明确建议家庭宽带直连、不跑云服务器、不跑多实例 | **有，但只针对 HTTP 400**：v20261124「400 故障自动换新设备身份（5 分钟限一次、每日最多 5 次）」；数据卷持久化设备身份，勿删 | 有：403/404/401 过期地址极速重取、自动选最高码率线路；高码率首次失败先走备用线、15 秒后可重试；切回频道 5 分钟内优先复用原地址 | 未提及 | 未提及 | 限流退避：JCE 限流直播与时移共享冷却（60 秒起逐次翻倍至 900 秒，尊重 Retry-After）；换台防抖默认 10 秒（真 4K 不受限）；离台 20 秒停止后台轮询；清单 30 秒未推进即停止返回；BK 空响应 403 回退本地清单。来源：https://hub.docker.com/r/wuenci514/ysp-live |
| **lizongying/my-tv**（Android TV 播放器） | 未找到 | 未找到 | 未找到 | 未找到 | 未找到 | 该项目 README 只有「电视直播软件，安装即可使用」及安装/TODO/版权说明，无任何 403 处理描述；第三方 wiki 称其网络层含 `jacc.ysp.cctv.cn`（JCE）、`player-api.yangshipin.cn` 等端点，但这只能证明它调用央视频接口，不能证明它有网关级的冷却/重签/轮换逻辑。另有聚合页备注称原版已停更、接手版已删库，需谨慎对待。来源：https://github.com/lizongying/my-tv；https://opendeep.wiki/lizongying/my-tv/6-network/request；https://github.com/rachilee/IPTV-TVBOX |

**逐项回答任务书的子问题：**

- **轮换 IP？** 本轮检索到的所有项目均无内置 IP 轮换 / 代理池。相反，共识是**减少出口请求**（冷却、去重、禁批量探测、单设备并发池、离台停轮询）+ 换出口靠用户手动（关代理、切 IPv6、换家庭宽带）。
- **轮换设备 GUID？** 只有 ysp-live 系对 **HTTP 400** 做自动换新设备身份；对 403 的处理是重签与换线路，不是换 GUID。funwukong 的 `device-state-rs.json` 持久化设计本身就说明设备身份默认是长期复用的，删文件才重注册。
- **刷新签名？** 是的，这是各项目对 403 的第一反应：akiralereal 动态取票 + 主备切换 + 提前换票；funwukong `bk_refresh` 重签 `bk_urls`；wuenci 403/404/401 立即重取。
- **用 IPv6？** 是 akiralereal 维护者给用户的建议（Issue #238），以及百视通模块的一个可选模式；不是 ysp-live 的内置策略，也没有证据表明 IPv6 能绕过签名过期——它绕过的是按 IPv4 出口计数的限流。
- **切咪咕？** 是的，akiralereal 明确建议在央视频卡住时切「央视」组里咪咕的同名频道，且咪咕线路自带回看；但原文限定在「央视」组，卫视同名切咪咕是否同样有效，本轮未找到逐台实测记录（咪咕模块本身覆盖卫视，见第 2 节）。

---

### 2. 卫视 1080p / 4K 替代直播源

**先给前提（重要）：** 央视频 bk/JCE 匿名接口最高只有 1080p。funwukong 旧版 README 明确：「匿名接口最高 1080p。真 4K（HEVC）需要带设备注册签名的协议，本脚本不包含」；新版 v11.3 则把 26 路高码率频道改走设备协议才拿到 4K。来源：https://github.com/funwukong/ysp-live
因此「卫视只有 1080p」不是 bk 的缺陷，而是匿名档位的上限；**要 4K 必须离开 bk/JCE 匿名链路**，走设备协议、有线/IPTV 或官方 App 的 4K 频道。

#### 2.1 咪咕视频（Migu）

- **官方 App 本身是免费的卫视/央视直播入口之一**，覆盖 500 路以上卫视高清直播的说法见于多个应用商店介绍页（例如「整合央视及全国各大卫视台直播，包括湖南卫视、浙江卫视、东方卫视、江苏卫视、安徽卫视等超过 500 路卫视高清直播，支持长达 7 天的超长回看」）。来源：https://www.soft711.com/soft/750.html
- **画质与免费边界（关键）：** 免费档最高 720p，1080p 蓝光/原画与 4K 需 VIP。证据有二：(a) akiralereal 环境变量表 `mrateType`：2 标清 480p、3 高清 720p、4 蓝光 1080p（需 VIP）、7 原画 1080p+（需 VIP）、9 4K 2160p（需 VIP）；(b) 第三方排障文档：无凭据默认 720p（rateType 3），token 过期会 401/403 或降为标清。来源：https://github.com/akiralereal/iptv；https://deepwiki.com/develop202/migu_video/10-troubleshooting
- 另有赛事场景的实测称咪咕免费用户可得 540/720/1080/原画 HDR 四档、会员才可开 4K，但该文同时称网页版最高仅 540p、720p 就得会员——**与上条存在出入**，且场景是世界杯赛事而非卫视逐台，**卫视免费能否到 1080p 以 akiralereal 的 mrateType 表为准更可信**。来源：https://www.leikeji.com/article/77549
- **在 akiralereal 中的地位：** 咪咕是独立抓取模块（CCTV/卫视 + 体育赛事 + EPG），与央视频并列；央视频卡住时切咪咕同名频道、央视频无回看时切咪咕回看，都是该项目文档的正式建议。来源：https://github.com/akiralereal/iptv
- **非官方咪咕代理要警惕：** 公开列表 `https://raw.githubusercontent.com/pxiptv/live/main/iptv.txt` 中大量卫视条目形如 `https://migu.188766.xyz/?migutoken=…&id=湖南卫视`，这是第三方中转站 + 一次性 token，不是咪咕官方地址，token 会过期、可用性未经本轮验证，**不应作为长期方案引用**。来源：https://raw.githubusercontent.com/pxiptv/live/main/iptv.txt
- **结论：咪咕是“实际可用且免费”的，但免费上限是 720p；要 1080p/4K 需 VIP 或移动套餐权益。**

#### 2.2 GITV（银河）、bestv（百视通）

- **GITV：** 聚合列表 vamoschuck/TV 的说明称 GITV 组 90+ 路，含 CCTV 1–17 与省级卫视，示例为 `http://hsv4dcdn.qnqcdn.net/gdcucc-livod.qn-cdn.gitv.tv/gitv_live/G_CCTV-1-HQ/G_CCTV-1-HQ.m3u8`，并称 GITV「持续可用、CDN 覆盖好」。恩山论坛江苏移动的帖子给出银河高清示例 `http://hegd-livod.ali-cdn.gitv.tv/gitv_live/G_SHANXI-HQ/G_SHANXI-HQ.m3u8`，并讨论「全网通域名什么时候上高清」。来源：https://deepwiki.com/vamoschuck/TV/4-usage-and-integration-guide；https://www.right.com.cn/forum/thread-8443181-1-1.html
- **bestv：** 同一说明称 Bestv 组 150+ 路，多为 8M 码率，示例 `http://125.74.6.15:8088/liveplay-kk.rtxapp.com/live/program/live/cctv1hd8m/8000000/mnf.m3u8`。akiralereal 的百视通模块则更谨慎：默认关闭，福建百视通官方目录 64 路可选，默认只加 7 路，「百视通按地区下发频道，有的地区拿不到其中几路，会自动跳过」；遇 403 可试 IPv6；默认七路中的「多彩文体 4K 本次实际流为 1080p」。来源：https://deepwiki.com/vamoschuck/TV/4-usage-and-integration-guide；https://github.com/akiralereal/iptv
- **结论：GITV/Bestv 的 1080p/8M 线路真实存在，但它们是运营商 IPTV/有线体系内的源（常带地域与运营商限制、直连 IP、随时换域名），不是面向公众的免费 App；离开对应运营商网络大概率不可用或降质。** 本轮未做逐台拨测，无法给出“当前可用”的逐台清单。

#### 2.3 省级官方源（芒果TV、Z视介等）

| 卫视 | 官方 App / 官方渠道 | 画质与免费情况（已核实的部分） |
|---|---|---|
| 湖南卫视 | **芒果TV**（湖南卫视官方流媒体平台） | 直播画质支持 720P/1080P 切换；直播本身免费，点播部分内容需会员（资讯站说法）。另：湖南卫视 4K 超高清频道 2025-09-28 已在芒果TV 等新媒体客户端同步上线（见 2.4）。来源：https://news.znds.com/article/68659.html；https://news.mydrivers.com/1/1077/1077578.htm |
| 浙江卫视 | **Z视介**（浙江广电，任务书所称的 Z视介；另有“中国蓝TV”为同一体系的旧称/关联 App，多个指南并列提及） | 官方 App 免费看本台直播；另有第三方列表长期收录的无签名 1080p 直连地址 `http://ali-m-l.cztv.com/channels/lantian/channel001/1080p.m3u8`（浙江卫视，channel001；同域名下 channel002–012 为浙江其他地面频道），但该地址出自第三方列表而非浙江广电官网公告，**本轮未做直播拨测**，另一条带 `auth_key` 的 `zhfivel02.cztv.com` 地址时间戳为 2024 年、已过期，不可直接用。来源：https://raw.githubusercontent.com/pxiptv/live/main/iptv.txt；https://raw.githubusercontent.com/Sturiss/iptv_alive/master/live.txt；https://www.dian-shi-zhi-bo.cn/ |
| 东方卫视 | **看东方**（上海广播电视台新媒体客户端）；百视通为上海东方传媒体系的播控/OTT 平台 | 4K 频道 2025-09-28 在看东方同步上线；常规直播画质以 App 内实际档位为准，本轮未找到东方卫视官方公布的免费 1080p 直连 m3u8。来源：https://news.mydrivers.com/1/1077/1077578.htm |
| 江苏卫视 | **ai荔枝**（江苏广电荔枝新闻系 App） | 4K 频道 2025-09-28 在 ai荔枝同步上线；akiralereal 的江苏地方台多为 720p 实测，卫视本台的官方免费档位未在官方页逐台核实。来源：https://news.mydrivers.com/1/1077/1077578.htm；https://github.com/akiralereal/iptv |
| 北京卫视 | **北京时间**（北京广播电视台） | akiralereal：北京卫视等 9 个电视频道需导入本人北京时间 Cookie 才加入，公开活动/慢直播免登录；媒体要求防盗链请求头，固定服务端代理。**这意味着北京卫视的官方免费直连 m3u8 不公开，须登录态。** 来源：https://github.com/akiralereal/iptv |
| 四川卫视 | **四川观察** | 4K 频道 2025-09-28 在四川观察同步上线；akiralereal 四川模块：9 个固定电视台需本人四川源站登录态，另有四川卫视 4K 超高清 SDR 一路。来源：https://news.mydrivers.com/1/1077/1077578.htm；https://github.com/akiralereal/iptv |
| 山东卫视 | **闪电新闻** | 4K 频道 2025-09-28 在闪电新闻同步上线。来源：https://news.mydrivers.com/1/1077/1077578.htm |
| 广东卫视 | **荔枝网 / 广东广播电视台** | akiralereal 广东模块：17 路，纪录片一路曾换域名 `lbplay.grtn.cn`（`auth_key` 30 分钟有效），其余用触电 `t_token`；2026-09-25 实测广东卫视可跨 45 秒换票与 90 秒硬边界。来源：https://github.com/akiralereal/iptv/commit/ec2b5df27c296dbfb69cece51b6a4cbb18e726e5 |

**小结：** 对单个卫视最稳的免费 1080p 路径是装该台官方 App；想用 m3u8 直链接入电视/播放器，只有浙江卫视那条 `ali-m-l.cztv.com` 地址在多个列表中长期出现且无签名，但**未经本轮拨测、也无官方背书**，应视为“列表报告可用、需自行验证”，其余五台（湖南/东方/江苏/北京/四川）未找到可公开引用的免费 1080p 直连 m3u8。

#### 2.4 卫视 4K：2025 年的新进展（属于第 2 题，也与第 4 题交叉）

- 2025-09-28 零时起，东方卫视、江苏卫视、浙江卫视、山东卫视、湖南卫视、四川卫视 6 家卫视 4K 超高清频道正式开播，接入全国 31 省（区、市）有线电视和 IPTV，并在中国视听、看东方、ai荔枝、Z视介、闪电新闻、芒果TV、四川观察等新媒体客户端同步上线；至此 2024 年起建设的北京、上海、江苏、浙江、山东、湖南、广东、四川、深圳九省市卫视超高清频道已全部上线。4K 规格：分辨率 3840×2160（高清 4 倍）、帧率 25→50 帧、色域 BT.709→BT.2020、量化 8bit→10bit、HDR 明暗对比 10 倍。来源：https://news.mydrivers.com/1/1077/1077578.htm；https://yule.360.com/detail/4504256
- **含义：** 卫视 4K 的合法免费入口在有线/IPTV 与上述官方 App，不在 bk/JCE 匿名流，也不在 iptv-org 这类公开列表。任何声称用一条公开 m3u8 就能看卫视 4K 的说法，本轮均未找到可信来源。

#### 2.5 公开 IPTV 列表（iptv-org、akiralereal/iptv）

- **iptv-org 中国列表** `https://iptv-org.github.io/iptv/countries/cn.m3u`：158 个频道；第三方核查页（Doubo，核查于 2026-12-03）称 152 个中 62 个在线（美国服务器核查）、HTTPS 流 44/158、地理封锁 11 个。列表内卫视条目多为 720p、IPv4 直链或第三方代理（如 `go.bkpcp.top/mg/北京卫视`），另有大量 1080p 标注的 CCTV 付费/数字频道走 `38.75.136.137:98/gslb/…?auth=testpub` 这类直链，**稳定性与授权均无保证**。来源：https://doubo.tv/en/lists/iptv-org-cn/；https://m3u.ibert.me/list/o_cn.list
- **akiralereal/iptv**：不是静态列表，而是一套自托管聚合网关（默认 800+ 频道，当前 v5.5.0，央视频 63 公开 + 10 会员，另有咪咕、百视通及数十个省台官方模块），频道在播放时动态取票，**不能等同于“一份能直接导入的 1080p 卫视列表”**。其精选列表 `IPTV.m3u` 另含经实验台验证的固定直连频道。来源：https://github.com/akiralereal/iptv
- **其他聚合列表**（fanmingming/iptv_alive、pxiptv/live、joevess/IPTV 等）均收录浙江卫视 `ali-m-l.cztv.com` 1080p 地址与咪咕代理地址，但均为第三方收集、每日自动检测，**本轮未逐条拨测**。来源：https://raw.githubusercontent.com/Sturiss/iptv_alive/master/live.txt；https://raw.githubusercontent.com/pxiptv/live/main/iptv.txt

#### 2.6 哪些实际可用且免费（汇总表）

| 渠道 | 卫视覆盖 | 最高免费画质 | 是否实际可用（本轮证据） | 备注/限制 |
|---|---|---|---|---|
| 央视频 bk/JCE（经 ysp-live/akiralereal 网关） | 央视 30 + 卫视 34（ysp-live 64 路）/ 63 公开（akiralereal） | 1080p H.264（匿名）；4K 需设备协议 | 可用，但受 IP 限频与 403 影响（见第 1 节） | 需自托管网关；多实例/云服务器易触发频控 |
| 咪咕视频官方 App | 央视 + 主要卫视（500 路说法） | 免费 720p；1080p/4K 需 VIP | 可用（官方 App + 项目文档一致） | 网页版画质更低；第三方 `migu.188766.xyz` 代理不可信 |
| 芒果TV / Z视介 / 看东方 / ai荔枝 / 北京时间 / 四川观察 / 闪电新闻等官方 App | 各自本台卫视（+4K 频道） | 1080p（芒果TV 明确支持 720/1080 切换）；4K 频道在 App 内上线 | 可用（官方渠道） | 每台一个 App；北京/四川部分频道需登录 |
| GITV（银河） | CCTV + 省级卫视（90+ 路） | HQ/1080p 级（列表标注） | 仅限对应运营商网络内可用 | 非公开免费 App；域名/IP 常变 |
| bestv（百视通） | CCTV + 上海/福建等地方台 | 8M 码率/1080p 级 | 地域限制强；akiralereal 模块默认关闭 | 遇 403 可试 IPv6 |
| iptv-org cn.m3u | 158 频道，含部分卫视 | 多为 720p，少数标 1080p | 2026-12-03 核查仅 62/152 在线（美国节点） | 无 1080p 保证；多为直链/代理，随时失效 |
| 运营商 IPTV / 有线电视 | 全部卫视 + 6 家新 4K 卫视 | 4K（3840×2160、50 帧、HDR） | 可用（官方开播公告） | 需办理宽带/有线套餐，非纯免费 |

---

### 3. “只有声音没有画面”（有声音没有画面）

#### 3.1 技术成因（按证据强度排序）

**（A）H.265 / HEVC 解码不兼容 —— 证据最强，是项目 FAQ 的首要解释**

- akiralereal FAQ 原文：「某些播放器点开频道后只有声音、没有画面？这通常是 H.265（HEVC）兼容性问题：部分平台的直播流默认使用 H.265，而播放器无法解码。」来源：https://github.com/akiralereal/iptv
- 通用 IPTV 排障指南一致：「黑屏有声几乎总是解码设置：硬件与软件解码切换，或 TS 与 HLS 格式切换」「老电视上 4K 或 HEVC 频道有时有声无画，因为电视解码不了，改用 HD 版」。来源：https://iptvthrill.com/iptv-channels-not-loading-black-screen/；https://xtreamiptvofficiel.com/iptv-audio-video-sync-fix/（检索摘要）
- 机制：音频轨（AAC）几乎所有播放器都能解，视频轨（HEVC 10-bit / HDR）需要硬件支持；老盒子/老电视/部分软解播放器只能解出音频，于是表现为有声无画。4K/原画档最容易触发，1080p H.264 档一般不受影响。

**（B）加密/解扰流未经处理就交给普通播放器 —— 央视频会员频道与个别省台已证实**

- akiralereal：「会员频道复用部署者本人在央视频站点的持久登录态，由网页播放器签发并解扰成本机 H.264/AAC fMP4 HLS，解决普通播放器直接拿会员流时『有声无画』」；v4.10.0 release：「会员流自动解扰成普通播放器能播的 H.264」。来源：https://github.com/akiralereal/iptv；https://github.com/akiralereal/iptv/releases/tag/v4.10.0
- 同类模式见于青岛广电：「官网直播页的固定地址，分片带官网播放器自用的加密封装，普通播放器直连播不了，播放时由本机代理边下边解、整段转发」。来源：https://github.com/akiralereal/iptv
- 机制：视频分片被加密/封装而音频分片未被加密（或音频能被播放器容错解出），播放器拿到清单后只能播出声音。**注意：这条成因针对的是会员频道与个别加密省台；央视频 63 个公开卫视/央视频道本身是明文 H.264，不应套用此解释。** 若网关把高码率/会员/投屏线路错误地当作公开线路下发，公开卫视也可能出现同样症状——这是需要排查的网关配置问题，而非卫视信号本身的问题。

**（C）版权黑屏 / 只有声音 —— 赛事场景已证实，与编解码无关**

- 虎扑讨论五星体育 CBA 直播：「到时候就只有声音没有画面，提示没有网络直播版权」「应该不能…到时候就说版权原因然后黑屏」。来源：https://bbs.hupu.com/643129400.html
- 机制：平台因无网络直播版权而只放行音频（或在画面上叠加版权提示），属于平台主动限制，不是技术故障。鉴别点是播放器/页面会明确提示版权原因。

**（D）分片缺失 / GAP 标记 —— 合理但本轮未直接证实与“有声无画”挂钩**

- HLS 规范中 `#EXT-X-GAP` 表示「该分片缺失、不应请求，播放器应跳过该时段」；连续 GAP 指向编码器/上游中断。ysp-live v9.9.3 引入了「`EXT-X-GAP` 缺失标记」。来源：https://www.streamtest.co/errors/hls-gap-segments；https://hub.docker.com/r/wuenci514/ysp-live
- 通用 HLS 排障亦指出：首个 manifest 加载成功不代表后续分片都可达；分片延迟或缺失可能来自上游；「只有声音或只有画面」首先查音视频轨编码支持。来源：https://iiptv.app/zh-Hans/help/iptv-not-playing
- **未证实的部分：** 没有公开帖子称「央视频卫视因视频分片 403/过期、音频分片正常而导致有声无画」。理论上 HLS 的音视频分片可以走不同 URL/签名，若视频分片先过期而音频未过期，确实可能出现该症状；但本轮检索到的 ysp-live/akiralereal 讨论中，过期/403 的表现都是**断流、503、黑屏转圈或整台 403**，而非单独丢视频轨。因此（D）只能列为「可能但未证实」，排查时应放在（A）（B）之后。

**（E）过期 playlist /  stale 清单 —— 同样未证实为“有声无画”的直接原因**

- ysp-live 的相关处理是：清单 30 秒未推进即停止返回、BK 空响应 403 回退本地清单、缓存按分片推进计时（30 秒内复用）。这些机制防的是**断流与倒退**，不是有声无画。来源：https://hub.docker.com/r/wuenci514/ysp-live
- 若网关缓存了一份已推进到旧时间点的清单而播放器仍按旧分片序号请求，典型表现是卡住/转圈后断流；若播放器拿到的是只有音频分片的旧窗口，理论上可能有声无画，但**本轮无实例支撑**，不应作为首要诊断。

#### 3.2 修复方法（按优先级）

| 步骤 | 操作 | 依据 |
|---|---|---|
| 1 | 关 H.265 原画：akiralereal 后台取消「启用 H.265 原画」，或设 `menableH265=false`；仍有问题再设 `menableHDR=false` | https://github.com/akiralereal/iptv |
| 2 | 换播放器 / 切换硬解↔软解 / 切换 TS↔HLS | Issue #238「换个播放器」；https://iptvthrill.com/iptv-channels-not-loading-black-screen/ |
| 3 | 降档：改看 1080p H.264 线路，不要看 4K/原画/HEVC 线路 | 同上；funwukong `--no-4k` 可全频道 1080p。来源：https://github.com/funwukong/ysp-live |
| 4 | 若是会员/加密频道：走网关的解扰桥或全代理（akiralereal 会员桥需 Chromium 在线、最多 3 路、起播攒约 18 秒；或订阅 `?relay=2` 全代理版） | https://github.com/akiralereal/iptv；https://github.com/akiralereal/iptv/releases/tag/v4.10.0 |
| 5 | 刷新订阅、重启网关、切到同名咪咕/官方源对照：若只有央视频一路有声无画而咪咕同名台正常，问题在央视频线路/网关；若所有源都如此，问题在播放器/电视解码能力 | akiralereal 回看/切咪咕建议；https://github.com/akiralereal/iptv |
| 6 | 检查是否版权限制：页面/播放器是否提示「没有网络直播版权」；是则无技术修复，只能换有版权的渠道 | https://bbs.hupu.com/643129400.html |
| 7 | 看网关诊断页：ysp-live `/diag` 看每路 mode 与报错、`/health` 看状态；akiralereal 看源管理健康状态 | https://github.com/funwukong/ysp-live；https://hub.docker.com/r/wuenci514/ysp-live |

---

### 4. 2025–2026 新动态

#### 4.1 CCTV 是否改了 bk/JCE API、加了新限流、关了端点？

- **未见关闭端点的证据。** bk（`bkliveinfo.ysp.cctv.cn`）与 JCE（`jacc.ysp.cctv.cn`，`PidTimeShift`，cmd 25312）在 2026 年 10–12 月的项目中仍是主用/备用协议：funwukong v11.3 仍用 bk 做 1080p 线路、JCE 做回看；wuenci v9.9.3 起「卫视 34 路直播直接走 BK」。来源：https://github.com/funwukong/ysp-live；https://hub.docker.com/r/wuenci514/ysp-live
- **已确认的一处上游变化：JCE 回看接口返回空地址。** funwukong v11.3 README「已知上游限制」：「回看接口 `jacc.ysp.cctv.cn` 近期对任意频道/任意时间窗都返回空地址，引擎会报 `empty m3u8`；这是上游服务侧问题，直播线路不受影响。」来源：https://github.com/funwukong/ysp-live
- **限流在收紧（行为层面，非端点关闭）：** 时间线如下——
  - 2026-09-05 akiralereal v4.6.0：修复「选线探测成功后立刻二次取清单，会被官方 CDN 按短间隔重复请求拒绝（403）」。来源：https://github.com/akiralereal/iptv/commit/df6d70aed7314c158b8bd7f7cc2b2eff90625122
  - 2026-09-25 前后 akiralereal：加入批量探测拦截与 30 秒冷却（见 1.3），并称「多人共用一个出口仍可能被限」。来源：https://github.com/akiralereal/iptv/commit/ec2b5df27c296dbfb69cece51b6a4cbb18e726e5
  - ysp-live v9.6/v9.9（2026 年秋）：JCE 限流直播与时移共享冷却 60 秒起逐次翻倍至 900 秒、尊重 `Retry-After`。来源：https://hub.docker.com/r/wuenci514/ysp-live
  - 2026-11-17 Issue #238：25 分钟 403 报告出现；维护者建议关代理、切 IPv6、换播放器。来源：https://github.com/akiralereal/iptv/issues/238
  - 2026-11-24 / 2026-12-02 ysp-live v20261124(-New-G)：400 自动换新设备身份、403/404/401 极速重取、取源域名白名单与重定向校验。来源：https://hub.docker.com/r/wuenci514/ysp-live
- **JCE 协议本身在 2026 年 4 月仍被独立验证可用：** LINUX DO 帖子（2026-04-30）称经与 Sophomores 折腾，央视频 1080p 直播与 JCE `PidTimeShift`（`POST https://jacc.ysp.cctv.cn`，cmd 25312，`pid/sid/starttime/endtime/stream=fhd`）回看均已跑通；但该帖亦称直播 1080p「当前仍需要浏览器链路」，调度/鉴权/cKey/清晰度选择/解密仍由官方播放器动态完成。来源：https://linux.do/t/topic/2089163
- **卫视 4K 开播（2025-09-28）是另一条官方侧大变化**，但它发生在有线/IPTV 与官方 App，不属于 bk/JCE API 变化。来源：https://news.mydrivers.com/1/1077/1077578.htm

#### 4.2 ysp-live 及其 fork 的新绕过方法

- **架构演进：** 从早期 JCE（52 路）+ bk 备用（11 路）的双栈，到 v10.0 的 Python 网关 + Rust Web 双服务、BK 启播 + 约 10 秒后台升档高码率，再到 v11.3 的 **YSPTP 单栈重写**（设备协议 `App start → 云注册 → live/v1 → vdn getstream`，纯标准库自实现 AES-256-GCM / RSA-OAEP-SHA256 之外的全部密码学），1080p 走 bk + TEA cKey，回看走 JCE。来源：https://github.com/funwukong/ysp-live；https://hub.docker.com/r/wuenci514/ysp-live
- **针对 403/限流的具体新手段（2026 年秋冬）：**
  1. 403/404/401 一律按过期立即重取 + 主备线路切换（v20261124）；
  2. JCE 限流共享冷却 60→900 秒指数退避 + `Retry-After`（v9.6/v9.9）；
  3. 400 换新设备身份（v20261124，5 分钟限 1 次、每日最多 5 次），设备身份持久化在数据卷；
  4. 换台防抖 10 秒、切回 5 分钟内复用原地址、离台 20 秒停轮询、清单 30 秒内复用——核心思想是**少请求、复用地址**，而非更激进地重取；
  5. BK 空响应 403 回退本地清单 + `EXT-X-GAP` 缺失标记（v9.9.3）；
  6. funwukong 本地补丁：单次 403 不再判死有效 m3u8、截断响应重试一次、任意失败都重签 `bk_urls`，据称修复了吉林/陕西/内蒙古/云南/山西/甘肃/西藏/新疆/国学等卫视频道的大面积 503。来源：https://github.com/funwukong/ysp-live；https://hub.docker.com/r/wuenci514/ysp-live
- **akiralereal 侧的平行演进：** v4.10.0（会员解扰桥，见 3.1B）与批量探测拦截/30 秒冷却（见 1.3）；当前最新为 v5.5.0（2026-12-03 读取时），更新内容为分组排序与订阅换址保序，另提及 v5.4.1 修复山东八台部分播放器报 403。来源：https://github.com/akiralereal/iptv；https://github.com/akiralereal/iptv/releases/tag/v4.10.0
- **分发渠道的变化：** ysp-live 原版的首发渠道是 Telegram 社区 Gary's Club（wuenci514 Docker Hub 明确写「首发地址：社区 Gary's Club · 频道 Gary's Club Channel。其他任何分发渠道均非作者本人」），funwukong 的 fork 则在 GitHub 公开并注明「上游代码：ysp-live v11.3（作者发布渠道见 `/`）」。**本轮未能直接打开 Telegram 核实 Gary's Club 的最新公告**，凡涉 Telegram 首发内容的说法均以 Docker Hub/GitHub 的转述为准。来源：https://hub.docker.com/r/wuenci514/ysp-live；https://github.com/funwukong/ysp-live

---

## Could not verify（未能核实）

1. **bk 签名的具体有效期（是否为 25 分钟）。** 没有任何官方文档、逆向文章或抓包记录给出 bk URL/cKey 的 TTL；「25 分钟」仅见于 Issue #238 的一条用户描述。其他平台的 30 分钟/1 小时/2 小时签名有效期不能类推到 bk。
2. **bk 403 响应头 / 限流阈值的实测值。** 未找到央视频 CDN 返回的 `Retry-After`、限流窗口或单位时间请求上限的实测记录；akiralereal 的 30 秒冷却与 10 秒/6 台阈值是基于其共享日志的经验值，不是官方阈值。
3. **浙江卫视 `ali-m-l.cztv.com/.../1080p.m3u8` 当前是否可播。** 该地址在多个第三方列表中长期出现，但本轮未做直播拨测，也无浙江广电官网背书；带 `auth_key` 的同源备用地址已过期（2024 年时间戳）。
4. **咪咕免费看卫视能否到 1080p。** akiralereal 的 `mrateType` 表（免费最高 720p）与个别赛事实测文章（免费可到 1080p）存在出入，且后者场景是世界杯而非卫视逐台；本轮未逐台核实咪咕卫视免费档位。
5. **my-tv 处理 bk 403 的方式。** 未找到任何相关 issue、commit 或文档；lizongying/my-tv 原版是否仍在维护亦有互相矛盾的说法（聚合页称原版停更、接手版删库），未做定论。
6. **「过期 playlist/过期分片导致有声无画」的因果链。** 理论上可能，但本轮无任何实例或项目文档直接支撑；相关项目的过期处理表现均为断流/503/403，而非单独丢视频轨。
7. **Telegram（Gary's Club、iFansClub）内的最新公告与绕过方法。** 本轮只能通过 Docker Hub/GitHub 的转述引用，未能直接打开 Telegram 频道核实。
8. **GITV/Bestv 各卫视逐台当前可用性。** 只有聚合列表的示例与个别论坛帖子，未做逐台拨测；地域/运营商限制未逐一核实。
9. **各卫视官方 App 内免费 1080p 的逐台档位。** 除芒果TV（720/1080 切换）外，其余 App 的免费档位未在官方页面逐台核实；北京/四川部分频道需登录态已通过 akiralereal 文档确认，其余未确认。

## Sources

- https://github.com/akiralereal/iptv/issues/238 — Issue #238「央视频源403」，2026-11-17，用户报告 25 分钟 403、登录与否相同；维护者建议关代理/切 IPv6/换播放器。2026-12-03 阅读（index + browser_open）。
- https://github.com/akiralereal/iptv/commit/ec2b5df27c296dbfb69cece51b6a4cbb18e726e5 — akiralereal commit，央视频按 IP 限频的日志分析（44 客户端、两天 1487 次 403）、30 秒冷却、10 秒/6 台批量探测拦截、切咪咕同名频道。2026-12-03 阅读（index）。
- https://github.com/akiralereal/iptv/commit/df6d70aed7314c158b8bd7f7cc2b2eff90625122 — release v4.6.0（2026-09-05），短间隔重复请求致 403 的修复。2026-12-03 阅读（index）。
- https://github.com/akiralereal/iptv — akiralereal/iptv README（当前 v5.5.0），央视频 63 公开 + 10 会员、会员解扰桥、H.265 有声无画 FAQ、咪咕 mrateType、百视通/各省台模块与签名有效期。2026-12-03 阅读（browser_open，全文 1146 行）。
- https://github.com/akiralereal/iptv/releases/tag/v4.10.0 — Release v4.10.0，央视频会员频道解扰为 H.264。2026-12-03 阅读（index）。
- https://github.com/funwukong/ysp-live — funwukong/ysp-live README（v11.3），YSPTP 单栈、bk + TEA cKey 1080p、JCE 回看空地址、bk_refresh 重签补丁、设备身份文件。2026-12-03 阅读（browser_open）。
- https://hub.docker.com/r/wuenci514/ysp-live — wuenci514/ysp-live Docker Hub，v20261124-New-G / v20261124-G / v11.3 / v10.0 / v9.9.3 / v9.9 版本演进、400 换身份、403 重取、JCE 冷却 60→900 秒、EXT-X-GAP。2026-12-03 阅读（browser_open）。
- https://github.com/lizongying/my-tv — lizongying/my-tv 仓库，README 极简，无 403 处理说明。2026-12-03 阅读（index）。
- https://opendeep.wiki/lizongying/my-tv/6-network/request — my-tv 网络封装 wiki，含 jacc.ysp.cctv.cn 与 player-api.yangshipin.cn 端点（第三方 wiki，仅作端点佐证）。2026-12-03 阅读（index）。
- https://linux.do/t/topic/2089163 — LINUX DO，2026-04-30，CCTV/央视频播放与下载链路，JCE PidTimeShift（jacc.ysp.cctv.cn，cmd 25312，stream=fhd 1080p）与直播需浏览器链路。2026-12-03 阅读（index）。
- https://news.mydrivers.com/1/1077/1077578.htm — 快科技，2025-09-29，六家卫视 4K 超高清频道 2025-09-28 开播，接入有线/IPTV 并在芒果TV 等 App 同步上线。2026-12-03 阅读（index）。
- https://yule.360.com/detail/4504256 — 360 娱乐，2025-09-29，同上 4K 开播。2026-12-03 阅读（index）。
- https://www.leikeji.com/article/77549 — 雷科技，咪咕免费用户世界杯四档画质、会员 4K（赛事场景，与卫视档位有出入，见正文）。2026-12-03 阅读（index）。
- https://deepwiki.com/develop202/migu_video/10-troubleshooting — migu_video 排障，token 过期致 401/403、无凭据默认 720p。2026-12-03 阅读（index）。
- https://news.znds.com/article/68659.html — ZNDS，芒果TV 为湖南卫视官方 App、直播 720P/1080P 切换；咪咕看湖南卫视时段免费说法（资讯站，未经官方核实）。2026-12-03 阅读（index）。
- https://www.soft711.com/soft/750.html — 咪咕视频介绍，500 路以上卫视高清直播、7 天回看（应用商店介绍页）。2026-12-03 阅读（index）。
- https://www.dian-shi-zhi-bo.cn/ — 电视直播指南，芒果TV/Z视介/百视通/北京时间等官方 App 对应关系。2026-12-03 阅读（index）。
- https://deepwiki.com/vamoschuck/TV/4-usage-and-integration-guide — vamoschuck/TV 使用指南，GITV 90+、Bestv 150+、8M 码率示例。2026-12-03 阅读（index）。
- https://www.right.com.cn/forum/thread-8443181-1-1.html — 恩山论坛，2025-08-21，江苏移动银河 GITV 高清源讨论。2026-12-03 阅读（index）。
- https://doubo.tv/en/lists/iptv-org-cn/ — Doubo 核查页，iptv-org 中国列表 158 频道、2026-12-03 核查 62/152 在线。2026-12-03 阅读（index）。
- https://iptv-org.github.io/iptv/countries/cn.m3u — iptv-org 中国 M3U（经 Doubo 页引用）。2026-12-03 阅读（index 引用）。
- https://m3u.ibert.me/list/o_cn.list — iptv-org 中国列表镜像，含卫视条目与来源标注。2026-12-03 阅读（index）。
- https://raw.githubusercontent.com/pxiptv/live/main/iptv.txt — pxiptv 公开列表，咪咕代理地址与浙江卫视 ali-m-l.cztv.com 1080p 地址。2026-12-03 阅读（index）。
- https://raw.githubusercontent.com/Sturiss/iptv_alive/master/live.txt — iptv_alive 列表，浙江卫视 ali-m-l.cztv.com 1080p 地址。2026-12-03 阅读（index）。
- https://iptvthrill.com/iptv-channels-not-loading-black-screen/ — IPTV 黑屏有声排障，解码设置/换播放器/HEVC。2026-12-03 阅读（index）。
- https://iiptv.app/zh-Hans/help/iptv-not-playing — iiPTV HLS 排障，只有声音/画面查编码、分片与密钥依赖。2026-12-03 阅读（index）。
- https://www.streamtest.co/errors/hls-gap-segments — EXT-X-GAP 含义：分片缺失、播放跳过该时段。2026-12-03 阅读（index）。
- https://bbs.hupu.com/643129400.html — 虎扑，五星体育无网络直播版权时只有声音没有画面。2026-12-03 阅读（index）。
- https://github.com/rachilee/IPTV-TVBOX — 聚合页备注：lizongying/my-tv 原版停更、接手版删库（说法未经原仓库证实，仅作提醒）。2026-12-03 阅读（index）。
