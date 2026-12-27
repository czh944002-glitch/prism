#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""搜索意图与简/繁/日/英跨语言扩展。词典优先，可选并发 GTX 与意图改写。"""
from __future__ import annotations

import concurrent.futures
import json
import re
import sys

sys.dont_write_bytecode = True

import threading
import time
import unicodedata

CJK_RE = re.compile(r"[\u4e00-\u9fff]")
KANA_RE = re.compile(r"[\u3040-\u30ff]")
JAV_CODE_RE = re.compile(
    r"(?<![a-z0-9@])(?!(?:part|vol|ep|scene|hd|uhd|full|top|video|vr|mp|ff|rule|page|post|id|album|watch)[-_ ]?\d)"
    r"(?:FC2[-_\s]?(?:PPV[-_\s]?)?\d{5,8}|[a-z]{2,6}[-_\s]?\d{2,6}|"
    r"\d{6}[-_]\d{2,3})(?![a-z0-9])",
    re.I | re.ASCII,
)


def normalize_code(code: str) -> str:
    compact = re.sub(r"[-_\s]", "", code).upper()
    fc = re.fullmatch(r"FC2(?:PPV)?(\d{5,8})", compact)
    if fc:
        return "FC2" + str(int(fc[1]))
    return re.sub(r"^([A-Z]+)0+(?=\d)", r"\1", compact)


# --------------------------------------------------------------------------- #
# 轻量级简→繁转换（零第三方依赖；多字词优先避免“明里/皇后”等误转）
# --------------------------------------------------------------------------- #
_SC_TO_TC_PHRASES: tuple[tuple[str, str], ...] = (
    ("女仆", "女僕"),
    ("后入", "後入"),
    ("后宫", "後宮"),
    ("后面", "後面"),
    ("里面", "裡面"),
    ("里番", "裏番"),
    ("台湾", "台灣"),
    ("短发", "短髮"),
    ("长发", "長髮"),
    ("黑发", "黑髮"),
    ("金发", "金髮"),
    ("白发", "白髮"),
    ("银发", "銀髮"),
    ("双马尾", "雙馬尾"),
    ("头发", "頭髮"),
    ("发情", "發情"),
    ("首发", "首發"),
    ("开发", "開發"),
    ("发现", "發現"),
    ("复古", "復古"),
    ("复归", "復歸"),
    ("干妈", "乾媽"),
    ("干妹妹", "乾妹妹"),
)

_SC_TO_TC_PAIRS = (
    "丝絲袜襪无無码碼痴癡汉漢师師护護产產国國湾灣韩韓欧歐动動触觸绑綁调調伪偽写寫"
    "温溫轨軌亚亞咏詠桥橋泽澤枫楓华華结結筱篠优優樱櫻凉涼梦夢爱愛恋戀绘繪纱紗绫綾"
    "绪緒响響遥遙阳陽岚嵐铃鈴雏雛鹤鶴静靜树樹莲蓮圣聖丽麗欢歡乐樂极極绝絕顶頂级級"
    "实實录錄视視频頻资資选選独獨满滿湿濕荡蕩骚騷萝蘿娇嬌诱誘伦倫妇婦妈媽邻鄰药藥"
    "奸姦强強颜顏喷噴骑騎翘翹贫貧丰豐长長裤褲装裝渔漁网網镜鏡医醫学學园園书書馆館"
    "车車电電铁鐵汤湯间間办辦职職场場总總员員务務运運竞競练練剧劇辑輯蓝藍画畫游遊"
    "戏戲坏壞区區档檔线線胜勝鸣鳴将將军軍宁寧时時猫貓银銀钢鋼钻鑽宝寶贝貝酱醬软軟"
    "涩澀咸鹹鲜鮮艳豔乱亂断斷继繼义義亲親属屬儿兒礼禮怀懷挤擠进進来來开開关關门門"
    "帘簾单單窝窩头頭脸臉颈頸脚腳肤膚体體泪淚声聲势勢换換轮輪战戰双雙飞飛对對绳繩"
    "链鏈铐銬蜡蠟烛燭润潤险險经經驗验证證纪紀别別专專题題划劃厂廠号號隐隱约約赚賺"
    "钱錢债債偿償卖賣买買还還贵貴穷窮贱賤耻恥骂罵骗騙胁脅挟挾变變态態气氣质質惊驚"
    "传傳旧舊归歸现現讪訕采採访訪惩懲罚罰奖獎励勵赛賽试試潜潛规規則则导導摄攝妆妝"
    "红紅订訂阅閱盘盤泄洩丑醜闻聞见見说說話话语語译譯压壓连連载載续續设設观觀异異"
    "兽獸灵靈恶惡机機斗鬥剑劍隶隸宠寵饲飼养養驯馴堕墮脑腦莱萊猪豬马馬龙龍鱼魚鸟鳥"
    "虫蟲东東叶葉横橫滨濱冲沖岛島冢塚冈岡广廣织織晓曉辉輝荣榮贤賢诚誠谦謙虚虛谨謹"
    "锦錦铭銘锐銳锋鋒镇鎮铜銅凤鳳鸾鸞鹏鵬鹰鷹莺鶯鸽鴿鸭鴨鹅鵝鸡雞鸥鷗鸦鴉鹊鵲鸿鴻"
    "龟龜齐齊斋齋齿齒龄齡郑鄭邓鄧卢盧苏蘇陆陸韦韋邹鄒顾顧赖賴严嚴费費项項兰蘭苍蒼"
    "泷瀧濑瀨弥彌浅淺渊淵滩灘洁潔沟溝没沒沧滄浑渾浓濃涂塗涨漲渐漸渗滲溃潰溅濺滚滾"
    "滤濾滥濫坠墜墙牆块塊坚堅坛壇处處备備够夠夹夾夺奪奋奮奥奧妩嫵娱娛娴嫻婴嬰婶嬸"
    "孙孫审審宪憲宽寬宾賓寝寢寻尋尔爾尘塵尝嘗尽盡层層岁歲岭嶺峡峽巅巔帅帥帐帳带帶"
    "帮幫币幣庄莊庆慶库庫应應废廢弃棄弹彈当當彻徹径徑从從忆憶忧憂怜憐恼惱悦悅悬懸"
    "惧懼惨慘惭慚惯慣愿願懒懶户戶执執扩擴扫掃扬揚扰擾抚撫报報拟擬拥擁拦攔择擇挂掛"
    "挡擋挣掙挥揮损損捡撿据據搅攪携攜摆擺摇搖摊攤撑撐击擊担擔敌敵敛斂数數显顯晒曬"
    "晕暈暂暫术術杀殺杂雜权權条條杨楊杰傑构構枣棗枪槍栏欄栖棲样樣检檢楼樓残殘毁毀"
    "灭滅灯燈灾災灿燦炉爐点點烂爛烦煩烧燒热熱爷爺牵牽牺犧状狀犹猶狭狹狮獅狱獄猎獵"
    "献獻环環琐瑣瑶瑤畅暢疗療疯瘋痒癢瘾癮皱皺监監盖蓋盗盜睁睜瞒瞞矿礦砖磚确確祸禍"
    "禅禪种種称稱积積稳穩窃竊笔筆筛篩筹籌签簽简簡篮籃紧緊纠糾纤纖纯純纲綱纳納纵縱"
    "纷紛纸紙纹紋纺紡纽紐组組绅紳细細终終绊絆绍紹绒絨绕繞给給统統绩績维維绵綿综綜"
    "绽綻绿綠缀綴缓緩编編缘緣缚縛缝縫缠纏缩縮罗羅罢罷羡羨联聯聪聰肠腸肾腎肿腫胀脹"
    "胆膽胶膠脉脈脏髒脱脫腾騰舰艦艰艱艺藝节節芦蘆苹蘋荐薦获獲莹瑩营營萧蕭萨薩蒋蔣"
    "蔷薔虑慮虽雖虾蝦蚁蟻蛮蠻补補衬襯袭襲觉覺誉譽计計认認讨討让讓训訓议議讯訊记記"
    "讲講许許论論讽諷评評识識诈詐诉訴诊診词詞诗詩诞誕诡詭询詢详詳误誤请請诸諸诺諾"
    "读讀课課谁誰谅諒谈談谊誼谋謀谎謊谐諧谜謎谢謝谱譜贞貞负負贡貢财財责責败敗账賬"
    "货貨贩販贪貪贬貶购購贯貫贴貼贷貸贸貿贺賀贼賊贿賄赃贓赔賠赞讚赠贈赢贏赵趙赶趕"
    "趋趨跃躍迹跡践踐踪蹤躯軀转轉轻輕较較辅輔辆輛辈輩输輸辩辯辞辭边邊辽遼达達迁遷"
    "过過迈邁这這远遠违違迟遲逊遜递遞逻邏遗遺邮郵释釋鉴鑒针針钉釘钓釣钟鐘钥鑰钩鉤"
    "钮鈕钳鉗铅鉛销銷锁鎖锅鍋错錯键鍵锤錘闪閃闭閉问問闯闖闲閒闷悶闹鬧阁閣阔闊队隊"
    "阴陰阵陣阶階际際陈陳随隨难難雾霧顿頓颁頒颂頌预預领領颇頗颗顆额額颠顛颤顫风風"
    "飘飄饥飢饭飯饮飲饰飾饱飽饺餃饼餅饿餓馋饞驰馳驱驅驶駛驻駐驾駕骄驕骆駱骇駭骤驟"
    "鲁魯鲸鯨麦麥黄黃内內净淨减減凑湊凛凜凭憑凯凱刘劉刚剛创創删刪剂劑劝勸劲勁劳勞"
    "勋勳协協卫衛却卻厅廳历歷厉厲厌厭厕廁厢廂厦廈厨廚县縣参參叠疊叹嘆叽嘰吓嚇吕呂"
    "吗嗎吨噸听聽启啟吴吳呐吶呕嘔呛嗆呜嗚哑啞哒噠哔嗶哗嘩哟喲唤喚唠嘮啸嘯啧嘖啬嗇"
    "啮嚙嘘噓嘱囑嚣囂团團围圍图圖圆圓坝壩坟墳垒壘垦墾垫墊"
)

_SC_MAP: dict[str, str] = {}
for _i in range(0, len(_SC_TO_TC_PAIRS) - 1, 2):
    _sc_c, _tc_c = _SC_TO_TC_PAIRS[_i], _SC_TO_TC_PAIRS[_i + 1]
    if _sc_c not in _SC_MAP and _sc_c != _tc_c:
        _SC_MAP[_sc_c] = _tc_c
_SC_TO_TC_TABLE = str.maketrans(_SC_MAP)


def to_traditional(text: str) -> str:
    """轻量级简体→繁体转换（无外部依赖）。"""
    if not text or not CJK_RE.search(text):
        return text
    out = text
    for sc, tc in _SC_TO_TC_PHRASES:
        if sc in out:
            out = out.replace(sc, tc)
    return out.translate(_SC_TO_TC_TABLE)


