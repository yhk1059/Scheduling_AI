import Link from "next/link";
import { useId, useState, type ReactNode } from "react";

import { cellKey, chipSpan, datesWithCells, paintDrag, paintSpan, SLOT_COUNT, slotLabel, spanPainted, type Brush, type Paint } from "@/lib/availability";
import type { PeriodDay } from "@/lib/period";
import type { EmployeeAvailability, RosterShift } from "@/lib/supabase";

import { ui } from "./ui";

const WEEKDAYS = ["일", "월", "화", "수", "목", "금", "토"];
const SLOTS = Array.from({ length: SLOT_COUNT }, (_, index) => slotLabel(index));
/** 붓 고르기 [가능] [선호](ADR-028). PC와 휴대폰이 같이 쓴다. */
export function BrushPicker({ brush, onBrush, tall }: { brush: Brush; onBrush: (b: Brush) => void; tall?: boolean }) {
  const options: { value: Brush; label: string }[] = [
    { value: "available", label: "가능" },
    { value: "preferred", label: "선호" },
  ];
  return (
    <div role="radiogroup" aria-label="칠하기" className="inline-flex shrink-0 items-center gap-2">
      <span className="text-sm font-medium text-body">칠하기</span>
      <span className="inline-flex rounded-full border border-line-strong bg-white p-0.5">
        {options.map((o) => (
          <button
            key={o.value}
            type="button"
            role="radio"
            aria-checked={brush === o.value}
            onClick={() => onBrush(o.value)}
            className={`${tall ? "h-10" : "h-8"} rounded-full px-4 text-sm font-medium text-body aria-checked:bg-ink aria-checked:text-white`}
          >
            {o.label}
          </button>
        ))}
      </span>
    </div>
  );
}

const CHIP = "inline-flex h-11 items-center gap-2 rounded-full border border-line-strong bg-white px-3 text-sm font-medium transition-colors duration-[120ms] disabled:cursor-not-allowed";

