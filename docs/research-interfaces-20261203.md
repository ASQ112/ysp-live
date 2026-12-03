# ysp-live / 央视频直播接口深度调研报告

> 调研时间：2026-12-03（CST）；语言：中文；重点来源：ysp-live GitHub 仓库（funwukong v11.3 源码实读）、Gary's Club 首发渠道、waastudios 复刻版、akiralereal/iptv、lizongying/my-tv 及恩山/流媒体网等技术 write-up。
>
> 置信度说明：`verified live` = 本次在研究浏览器中实际打开并读到；`index` = 搜索引擎索引快照/摘要，未在本轮单独打开原文；`源码实读` = 直接读到 ysp-live.py 源码文本。凡未标注“官方说明”的结论，均为对开源代码与社区记录的归纳，央视官方从未公开这些接口。

## Summary（结论先行）

1. **接口来源**：三条线来自**三个不同的 App/项目**，而非同一个“央视频 App 抓包”：
   - **设备/投屏协议（YSPTP，`ytpaddr/ytpvdn/ytpdata/ytpcloudws.cctv.cn`）**来自**央视频电视投屏助手**（`com.cctv.tv`，总台官方 TV 端投屏接收 App，代码内版本 1.4.1、渠道 `dangbei`），是**逆向工程该 APK** 的产物（代码中复现了 Java `String.hashCode`/`UUID`、内嵌 RSA 公钥、AES-GCM 会话密钥派生、Sony 8K 电视机型池）；没有找到作者自述“用 Charles/mitmproxy 抓包”的原始记录，抓包工具一级的说法**无法证实**，只能说协议细节与 APK 逆向一致。
   - **JCE API（`jacc.ysp.cctv.cn`，`PidTimeShift`）**来自**央视频手机 App**（Android 包名 `com.cctv.yangshipin.app.androidp`），ysp-live 旧版 README 明确标注来源为 **Sophomoresty/mediago**；同一 JCE 端点也出现在 lizongying/my-tv（`yspJceService`）中。
   - **bk API（`bkliveinfo.ysp.cctv.cn`，TEA `cKey` 签名）**的**原始 App 出处在公开资料中说不清**：ysp-live 旧版 README 只标注“频道表/cKey：akiralereal/iptv”，代码特征（UA `qqlive`、Referer `live.cctv.cn`、平台号 4330403、版本号 `V8.22.1035.3031`）带有腾讯视频系痕迹，但无任何来源明确说它是央视影音 App 的原生接口，**不应断言为央视影音抓包所得**。
2. **26 路高码率与卫视**：26 路**全部是 CCTV/CGTN**，且**不包括 CCTV-6 和三个剧场频道**；**湖南/浙江/东方/江苏/北京等全部 34 路卫视在央视频的接口体系内都没有高码率**，在 ysp-live v11.3 里卫视只走 bk/JCE 的 1080p（`fhd`），且 v9.9.3 起明确“卫视 34 路直播直接走 BK”。从央视频 API 内部**没有已知办法**让卫视走设备协议拿 10M/36M；卫视高码率/4K 的已知出路在央视频之外：2025-09-28 开播的六家卫视 4K 频道走有线/IPTV 与各卫视自有客户端（芒果 TV、Z 视介等），以及银河 GITV（`HD-265-8M`，8Mbps HEVC）、百视通 bestv（8M）等第三方/运营商源。
3. **限流**：**分层限流，证据强度不同**——bk/CDN 媒体层是**按出口 IP 限频**（最强证据，akiralereal 明确写出“本机出口被官方 CDN 按 IP 限频”，并给出 44 客户端/两天 1487 次 403 的日志分析）；JCE 是**服务端限流 + 客户端共享冷却**（请求串行化≥2 秒、冷却 60 秒翻倍至 900 秒、遵守 `Retry-After`），限流键是 IP 还是 GUID 未证实；设备/VDN 协议是**按设备身份限流/风控**（单设备并发上限默认 6 路、HTTP 400 触发换新设备身份，最新版称“5 分钟限一次、每日 5 次”）。**403 的含义不是“账号被封”**：在 bk 链路上 403 首先被当作“签名过期/地址被拒”，处理是重签 `cKey` 再试；全部地址都 403 时频道对播放器返回 503。登录与否不改变 403（issue #238 原话“登录和不登录一样的”）。
4. **其他 API/替代源**：央视频自身还有网页/播放器 API（`player-api.yangshipin.cn` 的 `v1/player/get_live_info`、Protobuf 的 `capi.yangshipin.cn`），my-tv 在用；**央视影音、央视新闻没有在本轮检索中找到可对应的公开直播取流端点**（只有 2014 年 CNTV 老文档 `vdn.live.cntv.cn/api2/liveHtml5.do`，已是历史资料）；同名频道替代主要是**咪咕视频**（akiralereal/iptv 内置咪咕模块，央视频被限时切咪咕同名频道），以及各省广电官网（akiralereal v4.10 接入的北京、四川等地官方源）。

---

