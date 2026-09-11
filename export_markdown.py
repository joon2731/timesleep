from docx import Document
from docx.table import Table
from docx.text.paragraph import Paragraph
from docx.oxml.ns import qn
from pathlib import Path

d=Document('output/팀_개발환경_기본계획.docx')
lines=[]
for node in d.element.body:
    if node.tag==qn('w:p'):
        p=Paragraph(node,d)
        if not p.text.strip(): continue
        style=p.style.name
        prefix={'Title':'# ','Heading 1':'## ','Heading 2':'### '}.get(style,'')
        lines += [prefix+p.text,'']
    elif node.tag==qn('w:tbl'):
        t=Table(node,d)
        for i,row in enumerate(t.rows):
            lines.append('| '+' | '.join(c.text.replace('\n','<br>').replace('|','\\|') for c in row.cells)+' |')
            if i==0: lines.append('| '+' | '.join('---' for c in row.cells)+' |')
        lines.append('')
target=Path('output/팀_개발환경_기본계획.md')
target.write_text('\n'.join(lines),encoding='utf-8')
print('Markdown export complete')
