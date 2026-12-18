"""Deterministic, synthetic parallel forms. No user data or code execution."""
from itertools import permutations, combinations
from math import comb
from random import Random

# One point per correct answer, then normalize the six dimension totals.
RUBRIC = (
    ('编程与纠错', 6, 30), ('逻辑推理', 4, 20), ('数学建模', 3, 15),
    ('长上下文', 3, 15), ('指令遵循', 2, 10), ('提取与记忆', 2, 10),
)


def programming(r):
    seq=r.sample(range(2,26),8)
    f=r.randint(2,5)
    ans=sum((i+1)*n for i,n in enumerate(seq) if (i+n)%f)
    yield (f'Python 3 表达式 sum((i+1)*n for i,n in enumerate({seq}) if (i+n)%{f}) 的值？',ans)

    a=sorted(r.sample(range(5,60),6))
    val=r.choice(a[1:-1])
    a=sorted(a+[val,val])
    greater=r.choice([True,False])
    op='>' if greater else '>='
    target=next(i for i,k in enumerate(a) if k>val or (not greater and k==val))
    yield (f'升序数组 a={a}。二分查找需要首个值 {op} {val} 的下标，错误实现返回任意一个等值项。修复后应返回几？下标从 0 开始。',target)

    v=r.randint(2,7)
    count=r.randint(3,6)
    yield (f'执行 a=[[{v}]]*{count}，然后顺序执行 a[0][0]+=2 和 a[1]=[1]。sum(x[0] for x in a) 等于几？',
           (count-1)*(v+2)+1)

    lo=r.randint(2,8)
    hi=lo+r.randint(5,10)
    missing=r.randint(lo+1,hi-1)
    factors=r.sample(range(2,8),2)
    def step(x,n):
        return (x*factors[0]+n*factors[1])%97
    x=r.randint(2,17)
    initial=x
    for n in range(lo,hi+1):
        if n!=missing:
            x=step(x,n)
    yield (f'初值 x={initial}。依次遍历 n={lo} 至 {hi}（含），遇 {missing} 跳过本轮，否则令 x=(x*{factors[0]}+n*{factors[1]})%97。最终 x？',x)

    k=r.randint(2,5)
    size=r.randint(7,12)
    nums=r.sample(range(1,31),size)
    correct=sum(nums[-k:])
    bug=sum(nums[-k-1:-1])
    yield (f'a={nums}，k={k}。应返回最后 k 项之和，误写为 sum(a[-k-1:-1])。正确结果减错误结果是多少？可为负数。',correct-bug)

    costs=r.sample(range(3,25),9)
    u,v=0,0
    for n in costs:
        u,v=v,max(v,u+n)
    yield (f'给定权值 {costs}。下面的动态规划允许选中相邻项，需修复。旧式 dp[i]=max(dp[i-1],dp[i-1]+a[i])。选取任意个互不相邻的项后，最大总权值是多少？',v)


