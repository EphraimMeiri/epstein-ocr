"""Build paginated offline reading editions from Word text and editorial span annotations."""
from bisect import bisect_left
from collections import defaultdict
from copy import deepcopy
from difflib import SequenceMatcher
from html import escape
import json
from pathlib import Path
import re
from zipfile import ZipFile

from lxml import etree, html
if __package__:
    from .epstein_evidence_pass import refine
else:
    from epstein_evidence_pass import refine

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
OUT = ROOT / "out"
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
BOOKS = {
    "mevo": ("*33109*.new.docx", "מבוא לנוסח המשנה", ["mevo_volume1", "mevo_volume2"]),
    "tannaim": ("37790*.new.docx", "מבואות לספרות התנאים", ["epstein_tannaim"]),
    "amoraim": ("38176*.docx", "מבואות לספרות האמוראים", ["epstein_amoraim"]),
    "tohorot": ("69850*.docx", "פירוש הגאונים לסדר טהרות", ["epstein_69850"]),
    "mekhilta": ("14131*.docx", "מכילתא דרבי שמעון בן יוחאי", ["epstein_14131"]),
}
CSS = """*{box-sizing:border-box}html{scroll-padding:2em}body{margin:auto;max-width:54rem;padding:1.8rem 1.1rem 5rem;background:#fcfaf5;color:#28251f;font:1.18rem/1.9 David,serif}nav,summary,button,small,form{font:1rem/1.6 Arial,sans-serif}a,summary{color:#714f29}nav{padding:1em 0;border-block-end:1px solid #cdc4b6}h1,h2,h3{line-height:1.35}summary,button{cursor:pointer}details{border-inline-start:3px solid #beab91;background:#f3eee5;margin:.55em 0;padding:.35em .85em}p{margin:.65em 0;white-space:pre-wrap}sup{font: .72em Arial,sans-serif;line-height:0}.marker{color:#765e44;font:.84em Arial,sans-serif}aside{font-size:1rem}aside p{display:inline}li{margin:.25em 0}button,input{font:inherit}button{padding:.12em .55em}footer{margin-block-start:2em}"""
REVEAL = """function reveal(){let e=document.getElementById(location.hash.slice(1));if(!e)return;for(let p=e;p;p=p.parentElement){if(p.tagName==='DETAILS')p.open=true}e.scrollIntoView()}addEventListener('hashchange',reveal);if(location.hash)reveal();"""


def text(node):
    return ''.join(t.text or '' for t in node.iter(W+'t'))


def style(node, kind):
    s = node.find(f'{W}{kind}Pr/{W}{kind}Style')
    return s.get(W+'val','') if s is not None else ''


def printed_contents(paras):
    for p in paras[:280]:
        if style(p,'p')!='TocLine':
            continue
        label=[]
        refs=[]
        field=label
        for r in p.iter(W+'r'):
            if r.find(W+'tab') is not None:
                field=refs
            field.append(text(r))
        caption=''.join(label).strip()
        numbers=''.join(refs).strip()
        match=re.fullmatch(r'(\d{1,4})(?:\s*[–-]\s*\d{1,4})?',numbers)
        if match and caption:
            major=bool(re.match(r'^[IVXL]+\.',re.sub('[\u202a-\u202e]','',caption)))
            yield caption,numbers,match[1],major


def match_contents(paras,pages,entries):
    def words(s):
        return ''.join(re.findall('[א-ת]',s))
    matches={}
    for caption,_,number,major in entries:
        i=pages.get('page-'+number)
        if i is None:
            continue
        until=pages.get('page-'+str(int(number)+1),i+24)
        target=words(caption)
        if len(target)<4:
            continue
        best=None
        for j in range(max(280,i-1),min(len(paras),until+2)):
            raw=text(paras[j])
            if len(raw)>135:
                continue
            candidate=words(raw)
            score=SequenceMatcher(None,candidate,target,autojunk=False).ratio()
            if score>=.86 and (best is None or score>best[0]):
                best=(score,j)
        if best:
            matches[best[1]]=2 if major else 3
    return matches


