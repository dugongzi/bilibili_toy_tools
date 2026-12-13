# Toy 模板功能与后端接口分析

分析日期为 2026-12-13。

## 分析范围与结论

分析对象为 `D:\Dev\Projects\IDEA_PROJECTS\bilibili-toy-resource-hub\toy-template`，并参照同项目的独立 PHP 后端核对接口。

这是一个 B 站 Toy 资源领取单页，核心流程为浏览资源、检测关注及三连、领取资料，同时包含免费福利、客户端推广和排行榜。

按独立业务操作计数，合并重复入口、桌面和移动端操作后，共 **7 类、20 项功能**，对应 **6 类 HTTP 接口、3 个 B 站 Toy SDK 方法**。

本文基于源码静态分析，未请求线上接口，也未在真实 Toy 环境中运行。功能数量表示代码包含的能力，不表示所有能力已在线验证。

## 一、功能清单与接口映射

同一操作在普通领取和免费福利弹窗中复用时合并计数。关闭弹窗、加载提示、静态文案和演示状态按钮不单独计入。

| 模块 | 编号 | 功能 | 对应接口或实现方式 |
|---|---|---|---|
| 资源浏览 | 1 | 加载资源列表，展示标题、分类和封面 | GET /save.php?mode=links |
| 资源浏览 | 2 | 按标题、分类、BV 号搜索 | 前端本地筛选 |
| 资源浏览 | 3 | 分类筛选 | 前端本地筛选，分类可从 mode=config 获取 |
| 资源浏览 | 4 | 展开更多资源，每次增加 12 条 | 前端分页 |
| B 站导航 | 5 | 打开 UP 主主页、引导关注 | SDK navigate，type 为 space |
| B 站导航 | 6 | 打开对应视频 | SDK navigate，type 为 video |
| 领取资格 | 7 | 打开资源领取弹窗 | 前端弹窗，随后自动检测资格 |
| 领取资格 | 8 | 检测关注、点赞、投币、收藏 | SDK getAuthorRelation、getVideoUserActions |
| 领取资格 | 9 | 展示未达标项、未登录和检测异常状态，引导完成条件 | 根据 SDK 结果渲染 |
| 领取资格 | 10 | 重新检测领取资格 | 再次调用上述 SDK |
| 资料领取 | 11 | 获取并复制资源链接 | GET /claim.php 获取，剪贴板复制 |
| 资料领取 | 12 | 复制资源提取码 | 使用领取接口返回的 links[].code |
| 资料领取 | 13 | 获取并复制配套提示词 | 使用领取接口返回的 claim.instruction |
| 福利与推广 | 14 | 免三连领取最新福利 | GET /save.php?mode=free_offer |
| 福利与推广 | 15 | 下载、重新下载配套客户端 | 使用远程配置中的 promo.downloadUrl |
| 福利与推广 | 16 | 复制安装包链接，并按配置解锁提示词 | 前端交互，配置来自 mode=config |
| 排行榜 | 17 | 打开并展示三连排行榜，最多 20 项 | GET /save.php?mode=rank |
| 排行榜 | 18 | 刷新排行榜 | 再次调用排行榜接口 |
| 站点配置与统计 | 19 | 加载作者信息、分类、推广横幅和领取配置 | GET /save.php?mode=config |
| 站点配置与统计 | 20 | 上报访问、点击、领取、复制、下载等行为 | POST /event.php |

主要源码位置如下。

