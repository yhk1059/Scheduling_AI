"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";

import { cellKey, cellsFromSlots, copyPaintDay, paintDrag, SLOT_COUNT, slotLabel, slotsFromCells, type Brush, type Paint } from "@/lib/availability";
import { formatRange, periodDays, type PeriodDay } from "@/lib/period";
import { getAvailability, getAvailabilityRoster, submitAvailability, type AvailabilityRoster, type EmployeeAvailability, type RosterShift } from "@/lib/supabase";

import { ui } from "./ui";
import EmployeeSchedule from "./EmployeeSchedule";
import MobileCalendar, { BrushPicker } from "./MobileCalendar";
import Wordmark from "./Wordmark";

const WEEKDAYS = ["일", "월", "화", "수", "목", "금", "토"];
const DAYS_PER_PAGE = 7;
const SLOTS = Array.from({ length: SLOT_COUNT }, (_, i) => i);
export const PAGE = "mx-auto flex w-full max-w-[1360px] px-4 min-[768px]:px-10";
const HEAD_HEIGHT = 44;
/** 머리 행 + 칸 16px × 36 + 테두리. 화면이 이보다 낮으면 칸이 14px까지 줄어든다. */
const CALENDAR_MAX_HEIGHT = HEAD_HEIGHT + 16 * SLOT_COUNT + 2;

type Load = { kind: "loading" } | { kind: "error" } | { kind: "not_found" } | { kind: "ok"; link: EmployeeAvailability };
type RosterLoad = { kind: "loading" } | { kind: "error" } | { kind: "not_found" } | { kind: "ok"; roster: AvailabilityRoster };
/** 고른 이름: 확정 전에는 그 직원 토큰으로 가능 시간 입력, 확정 뒤에는 이름으로 근무표 보기. */
type Picked = { kind: "availability"; token: string } | { kind: "schedule"; name: string };

/** 직원 가능 시간 입력(/a/{공용 토큰}). 이름을 고른 뒤 캘린더로 간다. 확정된 근무표면 이름을 고른 뒤 근무표를 본다. 로그인을 요구하지 않고 store를 쓰지 않는다. */
export default function AvailabilityForm({ token }: { token: string }) {
  const [load, setLoad] = useState<RosterLoad>({ kind: "loading" });
  const [attempt, setAttempt] = useState(0);
  const [picked, setPicked] = useState<Picked | null>(null);

  useEffect(() => {
    let live = true;
    getAvailabilityRoster(token)
      .then((roster) => {
        if (live) setLoad(roster ? { kind: "ok", roster } : { kind: "not_found" });
      })
      .catch(() => {
        if (live) setLoad({ kind: "error" });
      });
    return () => {
      live = false;
    };
  }, [token, attempt]);

  const retry = () => setAttempt((n) => n + 1);
  const back = () => {
    setPicked(null);
    retry();
  };
  if (picked?.kind === "schedule") return <EmployeeSchedule key={picked.name} token={token} name={picked.name} onBack={back} />;
  if (picked)
    return <EmployeeForm key={picked.token} token={picked.token} shifts={load.kind === "ok" ? load.roster.shifts : []} onBack={back} />;
  if (load.kind === "ok")
    return (
      <NamePicker
        roster={load.roster}
        onPick={(e) => setPicked(load.roster.locked ? { kind: "schedule", name: e.employee_name } : { kind: "availability", token: e.link_token })}
      />
    );
  return <LoadMessage kind={load.kind} onRetry={retry} />;
}

/** 맨 위 줄: 작은 워드마크 + 화면 이름. 탭 제목도 같은 이름으로 맞춘다(라우트 하나가 가능 시간 입력과 근무표 두 상태를 가진다). */
export function TopLine({ label = "가능 시간 입력" }: { label?: string }) {
  useEffect(() => {
    document.title = `${label} · Scheduling AI`;
  }, [label]);
  return (
    <div className="flex h-5 items-center gap-1.5">
      <Wordmark size="small" />
      <span className="text-[13px] text-muted">· {label}</span>
    </div>
  );
}

