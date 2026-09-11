from docx import Document
from docx.shared import Cm, Pt, RGBColor
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from pathlib import Path

out=Path('output'); out.mkdir(exist_ok=True)
d=Document(); sec=d.sections[0]
sec.page_width=Cm(21); sec.page_height=Cm(29.7)
sec.top_margin=sec.bottom_margin=Cm(1.8)
sec.left_margin=sec.right_margin=Cm(2)
for name in ['Normal','Title','Heading 1','Heading 2']:
    s=d.styles[name]; s.font.name='Malgun Gothic'; s.font.color.rgb=RGBColor(0,0,0)
    s.element.get_or_add_rPr().append(OxmlElement('w:rFonts')) if s.element.get_or_add_rPr().find(qn('w:rFonts')) is None else None
    s.element.get_or_add_rPr().find(qn('w:rFonts')).set(qn('w:eastAsia'),'맑은 고딕')
d.styles['Normal'].font.size=Pt(10)
d.styles['Normal'].paragraph_format.line_spacing=1.15
d.styles['Normal'].paragraph_format.space_after=Pt(6)
d.styles['Title'].font.size=Pt(23)
d.styles['Heading 1'].font.size=Pt(15)
d.styles['Heading 2'].font.size=Pt(11)
def p(t): d.add_paragraph(t)
def h(t): d.add_heading(t,1)
def table(headers,rows,widths):
    t=d.add_table(rows=1, cols=len(headers)); t.autofit=False
    for c,w in zip(t.columns,widths): c.width=Cm(w)
    for c,v in zip(t.rows[0].cells,headers): c.text=v
    for row in rows:
        for c,v in zip(t.add_row().cells,row): c.text=v
    for i,row in enumerate(t.rows):
        for c,w in zip(row.cells,widths):
            c.width=Cm(w); c.vertical_alignment=1
            pr=c._tc.get_or_add_tcPr()
            borders=OxmlElement('w:tcBorders')
            for side in ['top','left','bottom','right']:
                e=OxmlElement('w:'+side); e.set(qn('w:val'),'single'); e.set(qn('w:sz'),'4'); e.set(qn('w:color'),'D9D9D9'); borders.append(e)
            pr.append(borders)
            margins=OxmlElement('w:tcMar')
            for side in ['top','left','bottom','right']:
                e=OxmlElement('w:'+side); e.set(qn('w:w'),'90'); e.set(qn('w:type'),'dxa'); margins.append(e)
            pr.append(margins)
            if i==0:
                e=OxmlElement('w:shd'); e.set(qn('w:fill'),'E8EDF2'); pr.append(e)
            for para in c.paragraphs:
                para.paragraph_format.space_after=Pt(2)
                for r in para.runs: r.font.size=Pt(9); r.bold=i==0
        trPr=row._tr.get_or_add_trPr(); trPr.append(OxmlElement('w:cantSplit'))
    t.rows[0]._tr.get_or_add_trPr().append(OxmlElement('w:tblHeader'))
    d.add_paragraph().paragraph_format.space_after=Pt(0)

d.add_paragraph('수면감지 시스템 팀 개발 기본계획', 'Title')
p('프로젝트 time.sleep()  |  공통 개발환경과 구현 순서')
p('팀원이 같은 실행 환경과 데이터 규격으로 개발하고, 개별 기능을 하나의 시스템으로 통합하기 위한 기준이다. 기간과 담당자는 지정하지 않는다. 하드웨어와 출력 방식은 확정 사항으로, 개발 도구와 데이터 규격은 아래 초안을 기준으로 검증 후 고정한다.')
h('1 확정 사항과 결정 유보 항목')
table(['구분','내용'],[
('기본 센서','MR60BHA2'),('기본 실행 보드','라즈베리파이 Zero 2 — 보유 또는 구매 제품의 정확한 모델과 연결 구성은 실물 확인'),
('알람과 스마트홈','부저를 기본 알람으로 사용하고 SmartThings와 연동'),
('추가 장비','테스트 결과 필요성이 확인되면 추가 구매 가능'),
('테스트 후 결정','설치 보정 범위, 동적 기상 규칙과 임계값'),
('초기 개발 방향','1인 기준으로 기본 흐름 검증을 제안. 2인 독립 추적은 확장 목표로 유지')],[3.4,13.6])
h('2 공통 개발환경 초안')
p('핵심 로직은 Python으로 개발하고 uv로 가상환경과 패키지를 관리한다. Python 3.13 계열은 기존 논의의 후보이며 확정 버전은 아니다. 라즈베리파이에서 센서 연결과 필수 라이브러리 실행을 확인한 뒤 OS 이미지, Python 패치 버전, uv 버전을 공통 기준으로 기록한다.')
p('개발 PC의 운영체제와 편집기는 자유롭게 선택하되, 통합 확인은 라즈베리파이에서 수행한다. 초기 화면은 상태 확인과 설정에 필요한 수준으로 제한한다. 별도 웹 프레임워크나 MCU 펌웨어는 필요성이 확인된 뒤 도입한다.')
table(['공유 파일','관리 내용'],[
('README.md','설치 순서, 버전, 실행 명령, 센서·부저 연결 방법'),
('.python-version','검증한 Python 정확한 버전'),
('pyproject.toml / uv.lock','의존성 선언과 잠금 버전. 변경 시 함께 공유'),
('.env.example / .gitignore','설정 항목 예시 제공. 실제 토큰, .env, .venv 및 개인 로그는 제외')],[5.5,11.5])

