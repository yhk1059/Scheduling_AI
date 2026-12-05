import Link from "next/link";

import DemoVideoButton from "@/components/DemoVideo";
import { ChangeFragment, HeroShowcase } from "@/components/HeroSequence";
import { LandingFooter, SectionHead, body, container, section } from "@/components/landing";
import { ui } from "@/components/ui";
import { Mark } from "@/components/Wordmark";
import { PRODUCT_NAME } from "@/lib/product";

// 01: 매니저·직원의 말(왼쪽)과 이 서비스에서 달라지는 점(오른쪽)을 한 줄씩 짝짓는다. 왼쪽 면은 줄마다 어두워진다.
const PAINS = [
  {
    who: "직원",
    messages: ["점장님, 다음 주 화요일 저녁은 안 돼요! 아까 말한 거 바뀌었어요."],
    title: "가능 시간은 직원이 직접 칠해요",
    body: "단체 대화방에 링크 하나만 올리세요. 메신저를 보며 옮겨 적지 않아도 돼요.",
  },
  {
    who: "매니저",
    messages: ["토요일 마감 채웠더니 민수 씨가 일요일 오픈이네… 이거 바꾸면 또 어디가 비고."],
    title: "말로 적은 조건을 모두 지켜서 짜요",
    body: "“마감 다음 날 오픈은 안 돼요”처럼 한 번 적어 두면, 칸을 고칠 때마다 다시 따질 필요가 없어요.",
  },
  {
    who: "매니저",
    messages: ["이 인원으로 되긴 되는 거야?", "어디부터 바꿔야 하지…"],
    title: "안 되면 무엇을 바꿀지 알려 줘요",
    body: "어느 조건끼리 부딪히는지와, 바꾸면 되는 값을 함께 보여 줘요.",
  },
] as const;
// 줄마다 왼쪽 면 바탕과 이름 글자색. 데스크톱에서는 세 면이 이어진 한 기둥이 된다.
const PAIN_TONE = [
  { panel: "bg-soft lg:rounded-b-none", meta: "text-muted" },
  { panel: "bg-body lg:rounded-none", meta: "text-line-strong" },
  { panel: "bg-ink lg:rounded-t-none", meta: "text-disabled" },
];
const PAIN_COLS = "lg:grid-cols-[minmax(0,1.15fr)_44px_minmax(0,1fr)] lg:gap-x-6";

function PainRows() {
  return (
    <div className="flex flex-col">
      <div className={`grid pb-4 text-[13px] font-semibold max-lg:hidden ${PAIN_COLS}`}>
        <span className="pl-8 text-muted">지금은</span>
        <span />
        <span className="text-accent">{PRODUCT_NAME}에서는</span>
      </div>
      <ol className="grid gap-8 lg:auto-rows-fr lg:gap-0">
        {PAINS.map((p, i) => (
          <li key={p.title} className={`grid grid-cols-1 gap-3 lg:gap-y-0 ${PAIN_COLS}`}>
            <div className={`flex items-center rounded-3xl p-5 lg:p-8 ${PAIN_TONE[i].panel}`}>
              <div className="flex flex-col items-start gap-1.5">
                <span className={`mb-0.5 flex items-center gap-2 text-xs ${PAIN_TONE[i].meta}`}>
                  <span aria-hidden="true" className={`inline-flex size-6 items-center justify-center rounded-full text-[11px] font-semibold text-white ${p.who === "매니저" ? "bg-accent" : "bg-ink"}`}>
                    {p.who[0]}
                  </span>
                  {p.who}
                </span>
                {p.messages.map((m, j) => (
                  <p key={m} className={`rounded-[14px] bg-white px-[15px] py-[11px] text-[15px] leading-[1.55] text-ink ${j === 0 ? "rounded-tl-[3px]" : ""}`}>
                    {m}
                  </p>
                ))}
              </div>
            </div>
            <span aria-hidden="true" className="flex items-center justify-center">
              <span className="inline-flex size-11 items-center justify-center rounded-full bg-accent text-white">
                <svg width="20" height="20" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" className="max-lg:rotate-90">
                  <path d="M3 10h13" />
                  <path d="M11 5l5 5-5 5" />
                </svg>
              </span>
            </span>
            <div className="flex lg:py-2.5">
              <div className="flex flex-1 items-center gap-4 rounded-[20px] border border-line bg-white p-5 lg:px-7 lg:py-6">
                <span aria-hidden="true" className="inline-flex size-8 shrink-0 items-center justify-center rounded-full bg-accent-soft text-accent">
                  <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
                    <path d="M3 8.5l3 3 7-7" />
                  </svg>
                </span>
                <div className="flex flex-col gap-1.5">
                  <span className="text-xs font-semibold text-accent lg:hidden">{PRODUCT_NAME}에서는</span>
                  <h3 className="text-[19px] leading-[1.4] font-bold tracking-[-0.02em] text-ink">{p.title}</h3>
                  <p className={body}>{p.body}</p>
                </div>
              </div>
            </div>
          </li>
        ))}
      </ol>
    </div>
  );
}

