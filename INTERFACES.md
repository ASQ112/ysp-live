# 央视频直播接口清单（当前可用）

> 备份目的：原作者（Gary's Club）已于 2026-11-29 宣布 ysp-live 永久停更，最后版本 v20261124。本文档把当前仍可用的接口、频道与限流情况固定下来，以免上游删除后无据可查。
>
> 整理时间：2026-12-03；网关实现见本仓库 `ysp-live.py`（原版 v20261124 + 维护补丁）；调研报告见 `docs/`（两份深研报告）。

## 一、总览

| 接口 | 用途 | 状态（2026-12-03） |
| --- | --- | --- |
| 设备/投屏协议 YSPTP | 高码率 10M / 超高码率 36M（4K/8K） | 可用，26 路央视/CGTN |
| bk（bkliveinfo） | 1080p 备用直播 | 可用但常被 CDN 按出口 IP 限流（403） |
| JCE（jacc） | 直播 + 7 天回看 | 直播已死（服务端返回空地址）；回看同样空地址 |

64 个频道 = 央视 30 路 + 卫视 34 路。其中 26 路走设备协议出高码率，其余 38 路只能走 1080p（bk/JCE）。

## 二、设备/投屏协议 YSPTP（高码率）

来源：总台官方 TV 端 App“央视频电视投屏助手”（包名 com.cctv.tv，代码内版本 1.4.1、渠道 dangbei），APK 逆向工程复现。

### 端点

- App start：`https://ytpaddr.cctv.cn/gsnw/api/app/start/v1/01`
- 云注册/取号：`https://ytpcloudws.cctv.cn/cloudps/wssapi/device/v2/get|register`
- 直播取流：`https://ytpaddr.cctv.cn/gsnw/api/live/v1/01`、`.../v1/02`
- VDN 取最终地址：`https://ytpvdn.cctv.cn/cctvmobileinf/rest/cctv/videoliveUrl/getstream`
- 相关：`ytpdata.cctv.cn`、`ytpcloudws.cctv.cn`

### 流程

App start → 云注册（拿 cloud GUID）→ live/v1/01|02 → VDN getstream → 最终播放地址 → 心跳维持（30 秒一次）。

### 关键参数

- 单设备并发上限：默认 6 路（超限回退 1080p）。
- 会话 TTL：2 小时；空闲 15 秒释放槽位（本仓库网关改为 60 秒）。
- HTTP 400 触发换新设备身份（官方做法：5 分钟限 1 次、每日最多 5 次）。
- 档位：`10p` = 10M 高码率；`36p` = 36M 超高码率（4K/8K 频道）。
- 设备身份：随机电视机型池（Sony 8K XR-85Z9K 等）+ 随机 android_id / MAC / x_uid；本仓库网关默认每次启动生成全新随机设备码（`--fresh-device`）。

### 26 路高码率频道（全部为央视/CGTN）

CCTV-1 综合、2 财经、3 综艺、4 中文国际、5 体育、5+ 体育赛事、7 国防军事、8 电视剧、9 纪录、10 科教、11 戏曲、12 社会与法、13 新闻、14 少儿、15 音乐、16 奥林匹克、16 4K、17 农业农村、4K 超高清、8K 超高清、CGTN、CGTN 法语、俄语、阿拉伯语、西班牙语、纪录。

**不含 CCTV-6 电影和 3 个剧场频道；全部 34 路卫视在央视频接口内无高码率**（v11.3 客户端白名单排除全部卫视；v9.0 曾直接移除卫视）。卫视高码率/4K 的出路在央视频之外（咪咕、GITV、百视通、各省广电官方 App）。

## 三、bk（bkliveinfo，1080p 备用）

来源：原始 App 出处未证实；唯一标注是“频道表/cKey：akiralereal/iptv”。

### 端点

- `https://bkliveinfo.ysp.cctv.cn/?...`（GET，TEA cKey 签名）

### 请求特征

- UA：`qqlive`；Referer：`https://live.cctv.cn/`；平台号 `4330403`；appVer `V8.22.1035.3031`；`device=iPhone`；`sysver=ios18.2.1`。
- 每次请求的 `guid`、`cKey`、`flowId` 均为现随机生成（`os.urandom`），无固定设备码。
- 返回：`playurl` + `backurl_list`（主备 CDN 地址，dtocnc 与阿里云轮换）。