# --------------------------------------------------------------------------- #
# 搜片高频词精准词典（中→英 / 中→日繁 / 女优中→日英）
# --------------------------------------------------------------------------- #
ZH_EN_DICT: dict[str, str] = {
    "福利姬": "cosplay model",
    "网黄": "adult creator",
    "纯欲": "innocent looking",
    "白月光": "first love",
    "私教": "personal trainer",
    "学姐": "upperclasswoman",
    "黑丝": "black stockings",
    "白丝": "white stockings",
    "肉丝": "nude pantyhose",
    "渔网袜": "fishnet stockings",
    "丝袜": "stockings",
    "连裤袜": "pantyhose",
    "过膝袜": "thigh highs",
    "女仆": "maid",
    "猫耳": "catgirl",
    "兔女郎": "bunny girl",
    "jk": "schoolgirl",
    "JK": "schoolgirl",
    "学生": "schoolgirl",
    "制服": "uniform",
    "水手服": "sailor uniform",
    "旗袍": "cheongsam",
    "和服": "kimono",
    "泳装": "swimsuit",
    "死库水": "school swimsuit",
    "比基尼": "bikini",
    "修女": "nun",
    "护士": "nurse",
    "空姐": "stewardess",
    "老师": "teacher",
    "女教师": "female teacher",
    "秘书": "secretary",
    "ol": "office lady",
    "OL": "office lady",
    "人妻": "milf housewife",
    "御姐": "mature woman",
    "熟女": "milf mature",
    "少妇": "milf",
    "巨乳": "big tits",
    "爆乳": "huge tits",
    "美乳": "perfect tits",
    "贫乳": "small tits",
    "美腿": "long legs",
    "美臀": "big ass",
    "翘臀": "big ass",
    "足交": "footjob",
    "乳交": "titjob",
    "口交": "blowjob",
    "深喉": "deepthroat",
    "内射": "creampie",
    "中出": "creampie",
    "颜射": "facial",
    "后入": "doggy style",
    "女上位": "cowgirl",
    "骑乘": "cowgirl",
    "自慰": "masturbation",
    "喷水": "squirt",
    "潮吹": "squirt",
    "高潮": "orgasm",
    "双飞": "threesome",
    "3p": "threesome",
    "3P": "threesome",
    "群p": "orgy",
    "群P": "orgy",
    "无码": "uncensored",
    "無碼": "uncensored",
    "有码": "censored",
    "中字": "chinese subtitle",
    "中文字幕": "chinese subtitle",
    "痴汉": "chikan",
    "出轨": "ntr cheating",
    "ntr": "ntr",
    "NTR": "ntr",
    "绿帽": "cuckold ntr",
    "不伦": "affair ntr",
    "痴女": "slut",
    "素人": "amateur",
    "搭讪": "pickup",
    "催眠": "hypnosis",
    "时间停止": "time stop",
    "未亡人": "widow",
    "女上司": "female boss",
    "上司": "boss",
    "部下": "subordinate",
    "下属": "subordinate",
    "后辈": "junior",
    "前辈": "senior",
    "出差": "business trip",
    "出差中": "business trip",
    "同住": "room sharing",
    "同房": "room sharing",
    "合住": "room sharing",
    "相部屋": "room sharing",
    "嫂子": "sister in law",
    "大嫂": "sister in law",
    "弟妹": "sister in law",
    "邻居": "neighbor",
    "隔壁": "next door",
    "喝醉": "drunk",
    "喝醉酒": "drunk",
    "醉酒": "drunk",
    "酒醉": "drunk",
    "微醺": "tipsy",
    "新婚": "newlywed",
    "新娘": "bride",
    "姐姐": "older sister",
    "亲姐": "older sister",
    "妹妹": "younger sister",
    "岳母": "mother in law",
    "丈母娘": "mother in law",
    "继母": "stepmother",
    "妈妈": "mother",
    "公公": "father in law",
    "家教": "tutor",
    "家庭教师": "home tutor",
    "健身": "gym",
    "教练": "trainer",
    "酒店": "hotel",
    "宾馆": "hotel",
    "旅馆": "inn",
    "洗澡": "bath",
    "浴室": "bathroom",
    "下雨": "rain",
    "避雨": "rainstorm",
    "台风": "typhoon",
    "加班": "overtime",
    "末班车": "last train",
    "面试": "interview",
    "体检": "medical exam",
    "合租": "share house",
    "室友": "roommate",
    "青梅竹马": "childhood friend",
    "前女友": "ex girlfriend",
    "前男友": "ex boyfriend",
    "停电": "blackout",
    "秘密": "secret",
    "诱惑": "temptation",
    "勾引": "seduction",
    "惩罚": "punishment",
    "丈夫": "husband",
    "老公": "husband",
    "妻子": "wife",
    "老婆": "wife",
    "未婚夫": "fiance",
    "男友": "boyfriend",
    "男朋友": "boyfriend",
    "女友": "girlfriend",
    "女朋友": "girlfriend",
    "同学": "classmate",
    "同班": "classmate",
    "同学会": "class reunion",
    "表姐": "cousin",
    "表妹": "cousin",
    "家政": "housekeeper",
    "保姆": "housekeeper",
    "女医生": "female doctor",
    "医生": "doctor",
    "美容院": "esthetic",
    "推拿": "massage",
    "办公室": "office",
    "公司": "office",
    "学校": "school",
    "教室": "classroom",
    "图书馆": "library",
    "更衣室": "locker room",
    "游泳": "swimming pool",
    "独处": "alone together",
    "单独": "alone",
    "在家": "at home",
    "看家": "home alone",
    "偷看": "peeping",
    "偷窥": "peeping",
    "偷情": "affair",
    "通宵": "all night",
    "一整晚": "all night",
    "绝伦": "stamina",
    "敏感": "sensitive",
    "禁欲": "abstinence",
    "胁迫": "blackmail",
    "把柄": "blackmail",
    "借宿": "stay over",
    "过夜": "overnight",
    "睡觉": "sleep",
    "夜袭": "night crawl",
    "睡着": "asleep",
    "约会": "date",
    "旅行": "trip",
    "毕业": "graduation",
    "社团": "club",
    "便利店": "convenience store",
    "打工": "part time job",
    "兼职": "part time job",
    "房东": "landlord",
    "快递": "delivery",
    "维修": "repairman",
    "闺蜜": "best friend",
    "合宿": "training camp",
    "处男": "virgin",
    "童贞": "virgin",
    "丰满": "plump",
    "袭击": "assault",
    "射精": "cumshot",
    "电车": "train",
    "眼镜": "glasses",
    "辣妹": "gyaru",
    "黑皮": "tanned gyaru",
    "白虎": "shaved",
    "紧身衣": "bodysuit",
    "胶衣": "latex",
    "蕾丝": "lingerie",
    "内衣": "lingerie",
    "体操服": "gym uniform",
    "瑜伽": "yoga",
    "偷拍": "voyeur",
    "国产": "chinese",
    "國產": "chinese",
    "华语": "chinese",
    "大陆": "chinese",
    "网红": "influencer",
    "主播": "streamer",
    "私拍": "homemade",
    "自拍": "selfie",
    "角色扮演": "cosplay",
    "cos": "cosplay",
    "二次元": "anime",
    "动画": "animation",
    "金发": "blonde",
    "棕发": "brunette",
    "拉丁裔": "latina",
    "瑜伽教练": "yoga instructor",
    "办公室女郎": "office lady",
    "健身房": "gym",
    "会议室": "meeting room",
    "沙滩": "beach",
    "油压": "oil massage",
    "精油按摩": "oil massage",
    "按摩师": "masseuse",
    "吊带袜": "garter stockings",
    "长筒袜": "stockings",
    "皮衣": "leather",
    "包臀裙": "pencil skirt",
    "汉服": "hanfu",
    "台湾": "taiwanese",
    "日本": "japanese",
    "韩国": "korean",
    "欧美": "western",
    "动漫": "hentai anime",
    "里番": "hentai",
    "触手": "tentacle",
    "捆绑": "bondage",
    "调教": "bdsm",
    "伪娘": "femboy",
    "扶她": "futanari",
    "百合": "lesbian",
    "同人": "doujin",
    "写真": "gravure cosplay",
    "套图": "photobook",
    "反差": "double life",
    "反差婊": "double life",
    "露出": "flashing",
    "户外": "outdoor",
    "温泉": "onsen",
    "按摩": "massage",
    "原神": "genshin impact",
    "最终幻想": "final fantasy",
    "尼尔": "nier",
    "尼尔机械纪元": "nier automata",
    "艾达王": "ada wong",
    "萨姆斯": "samus",
    "劳拉": "lara croft",
    "守望先锋": "overwatch",
    "生化危机": "resident evil",
    "崩坏": "honkai",
    "崩铁": "honkai star rail",
    "星穹铁道": "honkai star rail",
    "绝区零": "zenless zone zero",
    "碧蓝档案": "blue archive",
    "蔚蓝档案": "blue archive",
    "碧蓝航线": "azur lane",
    "明日方舟": "arknights",
    "妮姬": "nikke",
    "胜利女神": "nikke",
    "鸣潮": "wuthering waves",
    "蕾姆": "rem",
    "雷电将军": "raiden shogun",
    "甘雨": "ganyu",
    "胡桃": "hu tao",
    "八重神子": "yae miko",
    "刻晴": "keqing",
    "芙宁娜": "furina",
    "申鹤": "shenhe",
    "蒂法": "tifa",
    "2b": "2b",
    "不知火舞": "mai shiranui",
    "春丽": "chun li",
    "初音": "hatsune miku",
    "时崎狂三": "kurumi tokisaki",
    "大阴蒂": "big clit",
    "阴蒂": "clit",
    "肛交": "anal",
    "爆菊": "anal",
    "巨根": "big cock",
    "大鸡巴": "big cock",
    "黑人": "bbc",
    "舔逼": "pussy licking",
    "口爆": "cum in mouth",
    "吞精": "cum swallow",
    "手交": "handjob",
    "打飞机": "handjob",
    "女同": "lesbian",
    "乳环": "nipple piercing",
    "阴环": "clit piercing",
    "乳头": "nipples",
    "大奶": "big tits",
    "大屁股": "big ass",
    "肥臀": "big ass",
    "丝足": "nylon feet",
    "美足": "feet",
    "足控": "foot fetish",
    "恋足": "foot fetish",
    "舔脚": "foot worship",
    "榨精": "milking",
    "魅魔": "succubus",
    "精灵": "elf",
    "肌肉女": "muscular woman",
    "双胞胎": "twins",
    "孕妇": "pregnant",
    "双马尾": "twintails",
    "高跟鞋": "high heels",
    "瑜伽裤": "yoga pants",
    "泡泡浴": "soapland",
    "女警": "policewoman",
    "恶堕": "corruption",
    "母狗": "submissive",
    "多p": "gangbang",
    "多P": "gangbang",
    "轮奸": "gangbang",
    "野外": "outdoor",
    "车震": "car sex",
    "脱肛": "anal prolapse",
    "肛脱": "anal prolapse",
    "扩肛": "anal stretching",
    "肛门扩张": "anal stretching",
    "扩张": "gaping",
    "大洞": "gaping",
    "肛门特写": "asshole closeup",
    "菊花特写": "asshole closeup",
    "蜜桃臀": "bubble butt",
    "大圆臀": "big bubble butt",
    "纹身": "tattoo",
    "刺青": "tattoo",
    "红发": "redhead",
    "拉丁": "latina",
    "巴西": "brazilian",
    "假阳具": "dildo",
    "假鸡巴": "dildo",
    "阳具": "dildo",
    "肛塞": "butt plug",
    "拉珠": "anal toys",
    "单人": "solo female",
    "拳交": "fisting",
    "肛门拳交": "anal fisting",
    "放尿": "pissing",
    "圣水": "pissing",
    "坐脸": "facesitting",
    "颜面骑乘": "facesitting",
    "舔肛": "rimming",
    "毒龙": "rimming",
    "多毛": "hairy",
    "毛逼": "hairy",
    "微胖": "bbw",
    "肉感": "chubby",
    "健身女": "fit girl",
    "双洞": "double penetration",
    "双插": "double penetration",
    "女王": "femdom",
    "女s": "femdom",
    "女S": "femdom",
    "脚趾": "toes",
}

