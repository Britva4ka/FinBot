import sqlite3
from decimal import Decimal
from datetime import date, timedelta

from categories import CATS, GROUPS, PARENT
import json

def connect(path):
    db = sqlite3.connect(path)
    db.executescript("""
    CREATE TABLE IF NOT EXISTS entries(
      id INTEGER PRIMARY KEY, batch INTEGER, approx INTEGER, day TEXT NOT NULL, category TEXT NOT NULL,
      cents INTEGER NOT NULL, void INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS budgets(category TEXT PRIMARY KEY, cap INTEGER, goal INTEGER);
    CREATE TABLE IF NOT EXISTS processed(id INTEGER PRIMARY KEY, reply TEXT NOT NULL);
    """)
    return db

def money(n):
    return f'{n/100:,.2f}'.replace(',', ' ').removesuffix('.00')+' ₴'

def period(today, name):
    first = today.replace(day=1)
    if name == 'today':
        return today,today
    if name == 'week':
        return today-timedelta(days=today.weekday()),today
    if name == 'previous':
        end = first-timedelta(days=1)
        return end.replace(day=1),end
    if name != 'month':
        raise ValueError
    return first,today

def handle(db, mid, obj, today):
    with db:
        row = db.execute('SELECT reply FROM processed WHERE id=?',(mid,)).fetchone()
        if row:
            return row[0]
        if obj.get('action')=='batch':
            items=obj['items']
            if not isinstance(items,list) or not 1<=len(items)<=50:
                raise ValueError
            replies=[]
            total=0
            for item in items:
                if not isinstance(item,dict) or item.get('action') not in ('expense','income'):
                    raise ValueError
                replies.append(apply(db,mid,item,today))
                total+=Decimal(str(item['amount']).replace(',','.'))
            if obj.get('receipt'):
                if any(i['action']!='expense' for i in items) or total!=Decimal(str(obj.get('total'))):
                    raise ValueError
            reply='\n'.join(replies)
            if len(items)>1 and all(i['action']=='expense' for i in items):
                reply+='\nВсего расходов '+money(int(total*100))
            if len(reply)>3900:
                raise ValueError
        else:
            reply = apply(db,mid,obj,today)
        db.execute('INSERT INTO processed VALUES(?,?)',(mid,reply))
        return reply

def apply(db,mid,obj,today):
    action = obj['action']
    cat = obj.get('category')
    if cat not in CATS:
        cat = 'Прочее'
    if action == 'undo':
        batch=db.execute('SELECT batch FROM entries WHERE void=0 ORDER BY id DESC LIMIT 1').fetchone()
        if not batch:
            return 'Пока нечего отменять.'
        count=db.execute('UPDATE entries SET void=1 WHERE batch=?',batch).rowcount
        return f'Отменил последнее сообщение. Записей отменено — {count}.'
    if action == 'report':
        name = obj.get('period','month')
        start,end = period(today,name)
        totals = dict(db.execute('SELECT category,sum(cents) FROM entries WHERE day BETWEEN ? AND ? AND void=0 GROUP BY category',(start.isoformat(),end.isoformat())))
        income = totals.pop('Доход',0)
        spent = -sum(totals.values())
        lines = [f'{start} — {end}',f'Доходы {money(income)} · расходы {money(spent)}',f'Разница {money(income-spent)}']
        if db.execute("SELECT 1 FROM entries WHERE void=0 AND approx=1 AND day BETWEEN ? AND ?",(str(start),str(end))).fetchone():
            lines.append("≈ В итогах есть примерные суммы")
        for group,cats in GROUPS.items():
            subtotal = -sum(totals.get(c,0) for c in cats)
            if subtotal:
                lines.append(f'{group} · {money(subtotal)}')
                lines.extend(f'  {c} — {money(-totals[c])}' for c in cats if c in totals)
        if name in ('month','previous'):
            for c,cap,goal in db.execute('SELECT * FROM budgets'):
                used = -totals.get(c,0)
                if cap:
                    lines.append(f'{c} · лимит {money(cap)}, '+(f'осталось {money(cap-used)}' if used<=cap else f'перерасход {money(used-cap)}'))
                if goal and used<goal:
                    lines.append(f'{c} · до цели {money(goal-used)}')
        return '\n'.join(lines)
    if action not in ('income','expense','cap','goal'):
        return 'Уточни, что записать и на какую сумму в гривнах. Можно также попросить отчёт.'
    value = Decimal(str(obj['amount']).replace(',','.'))*100
    if not value.is_finite() or not 0<value<=10**13 or value!=int(value):
        raise ValueError
    amount = int(value)
    if action in ('cap','goal'):
        if obj.get('category') not in CATS:
            raise ValueError
        cap,goal = db.execute('SELECT cap,goal FROM budgets WHERE category=?',(cat,)).fetchone() or (None,None)
        if action=='cap':
            cap=amount
        else:
            goal=amount
        if cap and goal and goal>cap:
            return 'Минимальная цель выше лимита. Уточни сумму.'
        db.execute('INSERT OR REPLACE INTO budgets VALUES(?,?,?)',(cat,cap,goal))
        label = 'Лимит' if action=='cap' else 'Минимальная цель'
        return f'{label} на каждый месяц · {cat} · {money(amount)}'
    day = date.fromisoformat(obj.get('day',today.isoformat()))
    if day>today:
        raise ValueError
    if action=='income':
        cat='Доход'
    else:
        amount=-amount
    approx=int(obj.get('approx') is True)
    db.execute('INSERT INTO entries(batch,approx,day,category,cents) VALUES(?,?,?,?,?)',(mid,approx,day.isoformat(),cat,amount))
    result = ('≈ ' if approx else '')+f'{day} · {cat} · {money(amount)}'
    budget = db.execute('SELECT cap FROM budgets WHERE category=?',(cat,)).fetchone()
    if budget and budget[0]:
        cap = budget[0]
        used = -db.execute('SELECT sum(cents) FROM entries WHERE category=? AND substr(day,1,7)=? AND void=0',(cat,day.isoformat()[:7])).fetchone()[0]
        if used+amount<cap<=used:
            result += '\nЛимит исчерпан.' if used==cap else f'\nПритормози, уже на {money(used-cap)} сверх лимита.'
        elif (used+amount)*5<cap*4<=used*5:
            result += f'\nУшло уже {used*100//cap}% лимита. До конца месяца осталось {money(cap-used)}.'
    return result