- [资源列表、筛选和事件绑定](file:///D:/Dev/Projects/IDEA_PROJECTS/bilibili-toy-resource-hub/toy-template/toy/index.html#L2458-L2515)
- [资格检测逻辑](file:///D:/Dev/Projects/IDEA_PROJECTS/bilibili-toy-resource-hub/toy-template/toy/index.html#L2560-L2614)
- [资源、提示词和安装包操作](file:///D:/Dev/Projects/IDEA_PROJECTS/bilibili-toy-resource-hub/toy-template/toy/index.html#L2713-L2806)
- [免费福利与初始化加载](file:///D:/Dev/Projects/IDEA_PROJECTS/bilibili-toy-resource-hub/toy-template/toy/index.html#L2920-L2993)

## 二、后端 HTTP 接口

当前配置的后端基址为 `https://v2.lsj.baby`，站点标识为 `site1`。配置见 [config.js](file:///D:/Dev/Projects/IDEA_PROJECTS/bilibili-toy-resource-hub/toy-template/toy/config.js#L5-L14)。

`save.php` 按 mode 区分业务，本文按业务用途将其计为 4 类接口。GET 请求通常附加 t 时间戳以避免缓存。

| 方法 | 路径 | 主要参数 | 返回结构 | 使用场景 |
|---|---|---|---|---|
| GET | /save.php | site、mode=links、t | 资源数组 | 首次加载资源库 |
| GET | /save.php | site、mode=config、t | 站点配置对象 | 作者信息、分类、推广配置 |
| GET | /save.php | site、mode=rank、t | {ok, rank}，rank 为 BV 号到次数的映射 | 打开、刷新排行榜 |
| GET | /save.php | site、mode=free_offer、t | {ok, free} | 免费领取最新福利 |
| GET | /claim.php | site、bvid、checks、t | {ok, claim, links} | 三连检测通过后领取 |
| POST | /event.php | Query 中的 site，Body 中的行为数据 | {ok} 或 {ok,deduped} | 行为统计 |

### 2.1 资源列表

完整业务路径为 `GET /save.php?site={siteId}&mode=links`。

| 字段 | 用途 |
|---|---|
| bvid | 视频标识、检测与领取依据 |
| title | 资源标题 |
| category | 分类 |
| cover | 封面 |
| play | 前端读取该字段，当前未用于实际视频播放 |
| links | 可选资源链接数组 |

前端约 4 秒超时，仅在返回非空数组时替换资源。接口失败或返回空数组时，使用本地快照或内置示例。

该 GET 接口公开访问，没有密码或用户 Token 鉴权。

源码见 [列表加载与回退](file:///D:/Dev/Projects/IDEA_PROJECTS/bilibili-toy-resource-hub/toy-template/toy/index.html#L2958-L2982)、[后端列表接口](file:///D:/Dev/Projects/IDEA_PROJECTS/bilibili-toy-resource-hub/backend/save.php#L179-L183)。

### 2.2 站点配置

完整业务路径为 `GET /save.php?site={siteId}&mode=config`。

返回配置主要包含 author、categories、promo，后端配置结构还包含 weights 和 milestones。前端实际使用作者名称、简介、头像、分类列表和推广配置，请求约 3.5 秒超时。

该 GET 接口公开访问，没有密码或用户 Token 鉴权。

源码见 [applyConfig](file:///D:/Dev/Projects/IDEA_PROJECTS/bilibili-toy-resource-hub/toy-template/toy/index.html#L2947-L2956)、[配置接口](file:///D:/Dev/Projects/IDEA_PROJECTS/bilibili-toy-resource-hub/backend/save.php#L185-L188)。

### 2.3 三连排行榜

完整业务路径为 `GET /save.php?site={siteId}&mode=rank`。

后端返回 BV 号到次数的映射，前端过滤零记录、降序排序，最多展示 20 项。

排行榜按视频资源的三连解锁次数排序，不包含用户个人排名。计数来自后端的 claim_unlocked 埋点记录。该 GET 接口公开访问。

源码见 [排行榜前端](file:///D:/Dev/Projects/IDEA_PROJECTS/bilibili-toy-resource-hub/toy-template/toy/index.html#L2523-L2549)、[排行榜后端](file:///D:/Dev/Projects/IDEA_PROJECTS/bilibili-toy-resource-hub/backend/save.php#L205-L237)。

### 2.4 最新免费福利

完整业务路径为 `GET /save.php?site={siteId}&mode=free_offer`。

成功返回的 free 对象包含 bvid、title、cover、claim 和 links。

后端以资源列表第一项作为最新福利，再读取对应领取内容。没有可领取的提示词和资源链接时返回 404。该接口没有用户登录或三连校验。

源码见 [免费福利接口](file:///D:/Dev/Projects/IDEA_PROJECTS/bilibili-toy-resource-hub/backend/save.php#L149-L176)。

### 2.5 资源领取

完整业务路径为 `GET /claim.php?site={siteId}&bvid={bvid}&checks={checks}`。

checks 参数包含以下四项。

```text
followed,liked,coined,favorited
```

返回的 claim 用于提示词或 Skill 指引，links 用于资源链接和提取码。

服务端校验情况如下。

- 仅允许 GET，OPTIONS 用于预检。
- bvid 必须符合 `^BV[0-9A-Za-z]{10}$`。
- checks 必须包含上述四个字符串，否则返回 403。
- 资源不存在时返回 404。
- 当前后端没有独立核验 B 站用户的真实关注和三连状态，也没有用户 Token 校验。

真实状态检测发生在前端 SDK。不能将客户端传入的 checks 视为服务端独立验证的凭据。

源码见 [claim.php](file:///D:/Dev/Projects/IDEA_PROJECTS/bilibili-toy-resource-hub/backend/claim.php#L16-L39)。

### 2.6 行为埋点

完整业务路径为 `POST /event.php?site={siteId}`。

Body 为 JSON 字符串，Content-Type 使用 text/plain;charset=UTF-8，基础字段包括 event、device、date、ts，相关资源行为会附加 bvid。前端设置 keepalive。

| 行为 | 主要事件 |
|---|---|
| 页面访问 | page_view |
| 资源点击、看视频 | resource_click、resource_watch |
| 打开领取、解锁成功 | claim_open、claim_unlocked |
| 打开 UP 主主页、排行榜 | go_space、rank_open |
| 免费领取 | free_claim |
| 复制资源链接或提取码 | pan_copy |
| 下载、复制安装包 | dl_direct、dl_copy、free_dl_copy |
| 提示词解锁与复制 | prompt_unlock、prompt_copy、free_prompt_unlock、free_prompt_copy |

后端有事件白名单、Referer 白名单和去重逻辑，没有用户身份 Token 鉴权。默认允许配置的站点域名、本地地址以及指定 B 站相关域名，按 IP、日期、事件、设备及可选 BV 号去重。

源码见 [前端埋点封装](file:///D:/Dev/Projects/IDEA_PROJECTS/bilibili-toy-resource-hub/toy-template/toy/index.html#L2377-L2395)、[event.php](file:///D:/Dev/Projects/IDEA_PROJECTS/bilibili-toy-resource-hub/backend/event.php#L10-L135)。

## 三、B 站 Toy SDK 依赖

以下方法由 B 站宿主提供，需要与自有后端 HTTP 接口分别对接。

| SDK 方法 | 参数 | 作用 |
|---|---|---|
| getAuthorRelation() | 无 | 检查是否关注作者，是否为作者本人 |
| getVideoUserActions() | {videos:[{bvid}]} | 获取点赞、投币数量、收藏状态 |
| navigate() | {type, id} | 跳转 UP 主空间或视频 |

领取条件为关注、点赞、至少投币一次、收藏全部满足。作者本人会被前端直接视为通过。

普通浏览器无法完成真实 Toy 资格检测。导航在 SDK 调用失败时会尝试打开普通 B 站网址。检测逻辑处理未登录、宿主未就绪、字段缺失和超时等状态，并对宿主未就绪进行有限重试。

源码见 [SDK 检测与导航](file:///D:/Dev/Projects/IDEA_PROJECTS/bilibili-toy-resource-hub/toy-template/toy/index.html#L2560-L2627)。

## 四、演示、可选功能与实现边界

| 项目 | 当前情况 |
|---|---|
| 本地示例数据 | 快照包含 2 条示例资源，页面另有 1 条内置回退资源 |
| 预览状态 | 包含未达标、已通过、未登录切换，可绕过真实检测展示状态 |
| 演示领取内容 | 已通过预览路径在无法取得真实内容时会构造示例提示词 |
| 推广横幅 | 默认关闭，需远程配置启用并提供下载地址 |
| 两步解锁 | 默认关闭，启用后下载或复制安装包链接即可在前端解锁提示词，不核验实际安装 |
| 热度接口 | 预留地址为空，当前不会请求 |
| 搜索、分类、分页 | 全部在前端完成，没有对应的独立后端接口 |
| 管理能力 | 模板没有资源编辑、上传、后台登录等管理页面 |
| 后端实现 | 模板目录内没有后端，同项目另有独立 PHP 后端 |

示例与预览逻辑见 [data.js](file:///D:/Dev/Projects/IDEA_PROJECTS/bilibili-toy-resource-hub/toy-template/toy/data.js#L1-L20)、[预览状态处理](file:///D:/Dev/Projects/IDEA_PROJECTS/bilibili-toy-resource-hub/toy-template/toy/index.html#L2834-L2867)。

### Skill 资源读取链路

后端还有 `/skills/{id}/SKILL.md` 资源读取链路。模板可能从领取结果中获得该地址并复制给用户，模板本身没有直接 fetch 此接口，因此不计入上述 6 类 HTTP 接口。

该路径由服务器重写到 PHP 实现，按请求环境返回 Markdown、浏览器引导页或受限内容。它是领取内容的后续消费链路。相关实现见 [skill.php](file:///D:/Dev/Projects/IDEA_PROJECTS/bilibili-toy-resource-hub/backend/skill.php)。

### 其他后台接口

同项目后端还存在 campaign、triple_count、triple_report、verify、save_config、overview、skill_probe、clear_skill_probe、load、video_info、sync_up_videos、import_bvids、save_campaign 等 mode。

这些模式未纳入模板当前实际 fetch 调用链，不能全部计为模板自身功能。本文不展开管理后台的接口合同。相关实现见 [save.php](file:///D:/Dev/Projects/IDEA_PROJECTS/bilibili-toy-resource-hub/backend/save.php)。

## 五、模板结构与打包

模板由静态 HTML、配置文件、资源快照和两张图片组成，没有前端构建框架。

[pack_toy.py](file:///D:/Dev/Projects/IDEA_PROJECTS/bilibili-toy-resource-hub/toy-template/pack_toy.py) 负责生成 `toy-<upMid>.zip`，保持包内 toy 目录结构。

打包要求包含以下文件。

- [index.html](file:///D:/Dev/Projects/IDEA_PROJECTS/bilibili-toy-resource-hub/toy-template/toy/index.html)
- [config.js](file:///D:/Dev/Projects/IDEA_PROJECTS/bilibili-toy-resource-hub/toy-template/toy/config.js)
- [data.js](file:///D:/Dev/Projects/IDEA_PROJECTS/bilibili-toy-resource-hub/toy-template/toy/data.js)
- [hero-mascot.png](file:///D:/Dev/Projects/IDEA_PROJECTS/bilibili-toy-resource-hub/toy-template/toy/assets/hero-mascot.png)
- [qwenwork-logo.png](file:///D:/Dev/Projects/IDEA_PROJECTS/bilibili-toy-resource-hub/toy-template/toy/assets/qwenwork-logo.png)

缺少必要文件会终止打包。脚本解析 apiOrigin、siteId、upMid 和 upName，对部分配置给出警告，配置警告本身不会阻止生成测试包。

## 六、后续迁移范围

将模板接入当前项目时，核心范围如下。

1. 资源列表与站点配置。
2. B 站 Toy 关注、三连检测和导航。
3. 普通资源领取与最新免费福利。
4. 资源链接、提取码、提示词复制。
5. 可配置的客户端推广与两步解锁。
6. 行为埋点及资源解锁排行榜。

需要重点确认领取接口的服务端校验方式，以及是否保留面向用户可见的演示状态入口。这两处直接影响真实领取条件的有效性。