# 额外英文同义候选（仅用于相关度打分，不污染海外站主搜索串）
ZH_EN_EXTRA: dict[str, list[str]] = {
    "黑丝": ["black pantyhose", "black tights", "black nylons", "black thigh highs"],
    "白丝": ["white pantyhose", "white tights", "white thigh highs"],
    "国产": ["china", "mainland chinese", "中国", "中國", "大陆", "大陸"],
    "欧美": ["european", "american"],
    "反差": ["fancha", "secret life"],
    "露出": ["exhibitionist", "exhibitionism"],
    "瑜伽裤": ["yoga leggings"],
    "足控": ["foot worship", "feet fetish"],
    "后入": ["doggystyle", "from behind"],
    "私教": ["fitness trainer", "personal coach"],
    "学姐": ["female senpai", "senior schoolmate"],
    "主播": ["camgirl", "webcam model"],
    "私拍": ["amateur", "home video"],
    "按摩": ["masseuse", "masseur"],
    "空姐": ["flight attendant"],
    "金发": ["blond"],
    "办公室": ["workplace"],
    "雷电将军": ["raiden ei", "raiden", "raidenshogun"],
    "原神": ["genshin", "genshinimpact"],
    "最终幻想": ["ff7", "ffvii", "ff vii", "ff 7", "final fantasy vii"],
    "尼尔": ["nier automata", "nierautomata"],
    "蒂法": ["tifa lockhart", "tifalockhart"],
    "动漫": ["anime", "hentai", "animation"],
    "丝袜": ["pantyhose", "tights"],
    "人妻": ["married woman", "wife", "housewife", "milf"],
    "温泉": ["hot spring", "hot springs"],
    "出轨": ["cheating", "affair", "cuckold"],
    "无码": ["reduce mosaic", "decensored"],
    "中字": ["chinese sub", "chinese subtitles"],
    "中文字幕": ["chinese sub", "chinese subtitles"],
    "痴汉": ["groper", "molest", "train"],
    "老师": ["sensei", "female teacher"],
    "学生": ["student", "jk"],
    "ol": ["ol", "office"],
    "OL": ["ol", "office"],
    "女上司": ["lady boss", "female supervisor", "boss lady"],
    "上司": ["boss", "supervisor", "manager"],
    "部下": ["junior", "subordinate", "coworker"],
    "下属": ["junior", "subordinate", "coworker"],
    "出差": ["business trip", "work trip"],
    "同住": ["share room", "shared room", "same room", "room sharing"],
    "同房": ["share room", "shared room", "same room", "room sharing"],
    "合住": ["share room", "shared room", "room sharing"],
    "相部屋": ["share room", "shared room", "same room", "room sharing"],
    "邻居": ["neighbour", "next door", "neighbor"],
    "隔壁": ["neighbor", "neighbour", "next door"],
    "喝醉": ["drunk", "intoxicated", "wasted"],
    "喝醉酒": ["drunk", "intoxicated"],
    "醉酒": ["drunk", "intoxicated"],
    "新婚": ["newlywed", "bride", "wife"],
    "姐姐": ["sister", "older sister", "big sister"],
    "妹妹": ["sister", "younger sister", "little sister"],
    "岳母": ["stepmom", "mother in law", "milf"],
    "丈母娘": ["stepmom", "mother in law", "milf"],
    "继母": ["stepmom", "stepmother"],
    "家教": ["private teacher", "tutor"],
    "家庭教师": ["tutor", "private teacher"],
    "健身": ["fitness", "workout", "gym"],
    "教练": ["coach", "instructor", "trainer"],
    "旅馆": ["hotel", "inn"],
    "洗澡": ["shower", "bathroom", "bath"],
    "浴室": ["bath", "shower", "bathroom"],
    "下雨": ["rainfall", "rainstorm", "rain"],
    "避雨": ["rain", "rainstorm", "shelter"],
    "加班": ["overtime", "office"],
    "体检": ["checkup", "physical exam", "medical"],
    "合租": ["roommate", "share house"],
    "诱惑": ["seduction", "seduce", "temptation"],
    "勾引": ["seduce", "temptation", "seduction"],
    "妻子": ["married woman", "housewife", "wife"],
    "老婆": ["married woman", "housewife", "wife"],
    "保姆": ["babysitter", "maid", "housekeeper"],
    "女医生": ["doctor", "female doctor"],
    "美容院": ["spa", "salon", "massage", "esthetic"],
    "偷看": ["voyeur", "peeping"],
    "偷窥": ["voyeur", "peeping"],
    "偷情": ["cheating", "ntr", "affair"],
    "通宵": ["until morning", "all night"],
    "过夜": ["stay over", "overnight"],
    "睡觉": ["sleeping", "sleep"],
    "大阴蒂": ["big clit", "huge clit", "large clit", "big clitoris", "large clitoris", "clitoris", "clit"],
    "阴蒂": ["clitoris", "clit"],
    "白虎": ["shaved pussy", "hairless pussy", "smooth pussy", "bald pussy"],
    "肛交": ["anal sex", "ass fuck", "buttfuck"],
    "舔逼": ["cunnilingus", "eating pussy", "pussy lick"],
    "巨根": ["big dick", "huge cock", "bbc"],
    "肌肉女": ["muscle girl", "muscular", "fitgirl"],
    "丝足": ["stockings feet", "pantyhose feet", "nylon footjob"],
    "脱肛": ["prolapse", "rosebud", "anal prolapse", "prolapse fuck"],
    "肛脱": ["prolapse", "rosebud", "anal prolapse"],
    "扩肛": ["anal stretching", "gaping", "gaping asshole", "anal gape", "stretch"],
    "肛门扩张": ["anal stretching", "gaping", "gaping asshole", "anal gape"],
    "扩张": ["gaping", "gape", "stretching", "stretched"],
    "大洞": ["gaping", "gape", "gaping asshole"],
    "蜜桃臀": ["bubble butt", "big bubble butt", "big ass", "round ass"],
    "假阳具": ["dildo", "riding dildo", "anal dildo", "toys"],
    "肛塞": ["butt plug", "anal plug", "anal toys"],
    "拳交": ["fisting", "fist", "anal fisting"],
    "放尿": ["pissing", "pee", "golden shower", "watersports"],
    "舔肛": ["rimming", "rimjob", "ass licking"],
    "多毛": ["hairy", "hairy pussy", "bush"],
    "双洞": ["dp", "double penetration", "double stuffed"],
    "睡着": ["sleeping", "asleep"],
}

