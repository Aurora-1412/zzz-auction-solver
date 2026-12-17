"""Local observations only. Human labels and solver outputs stay separate."""
from datetime import datetime
import hashlib,json,logging,shutil
import cv2
from auction.history import quota as quota94
import numpy as np

STAGES={'线索购买','线索拍卖','公共线索','线索记录','表格','藏品详情','查看盘面','最终拍卖','竞拍界面','结算'}
FIELDS=('stats','verified_stats','text','skill_text','confirmed_text','confirmed_reveals',
        'clue_sources','unparsed8','offers','marks','record_marks','record_outlines',
        'board_complete','rows','reference','detail_cards','final_ready','total','roles')
def primitive(v):
    if isinstance(v,np.generic):return v.item()
    if isinstance(v,(set,frozenset)):return sorted(v)
    if isinstance(v,np.ndarray):return v.tolist() if v.size<400 else None
    return str(v)

def encode(obj):
    return json.dumps(obj,ensure_ascii=False,default=primitive,separators=(',',':'))

def capture(frame,reader=None,image=None):
    if not frame or frame.get('stage') not in STAGES:return
    # Freeze OCR before the calculator merges previous purchases or applies user locks.
    raw={k:frame[k] for k in FIELDS if k in frame}
    raw['lines']=list(frame.get('ocr_lines',[]))
    if reader is not None and frame['stage'] in ('线索购买','线索拍卖','公共线索'):
        seen={l.get('slot') for l in raw['lines']}
        for slot,top in enumerate((201,) if frame['stage']=='公共线索' else (201,346,493),1):
            if slot in seen:continue
            text,conf=reader.read(image[top+6:top+62,903:1202])
            # Unawarded offers must never enter the model as known receipts.
            raw['lines'].append(dict(text=text,confidence=conf,slot=slot,display_only=True,
                                     box=[903,top+6,1202,top+62]))
    return json.loads(encode(raw))

def write(folder,event,pending,digest,image):
    folder.mkdir(exist_ok=True,parents=True)
    if shutil.disk_usage(folder).free < 512*1024*1024:raise OSError('剩余空间不足，暂停线索记录')
    if event['stage']=='结算':
        event['image']='结算.png' if (folder/'结算.png').is_file() else None
    elif digest in pending.images or image is not None:
        event['image']=pending.remember(digest,image)
    text=encode(event)+'\n'
    quota94.reserve(folder.parent,len(text.encode('utf8')),quota94.LOG_LIMIT)
    with (folder/'线索.jsonl').open('a',encoding='utf8') as fp:
        fp.write(text)

def observe(archive,calc,frame,raw,image):
    if raw is None or not archive.collect:return
    stage=frame['stage']
    if stage=='结算':
        if archive.folder is None:return
    else:
        if calc.previous_stage=='结算':return
        archive.begin()
    turn=frame.get('turn') or calc.session.turn or archive.last_turn
    if turn:archive.last_turn=turn
    state=calc.last_input8 if stage!='结算' else None
    event=dict(schema=1,game=archive.folder.name,turn=turn,stage=stage,
               entry=calc.room_choice or calc.detected_entry or archive.entry,
               raw=raw,locks=calc.locks,automatic=calc.auto_snapshot,
               conditions=calc.conditions8,facts=state.facts if state else (),
               tiles=state.tiles if state else (),anchors=state.space.anchors if state and state.space else (),
               label_status='unreviewed')
    # Clues use viewport crops. The receipt refers to the existing settlement image.
    # Crop coordinates of each OCR line are relative to this image.
    x,y,x2,y2=(0,0,0,0) if stage=='结算' else (162,115,1224,710)
    roi=image[y:y2,x:x2]
    for line in raw['lines']:
        a,b,c,d=line['box']
        line['box']=[a-x,b-y,c-x,d-y]
    event['origin']=[x,y]
    # Text confidences, countdowns and offer timers should not create extra samples.
    signature=[turn,stage,event['facts'],event['locks'],event['conditions'],event['anchors'],
               raw.get('text'),raw.get('stats'),raw.get('verified_stats'),raw.get('skill_text'),
               raw.get('confirmed_reveals'),raw.get('unparsed8'),raw.get('reference'),
               raw.get('final_ready'),raw.get('total'),raw.get('detail_cards'),
               [(t['text'],t.get('slot')) for t in raw['lines']],
               [[o.get(k) for k in ('id','text','obtained','won','who')] for o in raw.get('offers') or []],
               [[m.get(k) for k in ('x','y','w','h','q','cat','id','dashed')] for m in raw.get('marks') or raw.get('record_marks') or []]]
    key=encode(signature)
    # Rescue changed card text even when recognition returned nothing.
    thumb=None
    if stage in ('线索购买','线索拍卖','公共线索','线索记录'):
        thumb=cv2.resize(image[152:642,765:1200],(128,144),interpolation=cv2.INTER_AREA)
    if archive.last_key==key:
        if thumb is None or archive.last_thumb is None:return
        delta=cv2.absdiff(thumb,archive.last_thumb).max(axis=2)
        if np.count_nonzero(delta>42)<65:return
    archive.last_key=key
    archive.last_thumb=thumb
    archive.event_no+=1
    # Only the first observation per phase and each new numeric clue need an image.
    # Every distinct OCR event still goes into the text log.
    tag=(turn,stage,encode(raw.get('stats') or []),encode(raw.get('verified_stats') or []))
    take=stage not in ('结算','最终拍卖','竞拍界面') and tag not in archive.captured and len(archive.captured)<48
    if take:archive.captured.add(tag)
    digest=hashlib.blake2s(roi.tobytes(),digest_size=12).hexdigest() if take or stage!='结算' else None
    event.update(seq=archive.event_no,time=datetime.now().astimezone().isoformat(timespec='milliseconds'),image=None)
    archive.submit(write,archive.folder,json.loads(encode(event)),archive.pending,digest,roi.copy() if take else None)