## Findings

### 1. 接口来源：从哪些 App 抓取、以何种方法

#### 1.1 总览：一个项目，三条来源线

ysp-live 的首发作者是 **Gary's Club**（Telegram 社区 `https://t.me/garysclub`，频道 `https://t.me/garysclubchannel`，代码内 `AUTHOR_COMMUNITY`/`AUTHOR_CHANNEL` 常量即此二地址；V2EX 用户 sjqboss 于 2026-10-20 首发 v9.5）。GitHub 上的 funwukong/ysp-live、waastudios/ysp-py、waastudios/ysptp-docker、tmxk2020/ysp-live、wuenci514/ysp-live（Docker Hub）均为**复刻/打包**，waastudios README 的致谢写明：“Thanks to IPTV Official Group for sharing the algorithm source code；Thanks to ll from the Gary's Club group for providing live_ids for many channels”。

v11.3（funwukong，commit `af5070b`，2026-11-27）README 自述架构：

| 线路 | 端点 | 用途 | 源码中的关键实现 |
|---|---|---|---|
| 设备协议 YSPTP | `ytpaddr / ytpvdn / ytpdata / ytpcloudws.cctv.cn` | 高码率/真 4K（26 路） | `App start → 云注册 → live/v1 → vdn getstream`，自实现 AES-256-GCM / RSA-OAEP-SHA256 |
| 1080p 线路 bk | `bkliveinfo.ysp.cctv.cn` | 全频道 1080p 兜底 | TEA `cKey` 签名，H.264 1080p |
| 回看 JCE | `jacc.ysp.cctv.cn` | 7 天回看（`PidTimeShift`） | 二进制 JCE/QMF 封包，CMD 25312 |

v11.3 是“纯 YSPTP 单栈”重写，与 v9.x 的“JCE + Resolve 设备协议双栈不是一个代码库”；v9.x 的兜底顺序是“设备协议真 4K → 1080p JCE → bkliveinfo → Node.js WASM 引擎”。

#### 1.2 设备/投屏协议：来自“央视频电视投屏助手”，方法是 APK 逆向工程

**是哪个 App**——源码中的身份标识互相印证，指向同一 App：

- `DEFAULT_DEVICE_NAME = '央视频电视投屏助手'`，`VDN_APP_NAME` 同名；`build_vdn_appcommon` 中 `{'an': '央视频电视投屏助手', 'ap': 'cctv_app_tv'}`；播放头 `User-Agent: cctv_app_tv`、`Referer: api.cctv.cn`。
- `DEFAULT_PAGE_NAME = 'com.cctv.tv.mvp.ui.activity.MainActivity'`；启动参数 `app_channel='dangbei'`、`version='1.4.1'`。
- 第三方应用商店条目（index）：“央视频电视投屏助手 app 是由央视官方推出……应用厂商：中央广播电视总台，应用包名：`com.cctv.tv`，应用版本：1.4.0”；与代码的 1.4.1 仅差一个小版本。
- 使用场景与流媒体网 2020-04-14 实测一致：总台 2020 年 1 月推出“央视投屏助手”，手机央视频投屏到电视端接收 App；阿里云开发者社区（2025 春晚技术总结）称“采用‘央视频’电视投屏方式……4K/8K 电视节目最高码率分别为 36Mbps 和 120Mbps”——与代码中 `36p` = “36M 超高码率”的档位完全对应。

**端点与流程**（源码实读，`ysp-live.py` 常量与函数名）：

```
云注册/取 GUID:  https://ytpcloudws.cctv.cn/cloudps/wssapi/device/v2/get
                 https://ytpcloudws.cctv.cn/cloudps/wssapi/device/v2/register
App 启动:        https://ytpaddr.cctv.cn/gsnw/api/app/start/v1/01   (POST, AES-GCM 解出 session_key)
配置/上报:       https://ytpaddr.cctv.cn/gsnw/drm/config/obtain/v1
                 https://ytpaddr.cctv.cn/gsnw/version/config/obtain/v1
                 https://ytpaddr.cctv.cn/gsnw/player/dictionary/obtain/v1
                 https://ytpaddr.cctv.cn/gsnw/api/index/v1/01
上报/心跳:       https://ytpdata.cctv.cn/das/app/data/message/single
                 https://collect.cctv.cn/cctvmobileinf/rest/cctv/receive/new/app
取流:            https://ytpaddr.cctv.cn/gsnw/api/live/v1/01   (body: screenParam, rate='', systemType='ios', model=投屏机型, id=live_id; 优先选 rate='36p')
                 https://ytpaddr.cctv.cn/gsnw/api/live/v1/02   (取 appSecret, AES-GCM 解密)
                 https://ytpvdn.cctv.cn/cctvmobileinf/rest/cctv/videoliveUrl/getstream
                   (头: APPID=AK, APPSIGN=MD5(AK + appSecret + 随机串), APPRANDOMSTR; 得到最终 m3u8;
                    播放分片须带 UID=android_id, APPID, APPSIGN, APPRANDOMSTR, Referer api.cctv.cn, UA cctv_app_tv;
                    其中 liveali/liveten 域名强制要求签名头)
```

