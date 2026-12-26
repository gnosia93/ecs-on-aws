#!/usr/bin/env python3
"""ECS Deep Dive 워크샵 이론 슬라이드 생성기.

    pip install python-pptx
    python3 slides/build_deck.py            # -> slides/ecs-deep-dive-theory.pptx

슬라이드 내용을 고칠 때는 이 파일을 수정하고 다시 생성한다.
"""

from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Emu, Inches, Pt

OUT = Path(__file__).with_name("ecs-deep-dive-theory.pptx")

# ---------------------------------------------------------------- theme ----
NAVY = RGBColor(0x14, 0x1F, 0x3A)
INK = RGBColor(0x22, 0x2B, 0x3A)
MUTED = RGBColor(0x5F, 0x6B, 0x7A)
ACCENT = RGBColor(0xE8, 0x73, 0x1A)
TEAL = RGBColor(0x0F, 0x7C, 0x8C)
LIGHT = RGBColor(0xF2, 0xF4, 0xF7)
LINE = RGBColor(0xC9, 0xD0, 0xD9)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
RED = RGBColor(0xC0, 0x39, 0x2B)
GREEN = RGBColor(0x2E, 0x8B, 0x57)

FONT_LATIN = "Arial"
FONT_EA = "맑은 고딕"

prs = Presentation()
prs.slide_width = Inches(13.333)
prs.slide_height = Inches(7.5)
BLANK = prs.slide_layouts[6]
SW, SH = prs.slide_width, prs.slide_height

_page = {"n": 0}
_section = {"name": ""}


# -------------------------------------------------------------- helpers ----
def _font(run, size, bold=False, color=INK, italic=False, mono=False):
    f = run.font
    f.size = Pt(size)
    f.bold = bold
    f.italic = italic
    f.color.rgb = color
    f.name = "Consolas" if mono else FONT_LATIN
    rpr = run._r.get_or_add_rPr()
    for tag in ("a:ea", "a:cs"):
        el = rpr.find(qn(tag))
        if el is None:
            el = rpr.makeelement(qn(tag), {})
            rpr.append(el)
        el.set("typeface", FONT_EA)


def text(slide, x, y, w, h, content, size=18, color=INK, bold=False, align=PP_ALIGN.LEFT,
         anchor=MSO_ANCHOR.TOP, mono=False, line_spacing=1.1):
    """content: str | list[str | (str, level) | (str, level, dict)]"""
    tb = slide.shapes.add_textbox(x, y, w, h)
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.margin_left = tf.margin_right = Inches(0.05)
    tf.margin_top = tf.margin_bottom = Inches(0.03)
    single = not isinstance(content, list)
    items = [content] if single else content
    for i, it in enumerate(items):
        if isinstance(it, tuple):
            s, lvl, *opt = it
            opt = opt[0] if opt else {}
        else:
            s, lvl, opt = it, 0, {}
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        p.line_spacing = line_spacing
        p.space_after = Pt(opt.get("space_after", 6 if lvl == 0 else 3))
        bullet = opt.get("bullet", None)
        if bullet is None:
            bullet = "" if (single or lvl < 0) else ("• " if lvl == 0 else "– ")
        indent = "    " * max(lvl, 0)
        r = p.add_run()
        r.text = f"{indent}{bullet}{s}"
        _font(r, opt.get("size", size - (2 * max(lvl, 0))), opt.get("bold", bold),
              opt.get("color", color if lvl <= 0 else MUTED), mono=opt.get("mono", mono))
    return tb


def rect(slide, x, y, w, h, fill=LIGHT, line=None, shape=MSO_SHAPE.ROUNDED_RECTANGLE, label=None,
         size=14, color=INK, bold=False, align=PP_ALIGN.CENTER, uniform=False):
    s = slide.shapes.add_shape(shape, x, y, w, h)
    s.shadow.inherit = False
    if shape == MSO_SHAPE.ROUNDED_RECTANGLE:
        s.adjustments[0] = 0.12
    s.fill.solid()
    s.fill.fore_color.rgb = fill
    if line is None:
        s.line.fill.background()
    else:
        s.line.color.rgb = line
        s.line.width = Pt(1.25)
    if label is not None:
        tf = s.text_frame
        tf.word_wrap = True
        tf.vertical_anchor = MSO_ANCHOR.MIDDLE
        tf.margin_left = tf.margin_right = Inches(0.06)
        lines = label if isinstance(label, list) else [label]
        for i, ln in enumerate(lines):
            p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            p.alignment = align
            r = p.add_run()
            r.text = ln
            if uniform or i == 0:
                _font(r, size, bold, color)
            else:
                _font(r, size - 3, False, color if color == WHITE else MUTED)
    return s


def arrow(slide, x1, y1, x2, y2, color=MUTED, width=1.75):
    c = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, x1, y1, x2, y2)
    c.line.color.rgb = color
    c.line.width = Pt(width)
    ln = c.line._get_or_add_ln()
    tail = ln.makeelement(qn("a:tailEnd"), {"type": "triangle", "w": "med", "len": "med"})
    ln.append(tail)
    return c


def table(slide, x, y, w, rows, col_w=None, size=13, header_fill=NAVY, row_h=0.42, first_col_bold=True):
    nrows, ncols = len(rows), len(rows[0])
    shp = slide.shapes.add_table(nrows, ncols, x, y, w, Inches(row_h * nrows))
    tbl = shp.table
    tbl.first_row = True
    if col_w:
        total = sum(col_w)
        for i, cw in enumerate(col_w):
            tbl.columns[i].width = Emu(int(w * cw / total))
    for r in range(nrows):
        tbl.rows[r].height = Inches(row_h)
        for c in range(ncols):
            cell = tbl.cell(r, c)
            cell.margin_left = cell.margin_right = Inches(0.08)
            cell.margin_top = cell.margin_bottom = Inches(0.04)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            tf = cell.text_frame
            tf.word_wrap = True
            p = tf.paragraphs[0]
            p.text = ""
            run = p.add_run()
            run.text = str(rows[r][c])
            if r == 0:
                cell.fill.solid()
                cell.fill.fore_color.rgb = header_fill
                _font(run, size, True, WHITE)
            else:
                cell.fill.solid()
                cell.fill.fore_color.rgb = WHITE if r % 2 else LIGHT
                _font(run, size, first_col_bold and c == 0, INK)
    return shp


def new_slide(title, subtitle=None, notes=None):
    _page["n"] += 1
    s = prs.slides.add_slide(BLANK)
    # title bar
    bar = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, SW, Inches(1.05))
    bar.fill.solid()
    bar.fill.fore_color.rgb = NAVY
    bar.line.fill.background()
    acc = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, Inches(1.05), SW, Inches(0.06))
    acc.fill.solid()
    acc.fill.fore_color.rgb = ACCENT
    acc.line.fill.background()
    text(s, Inches(0.5), Inches(0.16), Inches(9.4), Inches(0.75), title, size=28, color=WHITE, bold=True,
         anchor=MSO_ANCHOR.MIDDLE)
    if _section["name"]:
        text(s, Inches(9.6), Inches(0.3), Inches(3.4), Inches(0.5), _section["name"], size=11,
             color=RGBColor(0xB8, 0xC2, 0xD3), align=PP_ALIGN.RIGHT, anchor=MSO_ANCHOR.MIDDLE)
    if subtitle:
        text(s, Inches(0.5), Inches(1.22), Inches(12.3), Inches(0.5), subtitle, size=16, color=MUTED)
    # footer
    text(s, Inches(0.5), Inches(7.05), Inches(8), Inches(0.35), "Amazon ECS Deep Dive Workshop", size=10,
         color=MUTED)
    text(s, Inches(11.8), Inches(7.05), Inches(1.0), Inches(0.35), str(_page["n"]), size=10, color=MUTED,
         align=PP_ALIGN.RIGHT)
    if notes:
        s.notes_slide.notes_text_frame.text = notes
    return s


def section(title, lead, module):
    _page["n"] += 1
    _section["name"] = module
    s = prs.slides.add_slide(BLANK)
    bg = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, SW, SH)
    bg.fill.solid()
    bg.fill.fore_color.rgb = NAVY
    bg.line.fill.background()
    acc = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.8), Inches(3.55), Inches(1.2), Inches(0.08))
    acc.fill.solid()
    acc.fill.fore_color.rgb = ACCENT
    acc.line.fill.background()
    text(s, Inches(0.8), Inches(2.1), Inches(11), Inches(0.5), module, size=18, color=ACCENT, bold=True)
    text(s, Inches(0.8), Inches(2.6), Inches(11.5), Inches(0.9), title, size=40, color=WHITE, bold=True)
    text(s, Inches(0.8), Inches(3.85), Inches(11.5), Inches(1.6), lead, size=18,
         color=RGBColor(0xD5, 0xDB, 0xE5))
    return s


