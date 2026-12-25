#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""搜索意图与简/繁/日/英跨语言词典扩展。仅在按需日文扩展或翻译标题时调用 GTX。"""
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
    r"(?<![a-z0-9])(?!(?:part|vol|ep|scene|hd|uhd|full|top|video|vr|mp)[-_ ]?\d)"
    r"(?:FC2[-_\s]?PPV[-_\s]?\d{5,8}|[a-z]{2,6}[-_\s]?\d{2,6}|"
    r"\d{6}[-_]\d{2,3})(?![a-z0-9])",
    re.I | re.ASCII,
)


def normalize_code(code: str) -> str:
    return re.sub(r"[-_\s]", "", code).upper()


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
    "福利姬": "cosplay amateur",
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
    "国产": "chinese amateur",
    "國產": "chinese amateur",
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
    "反差": "amateur",
    "反差婊": "amateur",
    "露出": "public flashing",
    "户外": "outdoor",
    "温泉": "onsen",
    "按摩": "massage",
    "原神": "genshin impact",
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
    "2b": "2b nier",
    "2B": "2b nier",
    "不知火舞": "mai shiranui",
    "春丽": "chun li",
    "初音": "hatsune miku",
    "时崎狂三": "kurumi tokisaki",
}

# 额外英文同义候选（仅用于相关度打分，不污染海外站主搜索串）
ZH_EN_EXTRA: dict[str, list[str]] = {
    "黑丝": ["pantyhose", "black pantyhose", "stockings"],
    "白丝": ["white pantyhose", "stockings"],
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
}