export function LoadMessage({ kind, onRetry, label }: { kind: "loading" | "error" | "not_found"; onRetry: () => void; label?: string }) {
  return (
    <main className={`${PAGE} flex-col gap-4 py-6`}>
      <TopLine label={label} />
      {kind === "loading" && (
        <p role="status" className="text-sm text-body">
          불러오는 중…
        </p>
      )}
      {kind === "not_found" && <h1 className={ui.pageTitle}>링크를 확인해 주세요</h1>}
      {kind === "error" && (
        <div role="alert" className={ui.banner}>
          불러오지 못했어요. 네트워크를 확인하고 다시 시도해 주세요
          <button type="button" onClick={onRetry} className={ui.textSm}>
            다시 시도
          </button>
        </div>
      )}
    </main>
  );
}

type RosterEmployee = AvailabilityRoster["employees"][number];

/** 이름 고르기. 이미 제출한 이름은 다른 사람 입력을 덮어쓰지 않게 한 번 더 묻는다. 확정 뒤에는 묻지 않고 근무표로 간다. */
function NamePicker({ roster, onPick }: { roster: AvailabilityRoster; onPick: (employee: RosterEmployee) => void }) {
  const [confirming, setConfirming] = useState<RosterEmployee | null>(null);
  const range = { start_date: roster.period_start, length: roster.period_length };

  return (
    <main className={`${PAGE} flex-col gap-5 py-6`}>
      <TopLine label={roster.locked ? "근무표" : undefined} />
      <header className="flex flex-col gap-1">
        <h1 className={ui.pageTitle}>
          {roster.shop_name} · {roster.locked ? "근무표" : "가능 시간 입력"}
        </h1>
        <span className="font-mono text-sm text-muted">{formatRange(range)}</span>
      </header>
      {roster.locked && (
        <p role="status" className="text-sm text-body">
          확정된 근무표예요. 내 이름을 고르면 근무표를 볼 수 있어요
        </p>
      )}
      <section className="flex flex-col gap-3">
        <h2 className={ui.sectionTitle}>내 이름을 골라 주세요</h2>
        <div className="flex flex-wrap gap-2.5">
          {roster.employees.map((e) => (
            <button
              key={e.link_token}
              type="button"
              onClick={() => (e.submitted && !roster.locked ? setConfirming(e) : onPick(e))}
              className="inline-flex h-11 items-center gap-2 rounded-full border border-line-strong bg-white px-[18px] text-[15px] font-medium text-ink transition-colors duration-[120ms] hover:bg-soft active:bg-pressed focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
            >
              {e.employee_name}{" "}
              {e.submitted && !roster.locked && <span className={`${ui.badge} ${ui.badgeTone.confirmed}`}>제출함</span>}
            </button>
          ))}
        </div>
        {confirming && (
          <div role="alert" className={ui.banner}>
            <span className="min-w-0 flex-1">{confirming.employee_name}님은 이미 제출했어요. 본인이 맞으면 이어서 고칠 수 있어요</span>
            <button type="button" onClick={() => onPick(confirming)} className={`${ui.textSm} shrink-0 whitespace-nowrap`}>
              이어서 고치기
            </button>
            <button type="button" onClick={() => setConfirming(null)} className={`${ui.textSm} shrink-0 whitespace-nowrap`}>
              취소
            </button>
          </div>
        )}
      </section>
      <Link href="/privacy" className={`${ui.text} self-start`}>
        개인정보처리방침
      </Link>
    </main>
  );
}

/** 고른 직원의 칸을 읽어 캘린더를 보여 준다. */
function EmployeeForm({ token, shifts, onBack }: { token: string; shifts: RosterShift[]; onBack: () => void }) {
  const [load, setLoad] = useState<Load>({ kind: "loading" });
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let live = true;
    getAvailability(token)
      .then((link) => {
        if (live) setLoad(link ? { kind: "ok", link } : { kind: "not_found" });
      })
      .catch(() => {
        if (live) setLoad({ kind: "error" });
      });
    return () => {
      live = false;
    };
  }, [token, attempt]);

  if (load.kind === "ok") return <Calendar token={token} link={load.link} shifts={shifts} onGone={() => setLoad({ kind: "not_found" })} onBack={onBack} />;
  return <LoadMessage kind={load.kind} onRetry={() => setAttempt((n) => n + 1)} />;
}