### 状态与限流

- 地址有效期：约 5 分钟（网关 `BK_URL_TTL=300`，过期重拉；同一地址第二次拉会 403）。
- **CDN 按出口 IP 限频**（最强证据：akiralereal/iptv commit ec2b5df，“本机出口被官方 CDN 按 IP 限频”；44 客户端、两天 1487 次 403；几十秒刷 63 台即被限；重试加重限流）。
- 用户报告每播 25 分钟左右必 403 一次（akiralereal/iptv issue #238），但**没有任何来源公布 bk 签名 TTL 为 25 分钟**，不可当作固定有效期；IP 限流与票据过期各占多少无法区分。
- 403 时各项目做法：立即重签重取、冷却（本仓库网关：403 后全局冷却 600 秒）、主备 CDN 切换、卡住切咪咕同名频道；不开代理、切 IPv6、换播放器也被建议过。
- 注意：移动宽带为 CGNAT（几千人共用一个出口 IP），bk 只按 IP 计数，不区分后面是多少人。

## 四、JCE（jacc，直播已死）

来源：央视频手机 App（com.cctv.yangshipin.app.androidp）。

### 端点

- `https://jacc.ysp.cctv.cn`（PidTimeShift，CMD 25312）

### 状态

- **直播已死**：2026 年 11 月底起，回看接口（PidTimeShift）对任意频道/任意时间窗返回空地址（empty m3u8），服务端问题，无官方公告，无人说会修。
- 时间线：JCE 直播 2026-11-14 还有人实测通过；11-27 funwukong/ysp-live 升 v11.3 时已把直播挪到设备协议 + bk，JCE 只留回看。
- 限流：服务端限流，客户端共享冷却（请求串行化 ≥2 秒、冷却 60 秒翻倍至 900 秒、遵守 Retry-After）；限流键是 IP 还是 GUID未证实。
- 网关内 JCE 失败后自动 fallback 到 bk。

## 五、其他接口

- `player-api.yangshipin.cn`（v1/player/get_live_info，yspappid 519748109）、`capi.yangshipin.cn`（Protobuf）：见 my-tv DeepWiki，未在本仓库网关中使用。
- 央视影音、央视新闻：本轮调研未找到可用直播取流端点。
- 咪咕视频：央视频被限时切咪咕同名频道；免费档最高 720p，1080p/4K 需 VIP。

## 六、本仓库网关的关键改动（相对原版 v20261124）

- 接口代理：bk/jacc 调用走代理（默认 `http://10.0.0.1:7890`，代理失败回退直连一次；启动检测拿到任何 HTTP 响应哪怕 403 算通）。
- bk 403 全局冷却 600 秒（冷却期内不再调 bk 接口）。
- 换台防抖默认 0（切台立刻要高码率，不再先出 10 秒 1080p）。
- 高码率链接闲置保留 60 秒（60 秒内切回去直接用现成地址）。
- 多设备池：默认 5 台设备，每台 6 路，共 30 路，覆盖全部 26 个高码率频道；频道按 crc32 稳定分到各台；每台独立 device JSON / GUID / 注册 / 心跳。
- 设备码随机：每次启动生成全新随机设备身份（`--fresh-device`，默认开）。
- 启动预取：启动后后台逐个拉取全部 26 个高码率频道地址并存好（`--prefetch-all`，默认开）。
- `/diag` 诊断页按设备槽位列出每台占用的频道。

## 七、频道清单

64 个频道（央视 30 + 卫视 34），见 `live-source.m3u` / `live-source.txt`。26 路高码率见第二节；其余 38 路只走 1080p。

## 八、来源

- funwukong/ysp-live（v11.3，commit af5070b，2026-11-27）
- akiralereal/iptv（commit ec2b5df、issue #238、v4.10.0）
- waastudios/ysptp-docker、wuenci514/ysp-live（Docker Hub）
- lizongying/my-tv（DeepWiki API 章节）
- Gary's Club（t.me/garysclub / t.me/garysclubchannel），首发方，2026-11-29 宣布永久停更
- 详细调研报告见 `docs/` 目录。