# 中→日高频媒体题材与二次元词典（首项为最常用的日文检索主词）
ZH_JA_DICT: dict[str, list[str]] = {
    "黑丝": ["黒スト", "黒タイツ", "黒パンスト"],
    "最终幻想": ["ファイナルファンタジー"],
    "尼尔": ["ニーア"],
    "动画": ["アニメ", "アニメーション"],
    "角色扮演": ["コスプレ"],
    "国产": ["中国産", "中国人"],
    "欧美": ["欧米"],
    "精油按摩": ["オイルマッサージ"],
    "吊带袜": ["ガーターストッキング"],
    "健身房": ["ジム"],
    "私教": ["パーソナルトレーナー", "専属トレーナー"],
    "学姐": ["女先輩", "女子の先輩"],
    "纯欲": ["清楚系"],
    "网黄": ["裏垢女子"],
    "白月光": ["初恋の人"],
    "足控": ["足フェチ"],
    "白丝": ["白スト", "白タイツ", "ニーハイ"],
    "肉丝": ["パンスト", "肌色ストッキング", "ストッキング"],
    "渔网袜": ["網タイツ", "ガーター"],
    "丝袜": ["ストッキング", "パンスト", "タイツ"],
    "连裤袜": ["パンスト", "タイツ"],
    "过膝袜": ["ニーハイ", "絶対領域"],
    "女仆": ["メイド", "メイド服", "家政婦"],
    "猫耳": ["猫耳", "ネコミミ"],
    "兔女郎": ["バニーガール", "バニー"],
    "制服": ["制服", "JK", "女子校生"],
    "jk": ["JK", "女子校生", "制服"],
    "JK": ["JK", "女子校生", "制服"],
    "学生": ["女子校生", "JK", "学生"],
    "水手服": ["セーラー服", "制服"],
    "旗袍": ["チャイナドレス", "チャイナ"],
    "和服": ["和服", "着物", "浴衣"],
    "泳装": ["水着", "競泳水着"],
    "死库水": ["スク水", "スクール水着"],
    "比基尼": ["ビキニ", "水着"],
    "修女": ["シスター", "修道女"],
    "护士": ["ナース", "看護婦", "看護師"],
    "空姐": ["CA", "スチュワーデス", "キャビンアテンダント"],
    "老师": ["女教師", "教師", "先生"],
    "女教师": ["女教師", "教師"],
    "秘书": ["秘書"],
    "ol": ["OL", "オフィスレディ", "スーツ"],
    "OL": ["OL", "オフィスレディ", "スーツ"],
    "人妻": ["人妻", "熟女", "若妻", "主婦"],
    "熟女": ["熟女", "人妻", "美魔女"],
    "少妇": ["若妻", "人妻", "熟女"],
    "御姐": ["お姉さん", "痴女"],
    "巨乳": ["巨乳", "爆乳", "美巨乳"],
    "爆乳": ["爆乳", "超乳", "巨乳"],
    "美乳": ["美乳", "巨乳"],
    "贫乳": ["貧乳", "ちっぱい", "微乳"],
    "美腿": ["美脚", "脚フェチ"],
    "美臀": ["美尻", "巨尻", "デカ尻"],
    "翘臀": ["美尻", "巨尻", "デカ尻"],
    "无码": ["無修正", "無碼"],
    "無碼": ["無修正", "無碼"],
    "有码": ["有碼"],
    "中字": ["中文字幕", "中国語字幕", "中字"],
    "中文字幕": ["中文字幕", "中国語字幕", "中字"],
    "痴汉": ["痴漢", "電車痴漢"],
    "按摩": ["マッサージ", "エステ", "オイルマッサージ"],
    "温泉": ["温泉", "混浴", "温泉旅行"],
    "出轨": ["寝取られ", "NTR", "不倫", "浮気"],
    "ntr": ["NTR", "寝取られ", "不倫", "ネトラレ"],
    "NTR": ["NTR", "寝取られ", "不倫", "ネトラレ"],
    "绿帽": ["寝取られ", "NTR", "ネトラレ"],
    "不伦": ["不倫", "寝取られ", "NTR"],
    "痴女": ["痴女", "逆ナン"],
    "素人": ["素人", "ナンパ"],
    "搭讪": ["ナンパ", "素人"],
    "足交": ["足コキ", "足フェチ"],
    "乳交": ["パイズリ", "挟射"],
    "口交": ["フェラ", "フェラチオ", "イラマチオ"],
    "深喉": ["イラマチオ", "ディープスロート"],
    "内射": ["中出し", "生中出し"],
    "中出": ["中出し", "生中出し"],
    "颜射": ["顔射", "ぶっかけ"],
    "后入": ["バック", "後背位"],
    "女上位": ["騎乗位"],
    "骑乘": ["騎乗位"],
    "自慰": ["オナニー"],
    "喷水": ["潮吹き", "ハメ潮"],
    "潮吹": ["潮吹き", "ハメ潮"],
    "高潮": ["絶頂", "アクメ"],
    "双飞": ["3P", "ハーレム", "姉妹丼"],
    "3p": ["3P", "4P"],
    "3P": ["3P", "4P"],
    "群p": ["乱交", "大乱交", "4P"],
    "群P": ["乱交", "大乱交", "4P"],
    "捆绑": ["拘束", "緊縛", "SM"],
    "调教": ["調教", "SM", "奴隷"],
    "露出": ["露出", "野外"],
    "户外": ["野外", "露出"],
    "催眠": ["催眠", "洗脳"],
    "时间停止": ["時間停止", "時止め"],
    "未亡人": ["未亡人", "喪服"],
    "女上司": ["女上司", "女性上司"],
    "上司": ["上司", "女上司"],
    "部下": ["部下", "後輩"],
    "下属": ["部下", "後輩"],
    "后辈": ["後輩", "部下"],
    "前辈": ["先輩"],
    "出差": ["出張", "出張先"],
    "出差中": ["出張中", "出張先", "出張"],
    "同住": ["相部屋", "同棲", "同居"],
    "同房": ["相部屋"],
    "合住": ["相部屋", "同居"],
    "相部屋": ["相部屋"],
    "嫂子": ["義姉", "兄嫁"],
    "大嫂": ["義姉", "兄嫁"],
    "弟妹": ["義妹", "弟嫁"],
    "邻居": ["隣人", "隣の", "お隣"],
    "隔壁": ["隣人", "隣の", "隣室"],
    "喝醉": ["泥酔", "酔っ払い", "酔った", "酩酊"],
    "喝醉酒": ["泥酔", "酔っ払い", "酔った"],
    "醉酒": ["泥酔", "酔っ払い", "酩酊"],
    "酒醉": ["泥酔", "酔っ払い"],
    "微醺": ["ほろ酔い", "泥酔"],
    "新婚": ["新婚", "新妻", "若妻"],
    "新娘": ["花嫁", "新妻"],
    "姐姐": ["姉", "お姉ちゃん", "お姉さん", "義姉"],
    "亲姐": ["実姉", "姉"],
    "妹妹": ["妹", "義妹"],
    "岳母": ["義母", "母親"],
    "丈母娘": ["義母", "母親"],
    "继母": ["義母", "継母"],
    "妈妈": ["母", "母親", "お母さん", "義母"],
    "公公": ["義父"],
    "家教": ["家庭教師"],
    "家庭教师": ["家庭教師"],
    "健身": ["ジム", "パーソナルトレーナー", "フィットネス", "筋トレ"],
    "教练": ["パーソナルトレーナー", "トレーナー", "コーチ"],
    "酒店": ["ホテル", "ラブホ", "ビジネスホテル"],
    "宾馆": ["ホテル", "ラブホ"],
    "旅馆": ["旅館", "ホテル"],
    "洗澡": ["お風呂", "入浴", "シャワー", "混浴"],
    "浴室": ["お風呂", "バスルーム", "浴室", "シャワー"],
    "下雨": ["雨宿り", "大雨", "豪雨", "記録的豪雨"],
    "避雨": ["雨宿り", "大雨"],
    "台风": ["台風", "豪雨"],
    "加班": ["残業", "終電"],
    "末班车": ["終電", "終電逃し"],
    "面试": ["面接", "就活"],
    "体检": ["健康診断", "検診", "身体検査"],
    "合租": ["シェアハウス", "相部屋", "同居"],
    "室友": ["ルームメイト", "シェアハウス", "相部屋"],
    "青梅竹马": ["幼馴染", "幼なじみ"],
    "前女友": ["元カノ"],
    "前男友": ["元カレ"],
    "停电": ["停電"],
    "秘密": ["秘密", "内緒", "ヒミツ"],
    "诱惑": ["誘惑", "小悪魔"],
    "勾引": ["誘惑", "逆ナン"],
    "惩罚": ["お仕置き", "罰ゲーム", "制裁"],
    "丈夫": ["夫", "旦那"],
    "老公": ["旦那", "夫"],
    "妻子": ["妻", "奥さん", "人妻", "嫁"],
    "老婆": ["嫁", "妻", "奥さん", "人妻"],
    "未婚夫": ["婚約者", "彼氏"],
    "男友": ["彼氏"],
    "男朋友": ["彼氏"],
    "女友": ["彼女"],
    "女朋友": ["彼女"],
    "同学": ["同級生", "クラスメイト"],
    "同班": ["同級生", "クラスメイト"],
    "同学会": ["同窓会"],
    "表姐": ["いとこ", "従姉"],
    "表妹": ["いとこ", "従妹"],
    "家政": ["家政婦", "ハウスキーパー"],
    "保姆": ["家政婦", "ベビーシッター"],
    "女医生": ["女医", "医師"],
    "医生": ["医師", "医者", "女医"],
    "美容院": ["エステ", "サロン", "マッサージ"],
    "推拿": ["マッサージ", "整体", "エステ"],
    "办公室": ["オフィス", "社内", "会社"],
    "公司": ["会社", "社内", "オフィス"],
    "学校": ["学校", "学園", "教室"],
    "教室": ["教室", "学校"],
    "图书馆": ["図書館"],
    "更衣室": ["更衣室", "ロッカールーム"],
    "游泳": ["プール", "水泳", "競泳"],
    "独处": ["二人きり", "2人きり"],
    "单独": ["二人きり", "2人きり"],
    "在家": ["自宅", "お家", "留守番"],
    "看家": ["留守番"],
    "偷看": ["覗き", "のぞき", "盗撮"],
    "偷窥": ["覗き", "のぞき", "盗撮"],
    "偷情": ["不倫", "浮気", "寝取られ", "密会"],
    "通宵": ["朝まで", "一晩中"],
    "一整晚": ["朝まで", "一晩中"],
    "绝伦": ["絶倫"],
    "敏感": ["敏感", "感度"],
    "禁欲": ["禁欲"],
    "胁迫": ["脅迫", "弱み"],
    "把柄": ["弱み", "脅迫"],
    "借宿": ["お泊り", "泊まり", "居候"],
    "过夜": ["お泊り", "泊まり", "相部屋"],
    "睡觉": ["睡眠", "夜這い", "添い寝"],
    "夜袭": ["夜這い"],
    "睡着": ["睡眠", "寝落ち", "夜這い"],
    "约会": ["デート", "温泉旅行"],
    "旅行": ["旅行", "温泉旅行"],
    "毕业": ["卒業"],
    "社团": ["部活", "サークル"],
    "便利店": ["コンビニ"],
    "打工": ["バイト", "アルバイト"],
    "兼职": ["バイト", "アルバイト"],
    "房东": ["大家", "管理人"],
    "快递": ["宅配", "配達員"],
    "维修": ["修理", "業者"],
    "闺蜜": ["親友", "友達"],
    "合宿": ["合宿"],
    "处男": ["童貞"],
    "童贞": ["童貞"],
    "丰满": ["豊満", "ムチムチ"],
    "袭击": ["襲う", "夜這い"],
    "射精": ["射精", "中出し"],
    "电车": ["電車", "痴漢"],
    "眼镜": ["メガネ", "眼鏡"],
    "辣妹": ["ギャル", "黒ギャル"],
    "黑皮": ["黒ギャル", "ギャル", "日焼け"],
    "白虎": ["パイパン"],
    "紧身衣": ["ボディースーツ", "レオタード", "ラバー"],
    "胶衣": ["ラバー", "エナメル"],
    "蕾丝": ["ランジェリー", "下着"],
    "内衣": ["ランジェリー", "下着"],
    "体操服": ["体操服", "ブルマ"],
    "瑜伽": ["ヨガ", "レギンス"],
    "偷拍": ["盗撮", "隠し撮り"],
    "福利姬": ["コスプレ", "裏垢女子"],
    "反差": ["裏垢", "地味娘"],
    "写真": ["グラビア", "イメージビデオ"],
    "百合": ["レズ", "レズビアン"],
    "伪娘": ["男の娘", "ニューハーフ"],
    "扶她": ["ふたなり"],
    "触手": ["触手"],
    "动漫": ["アニメ", "エロアニメ"],
    "里番": ["エロアニメ", "Hアニメ"],
    "同人": ["同人", "コスプレ"],
    "原神": ["原神"],
    "崩坏": ["崩壊"],
    "崩铁": ["崩壊スターレイル", "スターレイル"],
    "星穹铁道": ["崩壊スターレイル", "スターレイル"],
    "绝区零": ["ゼンレスゾーンゼロ", "ゼンゼロ"],
    "碧蓝档案": ["ブルーアーカイブ", "ブルアカ"],
    "蔚蓝档案": ["ブルーアーカイブ", "ブルアカ"],
    "碧蓝航线": ["アズールレーン", "アズレン"],
    "明日方舟": ["アークナイツ"],
    "妮姬": ["NIKKE", "ニケ"],
    "胜利女神": ["NIKKE", "ニケ"],
    "鸣潮": ["鳴潮"],
    "蕾姆": ["レム"],
    "雷电将军": ["雷電将軍"],
    "甘雨": ["甘雨"],
    "胡桃": ["胡桃"],
    "八重神子": ["八重神子"],
    "刻晴": ["刻晴"],
    "芙宁娜": ["フリーナ"],
    "申鹤": ["申鶴"],
    "蒂法": ["ティファ"],
    "不知火舞": ["不知火舞"],
    "春丽": ["春麗"],
    "初音": ["初音ミク", "ミク"],
    "时崎狂三": ["時崎狂三", "狂三"],
    "大阴蒂": ["デカクリ", "肥大クリトリス", "クリトリス", "大陰蒂"],
    "阴蒂": ["クリトリス", "クリ"],
    "肛交": ["アナル", "アナルセックス"],
    "巨根": ["巨根", "デカチン"],
    "舔逼": ["クンニ"],
    "吞精": ["ごっくん"],
    "口爆": ["口内射精"],
    "手交": ["手コキ"],
    "女同": ["レズ", "レズビアン"],
    "魅魔": ["サキュバス"],
    "精灵": ["エルフ"],
    "孕妇": ["妊婦"],
    "双胞胎": ["双子"],
    "泡泡浴": ["ソープ", "ソープランド"],
    "女警": ["婦警", "女警"],
    "高跟鞋": ["ハイヒール"],
    "瑜伽裤": ["ヨガパンツ"],
    "脱肛": ["脱肛", "プロラプス"],
    "扩肛": ["アナル拡張", "拡張"],
    "肛门扩张": ["アナル拡張", "拡張"],
    "纹身": ["タトゥー", "刺青"],
    "拳交": ["フィスト", "アナルフィスト"],
    "放尿": ["放尿", "おしっこ"],
    "坐脸": ["顔面騎乗"],
    "颜面骑乘": ["顔面騎乗"],
    "舔肛": ["アナル舐め"],
    "多毛": ["剛毛"],
    "双洞": ["二穴", "2穴"],
    "女王": ["女王様"],
}

