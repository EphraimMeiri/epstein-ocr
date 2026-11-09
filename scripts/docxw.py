"""Minimal RTL .docx writer with real footnotes (raw OOXML; no dependencies).

Paragraph = list of runs; run = ('t', text, props) | ('fn', footnote_index, mark) | ('pg', label) | ('br',) | ('tab',)
props: set of 'b' (bold), 'spaced' (letter-spaced emphasis), 'gray', 'small'. Footnotes carry their printed number as a custom mark
(w:customMarkFollows), so Word shows the print's numbering instead of renumbering 1..N.
"""
import zipfile
from xml.sax.saxutils import escape

FONT = 'David'

def _t(s):
    return f'<w:t xml:space="preserve">{escape(s)}</w:t>'

def _rpr(props=(), style=None):
    x = f'<w:rStyle w:val="{style}"/>' if style else ''
    if 'b' in props: x += '<w:b/><w:bCs/>'
    if 'gray' in props: x += '<w:color w:val="808080"/>'
    if 'spaced' in props: x += '<w:spacing w:val="50"/>'        # letter-spaced emphasis, as printed
    if 'small' in props: x += '<w:sz w:val="18"/><w:szCs w:val="18"/>'
    return f'<w:rPr>{x}<w:rtl/></w:rPr>'

SP0, SP1, BO0, BO1 = '', '', '', ''    # emphasis markers (scripts/emph.py)

class Marked:
    """split text carrying emphasis markers into ('t', text, props) runs; keeps state across calls, so a
    span interrupted by a footnote reference continues in the next piece"""
    def __init__(self): self.sp = self.bo = False
    def __call__(self, text, base=()):
        out, cur = [], ''
        def flush():
            nonlocal cur
            if cur:
                p = set(base) | ({'spaced'} if self.sp else set()) | ({'b'} if self.bo else set())
                out.append(('t', cur, p))
            cur = ''
        for ch in text:
            if ch in (SP0, SP1, BO0, BO1):
                flush()
                if ch == SP0: self.sp = True
                elif ch == SP1: self.sp = False
                elif ch == BO0: self.bo = True
                else: self.bo = False
            else: cur += ch
        flush()
        return out

