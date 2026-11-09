import json,sys
sys.path.insert(0,'scripts')
import docx_ocr as D
for B,res in [('33109','out/33109_mavo_lenusach_hamishna_ocr.json'),('33110','out/33110_mavo_lenusach_hamishna_vol2_ocr.json'),('40975','out/40975_mevoot_latsifrut_haamoraim_ocr.json')]:
    L=json.load(open(f'data/{B}/lines.json'));H=json.load(open(f'data/{B}/hyp_ctc_v0.json',encoding='utf8'));P=json.load(open(res,encoding='utf8'))
    miss=0; ex=[]; notes=linked=0
    for pg in sorted(L,key=int):
        pn=P[str(int(pg))]['page']; ls=D.page_lines(L,H,pg,pn); z=D.split_zone(ls)
        bl=[l for i,l in enumerate(ls[:z]) if i>=0.6*len(ls) and D.FNLINE.match(l['text']) and l['text'].startswith('1)')]
        if bl: miss+=1; ex.append((pn,bl[0]['text'][:25]))
        nums=sorted({D.FNLINE.match(l['text']).group(1) for l in ls[z:] if D.FNLINE.match(l['text'])},key=int)
        m=D.link(D.tokens([D.join(pl) for pl,_ in D.paragraphs(ls[:z])]),nums); notes+=len(nums); linked+=len(m)
    print(B,'notes',notes,'linked',linked,'| pages with a "1)" line left in lower body:',miss, ex[:6])