# 常见女优 简体→日文汉字/假名/艺名 词典（覆盖 65+ 位高频女优）
ACTRESS_JA_DICT: dict[str, list[str]] = {
    "河北彩花": ["河北彩花", "河北彩伽"],
    "河北彩伽": ["河北彩伽", "河北彩花"],
    "三上悠亚": ["三上悠亜"],
    "深田咏美": ["深田えいみ"],
    "桥本有菜": ["橋本ありな", "新ありな"],
    "新有菜": ["新ありな", "橋本ありな"],
    "桃乃木香奈": ["桃乃木かな"],
    "明里紬": ["明里つむぎ", "明里紬"],
    "相泽南": ["相沢みなみ"],
    "枫花恋": ["楓カレン", "田中レモン"],
    "白桃华": ["白桃はな"],
    "白桃花": ["白桃はな"],
    "葵司": ["葵つかさ"],
    "波多野结衣": ["波多野結衣"],
    "筱田优": ["篠田ゆう"],
    "樱空桃": ["桜空もも"],
    "弥生美月": ["弥生みづき"],
    "凉森玲梦": ["涼森れむ"],
    "七泽美亚": ["七沢みあ"],
    "天使萌": ["天使もえ"],
    "小宵虎南": ["小宵こなん"],
    "木下日葵": ["木下ひまり", "花沢ひまり"],
    "松本一香": ["松本いちか"],
    "石川澪": ["石川澪"],
    "伊藤舞雪": ["伊藤舞雪"],
    "山岸逢花": ["山岸逢花", "山岸あや花"],
    "山岸绮花": ["山岸あや花", "山岸逢花"],
    "濑户环奈": ["瀬戸環奈"],
    "枫富爱": ["楓ふうあ"],
    "苍井空": ["蒼井そら"],
    "明日花绮罗": ["明日花キララ"],
    "高桥圣子": ["高橋しょう子"],
    "吉泽明步": ["吉沢明歩"],
    "水卜樱": ["水卜さくら"],
    "本乡爱": ["本郷愛", "二階堂夢"],
    "二阶堂梦": ["二階堂夢", "本郷愛"],
    "神宫寺奈绪": ["神宮寺ナオ"],
    "美谷朱里": ["美谷朱里", "美谷朱音"],
    "美谷朱音": ["美谷朱音", "美谷朱里"],
    "仓本堇": ["倉本すみれ"],
    "八木奈奈": ["八木奈々"],
    "森日向子": ["森日向子"],
    "森泽佳奈": ["森沢かな", "飯岡かなこ"],
    "小野六花": ["小野六花"],
    "宫下玲奈": ["宮下玲奈"],
    "美园和花": ["美園和花"],
    "安斋拉拉": ["安齋らら", "宇都宮しをん", "RION"],
    "鹫尾芽衣": ["鷲尾めい", "筧ジュン"],
    "筱田步美": ["篠田あゆみ"],
    "新村晶": ["新村あかり"],
    "北条麻妃": ["北条麻妃"],
    "大槻响": ["大槻ひびき"],
    "园田美樱": ["園田みおん"],
    "凰香奈芽": ["凰かなめ"],
    "古川伊织": ["古川いおり"],
    "小岛南": ["小島みなみ"],
    "小仓由菜": ["小倉由菜"],
    "架乃由罗": ["架乃ゆら"],
    "梦乃爱华": ["夢乃あいか"],
    "天海翼": ["天海つばさ"],
    "宇野美玲": ["宇野みれい"],
    "未步奈奈": ["未歩なな"],
    "田野忧": ["田野憂"],
    "金松季步": ["金松季歩"],
    "长浜蜜璃": ["長浜みつり"],
    "樱萌子": ["桜もこ"],
    "七森莉莉": ["七ツ森りり"],
    "葵伊吹": ["葵いぶき"],
    "流川莉央": ["流川莉央"],
    "白峰美羽": ["白峰ミウ"],
    "山手梨爱": ["山手梨愛"],
    "凪光": ["凪ひかる", "有栖花あか", "汐世"],
    "有栖花绯": ["有栖花あか", "凪ひかる", "汐世"],
    "中森心心奈": ["中森心々奈"],
    "小泽玛利亚": ["小澤マリア"],
    "纱仓真菜": ["紗倉まな"],
    "铃村爱里": ["鈴村あいり"],
    "水野朝阳": ["水野朝陽"],
    "天音真比奈": ["天音まひな"],
    "冲田杏梨": ["沖田杏梨"],
    "松岛枫": ["松島かえで"],
    "樱井莉亚": ["桜井莉亜"],
    "佐佐木明希": ["佐々木あき"],
    "宇都宫紫苑": ["宇都宮しをん", "RION", "安齋らら"],
}

# 女优常用罗马音（用于 JAVHD / 欧美站检索与跨语言打分，不触碰未知 creator_zh）
ACTRESS_ROMAJI_DICT: dict[str, list[str]] = {
    "河北彩花": ["Saika Kawakita", "Ayaka Kawakita"],
    "河北彩伽": ["Saika Kawakita", "Ayaka Kawakita"],
    "三上悠亚": ["Yua Mikami"],
    "深田咏美": ["Eimi Fukada"],
    "桥本有菜": ["Arina Hashimoto", "Arina Arata"],
    "新有菜": ["Arina Arata", "Arina Hashimoto"],
    "桃乃木香奈": ["Kana Momonogi"],
    "明里紬": ["Tsumugi Akari"],
    "相泽南": ["Minami Aizawa"],
    "枫花恋": ["Karen Kaede", "Lemon Tanaka"],
    "白桃华": ["Hana Shirato"],
    "白桃花": ["Hana Shirato"],
    "葵司": ["Tsukasa Aoi"],
    "波多野结衣": ["Yui Hatano"],
    "筱田优": ["Yu Shinoda"],
    "樱空桃": ["Momo Sakura"],
    "弥生美月": ["Mizuki Yayoi"],
    "凉森玲梦": ["Remu Suzumori"],
    "七泽美亚": ["Mia Nanasawa"],
    "天使萌": ["Moe Amatsuka"],
    "小宵虎南": ["Konan Koyoi"],
    "木下日葵": ["Himari Kinoshita"],
    "松本一香": ["Ichika Matsumoto"],
    "石川澪": ["Mio Ishikawa"],
    "伊藤舞雪": ["Mayuki Ito"],
    "山岸逢花": ["Aika Yamagishi"],
    "山岸绮花": ["Ayaka Yamagishi", "Aika Yamagishi"],
    "濑户环奈": ["Kanna Seto"],
    "枫富爱": ["Fua Kaede"],
    "苍井空": ["Sola Aoi", "Sora Aoi"],
    "明日花绮罗": ["Kirara Asuka"],
    "高桥圣子": ["Shoko Takahashi"],
    "吉泽明步": ["Akiho Yoshizawa"],
    "水卜樱": ["Sakura Miura"],
    "本乡爱": ["Ai Hongo", "Yume Nikaido"],
    "二阶堂梦": ["Yume Nikaido", "Ai Hongo"],
    "神宫寺奈绪": ["Nao Jinguji"],
    "美谷朱里": ["Akari Mitani"],
    "美谷朱音": ["Akane Mitani", "Akari Mitani"],
    "仓本堇": ["Sumire Kuramoto"],
    "八木奈奈": ["Nana Yagi"],
    "森日向子": ["Hinako Mori"],
    "森泽佳奈": ["Kana Morisawa"],
    "小野六花": ["Rikka Ono"],
    "宫下玲奈": ["Rena Miyashita"],
    "美园和花": ["Waka Misono"],
    "安斋拉拉": ["Rara Anzai", "RION"],
    "鹫尾芽衣": ["Mei Washio"],
    "大槻响": ["Hibiki Otsuki"],
    "小岛南": ["Minami Kojima"],
    "小仓由菜": ["Yuna Ogura"],
    "架乃由罗": ["Yura Kano"],
    "梦乃爱华": ["Aika Yumeno"],
    "天海翼": ["Tsubasa Amami"],
    "未步奈奈": ["Nana Miho"],
    "白峰美羽": ["Miu Shiramine"],
    "凪光": ["Hikaru Nagi"],
    "小泽玛利亚": ["Maria Ozawa"],
    "纱仓真菜": ["Mana Sakura"],
    "铃村爱里": ["Airi Suzumura"],
    "水野朝阳": ["Asahi Mizuno"],
    "冲田杏梨": ["Anri Okita"],
    "佐佐木明希": ["Aki Sasaki"],
}

# 构建统一大小写/繁简归一查找表（繁体输入同样命中女优/题材词典）
_ZH_EN_LC: dict[str, str] = {}
for _k, _v in ZH_EN_DICT.items():
    _ZH_EN_LC[_k.lower()] = _v
    _tw = to_traditional(_k)
    if _tw.lower() not in _ZH_EN_LC:
        _ZH_EN_LC[_tw.lower()] = _v

_ZH_EN_EXTRA_LC: dict[str, list[str]] = {}
for _k, _v in ZH_EN_EXTRA.items():
    _ZH_EN_EXTRA_LC[_k.lower()] = _v
    _tw = to_traditional(_k)
    if _tw.lower() not in _ZH_EN_EXTRA_LC:
        _ZH_EN_EXTRA_LC[_tw.lower()] = _v

_ZH_JA_LC: dict[str, list[str]] = {}
for _k, _v in ZH_JA_DICT.items():
    _ZH_JA_LC[_k.lower()] = _v
    _tw = to_traditional(_k)
    if _tw.lower() not in _ZH_JA_LC:
        _ZH_JA_LC[_tw.lower()] = _v

_ACTRESS_LC: dict[str, tuple[list[str], list[str]]] = {}
for _k, _ja_list in ACTRESS_JA_DICT.items():
    _romaji = ACTRESS_ROMAJI_DICT.get(_k, [])
    _ACTRESS_LC[_k.lower()] = (_ja_list, _romaji)
    _tw = to_traditional(_k)
    if _tw.lower() not in _ACTRESS_LC:
        _ACTRESS_LC[_tw.lower()] = (_ja_list, _romaji)
    for _alias in _ja_list:
        if _alias.lower() not in _ACTRESS_LC:
            _ACTRESS_LC[_alias.lower()] = (_ja_list, _romaji)

_ALL_DICT_KEYS = set(_ZH_EN_LC) | set(_ZH_JA_LC) | set(_ACTRESS_LC)

ORIGINAL_SOURCES = {"tg_jisou", "tg_web", "web_search", "mrds", "missav", "jable", "123av", "netflav", "javhd", "javgg"}
_EN_WORDS = {word for phrase in ZH_EN_DICT.values() for word in phrase.split()}
_EN_WORDS.update({"cosplay", "porn", "video", "asian", "jav", "anime", "solo", "homemade", "hd"})
_EN_ALIASES = {
    "stockings": ["pantyhose", "tights", "nylons", "絲襪", "丝袜", "ストッキング", "パンスト"],
    "office": ["workplace", "办公室", "辦公室", "オフィス"],
    "massage": ["masseuse", "masseur", "按摩", "マッサージ"],
    "milf": ["熟女", "人妻", "少妇", "少婦"],
    "cosplay": ["cos", "coser", "角色扮演", "コスプレ"],
    "anime": ["hentai", "アニメ", "动画", "动漫"],
    "hentai": ["anime", "アニメ", "里番"],
    "teacher": ["教师", "教師", "老师", "老師"],
    "nurse": ["护士", "護士", "ナース"],
    "maid": ["女仆", "女僕", "メイド"],
    "chinese": ["国产", "國產", "华语", "華語"],
    "black stockings": ["black pantyhose", "black tights", "黒スト", "黑丝", "黑絲"],
    "office lady": ["ol", "办公室女郎", "辦公室女郎"],
    "female boss": ["lady boss", "女上司", "女性上司"],
    "big tits": ["巨乳", "爆乳"],
    "raiden shogun": ["raiden ei", "雷电将军", "雷電将軍", "雷電將軍", "raidenshogun"],
    "genshin impact": ["genshin", "原神", "genshinimpact"],
    "final fantasy": ["最终幻想", "最終幻想", "ff7", "ffvii", "ファイナルファンタジー"],
    "tifa": ["蒂法", "ティファ", "tifalockhart"],
    "genshin": ["原神", "genshinimpact"],
    "raiden": ["雷电将军", "雷電将軍", "雷電將軍", "raidenshogun"],
    "nier": ["尼尔", "尼爾", "ニーア", "nierautomata"],
}
_EN_WORDS.update(_EN_ALIASES)
_ZH_ALIASES = {
    "私教": ["私人教练", "私人教練", "健身教练", "健身教練"],
    "女上司": ["女性上司", "女主管", "女老板", "女老闆"],
    "黑丝": ["黑色丝袜", "黑色絲襪", "黑色連褲襪", "黑色裤袜"],
    "白丝": ["白色丝袜", "白色絲襪", "白色連褲襪"],
    "丝袜": ["连裤袜", "連褲襪", "裤袜", "褲襪"],
}
_CHARACTERS = frozenset({
    "tifa", "raiden shogun", "2b", "ganyu", "hu tao", "yae miko", "keqing", "furina", "shenhe",
    "mai shiranui", "chun li", "hatsune miku", "kurumi tokisaki", "ada wong", "lara croft", "samus",
})
_GAMES = frozenset({
    "genshin impact", "final fantasy", "nier", "nier automata", "honkai", "honkai star rail",
    "zenless zone zero", "blue archive", "azur lane", "arknights", "nikke", "wuthering waves",
    "overwatch", "resident evil",
})
_EXCLUSION_GROUPS = (
    ("欧美", "歐美", "欧米", "western", "european", "american"),
    ("动画", "動畫", "动漫", "動漫", "二次元", "里番", "アニメ", "アニメーション",
     "anime", "hentai", "3d", "3dcg", "animation", "animated", "mmd"),
    ("国产", "國產", "华语", "華語", "中国", "中國", "chinese", "china"),
    ("日本", "日系", "japanese", "jav"),
    ("韩国", "韓國", "韓国", "korean"),
)