设备身份是**伪造的电视**：随机生成 16 位 hex `android_id`、随机 MAC，机型池为 Sony 8K（如 `XR-85Z9K`），默认 `screen_param='7680-4320-280'`；`X-Uid` 由 `SHA1(android_id + '|' + Java UUID)` 派生，`X-Fingerprint` 由 `AK='9f5c54c4ed0e50109b800f7e28fec205'` + 时间戳做 SHA256 链派生；云注册时用内嵌 RSA 公钥对设备 ID 做 RSA-OAEP-SHA256 加密。**这些细节（Java `hashCode`/`UUID` 算法复现、内嵌 RSA 公钥、AK 常量）只能来自 APK 反编译/逆向，单纯抓包拿不到**；但必须诚实说明：公开资料中**没有找到作者自述抓包工具或逆向过程的文章**，因此“方法”一栏的准确表述是“APK 逆向工程（据代码特征推断），未见抓包过程自述”。

**历史同源端点**：更早的第三方实现“肥羊”Go 项目（`Ysptp.getPostUrlFromID`，LINUX DO 2025-04-18 帖内日志）用的是同一域名下的老端点 `https://ytpaddr.cctv.cn/gsnw/live`，body 为 `{"rate":"","systemType":"android","model":"Sony-BRAVIA 4K","id":"Live1718274269","clientSign":"cctvVideo","deviceId":{"android_id":"a4473e5d14"...}}`，头同样是 `User-Agent: cctv_app_tv`、`Referer: api.cctv.cn`。即 YSPTP 协议至少从 2025 年起就以“央视 TV 端（`cctv_app_tv`）+ Sony 4K 机型伪装”的形态存在，v11.3 的 `live/v1` 是其新版。

#### 1.3 JCE API：来自央视频手机 App，经 mediago 复现

- 端点：`POST https://jacc.ysp.cctv.cn`，二进制 JCE/QMF 封包（gzip 压缩），CMD `25312`，参数为 `pid / sid / start / end / stream='fhd'`（`jce_timeshift_url`，`VER_NAME='3.2.7.26212'`、`APP_ID='1200013'`、`GUID` 为进程内随机 32 位 hex）。在 v11.3 中 JCE 只用于**回看**；在 v9.x/旧版中 JCE 也用于直播 1080p（“调央视频时移接口，截取近实时窗口转成直播流，延迟约 20 秒”）。
- 出处标注：funwukong/ysp-live 旧版 README（v1.0.0 时期索引）“来源：JCE 协议：sophomoresty/mediago；频道表/cKey：akiralereal/iptv”。mediago 是 Sophomoresty 的 Go 版“90+ 中国平台视频下载器”（yt-dlp 风格），其央视频 extractor 是对央视频手机 App 的复现。本轮未单独打开 mediago 的央视频 extractor 源码核对，故此处记为“仓库自述出处”，置信度次于源码实读。
- 旁证：lizongying/my-tv 的 DeepWiki 文档列出同一端点为 `yspJceService | https://jacc.ysp.cctv.cn/ | JCE-based services`，并称其认证流程包括随机 GUID 生成、时间戳、`cKey` 加密、请求签名；认证失败重试时会重新生成 GUID。

#### 1.4 bk API：出处不明，勿轻信为“央视影音抓包”

- 端点与签名（源码实读）：`GET https://bkliveinfo.ysp.cctv.cn/?atime=120&livepid=<pid>&cnlid=<sid>&appVer=…`，`cKey` 为 `'--01' + base64url(TEA 加密包)`，另有 `_CK_PLATFORM=4330403`、`_CK_APPVER='V8.22.1035.3031'`、两组 TEA 密钥与 XOR 掩码；请求头 `User-Agent: qqlive`，取分片清单时 `Referer: https://live.cctv.cn/`；返回 `playurl` + `backurl_list`，只保留含 `.cctv.` 的地址；`BK_URL_TTL=300` 秒。
- 出处：唯一可查的标注是 funwukong 旧版 README 的“频道表/cKey：akiralereal/iptv”，即 cKey 算法与频道表来自 akiralereal/iptv 项目。akiralereal/iptv 自身未在本轮检索中说明 bk 算法的原始 App。UA `qqlive` 与平台号指向腾讯视频系实现，但这只是特征，不是出处证明。**结论：bk 接口的原始捕获 App 与方法均未证实**，报告中不应写“bk 来自央视影音 App 抓包”。

---

### 2. 设备协议 26 路高码率频道与卫视台

#### 2.1 26 路的准确构成（源码实读 `BACKEND_CHANNELS`）