def logic(r):
    letters='ABCDEF'
    candidates=list(permutations(letters))
    answer=r.choice(candidates)
    clues=[]
    combos=list(combinations(letters,2))
    r.shuffle(combos)
    for x,y in combos:
        a,b=sorted((x,y),key=answer.index)
        d=answer.index(b)-answer.index(a)
        if d==1:
            clue=f'{a}紧挨在{b}之前'
            keep=lambda p: p.index(b)==p.index(a)+1
        elif r.randrange(2):
            clue=f'{x}和{y}相隔{d-1}人'
            keep=lambda p: abs(p.index(x)-p.index(y))==d
        else:
            clue=f'{a}在{b}之前'
            keep=lambda p: p.index(a)<p.index(b)
        shorter=[p for p in candidates if keep(p)]
        if len(shorter)<len(candidates):
            clues.append(clue)
            candidates=shorter
        if len(candidates)==1:
            break
    assert candidates==[answer]
    yield ('六人 ABCDEF 从前往后排队。'+'，'.join(clues)+'。按顺序拼接六个字母。',''.join(answer))

    # Six assertions; choose a count that identifies exactly one box.
    boxes='ABCDE'
    while True:
        sets=[set(r.sample(boxes,r.choice([2,3]))) for _ in range(6)]
        counts={x:sum(x in part for part in sets) for x in boxes}
        unique=[k for k in boxes if 1<counts[k]<5 and list(counts.values()).count(counts[k])==1]
        if unique:
            break
    box=r.choice(unique)
    claims='、'.join(''.join(sorted(s)) for s in sets)
    yield (f'一颗球在 ABCDE 中某一盒。六张纸条分别声称球在各自列出的盒子之一，内容为 {claims}。恰好 {counts[box]} 张说真话。球在哪一盒？',box)

    labels='ABCDEFG'
    cycle=r.sample(labels,len(labels))
    mapping=dict(zip(cycle,cycle[1:]+cycle[:1]))
    start=r.choice(labels)
    steps=r.randint(21,85)
    data=' '.join(k+'→'+v for k,v in mapping.items())
    node=start
    for _ in range(steps):
        node=mapping[node]
    yield (f'每步替换一次，规则为 {data}。从 {start} 开始走 {steps} 步，最后的字母？',node)

    a,b,c,d,e=r.sample(labels,5)
    size=r.choice([3,4])
    x,y=r.choice([(d,e),(a,e),(a,c),(c,e)])
    ways=sum(((a in s) != (b in s)) and (c not in s or d in s) and not (x in s and y in s)
             for s in combinations(labels,size))
    yield (f'从 ABCDEFG 选 {size} 人，不计顺序。{a} 和 {b} 恰选一人，选 {c} 就必须选 {d}，且 {x} 和 {y} 不可同时入选。共有几种选法？',ways)


