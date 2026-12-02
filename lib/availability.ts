// 가능 시간 → 근무조 판정 → 반드시 규칙. 순수 함수. LLM을 거치지 않는다(ADR-020).
import { dateOfDay, dayOfDate, type PeriodRange } from "./period";
import { normalizeRule, OFF_CODE, shiftTimesError, stableJson } from "./rules";
import type { Conflict, Rule, ShiftDef, ShopConfig } from "./types.gen";

/** 시각 구간 ["09:00", "15:00"]. 시각은 "HH:MM"이라 문자열로 비교한다(lib/rules.ts shiftTimesError와 같다). */
export type TimeRange = [string, string];
/** 날짜("2026-11-02") → 그날 가능한 구간들 */
export type AvailabilitySlots = Record<string, TimeRange[]>;
/** backend/domain/constants.py AVAILABILITY_RULE_PREFIX */
export const AVAILABILITY_RULE_PREFIX = "avail-";

/** backend/domain/constants.py PREFERENCE_RULE_PREFIX (ADR-028) */
export const PREFERENCE_RULE_PREFIX = "pref-";

/** 직원 선호 시간 규칙인지. 요청에 담을 때만 만들고 매장 조건에 저장하지 않는다. */
export function isPreferenceRule(id: string): boolean {
  return id.startsWith(PREFERENCE_RULE_PREFIX);
}

/** 가능 시간 규칙인지. 끄거나 완화할 수 없다. */
export function isAvailabilityRule(id: string): boolean {
  return id.startsWith(AVAILABILITY_RULE_PREFIX);
}

/** 근무표 없음의 원인이 미제출인지: 활성 직원 중 제출한 사람이 없거나, 충돌에 걸린 가능 시간 규칙의 직원이 모두 미제출이면 true. */
export function unsubmittedCause(conflictIds: string[], submittedIds: string[], activeIds: string[]): boolean {
  if (activeIds.length === 0) return false;
  const submitted = new Set(submittedIds);
  if (!activeIds.some((id) => submitted.has(id))) return true;
  // avail-{직원 id}-{코드}: 마지막 - 뒤가 코드
  const blocked = conflictIds
    .filter(isAvailabilityRule)
    .map((id) => id.slice(AVAILABILITY_RULE_PREFIX.length, id.lastIndexOf("-")));
  return blocked.length > 0 && blocked.every((id) => !submitted.has(id));
}

/** 충돌 목록의 가능 시간은 근무 코드마다 규칙이 달라도 직원마다 한 줄로 묶는다. */
export function mergeAvailabilityConflicts(conflicts: Conflict[]): Conflict[] {
  const seen = new Set<string>();
  return conflicts.filter((c) => {
    if (!isAvailabilityRule(c.constraint_id)) return true;
    if (seen.has(c.source_text)) return false;
    seen.add(c.source_text);
    return true;
  });
}

/** 직원 화면 캘린더의 하루: 06:00~24:00, 30분 칸. */
export const SLOT_COUNT = 36;
const FIRST_SLOT_MINUTES = 6 * 60;

function clock(minutes: number): string {
  return `${String(Math.floor(minutes / 60)).padStart(2, "0")}:${String(minutes % 60).padStart(2, "0")}`;
}

/** 칸 번호(0~35)의 시작·끝 시각. */
export function slotLabel(slot: number): TimeRange {
  const start = FIRST_SLOT_MINUTES + slot * 30;
  return [clock(start), clock(start + 30)];
}

function slotOf(time: string): number {
  const [h, m] = time.split(":").map(Number);
  return (h * 60 + m - FIRST_SLOT_MINUTES) / 30;
}

/** 칠한 칸 집합의 키. */
export function cellKey(date: string, slot: number): string {
  return `${date}@${slot}`;
}

/** 근무조 칩이 칠할 칸 범위. 시작 칸과 끝 칸을 모두 포함한다. */
export type SlotSpan = [number, number];

/** 캘린더로 덮을 수 있는 시각 구간을 양 끝을 포함하는 칸 범위로 바꾼다. */
export function chipSpan(start: string, end: string): SlotSpan | null {
  if (shiftTimesError(start, end)) return null;
  const first = slotOf(start);
  if (first < 0) return null;
  return [first, slotOf(end) - 1];
}