def callout(slide, x, y, w, h, title, body, color=TEAL, size=14):
    rect(slide, x, y, Inches(0.09), h, fill=color, shape=MSO_SHAPE.RECTANGLE)
    rect(slide, x + Inches(0.09), y, w - Inches(0.09), h, fill=LIGHT, shape=MSO_SHAPE.RECTANGLE)
    text(slide, x + Inches(0.25), y + Inches(0.08), w - Inches(0.4), Inches(0.4), title, size=size + 1,
         bold=True, color=color)
    text(slide, x + Inches(0.25), y + Inches(0.48), w - Inches(0.4), h - Inches(0.55),
         body if isinstance(body, list) else [body], size=size)


I = Inches

# =================================================================== deck ==
# 1. Title -----------------------------------------------------------------
_page["n"] += 1
s = prs.slides.add_slide(BLANK)
bg = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, SW, SH)
bg.fill.solid()
bg.fill.fore_color.rgb = NAVY
bg.line.fill.background()
a = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, I(0.8), I(4.1), I(1.6), I(0.1))
a.fill.solid()
a.fill.fore_color.rgb = ACCENT
a.line.fill.background()
text(s, I(0.8), I(2.2), I(11.5), I(1.0), "Amazon ECS Deep Dive", size=48, color=WHITE, bold=True)
text(s, I(0.8), I(3.15), I(11.5), I(0.8), "내부 동작 · 트레이드오프 · 장애 분석", size=26,
     color=RGBColor(0xD5, 0xDB, 0xE5))
text(s, I(0.8), I(4.45), I(11.5), I(1.2), [("이론 세션", -1), ("실습 가이드: docs/00-setup.md ~ docs/13-multi-region.md", -1)],
     size=16, color=RGBColor(0xB8, 0xC2, 0xD3))
s.notes_slide.notes_text_frame.text = (
    "이 덱은 실습 전에 각 모듈의 '왜'를 설명하는 이론 파트입니다. 슬라이드 순서는 실습 모듈 순서와 같습니다.")

# 2. 목표 --------------------------------------------------------------------
s = new_slide("이 워크샵이 다루는 것", notes=(
    "청중은 ECS를 이미 써 본 사람들입니다. 기본 개념 설명은 생략하고 관찰과 해석에 시간을 씁니다."))
callout(s, I(0.5), I(1.5), I(6.0), I(2.4), "이렇게 진행합니다", [
    "기본 개념 설명은 생략합니다. 공통 환경은 Terraform이 만듭니다",
    "실습은 따라 하기보다 관찰하고 해석하는 데 씁니다",
    "기본값이 맞지 않는 상황, 그리고 장애를 일부러 만듭니다",
], color=TEAL)
callout(s, I(6.8), I(1.5), I(6.0), I(2.4), "끝나면 할 수 있는 것", [
    "태스크가 왜 느리게 뜨는지, 왜 배치되지 않는지 설명",
    "배포 · 스케일링 · 용량 설정의 트레이드오프 선택",
    "STOPPED 태스크와 서비스 이벤트로 근본 원인 추적",
], color=ACCENT)
table(s, I(0.5), I(4.25), I(12.3), [
    ["표기", "의미"],
    ["Deep Dive", "내부 동작 설명"],
    ["실험", "직접 관찰하고 기록할 것"],
    ["생각해보기 / 심화 질문", "정답이 하나로 정해지지 않은 토론 주제"],
], col_w=[3, 9], size=14)

# 3. 아키텍처 ------------------------------------------------------------------
s = new_slide("실습 아키텍처", "모든 모듈이 이 환경 위에서 진행됩니다", notes=(
    "api는 ALB 뒤에 있고 Service Connect로 inventory를 호출합니다. 주문은 SQS를 거쳐 worker가 처리합니다."))
rect(s, I(0.4), I(3.25), I(1.5), I(0.9), WHITE, LINE, label="Client", size=15, bold=True)
rect(s, I(2.4), I(1.95), I(10.5), I(4.85), RGBColor(0xFA, 0xFB, 0xFC), LINE, MSO_SHAPE.RECTANGLE)
text(s, I(2.55), I(2.0), I(4), I(0.4), "VPC · private subnets (2 AZ)", size=12, color=MUTED, bold=True)
rect(s, I(2.7), I(3.15), I(1.6), I(1.1), NAVY, label=["ALB", ":80 prod / :8080 test"], size=15,
     color=WHITE, bold=True)
rect(s, I(5.0), I(2.55), I(2.6), I(1.3), TEAL, label=["api", "Fargate · Spot · EC2"], size=16, color=WHITE,
     bold=True)
rect(s, I(8.6), I(2.55), I(2.6), I(1.3), TEAL, label=["inventory", "Secrets Manager 주입"], size=16,
     color=WHITE, bold=True)
rect(s, I(5.0), I(4.6), I(2.6), I(1.1), RGBColor(0xFF, 0xF1, 0xE6), ACCENT, label=["SQS orders", "+ DLQ"],
     size=15, bold=True)
rect(s, I(8.6), I(4.6), I(2.6), I(1.1), TEAL, label=["worker", "Spot · Task Protection"], size=16,
     color=WHITE, bold=True)
rect(s, I(11.45), I(2.55), I(1.3), I(1.3), LIGHT, LINE, label=["Lambda", "B/G hook"], size=13, bold=True)
rect(s, I(11.45), I(4.6), I(1.3), I(1.1), LIGHT, LINE, label=["VPC", "Endpoints"], size=13, bold=True)
arrow(s, I(1.9), I(3.7), I(2.7), I(3.7))
arrow(s, I(4.3), I(3.5), I(5.0), I(3.2))
arrow(s, I(7.6), I(3.2), I(8.6), I(3.2))
text(s, I(7.55), I(2.75), I(1.1), I(0.4), "Service\nConnect", size=10, color=MUTED, align=PP_ALIGN.CENTER)
arrow(s, I(6.3), I(3.85), I(6.3), I(4.6))
arrow(s, I(7.6), I(5.15), I(8.6), I(5.15))
text(s, I(2.55), I(6.25), I(10), I(0.4),
     "공통: ECR · CloudWatch(Container Insights enhanced, Logs, Alarms) · EC2 ASG Capacity Provider",
     size=12, color=MUTED)

# 4. 아젠다 -------------------------------------------------------------------
s = new_slide("아젠다", notes="기본 코스 0–8, 심화 코스 9–13. 심화 코스는 모듈별로 독립적입니다.")
table(s, I(0.5), I(1.45), I(6.0), [
    ["#", "기본 코스"],
    ["1", "Foundation & 클러스터 해부"],
    ["2", "빌드 · 배포 · Service Connect"],
    ["3", "Capacity & Placement"],
    ["4", "Auto Scaling"],
    ["5", "Observability & Debugging"],
    ["6", "배포 전략"],
    ["7", "보안 하드닝"],
    ["8", "GameDay: 장애 분석"],
], col_w=[0.7, 5.3], size=15, row_h=0.5)
table(s, I(6.85), I(1.45), I(6.0), [
    ["#", "심화 코스"],
    ["9", "태스크 기동 성능 & SOCI"],
    ["10", "EC2 호스트 내부"],
    ["11", "규모와 한계"],
    ["12", "Service Connect 심화"],
    ["13", "멀티 리전 & 크로스 계정"],
], col_w=[0.7, 5.3], size=15, row_h=0.5, header_fill=TEAL)

# ============================================================ Module 1 ====
section("클러스터와 용량", "태스크는 어떤 경로로 이미지를 받고, 용량은 누가 늘리는가", "Module 1 · Foundation")

s = new_slide("컨트롤 플레인과 데이터 플레인", notes=(
    "ECS 컨트롤 플레인은 원하는 상태를 저장하고 스케줄링합니다. 데이터 플레인은 실제 컨테이너가 도는 곳입니다. "
    "Agent가 끊겨도 컨테이너는 계속 돈다는 점이 Module 10의 실험 주제입니다."))
rect(s, I(0.6), I(1.6), I(5.6), I(4.9), LIGHT, LINE, MSO_SHAPE.RECTANGLE)
text(s, I(0.8), I(1.7), I(5), I(0.4), "컨트롤 플레인 (AWS 관리)", size=16, bold=True, color=NAVY)
for i, (t, d) in enumerate([("API / 상태 저장", "Service · Task Definition · desired state"),
                            ("스케줄러", "배치, 롤링/BG 배포, circuit breaker"),
                            ("Capacity Provider", "CapacityProviderReservation 계산"),
                            ("Service Connect / Cloud Map", "endpoint 목록 배포")]):
    rect(s, I(0.9), I(2.25 + i * 1.02), I(5.0), I(0.85), WHITE, LINE, label=[t, d], size=15, bold=True)