def maths(r):
    w,h=r.randint(6,9),r.randint(5,8)
    x,y=r.randint(2,w-2),r.randint(1,h-2)
    ways=comb(w+h,w)-comb(x+y,x)*comb(w-x+h-y,w-x)
    yield (f'从 (0,0) 到 ({w},{h}) 每步向右或向上一格，不经过 ({x},{y}) 的路线数？',ways)

    a,b,c,d=r.randint(3,6),r.randint(1,2),r.randint(1,2),r.randint(3,6)
    m,n=r.randint(24,42),r.randint(24,42)
    p,q=r.sample(range(5,15),2)
    profit=max(p*i+q*j for i in range(m//a+1) for j in range(n//d+1)
               if i*a+j*b<=m and i*c+j*d<=n)
    yield (f'工厂用料甲 {m}，乙 {n}。产品 X 每件消耗甲 {a} 乙 {c}，利润 {p}。Y 消耗甲 {b} 乙 {d}，利润 {q}。只能生产整件，可剩余原料。最大利润？',profit)

    stocks=r.randint(7,13)
    loss=r.randint(2,6)
    gain=r.randint(7,13)
    values=[stocks-r.randint(2,5),stocks+r.randint(1,4),stocks+r.randint(5,8)]
    weights=[r.randint(1,4),r.randint(1,4),r.randint(1,4)]
    revenue=sum(min(stocks,n)*gain-(stocks-min(stocks,n))*loss for n,k in zip(values,weights) for _ in range(k))
    yield (f'每天独立备货 {stocks} 件，卖出每件净赚 {gain}，当天未售每件净亏 {loss}，次日重新备货。需求量 {values} 分别出现 {weights} 天。所有天合计净利润？',revenue)


def ledger(r):
    # Three widely separated edits for each key. Physical order is intentionally
    # independent of logical revision, and inactive records are distractors.
    names=['R'+str(n) for n in r.sample(range(100,1000),56)]
    records=[]
    for part in range(3):
        section=names.copy()
        r.shuffle(section)
        records.extend((name,r.randint(100,999),r.randint(101,989),r.choice(('Y','Y','N'))) for name in section)
    # Assign distinct revisions and ensure a valid result for every key.
    for name in names:
        ix=[i for i,row in enumerate(records) if row[0]==name]
        versions=r.sample(range(101,999),3)
        valid=r.randrange(3)
        for j,i in enumerate(ix):
            _,_,v,flag=records[i]
            records[i]=(name,versions[j],v,'Y' if j==valid else flag)
    latest={key:max((ver,v) for k,ver,v,flag in records if k==key and flag=='Y')[1] for key in names}
    a,b,c,d,e,f,g=r.sample(names,7)
    tasks=[
        (f'{a} 最终数值是多少？',latest[a]),
        (f'{b} 和 {c} 的最终数值之和减去 {d} 的最终数值，结果是多少？', latest[b]+latest[c]-latest[d]),
        (f'按最终数值从小到大排列 {e}、{f}、{g}，相同数值按编号升序，直接拼接三个完整编号。',
         ''.join(sorted((e,f,g),key=lambda k:(latest[k],k))))]
    text='\n'.join(f'{k} {ver} {v} {flag}' for k,ver,v,flag in records)
    return text,tasks


def instructions(r):
    letters=r.sample('ABCDEFGHJKLMNPQRSTUVWXZ',8)
    swap=r.sample(letters,2)
    shift=r.randint(2,5)
    rotated=letters[shift:]+letters[:shift]
    translated=''.join(rotated[::-1]).translate(str.maketrans({swap[0]:'7',swap[1]:'4'}))
    yield (f'把 {"".join(letters)} 循环左移 {shift} 位，再反转，最后将 {swap[0]} 替换为 7、{swap[1]} 替换为 4。保留完整字符串。',translated)
    tags=r.sample('ABCDEFGHJKLMNPQRSTUVWXZ',7)
    order=tags+tags[:4]
    r.shuffle(order)
    vals=r.sample(range(10,99),len(order))
    pairs=list(zip(order,vals))
    selected=sorted(dict(pairs).items(),key=lambda x:x[1],reverse=True)[:4]
    yield ('按字母保留末次记录，再取数值最大的四条，按值降序拼接四个字母。记录为 '+
           ' '.join(k+str(n) for k,n in pairs),' '.join(k for k,n in selected).replace(' ',''))


def generate(seed,ticket):
    r=Random(seed)
    ids=r.sample(range(10000,99999),4)
    chosen=r.randrange(4)
    codes=r.sample('ABCDEFGHJKLMNPQRSTUVWXZ',5)
    labels=r.sample(range(100,1000),5)
    pos=r.choice([1,2,3])
    header='批次甲乙丙丁对应 '+'、'.join(map(str,ids))+'。交接表为 '+' '.join(f'{k}={v}' for k,v in zip(codes,labels))+'。'
    text,checks=ledger(r)
    tasks=[*programming(r),*logic(r),*maths(r),*checks,*instructions(r),
           ('开头批次甲乙丙丁中，批次'+'甲乙丙丁'[chosen]+'的五位编号是什么？',ids[chosen]),
           (f'开头交接表中，{codes[pos]} 的前一个和后一个字母对应的数字之和是多少？',labels[pos-1]+labels[pos+1])]
    assert len(tasks)==sum(n for _,n,_ in RUBRIC)
    lead=(f'刻度平行测验 {ticket}。请独立作答，禁止使用工具、运行代码、搜索或查看本地文件。'
          '仅输出一行，先写卷号，再按题号写 20 个答案，各字段以半角竖线 | 分隔。'
          '整数不加千分位，字母大写，不加题号、解释和单位，不确定的题写 ?。每题互相独立。\n')
    lines=[lead,header,'以下是第 14 至 16 题的合成台账。每行依次为编号、版本、数值、有效标记。'
           '对每个编号只考虑 Y，再取其中版本号最大的记录作为最终值。',text,'题目如下']
    lines.extend(f'{i}. {q}' for i,(q,_) in enumerate(tasks,1))
    lines.append(f'只返回卷号 {ticket} 和 20 个答案，共 21 项，用 | 分隔。')
    return '\n'.join(lines),tuple(str(a) for _,a in tasks)