def link(href, label):
    return f'<a href="{escape(href,quote=True)}">{escape(label)}</a>'


def group_examples(tree):
    """Combine consecutive complete example paragraphs that share an editorial label."""
    main=tree.find('body/main')
    if main is None:
        return
    previous=None
    for row in list(main):
        if row.get('data-p') is None or len(row)!=1 or row[0].tag!='details':
            previous=None
            continue
        detail=row[0]
        if previous is not None and previous.findtext('summary')==detail.findtext('summary'):
            previous.append(row)
            for p in list(detail)[1:]:
                row.append(p)
            row.remove(detail)
        else:
            main.insert(main.index(row),detail)
            detail.append(row)
            for p in list(detail)[1:-1]:
                row.append(p)
            previous=detail
    sequence=[]
    for row in [*main,None]:
        if row is not None and row.tag=='details' and row.get('class')=='example':
            sequence.append(row)
            continue
        if len(sequence)>=3:
            group=html.Element('details',{'class':'example'})
            summary=html.Element('summary')
            summary.text=f'דוגמאות ומקורות ({len(sequence)}) · '+sequence[0].findtext('summary')
            group.append(summary)
            main.insert(main.index(sequence[0]),group)
            group.extend(sequence)
        sequence=[]


def document(title, content, script=''):
    return f'<!doctype html><html lang="he" dir="rtl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{escape(title)}</title><style>{CSS}</style></head><body>{content}<script>{script}</script></body></html>'


def old_folds(paras):
    """Recover existing phrase annotations from the seven previously edited sections."""
    result = defaultdict(list)
    for name, start, stop in [('opening',280,300),('rabbi',300,374),('shimon',374,417),
                              ('mishnayot',417,436),('machloket',436,476),('chiyya',476,559),('oshaya',559,583)]:
        path = OUT / f'mevo-{name}.html'
        page = html.fromstring(path.read_text('utf8'))
        strings = [text(p) for p in paras[start:stop]]
        # Footnote marks, page markers and spaces use different display conventions.
        letters = re.compile(r'[א-תA-Za-z\u0370-\u03ff]')
        norm, coords = [], []
        for i, value in enumerate(strings, start):
            for m in letters.finditer(value):
                norm.append(m.group())
                coords.append((i,m.start()))
        line = ''.join(norm)
        cursor = 0
        for detail in page.xpath('//details[p]'):
            label = detail.find('summary').text_content()
            for p in detail.findall('p'):
                passage=re.sub(r'עמ׳\s*\d+', '',p.text_content())
                query = ''.join(letters.findall(passage))
                if not query:
                    continue
                offset = line.find(query,cursor)
                if offset < 0:
                    continue
                i, a = coords[offset]
                j, b = coords[offset+len(query)-1]
                cursor = offset+len(query)
                for n in range(i,j+1):
                    value = strings[n-start]
                    left = a if n==i else 0
                    right = b+1 if n==j else len(value)
                    if not letters.search(value[:left]):
                        left=0
                    if not letters.search(value[right:]):
                        right=len(value)
                    result[n].append([left,right,label])
    return result


def get_spans(slug, files, paras):
    spans = {}
    if slug=='mevo':
        cache=SCRIPTS/'mevo_sections'/'opening_to_43.json'
        if cache.exists():
            spans={int(k):v for k,v in json.loads(cache.read_text('utf8')).items()}
        else:
            spans=old_folds(paras)
            cache.write_text(json.dumps(spans,ensure_ascii=False,indent=2)+'\n','utf8')
    for f in files:
        batch=json.loads((SCRIPTS/(f+'.json')).read_text('utf-8-sig'))
        for k, ranges in batch.items():
            i=int(k)
            assert 0<=i<len(paras) and i not in spans,(f,i)
            spans[i]=ranges
    refine(slug,[text(p) for p in paras],spans)
    if slug in ('mevo','tannaim','amoraim'):
        reviewed=SCRIPTS/'mevo_sections'/f'audit_{slug}.json'
        spans.update({int(k):v for k,v in json.loads(reviewed.read_text('utf-8-sig')).items()})
    for i,ranges in spans.items():
        end=0
        size=len(text(paras[i]))
        for a,b,label in ranges:
            assert end<=a<b<=size and re.search('[א-ת]',label),(slug,i,a,b,end,size,label)
            end=b
    return spans


