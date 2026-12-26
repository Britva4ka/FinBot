from datetime import date
from ledger import connect, handle, CATS
import unittest
import bot

class Ledger(unittest.TestCase):
    def setUp(self):
        self.db=connect(':memory:')
        self.addCleanup(self.db.close)
    def send(self,i,a,n=170,**kw):
        return handle(self.db,i,dict(action=a,amount=n,category=CATS[1],**kw),date(2026,12,26))
    def test_budget(self):
        self.send(1,'cap',1000)
        self.send(2,'expense',650)
        self.assertIn('82%',self.send(3,'expense'))
        self.assertNotIn('%',self.send(4,'expense',10))
        self.assertIn('сверх',self.send(5,'expense',200))
    def test_balance(self):
        self.send(1,'income',1000)
        for _ in range(2):
            self.send(2,'expense','170,01')
        self.assertIn('829.99',self.send(3,'report'))
        self.send(4,'undo')
        self.assertIn('Разница 1 000',self.send(5,'report'))
    def test_month(self):
        self.send(1,'goal',500)
        self.send(2,'expense',300,day='2026-11-30')
        self.assertIn('до цели 500',self.send(3,'report'))
        self.assertIn('до цели 200',self.send(4,'report',period='previous'))
    def test_other(self):
        handle(self.db,1,dict(action='expense',amount=10),date(2026,12,26))
        self.assertIn('Прочее',self.send(2,'report'))
    def test_invalid(self):
        with self.assertRaises(ValueError):
            self.send(1,'expense',-5)
    def test_receipt(self):
        items=[dict(action='expense',amount=170,category='Продукты'),dict(action='expense',amount=5,category='Комиссии')]
        data=dict(action='batch',items=items,total=180,receipt=True)
        with self.assertRaises(ValueError):
            handle(self.db,1,data,date(2026,12,26))
        self.assertEqual(self.db.execute('select count(*) from entries').fetchone()[0],0)
        data['total']=175
        self.assertIn('175',handle(self.db,1,data,date(2026,12,26)))
        self.assertIn('Комиссии',self.send(2,'report'))
        self.send(3,'undo')
        self.assertNotIn('Комиссии',self.send(4,'report'))
    def test_isolation(self):
        from tempfile import TemporaryDirectory
        from contextlib import chdir,closing
        with TemporaryDirectory() as d,chdir(d),closing(bot.database(11)) as a,closing(bot.database(12)) as b:
            day=date(2026,12,26)
            handle(a,1,dict(action='expense',amount=350,approx=True),day)
            self.assertIn('≈',handle(a,2,dict(action='report'),day))
            self.assertNotIn('350',handle(b,2,dict(action='report'),day))