class Doc:
    def __init__(self):
        self.body = []      # xml strings
        self.notes = []     # list of (mark, list-of-runs)

    def footnote(self, mark, runs):
        self.notes.append((mark, runs))
        return len(self.notes) - 1

    def _runs(self, runs):
        out = []
        for r in runs:
            if r[0] == 't':
                if r[1]: out.append(f'<w:r>{_rpr(r[2] if len(r) > 2 else ())}{_t(r[1])}</w:r>')
            elif r[0] == 'fn':
                out.append(f'<w:r>{_rpr(style="FootnoteReference")}'
                           f'<w:footnoteReference w:customMarkFollows="1" w:id="{r[1] + 1}"/>{_t(r[2])}</w:r>')
            elif r[0] == 'br':
                out.append('<w:r><w:br/></w:r>')
            elif r[0] == 'tab':
                out.append('<w:r><w:tab/></w:r>')
            elif r[0] == 'pg':
                out.append(f'<w:r>{_rpr(style="PageMarker")}{_t(r[1])}</w:r>')
        return ''.join(out)

    def para(self, runs, style=None, align=None):
        ppr = (f'<w:pStyle w:val="{style}"/>' if style else '') + '<w:bidi/>' + \
              (f'<w:jc w:val="{align}"/>' if align else '')
        self.body.append(f'<w:p><w:pPr>{ppr}</w:pPr>{self._runs(runs)}</w:p>')

    def save(self, path, title=''):
        W = ('xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
             'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"')
        sect = ('<w:sectPr><w:footnotePr><w:numFmt w:val="decimal"/></w:footnotePr>'
                '<w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1440" w:right="1440" w:bottom="1440" '
                'w:left="1440" w:header="708" w:footer="708" w:gutter="0"/><w:bidi/></w:sectPr>')
        doc = f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document {W}><w:body>' + \
              ''.join(self.body) + sect + '</w:body></w:document>'
        fns = [f'<w:footnote w:type="separator" w:id="-1"><w:p><w:pPr><w:bidi/><w:spacing w:after="0" w:line="240" w:lineRule="auto"/></w:pPr><w:r><w:separator/></w:r></w:p></w:footnote>',
               f'<w:footnote w:type="continuationSeparator" w:id="0"><w:p><w:pPr><w:bidi/><w:spacing w:after="0" w:line="240" w:lineRule="auto"/></w:pPr><w:r><w:continuationSeparator/></w:r></w:p></w:footnote>']
        for i, (mark, runs) in enumerate(self.notes):
            fns.append(f'<w:footnote w:id="{i + 1}"><w:p><w:pPr><w:pStyle w:val="FootnoteText"/><w:bidi/></w:pPr>'
                       f'<w:r>{_rpr(style="FootnoteReference")}{_t(mark)}</w:r><w:r>{_rpr()}{_t(" ")}</w:r>'
                       f'{self._runs(runs)}</w:p></w:footnote>')
        foot = f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:footnotes {W}>' + ''.join(fns) + '</w:footnotes>'
        rfont = f'<w:rFonts w:ascii="{FONT}" w:hAnsi="{FONT}" w:cs="{FONT}"/>'
        def pst(sid, name, ppr='', rpr='', based='Normal', extra=''):
            return (f'<w:style w:type="paragraph" w:styleId="{sid}"><w:name w:val="{name}"/><w:basedOn w:val="{based}"/>'
                    f'{extra}<w:qFormat/><w:pPr>{ppr}</w:pPr><w:rPr>{rpr}</w:rPr></w:style>')
        styles = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:styles {W}>'
                  f'<w:docDefaults><w:rPrDefault><w:rPr>{rfont}<w:sz w:val="24"/><w:szCs w:val="24"/><w:lang w:val="he-IL" w:bidi="he-IL"/></w:rPr></w:rPrDefault>'
                  '<w:pPrDefault><w:pPr><w:bidi/><w:spacing w:after="120" w:line="276" w:lineRule="auto"/><w:jc w:val="both"/></w:pPr></w:pPrDefault></w:docDefaults>'
                  f'<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/><w:qFormat/><w:pPr><w:bidi/></w:pPr><w:rPr>{rfont}<w:rtl/></w:rPr></w:style>'
                  + pst('Title', 'Title', '<w:keepNext/><w:bidi/><w:spacing w:before="0" w:after="240"/><w:jc w:val="center"/>', '<w:b/><w:bCs/><w:sz w:val="40"/><w:szCs w:val="40"/>')
                  + pst('Heading1', 'heading 1', '<w:keepNext/><w:bidi/><w:spacing w:before="360" w:after="120"/><w:jc w:val="center"/><w:outlineLvl w:val="0"/>', '<w:b/><w:bCs/><w:sz w:val="32"/><w:szCs w:val="32"/>')
                  + pst('Heading2', 'heading 2', '<w:keepNext/><w:bidi/><w:spacing w:before="240" w:after="120"/><w:jc w:val="center"/><w:outlineLvl w:val="1"/>', '<w:b/><w:bCs/><w:sz w:val="28"/><w:szCs w:val="28"/>')
                  + pst('Note', 'Source Note', '<w:bidi/><w:jc w:val="left"/>', '<w:color w:val="555555"/><w:sz w:val="20"/><w:szCs w:val="20"/>')
                  + pst('TextLine', 'Text Line', '<w:bidi/><w:spacing w:after="0" w:line="276" w:lineRule="auto"/>', '')
                  + pst('TocLine', 'TOC Line', '<w:tabs><w:tab w:val="left" w:leader="dot" w:pos="8000"/></w:tabs><w:bidi/><w:spacing w:after="0" w:line="276" w:lineRule="auto"/>', '')
                  + pst('Apparatus', 'Apparatus', '<w:bidi/><w:spacing w:before="120" w:after="240" w:line="240" w:lineRule="auto"/>', '<w:sz w:val="19"/><w:szCs w:val="19"/>')
                  + pst('FootnoteText', 'footnote text', '<w:bidi/><w:spacing w:after="0" w:line="240" w:lineRule="auto"/>', '<w:sz w:val="20"/><w:szCs w:val="20"/>')
                  + '<w:style w:type="character" w:styleId="FootnoteReference"><w:name w:val="footnote reference"/><w:rPr><w:vertAlign w:val="superscript"/></w:rPr></w:style>'
                  + '<w:style w:type="character" w:styleId="PageMarker"><w:name w:val="Page Marker"/><w:rPr><w:b/><w:bCs/><w:color w:val="1F5FA8"/><w:sz w:val="18"/><w:szCs w:val="18"/></w:rPr></w:style>'
                  + '</w:styles>')
        settings = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:settings {W}>'
                    '<w:footnotePr><w:footnote w:id="-1"/><w:footnote w:id="0"/></w:footnotePr>'
                    '<w:themeFontLang w:val="en-US" w:bidi="he-IL"/></w:settings>')
        ct = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
              '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
              '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
              '<Default Extension="xml" ContentType="application/xml"/>'
              '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
              '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>'
              '<Override PartName="/word/settings.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.settings+xml"/>'
              '<Override PartName="/word/footnotes.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.footnotes+xml"/>'
              '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>'
              '</Types>')
        rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
                '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>'
                '</Relationships>')
        drels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                 '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                 '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
                 '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/settings" Target="settings.xml"/>'
                 '<Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/footnotes" Target="footnotes.xml"/>'
                 '</Relationships>')
        core = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><cp:coreProperties '
                'xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
                'xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>' + escape(title) + '</dc:title></cp:coreProperties>')
        with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as z:
            z.writestr('[Content_Types].xml', ct)
            z.writestr('_rels/.rels', rels)
            z.writestr('docProps/core.xml', core)
            z.writestr('word/_rels/document.xml.rels', drels)
            z.writestr('word/document.xml', doc)
            z.writestr('word/styles.xml', styles)
            z.writestr('word/settings.xml', settings)
            z.writestr('word/footnotes.xml', foot)