/** 그날의 범위 안에 있는 칸이 모두 칠해졌는지 확인한다. */
export function spanPainted(cells: Set<string>, date: string, [first, last]: SlotSpan): boolean {
  for (let slot = first; slot <= last; slot++) {
    if (!cells.has(cellKey(date, slot))) return false;
  }
  return true;
}

/** 범위가 모두 칠해졌으면 지우고, 그렇지 않으면 채운 새 집합을 돌려준다. */
export function toggleSpan(cells: Set<string>, date: string, span: SlotSpan): Set<string> {
  const erase = spanPainted(cells, date, span);
  const next = new Set(cells);
  const [first, last] = span;
  for (let slot = first; slot <= last; slot++) {
    if (erase) next.delete(cellKey(date, slot));
    else next.add(cellKey(date, slot));
  }
  return next;
}

/** 칠한 칸이 하나라도 있는 날짜를 모은다. */
export function datesWithCells(cells: Set<string>): Set<string> {
  const dates = new Set<string>();
  for (const key of cells) dates.add(key.split("@")[0]);
  return dates;
}

/** slots(제출 형식) → 칠한 칸 집합. */
export function cellsFromSlots(slots: AvailabilitySlots): Set<string> {
  const cells = new Set<string>();
  for (const [date, ranges] of Object.entries(slots)) {
    for (const [from, to] of ranges) {
      for (let slot = slotOf(from); slot < slotOf(to); slot++) cells.add(cellKey(date, slot));
    }
  }
  return cells;
}

/** 칠한 칸 집합 → slots(제출 형식). 이어진 칸은 구간 하나로 합치고, 칸이 없는 날은 넣지 않는다. */
export function slotsFromCells(cells: Set<string>): AvailabilitySlots {
  const byDate = new Map<string, number[]>();
  for (const key of cells) {
    const [date, slot] = key.split("@");
    byDate.set(date, [...(byDate.get(date) ?? []), Number(slot)]);
  }
  const slots: AvailabilitySlots = {};
  for (const date of [...byDate.keys()].sort()) {
    const ranges: TimeRange[] = [];
    for (const slot of byDate.get(date)!.sort((a, b) => a - b)) {
      const [from, to] = slotLabel(slot);
      const last = ranges.at(-1);
      if (last?.[1] === from) last[1] = to;
      else ranges.push([from, to]);
    }
    slots[date] = ranges;
  }
  return slots;
}

/**
 * 드래그 한 번의 결과. 시작 칸(dates[0], start)이 비어 있으면 dates × [start..end] 직사각형을 칠하고, 칠해져 있으면 지운다.
 * dates는 시작 열부터 지금 열까지의 날짜(화면에 보이는 순서, 시작 열이 뒤에 있으면 뒤집힌 순서라도 된다). base는 드래그를 시작할 때의 칸이다.
 */
export function applyDrag(base: Set<string>, dates: string[], start: number, end: number): Set<string> {
  const erase = base.has(cellKey(dates[0], start));
  const next = new Set(base);
  for (const date of dates) {
    for (let slot = Math.min(start, end); slot <= Math.max(start, end); slot++) {
      if (erase) next.delete(cellKey(date, slot));
      else next.add(cellKey(date, slot));
    }
  }
  return next;
}

/** from 날의 칠한 구간을 to 날들에 더한다(합집합. to의 기존 칸은 남긴다). from이 비어 있으면 그대로. from이 to에 있어도 된다. */
export function copyDay(cells: Set<string>, from: string, to: string[]): Set<string> {
  const next = new Set(cells);
  for (let slot = 0; slot < SLOT_COUNT; slot++) {
    if (!cells.has(cellKey(from, slot))) continue;
    for (const date of to) next.add(cellKey(date, slot));
  }
  return next;
}

/** from 기간의 날짜 키를 to 기간의 같은 인덱스 날짜로 옮긴다. from 밖의 키는 버린다. */
export function moveSlots(slots: AvailabilitySlots, from: PeriodRange, to: PeriodRange): AvailabilitySlots {
  return Object.fromEntries(
    Object.entries(slots).flatMap(([date, ranges]) => {
      const day = dayOfDate(from, date);
      return day === null ? [] : [[dateOfDay(to, day), ranges]];
    }),
  );
}