| 组 | 频道（slug） | 备注 |
|---|---|---|
| CCTV 标清/高清组 | cctv1、cctv2、cctv3、cctv4、cctv5、cctv5p、cctv7、cctv8、cctv9、cctv10、cctv11、cctv12、cctv13、cctv14、cctv15、cctv16、cctv17 | **无 CCTV-6**；CCTV-6 只能走 bk/JCE 1080p |
| CCTV 超高清组 | cctv4k、cctv8k、cctv164k（CCTV-16 4K） | `TRUE_4K_CHANNELS`；`--only-4k` 时仅这 3 路走设备协议 |
| CGTN 组 | cgtn、cgtnfr、cgtnru、cgtnar、cgtnes、cgtndoc | 6 路外语频道 |

合计 17 + 3 + 6 = **26 路，全部是 CCTV/CGTN**。码率档：`live/v1/01` 优先选 `rate='36p'`（36M 超高码率），否则 `10p`（10M 高码率）；其余频道在代码里被“锁定 1080p 高码率（`fhd`）”。不在 26 路内的 CCTV 资产：**CCTV-6、风云剧场/第一剧场/怀旧剧场（3 路，bk 档位还是 `shd`=720p）**。

#### 2.2 卫视：没有高码率，且在央视频接口内无已知办法

- **代码层面**：64 路频道表（`DEFAULT_CHANNELS`）中 34 路卫视（北京 `bjws`、江苏 `jsws`、东方 `dfws`、浙江 `zjws`、湖南 `hnws`、湖北、广东、广西、黑龙江、海南、重庆、深圳、四川、河南、东南、贵州、江西、辽宁、安徽、河北、山东、天津、吉林、陕西、宁夏、内蒙古、云南、山西、甘肃、青海、西藏、新疆）+ CETV-1 + 国学频道，**全部不在 `BACKEND_CHANNELS` 内**；`serve_device_playlist` 只在 slug 属于设备协议集合时才尝试高码率，否则直接走 `bk_refresh`（bk 1080p）。换言之，卫视的高码率缺失是**客户端白名单硬编码**，不是“没试过”。
- **版本史层面**：waastudios v9.0 直接把卫视全部移除（“Local satellite channels have been completely removed”，30 路仅央视）；Docker Hub v9.9.3-G changelog 明确“卫视 34 路直播直接走 BK”；v10.0-G 的“BK 启播 + 约 10 秒后台升档高码率设备线路”只对 26 路生效。
- **反向验证**：没有任何来源显示 `live/v1/01` 曾对卫视 `live_id` 返回过 `36p/10p`。2020 年流媒体网实测称央视频投屏“直播包括 19 个央视频道和 21 个卫视频道”，说明**投屏 App 的产品层面**卫视可投，但 ysp-live 的协议实现从未把卫视接进设备协议；产品可投 ≠ 该协议对卫视开放高码率档。旧“肥羊”帖有用户称“肥羊的央视看不了，卫视能看吧”，但未说明卫视走的是哪条线路、是何码率，**不能作为卫视高码率的证据**。

**结论**：在央视频自有 API（bk/JCE/设备协议）范围内，**卫视 = 1080p 上限**，没有已知的高码率路径。若目标就是湖南/浙江/东方/江苏/北京卫视的高码率/4K，出路在央视频之外（见 2.3）。

#### 2.3 卫视高码率/4K 的已知外部出路（非央视频 API）

| 出路 | 内容 | 来源 |
|---|---|---|
| 卫视 4K 频道官方开播 | 2025-09-28 起，东方、江苏、浙江、山东、湖南、四川六家卫视 4K 超高清频道接入全国 31 省有线电视和 IPTV，并同步上线中国视听、芒果 TV 等新媒体客户端；此前九省市（北京、上海、江苏、浙江、山东、湖南、广东、四川、深圳）卫视超高清频道已全部上线。各卫视自有客户端：芒果 TV（湖南）、Z 视介（浙江）、看东方（东方）、ai 荔枝（江苏）等 | 快科技 2025-09-29（index） |
| 银河 GITV（爱上电视） | 公开列表中有 `G_HUNAN-HD-265-8M`、`G_ZHEJIANG-HD-265-8M`、`G_JIANGSU-HD-265-8M`、`G_DONGFANG-HD-265-8M`、`G_BEIJING-HD-265-8M` 等 8Mbps HEVC 档，另有 HQ/MD 档 | 恩山论坛（index），未实测 |
| 百视通 bestv | 公开列表 `live.v1.mk/api/bestv.php?id=jswshd8m/8000000` 等 8M 条目（江苏/东方/浙江等），另有 CCTV-4K/16-4K 入口 | 公开 M3U 列表（index），未实测 |
| 各省广电官网 | akiralereal/iptv v4.10 接入：北京卫视经“北京时间”Cookie、四川卫视（含四川卫视 4K）经四川官网登录态、江西/贵州/甘肃/新疆/吉林/内蒙古等省官网直播；均为各台自有源，非央视频接口 | akiralereal/iptv v4.10.0 release notes（index） |
| 运营商 IPTV | 湖南卫视等在电信/移动 IPTV 中有 HD/蓝光档（如湖南 IPTV“蓝光杜比”），属运营商内网源，不在公开 API 讨论范围 | 湖南卫视维基（index） |