rect(s, I(7.1), I(1.6), I(5.6), I(4.9), LIGHT, LINE, MSO_SHAPE.RECTANGLE)
text(s, I(7.3), I(1.7), I(5), I(0.4), "데이터 플레인", size=16, bold=True, color=NAVY)
rect(s, I(7.4), I(2.25), I(5.0), I(1.5), WHITE, LINE,
     label=["Fargate", "태스크마다 microVM · 이미지 캐시 없음 · Agent는 AWS가 운영"], size=15, bold=True)
rect(s, I(7.4), I(3.95), I(5.0), I(2.3), WHITE, LINE,
     label=["EC2 컨테이너 인스턴스", "ecs-init → ecs-agent(컨테이너) → Docker/containerd",
            "CNI 플러그인 · pause 컨테이너 · cgroup"], size=15, bold=True)
arrow(s, I(6.2), I(4.0), I(7.1), I(4.0), color=ACCENT, width=2.5)
arrow(s, I(7.1), I(4.5), I(6.2), I(4.5), color=ACCENT, width=2.5)
text(s, I(6.15), I(4.55), I(1.0), I(0.7), "ACS\nWebSocket", size=10, color=MUTED, align=PP_ALIGN.CENTER)

s = new_slide("태스크의 트래픽 경로", "awsvpc + private subnet: 태스크마다 ENI 1개, IP 1개", notes=(
    "가장 자주 빠뜨리는 것은 S3 Gateway Endpoint입니다. ECR 이미지 레이어는 S3에서 내려옵니다."))
table(s, I(0.5), I(1.85), I(12.3), [
    ["트래픽", "대상", "경로"],
    ["이미지 manifest / 인증", "ECR API, ECR DKR", "Interface Endpoint"],
    ["이미지 레이어", "S3 (ECR 내부 저장소)", "S3 Gateway Endpoint ← 자주 빠뜨림"],
    ["로그", "CloudWatch Logs", "Interface Endpoint"],
    ["시크릿 주입", "Secrets Manager", "Interface Endpoint (execution role)"],
    ["ECS Exec", "SSM Messages", "Interface Endpoint"],
    ["public 이미지", "public.ecr.aws", "NAT Gateway 또는 pull-through cache"],
], col_w=[3, 3.5, 5.8], size=15, row_h=0.55)
callout(s, I(0.5), I(5.95), I(12.3), I(0.95), "IP 계산",
        "태스크 1개 = IP 1개. 롤링 배포(maxPercent 200%)나 Blue/Green 배포 중에는 최대 2배가 필요합니다.",
        color=ACCENT)

s = new_slide("Cluster Auto Scaling의 결정 공식", notes=(
    "N이 0이고 대기 태스크가 있으면 200이라는 특수값으로 scale-out이 시작됩니다. "
    "target_capacity가 100보다 작으면 항상 여유 인스턴스를 둡니다."))
rect(s, I(0.5), I(1.5), I(12.3), I(1.15), LIGHT, None, MSO_SHAPE.RECTANGLE,
     label=["CapacityProviderReservation  =  M / N × 100",
            "N = 실행 중 인스턴스 수,  M = 실행 중 + PROVISIONING 태스크를 모두 배치하는 데 필요한 인스턴스 수"],
     size=22, bold=True, color=NAVY)
table(s, I(0.5), I(2.95), I(7.6), [
    ["상황", "M", "N", "값", "결과"],
    ["0대, 태스크 대기", "≥1", "0", "200", "scale-out"],
    ["3대 가득 + 대기", "5", "3", "167", "scale-out"],
    ["3대 중 1대 빔", "2", "3", "67", "scale-in"],
    ["딱 맞음", "3", "3", "100", "유지"],
], col_w=[3, 0.8, 0.8, 0.9, 1.6], size=15, row_h=0.52)
text(s, I(8.4), I(2.95), I(4.4), I(3.8), [
    ("target_capacity < 100", 0, {"bold": True}),
    ("항상 headroom 유지 → 부팅 대기 없음", 1),
    ("managed termination protection", 0, {"bold": True}),
    ("태스크 있는 인스턴스는 scale-in 금지", 1),
    ("managed draining", 0, {"bold": True}),
    ("종료 전 DRAINING → 태스크 재배치", 1),
    ("M 계산은 ASG 인스턴스 타입을 기준으로", 0, {"bold": True}),
    ("태스크가 어떤 타입에도 안 들어가면?  → GameDay 5", 1),
], size=16)

# ============================================================ Module 2 ====
section("태스크 라이프사이클과 서비스 간 통신", "상태 전이, 롤링 배포 시간, 그리고 Envoy", "Module 2 · 배포 & Service Connect")

s = new_slide("태스크 라이프사이클", notes=(
    "각 상태에서 시간을 쓰는 주체가 다릅니다. DEACTIVATING은 deregistration_delay, "
    "STOPPING은 앱의 SIGTERM 처리와 stopTimeout이 결정합니다."))
states = [("PROVISIONING", "ENI 생성/attach\nCAS 대기"), ("PENDING", "이미지 pull\n시크릿 주입"),
          ("ACTIVATING", "ALB 등록\nSC 등록"), ("RUNNING", ""), ("DEACTIVATING", "ALB deregister\ndraining"),
          ("STOPPING", "SIGTERM →\nstopTimeout → KILL"), ("DEPROVISIONING", "ENI 분리/삭제"),
          ("STOPPED", "stopCode\nstoppedReason")]
w, gap = I(1.42), I(0.16)
for i, (st, d) in enumerate(states):
    x = I(0.45) + i * (w + gap)
    fill = GREEN if st == "RUNNING" else (RED if st == "STOPPED" else NAVY)
    rect(s, x, I(2.0), w, I(0.85), fill, label=st, size=9, color=WHITE, bold=True)
    if d:
        text(s, x - I(0.05), I(3.0), w + I(0.1), I(1.0), d, size=12, color=MUTED, align=PP_ALIGN.CENTER)
    if i < len(states) - 1:
        arrow(s, x + w, I(2.42), x + w + gap, I(2.42), width=1.5)
callout(s, I(0.5), I(4.35), I(6.0), I(2.3), "시간을 결정하는 설정", [
    "deregistration_delay (기본 300초!)",
    "헬스체크 interval × healthy_threshold",
    "앱 graceful shutdown + stopTimeout",
    "health_check_grace_period",
], color=TEAL, size=15)
callout(s, I(6.8), I(4.35), I(6.0), I(2.3), "STOPPED 태스크가 말해 주는 것", [
    "stopCode: TaskFailedToStart / EssentialContainerExited …",
    "stoppedReason: ELB 헬스체크? 컨테이너 헬스체크?",
    "컨테이너 exitCode + reason (137 = SIGKILL)",
], color=ACCENT, size=15)

s = new_slide("롤링 배포는 왜 느린가", "desired 2 · minHealthy 100% · max 200%", notes=(
    "실습에서는 서비스 이벤트 타임스탬프로 각 구간을 측정합니다. 보통 deregistration_delay가 가장 큽니다."))
steps = [("새 태스크 기동", "PROVISIONING → RUNNING", I(2.2)), ("ALB healthy", "interval 10s × 2", I(1.6)),
         ("구 태스크 deregister", "deregistration_delay 30s", I(2.4)),
         ("구 태스크 종료", "SIGTERM → graceful 20s", I(2.0))]
x = I(0.6)
for i, (t, d, w) in enumerate(steps):
    rect(s, x, I(2.2), w, I(1.1), [TEAL, NAVY, ACCENT, MUTED][i], label=[t, d], size=15, color=WHITE,
         bold=True)
    x += w + I(0.12)
text(s, I(0.6), I(3.55), I(12), I(0.4), "← 한 배포 사이클 →", size=14, color=MUTED, align=PP_ALIGN.CENTER)
table(s, I(0.6), I(4.2), I(12.1), [
    ["조절 지점", "줄이면", "잃는 것"],
    ["deregistration_delay", "배포가 빨라짐", "장시간 요청 · keep-alive 커넥션 끊김"],
    ["헬스체크 주기", "빨리 healthy 판정", "오탐(flapping) 증가"],
    ["maximumPercent", "동시 교체 수", "IP · 용량 · 쿼터 소모 (Module 11)"],
], col_w=[3, 3, 6], size=15, row_h=0.55)

s = new_slide("Service Connect 동작 구조", notes=(
    "실습에서 api 컨테이너 /etc/hosts를 보면 inventory가 127.255.0.x로 매핑되어 있습니다. "
    "로컬 Envoy가 받아서 실제 inventory 태스크로 로드밸런싱합니다."))
rect(s, I(0.6), I(1.6), I(5.4), I(4.3), LIGHT, LINE, MSO_SHAPE.RECTANGLE)
text(s, I(0.8), I(1.7), I(5), I(0.4), "api 태스크", size=15, bold=True, color=NAVY)
rect(s, I(0.9), I(2.3), I(2.3), I(1.2), TEAL, label=["api 컨테이너", "GET inventory:8080"], size=15,
     color=WHITE, bold=True)