/** 링크 행들 → 직원 id별 가능 시간. 아직 비어 있는 행은 뺀다. */
export function availabilityFromLinks(rows: { employee_id: string; slots: AvailabilitySlots }[]): Record<string, AvailabilitySlots> {
  return Object.fromEntries(rows.filter((r) => Object.keys(r.slots).length > 0).map((r) => [r.employee_id, r.slots]));
}

/** 링크 행들 → 직원 id별 선호 시간(ADR-028). 선호가 비었거나 가능 시간이 없는 행은 뺀다. */
export function preferredFromLinks(
  rows: { employee_id: string; slots: AvailabilitySlots; preferred?: AvailabilitySlots | null }[],
): Record<string, AvailabilitySlots> {
  return Object.fromEntries(
    rows
      .filter((r) => Object.keys(r.slots).length > 0 && r.preferred && Object.keys(r.preferred).length > 0)
      .map((r) => [r.employee_id, r.preferred!]),
  );
}

export function sameAvailability(a: Record<string, AvailabilitySlots>, b: Record<string, AvailabilitySlots>): boolean {
  return stableJson(a) === stableJson(b);
}

/** 구간들이 start~end를 빈틈없이 덮는지. 이어지거나 겹치는 구간은 합쳐서 본다. */
function coversTime(ranges: TimeRange[], start: string, end: string): boolean {
  let reached = start;
  for (const [from, to] of [...ranges].sort((a, b) => (a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : 0))) {
    if (from > reached) break;
    if (to > reached) reached = to;
  }
  return reached >= end;
}

/** 가능 시간이 근무조 시각을 완전히 덮는지. 복합 코드는 parts가 모두 덮여야 하고, 휴무는 언제나 덮인다. */
export function coversShift(ranges: TimeRange[], shift: ShiftDef, config: ShopConfig): boolean {
  if (shift.parts?.length) {
    return shift.parts.every((code) => {
      const part = config.shifts.find((s) => s.code === code);
      return !!part && coversShift(ranges, part, config);
    });
  }
  return shift.start == null || shift.end == null || coversTime(ranges, shift.start, shift.end);
}

/** 구간의 시작 칸과 끝 칸(미포함). */
export function slotSpan([from, to]: TimeRange): [number, number] {
  return [slotOf(from), slotOf(to)];
}

/**
 * 직원 × 근무 코드마다 덮지 못하는 날을 금지하는 반드시 규칙. 금지할 날이 없으면 규칙도 없다.
 * 가능 시간이 없는 직원은 휴무 말고 모두 금지다. 칸 고정이 우선하므로 고정한 칸은 뺀다.
 * 꺼진 코드는 솔버가 배정하지 않아 규칙을 만들지 않는다.
 */
export function availabilityRules(
  employees: { id: string; name: string }[],
  config: ShopConfig,
  period: PeriodRange,
  slotsByEmployee: Record<string, AvailabilitySlots>,
  fixedCells: { employee_id: string; day: number }[],
): Rule[] {
  const fixed = new Set(fixedCells.map((c) => `${c.employee_id}@${c.day}`));
  const codes = config.shifts.filter((s) => s.code !== OFF_CODE && s.active !== false);
  const allDays = Array.from({ length: period.length }, (_, i) => i + 1);
  return employees.flatMap((employee) => {
    const slots = slotsByEmployee[employee.id] ?? {};
    const open = allDays.filter((day) => !fixed.has(`${employee.id}@${day}`));
    return codes.flatMap((shift) => {
      const days = open.filter((day) => !coversShift(slots[dateOfDay(period, day)] ?? [], shift, config));
      if (!days.length) return [];
      return normalizeRule({
        id: `${AVAILABILITY_RULE_PREFIX}${employee.id}-${shift.code}`,
        type: "rule",
        scope: "period",
        hardness: "hard",
        source_text: `${employee.name} 가능 시간`,
        body: {
          kind: "require",
          for_each: { per: "person", people: { ids: [employee.id] }, days: { days } },
          then: { left: { shifts: { in: [shift.code] } }, op: "eq", right: 0 },
        },
      } as Rule) as Rule;
    });
  });
}

/** 직원 화면의 붓(ADR-028). 선호 칸은 가능 칸이기도 하다. */
export type Brush = "available" | "preferred";
/** 칠한 상태: cells는 가능(선호 포함), preferred는 그중 선호. */
export interface Paint {
  cells: Set<string>;
  preferred: Set<string>;
}