function useDesktopCalendar() {
  const [desktop, setDesktop] = useState(true);

  useEffect(() => {
    const query = window.matchMedia("(min-width: 768px)");
    const update = () => setDesktop(query.matches);
    query.addEventListener("change", update);
    const frame = window.requestAnimationFrame(update);
    return () => {
      query.removeEventListener("change", update);
      window.cancelAnimationFrame(frame);
    };
  }, []);

  return desktop;
}

function Calendar({
  token,
  link,
  shifts,
  onGone,
  onBack,
}: {
  token: string;
  link: EmployeeAvailability;
  shifts: RosterShift[];
  onGone: () => void;
  onBack: () => void;
}) {
  const desktop = useDesktopCalendar();
  const range = { start_date: link.period_start, length: link.period_length };
  const days = periodDays(range);
  const pages = Math.ceil(days.length / DAYS_PER_PAGE);
  const [page, setPage] = useState(0);
  const shown = days.slice(page * DAYS_PER_PAGE, (page + 1) * DAYS_PER_PAGE);

  const [paint, setPaint] = useState<Paint>(() => ({ cells: cellsFromSlots(link.slots), preferred: cellsFromSlots(link.preferred ?? {}) }));
  const { cells, preferred } = paint;
  const [brush, setBrush] = useState<Brush>("available");
  const [locked, setLocked] = useState(link.locked);
  const [status, setStatus] = useState<"idle" | "saving" | "saved" | "error">("idle");
  const updatePaint = (next: Paint) => {
    setPaint(next);
    setStatus("idle");
  };
  // 드래그 중: 시작할 때의 칸과 붓, 시작 칸. 지나간 범위(시작 열~지금 열 × 시작 칸~지금 칸)는 언제나 base에서 다시 계산한다
  const drag = useRef<{ base: Paint; brush: Brush; startDate: string; start: number } | null>(null);
  const [dragSpan, setDragSpan] = useState<{ fromCol: number; toCol: number; start: number; end: number } | null>(null);

  const goPage = (next: number) => {
    // 주를 넘기면 드래그를 버린다(시작 열이 화면에서 사라진다)
    drag.current = null;
    setDragSpan(null);
    setPage(next);
  };

  useEffect(() => {
    const end = () => {
      drag.current = null;
      setDragSpan(null);
    };
    window.addEventListener("mouseup", end);
    return () => window.removeEventListener("mouseup", end);
  }, []);

  const startDrag = (col: number, slot: number) => {
    const date = shown[col].date;
    drag.current = { base: paint, brush, startDate: date, start: slot };
    setDragSpan({ fromCol: col, toCol: col, start: slot, end: slot });
    updatePaint(paintDrag(paint, brush, [date], slot, slot));
  };
  const moveDrag = (col: number, slot: number) => {
    const d = drag.current;
    if (!d) return;
    const from = shown.findIndex((day) => day.date === d.startDate);
    if (from < 0) return;
    // 시작 열을 맨 앞에 둔다: paintDrag는 dates[0]의 시작 칸으로 칠할지 되돌릴지 정한다
    const dates = [d.startDate, ...shown.slice(Math.min(from, col), Math.max(from, col) + 1).map((day) => day.date).filter((date) => date !== d.startDate)];
    setDragSpan({ fromCol: from, toCol: col, start: d.start, end: slot });
    setPaint(paintDrag(d.base, d.brush, dates, d.start, slot));
  };
  const copyToAll = (date: string) => {
    updatePaint(copyPaintDay(paint, date, days.map((d) => d.date)));
  };
  const toggle = (date: string, slot: number) => {
    updatePaint(paintDrag(paint, brush, [date], slot, slot));
  };

  const submit = async () => {
    setStatus("saving");
    try {
      const res = await submitAvailability(token, slotsFromCells(cells), slotsFromCells(preferred));
      if (res === "not_found") return onGone();
      if (res === "locked") {
        setLocked(true);
        setStatus("idle");
      } else {
        setStatus("saved");
      }
    } catch {
      setStatus("error");
    }
  };

  if (!desktop) {
    return (
      <MobileCalendar
        topLine={<TopLine />}
        link={link}
        days={days}
        shifts={shifts}
        paint={paint}
        onPaint={updatePaint}
        brush={brush}
        onBrush={setBrush}
        locked={locked}
        status={status}
        onSubmit={() => void submit()}
        onCopy={copyToAll}
        onBack={onBack}
      />
    );
  }

  const paintedDays = new Set([...cells].map((key) => key.split("@")[0])).size;

  return (
    <div className="flex h-screen min-h-[720px] flex-col">
      <main className={`${PAGE} min-h-0 flex-1 flex-col pt-2 pb-1.5`}>
        <TopLine />
        <header className="mb-2 flex items-center gap-2">
          <h1 className={`${ui.sectionTitle} mr-auto truncate`}>
            {link.shop_name} · {link.employee_name}님
          </h1>
          {pages > 1 && (
            <>
              <button type="button" disabled={page === 0} onClick={() => goPage(page - 1)} className={`${ui.textSm} disabled:text-disabled`}>
                이전 주
              </button>
              <span className="font-mono text-xs text-muted">
                {page + 1}/{pages}
              </span>
              <button type="button" disabled={page === pages - 1} onClick={() => goPage(page + 1)} className={`${ui.textSm} disabled:text-disabled`}>
                다음 주
              </button>
            </>
          )}
          <button type="button" onClick={onBack} className={`${ui.textSm} shrink-0`}>
            이름 다시 고르기
          </button>
        </header>

        {!locked && (
          <div className="mb-2 flex items-center gap-3">
            <BrushPicker brush={brush} onBrush={setBrush} />
            <p className="text-xs font-medium text-muted">선호는 일하고 싶은 시간이에요. 가능한 시간 중에서 골라 주세요</p>
            <Legend />
          </div>
        )}
        <div className="grid min-h-0 flex-1 grid-cols-[minmax(0,1fr)_260px] grid-rows-[minmax(0,1fr)] gap-5">
          <div
            className="grid select-none self-start overflow-hidden rounded-lg border border-line bg-white"
            style={{
              height: `min(100%, ${CALENDAR_MAX_HEIGHT}px)`,
              gridTemplateColumns: `56px repeat(${shown.length}, minmax(0, 1fr))`,
              gridTemplateRows: `${HEAD_HEIGHT}px repeat(${SLOT_COUNT}, minmax(14px, 1fr))`,
            }}
          >
            <span />
            {shown.map((d) => (
              <DayHeader key={d.date} day={d} />
            ))}
            {SLOTS.filter((slot) => slot % 2 === 0).map((slot) => (
              <span
                key={slot}
                className="border-t border-t-line pt-0.5 pr-2 text-right font-mono text-[11px] leading-none text-muted"
                style={{ gridColumn: 1, gridRow: `${slot + 2} / span 2` }}
              >
                {slotLabel(slot)[0]}
              </span>
            ))}
            {shown.map((d, col) =>
              SLOTS.map((slot) => {
                const [from, to] = slotLabel(slot);
                const on = cells.has(cellKey(d.date, slot));
                const liked = preferred.has(cellKey(d.date, slot));
                return (
                  <button
                    key={slot}
                    type="button"
                    aria-pressed={on}
                    aria-disabled={locked || undefined}
                    aria-label={`${d.month}월 ${d.dom}일 ${from}~${to}${liked ? " · 선호" : ""}`}
                    style={{ gridColumn: col + 2, gridRow: slot + 2 }}
                    onMouseDown={(e) => {
                      if (locked || e.button !== 0) return;
                      e.preventDefault();
                      startDrag(col, slot);
                    }}
                    onMouseEnter={() => {
                      if (!locked) moveDrag(col, slot);
                    }}
                    onClick={(e) => {
                      // 마우스는 mousedown에서 처리했다. detail 0은 키보드(Space·Enter)다
                      if (!locked && e.detail === 0) toggle(d.date, slot);
                    }}
                    className={`min-h-0 border-l border-line focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent ${
                      slot % 2 === 0 ? "border-t border-t-line" : "border-t border-t-soft"
                    } ${liked ? "bg-ink" : on ? "bg-accent" : isWeekend(d) ? "bg-soft" : "bg-white"} ${locked ? "cursor-not-allowed" : "cursor-pointer"}`}
                  />
                );
              }),
            )}
            {dragSpan && (
              <span
                aria-hidden="true"
                className={`pointer-events-none z-10 ${ui.shadow}`}
                style={{
                  gridColumn: `${Math.min(dragSpan.fromCol, dragSpan.toCol) + 2} / ${Math.max(dragSpan.fromCol, dragSpan.toCol) + 3}`,
                  gridRow: `${Math.min(dragSpan.start, dragSpan.end) + 2} / ${Math.max(dragSpan.start, dragSpan.end) + 3}`,
                }}
              />
            )}
          </div>

          <aside className="flex min-h-0 flex-col gap-3 overflow-y-auto">
            <PaintedSummary days={shown} cells={cells} preferred={preferred} onCopy={locked ? undefined : copyToAll} />
            {shifts.length > 0 && <ShiftsCard shifts={shifts} />}
            {!locked && (
              <div className="flex flex-col gap-1 px-1 text-xs font-medium text-muted">
                <p>여러 날을 가로질러 드래그하면 한 번에 칠해져요</p>
                <p>제출한 뒤에도 이 링크로 다시 고칠 수 있어요.</p>
                <p>근무표가 확정되면 잠겨요.</p>
              </div>
            )}
          </aside>
        </div>
      </main>

      <footer className="sticky bottom-0 h-[72px] shrink-0 border-t border-line bg-white">
        <div className="mx-auto flex h-full w-full max-w-[1360px] items-center justify-end gap-3 px-10">
          <Link href="/privacy" className={`${ui.text} mr-auto`}>
            개인정보처리방침
          </Link>
          {locked ? (
            // [이름 다시 고르기]는 머리 줄에 이미 있다
            <p role="status" className="text-sm text-body">
              그사이 근무표가 확정됐어요. 이름 고르기로 돌아가면 근무표를 볼 수 있어요
            </p>
          ) : (
            <>
              {status === "saved" && (
                <p role="status" className="text-sm text-ok">
                  제출했어요. 이 링크로 다시 고칠 수 있어요
                </p>
              )}
              {status === "error" && (
                <p role="alert" className={ui.error}>
                  제출하지 못했어요. 네트워크를 확인하고 다시 눌러 주세요
                </p>
              )}
              <p className="text-sm text-body">
                <span className="font-mono">{paintedDays}</span>일 · <span className="font-mono">{cells.size / 2}</span>시간 칠했어요
              </p>
              <button type="button" onClick={() => void submit()} disabled={status === "saving"} className={ui.primaryXl}>
                {status === "saving" ? "저장 중…" : "제출"}
              </button>
            </>
          )}
        </div>
      </footer>
    </div>
  );
}