rect(s, I(3.5), I(2.3), I(2.2), I(1.2), NAVY, label=["Envoy", "ecs-service-connect"], size=15, color=WHITE,
     bold=True)
rect(s, I(0.9), I(3.9), I(4.8), I(1.7), WHITE, LINE,
     label=["/etc/hosts", "127.255.0.1  inventory", "→ 로컬 Envoy 로 향함"], size=15, bold=True)
arrow(s, I(3.2), I(2.9), I(3.5), I(2.9))
rect(s, I(7.6), I(1.6), I(5.1), I(4.3), LIGHT, LINE, MSO_SHAPE.RECTANGLE)
text(s, I(7.8), I(1.7), I(5), I(0.4), "inventory 태스크 × N", size=15, bold=True, color=NAVY)
for i in range(2):
    y = I(2.3 + i * 1.7)
    rect(s, I(7.9), y, I(2.0), I(1.2), NAVY, label=["Envoy", ":8080"], size=15, color=WHITE, bold=True)
    rect(s, I(10.2), y, I(2.2), I(1.2), TEAL, label=["inventory", "컨테이너"], size=15, color=WHITE, bold=True)
    arrow(s, I(9.9), y + I(0.6), I(10.2), y + I(0.6))
arrow(s, I(5.7), I(2.9), I(7.9), I(2.9), color=ACCENT, width=2.5)
arrow(s, I(5.7), I(3.0), I(7.9), I(4.6), color=ACCENT, width=2.5)
text(s, I(5.8), I(4.75), I(1.9), I(1.0), "클라이언트 측\n로드밸런싱\nretry · outlier", size=11, color=MUTED,
     align=PP_ALIGN.CENTER)
text(s, I(0.6), I(6.1), I(12.2), I(0.8),
     "endpoint 목록은 컨트롤 플레인이 Envoy에 직접 배포 → DNS TTL·캐시 문제 없음, ECS 밖에서는 호출 불가",
     size=15, color=INK)

s = new_slide("서비스 간 통신 방식 비교", notes="정답은 없습니다. 호출 주체가 ECS 밖에도 있다면 Service Connect만으로는 부족합니다.")
table(s, I(0.5), I(1.5), I(12.3), [
    ["", "Service Connect", "Cloud Map DNS", "Internal ALB"],
    ["이름 해석", "/etc/hosts → 로컬 Envoy", "Route 53 private DNS", "ALB DNS"],
    ["로드밸런싱", "클라이언트 Envoy (retry, outlier)", "DNS 라운드로빈", "ALB"],
    ["장애 호스트 처리", "outlier detection (연결 실패 기준)", "TTL과 클라이언트 캐시에 좌우", "타겟 헬스체크"],
    ["메트릭", "서비스 간 RequestCount · 5xx · 지연", "없음", "ALB 메트릭"],
    ["비용", "사이드카 CPU/메모리", "거의 없음", "시간당 + LCU"],
    ["ECS 밖에서 호출", "✗", "✓", "✓"],
], col_w=[2.3, 3.6, 3.2, 3.2], size=15, row_h=0.62)

# ============================================================ Module 3 ====
section("Capacity & Placement", "어디에, 몇 개를, 어떤 비용으로", "Module 3 · Capacity")

s = new_slide("Capacity Provider Strategy: base와 weight", notes=(
    "base를 먼저 채우고 나머지를 weight 비율로 나눕니다. Spot 용량이 없으면 FARGATE로 자동 fallback하지 않습니다."))
rect(s, I(0.6), I(1.6), I(5.6), I(1.6), LIGHT, None, MSO_SHAPE.RECTANGLE,
     label=["FARGATE  base=2  weight=1", "FARGATE_SPOT  base=0  weight=3"], size=19, bold=True, color=NAVY)
