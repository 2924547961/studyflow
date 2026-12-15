# 泛雅网页作业读取与提交
适用于用户明确指定的课程作业。使用已登录浏览器与电脑操作技能，遵守当前工具的上传和确认规则。原生 MCP 的作业清单检查保留，以下是浏览器扩展流程。
1. 核对账号、课程、作业标题、截止时间和状态。从课程页作业列表点击唯一匹配标题。检查新标签的 document.body.innerText 及题目图片，不能只读 AX 标题。按题号记录题干、分值、格式及现有答案。
2. 用可见题目容器 [id^=question] 定位各自的 iframe[id^=ueditor_] 和 [title="图片"]。先查已有内容，避免覆盖。按题干准备逐题文字或截图。涉及源程序的截图要用实际运行结果。
3. 先注册 filechooser，再点击当前图片弹窗 iframe 内的文件选择按钮，用绝对路径 setFiles。核对编辑器内 img 数量、加载状态、题号及文本。弹窗 ID 每次从页面读取。未授权提交时仅做读取或按请求暂存。
4. 仅在用户明确要求提交对应作业且逐题核验通过时点提交，检查二次确认文案并按用户授权处理。以作业列表已交或待批阅为凭据。结果未知时只读回查，禁止重放。认证由用户处理。

普通作业优先使用 homework_workflow，旧连接可经 desktop_account_tool(account_id, tool_name="homework_workflow", arguments=参数)；直接工具额外传 account_id。list 传 course 精确课程名，后续带 session 和 work_id；open、read 获取题号及 revision。image 传 answers={题号:{}} 取截图，draft 同时传 revision 使用已配置模型，也可由宿主审题。fill 传 revision 和 answers={题号:{text:答案,image:可选本地图片绝对路径}}，逐题回读。只有明确授权对应作业且逐题核对后才 submit 最新 revision 和 confirm=true；未知只 verify，不重放。close 关闭该作业窗口。适配原生列表和 UEditor，未覆盖题型、分页或登录异常时按下文网页流程。桌面入口为作业完成检测 → 处理所选作业。