def _parse_query(text: str) -> tuple[str, list[str], list[str]]:
    excluded, exact = [], []

    def parse(m):
        value = (m[1] or m[2] or "").strip()
        if not m[0].startswith("-"):
            exact.append(value)
            return value
        word = value.lower()
        aliases = next((g for g in _EXCLUSION_GROUPS if word in g), ())
        excluded.extend([value, to_traditional(value), *aliases, _ZH_EN_LC.get(word, ""),
                         *_ZH_JA_LC.get(word, []), *_EN_ALIASES.get(word, []), *_ZH_ALIASES.get(word, [])])
        return ""

    text = re.sub(r'(?<!\S)(?:-?["“]([^"”]+)["”]|-(\S+))', parse, text)
    return " ".join(text.split()), _dedup_list(excluded), _dedup_list(exact)


def _compact_en(parts: list[str]) -> str:
    """优先保留完整短语，避免长串截在下一短语中间。"""
    words = []
    for part in parts:
        merged = _dedup_list(words + part.split())
        if len(merged) <= 4 or not words:
            words = merged[:4]
    return " ".join(words)


def _domain(text, code, actresses, names, english):
    if code or actresses or KANA_RE.search(text) or re.search(r"日韩|日本|韩国|韓國|\b(jav|japanese|korean)\b", text, re.I):
        return "jav"
    if names or re.search(r"福利姬|写真|主播|网红|角色扮演|\b(cos|cosplay\w*|coser|onlyfans)\b", text, re.I):
        return "creator"
    if english & (_CHARACTERS | _GAMES) or re.search(r"动漫|动画|二次元|里番|\b(anime|3d|mmd|hentai|genshin|raiden|ff7)\b", text, re.I):
        return "anime3d"
    if re.search(r"国产|國產|华语|華語|台湾|反差|\b(chinese|taiwanese)\b", text, re.I):
        return "mrds"
    if (text and text.isascii()) or re.search(r"欧美|歐美|金发|拉丁裔", text):
        return "tube"
    return ""


_DICT_PATTERN = re.compile(
    "|".join(
        (r"(?<![a-z0-9_])" + re.escape(k) + r"(?![a-z0-9_])") if k.isascii() else re.escape(k)
        for k in sorted(_ALL_DICT_KEYS, key=len, reverse=True)
    ),
    re.I | re.ASCII,
)


def is_jav_code(text: str) -> bool:
    return bool(JAV_CODE_RE.search(text or ""))