text(s, I(0.6), I(3.45), I(5.6), I(2.8), [
    ("desired = 6", 0, {"bold": True}),
    ("① base 먼저: FARGATE 2", 1),
    ("② 남은 4개를 1 : 3 → FARGATE 1, SPOT 3", 1),
    ("③ 합계: FARGATE 3 / SPOT 3", 1),
], size=18)
for i in range(6):
    color = TEAL if i < 3 else ACCENT
    rect(s, I(6.9 + (i % 3) * 1.95), I(1.75 + (i // 3) * 1.35), I(1.75), I(1.1), color,
         label=["FARGATE" if i < 3 else "SPOT", "base" if i < 2 else "weight"], size=15, color=WHITE, bold=True)
callout(s, I(6.9), I(4.65), I(5.8), I(1.9), "Spot의 현실", [
    "회수 시 SIGTERM → 2분 → 종료",
    "용량이 없으면 PROVISIONING에 머묾 (자동 fallback 없음)",
    "그래서 base로 최소 On-Demand를 보장",
], color=ACCENT, size=15)

s = new_slide("awsvpc의 ENI 밀도와 Trunking", notes=(
    "m6i.large는 ENI 3개 중 하나가 primary라서 trunking 없이는 태스크 2개가 한계입니다. "
    "CPU와 메모리가 남아도 더 들어가지 않습니다."))
for col, (title_, tasks, note) in enumerate([("Trunking OFF", 2, "ENI 3개 = primary 1 + 태스크 2"),
                                             ("Trunking ON", 8, "trunk ENI 1개 + branch ENI(VLAN) 다수")]):
    x0 = I(0.6 + col * 6.3)
    rect(s, x0, I(1.6), I(5.9), I(4.0), LIGHT, LINE, MSO_SHAPE.RECTANGLE)
    text(s, x0 + I(0.2), I(1.7), I(5), I(0.4), f"m6i.large · {title_}", size=16, bold=True, color=NAVY)
    rect(s, x0 + I(0.3), I(2.3), I(1.6), I(0.75), MUTED, label="primary ENI", size=13, color=WHITE, bold=True)
    if col == 1:
        rect(s, x0 + I(2.1), I(2.3), I(1.6), I(0.75), NAVY, label="trunk ENI", size=13, color=WHITE, bold=True)
    for t in range(tasks):
        rect(s, x0 + I(0.3) + (t % 4) * I(1.38), I(3.3) + (t // 4) * I(0.95), I(1.25), I(0.75), TEAL,
             label="task", size=13, color=WHITE, bold=True)
    text(s, x0 + I(0.2), I(5.1), I(5.5), I(0.4), note, size=14, color=MUTED)
text(s, I(0.6), I(5.85), I(12.2), I(1.0), [
    "put-account-setting-default awsvpcTrunking → 이후 등록되는 인스턴스부터 적용 (기존 인스턴스는 교체 필요)",
    "인스턴스 타입별 최대 태스크 수는 문서 표로 확인",
], size=15)

s = new_slide("Placement 전략: spread vs binpack", notes=(
    "binpack은 빈 인스턴스를 만들어서 CAS scale-in이 잘 됩니다. spread는 장애 내성이 좋지만 인스턴스를 더 유지합니다."))
table(s, I(0.5), I(1.5), I(12.3), [
    ["전략", "장점", "단점", "적합"],
    ["spread(AZ) → spread(instanceId)", "AZ · 인스턴스 장애 내성", "활용률 낮음, 빈 인스턴스가 잘 안 생김", "상시 API"],
    ["binpack(memory)", "인스턴스 최소화, CAS scale-in 유리", "장애 영향 범위 큼", "배치, 개발"],
], col_w=[3.4, 3.2, 3.7, 2.0], size=15, row_h=0.75)
callout(s, I(0.5), I(4.1), I(12.3), I(2.4), "CAS와의 상호작용", [
    "managed termination protection: 태스크가 1개라도 있으면 그 인스턴스는 줄지 않음",
    "spread는 태스크를 고르게 흩어 놓음 → 태스크가 줄어도 '빈 인스턴스'가 안 생김 → 비용 유지",
    "Fargate에는 placement 전략이 없음 (AZ spread가 기본)",
], color=TEAL, size=16)

# ============================================================ Module 4 ====
section("Auto Scaling", "메트릭 선택이 스케일링의 전부다", "Module 4 · Auto Scaling")

s = new_slide("Target Tracking의 내부", notes=(
    "정책 하나가 알람 두 개를 만듭니다. scale-in 알람은 기본적으로 훨씬 보수적입니다."))
rect(s, I(0.6), I(1.7), I(3.4), I(1.3), NAVY, label=["Target Tracking", "target = 50% CPU"], size=17,
     color=WHITE, bold=True)
rect(s, I(5.0), I(1.4), I(3.6), I(1.0), RED, label=["AlarmHigh", "짧은 평가 → scale-out"], size=15,
     color=WHITE, bold=True)
rect(s, I(5.0), I(2.6), I(3.6), I(1.0), TEAL, label=["AlarmLow", "긴 평가(약 15분) → scale-in"], size=15,
     color=WHITE, bold=True)
rect(s, I(9.6), I(1.9), I(3.1), I(1.1), LIGHT, LINE, label=["DesiredCount", "조정"], size=16, bold=True)
arrow(s, I(4.0), I(2.2), I(5.0), I(1.9))
arrow(s, I(4.0), I(2.5), I(5.0), I(3.1))
arrow(s, I(8.6), I(1.9), I(9.6), I(2.3))
arrow(s, I(8.6), I(3.1), I(9.6), I(2.6))
text(s, I(0.6), I(4.1), I(12.2), I(2.7), [
    ("ECSServiceAverageCPUUtilization = 서비스 전체 태스크의 평균", 0),
    ("한 태스크만 뜨거우면 평균에 묻힘", 1),
    ("I/O 바운드 API라면 CPU보다 ALBRequestCountPerTarget이 나은 신호", 0),
    ("Blue/Green에서는 target group이 바뀌면 ResourceLabel도 바뀜", 1),
    ("결국 스케일링 속도는 '태스크 기동 시간'에 묶임 → Module 9", 0, {"bold": True}),
], size=17)

s = new_slide("큐 기반 워커: Backlog per Task", notes=(
    "큐 길이 그대로 target tracking을 하면 태스크를 늘려도 메트릭이 즉시 줄지 않아 과도한 scale-out이 됩니다."))
rect(s, I(0.6), I(1.5), I(12.1), I(1.5), LIGHT, None, MSO_SHAPE.RECTANGLE,
     label=["backlog_per_task = ApproximateNumberOfMessagesVisible / RunningTaskCount",
            "target = 허용 지연(초) / 메시지당 처리 시간(초) = 10 / 1 = 10"], size=20, bold=True, color=NAVY)
table(s, I(0.6), I(3.3), I(6.6), [
    ["큐 길이", "태스크", "큐 길이 기준", "태스크당 기준"],
    ["1,000", "1", "scale-out", "1,000 → scale-out"],
    ["1,000", "50", "계속 scale-out", "20 → 거의 적정"],
    ["1,000", "100", "계속 scale-out", "10 → 유지"],
], col_w=[1.4, 1.2, 2.0, 2.4], size=14, row_h=0.55)
text(s, I(7.6), I(3.3), I(5.2), I(3.4), [
    ("metric math로 SQS + Container Insights 조합", 0),
    ("IF(tasks > 0, tasks, 1)로 0 나누기 방지", 1),
    ("SQS 메트릭은 1분 해상도 + 지연", 0),
    ("첫 scale-out까지 수 분이 걸릴 수 있음", 1),
    ("max_capacity · Fargate 쿼터가 상한", 0),
], size=16)

s = new_slide("Task Scale-in Protection으로 막을 수 있는 것", notes=(
    "Task Protection은 ECS가 '고르는' 종료만 막습니다. stop-task와 Spot 회수는 못 막습니다."))
table(s, I(0.5), I(1.5), I(12.3), [
    ["종료 원인", "Protection으로 막나?", "필요한 대응"],
    ["Auto Scaling scale-in", "✓", "PUT $ECS_AGENT_URI/task-protection/v1/state"],
    ["롤링 배포 (구 태스크 종료)", "✓ (보호가 풀리거나 만료될 때까지 대기)", "ExpiresInMinutes 적절히"],
    ["Fargate Spot 회수", "✗", "SIGTERM 처리 (graceful shutdown)"],
    ["크래시 / OOM", "✗", "visibility timeout + DLQ + 멱등성"],
    ["aws ecs stop-task", "✗", "-"],
], col_w=[3.3, 4.0, 5.0], size=15, row_h=0.6)
callout(s, I(0.5), I(5.4), I(12.3), I(1.2), "worker 앱의 패턴",
        "배치 시작 시 보호 ON → 큐가 2번 연속 비면 OFF. 메시지마다 켜고 끄면 Agent API 호출이 과도해집니다.",
        color=TEAL, size=15)

# ============================================================ Module 5 ====
section("Observability & Debugging", "컨테이너 단위까지 보고, 실행 중인 태스크 안으로 들어가기",
        "Module 5 · Observability")

s = new_slide("로그 파이프라인: awslogs vs FireLens", notes=(
    "FireLens는 Fluent Bit 사이드카입니다. Fargate에서는 설정 파일을 이미지에 넣어야 합니다 (S3 타입 미지원)."))
rect(s, I(0.6), I(1.6), I(2.4), I(1.0), TEAL, label="app stdout", size=15, color=WHITE, bold=True)
rect(s, I(4.0), I(1.6), I(3.0), I(1.0), NAVY, label=["awslogs 드라이버", "mode=non-blocking"], size=15,
     color=WHITE, bold=True)
rect(s, I(8.2), I(1.6), I(4.5), I(1.0), LIGHT, LINE, label="CloudWatch Logs", size=15, bold=True)
arrow(s, I(3.0), I(2.1), I(4.0), I(2.1))
arrow(s, I(7.0), I(2.1), I(8.2), I(2.1))
rect(s, I(0.6), I(3.1), I(2.4), I(1.0), TEAL, label="app stdout", size=15, color=WHITE, bold=True)
rect(s, I(4.0), I(3.1), I(3.0), I(1.0), ACCENT, label=["log-router (Fluent Bit)", "grep · modify · 메타데이터"],
     size=15, color=WHITE, bold=True)
rect(s, I(8.2), I(3.1), I(4.5), I(1.0), LIGHT, LINE, label="CloudWatch · S3 · OpenSearch …", size=15,
     bold=True)
arrow(s, I(3.0), I(3.6), I(4.0), I(3.6))
arrow(s, I(7.0), I(3.6), I(8.2), I(3.6))
text(s, I(0.6), I(4.5), I(12.2), I(2.3), [
    ("non-blocking: 로그 백엔드 장애가 앱 write를 막지 않음 ↔ 버퍼 초과 시 유실", 0),
    ("헬스체크 로그 = 수집 비용. FireLens grep 필터로 제거 (실습에서 검증)", 0),
    ("log-router essential=true: 라우터가 죽으면 태스크도 종료 / false면 로그가 조용히 사라짐", 0),
    ("enable-ecs-log-metadata: ecs_task_arn, container_name 자동 추가", 0),
    ("권한 주체가 task role로 바뀜: logs:PutLogEvents 없으면 로그가 조용히 유실 (실측)", 0),
], size=16)

s = new_slide("ECS Exec: 구조와 제약", notes=(
    "공식 문서 기준입니다. read-only root filesystem이면 Exec를 쓸 수 없고, Exec 명령은 항상 root로 실행됩니다."))
rect(s, I(0.6), I(1.7), I(2.3), I(1.1), NAVY, label=["사용자", "execute-command"], size=15, color=WHITE,
     bold=True)
rect(s, I(3.6), I(1.7), I(2.6), I(1.1), MUTED, label=["SSM Session", "Manager"], size=15, color=WHITE, bold=True)
rect(s, I(6.9), I(1.7), I(3.0), I(1.1), TEAL, label=["SSM agent", "컨테이너에 bind-mount"], size=15, color=WHITE,
     bold=True)
rect(s, I(10.6), I(1.7), I(2.1), I(1.1), LIGHT, LINE, label=["감사 로그", "CW Logs / S3"], size=15, bold=True)
arrow(s, I(2.9), I(2.25), I(3.6), I(2.25))
arrow(s, I(6.2), I(2.25), I(6.9), I(2.25))
arrow(s, I(9.9), I(2.25), I(10.6), I(2.25))
table(s, I(0.6), I(3.3), I(12.1), [
    ["제약 / 사실", "의미"],
    ["readonlyRootFilesystem이면 미지원", "하드닝과 디버깅이 정면 충돌 (Module 7)"],
    ["명령은 항상 root로 실행", "Exec 권한 = 사실상 컨테이너 root"],
    ["실행 중인 태스크에는 켤 수 없음", "enableExecuteCommand는 새 태스크부터"],
    ["ssm:StartSession 직접 호출은 로그 안 남음", "태스크 리소스에 대한 StartSession은 Deny 권장"],
], col_w=[5, 7], size=15, row_h=0.6)

# ============================================================ Module 6 ====
section("배포 전략", "무엇이 실패를 감지하고, 누가 롤백하는가", "Module 6 · Deployments")

s = new_slide("Circuit Breaker가 잡는 것과 못 잡는 것", notes=(
    "Circuit breaker는 '태스크가 뜨지 못하는' 실패를 셉니다. 헬스체크는 통과하는데 사용자 요청이 실패하는 경우는 알람이 필요합니다."))
callout(s, I(0.5), I(1.5), I(6.0), I(3.0), "Circuit Breaker (rolling)", [
    "Stage 1: RUNNING에 도달하지 못한 태스크 수",
    "Stage 2: ELB · Cloud Map · 컨테이너 헬스체크 실패",
    "임계값 = desired × 50%, 최소 3 · 최대 200 (기본)",
    "롤백 대상 = 마지막 COMPLETED 배포 (없으면 정체)",
    "이미지 pull 실패는 롤백까지 약 15분 (실측)",
], color=TEAL, size=15)
callout(s, I(6.8), I(1.5), I(6.0), I(3.0), "CloudWatch Alarm 롤백", [
    "앱 레벨 실패: 5xx 비율, 지연, 비즈니스 지표",
    "헬스체크는 통과하는데 사용자가 실패하는 경우",
    "롤링 중에는 신·구 버전 에러율이 섞여 희석됨",
    "평가 기간은 길게, 조건은 느슨하게 (3 중 1)",
], color=ACCENT, size=15)
table(s, I(0.5), I(4.85), I(12.3), [
    ["실패 유형", "Circuit Breaker", "Alarm"],
    ["이미지 pull 실패 · 즉시 크래시 · 헬스체크 실패", "✓", "△"],
    ["/products 30% 5xx (헬스체크 정상)", "✗", "✓"],
], col_w=[6.5, 2.9, 2.9], size=15, row_h=0.55)

s = new_slide("ECS Native Blue/Green", "test listener로 먼저 검증하고, bake time 동안 즉시 롤백 가능", notes=(
    "ECS가 listener rule 가중치를 직접 바꿉니다. 그래서 Terraform에서는 listener rule action을 ignore_changes로 둡니다."))
stages = ["RECONCILE\nSERVICE", "PRE\nSCALE_UP", "SCALE_UP", "POST\nSCALE_UP", "TEST\nTRAFFIC\nSHIFT",
          "POST_TEST\nTRAFFIC\nSHIFT", "PROD\nTRAFFIC\nSHIFT", "POST_PROD\nTRAFFIC\nSHIFT", "BAKE_TIME",
          "CLEAN_UP"]
w, gap = I(1.13), I(0.12)
for i, st in enumerate(stages):
    x = I(0.45) + i * (w + gap)
    hook = "POST_TEST" in st
    fill = ACCENT if hook else (TEAL if st.startswith("PROD") else NAVY)
    rect(s, x, I(1.85), w, I(1.15), fill, label=st.split("\n"), size=9, color=WHITE, bold=True, uniform=True)
    if i < len(stages) - 1:
        arrow(s, x + w, I(2.42), x + w + gap, I(2.42), width=1.25)
text(s, I(5.0), I(3.1), I(4.0), I(0.4), "▲ Lambda hook: :8080 으로 green 검증", size=13, color=ACCENT, bold=True)
table(s, I(0.5), I(3.7), I(12.3), [
    ["", "Rolling", "Native Blue/Green", "CodeDeploy B/G (기존)"],
    ["배포 중 용량", "maxPercent까지", "2배 (bake time 내내)", "2배"],
    ["프로덕션 전 검증", "✗", "test listener + lifecycle hook", "test listener + hook"],
    ["롤백", "구 태스크 재기동 (분)", "가중치 되돌림 (bake time 중 초 단위)", "리스너 전환"],
    ["Service Connect 함께 사용", "✓", "✓", "✗"],
], col_w=[2.9, 2.6, 3.9, 2.9], size=14, row_h=0.55)

# ============================================================ Module 7 ====
section("보안 하드닝", "컨테이너가 탈취됐다고 가정하고 설계하기", "Module 7 · Security")

s = new_slide("Execution Role vs Task Role", notes=(
    "컨테이너 안에서 169.254.170.2로 Task Role 자격증명을 얻을 수 있습니다. 앱 RCE = Task Role 권한입니다."))
table(s, I(0.5), I(1.5), I(12.3), [
    ["", "Execution Role", "Task Role"],
    ["사용 주체", "ECS Agent / Fargate 플랫폼", "컨테이너 안의 애플리케이션"],
    ["사용 시점", "태스크 시작 전 (pull · 시크릿 · 로그)", "실행 중 계속"],
    ["컨테이너에서 자격증명 획득", "✗", "✓  (169.254.170.2 엔드포인트)"],
    ["권한이 빠지면", "다음 태스크 시작 때 실패 (잠복 장애)", "앱 API 호출 실패"],
], col_w=[3.2, 4.2, 4.9], size=15, row_h=0.65)
callout(s, I(0.5), I(5.0), I(12.3), I(1.6), "Confused deputy 방지", [
    "ecs-tasks.amazonaws.com trust policy에 aws:SourceAccount + aws:SourceArn 조건",
    "다른 계정의 태스크 정의가 내 Role ARN을 지정하는 것을 trust policy 단계에서 차단",
], color=ACCENT, size=15)

s = new_slide("시크릿 주입과 컨테이너 하드닝", notes=(
    "환경변수로 주입된 시크릿은 /proc/1/environ, EC2라면 docker inspect로 보입니다. 로테이션하려면 재시작해야 합니다."))
table(s, I(0.5), I(1.5), I(6.3), [
    ["시크릿 주입 방식", "트레이드오프"],
    ["secrets → 환경변수", "코드 변경 없음 / 노출 경로 많음, 로테이션 시 재시작"],
    ["SDK 런타임 조회 + 캐시", "로테이션 반영 / 코드 변경, Task Role 권한"],
    ["사이드카 / 파일", "앱은 로컬만 읽음 / 사이드카 운영"],
], col_w=[2.4, 3.9], size=14, row_h=0.75)
table(s, I(7.1), I(1.5), I(5.7), [
    ["하드닝", "효과"],
    ["readonlyRootFilesystem", "바이너리 다운로드·변조 차단"],
    ["/tmp만 쓰기 가능 볼륨", "앱이 필요한 쓰기만 허용"],
    ["capabilities drop ALL", "NET_RAW 등 제거"],
    ["user 10001", "root 실행 금지"],
    ["ECS_AWSVPC_BLOCK_IMDS", "인스턴스 Role 탈취 차단"],
], col_w=[3.3, 2.4], size=13, row_h=0.55)
callout(s, I(0.5), I(5.1), I(12.3), I(1.5), "트레이드오프",
        "read-only FS를 켜면 ECS Exec를 쓸 수 없습니다. 평소에는 하드닝, 장애 시에는 break-glass용 리비전을 배포하는 식의 운영 설계가 필요합니다.",
        color=RED, size=15)

# ============================================================ Module 8 ====
section("GameDay", "장애를 일부러 만들고, 신호를 찾는 연습", "Module 8 · Troubleshooting")

s = new_slide("7가지 장애 시나리오", notes="각 시나리오는 '누군가의 변경'으로 위장되어 있습니다. 원인보다 '어디서 신호를 찾는가'가 핵심입니다.")
table(s, I(0.5), I(1.5), I(12.3), [
    ["#", "위장된 변경", "핵심 신호", "배울 것"],
    ["1", "새 버전 배포", "CannotPullContainerError", "circuit breaker 롤백, 사용자 영향 없음"],
    ["2", "IAM 정리", "ResourceInitializationError", "시크릿은 시작 시점만 → 잠복 장애"],
    ["3", "헬스체크 표준화", "Target.ResponseCodeMismatch", "ALB fail-open, 조용한 churn"],
    ["4", "메모리 하드 리밋", "OutOfMemoryError, exit 137", "137의 두 가지 원인 구분"],
    ["5", "대용량 배치", "PROVISIONING 정체", "CAS는 인스턴스 타입이 맞다고 가정"],
    ["6", "worker 신규 버전", "120초 후 exit 137, receive_count ≥ 2", "SIGTERM 처리, 멱등성, DLQ"],
    ["7", "SG 감사", "Envoy 503, 헬스체크 정상", "shallow vs deep health check"],
], col_w=[0.5, 2.3, 4.2, 5.3], size=14, row_h=0.6)

s = new_slide("어디부터 볼 것인가", notes="STOPPED 태스크 정보는 오래 남지 않습니다. 운영에서는 EventBridge로 보관하세요.")
order = [("1. 서비스 이벤트", "describe-services events"), ("2. 배포 상태", "rolloutState · failedTasks"),
         ("3. STOPPED 태스크", "stopCode · stoppedReason · exitCode"), ("4. 타겟 헬스", "describe-target-health"),
         ("5. 로그", "앱 · Service Connect · Exec 감사")]
for i, (t, d) in enumerate(order):
    rect(s, I(0.6 + i * 2.5), I(1.8), I(2.3), I(1.5), [NAVY, NAVY, ACCENT, TEAL, TEAL][i], label=[t, d],
         size=15, color=WHITE, bold=True)
    if i < 4:
        arrow(s, I(2.9 + i * 2.5), I(2.55), I(3.1 + i * 2.5), I(2.55))
callout(s, I(0.6), I(3.8), I(12.1), I(2.6), "운영 환경이라면", [
    "EventBridge: Task State Change / Service Action / Deployment State Change → 로그 · 알림",
    "SERVICE_DEPLOYMENT_FAILED 알림, UnHealthyHostCount, 태스크 교체 빈도 알람",
    "IAM · SG · 헬스체크 변경은 IaC로만 + drift detection",
], color=TEAL, size=16)

# ============================================================ Module 9 ====
section("태스크 기동 성능", "스케일링 속도의 바닥은 기동 시간이다", "Module 9 · Startup")

s = new_slide("기동 시간 분해", notes="startedAt 이후에도 앱 초기화, 컨테이너 헬스체크, ALB 헬스체크가 남아 있습니다.")
parts = [("provision", "용량 · ENI", I(2.2), NAVY), ("pull", "이미지 다운로드 + 압축 해제", I(4.6), ACCENT),
         ("start", "컨테이너 · 사이드카", I(1.8), TEAL), ("app ready", "초기화 · 헬스체크", I(2.6), MUTED)]
x = I(0.6)
for t, d, w, c in parts:
    rect(s, x, I(1.8), w, I(1.2), c, label=[t, d], size=15, color=WHITE, bold=True, shape=MSO_SHAPE.RECTANGLE)
    x += w
text(s, I(0.6), I(3.1), I(11.2), I(0.4),
     "createdAt → pullStartedAt → pullStoppedAt → startedAt → (healthy)", size=14, color=MUTED, mono=True)
text(s, I(0.6), I(3.8), I(12.2), I(3.0), [
    ("Fargate는 태스크마다 새 microVM → 이미지 캐시 없음", 0),
    ("이미지 크기가 곧 기동 시간. 압축 해제는 CPU 바운드 → 태스크 CPU 크기의 영향도 받음", 1),
    ("EC2는 캐시 가능 (ECS_IMAGE_PULL_BEHAVIOR) ↔ mutable 태그 위험", 0),
    ("측정 도구: scripts/startup-bench.sh + task-timeline.py", 0),
], size=17)

s = new_slide("SOCI: Seekable OCI lazy loading", notes=(
    "SOCI index는 이미지 digest에 묶여 있습니다. 빌드 파이프라인에서 convert 단계로 만드는 것이 일반적입니다."))
rect(s, I(0.6), I(1.6), I(5.8), I(2.3), LIGHT, LINE, MSO_SHAPE.RECTANGLE)
text(s, I(0.8), I(1.7), I(5.5), I(0.4), "일반 pull", size=16, bold=True, color=NAVY)
rect(s, I(0.9), I(2.3), I(4.4), I(0.6), ACCENT, label="레이어 전체 다운로드 (1GB)", size=14, color=WHITE,
     bold=True, shape=MSO_SHAPE.RECTANGLE)
rect(s, I(5.3), I(2.3), I(0.9), I(0.6), TEAL, label="start", size=13, color=WHITE, bold=True,
     shape=MSO_SHAPE.RECTANGLE)
rect(s, I(6.9), I(1.6), I(5.8), I(2.3), LIGHT, LINE, MSO_SHAPE.RECTANGLE)
text(s, I(7.1), I(1.7), I(5.5), I(0.4), "SOCI lazy loading", size=16, bold=True, color=NAVY)
rect(s, I(7.2), I(2.3), I(0.9), I(0.6), TEAL, label="start", size=13, color=WHITE, bold=True,
     shape=MSO_SHAPE.RECTANGLE)
rect(s, I(8.1), I(2.3), I(4.3), I(0.6), RGBColor(0xF6, 0xC9, 0xA4), label="필요한 파일만 그때그때", size=14,
     bold=True, shape=MSO_SHAPE.RECTANGLE)
text(s, I(0.6), I(4.2), I(6.0), I(2.6), [
    ("zTOC: 레이어 안 파일 위치 목차", 0),
    ("SOCI Index Manifest v2 (soci convert)", 0),
    ("10 MiB 미만 레이어는 건너뜀 (기본)", 1),
    ("Fargate는 index가 있으면 자동 사용", 0),
    ("태스크 정의 변경 불필요", 1),
], size=16)
callout(s, I(6.9), I(4.2), I(5.8), I(2.4), "주의할 점", [
    "앱이 기동 직후 대형 파일을 다 읽으면 이득이 작음",
    "서명 · 검증 도구가 index를 어떻게 다루는지 확인",
    "대안: 대형 파일은 S3/EFS, 멀티스테이지 빌드",
], color=ACCENT, size=15)

# =========================================================== Module 10 ====
section("EC2 호스트 내부", "Agent, CNI, cgroup이 맞물리는 방식", "Module 10 · Host Internals")

s = new_slide("컨테이너 인스턴스 안의 구성 요소", notes=(
    "awsvpc 태스크마다 pause 컨테이너가 네트워크 네임스페이스를 소유합니다. ENI는 호스트에서 사라지고 네임스페이스 안으로 들어갑니다."))
rect(s, I(0.6), I(1.55), I(12.1), I(5.2), LIGHT, LINE, MSO_SHAPE.RECTANGLE)
text(s, I(0.8), I(1.65), I(6), I(0.4), "EC2 인스턴스 (ECS-optimized AL2023)", size=15, bold=True, color=NAVY)
rect(s, I(0.9), I(2.2), I(2.6), I(1.0), NAVY, label=["ecs-init", "systemd"], size=15, color=WHITE, bold=True)
rect(s, I(3.9), I(2.2), I(2.6), I(1.0), NAVY, label=["ecs-agent", "컨테이너 · :51678"], size=15, color=WHITE,
     bold=True)
rect(s, I(6.9), I(2.2), I(2.6), I(1.0), MUTED, label=["Docker", "containerd"], size=15, color=WHITE, bold=True)
rect(s, I(9.9), I(2.2), I(2.5), I(1.0), MUTED, label=["CNI 플러그인", "ENI · ecs-bridge"], size=15,
     color=WHITE, bold=True)
arrow(s, I(3.5), I(2.7), I(3.9), I(2.7))
arrow(s, I(6.5), I(2.7), I(6.9), I(2.7))
arrow(s, I(9.5), I(2.7), I(9.9), I(2.7))
rect(s, I(0.9), I(3.65), I(11.5), I(2.85), WHITE, LINE, MSO_SHAPE.RECTANGLE)
text(s, I(1.1), I(3.75), I(6), I(0.4), "태스크 (네트워크 네임스페이스 + cgroup)", size=14, bold=True, color=TEAL)
rect(s, I(1.2), I(4.3), I(2.4), I(1.0), TEAL, label="pause", size=15, color=WHITE, bold=True)
rect(s, I(3.9), I(4.3), I(2.4), I(1.0), TEAL, label="app", size=15, color=WHITE, bold=True)
rect(s, I(6.6), I(4.3), I(2.4), I(1.0), TEAL, label="Envoy", size=15, color=WHITE, bold=True)
text(s, I(9.3), I(4.15), I(3.0), I(2.2), [
    ("eth0 = 태스크 ENI", -1),
    ("ecs-eth0 → 169.254.170.2", -1),
    ("cpu.max · memory.max", -1),
], size=14, mono=True)
text(s, I(1.2), I(5.5), I(7.8), I(0.8), "앱 컨테이너들은 pause가 소유한 네임스페이스에 합류", size=13, color=MUTED)

s = new_slide("cgroup v2 스로틀링과 Agent 단절", notes=(
    "평균 CPU가 40%여도 100ms 주기 안의 burst가 quota를 넘으면 스로틀됩니다. p99 지연에 직접 영향을 줍니다."))
callout(s, I(0.5), I(1.5), I(6.0), I(3.4), "CFS 스로틀링", [
    "태스크 cpu 512 → cpu.max = 50000 100000",
    "100ms마다 50ms만 사용 가능",
    "평균 40%라도 burst가 넘으면 nr_throttled 증가",
    "→ p99 지연 상승 (평균 지표에는 안 보임)",
], color=ACCENT, size=15)
callout(s, I(6.8), I(1.5), I(6.0), I(3.4), "Agent 단절 (systemctl stop ecs)", [
    "agentConnected = false",
    "실행 중 컨테이너와 트래픽은 계속 동작",
    "새 태스크는 그 인스턴스에 배치되지 않음",
    "재연결 시 상태 reconcile",
], color=TEAL, size=15)
text(s, I(0.5), I(5.2), I(12.3), I(1.5), [
    "데이터 플레인이 컨트롤 플레인과 독립적으로 도는 설계 → 장애에는 강하지만, 끊긴 인스턴스는 '조용히' 남는다",
    "agentConnected에 알람을 걸어야 하는 이유",
], size=16)

# =========================================================== Module 11 ====
section("규모와 한계", "태스크 수백 개에서 먼저 부딪히는 벽", "Module 11 · Scale")

s = new_slide("세 가지 벽", notes="모두 '정상 동작 중에는 보이지 않다가' 배포나 스케일아웃 순간에 드러납니다.")
for i, (t, body, c) in enumerate([
    ("서브넷 IP", ["태스크당 IP 1개", "배포 중 최대 2배, B/G는 green 전체", "/28 = 사용 가능 11개"], ACCENT),
    ("API throttling", ["계정+리전 token bucket", "describe-tasks는 호출당 100개", "폴링 → EventBridge로"], TEAL),
    ("기동 속도 · 동시성", ["Fargate 기동 속도 한도", "vCPU 쿼터", "maximumPercent의 실제 효과"], NAVY)]):
    callout(s, I(0.5 + i * 4.15), I(1.5), I(3.95), I(2.9), t, body, color=c, size=15)
table(s, I(0.5), I(4.7), I(12.3), [
    ["한계", "선행 지표", "감지 방법"],
    ["서브넷 IP", "AvailableIpAddressCount", "IPAM · 커스텀 메트릭 알람"],
    ["Fargate vCPU 쿼터", "사용량 / 쿼터", "AWS/Usage 메트릭 알람"],
    ["배포 정체", "PROVISIONING 지속 시간", "EventBridge 이벤트 측정"],
], col_w=[2.6, 4.0, 5.7], size=14, row_h=0.5)

# =========================================================== Module 12 ====
section("Service Connect 심화", "Envoy는 장애 상황에서 어떻게 행동하는가", "Module 12 · Service Connect")

s = new_slide("한 태스크만 망가졌을 때", notes=(
    "ECS 입장에서 그 태스크는 healthy입니다. Service Connect의 retry와 outlier detection은 '연결 실패'를 기준으로 동작합니다. "
    "연결은 정상이고 HTTP 500을 돌려주는 태스크는 보호하지 못합니다. 실측에서 에러율이 1/3로 계속 유지됐습니다."))
callout(s, I(0.5), I(1.5), I(6.0), I(2.6), "Envoy가 보호하는 장애", [
    "연결 실패: 태스크 종료 · 포트 닫힘 · 연결 리셋",
    "retry 2회 (다른 호스트로)",
    "30초에 연결 실패 5회 → 30~300초 제외",
], color=TEAL, size=15)
callout(s, I(6.8), I(1.5), I(6.0), I(2.6), "보호하지 못하는 장애", [
    "HTTP 500 응답 → 실측: 1/N 에러율 그대로 유지",
    "/health 정상 → ECS도 교체하지 않음",
    "대응: 의존성 반영 헬스체크 · 앱 retry · 태스크별 알람",
], color=RED, size=15)
text(s, I(0.5), I(4.4), I(12.3), I(0.5), "timeout 계층", size=17, bold=True, color=NAVY)
chain = ["Client", "ALB idle 60s", "api (uvicorn)", "httpx 5s", "Envoy 5s", "inventory"]
for i, c in enumerate(chain):
    rect(s, I(0.5 + i * 2.1), I(5.0), I(1.85), I(0.9), NAVY if i not in (3, 4) else ACCENT, label=c, size=14,
         color=WHITE, bold=True)
    if i < len(chain) - 1:
        arrow(s, I(2.35 + i * 2.1), I(5.45), I(2.6 + i * 2.1), I(5.45))
text(s, I(0.5), I(6.1), I(12.3), I(0.7), "안쪽 timeout이 바깥보다 짧아야 하고, 같은 값이면 누가 끊을지 예측할 수 없다",
     size=15, color=MUTED)

# =========================================================== Module 13 ====
section("멀티 리전 & 크로스 계정", "이미지, 인프라, 트래픽을 리전 밖으로", "Module 13 · Multi-region")

s = new_slide("DR 구성: ECR 복제 + Global Accelerator", notes=(
    "ALB endpoint의 health는 ALB target health를 따릅니다. primary의 api가 0개가 되면 DR로 넘어갑니다."))
rect(s, I(4.4), I(1.45), I(4.5), I(0.9), NAVY, label=["Global Accelerator", "Anycast IP × 2 · traffic dial"],
     size=15, color=WHITE, bold=True)
for i, (reg, sub) in enumerate([("ap-northeast-2 (primary)", "ALB → api / inventory / worker"),
                                ("ap-northeast-1 (DR)", "ALB → api / inventory / worker")]):
    x = I(0.6 + i * 6.4)
    rect(s, x, I(2.9), I(5.9), I(2.0), LIGHT, LINE, MSO_SHAPE.RECTANGLE)
    text(s, x + I(0.2), I(3.0), I(5.5), I(0.4), reg, size=15, bold=True, color=NAVY)
    rect(s, x + I(0.3), I(3.5), I(5.3), I(0.6), TEAL, label=sub, size=14, color=WHITE, bold=True)
    ecr_x, sqs_x = (x + I(3.1), x + I(0.3)) if i == 0 else (x + I(0.3), x + I(3.1))
    rect(s, ecr_x, I(4.2), I(2.5), I(0.5), WHITE, LINE, label="ECR ecs-ws/*", size=13, bold=True)
    rect(s, sqs_x, I(4.2), I(2.5), I(0.5), WHITE, LINE, label="SQS · Secrets (독립)", size=13, bold=True)
arrow(s, I(5.5), I(2.35), I(3.5), I(2.9))
arrow(s, I(7.8), I(2.35), I(9.8), I(2.9))
arrow(s, I(6.2), I(4.45), I(7.3), I(4.45), color=ACCENT, width=2.25)
text(s, I(5.95), I(3.95), I(1.6), I(0.3), "replication", size=11, color=ACCENT, align=PP_ALIGN.CENTER, bold=True)
text(s, I(0.6), I(5.2), I(12.2), I(1.6), [
    "같은 Terraform 코드 + workspace(dr) · 이름(IAM 글로벌 리소스)만 다르게",
    "상태(SQS 메시지, DB)는 따로 설계해야 한다 · pilot light vs warm standby",
    "Route 53 failover와 비교: DNS TTL · 클라이언트 캐시 · 고정 IP",
], size=15)

s = new_slide("크로스 계정 ECR", notes="KMS로 암호화된 리포지토리라면 key policy도 함께 열어야 합니다. 가장 자주 빠뜨리는 부분입니다.")
rect(s, I(0.6), I(1.6), I(5.4), I(2.6), LIGHT, LINE, MSO_SHAPE.RECTANGLE,
     label=["Build 계정", "ECR 리포지토리 정책: 워크로드 계정 허용", "aws:PrincipalArn / aws:PrincipalOrgID 조건",
            "(KMS 암호화 시 key policy도)"], size=16, bold=True)
rect(s, I(7.3), I(1.6), I(5.4), I(2.6), LIGHT, LINE, MSO_SHAPE.RECTANGLE,
     label=["Workload 계정", "execution role: AmazonECSTaskExecutionRolePolicy", "SCP로 허용 레지스트리 제한"],
     size=16, bold=True)
arrow(s, I(7.3), I(2.9), I(6.0), I(2.9), color=ACCENT, width=2.5)
text(s, I(6.05), I(2.45), I(1.2), I(0.4), "pull", size=13, color=ACCENT, align=PP_ALIGN.CENTER, bold=True)
text(s, I(0.6), I(4.6), I(12.2), I(2.2), [
    "ECR 복제는 크로스 계정도 지원 (대상 레지스트리에 registry permission 필요)",
    "'어떤 이미지가 프로덕션에서 실행될 수 있는가' → 이미지 서명 검증 + SCP",
], size=17)

# 마무리 ---------------------------------------------------------------------
section("이제 실습으로", "docs/00-setup.md 부터 시작합니다", "Wrap-up")

s = new_slide("핵심 요약", notes="각 모듈의 한 줄 요약입니다. 실습 전에 다시 한 번 짚어 줍니다.")
table(s, I(0.5), I(1.45), I(12.3), [
    ["주제", "한 줄 요약"],
    ["용량", "CAS는 M/N×100, awsvpc는 ENI가 먼저 바닥난다"],
    ["배포", "circuit breaker는 '못 뜨는' 실패만, 앱 실패는 알람과 hook으로"],
    ["스케일링", "큐 길이가 아니라 태스크당 backlog, 속도의 바닥은 기동 시간"],
    ["서비스 통신", "Envoy가 장애 호스트를 가려 준다. 그래서 ECS는 모른다"],
    ["보안", "앱 RCE = Task Role, 하드닝과 Exec는 충돌한다"],
    ["운영", "STOPPED 태스크와 이벤트는 금방 사라진다. EventBridge로 남겨라"],
], col_w=[2.2, 10.1], size=16, row_h=0.65)

prs.save(OUT)
print(f"saved {OUT} ({_page['n']} slides)")
