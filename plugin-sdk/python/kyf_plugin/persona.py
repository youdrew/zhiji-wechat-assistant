"""Local analysis and conversation utilities.

Copyright 2026 Know Your Friends contributors. SPDX-License-Identifier: Apache-2.0"""

DIMENSIONS = (
    ("big5_o", "开放性", "低", "高", "对新想法、新体验、抽象或艺术话题的好奇（高），或偏好熟悉、具体、常规（低）"),
    ("big5_c", "尽责性", "低", "高", "守时、有计划、按约完成、有条理（高），或随性、拖延、临时变动（低）"),
    ("big5_e", "外向性", "低", "高", "主动发起聊天和聚会、热情、从社交中得到能量（高），或偏好独处、少发起、安静（低）"),
    ("big5_a", "宜人性", "低", "高", "体谅、合作、温和、信任他人（高），或直率批评、争辩、计较（低）"),
    ("big5_n", "情绪性", "低", "高", "焦虑、担忧、情绪起伏、容易受压力影响（高），或平稳、放松（低）"),
    ("att_anx", "依恋焦虑", "低", "高", "在亲近关系里担心被冷落、需要反复确认、对回应快慢敏感（高），或对关系有安全感（低）"),
    ("att_avo", "依恋回避", "低", "高", "回避亲密和依赖、不愿谈感受、主动拉开距离（高），或自在地亲近和依靠对方（低）"),
    ("pol_axis", "政治倾向", "进步", "保守", "对时事、社会政策等公共议题的立场：支持变革、平等与多元（进步），或维护传统、秩序与现状（保守）；不看个人生活选择"),
    ("pol_ext", "立场强度", "温和", "极端", "谈公共议题时的方式：非黑即白、绝对化、过度自信、贬斥不同意见（极端），或承认复杂、愿意听取异见（温和）"),
    ("pol_econ", "经济立场", "左派", "右派", "对财富与分配的明确观点：重平等、福利、国家投入或约束资本（左派），或重市场、效率、民营与低税（右派）"),
    ("pol_lib", "自由—威权", "自由", "威权", "对管制与强制的态度：支持个人选择、言论自由、多元开放（自由），或支持管制、等级、秩序与强制统一（威权）"),
    ("val_change", "求变—守成", "求变", "守成", "自己怎么生活：换城市、跳槽、尝鲜、说走就走（求变），或求稳、按部就班、不愿挪窝（守成）；不看对公共议题的立场"),
    ("val_self", "利己—利他", "利己", "利他", "看重成就、地位、享乐和个人利益（利己），或关心他人福祉、公平与自然（利他）"),
    ("moral_care", "关爱", "轻视", "重视", "评判对错时诉诸伤害与关怀"),
    ("moral_fair", "公平", "轻视", "重视", "评判对错时诉诸公平、平等、欺骗或按付出分配"),
    ("moral_loyal", "忠诚", "轻视", "重视", "评判对错时诉诸对家人、集体或群体的忠诚与背叛"),
    ("moral_auth", "权威", "轻视", "重视", "评判对错时诉诸尊重和服从长辈、权威与规矩"),
    ("moral_sanct", "圣洁", "轻视", "重视", "评判对错时诉诸纯洁、底线、恶心或神圣"),
    ("moral_liberty", "自由", "轻视", "重视", "评判对错时诉诸个人自由、反对强迫与控制"),
)
KEYS = tuple(key for key, *_rest in DIMENSIONS)
LABELS = {key: label for key, label, *_rest in DIMENSIONS}
POLES = {key: (low, high) for key, _label, low, high, _cue in DIMENSIONS}
GROUPS = {"personality": KEYS[:7], "values": KEYS[7:]}
ATTACHMENT_TYPES = ("安全型", "焦虑型", "回避型", "恐惧回避型", "焦虑回避型", "混乱型")
POLITICAL_SELF = ("进步", "保守", "中间")
SHRINK = 2


def cue_lines(dimensions=DIMENSIONS):
    """One prompt line per dimension: key, ends and what counts as evidence."""
    return "".join("- %s %s（%s—%s）：%s\n" % (key, label, low, high, cue) for key, label, low, high, cue in dimensions)