def scans_for(slug):
    sources={'mevo':['33109','33110'],'tohorot':['69850'],'mekhilta':['14131'],
             'amoraim':['40975'],'tannaim':['40976']}[slug]
    scans=defaultdict(list)
    for source in sources:
        if source=='40976':
            book=json.loads((OUT/'37790_mevoot_paged.json').read_text('utf8'))
            pairs=[(row['pdf_page'],row['page']) for row in book['page_breaks']]
        else:
            data=json.loads(next(OUT.glob(source+'*_ocr.json')).read_text('utf8'))
            pairs=[(int(i),row.get('page')) for i,row in data.items()]
        for pdf_index,printed_page in pairs:
            if printed_page is not None:
                scans[str(printed_page)].append(f'../../raw/pdf/{source}.pdf#page={pdf_index+1}')
    return scans


def indexed_topics():
    terms=defaultdict(list)
    index=html.fromstring((OUT/'mevo-subjects.html').read_text('utf8'))
    for entry in index.xpath('//a[@data-topic and @data-page]'):
        term=entry.get('data-topic')
        ident=entry.get('id') or entry.getparent().get('id')
        destination='../mevo-subjects.html'+('#'+ident if ident else '')
        refs=re.split(r'\s+(?:הע[׳\x27]|הערה)',entry.get('data-page'))[0]
        for m in re.finditer(r'(\d+)(?:\s*[–-]\s*(\d+))?',refs):
            first=int(m[1])
            last=int(m[2]) if m[2] else first
            if last<first or last>first+100:
                last=first
            for page in range(first,last+1):
                item=(term,destination)
                if item not in terms[str(page)]:
                    terms[str(page)].append(item)
    return terms