/** 지금 보이는 주에 칠한 시간. 이어진 칸은 구간 하나로 보여 준다. onCopy가 있으면(잠기지 않음) 구간이 있는 날마다 [모든 날에 복사]를 둔다. */
function PaintedSummary({
  days,
  cells,
  preferred,
  onCopy,
}: {
  days: PeriodDay[];
  cells: Set<string>;
  preferred: Set<string>;
  onCopy?: (date: string) => void;
}) {
  const slots = slotsFromCells(cells);
  const liked = slotsFromCells(preferred);
  const hours = days.reduce((sum, d) => sum + (slots[d.date] ?? []).reduce((n, [from, to]) => n + hoursBetween(from, to), 0), 0);
  return (
    <section className={`${ui.card} flex flex-col gap-2`}>
      <h2 className={ui.cardTitle}>이번 주 칠한 시간</h2>
      <ul className="flex flex-col gap-1 text-[13px] text-body">
        {days.map((d) => {
          const ranges = slots[d.date];
          return (
            <li key={d.date} className="flex flex-wrap items-center gap-x-1.5 gap-y-0.5">
              <span className="shrink-0">
                {WEEKDAYS[d.weekday]}{" "}
                <span className="font-mono">
                  {d.month}/{d.dom}
                </span>{" "}
                ·
              </span>
              {ranges ? (
                <span className="min-w-0 font-mono">{ranges.map(([from, to]) => `${from}~${to}`).join(", ")}</span>
              ) : (
                <span className="text-muted">없음</span>
              )}
              {ranges && onCopy && (
                <button
                  type="button"
                  onClick={() => onCopy(d.date)}
                  aria-label={`${d.month}월 ${d.dom}일 칠한 시간을 모든 날에 복사`}
                  className={`${ui.textSm} ml-auto shrink-0 whitespace-nowrap`}
                >
                  모든 날에 복사
                </button>
              )}
              {liked[d.date] && (
                <span className="basis-full pl-1 text-xs text-muted">
                  <span className="rounded bg-ink px-1 text-white">선호</span>{" "}
                  <span className="font-mono">{liked[d.date].map(([from, to]) => `${from}~${to}`).join(", ")}</span>
                </span>
              )}
            </li>
          );
        })}
      </ul>
      <p className="border-t border-soft pt-2 text-[13px] font-medium text-ink">
        합계 <span className="font-mono">{hours}</span>시간
      </p>
    </section>
  );
}

