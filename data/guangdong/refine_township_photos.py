# -*- coding: utf-8 -*-
"""对已抓取的乡镇照片做相关性复核：剔除明显跑题的检索结果并补抓。

不重跑卫星瓦片扫描，只处理照片字段，避免重复几百次影像请求。
"""
import json
import re
from pathlib import Path

import fetch_township_evidence as F

KEYWORDS = ('农田', '稻田', '耕地', '保田', '护田', '粮食', '丰收', '丝苗米', '果园', '鱼塘',
            '种植', '农业', '农村', '乡村', '菜地', '荷塘', '生态园', '农场', '春耕', '秋收',
            '插秧', '水稻', '荔枝', '龙眼', '蔬菜', '田野', '田园', '土地', '自然资源')
BAD = ('人事任免', '招聘', '干部', '会议', '通知公告')


def relevant(title):
    t = title or ''
    if any(b in t for b in BAD):
        return False
    return any(k in t for k in KEYWORDS)


def main():
    m = json.loads(F.OUT.read_text(encoding='utf-8'))
    changed = 0
    for t in m['townships']:
        good = [p for p in t.get('photos', []) if relevant(p.get('title'))]
        need = 2 - len(good)
        if need <= 0:
            t['photos'] = good
            continue
        # 用更短的查询再取一轮
        for q in (f"{t['district']}{t['name']} 农田 实景", f"{t['district']} {t['name']} 稻田 果园"):
            for e in F.sogou_photos(q, 8):
                if not relevant(e.get('title')) or not e.get('url'):
                    continue
                idx = len(good) + 1
                dest = F.PHOTO_DIR / f"{t['id']}_{idx}.jpg"
                meta = F.download_photo(e, dest)
                if meta:
                    good.append({'file': f"/township-photo/{t['id']}_{idx}.jpg",
                                 'title': e['title'], 'sourceUrl': e.get('sourceUrl', ''),
                                 'searchQuery': q, **meta})
                if len(good) >= 2:
                    break
            if len(good) >= 2:
                break
        t['photos'] = good
        changed += 1
        print('[refine]', t['name'], len(good), flush=True)

    good = [p for p in (m.get('college', {}).get('sample', {}).get('photos') or [])
            if relevant(p.get('title'))]
    if len(good) < 2:
        for e in F.sogou_photos('广州增城朱村 丝苗米 稻田 实景', 8):
            if not relevant(e.get('title')):
                continue
            idx = len(good) + 1
            dest = F.PHOTO_DIR / f"college_{idx}.jpg"
            meta = F.download_photo(e, dest)
            if meta:
                good.append({'file': f"/township-photo/college_{idx}.jpg",
                             'title': e['title'], 'sourceUrl': e.get('sourceUrl', ''), **meta})
            if len(good) >= 2:
                break
    m['college']['sample']['photos'] = good
    F.OUT.write_text(json.dumps(m, ensure_ascii=False, indent=2), encoding='utf-8')
    print('完成，重写', changed, '个镇街', flush=True)


if __name__ == '__main__':
    main()
