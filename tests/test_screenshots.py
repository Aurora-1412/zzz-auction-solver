import tempfile,unittest,json
from pathlib import Path
from unittest.mock import patch
import numpy as np
from auction.history import clue_log
from auction.history import archive as audit3
from auction.history import screenshots as shots
from auction.app import Calculator

class Screens(unittest.TestCase):
 def setUp(self):
    tmp=tempfile.TemporaryDirectory()
    self.addCleanup(tmp.cleanup)
    # macOS temporary roots may start with /var, a symlink to /private/var.
    self.root=Path(tmp.name).resolve()/'对局'
    p=patch.object(audit3,'ROOT',self.root);p.start();self.addCleanup(p.stop)
    self.addCleanup(self.wait)
    self.im=np.ones((800,1280,3),np.uint8)
 def wait(self):
    audit3.POOL.submit(lambda:None).result()
 def test_review_only_default(self):
    a=audit3.Archive()
    self.assertFalse(a.collect)
    a.record('公共线索',None,None)
    a.frame('揭晓前',self.im)
    a.settle(1000,50000,self.im)
    self.wait()
    first=a.folder
    self.assertEqual({p.name for p in first.iterdir()},{'gt.json','揭晓前.png','结算.png'})
    old=self.root/'20010101-000000-1000000'
    old.mkdir()
    audit3.dump(old/'gt.json',dict(total=1000,entry=50000,confirmed=False))
    a.reset();a.begin()
    self.assertTrue((first/'结算.png').exists())
    a.settle(2000,50000,self.im)
    self.wait()
    self.assertFalse(first.exists())
    self.assertTrue((old/'gt.json').is_file())
    self.assertTrue((a.folder/'结算.png').is_file())
    a.set_collect(True)
    self.assertTrue(audit3.Archive().collect)
    a.set_collect(False)
    self.assertFalse(audit3.Archive().collect)

 def test_trace_error_recovery(self):
    a=audit3.Archive()
    def write(fail):
        if fail:raise OSError('test limit')
    with self.assertLogs(level='ERROR'):
        a.submit(write,True).result()
    self.assertIn('test limit',a.error)
    a.submit(lambda:None).result()
    self.assertIn('test limit',a.error)
    a.submit(write,False).result()
    self.assertFalse(a.error)
    a.error='old'
    a.reset()
    self.assertFalse(a.error)

 def test_rotation(self):
    a=audit3.Archive();a.set_collect(True);c=Calculator()
    f=dict(stage='线索购买',turn=1,stats=[],text=['1'])
    def observe():
        clue_log.observe(a,c,f,clue_log.capture(f),self.im)
    observe()
    a.frame('揭晓前',self.im)
    first=a.folder
    self.wait()
    self.assertFalse(list(first.rglob('*.png')))
    a.settle(1000,50000,self.im)
    self.wait()
    self.assertFalse(a.error)
    self.assertEqual(len(list(first.rglob('*.png'))),3)
    for n in ['notes.png','001-01-线索购买.png','001-01-线索购买.npz']:(first/n).write_bytes(b'keep')
    a.reset();observe()
    self.wait()
    self.assertTrue((first/'结算.png').is_file())
    a.reset();observe()
    second=a.folder
    a.settle(2200,50000,self.im)
    self.wait()
    self.assertFalse(a.error)
    self.assertEqual(len(list(second.rglob('*.png'))),2)
    self.assertEqual([p.name for p in first.rglob('*.png')],['notes.png'])
    for n in ('gt.json','线索.jsonl','001-01-线索购买.npz'):self.assertTrue((first/n).exists())
    shots.prune(self.root)
    self.assertTrue((second/'结算.png').exists())
 def test_no_receipt(self):
    old=self.root/'20010101-000000-1000000';old.mkdir(parents=True)
    pre=old/'揭晓前.png';pre.write_bytes(b'old')
    shots.prune(self.root)
    self.assertTrue(pre.is_file())
    a=audit3.Archive();a.begin();a.settle(2400,50000,None);self.wait()
    self.assertTrue(pre.is_file())
    a.reset();a.begin();a.settle(2100,50000,self.im);self.wait()
    self.assertFalse(pre.exists())
 def test_compact_clues(self):
    a=audit3.Archive();a.set_collect(True);c=Calculator()
    for j in range(5):
        f=dict(stage='公共线索',turn=1,text=[str(j)])
        clue_log.observe(a,c,f,clue_log.capture(f),self.im+j)
    a.settle(8800,50000,self.im)
    self.wait()
    self.assertFalse(a.error)
    self.assertEqual(len(list(a.folder.rglob('*.png'))),2)
    events=list(map(json.loads,(a.folder/'线索.jsonl').read_text('utf8').splitlines()))
    self.assertEqual(len(events),5)
    self.assertEqual(sum(bool(e['image']) for e in events),1)


 def test_leftover_receipt_after_restart(self):
    a=audit3.Archive();a.begin();a.frame('揭晓前',self.im);a.settle(2000000,50000,self.im)
    self.wait()
    c=Calculator(self.root.parent/'上局结算.json',self.root.parent/'上一盘.json')
    c.last_image=self.im
    f=dict(stage='结算',final_ready=True,total=2000000)
    for _ in range(3):
        c.settlement(f)
        clue_log.observe(c.archive3,c,f,clue_log.capture(f),self.im)
    self.wait()
    self.assertIsNone(c.archive3.folder)
    self.assertEqual(list(self.root.iterdir()),[a.folder])
    self.assertEqual(len(list(a.folder.glob('*.png'))),2)
    # Same total in a genuinely new game should still rotate normally.
    c.archive3.frame('揭晓前',self.im)
    c.archive3.settle(2000000,50000,self.im)
    self.wait()
    self.assertFalse((a.folder/'结算.png').exists())
    self.assertTrue((c.archive3.folder/'结算.png').is_file())