/** 칸 색 범례: 가능(강조색), 선호(먹색). ADR-028 */
function Legend() {
  return (
    <p className="ml-auto flex shrink-0 items-center gap-3 text-xs text-body">
      <span className="flex items-center gap-1">
        <span aria-hidden="true" className="size-3 rounded-sm bg-accent" />
        가능
      </span>
      <span className="flex items-center gap-1">
        <span aria-hidden="true" className="size-3 rounded-sm bg-ink" />
        선호
      </span>
    </p>
  );
}

/** 매장 근무조(UI_GUIDE 직원 가능 시간 입력): 코드·이름·시각. 어느 근무에 들어가려면 그 시간을 다 칠해야 한다는 안내. */
function ShiftsCard({ shifts }: { shifts: RosterShift[] }) {
  return (
    <section className={`${ui.card} flex flex-col gap-2`}>
      <h2 className={ui.cardTitle}>매장 근무조</h2>
      <ul className="flex flex-col gap-1 text-[13px] text-body">
        {shifts.map((s) => (
          <li key={s.code} className="flex items-center gap-2">
            <span className="inline-flex size-6 shrink-0 items-center justify-center rounded border border-line-strong bg-white font-mono text-xs font-semibold text-ink">
              {s.code}
            </span>
            <span className="min-w-0 truncate">{s.name}</span>
            {s.start && s.end && (
              <span className="ml-auto shrink-0 font-mono text-muted">
                {s.start}~{s.end}
              </span>
            )}
          </li>
        ))}
      </ul>
      <p className="border-t border-soft pt-2 text-xs text-muted">근무조 시간을 다 덮어야 그 근무에 들어갈 수 있어요.</p>
    </section>
  );
}

function hoursBetween(from: string, to: string): number {
  const minutes = (time: string) => {
    const [h, m] = time.split(":").map(Number);
    return h * 60 + m;
  };
  return (minutes(to) - minutes(from)) / 60;
}

function isWeekend(day: PeriodDay): boolean {
  return day.weekday === 0 || day.weekday === 6;
}

function DayHeader({ day }: { day: PeriodDay }) {
  const color = day.weekday === 0 ? "text-error" : day.weekday === 6 ? "text-accent" : "text-body";
  return (
    <span className={`flex items-center justify-center gap-1 border-l border-line text-xs font-medium ${isWeekend(day) ? "bg-soft" : ""} ${color}`}>
      {WEEKDAYS[day.weekday]}{" "}
      <span className="font-mono">
        {day.month}/{day.dom}
      </span>
    </span>
  );
}
