# 历史浏览器控制器流程

仅在实际选择 browser_controller_handoff / existing_browser_controller，或考试工具明确要求控制器时读取。以下“不启动独立浏览器”“单标签”等限制只约束该传输，不能覆盖课程 single_process_direct、多账号独立进程或用户指定1.25倍速。课程默认入口以 SKILL.md 为准。

先调用 `capabilities`。统一入口为 `python -B -m chaoxing_learning_mcp`，注册名 `studyflow`。
课程复用现有 Edge 的单一标签页；确认
`course_transport.legacy_independent_browser_disabled=true` 且 `attach_course_browser`
等新工具可见后再操作。缺少时请重载 MCP；不要调用旧工具验证，以免旧进程再次新开浏览器。
本机项目位于
`<STUDYFLOW_ROOT>`。
工具不可见时明确报告连接状态，不能把本地代码存在说成已接入。

## 宿主自动恢复（用户持续授权）

开始课程操作前读取 [自动恢复与课程执行约定](references/autonomous-recovery.md)。Edge 未启动、会话过期及普通导航问题先按该约定自行处理；同类故障只做一次有证据的恢复。宿主执行与 MCP 计划分开报告。

## 按任务触发

所有流程使用同一个 `studyflow` MCP。入口为 `chaoxing_learning_mcp.studyflow`，
`course_tasks.py` 提供课程任务，`exam_tasks.py` 提供考试。保留此技能名兼容旧调用。
先按用户意图与实际任务点类型调用 `route_learning_task(task_type)`；它只返回流程，不执行操作。

- `course`：先 `begin_learning_flow(browser_id, tab_id, courses)` 创建有序队列，
  后续 `observe_learning_flow` 根据同页URL/DOM分流登录、指定课程、章节任务与进度。
  已有用户凭据时传 `credentials_available_to_controller=true`，缺少时向用户索取并
  `acknowledge_flow_credentials`，密码只交现有浏览器控件，不写文件或回显。
  登录前 `mark_flow_login_attempt` 标记一次尝试，随后独立回读；协议、验证码、
  人脸信息采集等额外步骤停在平台要求处，不用别的通道绕过。
  `learning_flow_progress` 显示实际回读进度，`defer_learning_item` 仅记录阻塞，不据此跳过当前任务继续队列，
  账号级阻塞不靠换课消除。底层课程DOM仍由 `attach_course_browser` / `observe_course_browser` 处理。
  同一服务只绑定一页，切课仍复用该页；不导出 cookies，不新开浏览器或重新登录。
- `quiz`：控制器正常打开测验，采集实际 iframe URL/HTML 给 `observe_course_browser`。
  已判分测验跳过；未解码或结构不完整时保留，不在页面注入脚本。按下方规则审阅后
  调用 `prepare_course_quiz`，控制器用正常选项控件选择，再提供新的同题 DOM；
  `release_course_quiz` 核对新观察与实际2–5秒间隔。仅放行一次提交，结果不明不重放。
  提交后独立读取评分页交给 `confirm_course_quiz`；完整逐题评分才确认结果与缓存。
- `video`：用户要求时在现有页面用正常控件真实静音播放；沿用主技能的用户指定速率，当前默认1.25倍。控制器只读采集实际媒体
  current_time、decoded_frames、observed_monotonic、muted、playback_rate，交给
  `inspect_course_media`。媒体推进不是任务点完成，另读明确平台任务标记或目录增量。
- `deadlines`：从课程读取截止信息，调用 `export_deadlines_ics`；导出日历不代表已开启主动提醒。
- `homework`：调用 `inspect_homework_browser` 读取同一标签页作业 iframe 的真实 URL/DOM。
  当前仅验证全部筛选下的空作业列表；非空作业返回 `needs_homework_adapter`，不套用章节或考试提交工具。
  接口证据和当前实现边界见 [references/integration-status.md](references/integration-status.md)。
- `exam`：使用下方浏览器与循环流程；考试暂存与章节测验提交接口不混用。