// 03: 근무표가 나간 뒤에도 이어지는 일
const MORE_PAINS = [
  { title: "“왜 나만 주말이 많아요?”", body: "처음부터 공평하게 나눠 짜요. 직원별 근무 수, 주말 근무, 최근 4주 마감 횟수도 보여 드려서 숫자로 바로 답할 수 있어요." },
  { title: "확정 뒤에 생긴 병가", body: "바뀌는 칸은 최소로 줄이고, 바뀐 칸은 표시해 드려요. 이미 지난 날은 건드리지 않아요." },
  { title: "다음 근무표로 이어받기", body: "명단과 조건은 그대로 남아요. 지난 근무표의 마지막 며칠도 이어서 따져요. 일요일에 마감한 사람을 월요일 오픈에 넣지 않는 식이에요." },
];

// 미니 캘린더에 칠한 시간(칸 번호). 요일마다 [시작, 끝)
const PAINTED = [[0, 6], [3, 10], [0, 0], [2, 8], [4, 10], [0, 10], [0, 0]];

function CalendarFragment() {
  return (
    <div className={`${ui.card} grid grid-cols-7 gap-1`}>
      {["월", "화", "수", "목", "금", "토", "일"].map((w, i) => (
        <div key={w} className="flex flex-col gap-px">
          <span className="pb-1 text-center font-mono text-[11px] text-muted">{w}</span>
          {Array.from({ length: 10 }, (_, slot) => (
            <span key={slot} className={`h-3 ${slot >= PAINTED[i][0] && slot < PAINTED[i][1] ? "bg-accent" : "bg-soft"}`} />
          ))}
        </div>
      ))}
    </div>
  );
}

function BarFragment() {
  return (
    <div className="flex flex-col gap-2.5">
      <div className={ui.bar}>
        <Mark size={18} />
        <span className="min-w-0 flex-1 truncate text-[15px] text-ink">평일 오픈 2명, 주말은 3명</span>
        <span className={ui.primaryBar}>규칙 만들기</span>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <span className={ui.help}>예시</span>
        <span className={ui.chip}>12시부터 15시까지는 최소 3명</span>
        <span className={ui.chip}>마감 다음 날 오픈은 안 되게</span>
      </div>
    </div>
  );
}

function SummaryFragment() {
  const item = "flex flex-col gap-1 border-line px-5 py-3.5 max-lg:border-b max-lg:last:border-b-0 lg:border-r lg:last:border-r-0";
  const label = "text-xs font-medium text-muted";
  return (
    <div className="flex flex-col rounded-3xl border border-line bg-white lg:flex-row lg:items-stretch">
      <div className={item}>
        <span className={label}>결과</span>
        <span className="flex h-7 items-center">
          <span className={`${ui.badge} ${ui.badgeTone.applied}`}>반드시 규칙을 모두 지켰어요</span>
        </span>
      </div>
      <div className={item}>
        <span className={label}>희망 반영</span>
        <span className={`${ui.bigNumber} text-ink`}>9/9</span>
      </div>
      <div className={item}>
        <span className={label}>못 지킨 가능하면 규칙</span>
        <span className={`${ui.bigNumber} text-warn`}>0</span>
      </div>
    </div>
  );
}

const STEPS = [
  {
    title: "가능 시간 받기",
    body: "단체 대화방에 링크 하나만 올리세요. 직원이 자기 이름을 고르고 일할 수 있는 시간을 칠해요. 메신저를 보며 옮겨 적을 필요가 없어요.",
    fragment: <CalendarFragment />,
  },
  {
    title: "매장 조건 적기",
    body: "“평일 마감은 3명”, “마감 다음 날 오픈은 안 돼요”처럼 평소 말투로 적으세요. 적은 말이 조건 카드로 정리돼요.",
    fragment: <BarFragment />,
  },
  {
    title: "근무표 만들기",
    body: "버튼을 누르면 조건을 모두 지킨 근무표가 나와요. 안 되는 조건이 있으면 어디가 부딪히는지와 어떻게 바꾸면 되는지 알려 줘요.",
    fragment: <SummaryFragment />,
  },
  {
    title: "확정하고 운영하기",
    body: "확정하면 직원 입력이 마감돼요. 갑자기 병가가 나면 “최지훈 4~6일 병가”라고 적으세요. 다른 사람 근무는 최대한 그대로 두고 필요한 칸만 바꿔요.",
    fragment: <ChangeFragment />,
  },
];