export default function MobileCalendar({
  topLine,
  link,
  days,
  shifts,
  paint,
  onPaint,
  brush,
  onBrush,
  locked,
  status,
  onSubmit,
  onCopy,
  onBack,
}: {
  topLine: ReactNode;
  link: EmployeeAvailability;
  days: PeriodDay[];
  shifts: RosterShift[];
  paint: Paint;
  onPaint: (next: Paint) => void;
  brush: Brush;
  onBrush: (next: Brush) => void;
  locked: boolean;
  status: "idle" | "saving" | "saved" | "error";
  onSubmit: () => void;
  onCopy: (date: string) => void;
  onBack: () => void;
}) {
  const id = useId();
  const [selected, setSelected] = useState(0);
  const [start, setStart] = useState<number | null>(null);
  const day = days[selected];
  const { date } = day;
  const { cells, preferred } = paint;
  const paintedDates = datesWithCells(cells);
  const likedDates = datesWithCells(preferred);
  const editingDisabled = locked || status === "saving";
  const chips = [...shifts, { code: "", name: "종일", start: "06:00", end: "24:00" }];

  const selectDate = (index: number) => {
    setSelected(index);
    setStart(null);
  };

  const selectSlot = (slot: number) => {
    if (start === null) {
      setStart(slot);
      return;
    }
    onPaint(paintDrag(paint, brush, [date], start, slot));
    setStart(null);
  };

  return (
    <>
      <main className="mx-auto flex w-full flex-col gap-4 px-4 pt-3 pb-5">
        {topLine}
        <header className="flex min-w-0 items-center justify-between gap-2">
          <h1 className="min-w-0 truncate text-[18px] font-bold tracking-tight text-ink">
            {link.shop_name} · {link.employee_name}님
          </h1>
          <button type="button" className={`${ui.textSm} shrink-0`} onClick={onBack}>
            이름 다시 고르기
          </button>
        </header>

        <div role="tablist" aria-label="날짜" className="flex min-w-0 gap-2 overflow-x-auto p-1">
          {days.map((item, index) => (
            <button
              key={item.date}
              id={`${id}-date-${index}`}
              type="button"
              role="tab"
              aria-selected={index === selected}
              aria-controls={`${id}-day`}
              tabIndex={index === selected ? 0 : -1}
              onClick={() => selectDate(index)}
              onKeyDown={(event) => {
                const offsets = { ArrowLeft: -1, ArrowRight: 1 };
                let next: number;
                switch (event.key) {
                  case "ArrowLeft":
                  case "ArrowRight":
                    next = (index + offsets[event.key] + days.length) % days.length;
                    break;
                  case "Home":
                    next = 0;
                    break;
                  case "End":
                    next = days.length - 1;
                    break;
                  default:
                    return;
                }
                event.preventDefault();
                selectDate(next);
                document.getElementById(`${id}-date-${next}`)?.focus();
              }}
              className={`${CHIP} relative shrink-0 whitespace-nowrap aria-selected:border-ink aria-selected:bg-ink aria-selected:text-white ${
                item.weekday === 0 ? "text-error" : item.weekday === 6 ? "text-accent" : "text-body"
              }`}
            >
              {WEEKDAYS[item.weekday]} <span className="font-mono">{item.month}/{item.dom}</span>
              {paintedDates.has(item.date) && (
                <span
                  aria-hidden="true"
                  className={`absolute top-1.5 right-1.5 size-1.5 rounded-full ring-1 ring-white ${likedDates.has(item.date) ? "bg-ink" : "bg-accent"}`}
                />
              )}
            </button>
          ))}
        </div>

        <div id={`${id}-day`} role="tabpanel" aria-labelledby={`${id}-date-${selected}`} className="flex flex-col gap-4">
          {!locked && (
            <div className="flex flex-col gap-1">
              <BrushPicker brush={brush} onBrush={onBrush} tall />
              <p className="text-xs font-medium text-muted">선호는 일하고 싶은 시간이에요. 가능한 시간 중에서 골라 주세요</p>
            </div>
          )}
          <section className="flex flex-col gap-2">
            <h2 className={ui.cardTitle}>빠르게 칠하기</h2>
            <div className="flex flex-wrap gap-2">
              {chips.map(({ code, name, start: from, end: to }) => {
                const span = from && to ? chipSpan(from, to) : null;
                if (!span) return null;
                return (
                  <button
                    key={code}
                    type="button"
                    aria-label={code ? `${code} ${name} ${from}~${to}` : name}
                    aria-pressed={spanPainted(brush === "preferred" ? preferred : cells, date, span)}
                    disabled={editingDisabled}
                    className={`${CHIP} max-w-full text-ink aria-pressed:border-accent aria-pressed:bg-accent-soft`}
                    onClick={() => {
                      setStart(null);
                      onPaint(paintSpan(paint, brush, date, span));
                    }}
                  >
                    {code && <span className="shrink-0 rounded border border-line-strong px-1.5 font-mono text-xs">{code}</span>}
                    <span className="truncate">{name}</span>
                    {code && <span className="shrink-0 font-mono text-xs text-muted">{from}~{to}</span>}
                  </button>
                );
              })}
            </div>
          </section>

          <div>
            <div className="flex min-h-8 items-center justify-between gap-2 text-sm text-body">
              <p role="status">
                {!locked && (start === null
                  ? "가능한 시간의 시작 칸을 눌러 주세요"
                  : `끝 칸을 눌러 주세요 · 시작 ${SLOTS[start][0]}`)}
              </p>
              {!locked && start !== null && (
                <button type="button" className={`${ui.textSm} shrink-0`} onClick={() => setStart(null)}>
                  취소
                </button>
              )}
            </div>
            <div className="rounded-lg border border-line bg-white">
              {SLOTS.map(([from, to], slot) => {
                const painted = cells.has(cellKey(date, slot));
                const liked = preferred.has(cellKey(date, slot));
                return (
                  <button
                    key={slot}
                    type="button"
                    aria-pressed={painted}
                    aria-label={`${day.month}월 ${day.dom}일 ${from}~${to}${liked ? " · 선호" : ""}`}
                    disabled={editingDisabled}
                    onClick={() => selectSlot(slot)}
                    className={`flex min-h-10 w-full scroll-mb-28 items-center px-3 text-left font-mono text-sm first:rounded-t-lg last:rounded-b-lg focus-visible:-outline-offset-2 ${
                      slot % 2 === 0 ? "border-t border-line first:border-t-0" : "border-t border-soft"
                    } ${liked ? "bg-ink text-white" : painted ? "bg-accent text-white" : "text-body"} ${
                      !locked && start === slot ? "shadow-[inset_0_0_0_2px_var(--color-accent),inset_0_0_0_4px_white]" : ""
                    }`}
                  >
                    {from}
                  </button>
                );
              })}
            </div>
          </div>

          {!locked && (
            <div className="flex flex-col items-start gap-2">
              {paintedDates.has(date) && (
                <button
                  type="button"
                  className={`${ui.secondary} scroll-mb-28`}
                  disabled={editingDisabled}
                  onClick={() => {
                    setStart(null);
                    onCopy(date);
                  }}
                >
                  이 날을 모든 날에 복사
                </button>
              )}
              <div className="text-xs font-medium text-muted">
                <p>제출한 뒤에도 이 링크로 다시 고칠 수 있어요.</p>
                <p>근무표가 확정되면 잠겨요.</p>
              </div>
            </div>
          )}
        </div>

        <Link href="/privacy" className={`${ui.text} self-start`}>개인정보처리방침</Link>
      </main>

      <footer className="sticky bottom-0 z-10 border-t border-line bg-white">
        {!locked && status === "saved" && (
          <p role="status" className="px-4 pt-2 text-sm text-ok">제출했어요. 이 링크로 다시 고칠 수 있어요</p>
        )}
        {!locked && status === "error" && (
          <p role="alert" className={`${ui.error} px-4 pt-2`}>제출하지 못했어요. 네트워크를 확인하고 다시 눌러 주세요</p>
        )}
        <div className="flex h-16 items-center justify-between gap-3 px-4">
          {locked ? (
            <p role="status" className="text-sm text-body">그사이 근무표가 확정됐어요. 이름 고르기로 돌아가면 근무표를 볼 수 있어요</p>
          ) : (
            <>
              <p className="text-sm text-body">
                <span className="font-mono">{paintedDates.size}</span>일 · <span className="font-mono">{cells.size / 2}</span>시간
              </p>
              <button
                type="button"
                className={ui.primaryLg}
                disabled={status === "saving"}
                onClick={() => {
                  setStart(null);
                  onSubmit();
                }}
              >
                {status === "saving" ? "저장 중…" : "제출"}
              </button>
            </>
          )}
        </div>
      </footer>
    </>
  );
}
