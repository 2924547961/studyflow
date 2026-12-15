# 接口证据与实现边界（2026-10-18）

## Evidence

- 同一 Edge 个人空间正常读到登录状态；因此本轮未再次输入账号密码，也未验证新登录流程。
- 在个人空间点击“课程”，`#frame_content` 实际指向 `https://v24.chaoxing.com/fyportal/courselist/course`。
- 课程列表中的链接路径为 `/fyportal/courselist/entercoursenewfy`，带 role、courseId、clazzId、cpi 与页面产生的签名。
- 使用实际链接在同一页导航成功，目标课程目录显示0/48。
- `#frame_content-zj` 内 `.chapter_item[id^="cur"]` 的 `.bntHoverTips` 实际文本为“2个待完成任务点”。
- 点击“作业”后 `#frame_content-zy` 指向 `/mooc2/work/list`；本课全部筛选下0/0、暂无作业。
- 作业页面静态源码引用 `/mooc-ans/mooc2/work/list`（筛选）和 `/mooc2/work/answer-list`（作答记录）。源码引用不等于接口调用已验证。
- `client.py` 中 `/fanyalogin`、旧课程列表及 courselistdata 只是现存实现；本轮未通过它们登录或发请求。

## Finding

这些是已观测页面路径，不是“平台全部 API”。不能推导 HTTP 方法、必填签名、评分与提交协议全部有效。
签名、session token、密码不写入技能或接口目录；跟随当前页面正常生成的导航。
不建立独立 HTTP 会话来冒充复用 Edge。

## Path

已实现：目录明确待完成状态解析与首个目标选择；人脸暂停；已判分测验阻止重交；作业空列表检查；考试既有逐题计划/暂存回读流程保留。
未实现：MCP内独立后台 Edge 执行器、非空作业答题/提交适配、后台两分钟通知与系统弹窗。
磁盘1.6.3需重载后再以capabilities确认；不能把本地导入测试冒充实时MCP升级。