export default function Home() {
  return (
    <div className="landing flex flex-1 flex-col">
      <header className="sticky top-0 z-40 border-b border-line bg-page">
        <div className={`${container} flex min-h-16 flex-wrap items-center justify-end gap-3 py-2`}>
          <nav aria-label="주요 메뉴" className="flex items-center gap-2 sm:gap-4">
            <a href="#how" className={`${ui.text} max-sm:hidden`}>사용 방법</a>
            <DemoVideoButton className={ui.text}>데모 영상</DemoVideoButton>
            <Link href="/app" className={ui.primary}>로그인</Link>
          </nav>
        </div>
      </header>

      <main>
        <section className="landing-hero">
          <div className={`${container} hero-heading`}>
            <h1>
              Scheduling <span className="text-accent">AI</span>
            </h1>
            <p className="mx-auto max-w-[640px] text-base leading-relaxed text-balance text-body">직원 가능 시간과 매장 규칙을 지키는 근무표를 한 번에 만들어요.</p>
            <div className="mt-5 flex flex-wrap justify-center gap-2.5">
              <Link href="/app" className={ui.primaryXl}>내 매장으로 시작하기</Link>
              <Link href="/demo" className={ui.secondaryXl}>로그인 없이 체험하기</Link>
            </div>
          </div>
          <div className={`${container} hero-stage`}>
            <HeroShowcase />
          </div>
        </section>

        <section id="problem" className={section}>
          <div className={`${container} flex flex-col gap-12`}>
            <SectionHead eyebrow="01 · 이런 적 있죠?" title="한 칸 고치면 다른 칸이 깨져요" wide>
              가능 시간은 메신저에, 규칙은 머릿속에, 근무표는 엑셀에 흩어져 있어서 다 지키는 표가 있는지도 알 수 없어요.
            </SectionHead>
            <PainRows />
          </div>
        </section>

        <section id="how" className={section}>
          <div className={`${container} flex flex-col gap-12`}>
            <SectionHead eyebrow="02 · 사용 방법" title="이번 주 근무표, 이 순서면 끝나요">
              한 번 적은 직원 명단과 매장 조건은 다음 근무표에도 그대로 써요.
            </SectionHead>
            <ol className="workflow-steps flex flex-col gap-6">
              {STEPS.map((s, i) => (
                <li key={s.title} className="rounded-3xl bg-soft p-5 lg:p-8 grid grid-cols-[56px_minmax(0,1fr)] items-start gap-x-4 gap-y-5 lg:grid-cols-[64px_minmax(0,5fr)_minmax(0,6fr)] lg:gap-x-8 lg:gap-y-0">
                  <span className="flex size-12 items-center justify-center rounded-full bg-ink font-mono text-lg font-semibold text-white">{i + 1}</span>
                  <div className="flex flex-col gap-2">
                    <h3 className="text-[20px] font-semibold text-ink">{s.title}</h3>
                    <p className={body}>{s.body}</p>
                  </div>
                  <div className="col-span-2 lg:col-span-1">{s.fragment}</div>
                </li>
              ))}
            </ol>
          </div>
        </section>

        <section id="after" className={section}>
          <div className={`${container} flex flex-col gap-12`}>
            <SectionHead eyebrow="03 · 그다음" title="근무표 짠 다음에 생기는 일까지">
              공지하고 끝이 아니에요. 운영하면서 생기는 일도 같이 챙겨요.
            </SectionHead>
            <div className="grid grid-cols-1 gap-6 lg:grid-cols-3 lg:gap-8">
              {MORE_PAINS.map((p) => (
                <div key={p.title} className="flex flex-col gap-2 border-l border-line-strong pl-5">
                  <h3 className="text-[15px] font-semibold text-ink">{p.title}</h3>
                  <p className={body}>{p.body}</p>
                </div>
              ))}
            </div>
          </div>
        </section>

        <section className="landing-cta mx-4 my-6 rounded-[32px] bg-ink py-16 lg:mx-auto lg:max-w-[1200px] lg:rounded-[40px] lg:py-28">
          <div className={`${container} flex flex-col gap-8 lg:flex-row lg:items-center lg:justify-between lg:gap-10`}>
            <div className="flex flex-col gap-3">
              <h2 className="text-[32px] leading-[1.15] font-bold tracking-[-0.04em] text-white lg:text-[40px]">
                이번 주 근무표,
                <br />지금 만들어 보세요
              </h2>
              <p className="text-base text-line">Google 로그인으로 시작해요. 체험은 로그인 없이 할 수 있어요.</p>
            </div>
            <div className="flex shrink-0 flex-wrap items-center gap-2">
              <Link
                href="/app"
                className="inline-flex h-[52px] items-center rounded-full border border-white bg-white px-[26px] text-[15px] font-semibold text-ink transition-colors duration-[120ms] hover:bg-accent-soft focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-white"
              >
                내 매장으로 시작하기
              </Link>
              <Link
                href="/demo"
                className="inline-flex h-[52px] items-center rounded-full border border-white px-[26px] text-[15px] font-semibold text-white transition-colors duration-[120ms] hover:bg-white/10 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-white"
              >
                로그인 없이 체험하기
              </Link>
            </div>
          </div>
        </section>
      </main>

      <LandingFooter />
    </div>
  );
}
