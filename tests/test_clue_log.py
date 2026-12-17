import tempfile,unittest,json
from pathlib import Path
from unittest.mock import patch
import numpy as np
from auction.history import clue_log
from auction.history import archive as audit3
from auction.app import Calculator

class LogTests(unittest.TestCase):
 def test_events(self):
  with tempfile.TemporaryDirectory() as tmp,patch.object(audit3,'ROOT',Path(tmp).resolve()/'对局'):
   a=audit3.Archive(); a.set_collect(True); c=Calculator()
   c.room_choice=50000
   im=np.zeros((800,1280,3),np.uint8)
   f=dict(stage='公共线索',turn=1,ocr_lines=[dict(box=[903,207,1202,263],confidence=.4,text='低置信')])
   for _ in range(3):clue_log.observe(a,c,f,clue_log.capture(f),im)
   self.assertEqual(a.event_no,1)
   self.assertEqual(f['ocr_lines'][0]['box'][0],903)
   first=a.folder
   c.locks=(('Z','件数','0'),)
   clue_log.observe(a,c,f,clue_log.capture(f),im)
   a.settle(100000,50000,im)
   done=dict(stage='结算',final_ready=True,total=100000)
   clue_log.observe(a,c,done,clue_log.capture(done),im)
   a.reset()
   clue_log.observe(a,c,f,clue_log.capture(f),im)
   self.assertNotEqual(a.folder,first)
   a.collect=False
   clue_log.observe(a,c,done,clue_log.capture(done),im)
   self.assertEqual(a.event_no,1)
   audit3.POOL.submit(lambda:None).result()
   self.assertFalse(a.error)
   events=list(map(json.loads,(first/'线索.jsonl').read_text('utf8').splitlines()))
   self.assertEqual(len(events),3)
   self.assertTrue(all((first/e['image']).exists() for e in events))
   self.assertEqual(events[0]['raw']['lines'][0]['text'],'低置信')
   self.assertEqual(events[-1]['raw']['total'],100000)
   self.assertFalse(json.loads((first/'gt.json').read_text('utf8'))['confirmed'])
   self.assertIsNone(clue_log.capture({'stage':'选场'}))