页面或请求包含多个任务时分别分流，不能仅看到“题目”就默认是章节测验。
考试默认使用浏览器协作模式，复用现有浏览器扩展控制的标签页；无需 CDP。
课程与考试的页面操作都由现有浏览器控制器执行，MCP 不直接连接扩展内部通道。
旧课程测验与视频工具的独立浏览器入口和未接入的签名提交试验代码已移除，不恢复或回退。
出现多终端提示时停止账号级写入，先处理原会话冲突；换课程不能消除该冲突。

## 浏览器扩展协作（仅已选择的控制器传输）

MCP 不直接连接扩展内部通道：Codex 用已有浏览器工具读取 HTML、执行页面操作，
MCP 负责解析、审阅约束与回读比较。只用浏览器工具允许的页面和操作，遵从其限制。
此流程不需要开启远程调试，不执行任意页面脚本、fetch 或导出 cookies。

1. 在已有考试标签页使用受支持的只读 DOM API 获取当前 URL、
   `document.documentElement.outerHTML`，调用 `attach_exam_browser(tab_id, exam_url, html_source)`。
   这会返回 `run_id`、完整题目、`observation_id` 和 `question_token`。
2. 先检查返回的 `verified_cache`，只有精确平台确认记录会返回。命中时可不传 answer/review；
   未命中时按下面规则审阅。调用 `prepare_exam_browser_step`，同时传入两个新 token。
   它只生成操作计划，不保存答案。多选逐项理由等规则与原 CDP 流程完全共用。
3. 浏览器控制器先核对仍是该题，再通过可见控件匹配 `option_states`，
   检查选择状态，再调用 `wait_exam_browser_save` 实际随机等待2–5秒。
   返回 `save_ready=true` 后重查题目与选择，仅点击计划中的“下一题”或“整卷预览”；签名仍由现有页面生成。
4. 导航后用正常页面导航回读原题，或读取整卷预览，获取新的 HTML，
   调用 `confirm_exam_browser_draft`。不使用刚勾选、尚未保存的 DOM 作为保存证据。
   工具只校验控制器提供的回读，不能独立证明控制器的采样过程；如实报告证据来源。
5. 确认后读取下一题的新 HTML，调用 `refresh_exam_browser` 再循环。
   结果不明或回读不一致时停止写入，不重放计划。刷新会使旧 observation_id 失效。
6. 最后调用 `audit_exam_browser_preview`。早先未经本轮审阅的题列为未核验，
   不声称整卷已复核或满分。`exam_browser_progress` 只计入回读一致的题。

实时工具未刷新时报告版本状态。新工具注册需要重载服务；磁盘代码更新不等于当前进程已更新。

## CDP 浏览器与循环（可选）

1. `attach_exam_session(cdp_endpoint, exam_url)` 绑定用户已打开的唯一考试标签页。
   endpoint 必须是用户或当前环境明确提供的本机 CDP 地址。Codex 浏览器扩展连接不等于 CDP 地址。
   不扫描端口、不复制浏览器账号资料、不另开同时作答的会话。缺少连接时报告该具体依赖。
2. `run_exam_question_loop(run_id)` 优先执行精确平台确认缓存，未命中再请求模型审阅。
   返回 `model_review_required` 时，完整读取 `current.questions`，使用当前会话模型分析。
3. 将确定答案及理由交给 `review_current_exam_answer`，传入刚读取的 `question_token`。
   再调用循环工具；每次最多运行约 40 秒，返回后报告实际保存数量并继续。
4. `needs_attention` 表示保存或导航证据不足。读取当前题确认实际状态，保留错误；不盲目重试写入。
5. 最后一题通过页面的整卷预览动作暂存，`audit_exam_preview` 比较所有题号、题目指纹和答案。
   `review_complete` 仅表示保存结果与审阅结果一致，不代表成绩满分。
6. 用户已取消剩余 50 分钟交卷。本流程停在整卷复核；最终交卷另待明确指示。