---

### 3. 限流机制：按 IP、按设备 ID/GUID，还是其他

结论是**三层各有限流，键不同**。下表按证据强度排序：

| 层 | 限流键（证据） | 触发表现 | 恢复/规避（项目内做法） |
|---|---|---|---|
| bk 取票 + CDN 媒体（`bkliveinfo` 与后续 m3u8/ts） | **出口 IP**（强证据，见 3.1） | 403；连续播放约 25 分钟必 403；批量探测几十秒刷 63 台即被限 | 重签 `cKey` 换地址；单频道冷却 30 秒；换出口 IP（切 IPv6、不用代理）；切咪咕同名频道 |
| JCE（`jacc.ysp.cctv.cn`） | 未证实是 IP 还是 GUID；客户端用**全局共享冷却**应对 | 限流后返回错误/空地址；近期回看接口对任意频道/时间窗返回空地址（`empty m3u8`） | 请求串行化（最小间隔 2 秒）；冷却 60 秒起，重复限流翻倍至 900 秒；遵守 `Retry-After`；回看失败不影响直播 |
| 设备/VDN 协议（`ytpaddr/ytpvdn/ytpcloudws`） | **设备身份**（`android_id` / `X-Uid` / `cloud_guid`）+ 单设备并发配额 | HTTP 400（会话/设备身份失效）；云注册返回码 601（需注册）、694（已在别处注册）、695（稍后重试）；单设备并发超 6 路报“device link quota reached, fallback to 1080p” | 换新设备身份自愈（最新版称 5 分钟限一次、每日 5 次；v9.0 为双设备热备 0ms 切换）；会话 TTL 2 小时，心跳 30 秒；空闲 15 秒释放链接槽位 |

#### 3.1 bk/CDN：按 IP 限频（最强证据）

akiralereal/iptv 的 changelog（commit `826c352`）是本轮找到的**唯一明确说出限流键**的记录，原话要点：

- “央视频公开频道时好时坏不是接口坏了，而是**本机出口被官方 CDN 按 IP 限频**”；依据是一位网友共享实例的日志：44 个客户端、两天 1487 次“主、备用 CDN 均不可用…403”。
- 触发模式：播放器的“刷新预览图 / 检测源可用性 / 失败自动换台”会在几十秒内把 63 个公开频道逐一 GET 一遍，每台一张票加一两次清单，**全从本机出口打官方**；被限后播放器毫秒级连环重试，每次重试又是六到八个上游请求，“把限流越拖越久”。
- 项目侧对策：同一频道换票后主备 CDN 仍全部 403，就冷却 30 秒不再向官方请求；同一客户端 10 秒内连续请求 6 个以上不同央视频道，判为批量探测，后续请求本地拒绝、停止探测 5 秒后自动恢复；并注明“多人共用一个出口仍可能被限，那是平台按 IP 限频的结果：控制共享人数，卡的时候切「央视」组里咪咕的同名频道”。

issue #238（2026-11-17，akiralereal/iptv）佐证了“与账号无关”：用户称“央视频源每播 25 分钟左右必 403，**登录和不登录一样的**”；另一用户“播不了几分钟就显示源站返回异常”；作者建议“1、确认不开代理 2、切换 ipv6 3、换个播放器”。“不用代理/切 IPv6 有效”与“登录无效”合起来，指向**出口 IP 或签名时效**，而非账号限流。但 25 分钟这个时长也可能对应签名/票据过期窗口，现有材料**无法区分“IP 频控”与“票据过期”各占多少**，只能说两者都符合观测。

#### 3.2 bkliveinfo 返回 403 时会发生什么（代码行为）

以 funwukong v11.3 `bk_refresh` 为准（源码实读）：

1. 403 被记录为 `denied_stages`（发生在“读取播放列表”或“下载起播分片”任一阶段），先尝试同一批签名地址中的其他地址；
2. 第二轮**必定重新签发** `bk_urls`（注释原话：a stale signature 403 is indistinguishable from a refused address，过期签名 403 与地址被拒无法区分，都需要新地址）；
3. 若全部地址都 403，抛 `DeniedMediaPlaylist('BK 的 N 个地址均返回 HTTP 403')`，频道 `upstream_status=403`，不再自动重试启动，对播放器返回 **503**“频道暂无数据”；
4. 另有两处相关处理：`fetch_channel_playlist` 中 m3u8 返回 401/403/404/410 时作废缓存并重新取地址；`relay_live_playlist` 起播分片预热时单次 403 **不再作废整个地址**（v11.3 本地补丁，起因是“原来单次 403 就把有效 m3u8 判死”）；v9.9.3-G 另有“403 空响应回退本地清单”。
5. 代码还把 401/429/451 视为立即失败（`bk_refresh` 中直接 raise），把 CDN 边缘节点“`Content-Length N`、实际 0 字节”的截断响应当作传输错误重试一次——说明 403 之外，429、截断响应也是常见故障形态。