function applyPaint(p: Paint, brush: Brush, keys: string[], undo: boolean): Paint {
  const cells = new Set(p.cells);
  const preferred = new Set(p.preferred);
  for (const key of keys) {
    if (brush === "available" && undo) {
      cells.delete(key);
      preferred.delete(key);
    } else if (brush === "available") {
      cells.add(key);
    } else if (undo) {
      preferred.delete(key);
    } else {
      cells.add(key);
      preferred.add(key);
    }
  }
  return { cells, preferred };
}

/**
 * 드래그 한 번(applyDrag와 같은 직사각형). 가능 붓은 시작 칸이 칠해져 있으면 선호까지 지우고 아니면 가능으로 칠한다.
 * 선호 붓은 시작 칸이 선호면 가능으로 되돌리고 아니면 선호로 칠한다(빈 칸도 가능이 된다).
 */
export function paintDrag(p: Paint, brush: Brush, dates: string[], start: number, end: number): Paint {
  const first = cellKey(dates[0], start);
  const undo = brush === "available" ? p.cells.has(first) : p.preferred.has(first);
  const keys = dates.flatMap((date) =>
    Array.from({ length: Math.abs(end - start) + 1 }, (_, i) => cellKey(date, Math.min(start, end) + i)),
  );
  return applyPaint(p, brush, keys, undo);
}

/** 근무조 칩·[종일]. 범위가 지금 붓으로 다 칠해져 있으면 되돌리고(가능 붓은 지우고), 아니면 칠한다. */
export function paintSpan(p: Paint, brush: Brush, date: string, span: SlotSpan): Paint {
  const undo = spanPainted(brush === "available" ? p.cells : p.preferred, date, span);
  const keys = Array.from({ length: span[1] - span[0] + 1 }, (_, i) => cellKey(date, span[0] + i));
  return applyPaint(p, brush, keys, undo);
}

/** from 날의 가능과 선호를 to 날들에 더한다(copyDay와 같은 합집합). */
export function copyPaintDay(p: Paint, from: string, to: string[]): Paint {
  return { cells: copyDay(p.cells, from, to), preferred: copyDay(p.preferred, from, to) };
}

/**
 * 직원 선호 시간 → 가능하면 규칙(ADR-028). 날마다 선호가 시각을 완전히 덮는 근무조 집합을 구하고,
 * 직원·집합이 같은 날끼리 묶어 "그 날들에 이 근무조 중 하나인 칸의 수 ≥ 날 수"를 만든다. 기존 희망 요청과 같은 모양이다.
 * 칸 고정한 날, 꺼진 코드, 휴무는 뺀다.
 */
export function preferenceRules(
  employees: { id: string; name: string }[],
  config: ShopConfig,
  period: PeriodRange,
  preferredByEmployee: Record<string, AvailabilitySlots>,
  fixedCells: { employee_id: string; day: number }[],
  priority: NonNullable<Rule["priority"]>,
): Rule[] {
  const fixed = new Set(fixedCells.map((c) => `${c.employee_id}@${c.day}`));
  const codes = config.shifts.filter((s) => s.code !== OFF_CODE && s.active !== false);
  return employees.flatMap((employee) => {
    const slots = preferredByEmployee[employee.id];
    if (!slots) return [];
    const groups = new Map<string, { shifts: string[]; days: number[] }>();
    for (let day = 1; day <= period.length; day++) {
      if (fixed.has(`${employee.id}@${day}`)) continue;
      const ranges = slots[dateOfDay(period, day)] ?? [];
      const shifts = ranges.length ? codes.filter((s) => coversShift(ranges, s, config)).map((s) => s.code) : [];
      if (!shifts.length) continue;
      const key = shifts.join(",");
      const group = groups.get(key) ?? { shifts, days: [] };
      group.days.push(day);
      groups.set(key, group);
    }
    return [...groups.values()].map(
      ({ shifts, days }, i) =>
        normalizeRule({
          id: `${PREFERENCE_RULE_PREFIX}${employee.id}-${i}`,
          type: "rule",
          scope: "period",
          hardness: "soft",
          priority,
          source_text: `${employee.name} 선호 시간`,
          body: {
            kind: "require",
            for_each: { per: "person", people: { ids: [employee.id] }, days: { days } },
            then: { left: { shifts: { in: shifts } }, op: "ge", right: days.length },
          },
        } as Rule) as Rule,
    );
  });
}