d.add_page_break()
h('3 코드와 데이터 연결 기준')
p('센서 수집 → 데이터 정리와 품질 확인 → 수면 상태 추정 → 동적 기상 및 SmartThings 제어의 순서로 연결한다. 설치 보정은 센서 출력 확인 후 적용 위치와 범위를 정한다.')
table(['디렉터리 초안','기능'],[
('src/sensors/','센서 연결, 수신 데이터 해석, 누락 및 연결 상태 처리'),
('src/sleep/','수면 상태 추정, 입면 및 누적 수면시간 처리'),
('src/alarm/','기상 규칙, 예약, 부저 출력'),
('src/integrations/','SmartThings 연결과 제어'),
('src/ui/ · config/','최소 설정·상태 화면 및 공통 설정 예시'),
('tools/ · tests/ · docs/','가짜 데이터·로그 재생 도구, 검증, 데이터 규격·실험 기록')],[5.5,11.5])
p('각 모듈은 센서 전용 원문 대신 공통 데이터로 연결한다. 센서가 제공하지 않는 값은 생성하거나 0으로 채우지 않는다. 위치나 수면 상태가 센서에서 직접 제공되는지는 프로토콜과 실제 출력으로 확인한다.')
table(['공통 항목 초안','표현 원칙'],[
('시간과 출처','timestamp는 UTC 기준 ISO 8601, sensor_id와 순번 포함. 센서 시각과 수신 시각 구분'),
('센서 측정값','presence, movement, respiration 등 제공되는 값만 매핑. 단위와 갱신 주기 명시'),
('품질과 누락','quality 또는 오류 상태 기록. 미측정값은 null로 표현'),
('수면 추정 결과','absent / awake / asleep / unknown, 상태 변경 시각, 입면 추정 시각'),
('위치 정보','제공 여부 확인 전 선택 항목. 좌표 기준·단위는 위치 처리 구현 시 확정')],[4.5,12.5])
h('4 팀 환경 동기화와 협업')
p('기본 환경을 구성한 뒤 팀원은 저장소를 받아 uv sync --locked로 의존성을 맞춘다. 실행은 uv run을 사용하며 실제 진입 명령은 README에 하나로 정리한다. OS와 장치 드라이버 설정도 함께 기록한다.')
p('기능별 브랜치에서 작업하고 PR로 통합하는 방식을 기본안으로 둔다. 패키지 추가·업데이트와 공통 데이터 형식 변경은 코드와 관련 문서를 함께 수정한다. 각자 임의로 설치한 패키지에 실행을 의존하지 않는다.')
p('센서 없이도 분석·알람·연동을 개발할 수 있도록 가짜 데이터와 로그 재생 입력을 제공한다. 공유 샘플은 합성 데이터나 동의받은 최소 자료로 구성하고, SmartThings 인증 정보는 저장소에 올리지 않는다.')

d.add_page_break()
h('5 개발 순서와 단계별 확인')
steps=[
('1 장비 연결과 출력 확인','MR60BHA2의 실제 출력 항목·단위·주기와 라즈베리파이 연결 방식을 확인한다. 부저 규격과 구동 회로도 확인한다. 위치 정보 확보 가능성과 추가 장비 필요성을 기록한다.'),
('2 공통 환경 고정','라즈베리파이 OS와 Python·uv·패키지 버전을 검증해 기록한다. 다른 팀원이 README만으로 환경을 구성하고 샘플 프로그램을 실행하는지 확인한다.'),
('3 수집과 재생 구현','센서 데이터를 시간 정보와 함께 저장하고 동일한 공통 형식으로 재생한다. 연결 끊김, 누락, 비정상값을 표시한다.'),
('4 수면 상태 추정 시험','각성·수면 추정·부재·판단 불가 상태를 구현한다. 누워서 쉬기, 휴대전화 사용, 침대 이탈 등의 기록을 비교하며 판정 조건을 조정한다.'),
('5 보정과 기상 규칙 결정','설치 거리와 각도를 바꿔 데이터 변화를 확인하고 보정 범위를 정한다. 입면 확정, 누적 수면시간, 중간 각성, 기상 허용 범위, 센서 오류 시 알람 처리를 시험 후 문서화한다.'),
('6 부저와 SmartThings 연동','확정한 기상 규칙을 부저에 연결한다. SmartThings 연동 방식·인증·제어할 기기를 확인하고 수면 상태 이벤트와 연결한다. 연결 실패와 중복 이벤트를 처리한다.'),
('7 통합 검증과 사용 안내','실제 센서와 로그 재생으로 전체 흐름을 점검한다. 재시작·통신 장애·알람 취소도 확인하고 실행 방법, 지원 설치 조건, 알려진 한계를 정리한다.')]
for title,body in steps:
    d.add_heading(title,2); p(body)
h('6 테스트 후 확정할 기준')
p('설치 보정은 센서가 제공하는 정보와 위치별 실험 결과를 근거로 범위를 정한다. MR60BHA2만으로 목표 달성이 어려우면 필요한 데이터와 추가 장비의 역할을 먼저 명시한 후 구매를 검토한다.')
p('기상 규칙은 테스트 전 임의로 고정하지 않는다. 상태 추정의 오차와 판단 불가 구간을 어떻게 반영할지, 목표 수면시간과 최종 기상 시각의 우선순위를 어떻게 둘지 결정하고 사례별 기대 동작을 남긴다.')
p('수면 추정의 정확도와 알람·자동화 로직의 정확성은 별도로 검증한다. 사용자 기록은 참고 기준으로 사용하며 실제 수면 정답으로 단정하지 않는다. 세부 수면단계와 2인 추적은 기본 기능 검증 후 범위를 재검토한다.')
d.save(out/'팀_개발환경_기본계획.docx')
print(out/'팀_개발환경_기본계획.docx')
