window.__ModuleLoader__.load({id:'dsh-gpu-lab', factory(require) {
  const R = require('react'), h = R.createElement, id = 'dsh-gpu-lab'
  const tabs = ['overview','running','queue','submissions','chart','alerts','agents','research']
  const messages = {
    training:['训练','Training'],evaluation:['评测','Evaluation'],inference:['推理','Inference'],compute:['计算任务','Compute job'],process:['进程','Process'],
    title:['GPU 实验中心','GPU Lab'], overview:['算力总览','Overview'], running:['运行任务','Running'], queue:['实验队列','Queue'], chart:['任务时间轴','Timeline'], alerts:['异常中心','Alerts'],
    demo:['查看示例','Try demo'], live:['返回实时数据','Back to live'], mock:['模拟示例 · 所有主机、任务和指标均为虚构，不读写真实队列。','DEMO · All hosts, tasks and metrics are simulated. No live queue access.'],
    paused:['自动刷新已暂停','Auto-refresh paused'], resume:['恢复刷新','Resume'], pause:['暂停刷新','Pause'], refresh:['刷新','Refresh'], busy:['采集中…','Collecting…'], back:['返回会话','Back to chat'],
    stamp:['只读采样 · 浏览器时间','Read-only · Browser time'], error:['采集失败，已有数据可能过期','Collection failed. Previous data may be stale'], unknown:['未知','Unknown'], empty:['暂无数据','No data'],
    cards:['已采集 GPU','GPUs sampled'], used:['有计算进程的卡','GPUs with processes'], waiting:['已排队','Queued'], reserved:['预留','Reserved'], locked:['持锁','Locked'], processes:['进程数','Processes'],
    legend:['蓝色：利用率 · 紫色：显存 · 无计算进程不代表可预留。','Blue: utilization · Purple: VRAM · No compute processes does not guarantee availability.'],
    noJobs:['已采集的设备中未发现任务','No jobs found on sampled devices'], remaining:['剩余','Remaining'], min:['分钟','min'], evidence:['进程与依据','Processes & evidence'], log:['日志','Log'], saved:['已保存步数','Saved step'],
    policy:['通过 gpu_lab 管理登记。预留只协调参与的会话，不启停训练，不能代替物理锁。','Use gpu_lab to manage plans. Reservations coordinate participating sessions only; they never run or stop jobs and do not replace physical locks.'],
    scripts:['脚本等待','Waiting scripts'], pending:['待确认','Pending'], queued:['已排队','Queued'], done:['已完成','Completed'], cancelled:['已取消','Cancelled'], start:['开始','Start'], until:['预留至','Reserved until'], dep:['依赖','Depends on'], source:['来源会话','Session'],
    history:['近期记录 · 不能据此推断排队或占用','Recent notes · Not evidence of queue position or occupancy'], schedule:['运行任务按采样 ETA 显示剩余时段，计划使用登记时长。时间不全不绘制。','Running bars use the sampled ETA; plans use registered durations. Missing times are not plotted.'],
    thresholds:['采集与任务告警 · 温度 ≥ 85°C 或显存 ≥ 98%','Collection & job alerts · Temperature ≥ 85°C or VRAM ≥ 98%'], conflict:['预留期间检测到占用，请核对','Activity during reservation — verify ownership'], noCards:['未采集到 GPU，不能判断是否空闲','No GPU samples; availability unknown'], clear:['此快照未报告异常','No alerts reported in this snapshot']
  }
  const css = `
  .gpuLab {--edge:var(--dsw-alias-border-l3);--muted:var(--dsw-alias-label-secondary);--wash:var(--dsw-alias-interactive-bg-hover);--blue:var(--dsw-alias-link,#4780cc);--purple:var(--dsw-alias-chart-tools,#9b76da);height:100%;width:100%;overflow:auto;container-type:inline-size;background:var(--dsw-alias-bg-base);color:var(--dsw-alias-label-primary);font-size:13px;line-height:1.6;font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
  .gpuLab *{box-sizing:border-box}.gpuLab article{max-width:1300px;margin:auto;padding:26px clamp(14px,4cqw,48px) 60px}.gpuLab .line,.gpuLab nav,.gpuLab .tools{display:flex;align-items:center;flex-wrap:wrap;gap:8px}.gpuLab .line{justify-content:space-between}
  .gpuLab h1{font-size:23px;font-weight:640;letter-spacing:-.6px;margin:0}.gpuLab h2{font-size:15px;margin:20px 0 10px}.gpuLab small{font-size:12px;color:var(--muted)}.gpuLab summary{cursor:pointer;color:var(--blue);margin-top:8px}.gpuLab pre{overflow:auto;white-space:pre;margin:10px 0;padding:12px;background:var(--wash);border-radius:8px}
  .gpuLab button{cursor:pointer;border:1px solid var(--edge);padding:5px 10px;color:inherit;font:inherit;background:none;border-radius:9px}.gpuLab button:disabled{opacity:.55}.gpuLab button:hover,.gpuLab .tile{background:var(--wash)}.gpuLab nav{border-bottom:1px solid var(--edge);margin:18px 0;gap:16px}.gpuLab nav button{border:none;color:var(--muted);border-bottom:2px solid transparent;border-radius:0;padding:8px 2px}.gpuLab button[aria-pressed=true]{color:var(--blue);border-color:currentColor;font-weight:620}
  .gpuLab section{margin:12px 0;padding:16px;border:1px solid var(--edge);border-radius:16px}.gpuLab .grid,.gpuLab .stats{display:grid;gap:9px;grid-template-columns:repeat(auto-fit,minmax(min(134px,100%),1fr));margin-top:12px}.gpuLab .stats{grid-template-columns:repeat(4,minmax(0,1fr))}.gpuLab .tile{padding:11px;border-radius:11px;min-width:0}.gpuLab strong{display:block;font-size:22px;letter-spacing:-.6px}.gpuLab .tag{background:color-mix(in srgb,var(--blue) 10%,transparent);color:var(--blue);padding:2px 8px;border-radius:7px;font-size:12px}
  .gpuLab .track{height:6px;border-radius:6px;overflow:hidden;background:var(--wash);margin:7px 0;display:flex}.gpuLab .track i{background:var(--blue);border-radius:6px}.gpuLab .violet i{background:var(--purple)}.gpuLab .row{padding:10px 0;border-bottom:1px solid var(--edge)}.gpuLab .row:last-child{border:0}.gpuLab .notice{border-inline-start:3px solid var(--purple);padding:9px 13px;background:var(--wash);margin:10px 0}.gpuLab .demo{border-color:#cb8621;font-weight:650}.gpuLab .axis{height:16px;background:repeating-linear-gradient(to right,var(--edge) 0 1px,transparent 1px 25%),var(--wash)}.gpuLab progress{width:100%;accent-color:var(--blue)}@container(max-width:600px){.gpuLab .stats{grid-template-columns:repeat(2,1fr)}.gpuLab nav{gap:8px}.gpuLab section{padding:10px}}`
  function demoSnapshot(l) {
    const at = Math.floor(Date.now()/1000)
    const card = (i,util,used,temp) => ({i,util,used,total:24576,temp,pids:util?[900+i]:[]})
    const job = {name:'train.py',summary:'Vision • demo',plan_id:'demo-0',parent:890,gpus:[0,1],pids:[900,901],step:3600,saved:3500,total:6000,loss:0.318,started_at:at-5400,eta:at+3600,speed:1.5,log:'/demo/vision.log'}
    const research={projects:[{name:l('exampleVision'),updated:at,lines:[{
      name:l('exampleAugment'),status:'active',stage:l('exampleTraining'),question:l('exampleQuestion'),summary:l('exampleFinding'),
      next:[l('exampleNext')],source:'demo/protocol.md',runs:[
        {id:'demo-0',name:l('examplePilot'),result:l('exampleResult'),date:'2026-01-12',source:'demo/pilot.md'},
        {id:'demo-0',name:l('exampleTraining')},{id:'demo-1',name:l('exampleValidation')}]}
    ]},{name:l('exampleAudio'),lines:[{name:l('exampleNoise'),status:'planned',next:[l('exampleSplit')],runs:[]}]}]}
    return {at,research,hosts:[{vm:'local',host:'demo-01',cards:[card(0,92,19500,68),card(1,95,19900,71)],jobs:[job]},
      {vm:'node2',host:'demo-02',cards:[card(0,0,0,31),card(1,0,0,33),card(2,0,0,32)],jobs:[]}],tasks:[
      {id:'demo-0',name:'Training • demo',vm:'local',gpus:[0,1],status:'running',session:'demo',sessionTitle:l('exampleVision'),created:at-5500,start:at-5400,minutes:150},
      {id:'demo-1',name:'Validation • demo',vm:'local',gpus:[0,1],status:'queued',session:'demo-eval',created:at-900,start:at+3600,minutes:45},
      {id:'demo-2',name:'Ablation • demo',vm:'node2',gpus:[0],status:'pending',session:'demo-other',created:at-120,depends:['demo-1'],start:at+6300,minutes:90}]}
  }
  const div=(className,...children)=>h('div',{className},...children), line=(...x)=>div('line',...x)
  const el=type=>(...x)=>h(type,null,...x), small=el('small'), bold=el('b'), title=el('h2'), section=el('section')
  const tag=x=>h('span',{className:'tag'},x), details=(label,...x)=>h('details',null,h('summary',null,label),...x)
  const button=(label,onClick,attrs)=>h('button',{type:'button',onClick,...attrs},label)
  const bar=(n,style='',left=0)=>div('track '+style,h('i',{style:{width:Math.max(0,Math.min(100,n))+'%',marginLeft:left+'%'}}))
  function Icon({size=20,active}) {
    return h('svg',{width:size,height:size,viewBox:'0 0 24 24',fill:'none',stroke:'currentColor',strokeWidth:active?2:1.6,strokeLinecap:'round','aria-hidden':true},
      h('rect',{x:5,y:5,width:14,height:14,rx:3}),h('path',{d:'M9 2v3m6-3v3M9 19v3m6-3v3M2 9h3m-3 6h3m14-6h3m-3 6h3M9 15v-2m3 2V9m3 6v-4'}))
  }
  return {inject:['slots','layout','locale','sidebarRight','sidebarRightTabs','sessions','uiWorkspace','uiConversation'],apply(ctx) {
    const dictionary = i=>Object.fromEntries(Object.entries(messages).map(([key,pair])=>[key,pair[i]]))
    ctx.locale.register('dshGpuLab',{zh:dictionary(0),en:dictionary(1)})
    const t=ctx.locale.bind('dshGpuLab')
    // Display preferences are local to the browser, never part of the shared GPU queue.
    const labels = {
      research:['科研主线','Research'],project:['项目','Project'],notesUpdated:['记录更新','Notes updated'],
      originRegister:['登记指令','Registration'],originUpdate:['排期变更指令','Scheduling change'],originReserve:['预留指令','Reservation'],
      originOpen:['跳转并高亮原指令','Show and highlight the original instruction'],originBusy:['定位中…','Locating…'],
      originMissing:['未能核实原指令，请刷新或检查会话是否可用。','Could not verify the instruction. Refresh or check the conversation.'],
      originTimeout:['未能显示原指令，请切换到聊天视图后重试。','Could not reveal the instruction. Switch to Chat and try again.'],
      researchEmpty:['暂无科研主线。点击智能同步，从已有实验记录开始。','No lines yet. Sync existing experiment records to get started.'],
      syncNow:['智能同步','Smart sync'],syncBusy:['同步中…','Syncing…'],syncOk:['已同步','Synced'],syncAssigned:['已归入主线','Assigned to line'],
      syncProgress:['进度','Progress'],syncProposal:['方案','Plan'],syncUpcoming:['下一步','Next step'],
      expandLines:['全部展开','Expand all'],collapseLines:['全部收起','Collapse all'],
      layoutSync:['同步详情','Sync details'],layoutPlans:['有排期','Scheduled'],layoutAll:['全部主线','All lines'],
      syncHint:['同步已登记的实验和无编号历史记录。不确定归属的记录由你确认，不会启动训练。','Sync registered experiments and historical records without plan IDs. Review ambiguous records below. No training is started.'],
      historyLabel:['历史研究','Historical research'],historyCount:['历史记录','Historical records'],historyEvidence:['历史证据','Historical evidence'],
      historyNote:['历史记录不计入 GPU 计划，也不表示任务仍在运行。','Historical records do not count as GPU plans or indicate running jobs.'],
      historyLatest:['最近记录','Latest record'],historyCorrection:['更正','Correction'],historyUndated:['日期未知','Undated'],
      historyFiles:['历史扫描 · 与计划扫描可重叠','History scan · files may overlap with plan scans'],historyUnlinked:['无计划编号','No plan ID'],
      syncDemo:['示例模式不写入真实记录。','Sync is disabled in demo mode.'],syncFail:['同步失败，请检查记录和服务后重试。','Sync failed. Check the journal and service, then retry.'],
      syncChanged:['记录已变化，请重新同步后确认。','Records changed. Sync again before assigning.'],syncInvalid:['请检查项目和主线名称，重新同步后重试。','Check the project and line names and sync again.'],
      syncMissing:['未找到记录，请检查实验记录配置。','Records not found. Check the journal settings.'],syncScanned:['扫描','Scanned'],syncReused:['复用','Reused'],syncSkipped:['跳过','Skipped'],syncLinked:['关联','Linked'],
      syncPending:['待确认 · 所有项目','Review · all projects'],syncEvidence:['日志证据','Log evidence'],syncNext:['日志中的后续计划 · 待核实','Next steps from logs · unverified'],
      syncReview:['选择归属','Assign'],syncProject:['归入项目','Destination project'],syncLine:['归入主线','Destination line'],syncNewProject:['新建项目','New project'],syncNewLine:['新建主线','New line'],
      syncConfirm:['确认归入','Confirm assignment'],syncClose:['取消归入','Cancel assignment'],syncChoose:['请选择','Choose…'],
      researchError:['科研记录读取失败，请检查配置和文件格式。','Could not read the research records. Check the configuration and file format.'],
      researchScope:['每项计划只登记一次，多阶段合并记录。阶段记录不代表最终结果。','Link each plan once and combine stage notes. Notes do not imply a final result.'],
      lineCount:['主线','Lines'],planCount:['关联计划','Linked plans'],liveCount:['实测运行计划','Observed running plans'],recordedCount:['有阶段记录','With findings or notes'],
      noLines:['此项目尚无主线记录。','No lines recorded for this project.'],noRuns:['尚未记录实验阶段。','No experiment stages recorded.'],
      liveSample:['运行采样','Live sample'],oldSample:['上次采样 · 可能已过期','Previous sample · may be stale'],noLive:['本次采样未匹配到运行任务，不代表实验已结束。','No matching job in this sample. This does not mean the experiment has ended.'],
      researchSaved:['已保存步数','Saved step'],researchChat:['来源对话','Conversation'],notRegistered:['无匹配登记','No matching registration'],
      lineActive:['研究中','Active'],linePaused:['暂停','Paused'],linePlanned:['计划中','Planned'],lineDone:['已完成','Completed'],
      stage:['阶段','Stage'],finding:['当前判断','Current assessment'],noFinding:['暂无判断','No assessment recorded'],
      nextSteps:['下一步方案','Next steps'],noNext:['尚未记录下一步方案','No next steps recorded'],
      latestRecord:['最近带编号的日志','Last tagged log entry'],researchLog:['运行日志','Run log'],currentStep:['当前步数','Current step'],
      records:['实验阶段与结果','Stages & results'],recordSource:['来源','Source'],result:['结果','Result'],noResult:['尚无结果记录','No result recorded'],
      exampleVision:['图像识别','Image recognition'],exampleAudio:['语音识别','Speech recognition'],exampleAugment:['数据增强','Data augmentation'],
      exampleNoise:['噪声鲁棒性','Noise robustness'],exampleSplit:['冻结测试集并检查样本重叠。','Freeze the test split and check for overlap.'],
      exampleQuestion:['随机裁剪能否提升小目标的召回率？','Does random cropping improve recall on small objects?'],
      exampleFinding:['小规模试跑可正常收敛，尚不能判断对召回率的影响。','The pilot converged, but the effect on recall remains unknown.'],
      exampleNext:['在同一验证集上比较两组的小目标召回率。','Compare small-object recall on the same validation set.'],
      examplePilot:['小规模试跑','Pilot'],exampleTraining:['正式训练','Full training'],exampleValidation:['配对评测','Paired evaluation'],exampleResult:['200 步内损失下降。','Loss decreased over 200 steps.'],
      modelUsed:['最近调用','Last used'],modelSelected:['已选模型','Selected model'],modelUnknown:['模型未知','Model unknown'],
      untitledChat:['未命名对话','Untitled conversation'],unnamedAgent:['未命名子智能体','Unnamed subagent'],
      agents:['子智能体','Subagents'],agentSession:['对话','Conversation'],agentRoot:['主智能体','Lead agent'],agentParent:['上级','Parent'],
      agentSample:['会话采样','Session snapshot'],agentIdle:['空闲','Inactive'],agentUnknown:['未知','Unknown'],agentOther:['其他状态','Other states'],
      agentCorrupt:['数据损坏','Corrupt'],agentUnsupported:['不支持','Unsupported'],agentUnavailable:['不可用','Unavailable'],
      agentInfo:['空闲只表示当前没有执行中的回合，不代表任务已完成。仅显示由该会话 ID 登记的实验。','Inactive means no turn is running, not that the task is complete. Only experiments registered by the exact session ID appear here.'],
      agentNone:['暂无可查看的根会话。','No root sessions available.'],agentNoChildren:['此会话暂无子智能体。','No subagents for this session.'],
      agentError:['无法读取会话树，请刷新重试。','Could not load the session tree. Refresh to retry.'],agentLoading:['正在读取会话树…','Loading session tree…'],
      agentPlansMissing:['实验快照不可用，暂不显示关联实验。','Experiment snapshot unavailable. Linked experiments are hidden.'],
      agentRetry:['重试','Retry'],agentPartial:['会话或节点较多，仅返回部分结果。计数只包含本次采样的子智能体。','Some sessions or nodes are omitted. Counts cover sampled subagents only.'],agentReset:['重新选择根会话','Reset root session'],
      agentRunningOnly:['仅看运行中','Running only'],agentAncestors:['保留上级路径，统计为筛选前的采样总数。','Parent paths are retained. Counts reflect the sample before filtering.'],agentNoRunning:['本次采样未发现运行中的子智能体。','No running subagents in this sample.'],
      agentDemoRun:['训练与评测示例','Training and evaluation demo'],agentDemoOther:['消融实验示例','Ablation demo'],agentDemoReview:['核对验证集划分','Review the validation split'],
      sshImport:['从 SSH 配置导入','Import from SSH config'],sshList:['刷新别名','Refresh aliases'],sshTest:['测试所选连接','Test selected connections'],
      sshDuplicate:['主机名重复，请核对别名是否指向同一台机器，避免重复统计。','Repeated hostname. Check whether aliases refer to the same machine before saving.'],sshReview:['查看新增节点','Review new nodes'],
      sshGuide:['仅列出 DSH 主机上的 SSH 别名。勾选信任的节点后点击测试，每次最多 8 台。仅将测试成功的所选节点加入草稿，不会自动保存。','Listing aliases on the DSH host does not connect. Select up to 8 trusted nodes and test them. Only selected, successful nodes can be added to the draft. Nothing is saved automatically.'],
      sshReadError:['无法读取 SSH 别名，请检查配置或重载插件。','Cannot list SSH aliases. Check the configuration or reload the plugin.'],sshEmpty:['未发现可导入的 SSH 别名。','No SSH aliases found.'],
      sshAdded:['已加入草稿，请核对名称并保存','Added to draft. Review the names and save'],sshExisting:['已配置或在草稿中','Configured or in draft'],sshPending:['未测试','Not tested'],
      sshTesting:['正在测试…','Testing…'],sshProblem:['测试失败，请检查 SSH 登录、主机密钥及 GPU 环境。','Test failed. Check SSH access, host keys and the GPU environment.'],
      sshAdd:['将通过测试的所选节点加入草稿','Add selected successful nodes to draft'],sshSpace:['剩余节点名额','Available slots'],sshLimit:['请减少勾选数量或先移除节点。','Select fewer aliases or remove nodes first.'],
      sshChanged:['别名不可用，请刷新列表后重新勾选。','Refresh aliases and select valid entries again.'],sshConfigLimit:['SSH 配置超过读取限制。','SSH configuration exceeds the read limit.'],sshBusy:['另一批连接正在测试，请稍后再试。','Another batch is being tested. Try again later.'],
      sshMissing:['SSH 客户端不可用','SSH client unavailable'],sshTimeout:['连接超时','Timed out'],sshLogin:['SSH 连接失败，请检查登录权限和主机密钥','SSH failed. Check access and host keys.'],sshGPU:['无法读取 GPU 信息','GPU information unavailable'],sshNone:['未检测到 GPU','No GPUs detected'],sshBadResponse:['节点返回数据无效','Invalid node response'],
      running:['运行中','Running'],
      nodePending:['待采集','Awaiting sample'],nodeOffline:['未采集到 GPU','No GPU sample'],nodeRow:['节点','Node'],
      nodes:['服务器节点','Server nodes'],nodeId:['节点 ID','Node ID'],nodeName:['显示名称','Display name'],nodeSSH:['SSH 别名','SSH alias'],
      nodeRoots:['允许读取的日志目录 · 每行一个绝对路径，留空不读日志','Allowed log directories · one absolute path per line, blank disables logs'],
      nodeInfo:['所有会话共用。节点 ID 保存后固定；改名请编辑显示名称。仅填写已验证的 SSH 别名，不要输入密码或私钥。','Shared by all sessions. IDs are fixed after saving. Edit the display name to rename a node. Use trusted SSH aliases only, never passwords or keys.'],
      localNode:['本机','Local'],remoteNode:['远程','Remote'],addRemote:['＋ 添加 SSH 节点','+ Add SSH node'],addLocal:['＋ 添加本机','+ Add local node'],
      removeNode:['移除','Remove'],nodeSave:['保存并刷新','Save and refresh'],nodeReload:['重新加载','Reload'],discardNodes:['放弃未保存的节点更改？','Discard unsaved node edits?'],
      savedNodes:['配置已保存，连接状态以最新采集为准。','Saved. Check the next sample for connection status.'],dirtyNodes:['有未保存的更改','Unsaved changes'],
      nodeBusy:['处理中…','Working…'],nodeFailure:['节点配置接口不可用，请检查插件是否已重载','Node configuration unavailable. Check that the plugin has reloaded.'],
      invalidNode:['检查节点 ID 和 SSH 别名：必须唯一，使用英文字母或数字开头，仅允许字母、数字、点、下划线和短横线。','Check IDs and SSH aliases: each must be unique, start with a letter or digit and contain only letters, numbers, dots, underscores or hyphens.'],
      invalidRoot:['请填写绝对目录，不允许根目录或上级路径。','Use absolute directory paths without root or parent traversal.'],
      removed:['保存后将移除','Removed on save'],newNode:['新节点','New node'],
      started:['本次启动','Run started'], finish:['预计结束','Est. finish'], elapsed:['已运行','Elapsed'], left:['预计剩余','Remaining'], duration:['预计总耗时','Est. total'],
      hours:['小时','h'], mins:['分','m'], secs:['秒','s'], timingUnknown:['未知','Unknown'],
      interval:['自动刷新间隔（秒）','Refresh interval (seconds)'], range:['5–3600 秒，按回车或移开焦点保存','5–3600 seconds. Press Enter or leave the field to save.'], invalid:['请输入 5–3600 之间的整数，未保存','Not saved. Enter a whole number from 5 to 3600.'],
      settings:['显示设置','Display settings'], position:['显示位置','Open in'], main:['主页面','Main page'], right:['右侧栏','Right sidebar'],
      modules:['显示内容 · 至少保留一项','Visible sections · keep at least one'], overview:['GPU 工作区状态','GPU workspace'],
      submissions:['实验提交记录','Experiment submissions'], only:['仅显示','Only'], reset:['恢复默认','Reset'], all:['全选','Select all'],
      saved:['更改自动保存在本浏览器','Saved automatically in this browser'], temporary:['浏览器存储不可用，仅本次有效','Storage unavailable; session only'],
      unavailable:['右侧栏需要打开一个会话，当前暂用主页面。','Open a conversation to use the sidebar. Showing the main page instead.'],
      registered:['按实验登记时间倒序，不代表已启动','Newest registrations first, not necessarily launched'],
      queued:['已排队','Queued'],pending:['待确认','Pending'],done:['已完成','Completed'],cancelled:['已取消','Cancelled'],empty:['暂无提交记录','No submissions yet']
    }
    ctx.locale.register('gpuLabDisplay',{zh:Object.fromEntries(Object.entries(labels).map(([k,p])=>[k,p[0]])),en:Object.fromEntries(Object.entries(labels).map(([k,p])=>[k,p[1]]))})
    const l=ctx.locale.bind('gpuLabDisplay'), caption=k=>['overview','submissions','agents','research'].includes(k)?l(k):t(k)
    const storageKey=id+'.display.v1', kind='dsh-gpu-lab', defaults={sectionsVersion:3,position:'main',visible:tabs,active:'overview',auto:true,seconds:15}
    const validSeconds=n=>Number.isInteger(n)&&n>=5&&n<=3600
    let prefs=defaults, available=true, fallback=false, demoMemory=null
    function normalize(value) {
      const list=tabs.filter(k=>Array.isArray(value?.visible)&&value.visible.includes(k))
      const wasAll=(value?.sectionsVersion??1)<3&&tabs.every(k=>k==='research'||(!value?.sectionsVersion&&k==='agents')||list.includes(k))
      const visible=list.length&&!wasAll?list:tabs
      return {sectionsVersion:3,visible,position:value?.position==='right'?'right':'main',active:visible.includes(value?.active)?value.active:visible[0],auto:value?.auto!==false,seconds:validSeconds(value?.seconds)?value.seconds:defaults.seconds}
    }
    try { prefs=normalize(JSON.parse(window.localStorage.getItem(storageKey))) } catch { available=false }
    const listeners=new Set()
    function save(change) {
      prefs=normalize({...prefs,...change})
      try {window.localStorage.setItem(storageKey,JSON.stringify(prefs));available=true} catch {available=false}
      for(const notify of listeners) notify(prefs)
    }
    const right=ctx.sidebarRight
    function moveRight() {
      ctx.layout.selectPanel(null)
      try {
        if(!right.mounted.getSnapshot()) throw Error('no session')
        right.openTab(kind)
      } catch {
        fallback=true
        save({})
        ctx.layout.selectPanel(id)
      }
    }
    function useDisplay(tab) {
      const [state,notify]=R.useState(prefs)
      R.useEffect(()=>{listeners.add(notify);notify(prefs);return ()=>listeners.delete(notify)},[])
      R.useEffect(()=>{if(!tab && !fallback && prefs.position==='right') moveRight()},[])
      const {visible,active,auto,seconds}=state
      const [draft,edit]=R.useState(null)
      const invalid=draft!==null&&!validSeconds(Number(draft))
      function commitInterval() {
        if(draft===null||invalid) return
        save({seconds:Number(draft)});edit(null)
      }
      function choose(position) {
        fallback=false
        save({position})
        if(position==='right'&&!tab) moveRight()
        if(position==='main'&&tab) {tab.actions.close();ctx.layout.selectPanel(id)}
      }
      const control=(text,fn,props)=>h('button',{type:'button',onClick:fn,...props},text)
      const settings=h('details',{className:'gpu-prefs'},h('summary',null,l('settings')+' · '+visible.length+'/'+tabs.length+' · '+seconds+' s'),
        h('section',null,line(bold(l('position')),...['main','right'].map(k=>control(l(k),()=>choose(k),{'aria-pressed':k===(tab?'right':'main')}))),
          line(h('label',null,l('interval'),h('input',{type:'number',min:5,max:3600,step:1,style:{width:'7em',color:'inherit',background:'transparent',border:'1px solid var(--dsw-alias-border-l3)',borderRadius:6,padding:5},value:draft??seconds,'aria-invalid':invalid,onChange:e=>edit(e.target.value),onBlur:commitInterval,onKeyDown:e=>{if(e.key==='Enter'){e.preventDefault();e.currentTarget.blur()}else if(e.key==='Escape')edit(null)}}))),
          invalid?h('small',{role:'alert'},l('invalid')):small(l('range')),
          title(l('modules')),...tabs.map(k=>line(h('label',null,h('input',{type:'checkbox',checked:visible.includes(k),disabled:visible.length===1&&visible[0]===k,
            onChange:e=>save({visible:e.target.checked?[...visible,k]:visible.filter(x=>x!==k)})}), ' ',caption(k)),
            control(l('only'),()=>save({visible:[k]}),{'aria-label':l('only')+' '+caption(k)}))),
          line(control(l('all'),()=>save({visible:tabs})),control(l('reset'),()=>{edit(null);save(defaults);choose('main')})),!invalid&&small(l(available?'saved':'temporary'))))
      return {visible,page:active,go:k=>save({active:k}),auto,seconds,toggle:v=>save({auto:v}),settings}
    }
    function timing(job,at,time) {
      const start=job.started_at>0&&job.started_at<=at?job.started_at:null
      const end=job.eta>at?job.eta:null
      const unknown=l('timingUnknown')
      function duration(seconds) {
        if(seconds<60) return seconds+l('secs')
        const minutes=Math.floor(seconds/60), hours=Math.floor(minutes/60)
        return (hours?hours+l('hours')+' ':'')+minutes%60+l('mins')
      }
      return div('run-times',
        line(small(l('started')+' '+(start?time(start):unknown)),small(l('finish')+' '+(end?time(end):unknown))),
        line(h('span',null,l('elapsed')+' '+(start?duration(at-start):unknown)),h('span',null,l('left')+' '+(end?duration(end-at):unknown)),bold(l('duration')+' '+(start&&end?duration(end-start):unknown))))
    }
    const nodeUrl='/api/dsh-gpu-lab/nodes', maxNodes=32, maxId=64, maxName=80
    const pinnedNode=()=>false
    function SSHImport({base,rows,change,working,review}) {
      const [aliases,list]=R.useState(null),[selected,select]=R.useState([]),[results,report]=R.useState(new Map())
      const [busy,setBusy]=R.useState(''),[error,fail]=R.useState('')
      const added=rows.filter(row=>row.importedHost).length
      const occupied=new Set([...base.hosts,...rows].map(x=>x.ssh?.trim().toLowerCase()).filter(Boolean))
      const exists=a=>occupied.has(a.toLowerCase())
      const chosen=selected.filter(a=>!exists(a)),passed=chosen.filter(a=>results.get(a)?.ok===true)
      const hostnames=[...rows.map(r=>r.importedHost).filter(Boolean),...passed.map(a=>results.get(a).host)].map(s=>s.toLowerCase())
      const capacity=maxNodes-rows.length,disabled=working||!!busy
      const errors=new Map(Object.entries({invalid_request:'sshChanged',invalid_aliases:'sshChanged',alias_not_found:'sshChanged',config_limit:'sshConfigLimit',config_unavailable:'sshReadError',busy:'sshBusy',ssh_unavailable:'sshMissing',timeout:'sshTimeout',ssh_failed:'sshLogin',gpu_unavailable:'sshGPU',invalid_response:'sshBadResponse',no_gpu:'sshNone'}))
      async function load(test=false) {
        if(disabled||(test&&(!chosen.length||chosen.length>8)))return
        setBusy(test?'test':'list');fail('')
        const next=test?new Map(results):new Map()
        for(const a of chosen)next.delete(a)
        report(next)
        if(!test){list(null);select([])}
        try {
          const init={cache:'no-store'}
          if(test)Object.assign(init,{method:'POST',headers:{'content-type':'application/json','x-gpu-lab':'nodes'},body:JSON.stringify({aliases:chosen})})
          const res=await fetch(nodeUrl+'/ssh',init)
          const data=await res.json()
          if(!res.ok||data?.error){fail(l(errors.get(data?.error)||(test?'sshProblem':'sshReadError')));return}
          if(test) {
            if(!Array.isArray(data.results))throw Error()
            const updated=new Map(next)
            for(const a of chosen) {
              const r=data.results.find(x=>x?.alias===a)
              const ok=r?.ok===true&&typeof r.host==='string'&&Array.isArray(r.gpus)&&r.gpus.length>0&&r.gpus.every(g=>typeof g?.name==='string'&&Number.isSafeInteger(g.count)&&g.count>0)
              updated.set(a,ok?{ok,host:r.host,gpus:r.gpus}:{ok:false,message:errors.get(r?.error)||'sshProblem'})
            }
            report(updated)
          } else {
            if(!Array.isArray(data.aliases))throw Error()
            const seen=new Set()
            list(data.aliases.filter(a=>{
              if(typeof a!=='string'||!/^[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}$/.test(a)||seen.has(a.toLowerCase()))return false
              seen.add(a.toLowerCase());return true
            }))
          }
        }catch{fail(l(test?'sshProblem':'sshReadError'))}finally{setBusy('')}
      }
      function append() {
        if(disabled||!passed.length||passed.length>capacity)return
        const ids=new Set([...base.hosts,...rows].map(x=>x.id.trim().toLowerCase()))
        const drafts=passed.map(ssh=>{
          let id=ssh.slice(0,maxId)
          for(let i=2;ids.has(id.toLowerCase());i++) {
            const suffix='-'+i
            id=ssh.slice(0,maxId-suffix.length)+suffix
          }
          ids.add(id.toLowerCase())
          return {id,name:ssh.slice(0,maxName),ssh,paths:'',importedHost:results.get(ssh).host}
        })
        change([...rows,...drafts]);select(chosen.filter(a=>!passed.includes(a)));fail('')
      }
      return h('details',{className:'gpu-ssh',onToggle:e=>{if(e.currentTarget.open&&aliases===null)load()}},
        h('summary',null,l('sshImport')),small(l('sshGuide')),
        h('style',null,`.gpu-nodes .gpu-ssh{margin-block:12px}.gpu-nodes .gpu-ssh label{display:flex;align-items:center;gap:8px;cursor:pointer}.gpu-nodes .gpu-ssh input[type=checkbox]{width:auto;flex:none;accent-color:var(--dsw-alias-link)}.gpu-ssh .aliases{max-height:320px;overflow:auto;overflow-wrap:anywhere}`),
        line(small(l('sshSpace')+' · '+capacity),h('button',{type:'button',disabled,onClick:()=>load()},l('sshList'))),
        busy==='list'&&small(l('nodeBusy')),aliases?.length===0&&small(l('sshEmpty')),
        div('aliases',...(aliases||[]).map(a=>{
          const taken=exists(a),checked=chosen.includes(a),result=results.get(a)
          return h('div',{key:a,className:'row'},line(h('label',null,h('input',{type:'checkbox',checked,disabled:disabled||taken||(!checked&&chosen.length>=8),onChange:e=>{select(e.target.checked?[...chosen,a]:chosen.filter(x=>x!==a));fail('')}}),bold(a)),
            taken?tag(l('sshExisting')):busy==='test'&&checked?small(l('sshTesting')):!result?small(l('sshPending')):result.ok?tag(result.gpus.reduce((sum,g)=>sum+g.count,0)+' GPU'):small(l(result.message))),
            result?.ok&&small([result.host,...result.gpus.map(g=>g.name+' × '+g.count)].join(' · ')))
        })),
        !!aliases?.length&&div('actions',h('button',{type:'button',disabled:disabled||!chosen.length,onClick:()=>load(true)},l('sshTest')+' · '+chosen.length+'/8'),
          h('button',{type:'button',disabled:disabled||!passed.length||passed.length>capacity,onClick:append},l('sshAdd')+' · '+passed.length)),
        passed.length>capacity&&small(l('sshLimit')),error&&h('div',{className:'notice',role:'alert'},error),
        new Set(hostnames).size<hostnames.length&&div('notice',l('sshDuplicate')),
        added>0&&h('div',{className:'notice',role:'status'},line(l('sshAdded')+' · '+added,h('button',{type:'button',onClick:review},l('sshReview')))))
    }
    let nodeDraft=null
    function NodeSettings({onSaved,hosts}) {
      const firstImported=R.useRef(null)
      const [base,setBase]=R.useState(nodeDraft?.base||null),[rows,setRows]=R.useState(nodeDraft?.rows||[]),[working,wait]=R.useState(false)
      const [notice,tell]=R.useState(''),[failure,fail]=R.useState(''),[dirty,mark]=R.useState(!!nodeDraft)
      const removed=base?.hosts.filter(x=>!rows.some(row=>row.original===x.id))||[]
      const change=next=>{nodeDraft={base,rows:next};setRows(next);mark(true);tell('');fail('')}
      const add=remote=>change([...rows,{id:'',name:'',paths:'',...(remote?{ssh:''}:{})}])
      const control=(key,fn,disabled=false)=>h('button',{type:'button',disabled:working||disabled,className:key==='nodeSave'?'primary':'',onClick:fn},l(key))
      async function request(save=false) {
        if(working||(!save&&dirty&&!window.confirm(l('discardNodes'))))return
        wait(true);fail('');tell('')
        try {
          const init={cache:'no-store'}
          if(save) {
            const seen=new Set(),targets=new Set(),valid=s=>/^[a-zA-Z0-9][a-zA-Z0-9._-]*$/.test(s)
            const hosts=rows.map((row,i)=>{
              const prefix=l('nodeRow')+' '+(i+1)+' · '
              const id=row.id.trim(),name=row.name.trim(),ssh=row.ssh?.trim()
              if((!pinnedNode(id)&&!valid(id))||seen.has(id)||targets.has(ssh?.toLowerCase())||(ssh!==undefined&&!valid(ssh))) throw Error(prefix+l('invalidNode'))
              seen.add(id);targets.add(ssh?.toLowerCase())
              const roots=row.paths.split('\n').map(s=>s.trim()).filter(Boolean)
              if(roots.some(p=>!p.startsWith('/')||p.startsWith('//')||p.split('/').includes('..')||!p.split('/').some(s=>s&&s!=='.'))) throw Error(prefix+l('invalidRoot'))
              return {id,name,...(ssh?{ssh}:{}),roots}
            })
            Object.assign(init,{method:'POST',headers:{'content-type':'application/json','x-gpu-lab':'nodes'},body:JSON.stringify({hosts,revision:base.revision})})
          }
          const res=await fetch(nodeUrl,init),config=await res.json().catch(()=>null)
          if(!res.ok||!Array.isArray(config?.hosts)||typeof config.revision!=='string')throw Error(config?.error||l('nodeFailure'))
          if(!nodeDraft||nodeDraft.rows===rows)nodeDraft=null
          setBase(config);setRows(config.hosts.map(x=>({...x,original:x.id,paths:x.roots.join('\n')})));mark(false)
          if(save){tell(l('savedNodes'));onSaved()}
        }catch(e){fail(e.message)}finally{wait(false)}
      }
      return h('details',{className:'gpu-nodes',onToggle:e=>{if(e.target.open&&!base&&!working)request()}},
        h('summary',null,l('nodes')+' · '+(base?rows.length:hosts.length)+(dirty?' *':'')),
        h('style',null,`.gpu-nodes{margin-block:12px}.gpu-nodes summary{font-weight:600}.gpu-nodes .fields{display:grid;gap:10px;grid-template-columns:repeat(auto-fit,minmax(min(165px,100%),1fr));margin-top:8px}.gpu-nodes label{display:grid;gap:4px;min-width:0}.gpu-nodes :is(input,textarea){font:inherit;color:inherit;border:1px solid var(--dsw-alias-border-l3);background:var(--wash);border-radius:7px;padding:6px 9px;width:100%;min-width:0}.gpu-nodes textarea{resize:vertical}.gpu-nodes .paths{grid-column:1/-1}.gpu-nodes input:read-only{color:var(--muted)}.gpu-nodes .actions{display:flex;flex-wrap:wrap;gap:8px;margin-block:12px}.gpu-nodes button.primary:not(:disabled){color:var(--dsw-alias-link)}`),
        small(l('nodeInfo')),
        base&&h(SSHImport,{key:base.revision,base,rows,change,working,review:()=>firstImported.current?.scrollIntoView({block:'nearest'})}),
        ...rows.map((row,i)=>{
          const field=(k,key,options={})=>h('label',{className:k},l(key),h(k==='paths'?'textarea':'input',{value:row[k]??'',disabled:working,autoComplete:'off',spellCheck:false,...options,onChange:e=>change(rows.map((r,n)=>n===i?{...r,[k]:e.target.value}:r))}))
          const live=hosts.find(m=>m.vm===row.original),old=base.hosts.find(n=>n.id===row.original)
          const status=!live||row.ssh!==old?.ssh?l('nodePending'):live.cards.length?live.cards.length+' GPU':l('nodeOffline')
          return h('section',{key:row.original||'draft:'+i,ref:i===rows.findIndex(r=>r.importedHost)?firstImported:null},line(bold((i+1)+'. '+(row.name||row.id||l('newNode'))+' · '+l(row.ssh===undefined?'localNode':'remoteNode')),
            tag(status),!pinnedNode(row.original)&&control('removeNode',()=>change(rows.filter((_,n)=>n!==i)),rows.length===1)),
            div('fields',field('id','nodeId',{readOnly:!!row.original,maxLength:maxId,placeholder:'gpu-01'}),field('name','nodeName',{maxLength:maxName,placeholder:row.id}),
              row.ssh!==undefined&&field('ssh','nodeSSH',{maxLength:64,placeholder:'gpu-box'}),field('paths','nodeRoots',{rows:2})))
        }),
        removed.length>0&&div('notice',l('removed')+' · '+removed.map(x=>x.id).join(', ')),
        base&&div('actions',control('addRemote',()=>add(true),rows.length>=maxNodes),!rows.some(x=>x.ssh===undefined)&&control('addLocal',()=>add(false),rows.length>=maxNodes)),
        failure&&h('div',{className:'notice',role:'alert'},failure),
        line(h('small',{role:'status'},working?l('nodeBusy'):dirty?l('dirtyNodes'):notice),div('actions',control('nodeReload',()=>request()),base&&control('nodeSave',()=>request(true),!dirty))))
    }
    // Keep navigation alive when opening Chat unmounts the dashboard. Only ID pairs are retained.
    let navigation
    ctx.effect(()=>()=>navigation?.abort())
    function instructionNode(binding,target) {
      // Chat assigns each rendered message an exact key, including mid-turn steering.
      const snapshot=ctx.uiConversation.binding(binding).target('chat').getSnapshot()
      const node=snapshot?.nodes.values().find(n=>(n.kind==='user'||n.kind==='steering')&&
        n.data?.messageId===target.messageId&&n.anchorSeq===target.eventId)
      if(!node)return null
      return [...document.querySelectorAll('[data-chat-node-key]')].find(el=>
        el.dataset.chatNodeKey===String(node.key)&&el.dataset.chatFlowKind===node.kind&&el.getClientRects().length)
    }
    async function revealOrigin(task,setStatus) {
      navigation?.abort()
      const controller=navigation=new AbortController(),signal=controller.signal
      const deadline=Date.now()+15000
      const delay=()=>new Promise(resolve=>setTimeout(resolve,80))
      const sid=task.sourceSession||task.session
      let opened=false
      setStatus('originBusy')
      try {
        const url=nodeUrl.replace(/\/nodes$/,'/origin')+'?plan='+encodeURIComponent(task.id)
        const response=await fetch(url,{signal,cache:'no-store'})
        if(!response.ok)throw Error()
        const target=await response.json()
        if(signal.aborted||!sid||target.sessionId!==sid||!target.messageId||!Number.isSafeInteger(target.eventId))throw Error()
        ctx.uiWorkspace.openSession(sid)
        opened=true
        let loading=false,switched=false,failed=false,ready=false
        while(!signal.aborted&&Date.now()<deadline&&!failed) {
          await delay()
          if(signal.aborted)return
          const mounted=ctx.sidebarRight.mounted.getSnapshot()
          if(mounted!==sid){if(ready)return;continue}
          ready=true
          if(!switched){
            const label=[...ctx.slots.entries('conversation.view')].find(e=>e.options.id==='chat')?.options.label?.()
            const tab=[...document.querySelectorAll('[data-conversation-tabs] [role=tab]')].find(el=>el.getClientRects().length&&label&&el.textContent.trim()===label)
            if(tab){switched=true;if(tab.getAttribute('aria-selected')!=='true'){tab.click();continue}}
          }
          const binding=ctx.sessions.binding(sid)
          const row=binding&&instructionNode(binding,target)
          if(row?.isConnected&&row.getClientRects().length){
            const bubble=row.querySelector('[data-message-bubble]')||row
            bubble.scrollIntoView({block:'center',behavior:'instant'})
            bubble.animate?.([{boxShadow:'0 0 0 3px #e59b13',backgroundColor:'rgba(255,192,46,.35)',offset:0},
              {boxShadow:'0 0 0 3px #e59b13',backgroundColor:'rgba(255,192,46,.35)',offset:.72},
              {boxShadow:'none',backgroundColor:'transparent'}],{duration:3200})
            return
          }
          const session=binding?.session
          if(!loading&&session){
            loading=true
            Promise.resolve(session.loadThrough(target.eventId)).catch(()=>{failed=true})
          }
        }
        if(!signal.aborted)throw Error()
      } catch {
        if(!signal.aborted){
          setStatus(opened?'originTimeout':'originMissing')
          if(opened)window.alert(l('originTimeout'))
          return
        }
      } finally {setStatus(prev=>prev==='originBusy'?'':prev)}
    }
    function OriginLink({task}) {
      const [status,setStatus]=R.useState('')
      const sid=task.sourceSession||task.session,list=ctx.sessions.list
      const name=R.useSyncExternalStore(fn=>list.subscribe(fn),()=>{const row=list.getSnapshot().byId[sid];return row?.projectionValues?.title??row?.title})
      const title=name===undefined?(task.sourceTitle??task.sessionTitle):name
      const action=task.sourceAction==='reserve'?'originReserve':task.sourceAction==='update'?'originUpdate':'originRegister'
      return div('rs-origin',small(l(action)+' · '),h('button',{type:'button',title:l('originOpen'),disabled:status==='originBusy',
        onClick:()=>revealOrigin(task,setStatus)},title&&title!==sid?title:l('untitledChat')),status&&h('small',{role:'status'},l(status)))
    }
    function Research({research,tasks=[],jobs=[],at,nodeLabel,time,stale=false,demo=false,onSynced}) {
      const [filter,setFilter]=R.useState('all')
      const [expanded,setExpanded]=R.useState({})
      const cardKey=item=>JSON.stringify([project.name,item.name])
      const [selected,choose]=R.useState('')
      const [feedback,notify]=R.useState(''),[draft,edit]=R.useState(null)
      const projects=Array.isArray(research?.projects)?research.projects:[]
      const project=projects.find(x=>x.name===selected)||projects[0]
      const warning=(research?.error||research?.sync?.error)&&h('div',{className:'notice',role:'alert'},l('researchError'))
      const lines=project?.lines||[],runs=lines.flatMap(x=>x.runs||[])
      const ids=new Set(runs.map(r=>r.id).filter(id=>typeof id==='string'&&id.trim()))
      const registered=new Map(tasks.filter(x=>ids.has(x.id)).map(x=>[x.id,x]))
      const origin=task=>task&&(demo||!(task.sourceSession||task.session)?small(task.sessionTitle||l('untitledChat')):h(OriginLink,{task}))
      const live=new Map(),results=new Set(),activities=new Map()
      for(const job of jobs)if(ids.has(job.plan_id)) {
        if(!live.has(job.plan_id))live.set(job.plan_id,[])
        live.get(job.plan_id).push(job)
      }
      for(const r of runs)if(ids.has(r.id)) {
        if(r.result?.trim())results.add(r.id)
        if(r.activity?.text)activities.set(r.id,r.activity)
      }
      const place=x=>[x.vm&&nodeLabel(x.vm),x.gpus?.length&&'GPU '+x.gpus.join(', ')].filter(Boolean).join(' · ')
      const source=text=>text&&div('rs-source',small(l('recordSource')+' · '+text))
      const recordedAt=value=>typeof value==='number'?time(value):value
      const pending=research?.pending||[],sync=research?.sync,busy=feedback==='syncBusy'
      async function submit(body) {
        if(demo||busy||!onSynced)return
        notify('syncBusy')
        try {
          const response=await fetch(nodeUrl.replace(/\/nodes$/,'/research-sync'),{method:'POST',
            headers:{'Content-Type':'application/json','x-gpu-lab':'research'},body:JSON.stringify(body)})
          if(!response.ok){notify(({409:'syncChanged',400:'syncInvalid',404:'syncMissing'})[response.status]||'syncFail');return}
          const result=await response.json()
          if(!Array.isArray(result?.research?.projects)||!Array.isArray(result.tasks)||!result.research.sync)throw Error()
          onSynced({research:result.research,tasks:result.tasks})
          if(body.id||body.historyKey){choose(body.project);setFilter('all')}
          edit(null);notify(body.id||body.historyKey?'syncAssigned':'syncOk')
        }catch{notify('syncFail')}
      }
      function evidence(rows,historical=false) {
        return rows?.length?h('details',null,h('summary',null,l(historical?'historyEvidence':'syncEvidence')+' · '+rows.length),
          ...rows.map((entry,i)=>h('div',{key:i,className:'rs-stage'},
            line(small(entry.date?recordedAt(entry.date):l('historyUndated')),tag(l(({result:'result',progress:'syncProgress',plan:'syncProposal',next:'syncUpcoming',correction:'historyCorrection'})[entry.kind]||'syncEvidence'))),
            historical&&entry.name&&bold(entry.name),div('',entry.text),source(entry.source)))):null
      }
      const control=(key,fn,disabled=false)=>h('button',{type:'button',disabled:demo||busy||disabled,onClick:fn},l(key))
      function assignment(row) {
        const historical=!!row.historyKey,key=row.historyKey||row.id
        const current=draft?.key===key
        const start=()=>{notify('');edit({key,revision:sync?.revision,project:project?.name||'',line:'',newProject:!project,newLine:!project?.lines?.length})}
        const to=projects.find(p=>p.name===draft?.project)
        function field(isProject) {
          const key=isProject?'project':'line',flag=isProject?'newProject':'newLine'
          const options=isProject?projects:to?.lines||[]
          const label=l(isProject?'syncProject':'syncLine'),add=l(isProject?'syncNewProject':'syncNewLine')
          const update=(value,create)=>edit({...draft,[key]:value,[flag]:create,...(isProject?{line:'',newLine:create||!projects.find(p=>p.name===value)?.lines.length}:{})})
          return h('label',null,label,' ',h('select',{'aria-label':label,disabled:busy,value:draft[flag]?'new':draft[key]?'existing:'+draft[key]:'',onChange:e=>{
            const v=e.target.value;update(v==='new'?'':v.slice(9),v==='new')
          }},h('option',{value:'',disabled:true},l('syncChoose')),...options.map(o=>h('option',{key:o.name,value:'existing:'+o.name},o.name)),h('option',{value:'new'},add)),
          draft[flag]&&h('input',{'aria-label':add,placeholder:add,maxLength:100,disabled:busy,value:draft[key],onChange:e=>update(e.target.value,true)}))
        }
        return h('div',{key,className:'row'},line(bold(row.name),small(historical?l('historyUnlinked'):'ID '+row.id)),evidence(row.evidence,historical),
          !current?control('syncReview',start,sync?.revision==null):div('rs-editor',field(true),field(false),
            draft.revision!==sync?.revision&&small(l('syncChanged')),
            line(control('syncClose',()=>edit(null)),control('syncConfirm',()=>submit({[historical?'historyKey':'id']:key,revision:draft.revision,project:draft.project.trim(),line:draft.line.trim()}),
              !draft.project.trim()||!draft.line.trim()||draft.revision!==sync?.revision))))
      }
      const tools=div('rs-toolbar',line(title(l('research')),control(busy?'syncBusy':'syncNow',()=>submit({}))),
        feedback&&h('div',{role:['syncOk','syncBusy','syncAssigned'].includes(feedback)?'status':'alert'},l(feedback)),
        div('rs-drawers',h('details',null,h('summary',null,l('layoutSync')+(sync?.at?' · '+time(sync.at):'')),small(l(demo?'syncDemo':'syncHint')),
          !!sync?.at&&line(...['Scanned','Reused','Skipped','Linked'].map(k=>small(l('sync'+k)+' '+(sync[k.toLowerCase()]??'—')))),
          sync?.historyCount!=null&&line(small(l('historyFiles')), ...['Scanned','Reused','Skipped'].map(k=>small(l('sync'+k)+' '+(sync['history'+k]??'—'))),small(l('syncLinked')+' '+sync.historyCount))),
          pending.length?h('details',{className:'rs-review'},h('summary',null,l('syncPending')+' · '+pending.length),...pending.map(assignment)):null))
      const status=new Map([['active','lineActive'],['paused','linePaused'],['planned','linePlanned'],['done','lineDone'],['historical','historyLabel']])
      const metrics=[['lineCount',lines.length],['planCount',ids.size],['liveCount',live.size],['recordedCount',results.size]]
      const historyCount=lines.reduce((sum,item)=>sum+(item.history?.length||0),0)
      if(historyCount)metrics.push(['historyCount',historyCount])
      function sample(matched) {
        return div('',
          ...matched.map((job,i)=>h('div',{className:'rs-sample',key:i},
            line(bold(job.summary||place(job)),small('ETA '+(job.eta?time(job.eta):'—'))),
            line(l('currentStep')+' '+(job.step??'—')+' / '+(job.total??'—'),l('researchSaved')+' '+(job.saved??'—'),'Loss '+(job.loss??'—')),
            Number.isFinite(job.saved)&&job.total>0&&h('progress',{value:job.saved,max:job.total,'aria-label':l('researchSaved')}),
            job.log&&job.log!=='log'&&div('rs-source',small(l('researchLog')+' · '+job.log)))))
      }
      function plan(id,stages,i) {
        const task=registered.get(id),activity=activities.get(id)
        return h('div',{key:i,className:'row'},id&&line(bold(task?.name||'ID '+id),
          tag(l(live.has(id)?'running':task?.status||'notRegistered'))),
          task&&small(place(task)),origin(task),
          live.has(id)&&sample(live.get(id)),
          ...stages.map((r,k)=>h('div',{key:k,className:'rs-stage'},
            (r.name||r.date)&&line(bold(r.name||l('stage')),small(recordedAt(r.date))),
            r.result?.trim()?div('',l('result')+' · '+r.result):small(l('noResult')),source(r.source),evidence(r.evidence))),
          activity&&div('rs-activity',bold(l('latestRecord')),div('',activity.text),source(activity.source)))
      }
      function card(item,index) {
        // A single plan may be cited by several stages. Keep each outcome, but group telemetry by plan.
        const groups=new Map(),steps=(item.next||[]).filter(Boolean)
        for(const r of item.runs||[]) {
          const key=ids.has(r.id)?r.id:r
          if(!groups.has(key))groups.set(key,[])
          groups.get(key).push(r)
        }
        const linked=[...groups.keys()].filter(id=>live.has(id)).length
        const history=[...(item.history||[])].sort((a,b)=>String(b.date||'').localeCompare(String(a.date||'')))
        const latest=history[0]
        const key=cardKey(item),open=!!expanded[key],keys=[...groups.keys()]
        const active=keys.filter(id=>live.has(id)),job=live.get(active[0])?.[0]
        const count=s=>keys.filter(id=>!live.has(id)&&registered.get(id)?.status===s).length
        const queued=count('queued'),pendingCount=count('pending')
        const brief=[linked&&l('running')+' '+linked,queued&&l('queued')+' '+queued,pendingCount&&l('pending')+' '+pendingCount,
          !linked&&!queued&&!pendingCount&&history.length&&l('historyCount')+' '+history.length,
          !linked&&!queued&&!pendingCount&&(latest?.date||item.stage||(!history.length&&l('records')+' '+(item.runs?.length||0)))].filter(Boolean).join(' · ')
        return h('section',{key,className:'rs-line','data-state':linked?'live':item.status,'data-open':open},
          h('h3',null,h('button',{type:'button',className:'rs-toggle','aria-expanded':open,onClick:()=>setExpanded({...expanded,[key]:!open})},
            h('span',null,item.name),status.has(item.status)&&tag(l(status.get(item.status))),h('span',{'aria-hidden':true},open?'▾':'▸'))),
          !open&&div('rs-brief',small(brief),job&&Number.isFinite(job.saved)&&job.total>0&&line(h('progress',{value:job.saved,max:job.total,'aria-label':l('researchSaved')}),small(job.saved+' / '+job.total))),
          h('div',{hidden:!open,className:'rs-body'},
          item.question&&div('rs-question',item.question),
          (item.stage||linked>0)&&line(item.stage&&small(l('stage')+' · '+item.stage),linked>0&&tag(l('liveCount')+' · '+linked)),
          ...[...groups].flatMap(([id,stages])=>(live.get(id)||[]).map((job,j)=>h('div',{key:id+':'+j,className:'rs-sample'},
            line(bold(stages[0].name||registered.get(id)?.name||job.summary),small(place(job))),
            origin(registered.get(id)),
            Number.isFinite(job.saved)&&job.total>0&&h('progress',{value:job.saved,max:job.total,'aria-label':l('researchSaved')}),
            line(small(l('researchSaved')+' '+(job.saved??'—')+' / '+(job.total??'—')),small('ETA '+(job.eta?time(job.eta):'—')))))),
          ...[...groups.keys()].filter(id=>!live.has(id)&&['queued','pending'].includes(registered.get(id)?.status)).map(id=>{
            const t=registered.get(id)
            return h('div',{key:id,className:'rs-sample'},line(bold(t.name),tag(l(t.status))),origin(t))
          }),
          latest&&div('rs-activity',line(small(l('historyLatest')+' · '+(latest.date?recordedAt(latest.date):l('historyUndated'))),tag(l('historyCount')+' · '+history.length)),
            div('',bold(latest.name||latest.topic)),small(l('historyNote'))),
          evidence(history,true),
          (item.status!=='historical'||item.summary||steps.length>0)&&div('rs-notes',div('',small(l('finding')),div('',item.summary||l('noFinding'))),
            div('rs-next',small(l('nextSteps')),steps.length?h('ol',null,...steps.map((s,i)=>h('li',{key:i},s))):div('',l('noNext')))),
          item.autoNext?.length?h('details',null,h('summary',null,l('syncNext')+' · '+item.autoNext.length),h('ol',null,...item.autoNext.map((s,i)=>h('li',{key:i},s)))):null,
          source(item.source),
          groups.size?h('details',null,h('summary',null,l('records')+' · '+item.runs.length),
            ...[...groups].reverse().sort(([a],[b])=>Number(live.has(b))-Number(live.has(a))).map(([id,stages])=>plan(typeof id==='string'?id:null,stages,typeof id==='string'?id:stages[0].name))):!latest&&small(l('noRuns'))))
      }
      const style=h('style',null,`
        .gpu-research{overflow-wrap:anywhere}.gpu-research .rs-editor,.gpu-research .rs-editor label{display:grid;gap:6px;min-width:0;margin-block:5px}
        .gpu-research select,.gpu-research input{box-sizing:border-box;min-width:0;max-width:100%;padding:6px;border-radius:8px;color:inherit;font:inherit;background:var(--dsw-alias-bg-base);border:1px solid var(--dsw-alias-border-l3)}
        .gpu-research h3{margin:0;font-size:15px}.gpu-research .rs-question{margin:6px 0}
        .gpu-research .rs-origin button{border:none;color:var(--dsw-alias-link);padding:2px 4px;text-decoration:underline;text-underline-offset:3px;text-align:start;overflow-wrap:anywhere;max-width:100%}
        .gpu-research .rs-notes{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(265px,100%),1fr));gap:12px;margin-block:12px}
        .gpu-research .rs-notes>div,.gpu-research .rs-activity{white-space:pre-wrap;background:var(--wash);padding:10px 12px;border-radius:8px}
        .gpu-research .rs-next{border-inline-start:3px solid var(--dsw-alias-link)}.gpu-research ol{padding-inline-start:1.5em;margin:0}
        .gpu-research .rs-sample,.gpu-research .rs-stage{margin-block:7px;padding-inline-start:10px;border-inline-start:2px solid var(--dsw-alias-border-l3)}
        .gpu-research .rs-source{overflow-wrap:anywhere;user-select:text}.gpu-research summary{font-weight:600}
        .gpu-research .rs-toolbar h2{margin:0;font-size:18px}
        .gpu-research .rs-toolbar>.line button{background:var(--dsw-alias-link);color:var(--dsw-alias-bg-base);border-color:transparent;font-weight:600}
        .gpu-research .rs-drawers,.gpu-research .rs-filters{display:flex;flex-wrap:wrap;gap:4px 14px;margin:8px 0;align-items:center}
        .gpu-research .rs-drawers details[open]{flex:1 0 100%;min-width:0;padding:8px 12px;background:var(--wash);border-radius:10px}
        .gpu-research .rs-review>summary{color:var(--dsw-alias-link)}
        .gpu-research .rs-cards{display:grid;gap:14px;align-items:start;grid-template-columns:minmax(0,1fr)}
        .gpu-research .rs-cards section{margin:0;min-width:0;border-radius:12px}
        .gpu-research .rs-line[data-state=live]{border-top:3px solid var(--dsw-alias-link)}
        .gpu-research .rs-line[data-state=historical] .rs-toggle .tag{color:inherit;background:var(--wash)}
        .gpu-research .rs-body>details{border-top:1px solid var(--dsw-alias-border-l3);margin-top:10px;padding-top:4px}
        .gpu-research .rs-line .rs-toggle{width:100%;display:flex;gap:7px;align-items:center;text-align:start;padding:4px 0;border:0;font:inherit;overflow-wrap:anywhere}
        .gpu-research .rs-toggle span:first-child{flex:1;min-width:0}.gpu-research .rs-toggle .tag{font-weight:500;white-space:nowrap}
        .gpu-research .rs-line[data-open=false]{padding:10px 13px}.gpu-research .rs-brief small{display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
        .gpu-research .rs-brief progress{flex:1;min-width:0;height:7px}.gpu-research .rs-brief .line{margin-top:4px}
        .gpu-research .rs-filters .rs-all{margin-inline-start:auto;color:var(--dsw-alias-link)}
        .gpu-research .rs-cards:not(:has([data-open=true])){grid-template-columns:repeat(auto-fit,minmax(min(100%,292px),1fr));gap:10px;align-items:stretch}
        .gpu-research .rs-cards:has(>[data-open=false])>[data-open=true]{grid-column:1/-1}
        .gpu-research .rs-body>details[open]>.row{padding:12px 0}
        .gpu-research .rs-line .rs-sample{margin-block:12px}.gpu-research .rs-sample progress{display:block;height:7px;margin:6px 0}
        .gpu-research .rs-line .rs-activity{margin-top:10px}.gpu-research .rs-notes>div>small{display:block;font-weight:600;margin-bottom:4px}
        .gpu-research .rs-filters{gap:5px;margin:14px 0 10px}.gpu-research .rs-filters button{border-radius:20px;padding:4px 10px}
        .gpu-research .stats{margin-block:12px 6px;grid-template-columns:repeat(auto-fit,minmax(min(100%,112px),1fr))}
        .gpu-research .stats .tile{display:flex;align-items:baseline;justify-content:space-between;gap:4px;flex-wrap:wrap}
        .gpu-research .stats strong{font-size:19px}.gpu-research .stats .tile:nth-child(3) strong{color:var(--dsw-alias-link)}
        @container(min-width:1040px){.gpu-research .rs-cards:has(>:nth-child(2)){grid-template-columns:repeat(2,minmax(0,1fr))}}
        @container(max-width:600px){.gpu-research .stats{display:flex;flex-wrap:wrap;gap:5px}.gpu-research .stats .tile{flex:1 1 95px;padding:5px 9px}.gpu-research .stats strong{font-size:16px}}
      `)
      if(!project)return div('gpu-research',style,tools,warning||(!pending.length&&small(l('researchEmpty'))))
      const ranked=lines.map((item,index)=>{
        const runs=item.runs||[]
        const rank=runs.some(r=>live.has(r.id))?0:runs.some(r=>['queued','pending'].includes(registered.get(r.id)?.status))?1:item.status==='historical'?3:2
        return {item,index,rank}
      }).sort((a,b)=>a.rank-b.rank)
      const filters=[['all','layoutAll',ranked],['live','running',ranked.filter(x=>x.rank===0)],['plans','layoutPlans',ranked.filter(x=>x.item.runs?.some(r=>!live.has(r.id)&&['queued','pending'].includes(registered.get(r.id)?.status)))],['past','historyLabel',ranked.filter(x=>x.item.history?.length)]]
      const current=filters.find(x=>x[0]===filter&&x[2].length)||filters[0]
      const allOpen=current[2].some(({item})=>expanded[cardKey(item)])
      return div('gpu-research',style,tools,warning,
        line(h('label',null,l('project')+' ',h('select',{value:project.name,onChange:e=>{choose(e.target.value);setFilter('all')}},
          ...projects.map(p=>h('option',{key:p.name,value:p.name},p.name)))),
          project.updated&&small(l('notesUpdated')+' · '+recordedAt(project.updated))),
        div('stats',...metrics.map(([k,n])=>h('div',{className:'tile',key:k},small(l(k)),h('strong',null,n)))),
        line(small(l('researchScope')),small(l(stale?'oldSample':'liveSample')+' · '+time(at))),!live.size&&small(l('noLive')),
        lines.length>1&&div('rs-filters',...filters.map(([key,label,items])=>h('button',{key,'aria-pressed':current[0]===key,disabled:!items.length,onClick:()=>setFilter(key)},l(label)+' · '+items.length)),
          h('button',{className:'rs-all',onClick:()=>setExpanded({...expanded,...Object.fromEntries(current[2].map(({item})=>[cardKey(item),!allOpen]))})},l(allOpen?'collapseLines':'expandLines'))),
        !lines.length&&small(l('noLines')),div('rs-cards',...current[2].map(({item,index})=>card(item,index))))
    }
    function submissions(tasks,time,nodeLabel) {
      return [title(l('submissions')+' · '+tasks.length),small(l('registered')),!tasks.length&&div('row',l('empty')),
        ...[...tasks].sort((a,b)=>(b.created||0)-(a.created||0)).map(x=>h('section',{key:x.id},line(bold(x.name),tag(l(x.status))),
          line(time(x.created),small(nodeLabel(x.vm)+' · GPU '+x.gpus.join(', '))),small('ID '+x.id+' · '+(x.sessionTitle||l('untitledChat')))))]
    }
    let treeSelection=null, treeRunningOnly=false
    function useAgentTree({active,auto,seconds,tick,tasks,nodeLabel,time,demo=false,planError=false}) {
      const [selection,choose]=R.useState(treeSelection),[example,pickExample]=R.useState('demo-root')
      const [runningOnly,setRunningOnly]=R.useState(treeRunningOnly)
      const [sample,setSample]=R.useState(null),[phase,setPhase]=R.useState('loading')
      const interval=auto?seconds:0
      R.useEffect(()=>{
        if(!active||demo) {setSample(null);setPhase('loading');return}
        let stopped=false,timer,controller,selected=selection?.id||sample?.rootId||''
        async function load() {
          controller=new AbortController()
          const timeout=setTimeout(()=>controller.abort(),20000)
          setPhase('loading')
          try {
            const url=nodeUrl.replace(/\/nodes$/,'/agents')+(selected?'?root='+encodeURIComponent(selected):'')
            const response=await fetch(url,{signal:controller.signal,cache:'no-store'})
            if(!response.ok)throw Error()
            const next=await response.json()
            if(stopped||controller.signal.aborted)throw Error()
            if(!Array.isArray(next?.roots)||!Array.isArray(next.rows)||!Number.isFinite(next.at)||
              (selected&&next.rootId!==selected)||(next.roots.length&&!next.roots.some(x=>x.id===next.rootId)))throw Error()
            selected=next.rootId||''
            setSample(next);setPhase('ready')
          } catch {if(!stopped)setPhase('error')}
          finally {clearTimeout(timeout);if(!stopped&&interval)timer=setTimeout(load,interval*1000)}
        }
        load()
        return ()=>{stopped=true;clearTimeout(timer);controller?.abort()}
      },[active,selection,interval,tick,!!demo])
      if(!active)return null
      const snapshot=demo?{at:demo.at,rootId:example,roots:[{id:'demo-root',name:l('agentDemoRun')},{id:'demo-other',name:l('agentDemoOther')}],
        rows:example==='demo-root'?[
          {id:'demo',name:'train',description:l('agentDemoRun'),parentId:'demo-root',depth:1,status:'inactive'},
          {id:'demo-eval',name:'train/eval',llm:{model:'Example-Model',provider:'demo',source:'lastUsed'},description:l('agentDemoReview'),parentId:'demo',depth:2,status:'running'},
          {id:'demo-prep',name:'prepare',parentId:'demo-root',depth:1,status:'inactive'}]:[]}:sample
      const {roots=[],rootId,at,truncated=false}=snapshot||{}
      const modelLine=llm=>llm?.model?div('agent-model',small(l(llm.source==='lastUsed'?'modelUsed':'modelSelected')),bold(llm.model),llm.provider&&small(llm.provider)):div('agent-model',small(l('modelUnknown')))
      const lead=snapshot?.rows.find(row=>row.id===rootId)
      const rows=snapshot?.rows.filter(row=>row.id!==rootId)||[]
      const failed=!demo&&phase==='error',loading=!demo&&phase==='loading'
      const plans=new Map()
      if(!planError)for(const task of tasks) {
        if(!task.session)continue
        if(!plans.has(task.session))plans.set(task.session,[])
        plans.get(task.session).push(task)
      }
      const registrations=id=>(plans.get(id)||[]).map(x=>h('div',{key:x.id,className:'agent-plan'},
        line(bold(x.name),tag(l(x.status))),small(nodeLabel(x.vm)+' · GPU '+x.gpus.join(', ')+' · ID '+x.id)))
      const stateLabels=new Map([['running','running'],['inactive','agentIdle'],['corrupt','agentCorrupt'],['unsupported','agentUnsupported'],['unavailable','agentUnavailable']])
      const running=rows.filter(x=>x.status==='running').length,idle=rows.filter(x=>x.status==='inactive').length
      const names=new Map(), groups=new Map()
      for(const item of roots) {
        const title=item.name&&item.name!==item.id?item.name:l('untitledChat')
        if(!groups.has(title))groups.set(title,[])
        groups.get(title).push(item.id)
      }
      for(const [title,ids] of groups)ids.sort().forEach((id,i)=>names.set(id,ids.length===1?title:`${title} (${i+1})`))
      rows.forEach((row,i)=>names.set(row.id,row.name&&row.name!==row.id?row.name:l('unnamedAgent')+' '+(i+1)))
      const children=new Map(),byId=new Map(rows.map(row=>[row.id,row])),paths=new Set()
      for(const row of rows) {
        if(runningOnly&&row.status==='running') {
          let node=row
          while(node&&!paths.has(node.id)) {paths.add(node.id);node=byId.get(node.parentId)}
        }
        if(!children.has(row.parentId))children.set(row.parentId,[])
        children.get(row.parentId).push(row)
      }
      // Traversal keeps each branch together even if the service returns breadth-first rows.
      const stack=[...rows].reverse().concat([...(children.get(rootId)||[])].reverse()),ordered=[],seen=new Set()
      while(stack.length) {
        const row=stack.pop()
        if(seen.has(row.id))continue
        seen.add(row.id)
        if(!runningOnly||paths.has(row.id))ordered.push(row)
        stack.push(...[...(children.get(row.id)||[])].reverse())
      }
      const change=id=>{
        if(demo){pickExample(id);return}
        setSample(id?{roots,rootId:id,rows:[]}:null);treeSelection=id?{id}:null;choose({id});setPhase('loading')
      }
      return div('gpu-agents',h('style',null,`
        .gpu-agents select{display:block;margin-block:6px;width:100%;font:inherit;color:inherit;background:var(--dsw-alias-bg-base);border:1px solid var(--dsw-alias-border-l3);border-radius:8px;padding:8px}
        .gpu-agents .agent-item{padding:10px 12px;margin-top:10px;border-inline-start:2px solid var(--dsw-alias-border-l3);overflow-wrap:anywhere}
        .gpu-agents .agent-item[data-state=running]{border-color:var(--dsw-alias-link)}
        .gpu-agents .agent-item[data-state=inactive]>.line>.tag{color:var(--muted);background:var(--wash)}
        .gpu-agents .agent-model{display:flex;align-items:baseline;flex-wrap:wrap;gap:2px 8px;margin-block:4px;overflow-wrap:anywhere}.gpu-agents .agent-model b{color:var(--dsw-alias-link)}
        .gpu-agents .agent-plan{padding:7px 9px;margin-top:6px;background:var(--wash);border-radius:8px}
      `),line(title(l('agents')),at&&!failed?small(l('agentSample')+' · '+time(at)):null),
        roots.length>0&&h('label',null,l('agentSession'),h('select',{value:rootId,onChange:e=>change(e.target.value)},
          ...roots.map(s=>h('option',{key:s.id,value:s.id},names.get(s.id))))),
        loading&&h('small',{role:'status'},l('agentLoading')),
        failed?h('div',{role:'alert',className:'notice'},line(l('agentError'),h('button',{type:'button',onClick:()=>choose({id:selection?.id||rootId||''})},l('agentRetry')),h('button',{type:'button',onClick:()=>change('')},l('agentReset')))):
        !roots.length?!loading&&small(l('agentNone')):!at?null:
        div('',div('stats',...[[l('agents'),rows.length],[l('running'),running],[l('agentIdle'),idle],[l('agentOther'),rows.length-running-idle]]
          .map(([key,n])=>div('tile',small(key),h('strong',null,n)))),div('notice',l('agentInfo')),
          truncated&&div('notice',l('agentPartial')),planError&&small(l('agentPlansMissing')),
          line(h('label',null,h('input',{type:'checkbox',checked:runningOnly,onChange:e=>{setRunningOnly(e.target.checked);if(!demo)treeRunningOnly=e.target.checked}}),' ',l('agentRunningOnly')),runningOnly&&small(l('agentAncestors'))),
          h('section',null,line(bold(l('agentRoot')+' · '+names.get(rootId)),lead&&tag(l(stateLabels.get(lead.status)||'agentUnknown'))),
            modelLine(lead?.llm),lead?.description&&div('',lead.description),...registrations(rootId),
            !rows.length&&div('row',l('agentNoChildren')),
            rows.length>0&&runningOnly&&!running&&div('row',l('agentNoRunning')),
            ...ordered.map(row=>h('div',{key:row.id,className:'agent-item','data-state':row.status,
              style:{marginInlineStart:`min(${Math.max(0,row.depth-1)*14}px,18%)`}},
              line(bold('└ '+names.get(row.id)),tag(l(stateLabels.get(row.status)||'agentUnknown'))),
              modelLine(row.llm),row.description&&div('',row.description),small(l('agentParent')+' · '+(names.get(row.parentId)||'—')),
              ...registrations(row.id))))))
    }
    function RightPane({useTabInfo}) {
      const {tab}=useTabInfo()
      return tab.visible?h(Page,{tab}):null
    }
    ctx.effect(()=>ctx.sidebarRightTabs.register({id,kind,title:()=>t('title'),guide:[{id:'lab',order:60,title:()=>t('title'),icon:Icon}]}))
    ctx.slots.inject('sidebar.right.pane.tab',()=>ctx.slots.register({name:'sidebar.right.pane.tab',key:id},RightPane))
    const layoutCSS=`
      .lab-shell article{padding-top:16px;max-width:1380px}
      .lab-shell header h1{font-size:20px}.lab-shell header button{min-height:32px}
      .lab-shell .lab-config{display:flex;gap:4px 20px;flex-wrap:wrap;margin:8px 0}
      .lab-shell .lab-config>details{margin:0;min-width:0}.lab-shell .lab-config>details[open]{flex:1 0 100%;padding:10px;border:1px solid var(--dsw-alias-border-l3);border-radius:10px}
      .lab-shell summary{cursor:pointer;padding:5px 0}.lab-shell :is(button,summary,select):focus-visible{outline:2px solid var(--dsw-alias-link);outline-offset:2px}
      .lab-shell article>nav{display:grid;grid-auto-flow:column;grid-auto-columns:minmax(0,1fr);border:none;padding:4px;gap:3px;margin:8px 0 18px;background:var(--wash);border-radius:12px}
      .lab-shell article>nav button{padding:7px 3px;border:0;border-radius:9px;line-height:1.3;min-height:34px;color:inherit;overflow-wrap:anywhere}
      .lab-shell article>nav button[aria-pressed=true]{background:var(--dsw-alias-bg-base);color:var(--dsw-alias-link);box-shadow:0 1px 4px #0001}
      .lab-shell .line>*,.lab-shell .gpu-research label{min-width:0;max-width:100%}
      @container(max-width:960px){.lab-shell article>nav{grid-auto-flow:row;grid-template-columns:repeat(4,minmax(0,1fr))}}
      @container(max-width:540px){.lab-shell article>nav button{font-size:12px;padding:6px 2px}.lab-shell article>nav{margin-bottom:12px}.lab-shell .line{gap:5px}.lab-shell .lab-config{gap:4px 10px}}
      @container(max-width:340px){.lab-shell article>nav{grid-template-columns:repeat(2,minmax(0,1fr))}.lab-shell article .grid{grid-template-columns:repeat(2,minmax(0,1fr))}}
    `
    const settingsCSS=`.gpu-prefs{margin-block:12px}.gpu-prefs summary{cursor:pointer;font-weight:600}.gpu-prefs .line{display:flex;align-items:center;justify-content:space-between;gap:6px;flex-wrap:wrap;margin-block:8px}.gpu-prefs label{cursor:pointer;display:flex;align-items:center;gap:6px}.gpu-prefs input{accent-color:var(--dsw-alias-link)}.gpu-prefs button[aria-pressed=true]{border-color:currentColor;color:var(--dsw-alias-link)}.gpu-prefs button:disabled{opacity:.55}`
    function Page({tab}={}) {
      const {visible,page,go,auto,seconds,toggle,settings}=useDisplay(tab)
      const [synced,showSync]=R.useState(null)
      const [live,setLive]=R.useState(null),[error,setError]=R.useState(''),[busy,setBusy]=R.useState(false)
      const [tick,refresh]=R.useState(0),[demo,updateDemo]=R.useState(demoMemory)
      const setDemo=value=>{demoMemory=value;updateDemo(value)}
      R.useEffect(()=>{
        if(demo) return
        let timer
        const ctl=new AbortController()
        async function load() {
          setBusy(true)
          try {
            const response=await fetch('/api/dsh-gpu-lab',{signal:ctl.signal,cache:'no-store'})
            if(!response.ok) throw Error('HTTP '+response.status)
            const next=await response.json()
            if(!Array.isArray(next?.hosts)) throw Error('GPU Lab')
            if(!ctl.signal.aborted){setLive(next);showSync(null);setError('')}
          } catch(e){if(!ctl.signal.aborted)setError(e.message)}
          finally {if(!ctl.signal.aborted){setBusy(false);if(auto) timer=setTimeout(load,seconds*1000)}}
        }
        load()
        return ()=>{clearTimeout(timer);ctl.abort()}
      },[tick,auto?seconds:0,demo])
      const data=demo||live, {hosts=[],tasks=[],at}=data||{}
      const names=new Map(hosts.map(m=>[m.vm,m.name])),nodeLabel=vm=>names.get(vm)&&names.get(vm)!==vm?`${names.get(vm)} (${vm})`:vm
      const cards=hosts.flatMap(m=>m.cards||[]), jobs=hosts.flatMap(m=>(m.jobs||[]).map(j=>({...j,vm:m.vm})))
      const active=tasks.filter(x=>['pending','queued'].includes(x.status))
      const held=(m,c)=>tasks.some(x=>x.vm===m.vm&&x.gpus.includes(c.i)&&x.until>at)
      const alerts=hosts.flatMap(m=>(m.warnings||[]).map(w=>nodeLabel(m.vm)+' · '+w))
      const unknown=t('unknown'), time=x=>x?new Date(x*1000).toLocaleString(undefined,{month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit'}):unknown
      const agents=useAgentTree({active:page==='agents',auto,seconds,tick,tasks,nodeLabel,time,demo,planError:!demo&&(!data||!!error)})
      const percent=c=>c.total>0&&c.used!=null?100*c.used/c.total:null
      const place=x=>nodeLabel(x.vm)+' · GPU '+x.gpus.join(', ')
      function jobTitle(j) {
        if(j.summary) return j.summary
        const kind=/eval|valid|benchmark/i.test(j.name)?'evaluation':/infer|predict|generate/i.test(j.name)?'inference':/train|fit/i.test(j.name)?'training':'compute'
        return [t(kind), `${j.gpus.length} GPU`, j.total>0?`${j.total} steps`:null, `PID ${j.parent}`].filter(Boolean).join(' · ')
      }
      if(data&&!cards.length) alerts.push(t('noCards'))
      for(const m of hosts) for(const c of m.cards||[]) {
        const key=nodeLabel(m.vm)+' · GPU '+c.i+' · '
        if(c.temp>=85||percent(c)>=98) alerts.push(key+`${c.temp??'—'}°C · VRAM ${percent(c)?.toFixed(1)??'—'}%`)
        if(c.pids?.length&&held(m,c)) alerts.push(key+t('conflict'))
      }
      function tile(m,c) {
        return div('tile',line(bold('GPU '+c.i),small(c.temp==null?'—':c.temp+'°C')),c.name&&small(c.name),
          h('strong',null,c.util==null?'—':c.util+'%'),bar(c.util??0),small(percent(c)==null?'VRAM —':`${(c.used/1024).toFixed(1)} / ${(c.total/1024).toFixed(1)} GiB`),
          bar(percent(c)??0,'violet'),small(t('processes')+': '+(c.pids?.length??'—')),held(m,c)&&tag(t('reserved')),c.locked&&tag(t('locked')))
      }
      function overview() {
        const stats={cards:cards.length,used:cards.filter(c=>c.pids?.length).length,running:jobs.length,waiting:active.filter(x=>x.status==='queued').length}
        if(!visible.includes('running')) delete stats.running
        if(!visible.includes('queue')) delete stats.waiting
        return [div('stats',...Object.entries(stats).map(([key,n])=>div('tile',small(t(key)),h('strong',null,n)))),
          !cards.length&&div('notice',t('noCards')),...hosts.map(m=>section(line(bold(nodeLabel(m.vm)),m.host!==m.vm&&small(m.host),tag('GPU × '+(m.cards?.length??0))),
          ...(m.warnings||[]).map(w=>div('notice',w)),div('grid',...(m.cards||[]).map(c=>tile(m,c))))),small(t('legend')),...(visible.includes('running')?running():[])]
      }
      function running() {
        return [title(t('running')+' · '+jobs.length),!jobs.length&&small(t(cards.length?'noJobs':'noCards')),...jobs.map(j=>section(
          line(bold(jobTitle(j)),tag(place(j))),small(`${t('process')}: ${j.name}${j.plan_id?' · ID '+j.plan_id:''}`),line(`Step ${j.step??unknown} / ${j.total??unknown}`,small(j.speed?j.speed+' s/step · '+(j.basis||''):'—')),
          j.step!=null&&j.total>0&&bar(100*j.step/j.total),timing(j,at,time),line('Loss '+(j.loss??unknown)),
          details(t('evidence'),div('','PID '+(j.pids||[]).join(', ')),div('',t('log')+': '+(j.log||unknown)),div('','Trainer: '+(j.state||unknown)+' · '+t('saved')+' '+(j.saved??unknown)))))]
      }
      function queue() {
        return [div('notice',t('policy')),
          ...['queued','pending','done','cancelled'].map(key=>{
            const list=tasks.filter(x=>x.status===key)
            return section(line(bold(t(key)),tag(list.length)),...list.map(x=>div('row',line(bold(x.name),tag(place(x))),
              div('',t('start')+' '+time(x.start)+' · '+(x.minutes?x.minutes+' '+t('min'):unknown)+(x.until>at?' · '+t('until')+' '+time(x.until):'')),
              small(t('dep')+' '+((x.depends||[]).join(', ')||'—')+' · ID '+x.id+' · '+t('source')+' '+(x.sessionTitle||l('untitledChat'))))))
          })]
      }
      function chart() {
        const rows=[...jobs.map(j=>({...j,name:jobTitle(j),start:at,end:j.eta,kind:'running'})),...active.map(x=>({...x,end:x.start&&x.minutes?x.start+x.minutes*60:0,kind:x.status}))]
        const valid=rows.filter(x=>x.start&&x.end>x.start),lo=Math.min(at,...valid.map(x=>x.start)),hi=Math.max(at+3600,...valid.map(x=>x.end))
        return [div('notice',t('schedule')),section(line(...[0,.25,.5,.75,1].map(n=>small(time(lo+n*(hi-lo))))),
          ...rows.map(x=>div('row',line(bold(x.name+' · '+place(x)),tag(t(x.kind))),x.start>0&&x.end>x.start&&bar(100*(x.end-x.start)/(hi-lo),'axis '+(x.kind==='running'?'':'violet'),100*(x.start-lo)/(hi-lo)),small(time(x.start)+' → '+time(x.end)))),!rows.length&&small(t('empty')))]
      }
      const views={overview,running,queue,submissions:()=>submissions(tasks,time,nodeLabel),research:()=>[h(Research,{key:demo?'demo':'live',research:demo?demo.research:synced?.research??data?.research,tasks:demo?tasks:synced?.tasks??tasks,jobs,at,nodeLabel,time,stale:!demo&&(!data||!!error),demo:!!demo,onSynced:patch=>{showSync(patch);refresh(n=>n+1)}})],chart,alerts:()=>[title(t('alerts')),small(t('thresholds')),...(alerts.length?alerts.map(s=>div('notice',s)):[div('row',t('clear'))])]}
      return div('gpuLab lab-shell',h('style',null,css+settingsCSS+layoutCSS+'@container(max-width:540px){.gpuLab article{padding:12px}.gpuLab h1{font-size:18px}.gpuLab button{padding:4px 7px}}'),h('article',null,
        h('header',{className:'line'},div('',h('h1',null,t('title'),' ',h('span',{style:{fontSize:'12px',fontWeight:500,whiteSpace:'nowrap',opacity:0.8}},'v1.0.0')),small(t('stamp')+' · '+time(at))),
          div('tools',button(t(demo?'live':'demo'),()=>{setDemo(demo?null:demoSnapshot(l));if(demo)setLive(null)},{'aria-pressed':!!demo}),
            !demo&&button(t(auto?'pause':'resume'),()=>toggle(!auto)),!demo&&button(t(busy?'busy':'refresh'),()=>refresh(tick+1),{disabled:busy}),!tab&&button(t('back'),()=>ctx.layout.selectPanel(null)))),
        div('lab-config',settings,!demo&&h(NodeSettings,{hosts,onSaved:()=>refresh(n=>n+1)})),fallback&&div('notice',l('unavailable')),
        demo?div('notice demo',t('mock')):!auto&&div('notice',t('paused')),
        visible.length>1?h('nav',null,...visible.map(key=>button(caption(key)+(key==='alerts'?' · '+alerts.length:''),()=>go(key),{'aria-pressed':page===key}))):page==='overview'&&title(caption(page)),
        !demo&&error&&div('notice',t('error')+' · '+error),!data&&busy&&h('progress',{'aria-label':t('busy')}),...(page==='agents'?[agents]:(page==='research'||data)?views[page]():[])))
    }
    ctx.slots.inject('main',()=>ctx.slots.register({name:'main',key:id},Page))
    ctx.slots.inject('sidebar.panellist',()=>ctx.slots.register({name:'sidebar.panellist',id,order:30,label:()=>t('title')},Icon))
    ctx.effect(()=>()=>{if(ctx.layout.panelInfo.getSnapshot().activePanelId===id)ctx.layout.selectPanel(null)})
  }}
}})