# 中→日高频媒体题材与二次元词典（首项为最常用的日文检索主词）
ZH_JA_DICT: dict[str, list[str]] = {
    "黑丝": ["黒スト", "パンスト", "黒タイツ", "ストッキング"],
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
    "女上司": ["女上司", "OL"],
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

ORIGINAL_SOURCES = {"tg_jisou", "tg_web", "web_search", "missav", "netflav", "javhd", "javgg"}
_EN_WORDS = {word for phrase in ZH_EN_DICT.values() for word in phrase.split()}
_EN_WORDS.update({"cosplay", "porn", "video", "asian", "jav", "anime", "solo", "homemade", "hd"})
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


def _terms(text: str):
    """按词典拆分完整复合词（支持题材+女优组合）；只命中部分的名字原样保留。"""
    for word in re.split(r"[\s,，、/+]+", text):
        if not word:
            continue
        wl = word.lower()
        if wl in _ACTRESS_LC:
            yield word, "actress"
            continue
        matches = list(_DICT_PATTERN.finditer(word))
        if matches and sum(len(m[0]) for m in matches) == len(word):
            for m in matches:
                tok = m[0]
                tl = tok.lower()
                yield tok, ("actress" if tl in _ACTRESS_LC else "dict")
        else:
            yield word, "unknown"


class AutoTranslator:
    """线程安全、带内存缓存的跨语言智能搜片翻译器。"""

    def __init__(self, http_getter):
        self._get_http = http_getter
        self._cache: dict[tuple[str, str], tuple[float, str]] = {}
        self._lock = threading.Lock()
        self._ttl = 3600.0
        self._pool = concurrent.futures.ThreadPoolExecutor(max_workers=5, thread_name_prefix="prism-gtx")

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

    def expand_query(self, q: str, enabled: bool = True, need_ja: bool = False) -> dict:
        orig = (q or "").strip()
        text = unicodedata.normalize("NFKC", orig)
        match = JAV_CODE_RE.search(text)
        code = match[0].upper() if match else ""
        extra = (text[:match.start()] + " " + text[match.end():]).strip() if match else text
        tokens = list(_terms(extra))

        actresses = [w for w, tag in tokens if tag == "actress"]
        unknown_names = [w for w, tag in tokens if tag == "unknown" and (CJK_RE.search(w) or KANA_RE.search(w))]
        names = _dedup_list(actresses + unknown_names)

        if not text:
            kind = "empty"
        elif code:
            kind = "jav_code"
        elif names or "@" in text:
            kind = "creator_zh"
        elif CJK_RE.search(text):
            kind = "general_zh"
        elif re.fullmatch(r"[a-zA-Z][\w.-]*", text) and text.casefold() not in _EN_WORDS:
            kind = "creator_en"
        else:
            kind = "general_en"

        has_cjk = bool(CJK_RE.search(text))
        translate = enabled and has_cjk and not code
        zh_tw = to_traditional(orig) if has_cjk else orig

        term_groups: list[list[str]] = []
        term_meta: list[dict] = []
        en_parts: list[str] = []
        ja_parts: list[str] = []

        if code:
            term_groups.append([code])
            term_meta.append({"orig": code, "zh_tw": [], "ja": [], "en": [], "is_name": False})

        for word, tag in tokens:
            wl = word.lower()
            tw_word = to_traditional(word) if CJK_RE.search(word) else word
            tw_list = [tw_word] if tw_word and tw_word != word else []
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
                # 严格保护未知 creator_zh（如“柚子猫”），绝对不通过 GTX 直译为英文！
                en_primary = word
                if translate and need_ja and CJK_RE.search(word) and not word.startswith("@"):
                    gtx_ja = self._gtx(word, "ja")
                    if gtx_ja and gtx_ja != word:
                        ja_list = [gtx_ja]
                        ja_primary = gtx_ja
                    else:
                        ja_primary = tw_word or word
                elif has_cjk:
                    ja_primary = word

            group = _dedup_list([word, *tw_list, *ja_list, *en_list])
            if group not in term_groups:
                term_groups.append(group)
                term_meta.append({
                    "orig": word,
                    "zh_tw": _dedup_list([t for t in tw_list if t.casefold() != word.casefold()]),
                    "ja": _dedup_list([t for t in ja_list if t.casefold() != word.casefold()]),
                    "en": _dedup_list([t for t in en_list if t.casefold() != word.casefold()]),
                    "is_name": word in names or word.startswith("@"),
                })

            en_parts.append(en_primary)
            if ja_primary:
                ja_parts.append(ja_primary)

        en_query = " ".join(en_parts).strip() if translate else orig
        ja_query = " ".join(ja_parts).strip() if (translate and ja_parts) else ""
        # 无任何日文映射且未启用按需日译时，避免无意义地复制纯非日文原词
        if not need_ja and ja_query == orig and not any(m["ja"] for m in term_meta):
            ja_query = ""

        intent = {
            "type": kind,
            "code": code,
            "extra": extra if code else "",
            "terms": term_groups,
            "term_meta": term_meta,
            "names": names,
            "actresses": actresses,
        }
        used = bool((en_query and en_query != orig) or (ja_query and ja_query != orig))
        return {
            "orig": orig,
            "en": en_query or orig,
            "ja": ja_query,
            "zh_tw": zh_tw,
            "used": used,
            "term_groups": term_groups,
            "intent": intent,
        }

    # 兼容新旧调用名
    translate_query = expand_query

    def queries_for_source(self, source_name: str, trans: dict, zone: str = "all") -> list[str]:
        """按数据源语言特性返回有序候选检索词（最多保留主词 + 补充词）。"""
        intent = trans["intent"]
        orig = trans["orig"]
        if intent["code"]:
            return [intent["code"]]
        if source_name == "web_search" and (intent["type"] == "creator_en" or orig.startswith("@")):
            return [f'"{orig}"']

        en = trans.get("en") or orig
        ja = (trans.get("ja") or "").strip()
        zh_tw = (trans.get("zh_tw") or "").strip()
        has_cjk = bool(CJK_RE.search(orig))

        if source_name == "e621":
            return [" ".join(en.split()[:2]) if en.isascii() else en]
        if source_name == "rule34video":
            return [en]

        if has_cjk:
            if source_name == "missav":
                # MissAV /ja/ 保留原始日文标题与女优名；/cn/ 覆盖中字与繁简标题
                return _dedup_list([ja, zh_tw, orig])
            if source_name == "netflav":
                cands = [ja] if ja else []
                # Netflav type=title 为严格子串匹配，多词日文无结果时退到最具体的单个日文词
                ja_tokens = ja.split() if ja else []
                if len(ja_tokens) >= 2:
                    cands.append(ja_tokens[-1])
                cands.extend([zh_tw, orig])
                return _dedup_list(cands)
            if source_name == "javgg":
                return _dedup_list([ja, en, zh_tw, orig])
            if source_name == "javhd":
                if intent.get("actresses"):
                    return _dedup_list([en, ja, orig])
                return _dedup_list([ja, en, orig])
            if source_name == "iwara":
                if zone == "anime3d":
                    return _dedup_list([ja, en, orig])
                return _dedup_list([en, ja])

        if source_name in ORIGINAL_SOURCES:
            return [orig]
        return [en]

    def query_for_source(self, source_name: str, trans: dict, zone: str = "all") -> str:
        cands = self.queries_for_source(source_name, trans, zone=zone)
        return cands[0] if cands else trans["orig"]
