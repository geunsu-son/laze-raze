import { useState, type ReactNode } from "react";
import { AlertDialog } from "@astryxdesign/core/AlertDialog";
import { Avatar } from "@astryxdesign/core/Avatar";
import { AvatarGroup, AvatarGroupOverflow } from "@astryxdesign/core/AvatarGroup";
import { Badge } from "@astryxdesign/core/Badge";
import { Banner } from "@astryxdesign/core/Banner";
import { BreadcrumbItem, Breadcrumbs } from "@astryxdesign/core/Breadcrumbs";
import { Button } from "@astryxdesign/core/Button";
import { ButtonGroup } from "@astryxdesign/core/ButtonGroup";
import { Calendar } from "@astryxdesign/core/Calendar";
import { Card } from "@astryxdesign/core/Card";
import { CheckboxInput } from "@astryxdesign/core/CheckboxInput";
import { Collapsible } from "@astryxdesign/core/Collapsible";
import { DateInput } from "@astryxdesign/core/DateInput";
import { Dialog } from "@astryxdesign/core/Dialog";
import { Divider } from "@astryxdesign/core/Divider";
import { Drawer } from "@astryxdesign/core/Drawer";
import { EmptyState } from "@astryxdesign/core/EmptyState";
import { IconButton } from "@astryxdesign/core/IconButton";
import { List, ListItem } from "@astryxdesign/core/List";
import { Pagination } from "@astryxdesign/core/Pagination";
import { Popover } from "@astryxdesign/core/Popover";
import { ProgressBar } from "@astryxdesign/core/ProgressBar";
import { RadioList, RadioListItem } from "@astryxdesign/core/RadioList";
import { Selector } from "@astryxdesign/core/Selector";
import { SegmentedControl, SegmentedControlItem } from "@astryxdesign/core/SegmentedControl";
import { Skeleton } from "@astryxdesign/core/Skeleton";
import { Slider } from "@astryxdesign/core/Slider";
import { Spinner } from "@astryxdesign/core/Spinner";
import { Stack } from "@astryxdesign/core/Stack";
import { StatusDot } from "@astryxdesign/core/StatusDot";
import { Switch } from "@astryxdesign/core/Switch";
import { Tab, TabList } from "@astryxdesign/core/TabList";
import { Table } from "@astryxdesign/core/Table";
import { Text } from "@astryxdesign/core/Text";
import { TextArea } from "@astryxdesign/core/TextArea";
import { TextInput } from "@astryxdesign/core/TextInput";
import { TimeInput } from "@astryxdesign/core/TimeInput";
import { Toast } from "@astryxdesign/core/Toast";
import { Token } from "@astryxdesign/core/Token";
import { ToggleButton, ToggleButtonGroup } from "@astryxdesign/core/ToggleButton";
import { Tooltip } from "@astryxdesign/core/Tooltip";
import { Heading } from "@astryxdesign/core/Heading";
import { formatDate } from "./dates";
import { TimedTodoRow } from "./TimedTodoRow";
import type { Tag, Todo } from "./types";

const categories = ["전체", "액션/버튼", "입력/폼", "네비게이션", "데이터/표시", "피드백/상태", "오버레이", "플래너 조합"] as const;
type GalleryCategory = (typeof categories)[number];
type GalleryRow = { id: string; item: string; done: string } & Record<string, unknown>;

const galleryRows: GalleryRow[] = [
  { id: "one", item: "주간 리뷰 초안", done: "미완료" },
  { id: "two", item: "점심 산책", done: "완료" },
];

