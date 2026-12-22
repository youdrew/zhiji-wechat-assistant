// The sandbox accepts only theme selection from the page that embedded it.
'use strict';
(() => {
  function paint(theme) {
    const light = theme === 'light';
    document.documentElement.dataset.theme = theme;
    document.body.classList.toggle('theme-light',light);
    document.body.dataset.theme=theme;
    document.querySelector('.advisor-frame-body')?.classList.toggle('theme-light',light);
  }
  paint(matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light');
  window.addEventListener('message',event=>{
    if(event.source !== window.parent || event.data?.type !== 'zhiji-demo-theme')return;
    if(['dark','light'].includes(event.data.theme))paint(event.data.theme);
  });
})();

// Copyright 2026 Know Your Friends contributors. SPDX-License-Identifier: Apache-2.0
'use strict';

// Fixed fictional conversations and prepared responses. Page state lives in memory.
const conversations = [
  {
    name: '林沐', topic: '周末散步', time: '18:42',
    title: '聊聊和林沐的周末安排',
    context: '刚结束设计项目，周末想放松。喜欢安静的路线和咖啡馆。',
    messages: [
      { time: '周五 18:20', text: '上次你说的那家山间咖啡馆，我终于去啦。窗边能看到整片树林。' },
      { self: true, text: '是吧，我当时就觉得你会喜欢。最近工作还忙吗？' },
      { text: '这周刚交完一个项目，终于可以慢下来一点了。' },
      { self: true, text: '辛苦了，周末给自己放个假吧。' },
      { text: '正有这个打算。周六想找个轻松的地方走走，你有空一起吗？' },
      { self: true, text: '我有空，不过这两天也有点累，不想把一天排得太满。' },
      { text: '那我们就沿河慢慢走，走累了找家店坐坐，不赶时间。' },
      { self: true, text: '听起来不错，我下午比较方便。' },
      { text: '周六三点在桥头见？如果下雨，直接去上次聊的那家咖啡馆也行。' },
    ],
    analyses: [
      { message: 4, text: '她从自己的近况聊到周末计划，再明确邀请你同行。可以先回应是否有空，把见面的时间和安排留给你们继续商量。', sources: [2, 4],
        suggestions: ['有空呀，我也想出去透透气。周六下午怎么样？', '想去！这次挑条轻松的路线，慢慢走就好。', '周六可以，不过我最近有点累，咱们别安排得太满。'] },
      { message: 8, text: '时间、地点和下雨时的备选都已经具体了。这条消息主要在等你确认，可以直接答应，顺便接住她留出的灵活安排。', sources: [5, 6, 8],
        suggestions: ['好呀，三点桥头见。\n下雨我们就去喝咖啡。', '可以，我三点前到！\n这次慢慢走，走累了再歇。', '好，先这样定。\n要是天气变了，我们上午再确认一下。'] },
    ],
    questions: [
      { text: '她是在正式约我吗？', answer: ['她已经提出周六三点在桥头见，还给了下雨的备选，这是一项具体的见面安排。你可以先确认自己是否方便，再补充需要调整的地方。'], quote: '好呀，三点桥头见。下雨我们就去喝咖啡。' },
      { text: '我想去，怎么回得自然一点？', answer: ['先接住邀请，再回应她提到的轻松安排。你们都说最近有点累，简单确认时间就已经足够。'], quote: '可以呀，三点见。咱们慢慢走，走累了就找家店坐坐。' },
      { text: '我怕自己显得不太积极', answer: ['她在你说明最近累之后，主动把安排改得更轻松。可以把“想见面”说在前面，再保留自己的节奏，不用反复解释。'], quote: '我挺期待的！三点见，刚好想和你聊聊近况。' },
      { text: '如果临时要加班怎么说？', answer: ['提前告诉她变化，同时给一个具体替代安排。这样她能尽早决定自己的时间。'], quote: '我这边临时有工作，三点可能赶不上。你看四点见，还是改到周日下午方便？' },
    ],
  },
  {
    name: '苏禾', topic: '摄影展与晚饭', time: '17:26',
    title: '怎么回应苏禾的看展邀请',
    context: '喜欢街景摄影，周末想看快闭展的摄影展。你周日下午有空。',
    messages: [
      { time: '周五 17:10', text: '你上次推荐的摄影展我还没去，这周末好像是最后两天。' },
      { self: true, text: '我也记得快结束了，听说有一组街景很值得看。' },
      { text: '我最近拍了不少路边小店，正想看看别人怎么拍日常。' },
      { self: true, text: '那你应该会喜欢，我记得还有一组夜里的公交站。' },
      { text: '周日下午一起去看展？如果你忙，改天一起吃饭也行。' },
      { self: true, text: '周日下午有空。你想几点过去？' },
      { text: '两点怎么样？看完展应该还有时间在附近吃点东西。' },
      { self: true, text: '可以，票要不要提前买？' },
      { text: '我来买吧，你看看附近有没有想吃的。我们到时慢慢逛。' },
    ],
    analyses: [
      { message: 4, text: '她先提看展，也为你忙的时候留了约饭这个备选。可以直接说周日是否方便，不需要同时回应两套安排。', sources: [0, 2, 4],
        suggestions: ['好呀，我周日下午有空。我们几点在展馆见？', '想看那组街景！下午两点过去怎么样？', '这周日不太行，不过想和你吃饭。下周四方便吗？'] },
      { message: 8, text: '她在承担买票这部分安排，并把选餐厅交给你。可以接住分工，给一两个方便选择的餐厅类型。', sources: [6, 7, 8],
        suggestions: ['好，那票辛苦你啦。我找两家附近的店，到时一起挑。', '可以呀，展馆旁边好像有家面馆，看完走过去吃？', '好，我看看附近有没有安静点的店，等会儿发你。'] },
    ],
    questions: [
      { text: '她更想看展还是约饭？', answer: ['她先提出看展，也解释了展览快结束。约饭是你忙时的备选。现在你们已经确认周日有空，可以围绕看展继续把行程说清楚。'] },
      { text: '选餐厅时要考虑什么？', answer: ['她说想慢慢逛，看完展的时间可以留一点弹性。挑展馆附近、步行可到的店，给两种选择就够了。'], quote: '我找了附近的面馆和一家小饭馆，咱们看完展按当时想吃的挑？' },
      { text: '怎么回应她帮忙买票？', answer: ['简单谢谢她，再接住她让你选餐厅的分工，话题就能自然往下走。'], quote: '好呀，票辛苦你啦。我负责找吃的，两点展馆门口见。' },
      { text: '周日临时没空怎么说？', answer: ['直接说明变化，尽早让她安排票和时间。她已经提过约饭，可以接住这个备选。'], quote: '周日临时有事，可能去不了了。还没买票的话先别买我的，我们下周找天吃饭好吗？' },
    ],
  },
  {
    name: '周屿', topic: '项目近况', time: '16:18',
    title: '听周屿聊聊最近的项目',
    context: '项目方案接连调整，周屿想先把问题讲清楚，希望得到具体反馈。',
    messages: [
      { time: '周五 15:50', text: '这周的方案又改了一版，我有点不知道先顾哪一头了。' },
      { self: true, text: '是目标变了，还是细节一直定不下来？' },
      { text: '主要是大家对用户需求的理解不一样，每次讨论都会多一项。' },
      { self: true, text: '那确实挺消耗的。你现在最想先定下来什么？' },
      { text: '先定核心流程吧。我想把新增的东西分到下一版，但还没想好怎么说。' },
      { self: true, text: '听起来你需要先把这一版要解决的问题收窄。' },
      { text: '嗯，今晚我把流程图整理出来。你明天有空帮我看看吗？' },
      { self: true, text: '明天下午可以。你想让我重点看哪里？' },
      { text: '帮我看看是不是能顺着走完，以及有哪些地方其实可以先不做。二十分钟就好。' },
    ],
    analyses: [
      { message: 4, text: '他已经找到了想先解决的部分，正在考虑怎样表达范围。可以先确认你对问题的理解，再问他是否需要一起整理说法。', sources: [2, 4],
        suggestions: ['先把核心流程跑通听起来挺合理的，要不要一起列一下这一版的范围？', '可以把新增项先记下来，等核心流程定了再排优先级。你想听听我的说法吗？', '听起来不是你没想清楚，而是需要大家先对齐这一版的目标。'] },
      { message: 8, text: '他明确说明了希望你检查的两件事，也给了时间预期。可以直接确认，并约定你会如何反馈。', sources: [6, 7, 8],
        suggestions: ['没问题，明天下午发我。我先顺着流程走一遍，再标出可以后放的部分。', '好，我明天下午三点左右看。看完给你几条具体反馈。', '可以，咱们先花二十分钟看核心路径，其他想法先记着。'] },
    ],
    questions: [
      { text: '他现在更需要安慰还是建议？', answer: ['前面他在讲反复修改带来的消耗，后面已经具体请求你检查流程。可以先简短接住他的感受，再确认你会怎样帮他看。'], quote: '这周来回改辛苦了。明天你发我，我先看能不能顺着走完，再帮你挑能后放的内容。' },
      { text: '怎么给反馈不显得指手画脚？', answer: ['按他提出的两个问题反馈，会比扩展成整体评价更容易讨论。先说你实际走到哪里卡住，再问他这一步原本想解决什么。'], quote: '我走到这里时不太确定下一步该选哪个。你原本希望用户先完成什么？' },
      { text: '我只能帮十分钟怎么说？', answer: ['早点说明自己的时间，给出你能实际完成的部分。可以先看主流程，再把细节留给他自己决定。'], quote: '我明天大概只有十分钟，可以先帮你走一遍主流程。细节的反馈可能要晚一点。' },
      { text: '怎样接住他最近的辛苦？', answer: ['用他已经说过的处境回应会更具体。比如提到目标一直增加、核心流程难定，而不是直接判断他做得好不好。'], quote: '一边改流程一边接新需求确实很累。先把这版的边界说清楚，可能会轻松一些。' },
    ],
  },
  {
    name: '陈夏', topic: '照片与分享', time: '14:08',
    title: '和陈夏商量照片怎么分享',
    context: '陈夏刚修好周末的照片，准备先让你挑选，再决定分享哪些。',
    messages: [
      { time: '周五 13:40', text: '周末那组照片修好了！光线比我想的还好。' },
      { self: true, text: '太好了，辛苦你。我很喜欢靠窗那几张。' },
      { text: '我也喜欢，选了六张，等会儿发你看看。' },
      { self: true, text: '好呀。有两张我好像眨眼了，可以先帮我挑掉。' },
      { text: '哈哈我避开了。还有一张你在低头看书，我想放到摄影小组里交流，可以吗？' },
      { self: true, text: '可以先让我看看是哪一张吗？' },
      { text: '当然，你挑过以后我再发。你不想公开的话我就自己留着。' },
      { self: true, text: '谢谢，先发我看看吧。' },
      { text: '发你啦。你选好告诉我，留一两张你喜欢的就行，其他我不放出去。' },
    ],
    analyses: [
      { message: 4, text: '她在分享照片之前先征求你的意见。可以直接表达自己的偏好，也可以先看图再决定，沿着她提出的确认步骤继续聊。', sources: [3, 4],
        suggestions: ['先发我看看吧，如果我也喜欢那张就可以。', '谢谢先问我！这次我想留着自己看，就先不公开啦。', '我先挑一张可以公开的给你，其他先替我留着。'] },
      { message: 8, text: '她接受了先给你挑选的安排，也明确表示只分享你同意的照片。可以告诉她你选了哪几张，并说清分享范围。', sources: [6, 7, 8],
        suggestions: ['我喜欢靠窗那张，可以放摄影小组。其他几张先替我留着，谢谢啦。', '我先慢慢挑，今晚告诉你选哪张。辛苦你修图了！', '这次想都留着自己看，就先不公开了。照片修得很好，谢谢你。'] },
    ],
    questions: [
      { text: '不想公开照片怎么说？', answer: ['她已经说过不想公开也没关系，可以直接说明自己的选择，再谢谢她先确认。'], quote: '谢谢你先问我。这组我想留着自己看，就先不公开啦。' },
      { text: '想夸她拍得好，怎么具体一点？', answer: ['你前面提到了靠窗的光线，可以接着说自己喜欢画面里的哪个细节，让感谢落在具体照片上。'], quote: '靠窗那张我很喜欢，光线很柔和，低头看书的样子也很自然。谢谢你把那个瞬间拍下来。' },
      { text: '我还没时间选，怎么回？', answer: ['给一个你能做到的时间就够了。她说可以慢慢挑，你可以先告诉她已经收到，再约定什么时候反馈。'], quote: '收到了！我今晚仔细看看，选好告诉你，先别急着发。' },
      { text: '怎样说清楚分享范围？', answer: ['把允许的照片和允许的地方说具体，方便她按你的意思操作。'], quote: '靠窗那张可以放摄影小组，其他几张先不公开。发之前给我看一下配文就好。' },
    ],
  },
];

// Additional fictional contacts fill the desktop list without using any account data.
for (const [name,time,topic,ask,answer,follow,gist,replies] of [
  ['小满','12:16','日出','上次海边看日出的照片洗出来了。','有我穿蓝外套那张吗？','有呀，下次一起去看日出，我把照片带给你。','小满想再约一次日出。',['好呀，我来查日出时间！','下个周末你有空吗？','太好了，照片先帮我收着。']],
  ['方远','昨天','烘焙','我最近在学做面包。','你最喜欢做什么口味？','海盐卷！周末打算试试，你来尝尝吗？','方远想邀请你试吃新做的海盐卷。',['想吃，周六可以吗？','听起来好香！我带点咖啡。','这周不在，下次一定去。']],
  ['叶子','周二','书单','上次说的科幻小说，你还记得书名吗？','记得，我刚发到读书群啦。','收到，谢谢！下个月读书会也来吧？','叶子邀请你一起参加读书会。',['好啊，定在哪天？','如果不出差我就来。','行，我把读书笔记带上。']],
  ['陈一','周一','骑行','周末的骑行路线我整理出来了。','这次还去灯塔吗？','去，我们在海边书店碰面怎么样？','陈一在和你确认骑行集合点。',['好，书店门口见！','行，几点到方便？','我从北门过去，到了联系。']]
]) {
  conversations.push({name,time,topic,title:'和'+name+'聊'+topic,context:gist,
    messages:[{time,text:ask},{self:true,text:answer},{text:follow}],
    analyses:[{message:2,text:gist,sources:[0,2],suggestions:replies}],
    questions:[{text:'对方想说什么？', answer:[gist]},{text:'可以怎么回？',answer:['先回应对方最后一句话。'],quote:replies[0]}]});
}
const byId=id=>document.getElementById(id);
const messages=byId('messages'), sessionList=byId('session-list'), draft=byId('draft');
const assistantToggle=byId('assistant-toggle'), assistant=byId('assistant'), assistantLog=byId('assistant-log');
const assistantQuestions=byId('assistant-questions'), assistantPrompt=byId('assistant-prompt');
const descriptions=['林沐在确认周六散步的安排。','苏禾负责买票，想请你选家餐厅。','周屿想请你帮忙看一下方案。','陈夏在确认哪些照片可以分享。'];
const planLabels=[['确认时间','轻松回应','留点余地'],['商量晚餐','接下分工','确认安排'],['直接答应','约定时间','确认重点'],['选照片','表达感谢','说明偏好']];
const states=conversations.map((c,i)=>({
  analysis:true,suggestions:true,plan:0,collapsed:false,draft:'',question:0,turns:[],
  unread: i===1 ? 2 : i===5 ? 1 : 0, pending:[0,2,5,7].includes(i)
}));
let active=0,group='all';
const current=()=>conversations[active], currentState=()=>states[active];
function node(tag,cls,text){
  const n=document.createElement(tag);
  if(cls)n.className=cls;if(text)n.textContent=text;
  return n;
}
function action(cls,label,fn) {
  const b=node('button',cls,label);b.type='button';b.addEventListener('click',fn);return b;
}
function avatar(letter,cls) {
  const frame=node('span','avatar-frame '+cls);
  frame.append(node('span','avatar-fallback',letter));frame.setAttribute('aria-hidden','true');return frame;
}
function feedback(label){
  byId('draft-status').textContent=label;
  clearTimeout(feedback.delay);
  feedback.delay=setTimeout(()=>byId('draft-status').textContent='演示数据 · 全部虚构',2200);
}
function renderDraft(){
  draft.value=currentState().draft;
  byId('draft-clear').hidden=!draft.value;
}
function useDraft(text){
  currentState().draft=text;renderDraft();draft.focus();feedback('已放入草稿');
}
function roundBlock(item,latest){
  const state=currentState(),chat=current();
  const root=node('div','message-round');
  const insight=node('div','message-round-insight');
  const card=node('details','message-analysis-details message-round-card');
  const summary=node('summary');
  let count=1;
  for(let j=item.message-1;j>=0&&!chat.messages[j].self;j--)count++;
  summary.append(node('span','message-round-card-title','本轮解读 · '+count+' 条消息'),node('span','message-round-card-hint'),
    node('span','message-round-gist',latest?(descriptions[active]||item.text):item.text.split('。')[0]+'。'));
  card.append(summary);
  if(summary.lastChild.textContent!==item.text)card.append(node('p','message-analysis-paragraph',item.text));
  const sources=node('details','message-analysis-details');
  sources.append(node('summary','','参考聊天原文'));
  item.sources.forEach(i=>{
    const m=chat.messages[i];
    sources.append(node('p','source-quote',(m.self?'我':chat.name)+'：'+m.text));
  });
  card.append(sources);insight.append(card);root.append(insight);insight.hidden=!state.analysis;
  const replies=node('div','message-round-replies');
  replies.hidden=!state.suggestions;
  let plan=latest?state.plan:0,collapsed=latest?state.collapsed:true;
  function paint(){
    replies.replaceChildren();replies.classList.toggle('is-collapsed',collapsed);
    if(collapsed){
      const open=action('message-analysis-action message-round-toggle','回复建议  ▸',()=>{
        collapsed=false;if(latest)state.collapsed=false;paint();
        replies.scrollIntoView({block:'nearest'});
      });
      replies.append(open);return;
    }
    const head=node('div','message-round-head');
    head.append(node('span','message-round-title','回复建议'),action('message-analysis-action message-round-collapse','收起',()=>{
      collapsed=true;if(latest)state.collapsed=true;paint();
    }));
    const tabs=node('div','message-round-tabs');tabs.setAttribute('role','group');tabs.setAttribute('aria-label','回复方案');
    const bubbles=node('div','message-round-bubbles message-analysis-candidate');
    const setPlan=i=>{
      plan=i;if(latest)state.plan=i;
      Array.from(tabs.children).forEach((b,j)=>b.setAttribute('aria-pressed',String(j===i)));
      bubbles.replaceChildren();
      for(const part of item.suggestions[i].split('\n')){
        const line=action('message-round-bubble',part,()=>useDraft(part));
        line.title='放入草稿';bubbles.append(line);
      }
    };
    const labels=(latest&&planLabels[active])||['直接回应','多聊一句','留点余地'];
    item.suggestions.forEach((_,i)=>tabs.append(action('message-round-tab',labels[i],()=>setPlan(i))));
    setPlan(plan);
    const tools=node('div','message-round-actions');
    tools.append(action('message-analysis-action','换个方案',()=>setPlan((plan+1)%item.suggestions.length)),
      action('message-analysis-action message-round-draft','放入草稿',()=>useDraft(item.suggestions[plan])));
    replies.append(head,tabs,bubbles,tools);
  }
  paint();root.append(replies);root.hidden=!state.analysis&&!state.suggestions;return root;
}
function renderMessages(){
  const chat=current();messages.replaceChildren();
  chat.messages.forEach((m,index)=>{
    if(m.time){const time=node('div','msg-time-row');time.append(node('span','msg-time',m.time));messages.append(time)}
    const row=node('div','msg-item '+(m.self?'outgoing':'incoming'));row.dataset.row=String(index);
    const body=node('div','msg-content-wrap');
    body.append(node('div','msg-bubble',m.text));
    row.append(avatar(m.self?'周':chat.name[0],'msg-avatar-frame'),body);
    const item=chat.analyses.find(a=>a.message===index);
    if(item) {row.classList.add('has-message-round');row.append(roundBlock(item,item===chat.analyses.at(-1)))}
    messages.append(row);
  });
  for(const key of ['analysis','suggestions']){
    const toggle=byId(key+'-toggle');
    toggle.setAttribute('aria-checked',String(currentState()[key]));toggle.classList.toggle('active',currentState()[key]);
  }
  messages.scrollTop=messages.scrollHeight;
}
for(const key of ['analysis','suggestions']){
  byId(key+'-toggle').addEventListener('click',()=>{
    const s=currentState();s[key]=!s[key];
    if(key==='suggestions'&&s[key])s.collapsed=false;
    renderMessages();
  });
}

function assistantTurn(question) {
  const user = node('div', 'advisor-msg user');
  user.append(node('p', 'advisor-bubble', question.text));
  const context = node('details', 'advisor-message-context');
  const summary = node('summary', 'advisor-context-toggle', '本轮上下文： @' + current().name + ' ⌄');
  const detail = node('div', 'advisor-context-details');
  detail.append(node('strong', 'advisor-context-contact-name', current().name),
    node('p', 'advisor-context-contact', '已提供 · 聊天记录、好友资料'),
    node('p', 'advisor-context-contact', current().context));
  context.append(summary, detail); user.append(context);
  const answer = node('div', 'advisor-msg assistant'), bubble = node('div', 'advisor-bubble');
  question.answer.forEach(paragraph => bubble.append(node('p', '', paragraph)));
  if (question.quote) bubble.append(node('blockquote', '', question.quote));
  answer.append(bubble);
  return [user, answer];
}
function renderAssistantLog() {
  const conversation = current(), state = currentState();
  if (!state.turns.length) {
    const welcome = node('div', 'assistant-welcome');
    welcome.append(node('strong', '', '聊聊和' + conversation.name + '的相处'),
      node('p', '', '选择一个问题，结合这段聊天一起想想。'));
    assistantLog.replaceChildren(welcome);
  } else {
    assistantLog.replaceChildren(...state.turns.flatMap(index => assistantTurn(conversation.questions[index])));
  }
  assistantLog.scrollTop = assistantLog.scrollHeight;
}
function selectQuestion(index) {
  currentState().question = index;
  assistantPrompt.value = current().questions[index].text;
  [...assistantQuestions.children].forEach((button, number) =>
    button.setAttribute('aria-pressed', String(index === number)));
  byId('assistant-hint').textContent = '选择预设问题后发送';
}
function renderAssistant() {
  byId('assistant-title').textContent = current().title;
  byId('assistant-context').replaceChildren(node('span', 'advisor-participant advisor-primary-contact', '@' + current().name));
  assistantQuestions.replaceChildren(...current().questions.map((question, index) =>
    action('assistant-question', question.text, () => selectQuestion(index))));
  selectQuestion(currentState().question);
  renderAssistantLog();
}
function openAssistant() {
  renderAssistant();
  assistant.showModal();
  assistantToggle.setAttribute('aria-expanded', 'true');
  byId('assistant-title').setAttribute('tabindex', '-1');
  byId('assistant-title').focus();
}
function sendQuestion() {
  const state = currentState();
  state.turns.push(state.question);
  if (state.turns.length > 8) state.turns.shift();
  renderAssistantLog();
  byId('assistant-hint').textContent = '已展示预先准备的演示回答';
}

assistant.addEventListener('close', () => {
  assistantToggle.setAttribute('aria-expanded', 'false');
  assistantToggle.focus();
});
byId('assistant-new').addEventListener('click', () => {
  currentState().turns = [];
  renderAssistantLog();
  selectQuestion(0);
});
byId('assistant-send').addEventListener('click', sendQuestion);
assistantPrompt.addEventListener('keydown', event => {
  if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    sendQuestion();
  }
});
const sessions=conversations.map((chat,i)=>{
  const b=action('session session-item','',()=>selectConversation(i));
  const wrap=node('span','session-avatar-wrap');
  wrap.append(avatar(chat.name[0],'session-avatar'));
  if(states[i].unread)wrap.append(node('span','session-unread-dot',String(states[i].unread)));
  const info=node('span','session-info'),top=node('span','session-top');
  const name=node('span','session-name',chat.name);
  if(i===0){name.append(node('span','pin-label','置顶'));b.classList.add('pinned')}
  top.append(name,node('span','session-time',chat.time));
  info.append(top,node('span','session-preview',chat.messages.at(-1).text));
  b.append(wrap,info);return b;
});
sessionList.append(...sessions);
const search=byId('session-search'),groupBtn=byId('btnSessionCategory'),choices=byId('categories');
function selectConversation(i){
  active=i;
  sessions.forEach((b,j)=>{b.classList.toggle('active',j===i);b.setAttribute('aria-pressed',String(i===j))});
  sessions[i].querySelector('.session-unread-dot')?.remove();
  byId('chat-title').textContent=current().name;byId('open-friend').hidden=i!==0;
  byId('emoji-menu').hidden=true;byId('emoji').setAttribute('aria-expanded','false');
  renderMessages();renderDraft();
}
function filter(){
  sessions.forEach((button,i)=>{
    const match=group==='all'||(group==='pending'?states[i].pending:i<4);
    button.hidden=!match||!conversations[i].name.includes(search.value.trim());
  });
  const first=sessions.findIndex(b=>!b.hidden);
  byId('session-empty').hidden=first!==-1;
  if(first!==-1&&sessions[active].hidden)selectConversation(first);
}
function menu(show){
  choices.hidden=!show;groupBtn.setAttribute('aria-expanded',String(show));
}
groupBtn.addEventListener('click',()=>menu(choices.hidden));
const categories=Array.from(choices.querySelectorAll('button'));
categories.forEach(item=>item.addEventListener('click',()=>{
  group=item.dataset.group;
  categories.forEach(b=>b.setAttribute('aria-pressed',String(b===item)));
  groupBtn.querySelector('span').textContent=item.textContent;
  menu(false);filter();groupBtn.focus();
}));
search.addEventListener('input',filter);
document.querySelectorAll('[data-open]').forEach(b=>b.addEventListener('click',()=>{
  parent.postMessage({type:'zhiji-demo-open',page:b.dataset.open},'*');
}));
byId('go-chat').addEventListener('click',()=>{search.value='';categories[0].click();selectConversation(0);search.focus()});
for(const id of ['assistant-toggle','go-advisor'])byId(id).addEventListener('click',openAssistant);
const chooser=byId('finder'),query=byId('find-text');
let listing=false;
function find(){
  const data=listing?conversations:current().messages;
  const out=byId('results');out.replaceChildren();
  data.forEach((entry,i)=>{
    const text=listing?entry.name:entry.text;
    if(!text.includes(query.value.trim()))return;
    const button=action('result','',()=>{
      chooser.close();
      if(listing){search.value='';categories[0].click();selectConversation(i);return}
      const row=messages.querySelector('[data-row="'+i+'"]');
      row.scrollIntoView({block:'center'});
      row.classList.add('mark');setTimeout(()=>row.classList.remove('mark'),1400);
    });
    button.append(node('span','',listing?entry.name:(entry.self?'周':current().name)),
      node('p','',listing?entry.messages.at(-1).text:text));
    out.append(button);
  });
  if(!out.children.length)out.append(node('p','not-found','没有匹配的结果'));
}
function list(select){listing=select;byId('finder-title').textContent=select?'选择会话':'聊天记录';query.value='';find();chooser.showModal()}
byId('picker').addEventListener('click',()=>list(true));
byId('history').addEventListener('click',()=>list(false));
byId('close-finder').addEventListener('click',()=>chooser.close());
query.addEventListener('input',find);
draft.addEventListener('input',()=>{currentState().draft=draft.value;byId('draft-clear').hidden=!draft.value});
draft.addEventListener('keydown',async e=>{
  if(e.key!=='Enter'||e.shiftKey||e.isComposing)return;
  e.preventDefault();if(!draft.value)return;
  draft.select();
  try {await navigator.clipboard.writeText(draft.value);feedback('已复制')}
  catch { feedback('已选中，请手动复制') }
});
byId('draft-clear').addEventListener('click',()=>useDraft(''));
const emoji=byId('emoji'),tray=byId('emoji-menu');
function showEmoji(visible){tray.hidden=!visible;emoji.setAttribute('aria-expanded',String(visible))}
emoji.addEventListener('click',()=>showEmoji(tray.hidden));
for(const icon of ['😊','😄','🤝','👍','☕','🌿','🎉','✨']){
  tray.append(action('emoji',icon,()=>{draft.setRangeText(icon,draft.selectionStart,draft.selectionEnd,'end');draft.dispatchEvent(new Event('input'));showEmoji(false);draft.focus()}));
}
document.addEventListener('click',e=>{
  if(!e.target.closest('.categories'))menu(false);
  if(!e.target.closest('#emoji,#emoji-menu'))showEmoji(false);
});
document.addEventListener('keydown',e=>{if(e.key==='Escape'){menu(false);showEmoji(false)}});
window.addEventListener('resize',()=>{messages.scrollTop=messages.scrollHeight});
selectConversation(0);