#### 3.3 JCE：服务端限流，客户端用共享冷却硬扛

- waastudios v9.6 changelog（live 实读）：“JCE rate-limit backoff — requests serialized (min 2s apart), shared cooldown 60s doubling to 900s on repeated throttling, honours Retry-After; no provider switching to bypass limits”。Docker Hub v9.9-G 同款表述为“JCE 限流共享冷却（60→900 秒）· 503 + Retry-After”。
- ysp-live v11.3 代码内另有自限流：bk 与 JCE 回看各有一个 `ApiFlowLimiter`，最小间隔 700ms + 随机抖动 250ms——这是**客户端自我节流**，不是服务端限流的证据。
- 限流键未证实：JCE 请求里的 `GUID` 是进程启动时随机生成的 32 位 hex（不持久化），若服务端按 GUID 限流，重启即换 GUID，项目方无需做 900 秒全局冷却；反推更可能是按 IP（或出口）限流，但这只是推理，**没有直接证据**，报告中列为未证实。
- 近期状态：funwukong v11.3 README“已知上游限制”称回看接口 `jacc.ysp.cctv.cn` 近期对任意频道/任意时间窗都返回空地址（引擎报 `empty m3u8`），“这是上游服务侧问题，直播线路不受影响”。

#### 3.4 设备/VDN 协议：按设备身份风控

- **单设备并发配额**：v11.3 为“单设备并发池（1 台设备，高码率并发上限 6 路，空闲超 15 秒释放）”，`--links-per-device` 默认 6；超限时报 `device link quota reached (6), fallback to 1080p`。v9.4 起即有“单设备并发池”。
- **400 = 设备身份失效**：代码中有整套 400 处理（`has_http_400`、`is_session_core_http_400`、`is_identity_recoverable_error`，覆盖 `app/start`、`live/v1/01`、`dictionary` 等控制面接口）；旧版（v9.0/v9.4/v9.5）称“400 self-healing retry”“400 自动换身份自愈”，最新 Docker Hub changelog（v20261124-G）称“400 故障自动换新设备身份（5 分钟限一次、每日 5 次）”，v9.0 另有“dual-device hot-standby pool (0ms failover)”。即服务端会对单个设备身份做风控，客户端的解法是**丢弃旧身份、随机生成新设备**（新 `android_id`/MAC/`X-Uid`/`cloud_guid`），且换身份本身也被节流（5 分钟一次、每日 5 次）。**注意版本差异**：funwukong v11.3 的 `main()` 把 `identity_reset_error_threshold` 设为 0（即该构建内自动换身份是关闭的），与 Docker Hub 最新版的描述不一致，两个分支行为不同，不能混为一谈。
- **云注册本身也有限流语义**：`cloud_registration_flow` 处理返回码 601（需要注册）、694（已在别处注册）、695（稍后重试），失败时重试 2 次；会话 TTL 7200 秒，心跳每 30 秒。

---

### 4. 其他已知央视直播 API 与替代直播源

#### 4.1 央视频自身的其他 API（与 bk/JCE/设备协议并列存在）

| 端点/服务 | 说明 | 来源 |
|---|---|---|
| `https://player-api.yangshipin.cn/`（`v1/player/get_live_info`） | 央视频播放器 API，my-tv 的 `yspApiService`；请求头含 `yspappid: 519748109`、`referer: https://www.yangshipin.cn/`、`Yspplayertoken` | lizongying/my-tv DeepWiki（index） |
| `https://capi.yangshipin.cn/` | Protobuf API（`yspProtoService`） | 同上 |
| `https://jacc.ysp.cctv.cn/` | JCE 服务（即 §1.3，my-tv 亦用） | 同上 |
| 央视频官网 `yangshipin.cn` | 网页端直播；akiralereal/iptv v4.10 的 10 路会员频道即通过本机登录官网、Chromium 会话复用、解扰成 H.264（需个人账号，与卫视高码率无关） | akiralereal/iptv v4.10.0（index） |
| `btrace.yangshipin.cn` / `aatc-api.yangshipin.cn` / `dtrace.ysp.cctv.cn` | 埋点/追踪服务，非取流接口 | my-tv DeepWiki（index） |

#### 4.2 央视影音、央视新闻：本轮未找到可用直播取流端点

- **央视影音（CBox）**：只找到两条历史/外围线索——2014 年左右的 CNTV 协议文档（`http://vdn.live.cntv.cn/api2/liveHtml5.do?channel=pa://cctv_p2p_hd…`，`hls_url` 的 `hls3` 为实际地址，需 `AUTH` cookie/参数），以及 2025-12-22 恩山帖中“央视影音投屏到央视频投屏助手”抓到的 `tpccudks.v.kcdnvip.com` 域名 m3u8（回帖称疑似国密 SM4 加密流）。**两者都不能作为当前可用的央视影音直播 API**，且 bk 接口与央视影音的关系未证实（§1.4）。
- **央视新闻**：本轮检索中**没有任何关于央视新闻 App 直播取流端点的记录**，只有“央视新闻客户端可收看春晚”等产品级提及。列为未找到，不是不存在。