def render_book(slug):
    pattern, title, files = BOOKS[slug]
    with ZipFile(next(OUT.glob(pattern))) as z:
        body=etree.fromstring(z.read('word/document.xml')).find(W+'body')
        paras=body.findall(W+'p')
        assert len(paras)+1==len(body), 'Unhandled non-paragraph body blocks'
        notes={} if 'word/footnotes.xml' not in z.namelist() else {
            n.get(W+'id'):n for n in etree.fromstring(z.read('word/footnotes.xml'))}
    if slug=='mevo':
        if __package__:
            from .build_mevo_continuation import repair_early_notes
        else:
            from build_mevo_continuation import repair_early_notes
        repair_early_notes(paras,notes)
        # Compared with 33109, PDF leaf 415, printed p. 403. Note 5 belongs
        # immediately after Rashi's name; the DOCX appends it after note 8.
        first=next(paras[3915].iter(W+'r'))
        mark=paras[3916].findall(W+'r')[-1]
        assert mark.find(W+'footnoteReference').get(W+'id')=='2034' and text(mark)=='5'
        leading,tail=text(first).split('רש"י6',1)
        assert '\u202ad\u202c' in tail
        rest=deepcopy(first)
        first.find(W+'t').text=leading+'רש"י'
        rest.find(W+'t').text=tail.replace('\u202ad\u202c','1)').replace('"כדברי\',','"כדברי",')
        first.addnext(mark)
        mark.addnext(rest)
    spans=get_spans(slug,files,paras)
    if slug=='mevo':
        # Phrase-level audit of the three usages of כדברי and the next unit.
        def audited(i, ranges):
            value=text(paras[i])
            spans[i]=[[value.index(a) if a else 0,value.index(b) if b else len(value),label]
                      for a,b,label in ranges]
            assert all(a<b for a,b,_ in spans[i])
        audited(3912,[('או יכול הנשבע',None,'ספרא חובה · שבועה לקיים את המצווה')])
        audited(3915,[('כדברי בן ננס','או 2)','בן ננס, רבי נהוראי ובית הלל'),
                      ('כדברי אבא שאול','ו-3)','אבא שאול ובית שמאי'),
                      ('ב"ב פ"ז מ"ב','ועי\' עוד','בבא בתרא, כתובות ופרה')])
        audited(3916,[('כיו"ב בספרא',None,'ספרא אמור · ארבעת המינים')])
        for i in (3917,3918):
            audited(i,[(None,None,'שבת פ״כ מ״ג · החילתית')])
        audited(3919,[(None,'ז"א אינו','לשון הירושלמי')])
        audited(3923,[(None,None,'ספקות בנוסח בפי האמוראים')])
    subjects=indexed_topics() if slug=='mevo' else {}
    folder=OUT/('epstein-'+slug)
    folder.mkdir(exist_ok=True)
    landing=folder.name+'.html'
    pages={}
    marker_ids={}
    marker_scans={}
    scan_map=scans_for(slug)
    printed=[]
    headings=[]
    for i,p in enumerate(paras):
        for run in p.iter(W+'r'):
            if style(run,'r')=='PageMarker' and (m:=re.match(r'^\[(\d+)\]',text(run).strip())):
                number=m[1]
                key='page-'+number
                if key in pages:
                    key+=f'-p{i}'
                pages[key]=i
                marker_ids[run]=key
                candidates=scan_map.get(number,[])
                if candidates:
                    marker_scans[run]=candidates[-1] if '-p' in key else candidates[0]
                printed.append((i,number))
        if style(p,'p') in ('Heading1','Heading2') and (slug!='mekhilta' or style(p,'p')=='Heading1'):
            headings.append((i,text(p)))
    if slug=='mekhilta':
        headings=[(27,'הקדמה'),(186,'מכילתא דרשב״י — מבוא מאת י״נ אפשטיין'),
                  (610,'נוספות למכילתא דרשב״י — ע״צ מלמד'),(pages['page-1'],'גוף המהדורה')]
    if slug=='tohorot':
        headings=[(37,'דברי המהדיר'),(pages['page-1'],'פירוש הגאונים'),(569,'נספחות'),
                  (663,'נספח ב׳'),(684,'הוספות ותקונים'),(774,'מפתחות'),(983,'תקוני טעויות')]
    # Partition at paragraph boundaries, never in the middle of a source paragraph.
    starts=[0]
    for i in range(1,len(paras)):
        if i-starts[-1]>=160:
            starts.append(i)
    def chunk(i):
        return f'{i//160+1:03d}.html'
    pos=[i for i,n in printed]
    def page_at(i):
        k=bisect_left(pos,i+1)-1
        return printed[k][1] if k>=0 else ''

    toc_entries=list(printed_contents(paras)) if slug=='mevo' else []
    inferred_headings=match_contents(paras,pages,toc_entries)
    chapter_at={i:t for i,t in headings}
    chapter_at.update({i:text(paras[i]) for i in inferred_headings})
    chapter_positions=sorted(chapter_at)

    def runs(p,a,b, inline_notes):
        out=[]
        offset=0
        for run in p.iter(W+'r'):
            value=text(run)
            left=max(a-offset,0)
            right=min(b-offset,len(value))
            if a<=offset<b and run.find(W+'tab') is not None:
                out.append('&#9;')
            offset+=len(value)
            if left>=right:
                continue
            piece=escape(value[left:right])
            ref=run.find(W+'footnoteReference')
            if ref is not None:
                assert (left,right)==(0,len(value)), 'Span bisects footnote mark'
                key=ref.get(W+'id')
                inline_notes.append(key)
                piece=f'<sup><a href="#n{key}" id="r{key}">{piece}</a></sup>'
            elif style(run,'r')=='PageMarker':
                key=marker_ids.get(run)
                ident=f' id="{key}"' if key and left==0 else ''
                if run in marker_scans:
                    piece=f'<a href="{marker_scans[run]}" title="העמוד בסריקה">{piece}</a>'
                piece=f'<span class="marker"{ident}>{piece}</span>'
            elif run.find(f'{W}rPr/{W}spacing') is not None or run.find(f'{W}rPr/{W}b') is not None:
                piece=f'<strong>{piece}</strong>'
            out.append(piece)
        return ''.join(out)

    items=[]
    anchor_links={}
    total_notes=0
    for num,start in enumerate(starts):
        stop=min(start+160,len(paras))
        ids=[]
        blocks=[]
        for i in range(start,stop):
            p=paras[i]
            value=text(p)
            st=style(p,'p')
            tag={'Heading1':'h2','Heading2':'h3','Title':'h2'}.get(st,'p')
            if i in inferred_headings:
                tag='h'+str(inferred_headings[i])
            block=[]
            cursor=0
            for a,b,label in spans.get(i,[]):
                if cursor<a:
                    block.append(f'<p>{runs(p,cursor,a,ids)}</p>')
                block.append(f'<details class="example"><summary>{escape(label)}</summary><p>{runs(p,a,b,ids)}</p></details>')
                cursor=b
            if cursor<len(value) or not block:
                block.append(f'<{tag}>{runs(p,cursor,len(value),ids)}</{tag}>')
            blocks.append(f'<div data-p="{i}" id="p{i}">{"".join(block)}</div>')
            for run in p.iter(W+'r'):
                marker=marker_ids.get(run,'')
                listed=subjects.get(marker.removeprefix('page-'))
                if listed:
                    label='מפתח, עמ׳ '+marker[5:]+' · '
                    blocks.append('<small>'+label+' · '.join(link(url,term) for term,url in listed)+'</small>')
        total_notes+=len(ids)
        if ids:
            blocks.append('<details class="notes"><summary>הערות</summary>')
            for key in ids:
                note=''.join(f'<p>{runs(p,0,len(text(p)),[])}</p>' for p in notes[key].findall(W+'p'))
                blocks.append(f'<aside id="n{key}">{note} {link("#r"+key,"↩")}</aside>')
            blocks.append('</details>')
        nav=[link('../'+landing,title)]
        parent=bisect_left(chapter_positions,start+1)-1
        if parent>=0:
            j=chapter_positions[parent]
            nav.append(link(chunk(j)+'#p'+str(j),chapter_at[j]))
        if slug=='mevo':
            nav.append(link('../mevo-subjects.html','מפתח'))
        if num:
            nav.append(link(chunk(start-1),'הקודם'))
        if stop<len(paras):
            nav.append(link(chunk(stop),'הבא'))
        navbar='<nav>'+' · '.join(nav)+'</nav>'
        lo,hi=page_at(start),page_at(stop-1)
        label=f'עמ׳ {lo}–{hi}' if lo and hi else (f'פתיחה עד עמ׳ {hi}' if hi else 'פתיחה')
        if lo==hi and lo:
            label=f'עמ׳ {lo}'
        name=chunk(start)
        items.append(link(folder.name+'/'+name,label))
        toggle='<button onclick="document.querySelectorAll(\'details.example\').forEach(e=>e.open=!this.dataset.all);this.dataset.all=this.dataset.all?\'\':1;this.textContent=this.dataset.all?\'סגירת הדוגמאות\':\'פתיחת הדוגמאות\'">פתיחת הדוגמאות</button>'
        content=navbar+f'<h1>{escape(title)}</h1><small>{label}</small> '+toggle+'<main>'+''.join(blocks)+'</main>'+navbar
        page=document(title,content,REVEAL)
        tree=html.fromstring(page)
        group_examples(tree)
        for el in tree.xpath('//div[@data-p]'):
            i=int(el.get('data-p'))
            got=''.join(x.text_content() for x in el.xpath('.//p|./h2|./h3')).replace('\t','')
            assert got==text(paras[i]).replace('\t',''),(slug,i)
        for aside in tree.xpath('//aside'):
            assert ''.join(x.text_content() for x in aside.findall('p'))==text(notes[aside.get('id')[1:]])
        for el in tree.xpath('//*[@id and starts-with(@id,"page-")]'):
            key=el.get('id')
            anchor_links[key]=folder.name+'/'+name+'#'+key
        (folder/name).write_text('<!doctype html>\n'+html.tostring(tree,encoding='unicode',method='html'),'utf8')
    assert pages.keys()==anchor_links.keys(),set(pages)-set(anchor_links)
    nav=link('epstein.html','כתבי י״נ אפשטיין')
    if slug=='mevo':
        nav+=' · '+link('mevo-subjects.html','ניווט לפי נושא')+' · '+link('mevo-opening.html','הפתיחה הערוכה')
    toc=''.join('<li>'+link(folder.name+'/'+chunk(i)+'#p'+str(i),t)+'</li>' for i,t in headings if t.strip())
    if slug=='mevo':
        groups=[]
        for caption,numbers,number,major in toc_entries:
            key='page-'+number
            if key not in anchor_links:
                continue
            row=link(anchor_links[key],caption+' · '+numbers)
            if not groups or major:
                groups.append([row,[]])
            else:
                groups[-1][1].append(row)
        toc=''.join('<li>'+row+('<details><summary>סעיפים</summary><ul>'+''.join('<li>'+child+'</li>' for child in children)+'</ul></details>' if children else '')+'</li>' for row,children in groups)
    controls='<form id="jump"><label>עמוד בדפוס <input required type="number" min="1" name="n"></label> <button>מעבר</button> <output></output></form>'
    script='const pages='+json.dumps(anchor_links)+';function go(){const url=pages[location.hash.slice(1)];if(url)location.replace(url)}go();addEventListener("hashchange",go);document.querySelector("form").onsubmit=e=>{e.preventDefault();let url=pages["page-"+e.target.n.value];if(url)location.assign(url);else e.target.querySelector("output").textContent="לא נמצא סימון לעמוד זה"};'
    listing=('<details open><summary>פרקים</summary><ul>'+toc+'</ul></details>') if toc else ''
    (OUT/landing).write_text(document(title,'<nav>'+nav+'</nav><h1>'+escape(title)+'</h1>'+controls+listing+'<ul>'+''.join('<li>'+x+'</li>' for x in items)+'</ul>',script),'utf8')
    print(slug,len(paras),'paragraphs;',sum(map(len,spans.values())),'folds;',total_notes,'notes;',len(pages),'page anchors')


def library():
    groups=[('מחקרים',('mevo','tannaim','amoraim')),('מהדורות מדעיות',('tohorot','mekhilta'))]
    sections=[]
    for title,slugs in groups:
        entries=''.join('<li>'+link('epstein-'+s+'.html',BOOKS[s][1])+'</li>' for s in slugs if (OUT/('epstein-'+s+'.html')).exists())
        if entries:
            sections.append('<h2>'+title+'</h2><ul>'+entries+'</ul>')
    description='הדוגמאות והמקורות נפתחים בתוך רצף הטקסט. מספר עמוד מקושר מוביל לסריקה.'
    (OUT/'epstein.html').write_text(document('כתבי י״נ אפשטיין','<h1>כתבי י״נ אפשטיין</h1><p>'+description+'</p>'+''.join(sections)),'utf8')


if __name__=='__main__':
    import sys
    for slug in sys.argv[1:] or BOOKS:
        render_book(slug)
    library()