def type_cue_lines():
    return "".join("- %s %s（类型：%s）：%s\n" % (key, label, "、".join(types), cue)
                   for key, label, types, cue in TYPE_DIMENSIONS)


def compact_cues(dimensions=DIMENSIONS, detailed=False):
    """The same catalog in one line, for prompts that extract several domains at once."""
    groups = {}
    for key, label, low, high, _cue in dimensions:
        groups.setdefault((low, high), []).append(key + ("" if low in label else label) if detailed and not key.startswith("facet_") else key)
    return "；".join(" ".join(keys) + "(%s/%s)" % ends for ends, keys in groups.items()) + \
        "。pol_ext看谈公共议题是否非黑即白、贬斥异见，moral_*看评判对错诉诸的理由。"


def lean(key, value):
    """``"low"``, ``"high"``, ``"mixed"``, or ``None`` when the value names neither end."""
    low, high = ALL_POLES[key]
    if value == low:
        return "low"
    if value == high:
        return "high"
    if value in ("两者", "两者都有", "混合"):
        return "mixed"
    return None


def position(counts):
    """-1 (low end) … 1 (high end) from lean counts; ``None`` without evidence."""
    low, high, mixed = counts.get("low", 0), counts.get("high", 0), counts.get("mixed", 0)
    total = low + high + mixed
    return round((high - low) / (total + SHRINK), 3) if total else None


def political_self(text):
    """Normalise an explicit political self-placement to 进步 / 保守 / 中间."""
    if any(word in text for word in ("左", "自由派", "自由主义", "进步")):
        return "进步"
    if any(word in text for word in ("右", "保守", "传统派")):
        return "保守"
    if any(word in text for word in ("中间", "中立")):
        return "中间"
    return None