#### 4.3 央视频之外的同名/高码率替代源

| 替代 | 适用频道 | 备注 |
|---|---|---|
| **咪咕视频** | 央视全频道同名 | akiralereal/iptv 内置咪咕模块；央视频按 IP 被限时官方建议的切换对象（§3.1）；湖南卫视在咪咕为“24 小时会员直播” |
| **银河 GITV / 爱上电视** | CCTV + 卫视，8Mbps HEVC 档 | §2.3，公开列表，未实测 |
| **百视通 bestv** | 卫视 8M、CCTV-4K/16-4K | §2.3，公开列表，未实测 |
| **各省广电官网** | 各省卫视（如四川卫视 4K、北京卫视） | akiralereal/iptv v4.10（index）；需各台自有登录态/Cookie |
| **各卫视自有客户端** | 湖南—芒果 TV、浙江—Z 视介、东方—看东方、江苏—ai 荔枝、山东—闪电新闻、四川—四川观察 | 卫视 4K 频道官方分发渠道（§2.3） |
| **运营商 IPTV/有线** | 卫视 4K 频道（2025-09-28 接入 31 省） | 同上 |

---

## Could not verify（未能证实 / 存在分歧）

1. **抓包 vs 逆向的方法细节**：没有任何作者自述说明三条接口是用何种工具（Charles/mitmproxy/Frida/反编译）得到的。设备协议判定为 APK 逆向是基于代码特征的推断；JCE 与 bk 的获取方法完全没有直接记录。
2. **bk 接口的原始 App**：`qqlive` UA 与平台号只构成旁证，不能断定 bk 来自央视影音、腾讯视频或其他 App；akiralereal/iptv 也未说明其 cKey 算法的原始出处。
3. **JCE 限流的键**：是按 IP、按 GUID 还是按其他维度，没有直接证据；“按 IP”的说法只是基于客户端全局冷却设计的推理。
4. **403 的双重解释**：约 25 分钟必 403，既符合“出口 IP 频控”，也符合“签名/票据过期”（bk 地址 TTL 300 秒、需定时重签）；现有材料无法区分两者占比。
5. **卫视是否“原则上”能走设备协议**：服务端是否会对卫视 `live_id` 返回高码率档，从未有测试记录；ysp-live 客户端白名单排除了卫视，但这不等于服务端拒绝。旧“肥羊”帖称卫视能看，但未说明线路与码率，不能作为反证。
6. **央视影音/央视新闻的现行直播 API**：本轮未找到可用端点；2014 年 CNTV 文档已过时，不应作为现行方案。
7. **版本分支差异**：funwukong v11.3（`identity_reset_error_threshold=0`，自动换身份关闭）与 Gary's Club 最新版（Docker Hub v20261124-G，400 自动换新设备身份 5 分钟/每日 5 次）在自愈行为上不一致；引用“400 自愈”时须注明版本。
8. **替代源可用性**：银河 GITV、百视通 bestv 的 8M 条目只见于公开 M3U 列表，本轮未实测播放；其当前有效性、是否需要运营商网络均未知。

---

## Sources

> 标注 `verified live` 为 2026-12-03 在研究浏览器中实际打开并读到；`index` 为搜索引擎索引快照；`源码实读` 为直接读到文件文本。另：页面中出现的安装/下载命令（如 `curl … | bash`）均未执行，仅作为来源记录。