def _dedup_list(items: list[str]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for item in items:
        val = (item or "").strip()
        if not val:
            continue
        key = val.casefold()
        if key not in seen:
            seen.add(key)
            out.append(val)
    return out


_SPLIT_PUNCT_RE = re.compile(r"(?:\.{2,}|[\s,，、/+|｜;；:：!！?？。…·・~～—–()（）\[\]【】「」『』《》\"'“”‘’])+")

# 明显的中文句子/标题结构虚词（用于区分视频标题/剧情短语与 2-4 字创作者名）
_TITLE_FUNC_RE = re.compile(
    r"(?:一个|两个|一名|两名|一起|一次|多次|突然|居然|竟然|的时候|"
    r"[的被在和与跟给让把了着后前里中为将对向部却竟])"
)

# 标题正文残片切分停用词（先匹配多字词再匹配单字虚词）
_STOP_SPLIT_RE = re.compile(
    r"(?:的时候|竟然被|时候|突然|居然|竟然|一个|两个|一名|两名|一起|一次|多次|"
    r"不可|发生|非常|十分|特别|真的|完全|一直|不断|不停|疯狂|结果|然后|因为|所以|"
    r"但是|可是|虽然|而且|或者|以及|已经|正在|为了|由于|之后|之前|以后|以前|"
    r"里面|外面|旁边|中间|之中|当中|之间|自己|别人|我们|你们|他们|她们|我的|你的|他的|她的|"
    r"[的地得着了过被把让给在和与跟到从向往对为将里上下前后内外时很太超最更"
    r"都也又还就才只却竟而并或及于以之所个部位名次我你他她它这那某每])"
)

# 创作者昵称常见后缀（如“玩偶姐姐”，无虚词且 <=4 字且仅尾字命中亲属/称呼词时保护为整体）
_CREATOR_SUFFIXES = frozenset({
    "姐姐", "妹妹", "老师", "妈妈", "学姐", "学妹", "阿姨", "太太", "夫人", "宝宝", "女神", "少女", "小姐",
})

# 低区分度/泛用剧情词（仍保留在 term_groups 中打分，但提取站内搜索核心 2 词时降低优先级）
_GENERIC_SEARCH_TERMS = frozenset({
    "秘密", "单独", "在家", "独处", "看家", "睡觉", "睡着", "袭击", "射精",
    "中出", "内射", "高潮", "无码", "無碼", "有码", "中字", "中文字幕",
    "日本", "国产", "國產", "通宵", "一整晚", "敏感", "诱惑", "勾引", "惩罚",
    "未婚夫", "丈夫", "老公", "男友", "男朋友", "女友", "女朋友", "丰满",
})


def _split_gap(gap: str) -> list[str]:
    """按虚词/停用词将未命中词典的中文正文残片拆分为 >=2 字的有效实词片段。"""
    out: list[str] = []
    for part in _STOP_SPLIT_RE.split(gap):
        p = part.strip()
        if not p:
            continue
        if len(p) >= 2:
            out.append(p)
    return out


def _terms(text: str):
    # 只合并确认是同一概念的英文短语，其余独立词分别计算覆盖。
    tokens = iter(_split_terms(text))
    current = next(tokens, None)
    while current:
        following = next(tokens, None)
        if following:
            phrase = current[0] + " " + following[0]
            if phrase.lower() in _EN_ALIASES:
                yield phrase, "unknown"
                current = next(tokens, None)
                continue
        yield current
        current = following


def _split_terms(text: str):
    """按词典与标题结构智能拆词：
    - 精确女优名返回 'actress'；
    - 词典全覆盖复合词拆分返回 'actress'/'dict'；
    - 含虚词、长度>=5 或内嵌词典词的标题/剧情短语抽词典词并切分实词残片为 'phrase'；
    - 2-4 字无虚词创作者昵称（如“柚子猫”“玩偶姐姐”）保持整体为 'unknown'。
    """
    for word in _SPLIT_PUNCT_RE.split(text):
        if not word:
            continue
        wl = word.lower()
        if word in _KNOWN_CREATORS_ZH:
            yield word, "unknown"
            continue
        if wl in _ACTRESS_LC:
            yield word, "actress"
            continue
        if word.startswith("@"):
            yield word, "unknown"
            continue
        matches = list(_DICT_PATTERN.finditer(word))
        if matches and sum(len(m[0]) for m in matches) == len(word):
            for m in matches:
                tok = m[0]
                tl = tok.lower()
                yield tok, ("actress" if tl in _ACTRESS_LC else "dict")
            continue
        if CJK_RE.search(word):
            cjk_len = len(CJK_RE.findall(word))
            has_func = bool(_TITLE_FUNC_RE.search(word))
            is_creator_nick = (
                not has_func
                and cjk_len <= 4
                and len(matches) == 1
                and matches[0].end() == len(word)
                and matches[0].group(0) in _CREATOR_SUFFIXES
            )
            if not is_creator_nick and (has_func or cjk_len >= 5 or bool(matches)):
                emitted: list[tuple[str, str]] = []
                pos = 0
                for m in matches:
                    if m.start() > pos:
                        for frag in _split_gap(word[pos:m.start()]):
                            emitted.append((frag, "phrase"))
                    tok = m[0]
                    tl = tok.lower()
                    emitted.append((tok, "actress" if tl in _ACTRESS_LC else "dict"))
                    pos = m.end()
                if pos < len(word):
                    for frag in _split_gap(word[pos:]):
                        emitted.append((frag, "phrase"))
                if emitted:
                    for item in emitted:
                        yield item
                else:
                    yield word, "phrase"
                continue
        yield word, "unknown"


# 知名中文创作者/厂牌（保护原名，避免被 GTX 强行直译成奇怪英文）
_KNOWN_CREATORS_ZH = frozenset({
    "柚子猫", "玩偶姐姐", "蠢沫沫", "腐团儿", "轩子巨2兔", "奈汐酱", "樱井宁宁", "桜井宁宁",
    "白桃少女", "鸡腿诺", "咬一口兔娘", "走路摇", "抖娘利世", "水淼", "小水水", "小恩雅",
    "台北娜娜", "饼干姐姐", "夏晴子", "果果", "米娜", "菌烨", "河野华", "肉扣热热子",
    "甜心宝贝", "唐伯虎", "麻豆", "糖心", "天美", "星空", "果冻", "精东", "蜜桃", "乌鸦",
})

_CREATOR_HANDLE_SUFFIXES = (
    "姐姐", "妹妹", "酱", "猫", "兔", "姬", "娘", "宝宝", "女神", "少女", "小姐", "学姐", "学妹",
)

_EN_ALIAS_STOP = frozenset({
    "the", "and", "for", "with", "from", "that", "this", "into", "over", "under",
    "very", "big", "huge", "large", "small", "little", "long", "short", "high",
    "good", "best", "real", "free", "full", "sexy", "cute", "hot", "nice", "new",
    "girl", "woman", "women", "lady", "female", "male", "man", "men", "video",
    "porn", "sex", "xxx", "adult", "movie", "clip", "part", "time",
})


def _is_short_creator_zh(word: str) -> bool:
    """仅对明确的中国创作者/厂牌或带典型昵称后缀的短词做创作者保护，
    避免把『大阴蒂』『肌肉女』『透明雨衣』等未收录的普通中文搜片词误判为人名而跳过翻译。"""
    if word in _KNOWN_CREATORS_ZH:
        return True
    if not (CJK_RE.search(word) or KANA_RE.search(word)):
        return False
    if _TITLE_FUNC_RE.search(word):
        return False
    cjk_len = len(CJK_RE.findall(word))
    if 3 <= cjk_len <= 5 and any(word.endswith(sfx) for sfx in _CREATOR_HANDLE_SUFFIXES):
        return True
    return False


def _term_priority(meta: dict) -> int:
    """为提取站内核心检索词（2-3 词）计算区分度权重。"""
    orig = meta.get("orig") or ""
    tag = meta.get("tag") or ""
    if tag == "actress" or meta.get("is_name"):
        return 100
    if meta.get("en_primary", "").lower() in _CHARACTERS:
        return 95
    if tag == "dict":
        if orig in _GENERIC_SEARCH_TERMS or orig.lower() in _GENERIC_SEARCH_TERMS:
            return 25
        ja_list = meta.get("ja") or []
        ja_first = ja_list[0] if ja_list else ""
        return 70 + (10 if len(ja_first) >= 2 else 0) + (5 if len(orig) >= 3 else 0)
    if tag == "phrase":
        return 55 if 2 <= len(orig) <= 4 else 35
    return 50


def _clean_gtx_en(text: str) -> str:
    """清理 GTX 英译结果的冠词与尾标点，便于站内检索与精准词项打分。"""
    s = re.sub(r"\s+", " ", (text or "").strip()).strip(" .,!?;:\"'`()[]{}")
    s = re.sub(r"^(?:the|a|an)\s+", "", s, flags=re.I).strip()
    return s


class AutoTranslator:
    """线程安全、带内存缓存的跨语言智能搜片翻译器。"""

    def __init__(self, http_getter, rewrite=None):
        self._get_http = http_getter
        self._rewrite = rewrite
        self._cache: dict[tuple[str, str], tuple[float, str]] = {}
        self._lock = threading.Lock()
        self._ttl = 3600.0
        self._pool = concurrent.futures.ThreadPoolExecutor(max_workers=8, thread_name_prefix="prism-gtx")

    def _gtx(self, text: str, tl: str) -> str:
        text = (text or "").strip()
        if not text:
            return ""
        key = (text, tl)
        now = time.time()
        with self._lock:
            hit = self._cache.get(key)
        if hit and now - hit[0] < self._ttl:
            return hit[1]
        http = self._get_http()
        try:
            raw = http.get_text(
                "https://translate.googleapis.com/translate_a/single",
                params={"client": "gtx", "sl": "auto", "tl": tl, "dt": "t", "q": text},
                timeout=6,
            )
            data = json.loads(raw)
            out = "".join(seg[0] for seg in (data[0] or []) if seg and seg[0]).strip()
            out = re.sub(r"\s+", " ", out)
            if out:
                with self._lock:
                    if len(self._cache) >= 2048:
                        self._cache.pop(next(iter(self._cache)))
                    self._cache[key] = (now, out)
                return out
        except Exception:
            pass
        return text

    def translate_text(self, text: str, tl: str = "zh-CN") -> str:
        """通用文本翻译（供卡片标题一键翻中文等使用）。"""
        return self._gtx(text, tl)

    def _translate_pairs(self, pairs: list[tuple[str, str]]) -> dict[tuple[str, str], str]:
        """并发执行多目标语言 GTX 翻译（如同时 zh→ja 与 zh→en），复用内存缓存。"""
        unique: list[tuple[str, str]] = []
        seen: set[tuple[str, str]] = set()
        for text, tl in pairs:
            t = str(text or "").strip()[:240]
            if not t:
                continue
            key = (t, tl)
            if key not in seen:
                seen.add(key)
                unique.append(key)
        if not unique:
            return {}
        out: dict[tuple[str, str], str] = {}
        missing: list[tuple[str, str]] = []
        now = time.time()
        with self._lock:
            for key in unique:
                hit = self._cache.get(key)
                if hit and now - hit[0] < self._ttl:
                    out[key] = hit[1]
                else:
                    missing.append(key)
        if missing:
            futs = {self._pool.submit(self._gtx, t, tl): (t, tl) for t, tl in missing}
            try:
                for fut in concurrent.futures.as_completed(futs, timeout=2.0):
                    key = futs[fut]
                    try:
                        out[key] = fut.result()
                    except Exception:
                        out[key] = key[0]
            except concurrent.futures.TimeoutError:
                for fut, key in futs.items():
                    if key not in out:
                        out[key] = fut.result() if fut.done() and not fut.exception() else key[0]
        return out

    def translate_batch(self, texts: list[str], tl: str = "zh-CN") -> list[str]:
        """批量轻量文本翻译（复用内存缓存，有界并发，保持输入顺序）。"""
        cleaned = [str(t or "").strip()[:240] for t in texts]
        unique = _dedup_list([t for t in cleaned if t])
        if not unique:
            return ["" for _ in cleaned]
        mapped: dict[str, str] = {}
        now = time.time()
        missing: list[str] = []
        with self._lock:
            for item in unique:
                hit = self._cache.get((item, tl))
                if hit and now - hit[0] < self._ttl:
                    mapped[item] = hit[1]
                else:
                    missing.append(item)
        if len(missing) == 1:
            mapped[missing[0]] = self._gtx(missing[0], tl)
        elif missing:
            futs = {self._pool.submit(self._gtx, item, tl): item for item in missing}
            for fut in concurrent.futures.as_completed(futs, timeout=14):
                item = futs[fut]
                try:
                    mapped[item] = fut.result()
                except Exception:
                    mapped[item] = item
        return [mapped.get(t, t) if t else "" for t in cleaned]

    def expand_query(self, q: str, enabled: bool = True, need_ja: bool = False, zone: str = "all") -> dict:
        text, excluded, exact = _parse_query(unicodedata.normalize("NFKC", q or "").strip())
        orig = text
        match = JAV_CODE_RE.search(re.sub(r"@\S+", lambda m: " " * len(m[0]), text))
        code = match[0].upper() if match else ""
        extra = (text[:match.start()] + " " + text[match.end():]).strip() if match else text
        tokens = list(_terms(extra))

        has_cjk = bool(CJK_RE.search(text))
        cjk_total = len(CJK_RE.findall(extra))
        actresses = [w for w, tag in tokens if tag == "actress"]
        handles = [w for w, _ in tokens if w.startswith("@")]

        # 判断是否属于标题/剧情短语（绝不把标题短语判成 creator_zh / is_name）
        is_title_query = bool(
            has_cjk
            and not code
            and (
                bool(_TITLE_FUNC_RE.search(extra))
                or any(tag == "phrase" for _, tag in tokens)
                or (cjk_total >= 5 and not actresses and len(tokens) >= 2)
                or (cjk_total >= 6 and not actresses)
                or len(tokens) >= 3
            )
        )

        unknown_names = [
            w for w, tag in tokens
            if tag == "unknown" and _is_short_creator_zh(w)
        ]
        names = _dedup_list(actresses + handles + unknown_names)

        if not text:
            kind = "empty"
        elif code:
            kind = "jav_code"
        elif names:
            kind = "creator_zh"
        elif is_title_query:
            kind = "title_zh"
        elif has_cjk:
            kind = "general_zh"
        elif re.fullmatch(r"[a-zA-Z][\w.-]*", text) and text.casefold() not in _EN_WORDS:
            kind = "creator_en"
        else:
            kind = "general_en"

        translate = enabled and has_cjk and not code and zone not in ("mrds", "telegram")
        zh_tw = to_traditional(orig) if has_cjk else orig
        # 未知短昵称保留原文，不凭长度推断为创作者。多词查询仍允许改写描述性残片。
        protected = set(names)
        for word, tag in tokens:
            if (tag == "unknown" and CJK_RE.search(word) and len(word) <= 4
                    and not word.endswith(("衣", "裙", "裤", "袜", "装", "服", "房", "室", "店", "馆", "师", "厅", "舍"))):
                protected.add(word)
        entities = {_ZH_EN_LC.get(w.lower(), w.lower()) for w, _ in tokens}
        has_entity = bool(entities & (_CHARACTERS | _GAMES))
        rewrite = None
        if (translate and self._rewrite and not (protected or exact or has_entity)
                and all(CJK_RE.search(w) or tag == "dict" for w, tag in tokens)
                and len(text) <= 100 and 1 <= len(tokens) <= 8
                and (len(tokens) > 1 or is_title_query or tokens[0][1] in ("unknown", "phrase"))):
            deadline = time.monotonic() + 2.15
            try:
                rewrite = self._rewrite(text, [w for w, _ in tokens], self._pool)
            except Exception:
                pass

        # 并行预取按需日译（need_ja）与非创作者中文实词英译（不增加额外串行延迟）
        gtx_ja_map: dict[str, str] = {}
        gtx_en_map: dict[str, str] = {}
        full_ja = ""
        if translate and not isinstance(rewrite, dict):
            to_ja: list[str] = []
            to_en: list[str] = []
            for word, tag in tokens:
                if tag in ("phrase", "unknown") and CJK_RE.search(word) and not word.startswith("@"):
                    if word not in protected and not has_entity:
                        if need_ja and word not in to_ja and len(to_ja) < 3:
                            to_ja.append(word)
                        if word not in to_en and len(to_en) < 4:
                            to_en.append(word)
            want_full_ja = bool(need_ja and not (protected or has_entity or exact)
                                and (is_title_query or cjk_total >= 5) and len(orig) <= 80)
            if want_full_ja and orig not in to_ja:
                to_ja.append(orig)
            pairs: list[tuple[str, str]] = [(w, "ja") for w in to_ja] + [(w, "en") for w in to_en]
            if pairs:
                pair_outs = self._translate_pairs(pairs)
                for src in to_ja:
                    dst = pair_outs.get((src, "ja"), "")
                    if dst and dst != src:
                        gtx_ja_map[src] = dst
                for src in to_en:
                    dst = _clean_gtx_en(pair_outs.get((src, "en"), ""))
                    if dst and dst.casefold() != src.casefold() and dst.isascii():
                        gtx_en_map[src] = dst
                if want_full_ja:
                    full_ja = gtx_ja_map.get(orig, "")

        ai = rewrite if isinstance(rewrite, dict) else {}
        if isinstance(rewrite, concurrent.futures.Future):
            try:
                ai = rewrite.result(timeout=max(0, deadline - time.monotonic())) or {}
            except Exception:
                rewrite.cancel()
        if ai and "反差" in orig and re.search(
                r"\bcontrast\w*\b", " ".join([ai["en_query"], *ai["en_aliases"]]), re.I):
            ai = {}

        term_groups: list[list[str]] = []
        term_meta: list[dict] = []
        en_parts: list[str] = []
        ja_parts: list[str] = []

        if code:
            term_groups.append([code])
            term_meta.append({"orig": code, "zh_tw": [], "ja": [], "en": [], "is_name": False, "tag": "code"})

        for word, tag in tokens:
            wl = word.lower()
            tw_word = to_traditional(word) if CJK_RE.search(word) else word
            tw_list = [tw_word] if tw_word and tw_word != word else []
            if enabled:
                tw_list.extend(_ZH_ALIASES.get(wl, []))
            ja_list: list[str] = []
            en_list: list[str] = []
            en_primary = word
            ja_primary = ""

            if tag == "actress":
                act_ja, act_romaji = _ACTRESS_LC[wl]
                if enabled:
                    ja_list = list(act_ja)
                    ja_primary = act_ja[0] if act_ja else word
                    if act_romaji:
                        en_list = list(act_romaji)
                        en_primary = act_romaji[0]
                    else:
                        en_primary = word
                else:
                    ja_primary = word
                    en_primary = word
            elif tag == "dict":
                if enabled:
                    ja_dict = _ZH_JA_LC.get(wl) or []
                    ja_list = list(ja_dict)
                    ja_primary = ja_list[0] if ja_list else (tw_word or word)
                    en_val = _ZH_EN_LC.get(wl)
                    if en_val:
                        en_primary = en_val
                        en_list = _dedup_list([en_val, *(_ZH_EN_EXTRA_LC.get(wl) or [])])
                else:
                    ja_primary = word
                    en_primary = word
            else:
                # 严格保护未知短创作者名（如“柚子猫”“玩偶姐姐”），绝对不通过 GTX 直译为英文！
                en_primary = word
                if enabled and wl in _EN_ALIASES:
                    en_list = _EN_ALIASES[wl]
                if translate and CJK_RE.search(word) and word not in protected:
                    gtx_en = gtx_en_map.get(word, "")
                    if gtx_en:
                        en_primary = gtx_en
                        en_list = [gtx_en]
                if translate and need_ja and CJK_RE.search(word) and word not in protected:
                    gtx_ja = gtx_ja_map.get(word, "")
                    if gtx_ja and gtx_ja != word:
                        ja_list = [gtx_ja]
                        ja_primary = gtx_ja
                    else:
                        ja_primary = tw_word or word
                elif has_cjk:
                    ja_primary = word
            if ai and word in ai["core_terms"]:
                # 严格按原词对齐；不把整句别名扩散给每个词。
                i = ai["core_terms"].index(word)
                en_list = _dedup_list([*en_list, ai["en_aliases"][i]])
                ja_list = _dedup_list([*ja_list, ai["ja_aliases"][i]])
                if tag != "dict":
                    en_primary, ja_primary = ai["en_aliases"][i], ai["ja_aliases"][i]

            group = _dedup_list([word, *tw_list, *ja_list, *en_list])
            if group not in term_groups:
                is_strict_name = bool(
                    tag == "actress"
                    or word.startswith("@")
                    or word in unknown_names
                )
                term_groups.append(group)
                term_meta.append({
                    "orig": word,
                    "zh_tw": _dedup_list([t for t in tw_list if t.casefold() != word.casefold()]),
                    "ja": _dedup_list([t for t in ja_list if t.casefold() != word.casefold()]),
                    "en": _dedup_list([t for t in en_list if t.casefold() != word.casefold()]),
                    "is_name": is_strict_name,
                    "is_entity": en_primary.lower() in _CHARACTERS,
                    "tag": tag,
                    "weak": word.lower() in _GENERIC_SEARCH_TERMS or wl in _EN_ALIAS_STOP,
                    "ja_primary": ja_primary,
                    "en_primary": en_primary,
                })

            en_parts.append(en_primary)
            if ja_primary:
                ja_parts.append(ja_primary)

        # 为多词标题/剧情短语提炼最具区分度的核心检索词（避免拿 15 字整句直搜导致 0 结果）
        ranked_metas = sorted(
            [m for m in term_meta if m.get("tag") != "code"],
            key=_term_priority,
            reverse=True,
        )
        core_ja_tokens = _dedup_list([m.get("ja_primary") or "" for m in ranked_metas if m.get("ja_primary")])
        core_zh_tokens = _dedup_list([m.get("orig") or "" for m in ranked_metas if m.get("orig")])
        core_tw_tokens = _dedup_list([to_traditional(t) for t in core_zh_tokens if t])
        core_en_tokens = _dedup_list([
            m.get("en_primary") or "" for m in ranked_metas
            if m.get("en_primary") and m.get("en_primary").isascii()
        ])

        if translate and len(core_ja_tokens) >= 3:
            ja_query = " ".join(core_ja_tokens[:2]).strip()
        else:
            ja_query = " ".join(_dedup_list(ja_parts)).strip() if (translate and ja_parts) else ""
        en_query = _compact_en(en_parts) if enabled and (translate or orig.isascii()) else orig
        if enabled and (translate or orig.isascii()) and core_en_tokens and core_en_tokens[0].lower() in _CHARACTERS:
            en_query = _compact_en(core_en_tokens)
        domain = _domain(text, code, actresses, names, entities)
        if ai:
            en_query = _compact_en([ai["en_query"]])
            if need_ja:
                ja_query = ai["ja_query"]
            domain = domain or ai["domain_hint"]
        if names and not actresses and translate:
            en_query = names[0]
        if exact:
            en_query = orig

        # 无任何日文映射且未启用按需日译时，避免无意义地复制纯非日文原词
        if not need_ja and ja_query == orig and not any(m["ja"] for m in term_meta):
            ja_query = ""

        full_phrases: list[str] = []
        if has_cjk and not code and (is_title_query or cjk_total >= 4 or len(term_groups) >= 2):
            full_phrases = _dedup_list([orig, zh_tw, full_ja])

        intent = {
            "type": kind,
            "query_text": orig,
            "code": code,
            "extra": extra if code else "",
            "terms": term_groups,
            "term_meta": term_meta,
            "names": names,
            "actresses": actresses,
            "exclude_terms": excluded,
            "exact_phrases": exact,
            "domain_hint": domain,
            "is_title": is_title_query,
            "full_phrases": full_phrases,
        }
        used = bool((en_query and en_query != orig) or (ja_query and ja_query != orig))
        return {
            "orig": orig,
            "en": en_query or orig,
            "ja": ja_query,
            "full_ja": full_ja,
            "ai_ja": ai.get("ja_query", "") if need_ja else "",
            "zh_tw": zh_tw,
            "used": used,
            "term_groups": term_groups,
            "core_ja": core_ja_tokens[:3],
            "core_zh": core_zh_tokens[:3],
            "core_tw": core_tw_tokens[:3],
            "core_en": core_en_tokens[:3],
            "intent": intent,
        }

    # 兼容新旧调用名
    translate_query = expand_query

    def queries_for_source(self, source_name: str, trans: dict, zone: str = "all") -> list[str]:
        """按数据源语言特性返回有序候选检索词（长标题自动降维为核心 2 词/单核心词优雅回退）。"""
        intent = trans["intent"]
        orig = trans["orig"]
        if intent["code"]:
            return [intent["code"]]
        if intent.get("exact_phrases"):
            return [orig]
        if intent.get("names") and not intent["actresses"] and source_name not in ORIGINAL_SOURCES:
            return _dedup_list([intent["names"][0], orig])
        if source_name == "web_search" and (intent["type"] == "creator_en" or orig.startswith("@")):
            return [f'"{orig}"']

        en = trans.get("en") or orig
        ja = (trans.get("ja") or "").strip()
        zh_tw = (trans.get("zh_tw") or "").strip()
        has_cjk = bool(CJK_RE.search(orig))
        is_title = bool(intent.get("is_title"))
        core_ja = trans.get("core_ja") or (ja.split() if ja else [])
        core_zh = trans.get("core_zh") or []
        core_tw = trans.get("core_tw") or ([to_traditional(t) for t in core_zh] if core_zh else [])
        core_en = trans.get("core_en") or []

        ja_pair = trans.get("ai_ja") or " ".join(core_ja[:2]).strip()
        ja_single = core_ja[0].strip() if core_ja else ""
        ja_second = core_ja[1].strip() if len(core_ja) >= 2 else ""
        zh_pair = " ".join(core_zh[:2]).strip()
        zh_single = core_zh[0].strip() if core_zh else ""
        tw_pair = " ".join(core_tw[:2]).strip()
        tw_single = core_tw[0].strip() if core_tw else ""
        en_clean = en if (en and en.isascii()) else ""
        en_pair = en_clean or _compact_en(core_en[:2])
        en_single = core_en[0].strip() if core_en else ""
        en_second = core_en[1].strip() if len(core_en) >= 2 else ""
        short_orig = orig if len(orig) <= 10 else ""
        short_tw = zh_tw if len(zh_tw) <= 10 else ""

        if source_name == "mrds" and len(core_zh) > 1 and has_cjk:
            return _dedup_list([zh_single, orig])
        # 本土口语在支持中文的站点保留原词，避免按英文抽象概念泛搜。
        if zone == "all" and has_cjk and re.search(r"反差|纯欲|純欲|网黄|網黃|白月光|福利姬|学姐|學姐", orig) and source_name in {
                "eporner", "noodlemag", "pornhub", "redtube", "xvideos", "xnxx", "xhamster"}:
            return _dedup_list([zh_single, orig, en] if intent.get("domain_hint") == "mrds" else [orig, zh_single, en])
        if has_cjk and intent.get("domain_hint") == "mrds" and source_name in {
                "eporner", "noodlemag", "erome", "coomer", "kemono"}:
            return _dedup_list([zh_single, en, orig])
        if source_name in {"erome", "redgifs", "iwara", "rule34video", "pornhub", "coomer", "kemono", "e621"}:
            character = next((v for v in core_en if v.lower() in _CHARACTERS), "")
            if character and not intent.get("names"):
                return _dedup_list([character, en, ja_single])
        if source_name == "e621":
            return [" ".join(en.split()[:2]) if en.isascii() else en]
        if source_name == "rule34video":
            return [en]

        if has_cjk:
            if source_name == "missav":
                if is_title or len(core_ja) >= 2:
                    return _dedup_list([ja_pair, ja_single, zh_pair, tw_pair, ja_second, zh_single, en_pair, short_orig, short_tw])
                return _dedup_list([ja, zh_tw, orig, en_clean])
            if source_name == "jable":
                # Jable 以繁体中文与日文标题为主，简体往往 0 结果
                if intent.get("actresses"):
                    return _dedup_list([zh_tw, ja_pair or ja, orig, en_pair or en_clean])
                if is_title or len(core_ja) >= 2:
                    return _dedup_list([tw_pair, ja_pair, tw_single, ja_single, ja_second, zh_pair, short_tw, short_orig])
                return _dedup_list([zh_tw, ja, orig, en_clean])
            if source_name == "123av":
                if intent.get("actresses"):
                    return _dedup_list([ja_pair or ja, zh_tw, orig, en_pair or en_clean])
                if zone == "all" and len(core_zh) >= 3 and len(orig) <= 24:
                    return _dedup_list([orig, ja_pair, zh_pair])
                if is_title or len(core_ja) >= 2:
                    return _dedup_list([ja_pair, zh_pair, ja_single, zh_single, en_pair, ja_second, short_orig, short_tw])
                return _dedup_list([ja, orig, zh_tw, en_clean])
            if source_name == "javbangers":
                # JavBangers 仅对英文/罗马音/番号有效，中文会返回 0 条
                if intent.get("actresses"):
                    return _dedup_list([en_pair or en_clean, ja_pair or ja])
                if is_title or len(core_en) >= 2:
                    cands = _dedup_list([en_pair, en_single, en_second, en_clean])
                    return cands if cands else _dedup_list([ja_pair, ja_single, short_orig])
                cands = _dedup_list([en_clean, en_pair, en_single])
                return cands if cands else _dedup_list([ja, orig])
            if source_name == "netflav":
                # Netflav 支持 2 词日文/中文与单核心词，但长整句容易 0 结果
                if len(core_ja) > 2:
                    return _dedup_list([core_ja[0] + " " + core_ja[2], ja_pair, tw_pair, ja_single])
                if is_title or len(core_ja) >= 2:
                    return _dedup_list([ja_pair, tw_pair, ja_single, tw_single, zh_pair, zh_single, en_pair, short_tw, short_orig])
                cands = [ja] if ja else []
                ja_tokens = ja.split() if ja else []
                if len(ja_tokens) >= 2:
                    cands.append(ja_tokens[-1])
                cands.extend([zh_tw, orig, en_clean])
                return _dedup_list(cands)
            if source_name == "javgg":
                if is_title or len(core_ja) >= 2:
                    return _dedup_list([ja_pair, en_pair, ja_single, en_single, tw_pair, zh_pair, short_orig])
                return _dedup_list([ja, en_clean or en, zh_tw, orig])
            if source_name == "javhd":
                if intent.get("actresses"):
                    return _dedup_list([en_pair or en, ja_pair or ja, ja_single, short_orig or orig])
                if is_title or len(core_ja) >= 2:
                    return _dedup_list([ja_pair, en_pair, ja_single, en_single, en_second, short_orig])
                return _dedup_list([ja, en_clean or en, zh_tw, orig])
            if source_name == "iwara":
                if zone == "anime3d":
                    return _dedup_list([ja_pair or ja, en_pair or en, ja_single, short_orig or orig])
                return _dedup_list([en_pair or en, ja_pair or ja])

        if source_name in ORIGINAL_SOURCES:
            return [orig]
        return [en]

    def query_for_source(self, source_name: str, trans: dict, zone: str = "all") -> str:
        cands = self.queries_for_source(source_name, trans, zone=zone)
        return cands[0] if cands else trans["orig"]