EXTENDED_DIMENSIONS = (
    ("cog_need", "认知需求", "低", "高", "愿意深究原理、琢磨复杂问题、享受想明白的过程（高），或满足于现成结论、懒得细想（低）"),
    ("cog_close", "认知闭合", "低", "高", "看日常信息处理：急着定论、受不了悬而未决（高），或愿意多等新信息再下结论（低）；公共议题表态看 pol_ext"),
    ("locus", "控制点", "内控", "外控", "把结果归于自己的选择和努力（内控），或归于运气、命、他人和环境（外控）"),
    ("reject_sens", "拒绝敏感性", "低", "高", "对被拒线索的反应：把已读不回、婉拒解读成嫌弃并耿耿于怀（高），或能坦然接受、不多想（低）；依恋焦虑是亲密关系内的担忧，此维看对具体被拒事件的反应"),
    ("self_constr", "自我建构", "独立", "互依", "描述自己时以个人偏好和特点为主（独立），或以关系和集体中的角色为主（互依）"),
    ("dialect", "辩证思维", "低", "高", "接受矛盾并存、从两面看问题、常说“但也”（高），或非此即彼、追求前后一致（低）；谈公共议题的绝对化看 pol_ext"),
    ("direct", "沟通直接性", "高语境", "低语境", "有话直说、把要求和想法讲明白（低语境），或含蓄暗示、靠对方领会（高语境）"),
    ("self_monitor", "自我监控", "低", "高", "按场合明显调整自我呈现、很在意别人怎么看（高），或言行前后一致、少看场合（低）；拿不准就不记"),
    ("moral_scope", "道德关怀范围", "窄", "宽", "道德关心的对象：只顾自己和亲近的人（窄），或延伸到陌生人、外群体、动物与后代（宽）；moral_* 看评判对错诉诸的理由，此维看对谁适用"),
    ("optimism", "气质性乐观", "悲观", "乐观", "对结果的预期：相信事情会顺利、坏事能过去（乐观），或先想到坏结果、预期不顺（悲观）；big5_n 测负性情绪的频率，此维测结果预期"),
    ("time_focus", "时间焦点", "当下", "未来", "安排生活的时间指向：做长期打算、为以后铺垫（未来），或活在当下、临到头再说（当下）"),
    ("time_past", "过去态度", "消极", "积极", "谈起过去的方式：后悔、怨怼、不愿提（消极），或怀念、感恩、坦然（积极）"),
    ("val_enh", "自我提升—自我超越", "自我提升", "自我超越", "人生追求的方向：看重成就、影响力、财富与享受（自我提升），或看重内心成长、意义与对亲近之人的责任（自我超越）；val_self 看人我之间的利害取舍，此维看自己的人生目标"),
    ("er_reappraise", "认知重评", "少用", "多用", "面对压力或挫折时换个角度重新理解事件；只记明确的重评过程，不把积极结果或强行乐观算作重评"),
    ("er_suppress", "表达抑制", "少用", "多用", "已有情绪体验时压住外在表达、不让人看出感受；不把平静、少发言或没有情绪当成抑制，也不作好坏评价"),
    ("need_auto_sat", "自主需要满足", "低", "高", "感到自己能选择并认同行动，而非只能被迫；只看明确体验或反复表达，不由独立行为反推"),
    ("need_auto_frus", "自主需要受挫", "低", "高", "感到被强迫、被控制、不能做自己或不认同当前行动；与自主不足分开记录"),
    ("need_comp_sat", "胜任需要满足", "低", "高", "感到自己有能力、能学会、能完成任务或应对挑战；不只按一次成功推断"),
    ("need_comp_frus", "胜任需要受挫", "低", "高", "感到无能、失败、学不会或无法应对；与单纯缺少成功体验分开记录"),
    ("need_rel_sat", "关系需要满足", "低", "高", "感到被理解、被关心、被接纳和有归属感；只看本人对关系的体验"),
    ("need_rel_frus", "关系需要受挫", "低", "高", "感到被排斥、被忽视、孤独或不被重要的人理解；与偶尔独处分开记录"),
    ("ppr_understand", "被理解感", "低", "高", "在这段具体关系中，对方是否理解自己的偏好、处境、想法和感受；必须标明关系与时期"),
    ("ppr_validate", "被认可感", "低", "高", "在这段具体关系中，自己的内在特点、选择和边界是否被尊重与接纳；必须标明关系与时期"),
    ("ppr_care", "被关心感", "低", "高", "在这段具体关系中，对方是否关心自己的需要、情绪和实际处境；必须标明关系与时期"),
    ("cap_ac", "主动建设性回应", "少用", "多用", "别人分享好消息时主动表现出兴趣、追问细节、分享兴奋；不把客套恭喜或被动回复算主动建设"),
    ("attrib_internal", "归因内部性", "外部", "内部", "对具体成败事件把原因归于自己、能力、努力或选择，还是归于他人、运气或环境；按事件记录，不推成全局人格"),
    ("attrib_stable", "归因稳定性", "暂时", "稳定", "对具体成败事件把原因看成长期不变，还是暂时可变；按事件记录，不把事件的客观持续时间误当主观归因"),
    ("attrib_global", "归因整体性", "局部", "整体", "对具体成败事件把原因看成只影响一方面，还是扩展到生活整体；按事件记录"),
    ("narr_agency", "叙事自主性", "弱", "强", "讲述经历时强调自己选择、行动、影响和克服困难的能力，还是强调被环境推着走；只分析本人叙述方式"),
    ("narr_communion", "叙事联结性", "弱", "强", "讲述经历时强调关系、亲密、归属、关爱或共同目标，还是缺少这些联结主题；不按社交多少推断"),
    ("narr_redemption", "救赎式叙事", "弱", "强", "讲述从负面经历走向成长、意义、修复或积极转变的完整过程；只记录明确叙述，不替当事人补出成长"),
    ("narr_contamination", "污染式叙事", "弱", "强", "讲述从良好走向恶化、失落、失控或遗憾收场的完整过程；只记录明确叙述，不作心理健康评价"),
    ("ipc_agency", "互动主导性", "顺从", "主导", "具体互动中主导话题、决定方向、坚持立场，还是跟随、退让或让对方决定；按关系与情境记录"),
    ("ipc_communion", "互动亲和性", "冷淡", "温暖", "具体互动中温和、关心、接纳与合作，还是疏远、敌视、冷漠或攻击；按关系与情境记录"),
)
TYPE_DIMENSIONS = (
    ("humor", "幽默风格", ("亲和型", "自强型", "攻击型", "自嘲型"),
     "对方怎么开玩笑：拉近距离、一起乐（亲和型），用幽默化解自己的处境（自强型），讽刺或贬损他人（攻击型），拿自己开涮、贬低自己（自嘲型）；value 写类型名，note 概括原话的用法"),
    ("conflict", "冲突处理", ("竞争", "合作", "妥协", "回避", "迁就"),
     "真实分歧或冲突中的做法：坚持己见、施加压力（竞争），摆事实、共同解决（合作），各让一步（妥协），岔开或拖着不谈（回避），优先顺从对方（迁就）；只记真实分歧，玩笑和斗嘴不算"),
)
FACET_DIMENSIONS = (
    ("facet_imagination", "想象力", "低", "高", "大五开放性细分：主动想象、构想新画面或新可能"),
    ("facet_art", "艺术兴趣", "低", "高", "大五开放性细分：对艺术、审美、音乐、文学或设计的兴趣与欣赏"),
    ("facet_feeling", "情绪体验", "低", "高", "大五开放性细分：关注并细腻体验自己的情绪，不把情绪起伏算进来"),
    ("facet_adventure", "冒险尝试", "低", "高", "大五开放性细分：愿意尝试新活动、新环境和新做法"),
    ("facet_intellect", "智识兴趣", "低", "高", "大五开放性细分：喜欢抽象思考、概念、理论和智识讨论"),
    ("facet_liberal", "价值开放", "低", "高", "大五开放性细分：愿意重新审视传统规则与既有做法，只按明确观点"),
    ("facet_efficacy", "自我效能", "低", "高", "大五尽责性细分：相信自己能完成事务并应对挑战"),
    ("facet_order", "条理秩序", "低", "高", "大五尽责性细分：物品、时间和任务安排是否有条理"),
    ("facet_duty", "责任担当", "低", "高", "大五尽责性细分：履行责任、遵守约定、认真完成该做的事"),
    ("facet_achieve", "成就追求", "低", "高", "大五尽责性细分：主动设定并追求目标、进步与成就"),
    ("facet_discipline", "自律坚持", "低", "高", "大五尽责性细分：抵抗分心、按计划和习惯持续行动"),
    ("facet_caution", "谨慎周全", "低", "高", "大五尽责性细分：行动前考虑后果、核对细节和风险"),
    ("facet_friendly", "友善待人", "低", "高", "大五外向性细分：主动友好、热情、让人感到容易接近"),
    ("facet_gregarious", "社交偏好", "低", "高", "大五外向性细分：喜欢并主动寻求人群和社交活动，不把被迫社交算入"),
    ("facet_assertive", "表达主张", "低", "高", "大五外向性细分：敢于表达立场、提出要求和影响对话方向"),
    ("facet_activity", "活动精力", "低", "高", "大五外向性细分：行动节奏快、精力充沛、同时推进多件事"),
    ("facet_excitement", "刺激寻求", "低", "高", "大五外向性细分：喜欢兴奋、热闹、刺激和强烈体验"),
    ("facet_cheerful", "愉悦热情", "低", "高", "大五外向性细分：经常表现愉快、热情和积极情绪，不把积极结果算入"),
    ("facet_trust", "信任他人", "低", "高", "大五宜人性细分：默认他人真诚可靠、愿意给予信任，保持具体情境"),
    ("facet_morality", "正直守规", "低", "高", "大五宜人性细分：坦诚、守规矩、不欺骗或利用他人"),
    ("facet_altruism", "利他助人", "低", "高", "大五宜人性细分：主动关心并帮助有需要的人"),
    ("facet_cooperate", "合作体谅", "低", "高", "大五宜人性细分：愿意合作、换位思考、避免与人对抗"),
    ("facet_modesty", "谦逊低调", "低", "高", "大五宜人性细分：不夸大自己、不追求特权或成为中心"),
    ("facet_sympathy", "同情关怀", "低", "高", "大五宜人性细分：对他人的痛苦、困境和感受产生同情与关怀"),
    ("facet_anxiety", "焦虑担忧", "低", "高", "大五情绪性细分：容易担心、紧张、预想坏结果；与客观风险分开"),
    ("facet_anger", "易怒激动", "低", "高", "大五情绪性细分：容易被惹恼、发怒或情绪激动，不把一次争执定型"),
    ("facet_depress", "低落倾向", "低", "高", "大五情绪性细分：容易情绪低落、沮丧或缺少兴致，不作临床诊断"),
    ("facet_selfcon", "社交拘谨", "低", "高", "大五情绪性细分：在社交中容易尴尬、不自在或担心被评价"),
    ("facet_impulse", "冲动放纵", "低", "高", "大五情绪性细分：难以抵抗即时欲望、冲动或过度享受"),
    ("facet_vulnerable", "压力脆弱", "低", "高", "大五情绪性细分：压力下容易慌乱、崩溃或难以应对"),
)
EXTENDED_KEYS = tuple(key for key, *_rest in EXTENDED_DIMENSIONS)
TYPE_KEYS = tuple(key for key, *_rest in TYPE_DIMENSIONS)
FACET_KEYS = tuple(key for key, *_rest in FACET_DIMENSIONS)
TYPES = {key: types for key, _label, types, _cue in TYPE_DIMENSIONS}
EXTENDED_POLES = {key: (low, high) for key, _label, low, high, _cue in EXTENDED_DIMENSIONS}
FACET_POLES = {key: (low, high) for key, _label, low, high, _cue in FACET_DIMENSIONS}
ALL_POLES = {**POLES, **EXTENDED_POLES, **FACET_POLES}
SELF_DIMENSIONS = DIMENSIONS + EXTENDED_DIMENSIONS + FACET_DIMENSIONS
SELF_KEYS = tuple(key for key, *_rest in SELF_DIMENSIONS)