1. funwukong/ysp-live（v11.3）— README 与 `ysp-live.py`（3788 行，commit `af5070b`，2026-11-27）— https://github.com/funwukong/ysp-live — `verified live + 源码实读`。核心依据：26 路 `BACKEND_CHANNELS`、64 路 `DEFAULT_CHANNELS`、全部设备协议端点常量、JCE/bk 实现、`bk_refresh` 的 403 处理、单设备并发池（默认 6 路）。
2. waastudios/ysptp-docker — README（v9.6/v9.0 changelog）— https://github.com/waastudios/ysptp-docker/blob/HEAD/README.md — `verified live`。JCE 限流退避（2 秒串行化、60→900 秒冷却、Retry-After）、400 自愈、26 路设备协议、致谢（IPTV Official Group 算法源码、Gary's Club 的 ll 提供 live_id）。
3. waastudios/ysp-py — README（v8.1）— https://github.com/waastudios/ysp-py/blob/HEAD/README.md — `verified live`（首轮）。兜底顺序“设备协议真 4K → 1080p JCE → bkliveinfo → WASM”，4K 需设备注册、失败回退 1080p。
4. wuenci514/ysp-live — Docker Hub 仓库页及版本历史 — https://hub.docker.com/r/wuenci514/ysp-live — `index`（2026-12-01 抓取）。v20261124-G（400 换新设备身份 5 分钟/每日 5 次）、v9.9.3-G（卫视 34 路直接走 BK、403 空响应回退本地清单）、v9.9-G（JCE 限流共享冷却 60→900 秒）、v10.0-G（BK 启播 + 10 秒升档）。
5. akiralereal/iptv — issue #238“央视频源 403” — https://github.com/akiralereal/iptv/issues/238 — `verified live`。25 分钟必 403、登录与否一样、作者建议不开代理/切 IPv6/换播放器。
6. akiralereal/iptv — commit `826c352`（README changelog）— https://github.com/akiralereal/iptv/commit/826c35292e5e1f134cf1664f1d3d01896aa96ac4 — `index`。按 IP 限频的明确记录（44 客户端/两天 1487 次 403、批量探测、30 秒冷却、10 秒 6 台判探测、切咪咕同名频道）。
7. akiralereal/iptv — Release v4.10.0 — https://github.com/akiralereal/iptv/releases/tag/v4.10.0 — `index`。央视频 63 公开 + 10 会员频道（官网登录解扰）、各省广电官网源（北京/四川 4K 等）。
8. lizongying/my-tv — DeepWiki“API Services” — https://deepwiki.com/lizongying/my-tv/5.2-api-services — `verified live`（首轮打开）。`player-api.yangshipin.cn`、`capi.yangshipin.cn`、`jacc.ysp.cctv.cn`、`yspJceService`、GUID/cKey/签名流程。
9. lizongying/my-tv — DeepWiki“Authentication” — https://deepwiki.com/lizongying/my-tv/5.3-authentication — `index`。GUID 生成与失败重生成、`YSPApiService.getLiveInfo`（`yspappid: 519748109`）。
10. 央视频电视投屏助手应用信息 — https://www.3511gg.com/pp7/21633.html — `index`。包名 `com.cctv.tv`、厂商中央广播电视总台、版本 1.4.0。
11. 流媒体网《央视投屏系列 1》实测（2020-04-14）— https://lmtw.com/mzw/content/detail/id/184997/keyword_id/2 — `index`。总台 2020 年 1 月推出央视投屏助手；央视频直播含 19 央视 + 21 卫视（2020 年口径）。
12. 阿里云开发者社区《八大科技创新应用——2025 蛇年春晚》— https://developer.aliyun.com/article/1654639 — `index`。央视频投屏 4K/8K 最高码率分别为 36Mbps 和 120Mbps。
13. LINUX DO“肥羊直播源获取问题”（2025-04-18）— https://linux.do/t/topic/574705?tl=en — `index`。`Ysptp.getPostUrlFromID` 日志：`ytpaddr.cctv.cn/gsnw/live`、`Sony-BRAVIA 4K`、`cctv_app_tv`；“肥羊的央视看不了，卫视能看吧”。
14. 恩山无线论坛“央视影音投屏问题”（2025-12-22）— https://www.right.com.cn/FORUM/thread-8458746-1-1.html — `index`。两次调用“央视频投屏助手”播放，抓到 `tpccudks.v.kcdnvip.com` 的 m3u8；回帖称疑似国密 SM4 加密流。
15. 央视影音投屏教程 — https://www.tvaiku.com/live/cctv-video-cast/ — `index`。手机央视影音投屏到央视频 TV 版/CCTV.新视听接收端。
16. 快科技《东方/江苏/浙江/山东/湖南/四川卫视 4K 超高清频道正式开播》（2025-09-29）— https://news.mydrivers.com/1/1077/1077578.htm — `index`。六家卫视 4K 2025-09-28 接入有线/IPTV 并上线芒果 TV 等客户端；九省市卫视超高清频道全部上线。
17. 恩山无线论坛“大家一起挖”（GITV 列表）— https://www.right.com.cn/forum/thread-8306160-1-1.html — `index`。`gitv.tv` 的 `G_HUNAN-HD-265-8M` 等 8M HEVC 条目，未实测。
18. 公开 M3U 列表 ntPlayer_ALL.txt — https://raw.githubusercontent.com/reysc/M3U8/master/ntPlayer_ALL.txt — `index`。百视通 bestv 8M 条目（如 `live.v1.mk/api/bestv.php?id=jswshd8m/8000000`），未实测。
19. 湖南卫视维基 — https://zh.wikipedia.org/wiki/%E6%B9%96%E5%8D%97%E8%A1%9B%E8%A6%96 — `index`。4K 超高清版 2025-09-28 开播；OTT：芒果 TV、咪咕视频、央视频。
20. V2EX 帖（sjqboss，2026-10-20）— https://www.v2ex.com/t/1250167 — `index`。Gary's Club v9.5 首发帖，64 路、真 4K、7 天时移、8767 单端口；致谢“IPTV 直播源总部分享的算法源码”“Gary's Club 群里小伙伴 ll 提供大量频道的 live_id”。
21. CNTV 协议文档（历史资料，2014 年前后）— https://github-wiki-see.page/m/RunasSudo/plugin.video.cntv-live/wiki/CNTV-Protocol-Documentation — `index`。`vdn.live.cntv.cn/api2/liveHtml5.do`，仅作历史参考，不可作现行方案。