export function ComponentGallery() {
  const [search, setSearch] = useState("");
  const [category, setCategory] = useState<GalleryCategory>("전체");
  const [pressCount, setPressCount] = useState(0);
  const [toggle, setToggle] = useState(false);
  const [groupValue, setGroupValue] = useState<string | null>("daily");
  const [inputValue, setInputValue] = useState("오늘 할 일");
  const [areaValue, setAreaValue] = useState("오늘은 산책을 다녀왔어요.");
  const [checked, setChecked] = useState(true);
  const [switchValue, setSwitchValue] = useState(true);
  const [radioValue, setRadioValue] = useState("laze");
  const [sliderValue, setSliderValue] = useState(64);
  const [selectorValue, setSelectorValue] = useState("업무");
  const [demoDate, setDemoDate] = useState("2026-11-30");
  const [demoTime, setDemoTime] = useState("09:30");
  const [segment, setSegment] = useState("일간");
  const [tab, setTab] = useState("시간 지정");
  const [page, setPage] = useState(2);
  const [selectedCalendarDate, setSelectedCalendarDate] = useState<string | null>("2026-11-30");
  const [dialogOpen, setDialogOpen] = useState(false);
  const [alertOpen, setAlertOpen] = useState(false);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [toastOpen, setToastOpen] = useState(true);
  const [tokenVisible, setTokenVisible] = useState(true);
  const [routineChecked, setRoutineChecked] = useState(false);
  const timedRowTag: Tag = { id: "gallery-work-tag", name: "업무", memo: "", color: "slate", archived: false, order: 0, createdAt: "", updatedAt: "" };
  const timedRowDemo: Todo = { id: "gallery-time-row", title: "Laze/Raze 시안 리뷰", date: "2026-11-30", startTime: "15:00", durationMin: 60, tagIds: [timedRowTag.id], primaryTagId: timedRowTag.id, priority: "중간", memo: "", done: routineChecked, createdAt: "", updatedAt: "" };

  const demoItems: Array<{ name: string; category: Exclude<GalleryCategory, "전체">; description: string; demo: ReactNode }> = [
    { name: "Button", category: "액션/버튼", description: "주요 동작, 보조 동작, 크기별 버튼", demo: <Stack direction="horizontal" gap={2}><Button label={`저장 ${pressCount}`} variant="primary" onClick={() => setPressCount(pressCount + 1)} /><Button label="보조" variant="secondary" /><Button label="위험 동작" variant="destructive" /></Stack> },
    { name: "IconButton", category: "액션/버튼", description: "아이콘만 있는 동작 버튼", demo: <IconButton label="새 항목" icon="＋" variant="primary" onClick={() => setPressCount(pressCount + 1)} /> },
    { name: "ButtonGroup", category: "액션/버튼", description: "서로 이어진 버튼 그룹", demo: <ButtonGroup label="기간 선택" size="sm"><Button label="오늘" variant="secondary" /><Button label="이번 주" variant="secondary" /><Button label="이번 달" variant="secondary" /></ButtonGroup> },
    { name: "ToggleButton", category: "액션/버튼", description: "켜짐 상태를 표시하는 토글 버튼", demo: <ToggleButton label="집중 모드" isPressed={toggle} onPressedChange={setToggle} /> },
    { name: "ToggleButtonGroup", category: "액션/버튼", description: "한 번에 한 항목을 고르는 토글 그룹", demo: <ToggleButtonGroup label="플래너 보기" value={groupValue} onChange={(value) => setGroupValue(typeof value === "string" ? value : null)}><ToggleButton value="daily" label="일간" /><ToggleButton value="weekly" label="주간" /><ToggleButton value="monthly" label="월간" /></ToggleButtonGroup> },

    { name: "TextInput", category: "입력/폼", description: "한 줄 텍스트 입력", demo: <TextInput label="할 일" value={inputValue} onChange={setInputValue} /> },
    { name: "TextArea", category: "입력/폼", description: "여러 줄 기록 입력", demo: <TextArea label="메모" value={areaValue} onChange={setAreaValue} rows={3} /> },
    { name: "CheckboxInput", category: "입력/폼", description: "체크 여부를 설정하는 입력", demo: <CheckboxInput label="준비물 확인" value={checked} onChange={setChecked} /> },
    { name: "Switch", category: "입력/폼", description: "즉시 적용되는 켜기/끄기 설정", demo: <Switch label="알림 받기" value={switchValue} onChange={setSwitchValue} /> },
    { name: "RadioList", category: "입력/폼", description: "한 가지 옵션을 선택하는 라디오 목록", demo: <RadioList label="테마 선택" value={radioValue} onChange={setRadioValue} orientation="horizontal"><RadioListItem value="laze" label="🌸 Laze" /><RadioListItem value="raze" label="⚡ Raze" /></RadioList> },
    { name: "Slider", category: "입력/폼", description: "범위 안의 값을 조절하는 슬라이더", demo: <Slider label="하루 에너지" value={sliderValue} onChange={(value: number | [number, number]) => setSliderValue(typeof value === "number" ? value : value[0])} formatValue={(value) => `${value}%`} /> },
    { name: "Selector", category: "입력/폼", description: "검색 가능한 선택 목록", demo: <Selector label="태그" value={selectorValue} options={["업무", "프로젝트", "건강"]} onChange={(value) => value && setSelectorValue(value)} hasSearch /> },
    { name: "DateInput", category: "입력/폼", description: "날짜를 입력하거나 달력에서 고르기", demo: <DateInput label="날짜" value={demoDate as never} onChange={(value) => value && setDemoDate(value)} weekStartsOn="mon" format="date_weekday" /> },
    { name: "TimeInput", category: "입력/폼", description: "24시간 형식의 시간 입력", demo: <TimeInput label="시작 시각" value={demoTime as never} onChange={(value) => value && setDemoTime(value)} hourFormat="24h" /> },

    { name: "SegmentedControl", category: "네비게이션", description: "같은 수준의 보기 중 하나를 선택", demo: <SegmentedControl label="화면 보기" value={segment} onChange={setSegment}><SegmentedControlItem value="일간" label="일간" /><SegmentedControlItem value="주간" label="주간" /><SegmentedControlItem value="월간" label="월간" /></SegmentedControl> },
    { name: "Breadcrumbs", category: "네비게이션", description: "현재 위치까지의 탐색 경로", demo: <Breadcrumbs label="페이지 경로"><BreadcrumbItem href="#">플래너</BreadcrumbItem><BreadcrumbItem href="#">주간</BreadcrumbItem><BreadcrumbItem isCurrent>리뷰</BreadcrumbItem></Breadcrumbs> },
    { name: "TabList", category: "네비게이션", description: "관련 화면 사이를 전환하는 탭", demo: <TabList value={tab} onChange={setTab} size="sm"><Tab value="시간 지정" label="시간 지정" /><Tab value="할일" label="할일" /><Tab value="루틴" label="루틴" /></TabList> },
    { name: "Pagination", category: "네비게이션", description: "페이지 단위 목록 이동", demo: <Pagination page={page} onChange={setPage} totalItems={56} pageSize={10} label="샘플 페이지 이동" size="sm" /> },
    { name: "Collapsible", category: "네비게이션", description: "필요한 내용을 펼치고 접기", demo: <Collapsible trigger={<strong>이번 주 메모 보기</strong>} defaultIsOpen={false}><Text as="p">이번 주에는 꼭 필요한 일부터 차분히 처리해요.</Text></Collapsible> },

    { name: "Badge", category: "데이터/표시", description: "완료 여부나 분류를 짧게 표시", demo: <Stack direction="horizontal" gap={2}><Badge label="미완료" variant="info" /><Badge label="완료" variant="success" /><Badge label="높음" variant="warning" /></Stack> },
    { name: "Token", category: "데이터/표시", description: "분류를 표시하고 제거할 수 있는 토큰", demo: tokenVisible ? <Token label="건강" color="green" onRemove={() => setTokenVisible(false)} /> : <Button label="토큰 다시 보기" size="sm" onClick={() => setTokenVisible(true)} /> },
    { name: "Avatar", category: "데이터/표시", description: "사람이나 팀의 프로필 표시", demo: <Avatar name="민서" size="lg" /> },
    { name: "AvatarGroup", category: "데이터/표시", description: "함께 참여하는 사람을 겹쳐 표시", demo: <AvatarGroup size="md"><Avatar name="민서" /><Avatar name="지우" /><Avatar name="서준" /></AvatarGroup> },
    { name: "AvatarGroupOverflow", category: "데이터/표시", description: "숨겨진 프로필 수 표시", demo: <AvatarGroup size="sm"><Avatar name="민서" /><Avatar name="지우" /><AvatarGroupOverflow count={4} /></AvatarGroup> },
    { name: "Card", category: "데이터/표시", description: "내용을 구분하는 표면 패널", demo: <Card><section className="sample-card"><Heading level={4}>주간 리뷰</Heading><Text as="p">차분히 정리한 이번 주 기록</Text></section></Card> },
    { name: "List", category: "데이터/표시", description: "같은 구조의 항목 목록", demo: <List header="오늘 할일" hasDividers><ListItem label="08:30 아침 천천히 시작하기" /><ListItem label="12:30 점심 산책" /><ListItem label="15:00 시안 리뷰" /></List> },
    { name: "Table", category: "데이터/표시", description: "할일과 완료 여부를 행과 열로 비교", demo: <Table<GalleryRow> data={galleryRows} columns={[{ key: "item", header: "항목" }, { key: "done", header: "완료 여부" }]} idKey="id" density="compact" hasHover /> },
    { name: "ProgressBar", category: "데이터/표시", description: "목표에 대한 현재 진행률", demo: <ProgressBar label="오늘 완료율" value={64} hasValueLabel /> },
    { name: "Calendar", category: "데이터/표시", description: "날짜를 선택하는 달력", demo: <Calendar mode="single" value={selectedCalendarDate as never} onChange={(value) => { if (typeof value === "string") setSelectedCalendarDate(value); }} focusDate={demoDate as never} onFocusDateChange={setDemoDate} weekStartsOn="mon" /> },
    { name: "Divider", category: "데이터/표시", description: "콘텐츠 사이를 구분하는 선", demo: <section className="divider-example"><Text as="p">시간 지정 할일</Text><Divider label="오늘" /><Text as="p">나머지 할일</Text></section> },
    { name: "Stack", category: "데이터/표시", description: "간격을 맞춰 항목을 쌓는 레이아웃", demo: <Stack direction="horizontal" gap={3}><Badge label="할일" /><Badge label="공부" /><Badge label="메모" /></Stack> },
    { name: "Heading", category: "데이터/표시", description: "위계가 있는 제목", demo: <Heading level={3}>이번 주 계획</Heading> },
    { name: "Text", category: "데이터/표시", description: "본문, 보조 문구, 코드 텍스트", demo: <Stack gap={2}><Text as="p">오늘은 천천히 시작해요.</Text><Text type="supporting">보조 설명과 메타데이터</Text></Stack> },

    { name: "Banner", category: "피드백/상태", description: "중요한 안내와 상태 메시지", demo: <Banner status="success" title="저장했습니다" description="변경 사항이 서버에 반영됐습니다." collapsible={false} /> },
    { name: "EmptyState", category: "피드백/상태", description: "목록에 항목이 없을 때의 안내", demo: <EmptyState title="할일이 없습니다" description="새 할일을 추가해 보세요." actions={<Button label="할일 추가" variant="secondary" />} isCompact /> },
    { name: "Spinner", category: "피드백/상태", description: "진행 중인 작업 표시", demo: <Spinner label="불러오는 중" size="md" /> },
    { name: "Skeleton", category: "피드백/상태", description: "콘텐츠가 나타나기 전 자리 표시", demo: <Stack gap={2}><Skeleton width="75%" height="1rem" /><Skeleton width="100%" height="1rem" /><Skeleton width="50%" height="1rem" /></Stack> },
    { name: "StatusDot", category: "피드백/상태", description: "작은 상태 표시등", demo: <Stack direction="horizontal" gap={3}><StatusDot variant="success" label="정상" tooltip="연결 정상" /><StatusDot variant="warning" label="대기" isPulsing tooltip="확인 대기" /></Stack> },
    { name: "Toast", category: "피드백/상태", description: "짧게 표시되는 작업 결과", demo: toastOpen ? <Toast type="info" body="기록을 저장했습니다." autoHideDuration={5000} onDismiss={() => setToastOpen(false)} isAutoHide={false} /> : <Button label="토스트 다시 보기" size="sm" onClick={() => setToastOpen(true)} /> },

    { name: "Dialog", category: "오버레이", description: "현재 작업 위에 여는 대화상자", demo: <><Button label="다이얼로그 열기" onClick={() => setDialogOpen(true)} /><Dialog isOpen={dialogOpen} onOpenChange={setDialogOpen} width={420} padding={4}><section className="overlay-demo"><Heading level={3}>빠른 메모</Heading><Text as="p">대화상자 안에서 내용을 확인해요.</Text><Button label="확인" variant="primary" onClick={() => setDialogOpen(false)} /></section></Dialog></> },
    { name: "AlertDialog", category: "오버레이", description: "영향이 큰 작업을 확인하는 대화상자", demo: <><Button label="초기화 확인" variant="destructive" onClick={() => setAlertOpen(true)} /><AlertDialog isOpen={alertOpen} onOpenChange={setAlertOpen} title="초기화할까요?" description="샘플 데이터로 돌아갑니다." actionLabel="초기화" cancelLabel="취소" onAction={() => setAlertOpen(false)} /></> },
    { name: "Drawer", category: "오버레이", description: "화면 가장자리에서 여는 상세 패널", demo: <><Button label="상세 패널 열기" onClick={() => setDrawerOpen(true)} /><Drawer isOpen={drawerOpen} onOpenChange={setDrawerOpen} label="할일 상세"><section className="overlay-demo"><Heading level={3}>할일 상세</Heading><Text as="p">시작 15:00 · 소요 60분</Text><Button label="닫기" onClick={() => setDrawerOpen(false)} /></section></Drawer></> },
    { name: "Popover", category: "오버레이", description: "버튼에 연결된 작은 정보 패널", demo: <Popover content={<Text as="p">선택한 날짜에 할일 3개가 있어요.</Text>} label="날짜 정보"><Button label="날짜 정보 보기" variant="secondary" /></Popover> },
    { name: "Tooltip", category: "오버레이", description: "컨트롤의 짧은 보조 설명", demo: <Tooltip content="변경 사항은 자동 저장됩니다."><Button label="저장 안내" variant="ghost" /></Tooltip> },

    { name: "시간 지정 할일 행", category: "플래너 조합", description: "시각, 대표 태그, 완료 여부를 결합한 할일 행", demo: <TimedTodoRow todo={timedRowDemo} primaryTag={timedRowTag} density="comfortable" variant="gallery" showTime timeLabel="15:00–16:00" onToggleDone={setRoutineChecked} onEdit={() => {}} onDelete={() => {}} /> },
    { name: "할 일 카드", category: "플래너 조합", description: "할 일 제목과 중요도, 완료 여부를 결합", demo: <Card><section className="planner-demo-todo"><CheckboxInput label="주간 리뷰 초안" value={routineChecked} onChange={setRoutineChecked} /><Badge label="높음" variant="warning" /><Badge label={routineChecked ? "완료" : "미완료"} variant={routineChecked ? "success" : "neutral"} /></section></Card> },
    { name: "루틴 셀", category: "플래너 조합", description: "요일별 체크 상태를 표시하는 루틴 셀", demo: <section className="routine-cell-demo"><strong>물 2L 마시기</strong><button type="button" className={`routine-grid-cell ${routineChecked ? "checked" : ""}`} aria-label="물 2L 마시기 완료" aria-pressed={routineChecked} onClick={() => setRoutineChecked(!routineChecked)}>{routineChecked ? "✓" : "·"}</button></section> },
    { name: "통계 필", category: "플래너 조합", description: "오늘 완료율과 남은 할일을 나란히 표시", demo: <section className="header-metrics"><p className="stat-pill"><small>완료율</small><strong>64%</strong></p><p className="stat-pill"><small>남은 할일</small><strong>3건</strong></p></section> },
  ];

  const filtered = demoItems.filter((item) => {
    const matchesCategory = category === "전체" || item.category === category;
    const matchesSearch = `${item.name} ${item.category} ${item.description}`.toLocaleLowerCase().includes(search.toLocaleLowerCase());
    return matchesCategory && matchesSearch;
  });

  return (
    <section className="view-page component-gallery">
      <header className="view-title"><section><p className="eyebrow">실제 컴포넌트 탐색</p><h1>컴포넌트</h1><p className="muted">검색하고, 분류하고, 직접 조작하며 Astryx 디자인 시스템을 살펴보세요.</p></section><Badge label={`${demoItems.length}개`} variant="info" /></header>
      <section className="gallery-controls">
        <TextInput label="컴포넌트 검색" value={search} onChange={setSearch} placeholder="이름 또는 설명 검색" hasClear />
        <section className="gallery-category-desktop">
          <SegmentedControl label="컴포넌트 분류" value={category} onChange={(value) => setCategory(value as GalleryCategory)} layout="fill" size="sm">
            {categories.map((item) => <SegmentedControlItem key={item} value={item} label={item} />)}
          </SegmentedControl>
        </section>
        <nav className="gallery-category-chips" aria-label="컴포넌트 분류">
          {categories.map((item) => <button key={item} type="button" className={`gallery-category-chip ${category === item ? "is-selected" : ""}`} aria-pressed={category === item} onClick={() => setCategory(item)}>{item}</button>)}
        </nav>
      </section>
      <p className="gallery-result-count">{filtered.length}개 표시 · 테마 스위치가 모든 미리보기에 바로 적용됩니다.</p>
      <section className="gallery-grid">
        {filtered.map((item) => (
          <Card key={item.name}>
            <article className="gallery-card">
              <header><p className="eyebrow">{item.category}</p><Heading level={3}>{item.name}</Heading><Text as="p" type="supporting">{item.description}</Text></header>
              <section className="gallery-demo">{item.demo}</section>
            </article>
          </Card>
        ))}
        {!filtered.length && <EmptyState title="검색 결과가 없습니다" description="검색어 또는 분류를 바꿔보세요." isCompact />}
      </section>
      <p className="gallery-date-note">샘플 날짜: {formatDate(demoDate)} · 선택한 시각: {demoTime}</p>
    </section>
  );
}