_GOLD = "Goldberg (1990) JPSP, 59, 1216–1229"
_PETERS = "Peters, Cerf & Matz (2024) OSF 预印本, 10.31219/osf.io/apc5g"
_BIG5 = (_GOLD, _PETERS)
_ATT = ("Fraley, Waller & Brennan (2000) JPSP, 78, 350–365",
        "Bartholomew & Horowitz (1991) JPSP, 61, 226–244")
_POL = ("Pan & Xu (2018) Journal of Politics, 80, 254–273",)
_MORAL = ("Graham et al. (2013) Advances in Experimental Social Psychology, 47, 55–130",
          "Graham et al. (2009) JPSP, 96, 1029–1046",
          "Atari et al. (2023) JPSP, 125, 1157–1188")
SOURCES = {
    "big5_o": _BIG5, "big5_c": _BIG5, "big5_e": _BIG5, "big5_a": _BIG5, "big5_n": _BIG5,
    "att_anx": _ATT, "att_avo": _ATT,
    "pol_axis": _POL, "pol_econ": _POL, "pol_lib": _POL,
    "pol_ext": ("van Prooijen & Krouwel (2019) Current Directions in Psychological Science, 28, 159–163",),
    "val_change": ("Schwartz (1992) Advances in Experimental Social Psychology, 25, 1–65",),
    "val_self": ("Schwartz (1992) Advances in Experimental Social Psychology, 25, 1–65",),
    "val_enh": ("Schwartz (1992) Advances in Experimental Social Psychology, 25, 1–65",),
    "moral_care": _MORAL, "moral_fair": _MORAL, "moral_loyal": _MORAL, "moral_auth": _MORAL,
    "moral_sanct": _MORAL, "moral_liberty": _MORAL,
    "self_mbti": ("McCrae & Costa (1989) JPSP, 57, 17–40",),
    "self_attachment": _ATT,
    "self_politics": _POL,
    "cog_need": ("Cacioppo & Petty (1982) JPSP, 42, 116–131",
                 "Cacioppo, Petty & Kao (1984) Journal of Personality Assessment, 48, 306–307"),
    "cog_close": ("Kruglanski & Webster (1996) Psychological Review, 103, 263–283",),
    "locus": ("Rotter (1966) Psychological Monographs, 80, 1–28",),
    "reject_sens": ("Downey & Feldman (1996) JPSP, 70, 1327–1343",),
    "self_constr": ("Markus & Kitayama (1991) Psychological Review, 98, 224–253",),
    "dialect": ("Peng & Nisbett (1999) American Psychologist, 54, 741–754",),
    "direct": ("Hall (1976) Beyond Culture. Anchor Books",),
    "self_monitor": ("Snyder (1974) JPSP, 30, 526–537",),
    "moral_scope": ("Crimston et al. (2016) JPSP, 111, 636–653",),
    "optimism": ("Scheier & Carver (1985) Health Psychology, 4, 219–247",),
    "time_focus": ("Zimbardo & Boyd (1999) JPSP, 77, 1271–1288",),
    "time_past": ("Zimbardo & Boyd (1999) JPSP, 77, 1271–1288",),
    "humor": ("Martin et al. (2003) Journal of Research in Personality, 37, 48–75",),
    "conflict": ("Thomas & Kilmann (1974) Thomas-Kilmann Conflict MODE Instrument. Xicom",
                 "Rahim (1983) Academy of Management Journal, 26, 436–448"),
    "er_reappraise": ("Gross & John (2003) JPSP, 84, 348–362",),
    "er_suppress": ("Gross & John (2003) JPSP, 84, 348–362", "Ford & Mauss (2015) Current Opinion in Psychology, 3, 1–5"),
    "need_auto_sat": ("Chen et al. (2015) Motivation and Emotion, 39, 216–236",),
    "need_auto_frus": ("Chen et al. (2015) Motivation and Emotion, 39, 216–236",),
    "need_comp_sat": ("Chen et al. (2015) Motivation and Emotion, 39, 216–236",),
    "need_comp_frus": ("Chen et al. (2015) Motivation and Emotion, 39, 216–236",),
    "need_rel_sat": ("Chen et al. (2015) Motivation and Emotion, 39, 216–236",),
    "need_rel_frus": ("Chen et al. (2015) Motivation and Emotion, 39, 216–236",),
    "ppr_understand": ("Reis et al. (2017) The Sourcebook of Listening Research, 516–521", "Zhou et al. (2022) BMC Psychology, 10, 155"),
    "ppr_validate": ("Reis et al. (2017) The Sourcebook of Listening Research, 516–521", "Zhou et al. (2022) BMC Psychology, 10, 155"),
    "ppr_care": ("Reis et al. (2017) The Sourcebook of Listening Research, 516–521", "Zhou et al. (2022) BMC Psychology, 10, 155"),
    "cap_ac": ("Gable et al. (2004) JPSP, 87, 228–245",),
    "attrib_internal": ("Peterson & Seligman (1984) Psychological Review, 91, 347–374",),
    "attrib_stable": ("Peterson & Seligman (1984) Psychological Review, 91, 347–374",),
    "attrib_global": ("Peterson & Seligman (1984) Psychological Review, 91, 347–374",),
    "narr_agency": ("McAdams & McLean (2013) Current Directions in Psychological Science, 22, 233–238",),
    "narr_communion": ("McAdams & McLean (2013) Current Directions in Psychological Science, 22, 233–238",),
    "narr_redemption": ("McAdams & McLean (2013) Current Directions in Psychological Science, 22, 233–238",),
    "narr_contamination": ("McAdams & McLean (2013) Current Directions in Psychological Science, 22, 233–238",),
    "ipc_agency": ("Markey & Markey (2009) Assessment, 16, 352–361",),
    "ipc_communion": ("Markey & Markey (2009) Assessment, 16, 352–361",),
}
SOURCES.update({key: ("Goldberg (1999) Personality Psychology in Europe, 7, 7–28",) for key in FACET_KEYS})
