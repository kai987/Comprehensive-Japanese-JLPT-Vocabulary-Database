/** Display-only labels for JMdict DTD entities. Never modify source senses or fingerprints. */
const labels:Record<string,string>={
 form:'正式、郑重用语',col:'口语',sl:'俚语',arch:'古语',obs:'废语',rare:'罕用',dated:'过时用语',fam:'熟人间用语',hon:'敬语',hum:'谦让语',pol:'礼貌用语',vulg:'粗俗用语',derog:'贬义',joc:'诙谐用语',euph:'委婉语',uk:'通常用假名书写',uK:'通常用汉字书写',abbr:'缩略语',id:'惯用语',proverb:'谚语',manga:'漫画用语',net:'网络用语','on-mim':'拟声拟态词',male:'男性用语',fem:'女性用语',child:'儿童用语',poet:'诗歌用语',lit:'文学用语',hist:'历史用语',X:'成人用语',sens:'敏感表达',chn:'儿童用语',yoji:'四字熟语',ateji:'当て字',ik:'不规则假名',iK:'不规则汉字',io:'不规则写法',oK:'旧式汉字',ok:'旧式假名',
 comp:'计算机',math:'数学',med:'医学',ling:'语言学',law:'法律',econ:'经济',bus:'商业',fin:'金融',physics:'物理',chem:'化学',biol:'生物学',food:'饮食',sports:'体育',Buddh:'佛教',MA:'武术',mil:'军事',music:'音乐',sumo:'相扑',baseb:'棒球',anat:'解剖学',bot:'植物学',zool:'动物学',astron:'天文学',geol:'地质学',archit:'建筑学',elec:'电气',engr:'工程',agric:'农业',psych:'心理学',pharm:'药学',aviat:'航空',genet:'遗传学',logic:'逻辑学',phil:'哲学',Shinto:'神道',
 ksb:'关西方言',ktb:'关东方言',kyb:'京都方言',osb:'大阪方言',hob:'北海道方言',thb:'东北方言',tsb:'土佐方言',kyu:'九州方言',rkb:'琉球方言',nab:'长野方言',bra:'巴西日语'
};
export function displayNote(value:string):string{
 const match=/^&([A-Za-z0-9_-]+);$/.exec(value);
 return match?(labels[match[1]!]??('JMdict 用法标记：'+match[1])):value;
}
export const referenceReason={unmatched:'义项内容未完全匹配',ambiguous:'存在多个可能义项',restricted_review:'表记或读音适用范围待核对'} as const;
